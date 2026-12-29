"""Single-instance Forma API, with local and bounded hosted-beta modes."""
import os
import logging
from contextlib import asynccontextmanager
import hashlib
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from functools import lru_cache
from uuid import uuid4

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import Response, JSONResponse, FileResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from starlette.concurrency import run_in_threadpool
from pydantic import SecretStr
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, StrictInt, StrictFloat, StringConstraints
from typing import Annotated

from .data import MAX_BYTES, export_csv, load_table, profile
from .engine import prepare, predict, train
from .samples import SAMPLES, sample_frame
from .guide import IdeaRequest, GuideRequest, plan_idea, guided_setup, provider_config
from .tool_store import ToolStore, StoreError, CreateTool, UpdateTool, data_dir, device_owner
from .accounts import AccountStore, Account, Credentials, COOKIE, SESSION_SECONDS
from .settings import load_settings
from .database import DatabaseUnavailable
from .limits import RequestLimits, ProbeTrustedHostMiddleware

settings=load_settings()
LOG=logging.getLogger("uvicorn.error")

@asynccontextmanager
async def lifespan(_app):
    if settings.beta:
        # Fail closed on unavailable schema instead of silently using SQLite.
        await run_in_threadpool(registry)
        LOG.info("Forma beta started with PostgreSQL and bounded resource limits.")
    yield

app = FastAPI(title="Forma / AutoAI",version="0.6.0",lifespan=lifespan,
              docs_url=None if settings.beta else "/docs",redoc_url=None if settings.beta else "/redoc",
              openapi_url=None if settings.beta else "/openapi.json")
app.add_middleware(ProbeTrustedHostMiddleware,allowed_hosts=list(settings.allowed_hosts))

@app.middleware("http")
async def preview_security(request:Request,call_next):
    path=request.url.path
    mutation=request.method not in {"GET","HEAD","OPTIONS"}
    action_required=mutation and path.startswith("/api/") and (
        path.startswith("/api/auth/") or path.startswith("/api/shared/") or
        path.endswith("/share") or bool(request.cookies.get(COOKIE)) or settings.beta)
    if mutation and path.startswith("/api/"):
        origin=request.headers.get("origin")
        expected=settings.origin or f"{request.url.scheme}://{request.headers.get('host','')}"
        if request.headers.get("sec-fetch-site")=="cross-site" or (origin and origin!=expected):
            return JSONResponse(status_code=403,content={"detail":"Cross-origin requests are not allowed."})
        if action_required and request.headers.get("x-forma-action")!="1":
            return JSONResponse(status_code=403,content={"detail":"Use Forma's same-origin action header."})
        if path.startswith(("/api/auth/","/api/shared/")):
            length=request.headers.get("content-length")
            if length and (not length.isdecimal() or int(length)>131072):
                return JSONResponse(status_code=413,content={"detail":"Request is too large."})
    response=await call_next(request)
    if path.startswith(("/api/","/share/")):
        response.headers["Cache-Control"]="no-store"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    if settings.beta:response.headers["Strict-Transport-Security"]="max-age=31536000"
    response.headers["Permissions-Policy"]="camera=(), microphone=(), geolocation=()"
    # The built frontend has no external scripts; Vite dev pages are served
    # separately by Vite. Inline styles are needed by the chart components.
    if not path.startswith("/api/"):
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
    return response


app.add_middleware(RequestLimits,upload_limit=settings.max_bytes,beta=settings.beta)

@app.exception_handler(RequestValidationError)
async def validation_error(request:Request,exc:RequestValidationError):
    # Credentials must not appear in validation errors.
    if request.url.path.startswith("/api/auth/"):
        return JSONResponse(status_code=422,content={"detail":"Check the username and password format."})
    if settings.beta:return JSONResponse(status_code=422,content={"detail":"Check the request fields and try again."})
    return await request_validation_exception_handler(request,exc)

