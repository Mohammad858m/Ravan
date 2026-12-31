#!/usr/bin/env python3
"""Interactive, local Ravan administration."""
import base64
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time

ROOT = Path("/etc/ravan")
CONFIG = ROOT/"config.json"
UNIT = "ravan.service"
PREFIX = "ravan://"
MODES = ("tcp","auto","game","speed","pulse","smart","latency")


FA = False


def tr(en,fa):
    return fa if FA else en


def port(n):
    n = int(n)
    if not 1 <= n <= 65535:
        raise ValueError("Port must be in 1..65535")
    return n


ENDPOINT = Path("/etc/ravan-public/endpoint.json")


def used_ports(c):
    return {c["tunnel"],*map(int,c["ports"]),*c["ports"].values()}


def check_panel_ports(c):
    reserved = {9380}
    if ENDPOINT.is_file():
        cfg = json.loads(ENDPOINT.read_text())
        reserved.add(port(cfg["port"]))
        if cfg["standalone"] and c["role"]=="iran" and ("80" in c["ports"] or c["tunnel"]==80):
            raise ValueError("TCP 80 reserved for HTTPS renewal")
    if reserved & used_ports(c):
        raise ValueError("Panel port reserved")


def mappings(raw):
    out = {}
    for part in raw.split(","):
        left,eq,right = part.strip().partition("=")
        a,dash,b = left.partition("-")
        start,end = port(a),port(b) if dash else port(a)
        if end<start or end-start>=64 or (dash and eq):
            raise ValueError("Use up to 64 ports. Only single ports support remapping.")
        for p in range(start,end+1):
            if str(p) in out or len(out)>=64:
                raise ValueError("Duplicate port or more than 64 ports")
            out[str(p)] = port(right.removeprefix("127.0.0.1:")) if eq else p
    return out


def validate(c):
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}",c["host"]) or c["host"].startswith("-"):
        raise ValueError("Use the Iran IPv4 address or a DNS name")
    if not 1<=c["pool"]<=64 or c["mode"] not in MODES:
        raise ValueError("Bad pool or profile")
    if not 1<=len(c["ports"])<=64 or str(port(c["tunnel"])) in c["ports"]:
        raise ValueError("Use a distinct tunnel port and 1..64 forwarded ports")
    if type(c["tunnel"])!=int or type(c["pool"])!=int:
        raise ValueError("Invalid integer")
    for k,v in c["ports"].items():
        if str(port(k))!=k or type(v)!=int or port(v)!=v:
            raise ValueError("Invalid forwarding rule")
    for k in ("token","pin"):
        if not re.fullmatch("[0-9a-f]{64}",c[k]):
            raise ValueError("Bad setup link")
    return c


def generate(folder,host,tunnel,ports,mode,pool):
    subprocess.run(["openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:P-256",
        "-nodes","-days","1825","-subj","/CN=ravan","-keyout",str(folder/"key.pem"),
        "-out",str(folder/"cert.pem")],check=True,stderr=subprocess.DEVNULL)
    cert = ssl.PEM_cert_to_DER_cert((folder/"cert.pem").read_text())
    return validate(dict(role="iran",host=host,tunnel=tunnel,ports=ports,mode=mode,pool=pool,
                         token=secrets.token_hex(32),pin=hashlib.sha256(cert).hexdigest()))


def link(c):
    data = {k:c[k] for k in ("host","tunnel","ports","mode","pool","token","pin")}
    return PREFIX+base64.urlsafe_b64encode(json.dumps(data,separators=(",",":")).encode()).decode()


def decode(s):
    if not s.startswith(PREFIX) or len(s)>8192:
        raise ValueError("Expected a private ravan:// link")
    c = json.loads(base64.b64decode(s[len(PREFIX):],altchars=b"-_",validate=True))
    c["role"] = "kharej"
    return validate(c)


def describe(c):
    print(f"\nReverse | {c['role']} | Iran {c['host']}:{c['tunnel']} | {c['mode']} | pool {c['pool']}")
    for p,d in c["ports"].items():
        print(f"  Iran :{p}   -->   Kharej 127.0.0.1:{d}  (3x-ui inbound)")
    print(tr("Tunnel and public ports use TCP","پورت‌های تونل و کاربر روی TCP") + (" + UDP" if c["mode"]!="tcp" else ""))


