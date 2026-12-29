"""Single-instance account authentication for the Forma preview.

Passwords use salted, memory-hard scrypt; only session-token digests are stored.
The local preview is not a managed identity service and has no email or recovery.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from dataclasses import dataclass
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .tool_store import StoreError, ToolStore
from .database import begin_write

COOKIE="forma_session"
SESSION_SECONDS=7*24*60*60
MAX_ACCOUNTS=100
MAX_SESSIONS_PER_ACCOUNT=8
ATTEMPT_WINDOW=600
_PASSWORD_GATE=threading.BoundedSemaphore(1)


class Credentials(BaseModel):
    model_config=ConfigDict(extra="forbid")
    username:str=Field(min_length=3,max_length=32)
    password:SecretStr=Field(min_length=1,max_length=128)


@dataclass(frozen=True)
class Account:
    id:str
    username:str

    @property
    def owner(self): return "account:"+self.id

    def public(self): return {"username":self.username}


def normalized_username(username:str)->str:
    username=username.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,31}",username):
        raise StoreError("Use a username of 3–32 letters, numbers, dashes or underscores.")
    return username


def password_bytes(password:SecretStr,*,new=False)->bytes:
    raw=password.get_secret_value()
    p=raw.encode("utf-8")
    if not p or len(p)>256 or (new and len(raw)<12):
        raise StoreError("Choose a password of at least 12 characters and no more than 256 UTF-8 bytes." if new else "Invalid username or password.",422 if new else 401)
    return p


def password_digest(password:bytes,salt:bytes)->bytes:
    # OWASP's 32 MiB scrypt tradeoff; 3 sequential work units. Bound concurrent
    # derivations to avoid unbounded RAM usage on the local development laptop.
    if not _PASSWORD_GATE.acquire(blocking=False):
        raise StoreError("Authentication is busy. Please try again.",429)
    try:
        return hashlib.scrypt(password,salt=salt,n=2**15,r=8,p=3,dklen=32,maxmem=128*1024*1024)
    finally:
        _PASSWORD_GATE.release()


def token_digest(token:str)->str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def valid_token(token:str|None)->bool:
    return bool(token and re.fullmatch(r"[A-Za-z0-9_-]{43}",token))


class AccountStore:
    def __init__(self,tools:ToolStore):
        self.tools=tools

    def throttle(self,kind:str,username:str,client:str):
        # Persist fixed-window attempt counters in the same local database.
        # Never trust browser-supplied forwarding headers for an IP address.
        current=int(time.time())
        client_key=hashlib.sha256(client.encode()).hexdigest()
        user_key=hashlib.sha256(username.encode()).hexdigest()
        with self.tools.connect() as db:
            begin_write(db)
            db.execute("DELETE FROM auth_attempts WHERE attempted_at < ?",(current-ATTEMPT_WINDOW,))
            ip=db.execute("SELECT count(*) FROM auth_attempts WHERE kind=? AND client_key=?",(kind,client_key)).fetchone()[0]
            user=db.execute("SELECT count(*) FROM auth_attempts WHERE kind=? AND user_key=?",(kind,user_key)).fetchone()[0]
            total=db.execute("SELECT count(*) FROM auth_attempts").fetchone()[0]
            if ip>=(5 if kind=="register" else 15) or user>=8 or total>=100:
                raise StoreError("Too many authentication attempts. Wait ten minutes and try again.",429)
            db.execute("INSERT INTO auth_attempts(kind,client_key,user_key,attempted_at) VALUES(?,?,?,?)",(kind,client_key,user_key,current))

    def register(self,creds:Credentials,client:str)->tuple[Account,str]:
        username=normalized_username(creds.username)
        password=password_bytes(creds.password,new=True)
        self.throttle("register",username,client)
        salt=secrets.token_bytes(16)
        digest=password_digest(password,salt)
        account=Account(uuid4().hex,username)
        with self.tools.connect() as db:
            begin_write(db)
            if db.execute("SELECT count(*) FROM accounts").fetchone()[0]>=MAX_ACCOUNTS:
                raise StoreError("This preview has reached its account limit.",409)
            if db.execute("SELECT 1 FROM accounts WHERE username=?",(username,)).fetchone():
                raise StoreError("That username is already in use. Try another or sign in.",409)
            db.execute("INSERT INTO accounts(id,username,salt,password_hash,created_at) VALUES(?,?,?,?,?)",
                       (account.id,username,salt,digest,int(time.time())))
            raw=self._issue(db,account)
        return account,raw

    def login(self,creds:Credentials,client:str,previous:str|None=None)->tuple[Account,str]:
        try: username=normalized_username(creds.username)
        except StoreError: raise StoreError("Invalid username or password.",401)
        password=password_bytes(creds.password)
        self.throttle("login",username,client)
        with self.tools.connect() as db:
            row=db.execute("SELECT id,username,salt,password_hash FROM accounts WHERE username=?",(username,)).fetchone()
        # Perform equivalent key derivation even for an unknown username.
        digest=password_digest(password,bytes(row["salt"]) if row else bytes(16))
        expected=bytes(row["password_hash"]) if row else bytes(32)
        if not hmac.compare_digest(expected,digest) or not row:
            raise StoreError("Invalid username or password.",401)
        account=Account(row["id"],row["username"])
        with self.tools.connect() as db:
            begin_write(db)
            if valid_token(previous):
                db.execute("DELETE FROM account_sessions WHERE token_hash=?",(token_digest(previous),))
            raw=self._issue(db,account)
        return account,raw

    @staticmethod
    def _issue(db,account:Account):
        current=int(time.time())
        db.execute("DELETE FROM account_sessions WHERE expires_at<=?",(current,))
        # Keep a bounded number of active sessions for each account.
        rows=db.execute("SELECT token_hash FROM account_sessions WHERE account_id=? ORDER BY created_at DESC,token_hash DESC",(account.id,)).fetchall()
        for row in rows[MAX_SESSIONS_PER_ACCOUNT-1:]:
            db.execute("DELETE FROM account_sessions WHERE token_hash=?",(row["token_hash"],))
        raw=secrets.token_urlsafe(32)
        db.execute("INSERT INTO account_sessions(token_hash,account_id,created_at,expires_at) VALUES(?,?,?,?)",
                   (token_digest(raw),account.id,current,current+SESSION_SECONDS))
        return raw

    def lookup(self,raw:str|None)->Account|None:
        if not valid_token(raw): return None
        with self.tools.connect() as db:
            row=db.execute("""SELECT a.id,a.username FROM account_sessions s
               JOIN accounts a ON s.account_id=a.id WHERE s.token_hash=? AND s.expires_at>?""",
               (token_digest(raw),int(time.time()))).fetchone()
        return Account(row["id"],row["username"]) if row else None

    def logout(self,raw:str|None):
        if valid_token(raw):
            with self.tools.connect() as db:
                db.execute("DELETE FROM account_sessions WHERE token_hash=?",(token_digest(raw),))

    def delete_account(self,account:Account,password:SecretStr,client:str):
        self.throttle("delete",account.username,client)
        p=password_bytes(password)
        with self.tools.connect() as db:
            row=db.execute("SELECT salt,password_hash FROM accounts WHERE id=?",(account.id,)).fetchone()
        digest=password_digest(p,bytes(row["salt"]) if row else bytes(16))
        if not row or not hmac.compare_digest(digest,bytes(row["password_hash"])):
            raise StoreError("Incorrect password.",401)
        with self.tools.connect() as db:
            begin_write(db)
            db.execute("DELETE FROM tools WHERE owner=?",(account.owner,))
            db.execute("DELETE FROM accounts WHERE id=?",(account.id,))
        return {"deleted":True}
