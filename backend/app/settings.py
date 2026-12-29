"""Fail-closed configuration for the local app and bounded hosted beta."""
from dataclasses import dataclass
from urllib.parse import urlsplit, parse_qs
import os

@dataclass(frozen=True)
class Settings:
    beta: bool
    origin: str|None
    allowed_hosts: tuple[str,...]
    database_url: str|None
    secure_cookies: bool
    registration_open: bool
    max_bytes: int
    max_rows: int
    max_columns: int
    max_fields: int
    workspace_ttl: int

def load_settings(env=None):
    env=os.environ if env is None else env
    mode=env.get("FORMA_MODE","local").lower()
    if mode not in ("local","beta"):
        raise RuntimeError("FORMA_MODE must be local or beta.")
    beta=mode=="beta"
    url=env.get("FORMA_DATABASE_URL") or None
    origin=(env.get("FORMA_PUBLIC_ORIGIN") or (env.get("RENDER_EXTERNAL_URL") if beta else None) or "").rstrip("/") or None
    if beta:
        if not url:
            raise RuntimeError("Hosted beta requires FORMA_DATABASE_URL; refusing ephemeral local storage.")
        db=urlsplit(url)
        query=parse_qs(db.query)
        if db.scheme not in ("postgres","postgresql") or not db.hostname or query.get("sslmode")!=["verify-full"]:
            raise RuntimeError("Hosted beta requires a PostgreSQL URL with sslmode=verify-full.")
        if not origin:
            raise RuntimeError("Hosted beta requires an HTTPS public origin.")
        parsed=urlsplit(origin)
        if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            raise RuntimeError("Hosted beta requires one exact HTTPS origin with no path.")
        if parsed.hostname in ("localhost","127.0.0.1","::1") or "*" in parsed.hostname:
            raise RuntimeError("Hosted beta needs a public hostname.")
        hosts=(parsed.hostname,)
    else:
        hosts=("127.0.0.1","localhost","testserver")+tuple(h.strip() for h in env.get("FORMA_ALLOWED_HOSTS","").split(",") if h.strip() and "*" not in h)
    return Settings(beta,origin,hosts,url,beta or env.get("FORMA_SECURE_COOKIES","").lower() in ("1","true","yes"),
                    env.get("FORMA_REGISTRATION_OPEN","true").lower() not in ("0","false","no"),
                    (1 if beta else 5)*1024*1024,2500 if beta else 10000,20 if beta else 50,16 if beta else 50,900 if beta else 3600)
