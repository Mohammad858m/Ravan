"""Loopback integration tests for the Pulse transport. Never uses a public address."""
import asyncio as aio
import os
import json
import subprocess
import uuid
from pathlib import Path
import sys
import tempfile
import time

from menu import generate, link, decode, mappings
from ravan import Tunnel
from test_local import echo, HOME, AWAY, v2ray, roundtrip


async def wait_for(predicate, limit=6):
    end = time.monotonic()+limit
    while not predicate():
        if time.monotonic() > end:
            raise AssertionError("condition timed out")
        await aio.sleep(.025)


async def exchange(pair, data):
    r,w = pair
    w.write(data)
    await w.drain()
    assert await aio.wait_for(r.readexactly(len(data)),5) == data


async def vless(core, folder, xray=None):
    # Plain VLESS is used strictly on loopback inside this test.
    uid = str(uuid.uuid4())
    server = dict(inbounds=[dict(listen=AWAY,port=18081,protocol="vless",
        settings=dict(decryption="none",clients=[dict(id=uid)]))],
        outbounds=[dict(protocol="freedom")])
    client = dict(inbounds=[dict(listen=AWAY,port=18082,protocol="dokodemo-door",
        settings=dict(address=AWAY,port=18080,network="tcp"))],
        outbounds=[dict(protocol="vless",settings=dict(vnext=[dict(address=HOME,
            port=18081,users=[dict(id=uid,encryption="none")])]))])
    if xray:
        client["outbounds"][0]["settings"] = dict(address=HOME,port=18081,id=uid,encryption="none")
    children = []
    try:
        for i,cfg in enumerate((server,client)):
            path = folder/f"vless{i}.json"
            path.write_text(json.dumps(cfg))
            # Xray is an optional client only. Keep the loopback echo fixture on V2Fly.
            binary = xray if i and xray else core
            check = ["run","-test"] if i and xray else ["test"]
            subprocess.run([binary,*check,"-c",str(path)],check=True)
            children.append(subprocess.Popen([binary,"run","-c",str(path)],stdout=subprocess.DEVNULL))
        await aio.sleep(1)
        assert all(proc.poll() is None for proc in children)
        pair = await aio.open_connection(AWAY,18082)
        await exchange(pair,os.urandom(1024*1024))
        await exchange(pair,b"VLESS small follow-up")
        pair[1].close()
        await pair[1].wait_closed()
        await aio.sleep(.15)
        print("Xray" if xray else "V2Ray","VLESS TCP client + V2Fly inbound over Pulse OK")
    finally:
        for proc in children:
            proc.terminate()
            proc.wait(timeout=4)