lock = threading.RLock()
sessions = {}
datasets = {}
jobs = {}
executor = ThreadPoolExecutor(max_workers=1)
TTL = settings.workspace_ttl
MAX_SESSIONS = 12
MAX_DATASETS = 2 if settings.beta else 3
MAX_JOBS = 1 if settings.beta else 3


def expire():
    now = time.monotonic()
    for token, workspace in list(sessions.items()):
        if now-workspace["last"]>TTL:
            # Keep active jobs visible until the worker finishes.
            if any(j["owner"]==token and j["status"] in {"queued","running"} for j in jobs.values()):
                continue
            sessions.pop(token,None)
            for key, obj in list(datasets.items()):
                if obj["owner"]==token: datasets.pop(key,None)
            for key, obj in list(jobs.items()):
                if obj["owner"]==token: jobs.pop(key,None)


def owner(token,request:Request):
    user=current_account(request)
    identity=user.owner if user else None
    with lock:
        expire()
        if not token or token not in sessions or sessions[token]["account"]!=identity:
            raise HTTPException(401,"Start a new workspace for this account.")
        sessions[token]["last"]=time.monotonic()
        return token


def get_dataset(key, token):
    with lock:
        item=datasets.get(key)
        if not item or item["owner"]!=token:
            raise HTTPException(404,"Dataset not found in this workspace.")
        return item


def get_job(key, token):
    with lock:
        item=jobs.get(key)
        if not item or item["owner"]!=token:
            raise HTTPException(404,"Training run not found in this workspace.")
        return item


def store_dataset(token,name,frame,sample=None):
    with lock:
        owned=[key for key,d in datasets.items() if d["owner"]==token]
        if len(owned)>=MAX_DATASETS:
            raise HTTPException(409,"This workspace has reached its dataset limit. Start a new workspace to import more.")
        if token not in sessions:raise HTTPException(401,"Start a new workspace.")
        if settings.beta:
            total=sum(int(d["frame"].memory_usage(deep=True).sum()) for d in datasets.values())
            if total+int(frame.memory_usage(deep=True).sum())>16*1024*1024:
                raise HTTPException(429,"Forma's temporary data capacity is full. Close unused drafts and try again.")
        key=uuid4().hex
        data={"owner":token,"name":name,"frame":frame,"sample":sample}
        datasets[key]=data
    return {"id":key,"name":name,"sample":sample,"profile":profile(frame)}