def preflight(c):
    if c["role"]=="iran":
        for p in [c["tunnel"],*map(int,c["ports"])]:
            for kind in ([socket.SOCK_STREAM,socket.SOCK_DGRAM] if c["mode"]!="tcp" else [socket.SOCK_STREAM]):
                with socket.socket(socket.AF_INET,kind) as s:
                    try:
                        s.bind(("0.0.0.0",p))
                    except OSError:
                        raise ValueError(f"Port {p} already in use ({kind.name})")
    else:
        for p in set(c["ports"].values()):
            with socket.socket() as s:
                s.settimeout(.5)
                if s.connect_ex(("127.0.0.1",p)):
                    print(f"Warning: no TCP inbound yet on 127.0.0.1:{p}")


def profile():
    print(tr("1 TCP only   2 Auto TCP+UDP   3 Game TCP+UDP   4 Speed TCP+UDP","۱ فقط TCP    ۲ خودکار    ۳ بازی    ۴ سرعت"))
    print(tr("5 Pulse (experimental) - shared reverse TLS trunks + early UDP copies for TCP","۵ پالس · اتصال اشتراکی با تحویل زودتر داده‌های کوچک"))
    print(tr("6 Smart - adaptive Pulse with automatic UDP policy","۶ هوشمند · انتخاب خودکار سیاست UDP"))
    print(tr("7 Latency - adaptive TLS connections, short frame priority and UDP racing","۷ تأخیر کم · انتخاب اتصال، اولویت بسته‌های کوچک و ارسال هم‌زمان UDP"))
    mode = MODES[int_choice(input(tr("Profile [6]: ","پروفایل [6] > ")) or "6")-1]
    pool = (int(input(tr("Persistent TLS trunks 1..64 [4]: ","تعداد اتصال پایدار از ۱ تا ۶۴ [4] > ")) or 4) if mode in ("pulse","smart","latency")
            else int(input(tr("Warm TCP connections 1..64 [8]: ","تعداد اتصال آماده از ۱ تا ۶۴ [8] > ")) or 8))
    return mode, pool


def int_choice(s):
    if s not in ("1","2","3","4","5","6","7"):
        raise ValueError("Choose 1..7")
    return int(s)


def change_profile(c):
    mode, pool = profile()
    updated = validate(dict(c,mode=mode,pool=pool))
    describe(updated)
    print(tr("Use matching settings on BOTH nodes. Restart disconnects active clients.","تنظیمات هر دو سرور باید هماهنگ باشد. راه‌اندازی مجدد کاربران را قطع می‌کند."))
    if mode != "tcp" and c["mode"] == "tcp":
        print(tr("This also exposes the mapped UDP ports. Check every destination first.","پورت‌های UDP هم باز می‌شوند. ابتدا همهٔ مقصدها را بررسی کنید."))
    if input(tr("Apply on this host and restart? [y/N] ","تنظیم و راه‌اندازی مجدد روی این سرور؟ [y/N] ")).lower() != "y":
        return
    previous = CONFIG.read_bytes()
    def write(data):
        with tempfile.NamedTemporaryFile(dir=ROOT,delete=False) as f:
            f.write(data)
        Path(f.name).replace(CONFIG)
    write((json.dumps(updated,indent=2)+"\n").encode())
    try:
        subprocess.run(["systemctl","restart",UNIT],check=True)
        time.sleep(1)
        subprocess.run(["systemctl","is-active",UNIT],check=True)
    except (OSError,subprocess.CalledProcessError,KeyboardInterrupt):
        write(previous)
        subprocess.run(["systemctl","restart",UNIT],check=False)
        raise
    print(tr("Local service restarted. Verify both nodes under Status.","سرویس اجرا شد. وضعیت هر دو سرور را بررسی کنید."))


def setup(iran):
    if CONFIG.exists():
        print(tr("Primary pair exists. Use Web panel to add another tunnel.","تونل اصلی وجود دارد. از پنل وب تونل جدید بسازید."))
        return
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        folder = Path(tmp)
        if iran:
            host = input(tr("Iran IPv4 / domain: ","آدرس IPv4 یا دامنهٔ سرور داخل > ")).strip()
            tunnel = port(input(tr("Reverse tunnel port [24443]: ","پورت تونل معکوس [24443] > ")) or 24443)
            ports = mappings(input(tr("Forwarded ports [443] (e.g. 443,8443=2096,9000-9002): ","پورت‌های فوروارد [443] مانند 443,8443=2096 > ")) or "443")
            mode, pool = profile()
            c = generate(folder,host,tunnel,ports,mode,pool)
        else:
            c = decode(getpass.getpass(tr("Paste private ravan:// link from Iran (hidden): ","لینک خصوصی سرور داخل را وارد کنید (مخفی) > ")).strip())
        check_panel_ports(c)
        describe(c)
        preflight(c)
        if input(tr("Create this reverse tunnel? [y/N] ","تونل ساخته شود؟ [y/N] ")).lower()!="y":
            return
        if iran:
            for name in ("key.pem","cert.pem"):
                (folder/name).replace(ROOT/name)
        else:
            # systemd loads the same named files on both roles. No Iran private key is copied.
            for name in ("key.pem","cert.pem"):
                (ROOT/name).write_text("unused on the dialer\n")
        CONFIG.write_text(json.dumps(c,indent=2)+"\n")
        CONFIG.chmod(0o600)
        subprocess.run(["systemctl","enable","--now",UNIT],check=True)
        time.sleep(1)
        subprocess.run(["systemctl","is-active",UNIT],check=True)
        if iran:
            print(tr("Private pairing link for Kharej only. Never publish it.\n","لینک خصوصی خارج را منتشر نکنید.\n")+link(c))
        else:
            print(tr("Service started. Verify the reverse connection in Status on Iran.","سرویس شروع شد. وضعیت را روی سرور داخل ببینید."))


