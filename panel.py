"""Local, temporary Ravan admin console. No public bind or permanent login."""
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import menu

EXTRA = Path("/etc/ravan-pairs")
RUNTIME = Path("/run")
HERE = Path(__file__).resolve().parent
LOCK = threading.RLock()
ASSETS = {"/geist.woff2":("geist.woff2","font/woff2"),
          "/geist-mono.woff2":("geist-mono.woff2","font/woff2"),
          "/":("panel.html","text/html"),"/app.js":("panel.js","text/javascript"),
          "/app.css":("panel.css","text/css")}


def folder(name):
    if not isinstance(name,str) or not re.fullmatch("[a-z][a-z0-9-]{0,23}",name):
        raise ValueError("Invalid name")
    return menu.ROOT if name=="main" else EXTRA/name


def service(name):
    folder(name)
    return "ravan.service" if name=="main" else f"ravan@{name}.service"


def control(name,action):
    if action not in ("enable","disable","start","stop","restart","is-active"):
        raise ValueError("Unknown service action")
    cmd = ["systemctl",action]
    if action in ("enable","disable"):
        cmd.append("--now")
    subprocess.run(cmd+[service(name)],check=True,timeout=25,stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def read_status(name):
    folder(name)
    path = RUNTIME/("ravan-main" if name=="main" else "ravan-"+name)/"status.json"
    try:
        fd = os.open(path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0))
        with os.fdopen(fd,"rb") as f:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return {}
            data = json.loads(f.read(16384))
        if isinstance(data,dict) and -2 <= time.time()-data["ts"] < 6:
            return data
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return {}


def names():
    out = ["main"] if (menu.ROOT/"config.json").is_file() else []
    if EXTRA.is_dir():
        out.extend(sorted(p.name for p in EXTRA.iterdir() if p.name!="main" and
                          re.fullmatch("[a-z][a-z0-9-]{0,23}",p.name)
                          and (p/"config.json").is_file()))
    return out


def config(name):
    return menu.validate(json.loads((folder(name)/"config.json").read_text()))


def public(c):
    return {key:c[key] for key in ("role","host","tunnel","mode","pool","ports")}


def save(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data)
    Path(f.name).replace(path)


def confirm_running(name):
    time.sleep(1)
    control(name,"is-active")


def create(name,body):
    dest = folder(name)
    if name in names() or len(names())>=24:
        raise ValueError("Name in use or tunnel limit reached")
    dest.mkdir(mode=0o700,parents=True,exist_ok=True)
    if any((dest/p).exists() for p in ("config.json","cert.pem","key.pem")):
        raise ValueError("Configuration already exists")
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        d = Path(tmp)
        if body["role"]=="iran":
            c = menu.generate(d,body["host"],int(body["tunnel"]),menu.mappings(body["ports"]),
                              body["mode"],int(body["pool"]))
            menu.preflight(c)
        elif body["role"]=="kharej":
            c = menu.decode(body["link"].strip())
            if body.get("approved")!=public(c):
                raise ValueError("Review the pairing destinations first")
            for p in ("key.pem","cert.pem"):
                (d/p).write_text("unused on the dialer\n")
        else:
            raise ValueError("Unknown role")
        if 9380 in c["ports"].values() or "9380" in c["ports"] or c["tunnel"]==9380:
            raise ValueError("Panel port reserved")
        for p in ("key.pem","cert.pem"):
            (d/p).replace(dest/p)
        save(dest/"config.json",json.dumps(c).encode())
    control(name,"enable")
    confirm_running(name)
    return {"link":menu.link(c)} if c["role"]=="iran" else {}


def edit(name,c,body):
    update = menu.validate(dict(c,tunnel=int(body["tunnel"]),mode=body["mode"],
                                pool=int(body["pool"]),ports=menu.mappings(body["ports"])))
    if 9380 in update["ports"].values() or "9380" in update["ports"] or update["tunnel"]==9380:
        raise ValueError("Panel port reserved")
    path = folder(name)/"config.json"
    previous = path.read_bytes()
    save(path,json.dumps(update).encode())
    try:
        control(name,"restart")
        confirm_running(name)
    except (OSError,subprocess.SubprocessError):
        save(path,previous)
        control(name,"restart")
        raise
    return {}


def handle(body):
    action = body["action"]
    if action=="list":
        return {"nodes":[dict(public(config(n)),name=n,stats=read_status(n)) for n in names()]}
    if action=="preview":
        return public(menu.decode(body["link"].strip()))
    name = body["name"]
    directory = folder(name)
    if action=="create":
        return create(name,body)
    c = config(name)
    if action=="pairing" and c["role"]=="iran":
        return {"link":menu.link(c)}
    if action in ("start","stop","restart"):
        control(name,action)
        return {}
    if action=="edit":
        return edit(name,c,body)
    if action=="remove" and body.get("confirm")==name:
        control(name,"disable")
        for file in ("config.json","key.pem","cert.pem"):
            (directory/file).unlink(missing_ok=True)
        return {}
    raise ValueError("Invalid action")


class Handler(BaseHTTPRequestHandler):
    server_version = "Ravan"
    sys_version = ""

    def log_message(self,*args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def reply(self,status,data,kind="application/json"):
        if not isinstance(data,bytes):
            data = json.dumps(data,allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",kind+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; object-src 'none'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'; "
                         "style-src 'self' 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        h = self.headers.get("Host","")
        return bool(re.fullmatch(r"(127\.0\.0\.1|localhost):[0-9]{1,5}",h)
                    and self.headers.get("Origin","http://"+h)=="http://"+h)

    def do_GET(self):
        if self.path=="/favicon.ico":
            return self.reply(204,b"")
        if not self.allowed() or self.path not in ASSETS:
            return self.reply(404,{})
        file,kind = ASSETS[self.path]
        self.reply(200,(HERE/file).read_bytes(),kind)

    def do_POST(self):
        if not self.allowed() or self.path!="/api" or self.headers.get_content_type()!="application/json":
            return self.reply(403,{})
        now = time.monotonic()
        provided = self.headers.get("Authorization","").encode()
        if not secrets.compare_digest(provided,b"Bearer "+self.server.secret.encode()):
            with LOCK:
                while self.server.failed and self.server.failed[0]<now-60:
                    self.server.failed.popleft()
                if len(self.server.failed)>=12:
                    return self.reply(429,{})
                self.server.failed.append(now)
            return self.reply(401,{})
        try:
            length = int(self.headers.get("Content-Length","0"))
            if not 0<length<=16384:
                return self.reply(413,{})
            body = json.loads(self.rfile.read(length))
            with LOCK:
                data = handle(body)
            self.reply(200,data)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
            self.reply(400,{"error":"invalid"})
        except (OSError,subprocess.SubprocessError):
            self.reply(409,{"error":"service"})


def make_server(port=9380):
    http = ThreadingHTTPServer(("127.0.0.1",port),Handler)
    http.secret = secrets.token_urlsafe(24)
    http.failed = deque()
    http.timeout = 1
    return http


def serve():
    if os.geteuid()!=0:
        raise PermissionError("Use sudo ravan panel")
    os.umask(0o077)
    with make_server() as http:
        print("\nRAVAN  /  Private console  /  2 hours")
        print("SSH local forward: 127.0.0.1:9380 -> remote 127.0.0.1:9380")
        print("Open http://127.0.0.1:9380 in your local browser")
        print("Private session key (do not share):",http.secret)
        print("Ctrl+C closes the panel only. Tunnels keep running.")
        end = time.monotonic()+7200
        try:
            while time.monotonic()<end:
                http.handle_request()
        except KeyboardInterrupt:
            pass
