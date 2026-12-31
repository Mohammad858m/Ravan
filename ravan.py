#!/usr/bin/env python3
"""Ravan reverse tunnel. The foreign side initiates every inter-server session."""
import asyncio as aio
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import struct
import sys
import time

from game import Game
from pulse import Pulse
from monitor import Meter, publish, tcp_rtt

ERRORS = (OSError, TimeoutError, aio.IncompleteReadError, aio.TimeoutError)
LOCAL = "127.0.0.1"


def tune(w):
    s = w.get_extra_info("socket")
    s.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
    s.setsockopt(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)
    for key,value in (("TCP_KEEPIDLE",15),("TCP_KEEPINTVL",4),("TCP_KEEPCNT",3)):
        if hasattr(socket,key):
            s.setsockopt(socket.IPPROTO_TCP,getattr(socket,key),value)


async def pipe(local, link, meter):
    """Two-byte lengths allow independent half-closes across a TLS socket."""
    lr,lw = local
    r,w = link
    tune(lw)
    started = None
    responded = False

    def observe(local):
        nonlocal started,responded
        if responded:
            return
        if local==meter.iran:
            if started is None:
                started = time.monotonic()
        else:
            responded = True
            if started is not None:
                meter.response.add(time.monotonic()-started)

    async def up():
        while True:
            data = await lr.read(65535)
            if data:
                observe(True)
            meter.local_read(len(data))
            w.write(struct.pack("!H",len(data))+data)
            await w.drain()
            if not data:
                return

    async def down():
        while True:
            n = int.from_bytes(await r.readexactly(2),"big")
            if not n:
                lw.write_eof()
                return
            data = await r.readexactly(n)
            observe(False)
            lw.write(data)
            meter.remote_read(n)
            await lw.drain()

    tasks = [aio.create_task(up()),aio.create_task(down())]
    try:
        done,_ = await aio.wait(tasks,return_when=aio.FIRST_COMPLETED)
        for t in done:
            t.result()
        await aio.wait_for(aio.gather(*tasks),60)
    finally:
        for t in tasks:
            t.cancel()
        await aio.gather(*tasks,return_exceptions=True)