def draw():
    import shutil
    width = shutil.get_terminal_size((86,28)).columns
    color = sys.stdout.isatty() and "NO_COLOR" not in os.environ
    def ink(s,ansi):
        return f"\033[{ansi}m{s}\033[0m" if color else s
    red = "1;38;5;203"
    grey = "38;5;109"
    white = "1;38;5;255"
    if width >= 53 and sys.stdout.encoding.lower().startswith("utf"):
        glyph = {
            "R":["11110","10001","11110","10100","10010","10001"],
            "A":["01110","10001","10001","11111","10001","10001"],
            "V":["10001","10001","10001","10001","01010","00100"],
            "N":["10001","11001","11001","10101","10011","10001"]}
        for y in range(6):
            row = "  ".join(glyph[c][y] for c in "RAVAN")
            print("  "+ink(row.replace("0"," ").replace("1","█") if width<70 else row.replace("0","  ").replace("1","██"),red))
        print("  "+ink("▀"*(33 if width<70 else 66),"38;5;88")+"  "+ink("RV",white))
    else:
        print(ink("  R A V A N",red))
    print(ink("  RAVAN   ",white)+ink("v0.6   ",red)+ink(tr("REVERSE TUNNEL  /  CONTROL","کنترل تونل معکوس"),grey))
    items = [
        ("PAIR",[(1,"Setup Iran","public ports and pairing link"),
                 (2,"Setup Kharej","connect to an Iran entry")]),
        ("MONITOR",[(3,"Status","local service and connections"),
                    (4,"Live logs","follow the service journal"),
                    (5,"Setup link","private link for the dialer"),
                    (11,"Private panel","temporary session over SSH"),
                    (13,"Public panel","HTTPS, custom port and random URL"),
                    (12,"Latency test","client TCP and tunnel RTT")]),
        ("MANAGE",[(6,"Restart","reconnect the primary tunnel"),(7,"Stop","stop forwarding"),
                  (8,"Start","bring the tunnel online"),(9,"Remove pair","delete primary credentials"),
                  (10,"Change profile","Latency, Smart, Pulse, Game, Speed, Auto, TCP"),
                  (0,"Exit","keep services running")])]
    if FA:
        items = [
            ("راه‌اندازی",[(1,"تنظیم داخل","ساخت لینک و انتخاب پورت"),(2,"تنظیم خارج","دریافت لینک خصوصی")]),
            ("پایش",[(3,"وضعیت","اتصال‌های تونل اصلی"),(4,"لاگ زنده","گزارش سرویس"),
                    (5,"لینک اتصال","مخصوص سرور خارج"),(11,"پنل خصوصی","نشست موقت با SSH"),
                    (13,"پنل عمومی","HTTPS با پورت دلخواه و مسیر تصادفی"),
                    (12,"تست تأخیر","پایش کاربر و مسیر سرورها")]),
            ("مدیریت",[(6,"راه‌اندازی مجدد","اتصال مجدد"),(7,"توقف","توقف تونل اصلی"),
                      (8,"شروع","فعال‌سازی تونل اصلی"),(9,"حذف تنظیمات","حذف کلیدهای تونل اصلی"),
                      (10,"تغییر پروفایل","انتخاب روش انتقال"),(0,"خروج","سرویس‌ها فعال می‌مانند")])]
    for title,rows in items:
        print(ink("  "+title+" "+"-"*max(4,min(width-4,67)-len(title)-1),grey))
        for k,label,hint in rows:
            print(ink(f"  {k:02d}  ",red)+ink(f"{label:<18}",white)+
                  (ink(hint[:width-26],grey) if width>=43 else ""))
    print(ink("  L   ",red)+ink(tr("فارسی","English"),white))


