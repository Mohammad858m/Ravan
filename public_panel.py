"""Optional public HTTPS panel. Only the local socket controller performs privileged operations."""
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import subprocess
import sys
import time

import menu
import panel
from menu import tr

BASE = menu.ENDPOINT.parent
ENV = Path("/opt/ravan-public-env")
WEB = "ravan-public.service"
TIMER = "ravan-renew.timer"
ACME = BASE/"acme"
CERT = ACME/"live"/"ravan-ip"


def run(*args):
    subprocess.run(args,check=True)


def settings():
    return json.loads(menu.ENDPOINT.read_text())


def handle_rpc(data):
    try:
        key,body = json.loads(data)
        if not (isinstance(key,str) and re.fullmatch(r"[A-Za-z0-9_-]{43}",key)
                and secrets.compare_digest(key.encode(),(BASE/"login").read_bytes())):
            return 401,{}
        if not isinstance(body,dict):
            return 400,{}
        return 200,panel.handle(body)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        return 400,{}
    except (OSError,subprocess.SubprocessError):
        return 409,{}


def controller():
    if os.environ.get("LISTEN_PID")!=str(os.getpid()) or os.environ.get("LISTEN_FDS")!="1":
        raise ValueError("Use ravan-admin.socket")
    with socket.socket(fileno=3) as listener:
        while True:
            conn,_ = listener.accept()
            with conn:
                try:
                    conn.settimeout(4)
                    with conn.makefile("rb") as stream:
                        line = stream.readline(24577)
                    if line.endswith(b"\n"):
                        reply = json.dumps(handle_rpc(line),allow_nan=False).encode()
                        conn.sendall(reply+b"\n")
                except (OSError,ValueError,RecursionError):
                    continue


def prepare():
    import grp
    try:
        grp.getgrnam("ravan-admin")
    except KeyError:
        run("groupadd","--system","ravan-admin")
    mask = os.umask(0o022)
    try:
        make = ["/usr/bin/python3","-m","venv",str(ENV)]
        if not (ENV/"bin/pip").exists() and subprocess.run(make).returncode:
            run("apt-get","update")
            run("apt-get","install","-y","--no-install-recommends","python3-venv","ca-certificates")
            run(*make)
        run(ENV/"bin/python","-m","pip","install","--disable-pip-version-check","--upgrade",
            "aiohttp>=3.13,<4","certbot>=5.4,<6")
    finally:
        os.umask(mask)


def certbot(*args):
    run(ENV/"bin/certbot",*args,"--non-interactive","--config-dir",ACME,
        "--work-dir","/var/lib/ravan-acme","--logs-dir","/var/log/ravan-acme")


def install_cert(ip):
    chain,key = CERT/"fullchain.pem",CERT/"privkey.pem"
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(chain,key)
    run("openssl","verify","-purpose","sslserver","-verify_ip",ip,"-untrusted",chain,chain)
    changed = False
    for path in (chain,key):
        out = BASE/path.name
        data = path.read_bytes()
        if not out.exists() or out.read_bytes()!=data:
            panel.save(out,data)
            changed = True
    return changed


def renew():
    certbot("renew","--cert-name","ravan-ip","--quiet")
    if install_cert(settings()["ip"]):
        run("systemctl","try-restart",WEB)


def validate_port(port):
    if not 1024<=port<=65535 or port==9380:
        raise ValueError("Choose a port in 1024..65535 other than 9380")
    for name in panel.names():
        if port in menu.used_ports(panel.config(name)):
            raise ValueError(f"Port reserved by {name}")
    with socket.socket() as sock:
        sock.bind(("0.0.0.0",port))


def credentials(ip,port,standalone):
    data = dict(ip=ip,port=port,path=secrets.token_urlsafe(24),standalone=standalone)
    panel.save(BASE/"login",secrets.token_urlsafe(32).encode())
    panel.save(menu.ENDPOINT,json.dumps(data).encode())


def show():
    c = settings()
    print(f"\nhttps://{c['ip']}:{c['port']}/{c['path']}/")
    print(tr("Admin key (keep private)","کلید مدیریت را خصوصی نگه دارید"),(BASE/"login").read_text())


def probe():
    c = settings()
    ctx = ssl.create_default_context()
    for _ in range(20):
        try:
            with socket.create_connection(("127.0.0.1",c["port"]),timeout=2) as conn:
                with ctx.wrap_socket(conn,server_hostname=c["ip"]) as tls:
                    req = f"GET /{c['path']}/ HTTP/1.1\r\nHost: {c['ip']}:{c['port']}\r\nConnection: close\r\n\r\n"
                    tls.sendall(req.encode())
                    if tls.recv(128).startswith(b"HTTP/1.1 200"):
                        return
        except OSError:
            pass
        time.sleep(.3)
    raise OSError("HTTPS check failed. See sudo journalctl -u ravan-public -n 30")