class Tunnel:
    def __init__(self,c,base):
        self.c,self.base = c,base
        self.iran = c["role"]=="iran"
        self.ports = {int(k):v for k,v in c["ports"].items()}
        self.udp = Game(c) if c["mode"]!="tcp" else None
        self.meter = Meter(self.iran)
        if self.udp:
            self.udp.meter = self.meter
        self.pulse = Pulse(self.iran, self.ports, self.udp) if c["mode"] in ("pulse","smart","latency") else None
        self.hello = b"RV3L" if c["mode"]=="latency" else b"RV2P"
        self.token = bytes.fromhex(c["token"])
        self.ready = aio.Queue(maxsize=c["pool"]*2)
        self.active = self.failed = self.waiting = 0
        self.servers = []
        self.tasks = set()
        if self.iran:
            self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.ctx.load_cert_chain(base/"cert.pem",base/"key.pem")
        else:
            self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            # Authenticate the paired certificate by its exact SHA-256 pin before writing.
            self.ctx.check_hostname = False
            self.ctx.verify_mode = ssl.CERT_NONE
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_3

    def spawn(self,coro):
        task = aio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def incoming(self,r,w):
        pooled = False
        try:
            tune(w)
            hello = await aio.wait_for(r.readexactly(36),6)
            if not secrets.compare_digest(hello[4:],self.token):
                return
            if hello[:4]==b"RV1G" and self.udp:
                await self.udp.session(r,w)
            elif hello[:4]==self.hello and self.pulse:
                if len(self.pulse.trunks) < self.c["pool"] * 2:
                    await self.pulse.attach(r,w)
            elif hello[:4]==b"RV1T" and not self.pulse and not self.ready.full():
                self.ready.put_nowait((r,w))
                pooled = True
        except ERRORS:
            pass
        finally:
            if not pooled:
                w.close()

    async def forward(self,port,r,w):
        addr = w.get_extra_info("peername")[0]
        self.meter.join(w)
        try:
            await self.serve_client(port,r,w)
        finally:
            self.meter.leave(w,addr)

    async def serve_client(self,port,r,w):
        if self.pulse:
            return await self.pulse.forward(port,r,w)
        other = None
        if self.waiting>=256 or self.active>=2048:
            w.close()
            return
        self.waiting += 1
        try:
            try:
                until = time.monotonic()+3
                while True:
                    tr,tw = await aio.wait_for(self.ready.get(),until-time.monotonic())
                    if not tr.at_eof() and not tw.is_closing() and not tr.exception():
                        other = tw
                        break
                    tw.close()
            finally:
                self.waiting -= 1
            tw.write(struct.pack("!H",port))
            self.active += 1
            try:
                await pipe((r,w),(tr,tw),self.meter)
            finally:
                self.active -= 1
        except ERRORS:
            self.failed += 1
        finally:
            if other:
                other.close()
            w.close()

    async def transfer(self,port,r,w):
        lw = None
        self.active += 1
        try:
            lr,lw = await aio.wait_for(aio.open_connection(LOCAL,self.ports[port]),4)
            await pipe((lr,lw),(r,w),self.meter)
        except ERRORS:
            self.failed += 1
        finally:
            self.active -= 1
            w.close()
            if lw:
                lw.close()

    async def dial(self,is_game):
        delay = .4
        while True:
            w = None
            try:
                r,w = await aio.wait_for(aio.open_connection(self.c["host"],self.c["tunnel"],
                    family=socket.AF_INET,ssl=self.ctx,server_hostname=self.c["host"]),8)
                tune(w)
                cert = w.get_extra_info("ssl_object").getpeercert(binary_form=True)
                if not secrets.compare_digest(hashlib.sha256(cert).hexdigest(),self.c["pin"]):
                    raise OSError("certificate mismatch")
                w.write((b"RV1G" if is_game else self.hello if self.pulse else b"RV1T")+self.token)
                await w.drain()
                if is_game:
                    await self.udp.session(r,w)
                elif self.pulse:
                    await self.pulse.attach(r,w)
                else:
                    port = int.from_bytes(await r.readexactly(2),"big")
                    if port not in self.ports or self.active>=2048:
                        raise OSError("invalid request or capacity reached")
                    self.spawn(self.transfer(port,r,w))
                    w = None
                    delay = .4
                    continue
            except ERRORS:
                self.failed += 1
            finally:
                if w:
                    w.close()
            await aio.sleep(delay+secrets.randbelow(200)/1000)
            delay = min(5,delay*1.7)

    async def start(self,bind="0.0.0.0"):
        if self.udp:
            await self.udp.start(bind)
        if self.iran:
            self.servers.append(await aio.start_server(self.incoming,bind,self.c["tunnel"],
                ssl=self.ctx,ssl_handshake_timeout=5,backlog=512))
            for port in self.ports:
                self.servers.append(await aio.start_server(
                    lambda r,w,p=port:self.forward(p,r,w),bind,port,backlog=512))
        else:
            for _ in range(self.c["pool"]):
                self.spawn(self.dial(False))
            if self.udp:
                self.spawn(self.dial(True))

    def status(self):
        rtts = []
        if self.iran:
            for _ in range(self.ready.qsize()):
                r,w = self.ready.get_nowait()
                if r.at_eof() or w.is_closing() or r.exception():
                    w.close()
                else:
                    self.ready.put_nowait((r,w))
                    ms = tcp_rtt(w)
                    if ms is not None:
                        rtts.append(ms)
        if self.pulse:
            return dict(role=self.c["role"],mode=self.c["mode"],trunks=len(self.pulse.trunks),
                        trunk_ms=self.pulse.times(),
                        queue_ms=self.pulse.waits.report(),
                        queued_bytes=sum(t.scheduler.queued+t.writer.transport.get_write_buffer_size()
                                         for t in self.pulse.trunks if t.scheduler),
                        active_tcp=len(self.pulse.streams),errors=self.failed,**self.udp.status())
        return dict(role=self.c["role"],trunk_ms=rtts,active_tcp=self.active,errors=self.failed,
                    warm=self.ready.qsize() if self.iran else None,
                    **(self.udp.status() if self.udp else {}))


async def run(path):
    t = Tunnel(json.loads(path.read_text()),path.parent)
    await t.start()
    tick = 0
    while True:
        snapshot = dict(t.status(), **t.meter.report(t.udp))
        payload = json.dumps(snapshot)
        publish(payload)
        if tick % 5 == 0:
            print(payload,flush=True)
        tick += 1
        await aio.sleep(1)


if __name__=="__main__":
    os.umask(0o077)
    aio.run(run(Path(sys.argv[1])))
