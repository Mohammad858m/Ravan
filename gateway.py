"""Unprivileged HTTPS front end. Authenticated operations use a local socket."""
import asyncio
import json
import os
from pathlib import Path
import re
import ssl
import time

from aiohttp import web
from panel import ASSETS, HERE

CONTROL = "/run/ravan-admin.sock"
HEADERS = {"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
           "Referrer-Policy":"no-referrer","X-Frame-Options":"DENY",
           "Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self'; "
           "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}


async def rpc(data):
    r,w = await asyncio.wait_for(asyncio.open_unix_connection(CONTROL,limit=262144),3)
    try:
        w.write(data+b"\n")
        await w.drain()
        reply = await asyncio.wait_for(r.readline(),35)
        if not reply:
            raise OSError("controller unavailable")
        return json.loads(reply)
    finally:
        w.close()
        await w.wait_closed()


def app_for(cfg, dispatch=rpc):
    authority = cfg["ip"]+":"+str(cfg["port"])
    prefix = "/"+cfg["path"]+"/"
    if not re.fullmatch(r"/[A-Za-z0-9_-]{32}/",prefix):
        raise ValueError("Invalid public path")
    attempts = {}
    pending = asyncio.Semaphore(8)
    assets = {prefix+url[1:]:(kind,(HERE/file).read_bytes()) for url,(file,kind) in ASSETS.items()}

    async def serve(request):
        def answer(code,body=b"",kind="application/json"):
            return web.Response(status=code,body=body,content_type=kind,headers=HEADERS)
        if request.headers.get("Host")!=authority or request.query_string:
            return answer(404)
        path = request.path
        if request.method=="GET" and path=="/favicon.ico":
            return answer(204)
        if request.method=="GET" and path in assets:
            kind,content = assets[path]
            return answer(200,content,kind)
        if request.method=="GET" and path==prefix[:-1]:
            return web.Response(status=308,headers={**HEADERS,"Location":prefix})
        if path!=prefix+"api" or request.method!="POST":
            return answer(404)
        if (request.headers.get("Origin")!="https://"+authority or
                request.content_type!="application/json" or request.headers.get("Content-Encoding")):
            return answer(403)
        remote = request.remote
        now = time.monotonic()
        if len(attempts)>4096:
            attempts.clear()
        start,count = attempts.get(remote,(now,0))
        if now-start>60:
            start,count = now,0
        if count>=12:
            return answer(429)
        auth = request.headers.get("Authorization","")
        if not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}",auth):
            attempts[remote] = (start,count+1)
            return answer(401)
        if pending.locked():
            return answer(503)
        try:
            async with pending:
                raw = await asyncio.wait_for(request.read(),5)
                body = json.loads(raw)
                if not isinstance(body,dict):
                    return answer(400)
                data = json.dumps([auth[7:],body],separators=(",",":"),allow_nan=False).encode()
                if len(data)>24576:
                    return answer(413)
                code,result = await dispatch(data)
                if code==401:
                    attempts[remote] = (start,count+1)
                elif code==200:
                    attempts.pop(remote,None)
                return answer(code,json.dumps(result,allow_nan=False).encode())
        except (ValueError,TypeError,RecursionError):
            return answer(400)
        except (OSError,asyncio.TimeoutError):
            return answer(503)

    app = web.Application(client_max_size=16385)
    app.router.add_route("*","/{path:.*}",serve)
    return app


def tls(cert,key):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert,key)
    return ctx


if __name__=="__main__":
    base = Path(os.environ["CREDENTIALS_DIRECTORY"])
    settings = json.loads((base/"endpoint.json").read_text())
    context = tls(base/"fullchain.pem",base/"privkey.pem")
    web.run_app(app_for(settings),host="0.0.0.0",port=settings["port"],ssl_context=context,
                access_log=None,print=None,keepalive_timeout=15,shutdown_timeout=5)
