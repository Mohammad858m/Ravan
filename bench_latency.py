"""Compare short exchanges competing with four downloads on one simulated bottleneck."""
import asyncio as aio
from math import ceil
from pathlib import Path
from statistics import median
import tempfile
import time

from menu import generate, mappings, link, decode
from ravan import Tunnel
from test_local import HOME, AWAY, echo
from test_pulse import exchange, wait_for


class PacedWriter:
    """Model a FIFO in front of a real loopback TLS socket. Same limits for both profiles."""
    def __init__(self, writer):
        self.writer = writer
        self.available = 0
        self.size = 0
        self.ready = aio.Event()
        self.ready.set()

    def __getattr__(self, name):
        return getattr(self.writer,name)

    def write(self, data):
        loop = aio.get_running_loop()
        self.available = max(self.available,loop.time()) + len(data)/2_000_000
        self.size += len(data)
        if self.size >= 65536:
            self.ready.clear()
        loop.call_at(self.available,self.release,data)

    def release(self, data):
        self.size -= len(data)
        if not self.writer.is_closing():
            self.writer.write(data)
        if self.size < 32768:
            self.ready.set()

    async def drain(self):
        await self.ready.wait()
        await self.writer.drain()


async def trial(folder, mode, port):
    cfg = generate(folder,HOME,port,mappings(f"{port+1}={port+2}"),mode,1)
    entry,exit_node = Tunnel(cfg,folder),Tunnel(decode(link(cfg)),folder)
    target = await aio.start_server(echo,AWAY,port+2)
    await entry.start(HOME)
    await exit_node.start()
    await wait_for(lambda: all(len(t.pulse.trunks)==1 and t.udp.native for t in (entry,exit_node)))
    trunk = next(iter(exit_node.pulse.trunks))
    trunk.writer = PacedWriter(trunk.writer)
    pairs = [await aio.open_connection(HOME,port+1) for _ in range(5)]
    # 1 KiB is too large for a shadow copy, isolating queue behaviour.
    async def ping():
        start = time.monotonic()
        await exchange(pairs[-1],b"p"*1024)
        return 1000*(time.monotonic()-start)
    idle = [await ping() for _ in range(10)]
    async def download(pair):
        data = b"b"*(2*1024*1024)
        pair[1].write(data)
        await pair[1].drain()
        assert await aio.wait_for(pair[0].readexactly(len(data)),15)==data
    began = time.monotonic()
    bulk = aio.gather(*(download(p) for p in pairs[:-1]))
    await aio.sleep(.12)
    delays = []
    for _ in range(32):
        assert not bulk.done(), "bulk transfer ended too soon"
        delays.append(await ping())
        await aio.sleep(.013)
    await bulk
    duration = time.monotonic()-began
    for _,writer in pairs:
        writer.close()
    await wait_for(lambda: not entry.pulse.streams and not exit_node.pulse.streams)
    target.close()
    for server in entry.servers:
        server.close()
    for task in list(exit_node.tasks):
        task.cancel()
    await aio.gather(*list(exit_node.tasks),return_exceptions=True)
    for node in (entry,exit_node):
        node.udp.udp.close()
        for transport in node.udp.listeners.values():
            transport.close()
    print(f"{mode}: idle median {median(idle):.1f} ms, loaded n={len(delays)}, "
          f"median {median(delays):.1f} ms, p95 {sorted(delays)[ceil(.95*len(delays))-1]:.1f} ms, "
          f"8 MiB in {duration:.2f} s")


if __name__=="__main__":
    for i,mode in enumerate(("smart","latency")):
        with tempfile.TemporaryDirectory() as tmp:
            aio.run(trial(Path(tmp),mode,28510+i*10))
