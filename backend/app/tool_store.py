"""Local-only durable tool registry, independent of temporary training sessions.

Only server-trained models are serialized here. No model import endpoint exists.
Never use a database from an untrusted source: joblib is a pickle-based format.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import joblib
import sklearn
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, StrictStr, StrictInt, StrictFloat

from .engine import predict
from .database import postgres_connection, postgres_schema, begin_write

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
HelpText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)]
MAX_TOOLS = 30
MAX_MODEL_BYTES = 12 * 1024 * 1024
MAX_TOTAL_BYTES = 120 * 1024 * 1024
HISTORY_LIMIT = 20


class StoreError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


class FieldConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    label: Text
    help: HelpText = ""
    control: Literal["number", "slider", "select"]
    default: StrictStr | StrictInt | StrictFloat


class ToolConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Text
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    output_label: Text
    unit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=24)] = ""
    accent: Literal["forest", "ocean", "plum", "clay"] = "forest"
    fields: list[FieldConfig] = Field(min_length=1, max_length=50)


class CreateTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str = Field(min_length=1,max_length=64)
    config: ToolConfig


class UpdateTool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    config: ToolConfig


def now():
    return datetime.now(timezone.utc).isoformat()


def json_text(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def device_owner(token: str | None) -> str:
    if not token or not re.fullmatch(r"[a-f0-9]{64}",token):
        raise StoreError("This browser's local collection key is missing or invalid.", 401)
    return hashlib.sha256(token.encode()).hexdigest()


def data_dir() -> Path:
    explicit = os.environ.get("FORMA_DATA_DIR")
    if explicit:
        return Path(explicit).expanduser().resolve()
    return (Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "forma").resolve()


def validate_config(config: ToolConfig, summary: dict) -> dict:
    by_name = {f.name: f for f in config.fields}
    expected = {f["name"] for f in summary["schema"]}
    if len(by_name) != len(config.fields) or set(by_name) != expected:
        raise StoreError("Customize each trained input exactly once. Inputs cannot be added or removed without retraining.")
    ordered = []
    for schema in summary["schema"]:
        f = by_name[schema["name"]]
        item = f.model_dump()
        if schema["kind"] == "number":
            if f.control not in {"number","slider"}:
                raise StoreError(f"Choose a number box or slider for {f.label}.")
            try:
                if isinstance(f.default,bool):
                    raise ValueError()
                value = float(f.default)
                if not math.isfinite(value) or not schema["min"] <= value <= schema["max"]:
                    raise ValueError()
            except (ValueError, TypeError, OverflowError):
                raise StoreError(f"The default for {f.label} must be a number in its training range.")
            if f.control == "slider" and schema["max"] <= schema["min"]:
                raise StoreError(f"A slider needs a non-zero training range for {f.label}.")
            item["default"] = value
        else:
            if f.control != "select" or not isinstance(f.default,str) or f.default not in schema["options"]:
                raise StoreError(f"Choose an existing training category for {f.label}.")
        ordered.append(item)
    if summary["task"] != "regression" and config.unit:
        raise StoreError("Units are only available for numeric predictions.")
    return config.model_dump() | {"fields":ordered}


class ToolStore:
    def __init__(self, directory: Path, database_url: str|None=None, *, beta=False):
        self.directory = directory
        self.database_url=database_url
        self.max_tools=10 if beta else MAX_TOOLS
        self.guest_limit=2 if beta else MAX_TOOLS
        self.max_model_bytes=2*1024*1024 if beta else MAX_MODEL_BYTES
        self.max_total_bytes=60*1024*1024 if beta else MAX_TOTAL_BYTES
        self.path = directory / "tools-v1.sqlite3"
        if not database_url:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Atomic create with private permissions before SQLite opens the file.
            fd = os.open(self.path,os.O_CREAT | os.O_RDWR,0o600)
            os.close(fd)
            if os.name == "posix":
                os.chmod(self.path,0o600)
        schema="""
            CREATE TABLE IF NOT EXISTS tools (
              id TEXT PRIMARY KEY, owner TEXT NOT NULL,
              config TEXT NOT NULL, summary TEXT NOT NULL,
              source TEXT NOT NULL, sample INTEGER NOT NULL,
              model BLOB NOT NULL, model_sha256 TEXT NOT NULL, sklearn_version TEXT NOT NULL,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
              revision INTEGER NOT NULL DEFAULT 1, prediction_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS owner_tools ON tools(owner, updated_at);
            CREATE TABLE IF NOT EXISTS history (
              id INTEGER PRIMARY KEY AUTOINCREMENT, tool_id TEXT NOT NULL REFERENCES tools(id) ON DELETE CASCADE,
              created_at TEXT NOT NULL, value TEXT NOT NULL, output_label TEXT NOT NULL, unit TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS tool_history ON history(tool_id,id);
            CREATE TABLE IF NOT EXISTS accounts (
              id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL,
              salt BLOB NOT NULL, password_hash BLOB NOT NULL, created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS account_sessions (
              token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
              created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS account_session_owner ON account_sessions(account_id,expires_at);
            CREATE TABLE IF NOT EXISTS auth_attempts (
              kind TEXT NOT NULL, client_key TEXT NOT NULL, user_key TEXT NOT NULL, attempted_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS auth_attempt_time ON auth_attempts(attempted_at);
            CREATE TABLE IF NOT EXISTS resource_events (
              kind TEXT NOT NULL, actor TEXT NOT NULL, occurred_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS resource_event_time ON resource_events(occurred_at);
            CREATE TABLE IF NOT EXISTS tool_shares (
              tool_id TEXT PRIMARY KEY REFERENCES tools(id) ON DELETE CASCADE, slug TEXT UNIQUE NOT NULL,
              published_config TEXT NOT NULL, revision INTEGER NOT NULL, published_at TEXT NOT NULL
            );
            """
        with self.connect() as db:
            if self.database_url:
                begin_write(db)
                db.executescript(postgres_schema(schema))
            else:
                db.executescript(schema)

    @contextmanager
    def connect(self):
        if self.database_url:
            with postgres_connection(self.database_url) as db:
                yield db
            return
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        # Remove deleted content from ordinary SQLite pages; this is not secure erasure.
        db.execute("PRAGMA secure_delete=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _check_account(db,owner):
        if owner.startswith("account:") and not db.execute("SELECT 1 FROM accounts WHERE id=?",(owner[8:],)).fetchone():
            raise StoreError("Your account is no longer available.",401)

    def reserve(self,kind,actor,max_actor,max_global,window):
        """Persistent sliding-window budget; one serialized quota transaction."""
        import time
        current=int(time.time())
        with self.connect() as db:
            begin_write(db)
            db.execute("DELETE FROM resource_events WHERE occurred_at<?",(current-86400,))
            own=db.execute("SELECT count(*) FROM resource_events WHERE kind=? AND actor=? AND occurred_at>=?",(kind,actor,current-window)).fetchone()[0]
            total=db.execute("SELECT count(*) FROM resource_events WHERE kind=? AND occurred_at>=?",(kind,current-window)).fetchone()[0]
            if own>=max_actor or total>=max_global:
                raise StoreError("The beta usage limit was reached. Please try again later.",429)
            db.execute("INSERT INTO resource_events(kind,actor,occurred_at) VALUES(?,?,?)",(kind,actor,current))

    @staticmethod
    def _item(row):
        return {
            "id":row["id"],"config":json.loads(row["config"]),"summary":json.loads(row["summary"]),
            "source":row["source"],"sample":bool(row["sample"]),"created_at":row["created_at"],"updated_at":row["updated_at"],
            "revision":row["revision"],"prediction_count":row["prediction_count"]
        }

    @staticmethod
    def _row(db, key, owner, *, include_model=False):
        columns = "*" if include_model else "id,config,summary,source,sample,created_at,updated_at,revision,prediction_count"
        row = db.execute(f"SELECT {columns} FROM tools WHERE id=? AND owner=?",(key,owner)).fetchone()
        if row is None:
            raise StoreError("Tool not found in your collection.", 404)
        return row

    def list(self, owner):
        with self.connect() as db:
            rows=db.execute("SELECT id,config,summary,source,sample,created_at,updated_at,revision,prediction_count FROM tools WHERE owner=? ORDER BY updated_at DESC, id",(owner,)).fetchall()
            return [self._item(row) for row in rows]

    def get(self, key, owner):
        with self.connect() as db:
            item=self._item(self._row(db,key,owner))
            rows=db.execute("SELECT id, created_at, value, output_label, unit FROM history WHERE tool_id=? ORDER BY id DESC LIMIT ?",(key,HISTORY_LIMIT)).fetchall()
            item["history"]=[dict(row) | {"value":json.loads(row["value"])} for row in rows]
            return item

    def create(self, owner, config, summary, model, source, sample):
        config = validate_config(config,summary)
        stream=io.BytesIO()
        joblib.dump(model,stream,compress=3)
        blob=stream.getvalue()
        if len(blob)>self.max_model_bytes:
            raise StoreError("This model is too large to save.")
        key=uuid4().hex
        date=now()
        with self.connect() as db:
            begin_write(db)
            self._check_account(db,owner)
            count=db.execute("SELECT count(*) FROM tools WHERE owner=?",(owner,)).fetchone()[0]
            total=db.execute("SELECT coalesce(sum(length(model)),0) FROM tools").fetchone()[0]
            if count>=(self.max_tools if owner.startswith("account:") else self.guest_limit) or total+len(blob)>self.max_total_bytes:
                raise StoreError("The local tool store is full. Delete an unused tool before saving another.",409)
            db.execute("""INSERT INTO tools(id, owner, config, summary, source, sample, model, model_sha256, sklearn_version, created_at, updated_at)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                       (key,owner,json_text(config),json_text(summary),source,int(sample),blob,hashlib.sha256(blob).hexdigest(),sklearn.__version__,date,date))
        return self.get(key,owner)

    def update(self, key, owner, config, revision):
        with self.connect() as db:
            begin_write(db)
            row=self._row(db,key,owner)
            normalized=validate_config(config,json.loads(row["summary"]))
            if revision != row["revision"]:
                raise StoreError("This tool was edited elsewhere. Reopen it before saving changes.",409)
            db.execute("UPDATE tools SET config=?,updated_at=?,revision=revision+1 WHERE id=? AND owner=?",
                       (json_text(normalized),now(),key,owner))
        return self.get(key,owner)

    def delete(self, key, owner):
        with self.connect() as db:
            begin_write(db)
            self._row(db,key,owner)
            db.execute("DELETE FROM tools WHERE id=? AND owner=?",(key,owner))
        return {"deleted":True}

    @staticmethod
    def infer(row,summary,values):
        # Check dependency version and accidental corruption before deserializing.
        if row["sklearn_version"] != sklearn.__version__:
            raise StoreError("This tool was trained with a different AutoAI dependency version. Retrain it before use.",409)
        blob=row["model"]
        if hashlib.sha256(blob).hexdigest()!=row["model_sha256"]:
            raise StoreError("The saved model is damaged. Recreate the tool from its original data.",409)
        try:
            model=joblib.load(io.BytesIO(blob))
        except Exception as exc:
            raise StoreError("The saved model could not be loaded. Recreate the tool from its original data.",409) from exc
        try:
            result=predict(model,summary,values)
            if isinstance(result["value"],float) and not math.isfinite(result["value"]):
                raise ValueError("The model returned a non-finite result. Try a value inside the training range.")
        except ValueError as exc:
            raise StoreError(str(exc)) from exc
        return result

    def run(self, key, owner, values, *, record=True):
        with self.connect() as db:
            row=self._row(db,key,owner,include_model=True)
        summary=json.loads(row["summary"])
        config=json.loads(row["config"])
        result=self.infer(row,summary,values)
        if not record:
            return result
        timestamp=now()
        with self.connect() as db:
            begin_write(db)
            self._row(db,key,owner)
            db.execute("INSERT INTO history(tool_id,created_at,value,output_label,unit) VALUES(?,?,?,?,?)",
                       (key,timestamp,json_text(result["value"]),config["output_label"],config["unit"]))
            db.execute("UPDATE tools SET prediction_count=prediction_count+1 WHERE id=? AND owner=?",(key,owner))
            db.execute("DELETE FROM history WHERE tool_id=? AND id NOT IN (SELECT id FROM history WHERE tool_id=? ORDER BY id DESC LIMIT ?)",(key,key,HISTORY_LIMIT))
        return result | {"tool":self.get(key,owner)}


    def count(self,owner):
        with self.connect() as db:
            return db.execute("SELECT count(*) FROM tools WHERE owner=?",(owner,)).fetchone()[0]

    def claim_guest(self,guest,account):
        if not account.startswith("account:") or guest.startswith("account:"):
            raise StoreError("A signed-in account and a browser collection are required.",403)
        with self.connect() as db:
            begin_write(db)
            self._check_account(db,account)
            guest_count=db.execute("SELECT count(*) FROM tools WHERE owner=?",(guest,)).fetchone()[0]
            account_count=db.execute("SELECT count(*) FROM tools WHERE owner=?",(account,)).fetchone()[0]
            if guest_count+account_count>self.max_tools:
                raise StoreError("Your account would exceed the tool limit. Delete unused tools first.",409)
            db.execute("UPDATE tools SET owner=? WHERE owner=?",(account,guest))
        return {"moved":guest_count}

    @staticmethod
    def _share_status(share,revision):
        if share is None:
            return {"published":False,"path":None,"published_at":None,"published_revision":None,"current_revision":revision}
        return {"published":True,"path":"/share/"+share["slug"],"published_at":share["published_at"],
                "published_revision":share["revision"],"current_revision":revision}

    def share_status(self,key,owner):
        with self.connect() as db:
            row=self._row(db,key,owner)
            share=db.execute("SELECT slug,revision,published_at FROM tool_shares WHERE tool_id=?",(key,)).fetchone()
            return self._share_status(share,row["revision"])

    def publish(self,key,owner,revision,replace=False):
        if not owner.startswith("account:"): raise StoreError("Sign in before sharing a tool.",403)
        with self.connect() as db:
            begin_write(db)
            row=self._row(db,key,owner)
            if row["revision"]!=revision: raise StoreError("The tool changed. Reopen it and review the new settings.",409)
            old=db.execute("SELECT slug,revision,published_at FROM tool_shares WHERE tool_id=?",(key,)).fetchone()
            if old and not replace: return self._share_status(old,row["revision"])
            summary=json.loads(row["summary"])
            if any(len(option)>2048 for field in summary["schema"] for option in field.get("options",[])):
                raise StoreError("A training category is too long to publish. Rebuild using shorter categories.")
            if sum(max((len(json.dumps(v,ensure_ascii=False).encode("utf-8")) for v in field.get("options",[])),default=64) for field in summary["schema"])>100000:
                raise StoreError("The shared input form is too large. Rebuild with simpler fields.")
            if len(row["summary"].encode("utf-8"))>2*1024*1024:
                raise StoreError("This model's description is too large for sharing.")
            slug=secrets.token_urlsafe(24)
            # Snapshot the exact reviewed presentation; later edits are private
            # until the owner explicitly creates a replacement link.
            db.execute("""INSERT INTO tool_shares(tool_id,slug,published_config,revision,published_at)
                          VALUES(?,?,?,?,?) ON CONFLICT(tool_id) DO UPDATE SET slug=excluded.slug,
                          published_config=excluded.published_config,revision=excluded.revision,published_at=excluded.published_at""",
                       (key,slug,row["config"],row["revision"],now()))
            return self._share_status(db.execute("SELECT slug,revision,published_at FROM tool_shares WHERE tool_id=?",(key,)).fetchone(),row["revision"])

    def revoke_share(self,key,owner):
        with self.connect() as db:
            begin_write(db)
            row=self._row(db,key,owner)
            db.execute("DELETE FROM tool_shares WHERE tool_id=?",(key,))
            return self._share_status(None,row["revision"])

    @staticmethod
    def _published_row(db,slug,include_model=False):
        if not re.fullmatch(r"[A-Za-z0-9_-]{32}",slug):
            raise StoreError("This shared tool is unavailable.",404)
        cols="t.*" if include_model else "t.summary,t.sample"
        row=db.execute(f"""SELECT {cols},s.published_config,s.revision AS published_revision
                       FROM tool_shares s JOIN tools t ON t.id=s.tool_id WHERE s.slug=?""",(slug,)).fetchone()
        if row is None: raise StoreError("This shared tool is unavailable.",404)
        return row

    @staticmethod
    def _published_form(row):
        config=json.loads(row["published_config"])
        summary=json.loads(row["summary"])
        public_fields=[]
        public_schema=[]
        mapping={}
        for i,field in enumerate(config["fields"]):
            # Public field keys are opaque, not the original spreadsheet heading.
            public_id=f"field_{i+1}"
            mapping[public_id]=field["name"]
            spec=next(s for s in summary["schema"] if s["name"]==field["name"])
            public_fields.append(field|{"name":public_id})
            public_schema.append({k:v for k,v in spec.items() if k in {"kind","min","max","options"}}|{"name":public_id,"default":field["default"]})
        public_config=config|{"fields":public_fields}
        public_summary={"task":summary["task"],"target":config["output_label"],
                        "winner":summary["winner"],"schema":public_schema,"test_rows":summary["test_rows"]}
        metric={"kind":"mae","value":summary["metrics"]["mae"]} if summary["task"]=="regression" else {"kind":"balanced_accuracy","value":summary["metrics"]["balanced_accuracy"]}
        return {"config":public_config,"summary":public_summary,"sample":bool(row["sample"]),
                "revision":row["published_revision"],"metric":metric},mapping

    def public_tool(self,slug):
        with self.connect() as db:
            row=self._published_row(db,slug)
            return self._published_form(row)[0]

    def public_predict(self,slug,values,revision):
        with self.connect() as db:
            row=self._published_row(db,slug,True)
        form,mapping=self._published_form(row)
        if revision!=form["revision"]:
            raise StoreError("This published tool changed. Reopen the link.",409)
        if set(values)!=set(mapping):
            raise StoreError("Provide exactly the required input fields.")
        raw={mapping[k]:v for k,v in values.items()}
        summary=json.loads(row["summary"])
        try:
            result=self.infer(row,summary,raw)
        except StoreError as exc:
            if exc.status==422:
                raise StoreError("Check the input numbers and categories and try again.") from None
            raise StoreError("This tool cannot make a prediction right now.",exc.status) from None
        # Never return original header names from engine warning strings.
        warnings=[]
        for key,field in zip(mapping,form["summary"]["schema"]):
            if field["kind"]=="number" and not field["min"]<=float(values[key])<=field["max"]:
                label=next(f["label"] for f in form["config"]["fields"] if f["name"]==key)
                warnings.append(f"{label} is outside the range seen in training; results may be less reliable.")
        # Recheck existence before returning: revoke/rotation during inference
        # must not create a history entry or reveal private owner state.
        with self.connect() as db:
            self._published_row(db,slug)
        return {"value":result["value"],"warnings":warnings}
