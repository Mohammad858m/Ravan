"""Ravan game lane. One association per peer, independent of TCP forwarding."""
import asyncio as aio
from collections import Counter, deque
from math import ceil
import secrets
import socket
import statistics
import struct
import time
from latency import tune_queue
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

HEADER = struct.Struct("!cHQQ")
MAX_FLOWS = 2048
NATIVE_LIMIT = 1250


class Window:
    """Bounded duplicate suppression, allowing reordering."""
    def __init__(self):
        self.high = 0
        self.bits = 0

    def accept(self, n):
        if n <= 0 or n <= self.high-256:
            return False
        if n > self.high:
            shift = n-self.high
            self.bits = 0 if shift >= 256 else (self.bits << shift) & ((1 << 256)-1)
            self.high = n
        bit = 1 << (self.high-n)
        if self.bits & bit:
            return False
        self.bits |= bit
        return True


class Flow:
    def __init__(self, port, ident, addr):
        self.port, self.ident, self.addr = port, ident, addr
        self.window, self.seq = Window(), 0
        self.last = time.monotonic()


class Datagram(aio.DatagramProtocol):
    def __init__(self, handler):
        self.datagram_received = handler


async def endpoint(handler, local=None, remote=None):
    transport, _ = await aio.get_running_loop().create_datagram_endpoint(
        lambda: Datagram(handler), local_addr=local, remote_addr=remote, family=socket.AF_INET)
    return transport


def summary(history):
    good = [x for x in history if x is not None]
    data = {"samples":len(history), "loss_pct":round(100*(1-len(good)/len(history)),1) if history else None}
    if good:
        data.update(p50_ms=round(statistics.median(good),2),
                    p95_ms=round(sorted(good)[ceil(.95*len(good))-1],2),
                    jitter_ms=round(statistics.mean([abs(x-y) for x,y in zip(good, good[1:])] or [0]),2))
    return data


