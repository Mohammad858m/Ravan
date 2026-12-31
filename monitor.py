"""Aggregate local traffic and Linux RTT estimates. Client addresses stay in memory."""
from latency import Samples
import os
import socket
import statistics
import struct
import sys
import time
from collections import Counter, deque
from pathlib import Path


def tcp_rtt(writer):
    if not sys.platform.startswith("linux") or not hasattr(socket,"TCP_INFO"):
        return None
    try:
        sock = writer.get_extra_info("socket")
        # Linux tcp_info.tcpi_rtt, in microseconds.
        us = struct.unpack_from("=I",sock.getsockopt(socket.IPPROTO_TCP,socket.TCP_INFO,104),68)[0]
        return round(us/1000,2) if us else None
    except (AttributeError,OSError,struct.error):
        return None


class Meter:
    def __init__(self,iran):
        self.iran = iran
        self.up = self.down = 0
        self.previous = (time.monotonic(),0,0)
        self.sources = Counter()
        self.writers = set()
        self.samples = deque(maxlen=256)
        self.response = Samples()
        self.start = time.time()

    def observe(self,w):
        ms = tcp_rtt(w)
        if ms is not None:
            self.samples.append((time.monotonic(),ms))

    def join(self,w):
        if self.iran:
            self.sources[w.get_extra_info("peername")[0]] += 1
            self.writers.add(w)
            self.observe(w)

    def leave(self,w,addr):
        if self.iran:
            self.writers.discard(w)
            self.sources[addr] -= 1
            if not self.sources[addr]:
                del self.sources[addr]

    def local_read(self,n):
        if self.iran:
            self.up += n
        else:
            self.down += n

    def remote_read(self,n):
        if self.iran:
            self.down += n
        else:
            self.up += n

    def report(self,game):
        now = time.monotonic()
        last,u,d = self.previous
        dt = max(.001,now-last)
        self.previous = now,self.up,self.down
        for w in list(self.writers)[:64]:
            self.observe(w)
        rtts = [x for t,x in self.samples if now-t<30]
        sources = set(self.sources)
        if self.iran and game:
            sources.update(addr[0] for (_,addr),f in game.clients.items() if now-f.last<30)
        return dict(up=self.up,down=self.down,up_mbps=round((self.up-u)*8/dt/1e6,3),
                    down_mbps=round((self.down-d)*8/dt/1e6,3),since=self.start,
                    response_ms=self.response.report(),
                    client_rtt=round(statistics.median(rtts),2) if rtts else None,
                    source_ips=len(sources) if self.iran else None,ts=time.time())


def publish(payload):
    folder = os.getenv("RUNTIME_DIRECTORY")
    if folder:
        p = Path(folder)/"status.tmp"
        try:
            p.write_text(payload)
            p.replace(p.with_name("status.json"))
        except OSError:
            pass
