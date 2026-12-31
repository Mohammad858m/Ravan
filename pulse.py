"""Pulse 1. Ordered delivery over reverse TLS trunks with opportunistic UDP copies."""
import asyncio as aio
import secrets
import struct
import time
from monitor import tcp_rtt
from latency import QUANTUM, Samples, Scheduler, tune_queue

# TCP framing is distinct from the original Ravan transport.
# Command, stream id, byte offset (or forwarded port), payload length.
FRAME = struct.Struct("!cQQH")
SHADOW = struct.Struct("!cQQ")
CHUNK = 32768
WINDOW = 512 * 1024
SMALL = 512
LEAD = 8192
TRUNK_LIMIT = 128
MAX_STREAMS = 512
ERRORS = (OSError, aio.TimeoutError, aio.IncompleteReadError, RuntimeError)


class Stream:
    def __init__(self, trunk, sid):
        self.trunk = trunk
        self.sid = sid
        self.reader = self.writer = None
        self.task = self.ack_task = None
        self.sent = self.acked = self.reliable = self.delivered = 0
        self.unconfirmed = bytearray()
        self.credit = aio.Event()
        self.in_eof = self.out_eof = False
        self.finished = aio.Event()
        self.closed = False
        self.last_ack = 0
        self.early_data = bytearray()
        self.request_at = None
        self.responded = False
        trunk.streams[sid] = self
        trunk.owner.streams[sid] = self

    def close(self, reset=False):
        if self.closed:
            return
        self.closed = True
        self.trunk.streams.pop(self.sid, None)
        self.trunk.owner.streams.pop(self.sid, None)
        if reset and not self.trunk.closed:
            self.trunk.send(b"X", self.sid)
        for t in (self.task, self.ack_task):
            if t and t is not aio.current_task():
                t.cancel()
        if self.writer:
            self.writer.close()
        self.finished.set()

    def observe(self, from_local):
        if self.responded:
            return
        if from_local == self.trunk.owner.iran:
            if self.request_at is None:
                self.request_at = time.monotonic()
        else:
            self.responded = True
            if self.request_at is not None:
                self.trunk.owner.game.meter.response.add(time.monotonic()-self.request_at)

    def offer(self, offset, data):
        # No waiting on a gap, no UDP retransmission, no out-of-order buffer.
        if (self.closed or self.in_eof or not self.writer or self.writer.is_closing()
                or offset != self.delivered or not 0 < len(data) <= SMALL
                or len(self.unconfirmed) + len(data) > LEAD
                or self.writer.transport.get_write_buffer_size() > 65536):
            return False
        self.observe(False)
        self.writer.write(data)
        self.unconfirmed.extend(data)
        self.delivered += len(data)
        return True

    def on_data(self, offset, data):
        if self.in_eof or offset != self.reliable or not data:
            self.close(True)
            return
        if offset + len(data) > self.last_ack + WINDOW:
            self.close(True)
            return
        self.reliable += len(data)
        self.trunk.owner.game.meter.remote_read(len(data))
        if self.unconfirmed:
            if len(data) > len(self.unconfirmed) or self.unconfirmed[:len(data)] != data:
                self.close(True)
                return
            del self.unconfirmed[:len(data)]
        else:
            if self.writer:
                self.observe(False)
                self.writer.write(data)
            else:
                self.early_data.extend(data)
            self.delivered += len(data)
        if self.writer:
            self.schedule_ack()

    def schedule_ack(self):
        if self.reliable - self.last_ack >= WINDOW//4 and not self.ack_task:
            self.ack_task = aio.create_task(self.ack())

    async def ack(self):
        try:
            while self.reliable - self.last_ack >= WINDOW//4:
                position = self.reliable
                await self.writer.drain()
                self.last_ack = position
                self.trunk.send(b"A", self.sid, position)
                await self.trunk.writer.drain()
        except ERRORS:
            self.close(True)
        finally:
            self.ack_task = None

    def on_eof(self, offset):
        if self.in_eof or offset != self.reliable or self.unconfirmed:
            self.close(True)
            return
        self.in_eof = True
        if self.writer:
            self.writer.write_eof()
        if self.out_eof:
            self.finished.set()

    async def pump(self, local=None, target=None):
        try:
            if local is None:
                local = await aio.wait_for(aio.open_connection("127.0.0.1", target), 4)
            self.reader, self.writer = local
            if self.early_data:
                self.observe(False)
                self.writer.write(self.early_data)
                self.early_data.clear()
                self.schedule_ack()
            if self.in_eof:
                self.writer.write_eof()
            while not self.closed:
                available = WINDOW - (self.sent - self.acked)
                if available <= 0:
                    self.credit.clear()
                    await self.credit.wait()
                    continue
                data = await self.reader.read(min(available, QUANTUM if self.trunk.scheduler else CHUNK))
                if not data:
                    self.trunk.send(b"F", self.sid, self.sent)
                    self.out_eof = True
                    await self.trunk.writer.drain()
                    if not self.in_eof:
                        await aio.wait_for(self.finished.wait(), 60)
                    return
                self.observe(True)
                self.trunk.owner.game.meter.local_read(len(data))
                if len(data) <= SMALL:
                    self.trunk.owner.shadow(self.sid, self.sent, data)
                offset = self.sent
                self.sent += len(data)
                if self.trunk.scheduler:
                    await self.trunk.scheduler.put(self,offset,data)
                else:
                    self.trunk.send(b"D",self.sid,offset,data)
                    await self.trunk.writer.drain()
        except ERRORS:
            self.close(True)
        finally:
            self.close()