def latency():
    from panel import names, read_status, config
    nodes = names()
    if not nodes:
        print(tr("No local tunnel configured.","تونلی روی این سرور تنظیم نشده است."))
        return
    name = nodes[0] if len(nodes)==1 else input("Tunnel ("+", ".join(nodes)+"): ").strip()
    if name not in nodes:
        raise ValueError("Unknown tunnel")
    print(tr("Run v2rayNG Real Delay now. Values below are segment estimates in ms.","تست تأخیر واقعی را در گوشی بزنید. تأخیر هر بخش به میلی‌ثانیه است."))
    config_role = config(name)['role']
    for _ in range(10):
        sample = read_status(name)
        if not sample:
            print(tr("No fresh telemetry. Update and restart this tunnel.","اطلاعات تازه در دسترس نیست. تونل را به‌روز و مجدد اجرا کنید."))
            return
        response = sample.get("response_ms",{})
        queue = sample.get("queue_ms",{})
        print("Client TCP",sample.get("client_rtt") or "-", "| Trunks",sample.get("trunk_ms") or "-",
              "| UDP",sample.get("udp",{}).get("p50_ms","-"),
              "| TLS",sample.get("tls",{}).get("p50_ms","-"))
        print("Entry reply" if config_role=="iran" else "Inbound reply",
              response.get("p50","-"),"/",response.get("p95","-"),"ms (p50/p95), n =",response.get("n",0),
              "| Queue p95",queue.get("p95","-"),"ms")
        time.sleep(1)


def menu():
    global FA
    if os.geteuid()!=0:
        sys.exit("Run sudo ravan")
    os.umask(0o077)
    ROOT.mkdir(mode=0o700,exist_ok=True)
    language = ROOT/"language"
    FA = language.exists() and language.read_text().strip()=="fa"
    if sys.argv[1:2]==["public"]:
        from public_panel import manage
        try:
            return manage(sys.argv[2:])
        except (ValueError,OSError,KeyError,subprocess.SubprocessError) as exc:
            sys.exit(str(exc))
        except (KeyboardInterrupt,EOFError):
            sys.exit(1)
    if sys.argv[1:]==["panel"]:
        from panel import serve
        return serve()
    if sys.argv[1:]==["latency"]:
        return latency()
    while True:
        draw()
        try:
            key = input(tr("  Select > ","  انتخاب > ")).strip()
            if key.lower() in ("l","fa","en","فارسی"):
                FA = (not FA) if key.lower()=="l" else key.lower()!="en"
                language.write_text("fa" if FA else "en")
                continue
            if key in [f"{i:02d}" for i in range(10)]:
                key = str(int(key))
            if key=="13":
                from public_panel import manage
                manage([])
                continue
            if key=="11":
                from panel import serve
                serve()
                continue
            if key=="12":
                latency()
                continue
            if key=="0":
                break
            if key in ("1","2"):
                setup(key=="1")
                continue
            if not CONFIG.exists():
                print(tr("Pair this server first.","ابتدا این سرور را تنظیم کنید."))
                continue
            c = json.loads(CONFIG.read_text())
            if key=="3":
                describe(c)
                subprocess.run(["systemctl","is-active",UNIT])
                subprocess.run(["journalctl","--no-pager","-u",UNIT,"-n","4","-o","cat"])
                if c["role"]=="kharej":
                    preflight(c)
            elif key=="10":
                change_profile(c)
            elif key=="4":
                subprocess.run(["journalctl","-fu",UNIT,"-n","15","-o","cat"])
            elif key=="5" and c["role"]=="iran":
                print(tr("Private pairing link\n","لینک خصوصی اتصال\n")+link(c))
            elif key in ("6","7","8"):
                subprocess.run(["systemctl",{"6":"restart","7":"stop","8":"start"}[key],UNIT],check=True)
            elif key=="9" and input(tr("Stop service and erase this pair? Type REMOVE: ","برای توقف سرویس و حذف تنظیمات، REMOVE را تایپ کنید > "))=="REMOVE":
                subprocess.run(["systemctl","disable","--now",UNIT],check=True)
                for name in ("config.json","key.pem","cert.pem"):
                    (ROOT/name).unlink(missing_ok=True)
        except EOFError:
            return
        except KeyboardInterrupt:
            print()
        except (KeyError,ValueError,OSError,TypeError,AttributeError,subprocess.SubprocessError) as e:
            print(tr("Setup error:","خطا در تنظیمات"),e)


if __name__=="__main__":
    sys.modules["menu"] = sys.modules[__name__]
    menu()