class Game:
    def __init__(self, c):
        self.iran = c["role"] == "iran"
        self.ports = {int(k):v for k,v in c["ports"].items()}
        self.mode = c["mode"]
        self.pulse = self.meter = None
        self.policy = 'auto' if self.mode in ('smart','latency') else self.mode
        self.policy_since = 0
        self.race_budget = 32768
        self.race_time = time.monotonic()
        self.addr = (c["host"], c["tunnel"])
        self.writer = self.peer = self.udp = None
        self.flows, self.clients, self.listeners = {}, {}, {}
        self.creating = {}
        self.stats = Counter()
        self.hist = [deque(maxlen=60), deque(maxlen=60)]
        self.pending = [{},{}]
        self.native = False
        self.unstable = False

    async def start(self, bind):
        if self.iran:
            self.udp = await endpoint(self.decrypt, (bind,self.addr[1]))
            for port in self.ports:
                self.listeners[port] = await endpoint(
                    lambda data,addr,p=port: self.client(p,addr,data), (bind,port))
        else:
            self.udp = await endpoint(self.decrypt, remote=self.addr)

    def client(self, port, addr, data):
        if self.writer is None or len(data)>65000:
            return
        f = self.clients.get((port,addr))
        if f is None:
            if len(self.flows) >= MAX_FLOWS:
                self.stats["limit"] += 1
                return
            f = Flow(port,secrets.randbits(64),addr)
            self.clients[(port,addr)] = self.flows[f.ident] = f
        self.emit(f,data)

    def emit(self, f, payload):
        if self.writer is None or len(payload)>65000:
            return
        if self.meter:
            self.meter.local_read(len(payload))
        f.seq += 1
        f.last = time.monotonic()
        packet = HEADER.pack(b"D",f.port,f.ident,f.seq)+payload
        can_udp = (not self.iran or self.peer) and len(payload) <= NATIVE_LIMIT
        race = self.policy=="game" or (self.policy in ("auto","pulse") and self.unstable)
        if self.mode=="latency" and can_udp and len(payload)<=384:
            # Race short game datagrams on independent UDP/TLS transports.
            # When the reliable lane is congested, don't add duplicate traffic.
            now = time.monotonic()
            self.race_budget = min(32768,self.race_budget+(now-self.race_time)*131072)
            self.race_time = now
            size = len(packet)+64
            race = self.writer.transport.get_write_buffer_size()<8192 and size<=self.race_budget
            if race:
                self.race_budget -= size
            else:
                self.stats["race_skipped"] += 1
        if can_udp and (self.native or (race and len(payload)<=384)):
            self.send(0,packet)
            if self.native and not (race and len(payload)<=384):
                return
            self.stats["raced"] += 1
        self.send(1,packet)

    def send(self, lane, packet):
        if not self.writer:
            return
        if lane == 1:
            if self.writer.transport.get_write_buffer_size() > 131072:
                self.stats["busy_drop"] += 1
                return
            self.writer.write(struct.pack("!H",len(packet))+packet)
        else:
            if self.iran and not self.peer:
                return
            self.counter += 1
            nonce = self.counter.to_bytes(12,"big")
            wire = nonce+self.tx.encrypt(nonce,packet,b"Ravan-1")
            self.udp.sendto(wire,self.peer if self.iran else None)
        self.stats[("udp_tx","tls_tx")[lane]] += 1

    def decrypt(self, data, addr):
        if not self.writer or not 29 <= len(data) <= 1400:
            return
        try:
            msg = self.rx.decrypt(data[:12],data[12:],b"Ravan-1")
        except (InvalidTag,ValueError):
            return
        seq = int.from_bytes(data[:12],"big")
        if not self.rxwin.accept(seq):
            return
        if self.iran and seq == self.rxwin.high:
            self.peer = addr
        self.receive(0,msg)

    async def open_flow(self, port, ident, seq, data):
        try:
            f = Flow(port,ident,None)
            f.addr = await endpoint(lambda b,_: self.emit(f,b), remote=("127.0.0.1",self.ports[port]))
            self.flows[ident] = f
            f.window.accept(seq)
            f.addr.sendto(data)
            if self.meter:
                self.meter.remote_read(len(data))
            self.stats["delivered"] += 1
            for frame in self.creating[ident]:
                self.receive(0,frame)
        except OSError:
            self.stats["socket_error"] += 1
        finally:
            self.creating.pop(ident,None)

    def receive(self,lane,msg):
        if lane == 0 and msg[:1] == b"S" and self.pulse:
            self.pulse.receive(msg)
        elif msg[:1] == b"P" and len(msg)==9:
            self.send(lane,b"R"+msg[1:])
        elif msg[:1] == b"R" and len(msg)==9:
            started = self.pending[lane].pop(msg[1:],None)
            if started is not None:
                self.hist[lane].append((time.monotonic()-started)*1000)
        elif msg[:1] == b"D" and len(msg)>=HEADER.size:
            _,port,ident,seq = HEADER.unpack_from(msg)
            if port not in self.ports or not seq:
                return
            f = self.flows.get(ident)
            data = msg[HEADER.size:]
            if not f:
                if self.iran or len(self.flows)+len(self.creating) >= MAX_FLOWS:
                    return
                if ident in self.creating:
                    if len(self.creating[ident]) < 16:
                        self.creating[ident].append(msg)
                    else:
                        self.stats["opening_drop"] += 1
                    return
                self.creating[ident] = []
                aio.create_task(self.open_flow(port,ident,seq,data))
                return
            if f.port != port or not f.window.accept(seq):
                self.stats["duplicate"] += 1
                return
            f.last = time.monotonic()
            if self.iran:
                self.listeners[port].sendto(data,f.addr)
            else:
                f.addr.sendto(data)
            if self.meter:
                self.meter.remote_read(len(data))
            self.stats["delivered"] += 1

    async def ticker(self,writer):
        while self.writer is writer:
            now = time.monotonic()
            for lane in (0,1):
                if lane==0 and self.iran and not self.peer:
                    continue
                pending = self.pending[lane]
                for key,t in list(pending.items()):
                    if now-t >= .8:
                        self.hist[lane].append(None)
                        del pending[key]
                token = secrets.token_bytes(8)
                pending[token] = now
                self.send(lane,b"P"+token)
            h = list(self.hist[0])[-6:]
            if len(h)>=2 and None not in h[-2:]:
                self.native = True
            elif len(h)>=2 and h[-2:]==[None,None]:
                self.native = False
            self.unstable = None in h or (len(h)>2 and max(h)-min(h)>25)
            if self.mode in ("smart","latency") and len(self.hist[0])>=8 and now-self.policy_since>=6:
                udp = summary(list(self.hist[0])[-20:])
                tls = summary(list(self.hist[1])[-20:]) if self.hist[1] else {}
                if not self.native:
                    policy = "auto"
                elif udp["loss_pct"]>=5 or udp.get("jitter_ms",0)>12:
                    policy = "game"
                elif tls.get("p50_ms",1e9)+12 < udp.get("p50_ms",1e9):
                    policy = "speed"
                else:
                    policy = "pulse"
                if policy != self.policy:
                    self.policy = policy
                    self.policy_since = now
            for ident,f in list(self.flows.items()):
                if now-f.last > 120:
                    if self.iran:
                        self.clients.pop((f.port,f.addr),None)
                    else:
                        f.addr.close()
                    del self.flows[ident]
            await aio.sleep(.4)

    async def session(self,r,w):
        # Fresh, independent per-direction keys for each authenticated TLS session.
        if self.mode=="latency":
            tune_queue(w)
        if self.iran:
            keys = secrets.token_bytes(64)
            w.write(keys)
        else:
            keys = await aio.wait_for(r.readexactly(64),6)
        if self.writer:
            self.writer.close()
        a,b = AESGCM(keys[:32]),AESGCM(keys[32:])
        self.tx,self.rx = (a,b) if self.iran else (b,a)
        self.writer, self.peer, self.counter, self.rxwin = w,None,0,Window()
        self.native = self.unstable = False
        self.hist = [deque(maxlen=60),deque(maxlen=60)]
        self.pending = [{},{}]
        task = aio.create_task(self.ticker(w))
        try:
            while self.writer is w:
                size = int.from_bytes(await aio.wait_for(r.readexactly(2),8),"big")
                msg = await aio.wait_for(r.readexactly(size),8)
                if self.writer is w:
                    self.receive(1,msg)
        finally:
            task.cancel()
            if self.writer is w:
                self.writer = None
                self.peer = None
                self.native = False

    def status(self):
        return dict(policy=self.policy,udp_flows=len(self.flows),game_path=("offline" if not self.writer else
                    "udp" if self.native else "tls"),udp=summary(self.hist[0]),
                    tls=summary(self.hist[1]),counters=dict(self.stats))
