"""Deterministic tests of queue order, samples, load limits and cancellation."""
import asyncio as aio
from collections import Counter
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

from game import Flow, Game
from latency import Scheduler, Samples
import menu


class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_fairness(self):
        out = []
        async def drain():
            await aio.sleep(0)
        trunk = Obj(owner=Obj(game=Obj(stats=Counter()),waits=Samples()),
                    closed=False,writer=Obj(drain=drain),
                    send=lambda _,sid,*args: out.append(sid))
        scheduler = Scheduler(trunk)
        items = [aio.create_task(scheduler.put(Obj(sid=i,closed=False),0,
                    b"x"*(16384 if i==0 else 100))) for i in range(13)]
        await aio.sleep(0)
        items[2].cancel()
        await aio.gather(items[2],return_exceptions=True)
        worker = aio.create_task(scheduler.run())
        try:
            await aio.wait_for(aio.gather(*[t for i,t in enumerate(items) if i!=2]),2)
            self.assertEqual(out,[1,3,4,5,6,7,8,9,0,10,11,12])
            self.assertEqual(scheduler.queued,0)
            self.assertEqual(trunk.owner.game.stats["priority_frames"],8)
        finally:
            worker.cancel()
            await aio.gather(worker,return_exceptions=True)

    def test_budget(self):
        game = Game(dict(role="kharej",mode="latency",ports={"443":443},
                         host="127.0.0.1",tunnel=24443))
        game.native = True
        game.writer = Obj(transport=Obj(get_write_buffer_size=lambda:0))
        game.race_budget = 0
        seen = []
        game.send = lambda lane,payload: seen.append(lane)
        flow = Flow(443,1,None)
        with patch("game.time.monotonic",return_value=game.race_time):
            game.emit(flow,b"test")
            self.assertEqual(seen,[0])
            game.race_budget = 1024
            game.emit(flow,b"test")
            self.assertEqual(seen,[0,0,1])
            game.native = False
            game.race_budget = 0
            game.emit(flow,b"test")
            self.assertEqual(seen,[0,0,1,1])

    def test_samples_and_profile(self):
        s = Samples()
        with patch("latency.time.monotonic",return_value=10):
            for i in range(1,21):
                s.add(i/1000)
            self.assertEqual(s.report(),dict(n=20,p50=10.5,p95=19))
        with patch("latency.time.monotonic",return_value=71):
            self.assertEqual(s.report(),{"n":0})
        with patch("builtins.input",side_effect=["7",""]):
            self.assertEqual(menu.profile(),("latency",4))


if __name__=="__main__":
    unittest.main()