@app.api_route("/api/health", methods=["GET", "HEAD"])
async def health():
    return {"status":"ok","version":"0.6.0","mode":"hosted-beta" if settings.beta else "local-preview",
            "limits":{"file_mb":settings.max_bytes//(1024*1024),"rows":settings.max_rows,"columns":settings.max_columns,"fields":settings.max_fields},
            "registration_open":settings.registration_open}


@app.get("/api/ready")
def ready():
    with registry().connect() as db:db.execute("SELECT 1").fetchone()
    return {"status":"ready"}

@app.post("/api/session")
def session(request:Request):
    user=current_account(request)
    if settings.beta:
        actor=hashlib.sha256((user.owner if user else client_identity(request)).encode()).hexdigest()
        registry().reserve("workspace",actor,20,120,3600)
    with lock:
        expire()
        if len(sessions)>=MAX_SESSIONS:
            raise HTTPException(429,"Too many active workspaces. Try again later.")
        token=secrets.token_urlsafe(32)
        sessions[token]={"last":time.monotonic(),"account":user.owner if user else None}
    return {"token":token,"expires_in":TTL}


@app.delete("/api/session")
def close_session(request:Request,x_workspace:str|None=Header(default=None)):
    with lock:
        token=owner(x_workspace,request)
        if any(j["owner"]==token and j["status"] in {"queued","running"} for j in jobs.values()):
            raise HTTPException(409,"The current training run is still active.")
        sessions.pop(token,None)
        for collection in (datasets,jobs):
            for key,item in list(collection.items()):
                if item["owner"]==token:
                    collection.pop(key,None)
    return {"closed":True}


@app.get("/api/samples")
def samples():
    return SAMPLES


@app.post("/api/samples/{key}")
def sample(request:Request,key:str,x_workspace:str|None=Header(default=None)):
    token=owner(x_workspace,request)
    info=next((s for s in SAMPLES if s["id"]==key),None)
    if not info: raise HTTPException(404,"Sample not found.")
    return store_dataset(token,info["name"],sample_frame(key),info)


@app.post("/api/datasets")
async def upload(request:Request,file:UploadFile=File(...),x_workspace:str|None=Header(default=None)):
    token=owner(x_workspace,request)
    try:
        if settings.beta and not current_account(request):
            raise HTTPException(403,"Sign in before uploading your own spreadsheet. You can try the sample tools without an account.")
        content=await file.read(settings.max_bytes+1)
        frame=await run_in_threadpool(load_table,content,file.filename or "",max_bytes=settings.max_bytes,
                                     max_rows=settings.max_rows,max_columns=settings.max_columns,beta=settings.beta)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    finally:
        await file.close()
    return await run_in_threadpool(store_dataset,token,Path(file.filename or "data").name[:180],frame)


@app.get("/api/datasets/{key}")
def dataset(request:Request,key:str,x_workspace:str|None=Header(default=None)):
    d=get_dataset(key,owner(x_workspace,request))
    return {"id":key,"name":d["name"],"sample":d["sample"],"profile":profile(d["frame"])}


@app.get("/api/datasets/{key}/export")
def export(request:Request,key:str,deduplicate:bool=False,x_workspace:str|None=Header(default=None)):
    d=get_dataset(key,owner(x_workspace,request))
    frame=d["frame"].drop_duplicates() if deduplicate else d["frame"]
    return Response(export_csv(frame),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=forma-data.csv"})


@app.post("/api/guide/idea")
def idea_guide(req:IdeaRequest):
    return plan_idea(req.idea,req.intent)


@app.get("/api/guide/status")
def guide_status():
    config=provider_config()
    return {"external_available":config is not None,"host":config.host if config else None}


@app.post("/api/datasets/{key}/guide")
def dataset_guide(request:Request,key:str,req:GuideRequest,x_workspace:str|None=Header(default=None)):
    token=owner(x_workspace,request)
    d=get_dataset(key,token)
    known=d["sample"]["target"] if d["sample"] else None
    return guided_setup(d["frame"],req.idea,req.intent,known,req.external,token)


class TrainRequest(BaseModel):
    dataset_id:str
    target:str
    task:str
    fields:list[str]=Field(min_length=1,max_length=50)


def job_run(key,frame,req):
    with lock:
        if key not in jobs:return
        jobs[key]["status"]="running"
    started=time.monotonic()
    try:
        def report(progress):
            if settings.beta and time.monotonic()-started>60:
                raise ValueError("Training reached the beta time budget. Use fewer fields or records.")
            with lock:
                if key in jobs: jobs[key]["progress"]=progress
        model,result=train(frame,req.target,req.task,req.fields,progress=report)
        with lock:
            if key in jobs:
                if jobs[key]["owner"] in sessions:jobs[key].update(status="completed",summary=result,model=model)
                else:jobs.pop(key,None)
        LOG.info("Training completed in %.2fs.",time.monotonic()-started)
    except ValueError as exc:
        # Only publish known input-validation errors; not underlying estimator internals.
        message=str(exc)
        safe_prefixes=("Too few distinct input", "There is not enough varied", "Could not validate a baseline", "Training reached the beta time budget")
        with lock:
            if key in jobs:jobs[key].update(status="failed",error=message if message.startswith(safe_prefixes) else "Training could not complete for these inputs. Try fewer fields or a different outcome.")
    except Exception:
        LOG.warning("Training failed (details omitted).")
        # Don't expose internal errors or user data. Model validation happens before queueing.
        with lock:
            if key in jobs:jobs[key].update(status="failed",error="Training could not complete for these inputs. Try fewer fields or a different outcome.")
    finally:
        with lock:
            if key in jobs and jobs[key]["owner"] not in sessions:jobs.pop(key,None)


@app.post("/api/jobs",status_code=202)
def start(request:Request,req:TrainRequest,x_workspace:str|None=Header(default=None)):
    token=owner(x_workspace,request)
    d=get_dataset(req.dataset_id,token)
    if settings.beta and len(req.fields)>settings.max_fields:
        raise HTTPException(422,f"Choose at most {settings.max_fields} input fields for the beta.")
    try:
        _,_,numeric,categories=prepare(d["frame"],req.target,req.task,req.fields)
        if settings.beta and len(numeric)+sum(d["frame"][c].nunique()+1 for c in categories)>256:
            raise ValueError("Use fewer category fields for the beta; the encoded feature width is too large.")
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    with lock:
        if any(j["status"] in {"queued","running"} for j in jobs.values()):
            raise HTTPException(409,"Another training run is active. Please wait for it to finish.")
        own=[k for k,v in jobs.items() if v["owner"]==token]
        if settings.beta:
            # Keep quota checks inside the one-job scheduling lock.
            if len(jobs)>=6 and not own:raise HTTPException(429,"Too many recent runs. Close an unused workspace and retry.")
            user=current_account(request)
            actor=hashlib.sha256((user.owner if user else client_identity(request)).encode()).hexdigest()
            registry().reserve("training",actor,8 if user else 6,30,3600)
        if len(own)>=MAX_JOBS:jobs.pop(own[0])
        key=uuid4().hex
        jobs[key]={"owner":token,"status":"queued","dataset_id":req.dataset_id,"source":d["name"],"sample":bool(d["sample"])}
        executor.submit(job_run,key,d["frame"],req)
    return {"id":key,"status":"queued"}


@app.get("/api/jobs/{key}")
def job(request:Request,key:str,x_workspace:str|None=Header(default=None)):
    token=owner(x_workspace,request)
    with lock:
        j=get_job(key,token)
        return {k:v for k,v in j.items() if k not in {"owner","model"}} | {"id":key}


class PredictRequest(BaseModel):
    values:dict[str,StrictStr|StrictInt|StrictFloat]=Field(max_length=50)


@app.post("/api/jobs/{key}/predict")
def prediction(request:Request,key:str,req:PredictRequest,x_workspace:str|None=Header(default=None)):
    j=get_job(key,owner(x_workspace,request))
    if j["status"]!="completed":raise HTTPException(409,"Training is not complete.")
    with inference_slot():
        if settings.beta:public_budget(client_identity(request),"private-workspace")
        try:return predict(j["model"],j["summary"],req.values)
        except ValueError as exc:raise HTTPException(422,str(exc)) from exc


@lru_cache(maxsize=4)
def _registry(directory: Path,database_url:str|None=None,beta=False):
    return ToolStore(directory,database_url,beta=beta)

def registry():
    return _registry(data_dir(),settings.database_url or os.environ.get("FORMA_DATABASE_URL"),settings.beta)

@app.exception_handler(DatabaseUnavailable)
def db_error(_request,exc):
    return JSONResponse(status_code=503,content={"detail":"Forma's data store is temporarily unavailable. Please try again."})


@app.exception_handler(StoreError)
def store_error(_request, exc: StoreError):
    return JSONResponse(status_code=exc.status,content={"detail":str(exc)})


def accounts():
    return AccountStore(registry())


def current_account(request:Request, *, required=False):
    if not hasattr(request.state,"account"):
        raw=request.cookies.get(COOKIE)
        request.state.account=accounts().lookup(raw) if raw else None
        if raw and not request.state.account:
            raise StoreError("Your account session expired. Sign in again.",401)
    user=request.state.account
    if required and not user: raise StoreError("Sign in to use this feature.",401)
    return user


def collection_owner(request:Request,device:str|None):
    user=current_account(request)
    return user.owner if user else device_owner(device)


def auth_response(user:Account|None,token:str|None=None):
    response=JSONResponse({"user":user.public() if user else None})
    secure=settings.secure_cookies
    if token:
        response.set_cookie(COOKIE,token,max_age=SESSION_SECONDS,httponly=True,secure=secure,samesite="lax",path="/")
    else:
        response.delete_cookie(COOKIE,path="/",httponly=True,secure=secure,samesite="lax")
    return response


def client_identity(request:Request)->str:
    return request.client.host if request.client else "unknown"


@app.get("/api/auth/me")
def auth_me(request:Request,x_forma_device:str|None=Header(default=None)):
    raw=request.cookies.get(COOKIE)
    user=accounts().lookup(raw) if raw else None
    guest_count=0
    if x_forma_device:
        try: guest_count=registry().count(device_owner(x_forma_device))
        except StoreError: pass
    response=JSONResponse({"user":user.public() if user else None,"guest_count":guest_count})
    if raw and not user:
        response.delete_cookie(COOKIE,path="/",httponly=True,samesite="lax",secure=settings.secure_cookies)
    return response


@app.post("/api/auth/register",status_code=201)
def register(request:Request,req:Credentials):
    if not settings.registration_open:raise StoreError("New account registration is temporarily closed.",403)
    raw=request.cookies.get(COOKIE)
    if raw and accounts().lookup(raw):
        raise StoreError("Sign out before creating another account.",409)
    user,token=accounts().register(req,client_identity(request))
    response=auth_response(user,token);response.status_code=201
    return response


@app.post("/api/auth/login")
def login(request:Request,req:Credentials):
    user,token=accounts().login(req,client_identity(request),request.cookies.get(COOKIE))
    return auth_response(user,token)


@app.post("/api/auth/logout")
def logout(request:Request):
    accounts().logout(request.cookies.get(COOKIE))
    return auth_response(None)


class DeleteAccount(BaseModel):
    model_config=ConfigDict(extra="forbid")
    password:SecretStr=Field(min_length=1,max_length=128)
    confirmed:StrictBool

@app.post("/api/auth/delete-account")
def delete_account(request:Request,req:DeleteAccount):
    user=current_account(request,required=True)
    if not req.confirmed:raise StoreError("Confirm permanent account deletion.")
    accounts().delete_account(user,req.password,client_identity(request))
    with lock:
        tokens=[t for t,v in sessions.items() if v["account"]==user.owner]
        for token in tokens:sessions.pop(token,None)
        for key,d in list(datasets.items()):
            if d["owner"] in tokens:datasets.pop(key,None)
        for key,j in list(jobs.items()):
            if j["owner"] in tokens and j["status"] not in {"queued","running"}:jobs.pop(key,None)
    return auth_response(None)

class Consent(BaseModel):
    model_config=ConfigDict(extra="forbid")
    confirmed:StrictBool


@app.post("/api/auth/claim")
def claim(request:Request,req:Consent,x_forma_device:str|None=Header(default=None)):
    user=current_account(request,required=True)
    if not req.confirmed: raise StoreError("Confirm that you want to move the browser collection.")
    return registry().claim_guest(device_owner(x_forma_device),user.owner)


@app.get("/api/tools")
def list_tools(request:Request,x_forma_device:str|None=Header(default=None)):
    return registry().list(collection_owner(request,x_forma_device))


@app.post("/api/tools",status_code=201)
def save_tool(request:Request,req:CreateTool,x_workspace:str|None=Header(default=None),x_forma_device:str|None=Header(default=None)):
    scope=collection_owner(request,x_forma_device)
    token=owner(x_workspace,request)
    job=get_job(req.job_id,token)
    if job["status"]!="completed":
        raise HTTPException(409,"Complete training before saving your tool.")
    return registry().create(scope,req.config,job["summary"],job["model"],job["source"],job["sample"])


@app.get("/api/tools/{key}")
def get_tool(request:Request,key:str,x_forma_device:str|None=Header(default=None)):
    return registry().get(key,collection_owner(request,x_forma_device))


@app.put("/api/tools/{key}")
def edit_tool(request:Request,key:str,req:UpdateTool,x_forma_device:str|None=Header(default=None)):
    return registry().update(key,collection_owner(request,x_forma_device),req.config,req.revision)


@app.delete("/api/tools/{key}")
def delete_tool(request:Request,key:str,x_forma_device:str|None=Header(default=None)):
    return registry().delete(key,collection_owner(request,x_forma_device))


@app.post("/api/tools/{key}/predict")
def run_tool(request:Request,key:str,req:PredictRequest,x_forma_device:str|None=Header(default=None)):
    with inference_slot():
        if settings.beta:public_budget(client_identity(request),"private-tool")
        return registry().run(key,collection_owner(request,x_forma_device),req.values)


@app.post("/api/tools/{key}/preview")
def preview_tool(request:Request,key:str,req:PredictRequest,x_forma_device:str|None=Header(default=None)):
    with inference_slot():
        if settings.beta:public_budget(client_identity(request),"private-tool")
        return registry().run(key,collection_owner(request,x_forma_device),req.values,record=False)


class PublishRequest(Consent):
    revision:int=Field(ge=1)
    replace:StrictBool=False


@app.get("/api/tools/{key}/share")
def share_status(request:Request,key:str):
    user=current_account(request,required=True)
    return registry().share_status(key,user.owner)


@app.post("/api/tools/{key}/share")
def publish(request:Request,key:str,req:PublishRequest):
    user=current_account(request,required=True)
    if not req.confirmed: raise StoreError("Review and confirm what will be shared before publishing.")
    return registry().publish(key,user.owner,req.revision,req.replace)


@app.delete("/api/tools/{key}/share")
def revoke(request:Request,key:str):
    user=current_account(request,required=True)
    return registry().revoke_share(key,user.owner)


class PublicPrediction(BaseModel):
    model_config=ConfigDict(extra="forbid")
    revision:int=Field(ge=1)
    values:dict[str,Annotated[str,StringConstraints(strict=True,max_length=2048)]|StrictInt|StrictFloat]=Field(max_length=50)


_public_lock=threading.Lock()
_public_active=threading.BoundedSemaphore(1)
_public_events=[]

from contextlib import contextmanager
@contextmanager
def inference_slot():
    if not _public_active.acquire(blocking=False):
        raise StoreError("The prediction worker is busy. Try again shortly.",429)
    try:yield
    finally:_public_active.release()


def public_budget(client,slug):
    current=time.monotonic()
    hashed=hashlib.sha256(client.encode()).hexdigest()
    with _public_lock:
        _public_events[:]=[e for e in _public_events if current-e[0]<60]
        if len(_public_events)>=100 or sum(e[1]==hashed for e in _public_events)>=30 or sum(e[1]==hashed and e[2]==slug for e in _public_events)>=20:
            raise StoreError("Too many shared-tool predictions. Wait a minute and try again.",429)
        _public_events.append((current,hashed,slug))


@app.get("/api/shared/{slug}")
def public_tool(slug:str):
    return registry().public_tool(slug)


@app.post("/api/shared/{slug}/predict")
def public_predict(request:Request,slug:str,req:PublicPrediction):
    if len(slug)!=32: raise StoreError("This shared tool is unavailable.",404)
    if not _public_active.acquire(blocking=False): raise StoreError("The prediction worker is busy. Try again shortly.",429)
    try:
        public_budget(client_identity(request),slug)
        return registry().public_predict(slug,req.values,req.revision)
    finally:
        _public_active.release()


# One-origin dev and local production build, no wildcard CORS.
dist=Path(__file__).resolve().parents[2]/"frontend"/"dist"
if dist.is_dir():
    @app.get("/share/{slug}",include_in_schema=False)
    def shared_page(slug:str):
        return FileResponse(dist/"index.html")
    app.mount("/",StaticFiles(directory=dist,html=True),name="frontend")