class Trunk:
    def __init__(self, owner, reader, writer):
        self.owner, self.reader, self.writer = owner, reader, writer
        self.rtt = tcp_rtt(writer)
        self.jitter = 0.0
        self.scheduler = Scheduler(self) if owner.adaptive else None
        if self.scheduler:
            tune_queue(writer)
        self.probe = 0
        self.last_probe = 0.0
        self.streams = {}
        self.closed = False

    def send(self, kind, sid=0, pos=0, data=b""):
        if not self.closed:
            self.writer.write(FRAME.pack(kind, sid, pos, len(data)) + data)

    async def heartbeat(self):
        while True:
            await aio.sleep(.5 if self.scheduler else 2)
            if self.probe and time.monotonic()-self.last_probe<2:
                continue
            if self.probe:
                self.rtt = min(10000, max(2000,self.rtt or 0))
            self.probe = secrets.randbits(63)+1
            self.last_probe = time.monotonic()
            self.send(b"H",self.probe)
            await self.writer.drain()

    def dispatch(self, kind, sid, pos, data):
        if kind == b"H":
            if sid and pos==0:
                self.send(b"H",sid,1)
            elif sid and pos==1 and sid==self.probe:
                sample = (time.monotonic()-self.last_probe)*1000
                if self.rtt is not None:
                    self.jitter = .75*self.jitter+.25*abs(sample-self.rtt)
                self.rtt = sample if self.rtt is None else .65*sample+.35*self.rtt
                self.probe = 0
            return
        if kind == b"S" and self.scheduler:
            # A different authenticated TLS connection carried a short duplicate.
            self.owner.receive(SHADOW.pack(b"S",sid,pos)+data, alternate=True)
            return
        if kind == b"O":
            if self.owner.iran or sid in self.owner.streams or pos not in self.owner.ports:
                raise OSError("bad stream open")
            if len(self.streams) >= TRUNK_LIMIT or len(self.owner.streams) >= MAX_STREAMS:
                self.send(b"X", sid)
                return
            stream = Stream(self, sid)
            stream.task = aio.create_task(stream.pump(target=self.owner.ports[pos]))
            return
        s = self.streams.get(sid)
        if not s:
            return
        if kind == b"D":
            s.on_data(pos, data)
        elif kind == b"A" and s.acked <= pos <= s.sent:
            s.acked = pos
            s.credit.set()
        elif kind == b"F":
            s.on_eof(pos)
        else:
            s.close(kind != b"X")

    async def run(self):
        self.owner.trunks.add(self)
        ping = aio.create_task(self.heartbeat())
        workers = [ping]
        if self.scheduler:
            workers.append(aio.create_task(self.scheduler.run()))
        try:
            while True:
                header = await aio.wait_for(self.reader.readexactly(FRAME.size), 20)
                kind, sid, pos, size = FRAME.unpack(header)
                copy = self.scheduler and kind==b"S" and 0<size<=SMALL
                if size > CHUNK or (kind != b"D" and size and not copy):
                    raise OSError("bad frame length")
                data = await aio.wait_for(self.reader.readexactly(size), 20) if size else b""
                self.dispatch(kind, sid, pos, data)
        finally:
            self.closed = True
            self.owner.trunks.discard(self)
            for worker in workers:
                worker.cancel()
            await aio.gather(*workers, return_exceptions=True)
            for stream in list(self.streams.values()):
                stream.close()
            self.writer.close()


