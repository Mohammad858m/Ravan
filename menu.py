#!/usr/bin/env python3
"""Interactive, single-pair Ravan administration."""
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
MODES = ("tcp","auto","game","speed","pulse")


def port(n):
    n = int(n)
    if not 1 <= n <= 65535:
        raise ValueError("Port must be in 1..65535")
    return n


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
    print("Tunnel and public ports use TCP" + (" + UDP" if c["mode"]!="tcp" else ""))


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
    print("1 TCP only   2 Auto TCP+UDP   3 Game TCP+UDP   4 Speed TCP+UDP")
    print("5 Pulse (experimental) - shared reverse TLS trunks + early UDP copies for TCP")
    mode = MODES[int_choice(input("Profile [5]: ") or "5")-1]
    pool = (int(input("Persistent TLS trunks 1..64 [4]: ") or 4) if mode=="pulse"
            else int(input("Warm TCP connections 1..64 [8]: ") or 8))
    return mode, pool


def int_choice(s):
    if s not in ("1","2","3","4","5"):
        raise ValueError("Choose 1..5")
    return int(s)


def change_profile(c):
    mode, pool = profile()
    updated = validate(dict(c,mode=mode,pool=pool))
    describe(updated)
    print("Use matching settings on BOTH nodes. Restart disconnects active clients.")
    if mode != "tcp" and c["mode"] == "tcp":
        print("This also exposes the mapped UDP ports. Check every destination first.")
    if input("Apply on this host and restart? [y/N] ").lower() != "y":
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
    print("Local service restarted. Verify both nodes under Status.")


def setup(iran):
    if CONFIG.exists():
        print("One pair is supported. Remove the existing configuration before pairing again.")
        return
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        folder = Path(tmp)
        if iran:
            host = input("Iran IPv4 / domain: ").strip()
            tunnel = port(input("Reverse tunnel port [24443]: ") or 24443)
            ports = mappings(input("Forwarded ports [443] (e.g. 443,8443=2096,9000-9002): ") or "443")
            mode, pool = profile()
            c = generate(folder,host,tunnel,ports,mode,pool)
        else:
            c = decode(getpass.getpass("Paste private ravan:// link from Iran (hidden): ").strip())
        describe(c)
        preflight(c)
        if input("Create this reverse tunnel? [y/N] ").lower()!="y":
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
            print("Private pairing link for Kharej only. Never publish it.\n"+link(c))
        else:
            print("Service started. Verify the reverse connection in Status on Iran.")


def menu():
    if os.geteuid()!=0:
        sys.exit("Run sudo ravan")
    os.umask(0o077)
    ROOT.mkdir(mode=0o700,exist_ok=True)
    while True:
        print("\n   R A V A N    /    Reverse tunnel    0.2 preview")
        print("1 Setup Iran       2 Setup Kharej       3 Status & path quality")
        print("4 Live logs        5 Show setup link    6 Restart")
        print("7 Stop             8 Start              9 Remove pair")
        print("10 Change profile & restart             0 Exit")
        try:
            key = input("Select: ").strip()
            if key=="0":
                break
            if key in ("1","2"):
                setup(key=="1")
                continue
            if not CONFIG.exists():
                print("Pair this server first.")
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
                print("Private pairing link\n"+link(c))
            elif key in ("6","7","8"):
                subprocess.run(["systemctl",{"6":"restart","7":"stop","8":"start"}[key],UNIT],check=True)
            elif key=="9" and input("Stop service and erase this pair? Type REMOVE: ")=="REMOVE":
                subprocess.run(["systemctl","disable","--now",UNIT],check=True)
                for name in ("config.json","key.pem","cert.pem"):
                    (ROOT/name).unlink(missing_ok=True)
        except EOFError:
            return
        except KeyboardInterrupt:
            print()
        except (KeyError,ValueError,OSError,TypeError,AttributeError,subprocess.CalledProcessError) as e:
            print("Setup error:",e)


if __name__=="__main__":
    menu()
