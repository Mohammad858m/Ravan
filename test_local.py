"""Run inside an isolated Linux network namespace. No external hosts are used."""
import asyncio as aio
from pathlib import Path
import json
import os
import socket
import subprocess
import tempfile
import time
import secrets
import sys

from game import endpoint, Window
from ravan import Tunnel
from menu import generate, link, decode, mappings

HOME, AWAY = "127.0.0.2","127.0.0.1"


async def echo(r,w):
    try:
        while data:=await r.read(65536):
            w.write(data)
            await w.drain()
    except ConnectionResetError:
        # The local V2Ray subprocess can be stopped after the byte checks.
        pass
    finally:
        w.close()


def v2ray(core,folder):
    key = secrets.token_urlsafe(32)
    auth = dict(method="aes-128-gcm",password=key)
    server = dict(inbounds=[dict(listen=AWAY,port=18081,protocol="shadowsocks",
        settings=dict(network="tcp,udp",**auth))],outbounds=[dict(protocol="freedom")])
    client = dict(inbounds=[dict(listen=AWAY,port=18082,protocol="dokodemo-door",
        settings=dict(address=AWAY,port=18080,network="tcp,udp"))],outbounds=[
        dict(protocol="shadowsocks",settings=dict(servers=[dict(address=HOME,port=18081,**auth)]))])
    children = []
    for i,config in enumerate([server,client]):
        path = folder/f"test{i}.json"
        path.write_text(json.dumps(config))
        subprocess.run([core,"test","-c",str(path)],check=True,stdout=subprocess.DEVNULL)
        children.append(subprocess.Popen([core,"run","-c",str(path)],stdout=subprocess.DEVNULL))
    return children


async def roundtrip(addr,size=90):
    s = socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    s.setblocking(False)
    s.connect(addr)
    try:
        data = os.urandom(size)
        s.send(data)
        loop = aio.get_running_loop()
        assert await aio.wait_for(loop.sock_recv(s,65535),2)==data
        await aio.sleep(.05)
        try:
            s.recv(65535)
            raise AssertionError("duplicate delivered")
        except BlockingIOError:
            pass
    finally:
        s.close()


async def verify(folder,core):
    w = Window()
    assert all(w.accept(i) for i in [2,1,300,299])
    assert not any(w.accept(i) for i in [0,1,2,299,300])
    assert mappings("1234,443=8443,9110-9111")["443"]==8443
    cfg = generate(folder,HOME,25443,mappings("18083=18080,18081"),"game",4)
    iran,abroad = Tunnel(cfg,folder),Tunnel(decode(link(cfg)),folder)
    server = await aio.start_server(echo,AWAY,18080)
    seen = []
    def got(b,a):
        seen.append((b,a))
        udp.sendto(b,a)
    udp = await endpoint(got,(AWAY,18080))
    await iran.start(HOME)
    await abroad.start()
    await aio.sleep(1.8)
    assert iran.ready.qsize()==4 and iran.udp.native and abroad.udp.native,iran.status()
    addr = HOME,18083
    r,w = await aio.open_connection(*addr)
    buf = os.urandom(1024*1024)
    t = time.monotonic()
    for _ in range(16):
        w.write(buf)
        await w.drain()
        assert await aio.wait_for(r.readexactly(len(buf)),5)==buf
    print("16 MiB TCP echo, payload Mbps",round(16*len(buf)*8/(time.monotonic()-t)/1e6,1))
    await roundtrip(addr)
    assert len(seen)==1,seen
    assert iran.udp.stats["duplicate"]>=1
    await roundtrip(addr,1300)
    await aio.gather(*(roundtrip(addr) for _ in range(24)))
    assert len(seen)==26 and iran.ready.qsize()==4
    print("UDP race, oversize fallback, 24 concurrent flows and independent TCP pool OK")
    sock = socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    sock.setblocking(False)
    sock.connect(addr)
    async def check(payload):
        sock.send(payload)
        assert await aio.wait_for(aio.get_running_loop().sock_recv(sock,100),1)==payload
        w.write(payload)
        assert await aio.wait_for(r.readexactly(len(payload)),1)==payload
    await check(b"before")
    old = seen[-1][1]
    initial = iran.udp.udp.sendto,abroad.udp.udp.sendto
    iran.udp.udp.sendto = abroad.udp.udp.sendto = lambda *a: None
    await check(b"during")
    await aio.sleep(2.2)
    assert not iran.udp.native and not abroad.udp.native
    await check(b"fallback")
    iran.udp.udp.sendto,abroad.udp.udp.sendto = initial
    await aio.sleep(2)
    assert iran.udp.native and abroad.udp.native
    await check(b"restored")
    assert seen[-1][1]==old and len(seen)==30
    print("UDP blackout, TLS fallback and recovery on same UDP mapping and TCP connection OK")
    sock.close()
    w.write_eof()
    assert await aio.wait_for(r.read(),2)==b""
    w.close()
    if core:
        procs = v2ray(core,folder)
        try:
            await aio.sleep(.7)
            await roundtrip((AWAY,18082))
            r,w = await aio.open_connection(AWAY,18082)
            w.write(buf)
            assert await aio.wait_for(r.readexactly(len(buf)),5)==buf
            w.close()
            print("V2Ray Shadowsocks client + inbound over reverse TCP and UDP OK")
        finally:
            for proc in procs:
                proc.terminate()
                proc.wait(timeout=4)
    udp.close()
    server.close()
    print("PASS",iran.status())


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        aio.run(verify(Path(tmp),sys.argv[1] if len(sys.argv)>1 else None))