class Pulse:
    def __init__(self, iran, ports, game):
        self.iran, self.ports, self.game = iran, ports, game
        self.trunks = set()
        self.streams = {}
        self.budget = 32768
        self.updated = time.monotonic()
        self.adaptive = game.mode=="latency"
        self.waits = Samples()
        game.pulse = self

    def times(self):
        return sorted(round(t.rtt,2) for t in self.trunks if t.rtt is not None)

    def cost(self, t):
        # Estimated milliseconds. Keep a load penalty to avoid piling up on one socket.
        backlog = t.writer.transport.get_write_buffer_size()
        rtt = t.rtt if t.rtt is not None else 50
        if t.probe:
            rtt = max(rtt,(time.monotonic()-t.last_probe)*1000)
        if t.scheduler:
            rtt += t.scheduler.pressure()+min(100,t.jitter)
        return rtt + min(500,backlog/1024) + 2*len(t.streams)

    async def attach(self, r, w):
        await Trunk(self, r, w).run()

    async def forward(self, port, reader, writer):
        candidates = [t for t in self.trunks if not t.closed and not t.writer.is_closing()
                      and len(t.streams) < TRUNK_LIMIT]
        if not candidates or len(self.streams) >= MAX_STREAMS:
            self.game.stats["pulse_rejected"] += 1
            writer.close()
            return
        trunk = min(candidates, key=self.cost)
        if self.adaptive:
            self.game.stats["assigned"] += 1
            if any(t is not trunk and self.cost(t)>self.cost(trunk)+10 for t in candidates):
                self.game.stats["avoided_slow"] += 1
        sid = secrets.randbits(64)
        while sid in self.streams:
            sid = secrets.randbits(64)
        stream = Stream(trunk, sid)
        stream.task = aio.current_task()
        trunk.send(b"O", sid, port)
        await stream.pump(local=(reader, writer))

    def shadow(self, sid, offset, data):
        udp = self.game.native and self.game.writer and self.game.policy!="speed"
        alternate = None
        if self.adaptive and not udp:
            # Keep the canonical stream on its original trunk. A gap or late copy is ignored.
            primary = self.streams[sid].trunk
            options = [t for t in self.trunks if t is not primary and not t.closed
                       and not t.writer.is_closing() and t.scheduler.queued<QUANTUM
                       and t.writer.transport.get_write_buffer_size()<8192]
            if options:
                other = min(options,key=self.cost)
                if self.cost(other)+5 < self.cost(primary):
                    alternate = other
        if not udp and not alternate:
            return
        # Budget includes record, AEAD, IP and UDP overhead. Excess stays TLS-only.
        now = time.monotonic()
        self.budget = min(32768, self.budget + (now-self.updated)*131072)
        self.updated = now
        cost = 73 + len(data)
        if cost > self.budget:
            self.game.stats["pulse_budget_skip"] += 1
            return
        self.budget -= cost
        try:
            if alternate:
                alternate.send(b"S",sid,offset,data)
                self.game.stats["alt_copies"] += 1
                return
            self.game.send(0, SHADOW.pack(b"S", sid, offset) + data)
            self.game.stats["pulse_copies"] += 1
        except OSError:
            self.game.stats["pulse_udp_error"] += 1

    def receive(self, msg, alternate=False):
        if not SHADOW.size < len(msg) <= SHADOW.size+SMALL:
            return
        _, sid, offset = SHADOW.unpack_from(msg)
        stream = self.streams.get(sid)
        try:
            if stream and stream.offer(offset, msg[SHADOW.size:]):
                self.game.stats["alt_early" if alternate else "pulse_early"] += 1
            else:
                self.game.stats["pulse_ignored"] += 1
        except ERRORS:
            if stream:
                stream.close(True)
