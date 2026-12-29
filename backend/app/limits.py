"""Bound HTTP request size even when Content-Length is missing or false."""
import asyncio
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

def is_liveness_probe(scope):
    """Only the public, read-only liveness endpoint may accept probe hosts."""
    return (scope["type"] == "http" and scope.get("path") == "/api/health"
            and scope.get("method") in ("GET", "HEAD"))

class ProbeTrustedHostMiddleware(TrustedHostMiddleware):
    async def __call__(self, scope, receive, send):
        if is_liveness_probe(scope):
            return await self.app(scope, receive, send)
        return await super().__call__(scope, receive, send)

class RequestLimits:
    def __init__(self, app, *, upload_limit, beta=False):
        self.app=app
        self.upload_limit=upload_limit+65536  # allowance for multipart headers
        self.beta=beta
        self.active=0
        self.writers=0

    async def __call__(self,scope,receive,send):
        if scope["type"]!="http" or is_liveness_probe(scope) or not scope.get("path","").startswith("/api/"):
            return await self.app(scope,receive,send)
        mutate=scope["method"] not in ("GET","HEAD","OPTIONS")
        async def reject(status,message):
            await JSONResponse({"detail":message},status_code=status,headers={
                "Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
                "Referrer-Policy":"no-referrer"})(scope,receive,send)
        if self.active>= (12 if self.beta else 24) or (mutate and self.writers>=4):
            return await reject(429,"Forma is busy. Please try again in a moment.")
        self.active+=1
        if mutate:self.writers+=1
        try:
            if not mutate:
                return await self.app(scope,receive,send)
            cap=self.upload_limit if scope["path"]=="/api/datasets" else 256*1024
            headers=Headers(scope=scope)
            length=headers.get("content-length")
            if length and (not length.isdecimal() or int(length)>cap):
                return await reject(413,"This request exceeds the size limit.")
            body=bytearray()
            try:
                async with asyncio.timeout(20):
                    while True:
                        message=await receive()
                        if message["type"]=="http.disconnect":return
                        chunk=message.get("body",b"")
                        if len(body)+len(chunk)>cap:
                            return await reject(413,"This request exceeds the size limit.")
                        body.extend(chunk)
                        if not message.get("more_body",False):break
            except TimeoutError:
                return await reject(408,"Request took too long. Please retry.")
            delivered=False
            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered=True
                    return {"type":"http.request","body":bytes(body),"more_body":False}
                return await receive()
            return await self.app(scope,replay,send)
        finally:
            self.active-=1
            if mutate:self.writers-=1
