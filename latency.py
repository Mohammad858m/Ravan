"""Per-connection scheduling and bounded latency samples. No payload inspection."""
import asyncio as aio
from collections import deque
import socket
import time

QUANTUM = 16384
INTERACTIVE = 1536


def tune_queue(writer):
    # Backpressure at the TLS transport and, when supported, the TCP socket.
    writer.transport.set_write_buffer_limits(high=32768, low=8192)
    try:
        sock = writer.get_extra_info("socket")
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NOTSENT_LOWAT, 32768)
    except (OSError, AttributeError):
        pass


class Samples:
    def __init__(self):
        self.items = deque(maxlen=512)

    def add(self, seconds):
        self.items.append((time.monotonic(), seconds*1000))

    def report(self):
        cutoff = time.monotonic()-60
        values = sorted(x for ts,x in self.items if ts >= cutoff)
        if not values:
            return {"n":0}
        n = len(values)
        return {"n":n, "p50":round((values[(n-1)//2]+values[n//2])/2,2),
                "p95":round(values[(95*n-1)//100],2)}


class Scheduler:
    """One outstanding frame per stream. After eight short frames serve one bulk frame."""
    def __init__(self, trunk):
        self.trunk = trunk
        self.fast = deque()
        self.bulk = deque()
        self.ready = aio.Event()
        self.queued = 0
        self.burst = 0
        self.writing_since = None

    async def put(self, stream, offset, data):
        if self.trunk.closed or stream.closed:
            raise ConnectionError("closed stream")
        done = aio.get_running_loop().create_future()
        queue = self.fast if len(data)<=INTERACTIVE else self.bulk
        item = (stream,offset,data,done,time.monotonic())
        self.queued += len(data)
        queue.append(item)
        self.ready.set()
        try:
            await done
        finally:
            # Remove cancelled entries promptly even if a different write is stalled.
            if done.cancelled():
                try:
                    queue.remove(item)
                    self.queued -= len(data)
                except ValueError:
                    pass

    def pressure(self):
        wait = 1000*(time.monotonic()-self.writing_since) if self.writing_since else 0
        return min(1000, wait+self.queued/1024)

    async def run(self):
        t = self.trunk
        try:
            while True:
                await self.ready.wait()
                if self.fast and (not self.bulk or self.burst<8):
                    queue = self.fast
                    self.burst += 1
                    if self.bulk:
                        t.owner.game.stats["priority_frames"] += 1
                else:
                    queue = self.bulk
                    self.burst = 0
                stream,offset,data,done,added = queue.popleft()
                self.queued -= len(data)
                if not self.fast and not self.bulk:
                    self.ready.clear()
                if stream.closed or done.cancelled():
                    done.cancel()
                    continue
                self.writing_since = time.monotonic()
                t.owner.waits.add(self.writing_since-added)
                t.send(b"D",stream.sid,offset,data)
                await t.writer.drain()
                self.writing_since = None
                if not done.done():
                    done.set_result(None)
                # drain() can complete synchronously. Let other sockets enqueue work.
                await aio.sleep(0)
        except (OSError,RuntimeError):
            t.writer.close()
            for stream in list(t.streams.values()):
                stream.close()