def start():
    run("systemctl","daemon-reload")
    run("systemctl","enable",WEB,TIMER)
    run("systemctl","start",TIMER)
    run("systemctl","restart",WEB)
    probe()
    show()


def setup():
    ip = ipaddress.IPv4Address(input(tr("Public IPv4 of this server > ","آی‌پی عمومی همین سرور > ")).strip())
    if not ip.is_global or ip.is_multicast:
        raise ValueError("Use a public IPv4 address")
    port = int(input(tr("Panel TCP port [9443] > ","پورت پنل [9443] > ")).strip() or 9443)
    validate_port(port)
    print(tr("Allow TCP 80 for HTTP validation and renewals. Allow the panel port from trusted IPs.",
             "پورت ۸۰ را برای صدور و تمدید باز کنید. پورت پنل را به آی‌پی‌های مورد اعتماد محدود کنید."))
    root = input(tr("Existing HTTP webroot for this IP [Enter if port 80 is free] > ",
                    "پوشهٔ وب‌سرور این آی‌پی [اگر پورت ۸۰ آزاد است Enter بزنید] > ")).strip()
    if root:
        if not Path(root).is_absolute() or not Path(root).is_dir():
            raise ValueError("Use the absolute path of the existing HTTP webroot")
        auth = ["--webroot","--webroot-path",root]
    else:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            try:
                sock.bind(("0.0.0.0",80))
            except OSError as exc:
                raise ValueError("TCP 80 busy. Use the existing HTTP webroot.") from exc
        auth = ["--standalone"]
    print(tr("Installs Certbot and aiohttp. The certificate publicly lists this IP.",
             "بسته‌های Certbot و aiohttp نصب می‌شوند. آی‌پی در گواهی عمومی ثبت می‌شود."))
    print("https://letsencrypt.org/repository/")
    if input(tr("Accept the Let's Encrypt Subscriber Agreement and enable public HTTPS? [y/N] ",
                "قرارداد Let’s Encrypt را می‌پذیرید و پنل عمومی فعال شود؟ [y/N] ")).strip().lower()!="y":
        return
    prepare()
    certbot("certonly","--agree-tos","--register-unsafely-without-email","--cert-name","ravan-ip",
            "--preferred-profile","shortlived","--ip-address",str(ip),*auth)
    install_cert(str(ip))
    credentials(str(ip),port,not root)
    start()


def manage(args):
    if os.geteuid()!=0:
        raise PermissionError("Use sudo ravan public")
    os.umask(0o077)
    BASE.mkdir(mode=0o700,exist_ok=True)
    if not args:
        if not menu.ENDPOINT.exists():
            return setup()
        choices = ["show","rotate","off","on","port"]
        print(tr("1 Show access   2 Rotate URL + key   3 Disable   4 Enable   5 Change port",
                 "۱ نمایش آدرس و کلید   ۲ تعویض هر دو   ۳ توقف   ۴ فعال‌سازی   ۵ تغییر پورت"))
        choice = input("> ").strip()
        if choice not in ("1","2","3","4","5"):
            return
        args = [choices[int(choice)-1]]
    if args==["off"]:
        run("systemctl","disable","--now",WEB,TIMER)
        run("systemctl","stop","ravan-admin.socket","ravan-admin.service")
        return
    if not menu.ENDPOINT.exists():
        raise ValueError("Run sudo ravan public first")
    c = settings()
    if args==["on"]:
        renew()
        return start()
    if subprocess.run(["systemctl","is-active","--quiet",WEB]).returncode:
        raise ValueError("Panel inactive. Run sudo ravan public on")
    if args==["rotate"]:
        credentials(c["ip"],c["port"],c["standalone"])
        run("systemctl","restart",WEB)
    elif args==["port"]:
        port = int(input(tr("New TCP port > ","پورت جدید > ")))
        validate_port(port)
        c["port"] = port
        panel.save(menu.ENDPOINT,json.dumps(c).encode())
        run("systemctl","restart",WEB)
    elif args!=["show"]:
        raise ValueError("sudo ravan public [show|rotate|off|on|port]")
    probe()
    show()


if __name__=="__main__":
    os.umask(0o077)
    {"controller":controller,"renew":renew}[sys.argv[1]]()