async def verify(folder,core=None):
    cfg = generate(folder,HOME,25443,mappings("18083=18080,18081"),os.getenv("TEST_PROFILE","pulse"),2)
    iran,kh = Tunnel(cfg,folder),Tunnel(decode(link(cfg)),folder)
    server = await aio.start_server(echo,AWAY,18080)
    from game import endpoint
    udp = await endpoint(lambda b,a: udp.sendto(b,a), (AWAY,18080))
    await iran.start(HOME)
    await kh.start()
    await wait_for(lambda: all(len(x.pulse.trunks)==2 and x.udp.native for x in (iran,kh)))
    addr = (HOME,18083)
    pairs = await aio.gather(*(aio.open_connection(*addr) for _ in range(32)))
    await aio.gather(*(exchange(pair,os.urandom(1600)) for pair in pairs))
    assert all(len(x.pulse.trunks)==2 and len(x.pulse.streams)==32 for x in (iran,kh))
    print("32 bidirectional streams over 2 persistent TLS trunks OK")

    # Suspend only TLS reads on the destination. UDP must complete this exchange.
    pair = pairs[0]
    paused = [t.writer.transport for t in kh.pulse.trunks]
    for transport in paused:
        transport.pause_reading()
    try:
        before = kh.udp.stats["pulse_early"]
        await exchange(pair,b"must arrive while TLS reads are paused")
        assert kh.udp.stats["pulse_early"] > before
    finally:
        for transport in paused:
            transport.resume_reading()
    await aio.sleep(.15)
    await exchange(pair,b"unique message after TLS resumes")
    print("Early UDP delivery while TLS paused, followed by exact deduplication OK")

    # Discard one copy and deliver the next. The second must not skip the gap.
    stream = next(s for s in iran.pulse.streams.values()
                  if s.writer.get_extra_info("peername")==pair[1].get_extra_info("sockname"))
    first, second = b"first part", b"second part"
    saved = iran.pulse.shadow
    for transport in paused:
        transport.pause_reading()
    try:
        rejected = kh.udp.stats["pulse_ignored"]
        iran.pulse.shadow = lambda *args: None
        start = stream.sent
        pair[1].write(first)
        await wait_for(lambda: stream.sent==start+len(first))
        iran.pulse.shadow = saved
        pair[1].write(second)
        await wait_for(lambda: kh.udp.stats["pulse_ignored"]>rejected)
        assert kh.pulse.streams[stream.sid].delivered==start
    finally:
        iran.pulse.shadow = saved
        for transport in paused:
            transport.resume_reading()
    combined = first+second
    assert await aio.wait_for(pair[0].readexactly(len(combined)),4)==combined
    print("Missing UDP prefix cannot reorder the TCP stream OK")

    if cfg["mode"]=="latency":
        # Stop UDP copies and pause only the primary receiving TLS socket.
        # An alternate copy must arrive once. TLS later confirms the same offset.
        primary = stream.trunk
        remote = kh.pulse.streams[stream.sid].trunk
        remote.writer.transport.pause_reading()
        old = primary.rtt
        original_send = iran.udp.send
        iran.udp.send = lambda lane,data: None if data[:1]==b"S" else original_send(lane,data)
        original_policy = iran.udp.policy
        try:
            await aio.sleep(.05)
            iran.udp.policy = "speed"
            primary.rtt = 900
            before = kh.udp.stats["alt_early"]
            await exchange(pair,b"delivery via another TLS connection")
            assert kh.udp.stats["alt_early"]>before
            extra = await aio.open_connection(*addr)
            await exchange(extra,b"fresh connection")
            fresh = next(s for s in iran.pulse.streams.values()
                         if s.writer.get_extra_info("peername")==extra[1].get_extra_info("sockname"))
            assert fresh.trunk is not primary
            extra[1].close()
        finally:
            remote.writer.transport.resume_reading()
            primary.rtt = old
            iran.udp.send = original_send
            iran.udp.policy = original_policy
        await wait_for(lambda: not kh.pulse.streams[stream.sid].unconfirmed)
        await exchange(pair,b"ordered after alternate TLS")
        assert iran.status()["queue_ms"]["n"] and iran.meter.response.report()["n"]
        print("Adaptive selection, alternate TLS delivery, response timing and deduplication OK")

    # Verify credit replenishment across multiple windows under concurrency.
    t = time.monotonic()
    await aio.gather(*(exchange(p,os.urandom(1024*1024)) for p in pairs[:8]))
    print("8 MiB concurrent echo verified, elapsed seconds",round(time.monotonic()-t,3))
    await roundtrip(addr)
    sendto = iran.udp.udp.sendto
    try:
        iran.udp.udp.sendto = lambda *args: None
        await exchange(pair,b"reliable delivery despite lost datagram")
        await wait_for(lambda: not iran.udp.native)
        await exchange(pair,b"TLS only")
    finally:
        iran.udp.udp.sendto = sendto
    await wait_for(lambda: iran.udp.native)
    await exchange(pair,b"recovered")
    print("Loss of the UDP lane and recovery without reconnecting TCP OK")
    for r,w in pairs:
        w.write_eof()
    for r,w in pairs:
        assert await aio.wait_for(r.read(),3)==b""
        w.close()
    await wait_for(lambda: not iran.pulse.streams and not kh.pulse.streams)
    print("Half-close and stream cleanup OK")
    if core:
        procs = v2ray(core,folder)
        try:
            await aio.sleep(1)
            await roundtrip((AWAY,18082))
            pair = await aio.open_connection(AWAY,18082)
            await exchange(pair,os.urandom(1024*1024))
            await exchange(pair,b"real client")
            pair[1].close()
            await pair[1].wait_closed()
            await aio.sleep(.15)
            print("V2Ray Shadowsocks TCP and native UDP over Pulse OK")
        finally:
            for proc in procs:
                proc.terminate()
                proc.wait(timeout=4)
        await vless(core,folder)
        await wait_for(lambda: not iran.pulse.streams and not kh.pulse.streams)
        if os.getenv("TEST_XRAY_CORE"):
            await vless(core,folder,xray=os.environ["TEST_XRAY_CORE"])
            await wait_for(lambda: not iran.pulse.streams and not kh.pulse.streams)
    server.close()
    udp.close()
    metrics = iran.meter.report(iran.udp)
    assert metrics["up"] >= 8*1024*1024 and metrics["down"] >= 8*1024*1024
    assert len(iran.pulse.times())==2
    print("Traffic totals and per-trunk RTT OK")
    print("PASS",kh.status())


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        aio.run(verify(Path(tmp),sys.argv[1] if len(sys.argv)>1 else None))
