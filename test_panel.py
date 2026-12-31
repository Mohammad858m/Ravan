"""Panel integration with temporary configuration and mocked systemd calls."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import menu
import panel


class WebConsole(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.root = root
        for obj,attr,value in [(menu,"ROOT",root/"default"),(panel,"EXTRA",root/"extra"),
                               (panel,"RUNTIME",root/"run")]:
            ctx = patch.object(obj,attr,value)
            ctx.start()
            self.addCleanup(ctx.stop)
        ctx = patch.object(panel,"control")
        self.control = ctx.start()
        self.addCleanup(ctx.stop)
        self.http = panel.make_server(0)
        self.port = self.http.server_port
        self.worker = threading.Thread(target=self.http.serve_forever,daemon=True)
        self.worker.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def post(self,action,code=200,key=None,origin=None,**body):
        conn = http.client.HTTPConnection("127.0.0.1",self.port,timeout=5)
        conn.request("POST","/api",json.dumps(dict(action=action,**body)),headers={
            "Authorization":"Bearer "+(self.http.secret if key is None else key),
            "Content-Type":"application/json",
            "Origin":origin or f"http://127.0.0.1:{self.port}"})
        res = conn.getresponse()
        out = json.loads(res.read())
        conn.close()
        self.assertEqual(res.status,code,out)
        return out

    def test_console(self):
        self.post("list",401,key="bad")
        self.post("list",403,origin="https://example.org")
        self.post("start",400,name="../x")
        self.assertFalse(self.control.called)
        self.assertEqual(self.post("list")["nodes"],[])
        vals = dict(name="main",role="iran",host="127.0.0.2",ports="19433=19434",
                    tunnel=29433,mode="smart",pool=2)
        link = self.post("create",**vals)["link"]
        draft = self.post("preview",link=link)
        self.assertNotIn("token",draft)
        self.post("create",400,name="peer",role="kharej",link=link)
        self.post("create",name="peer",role="kharej",link=link,approved=draft)
        listing = self.post("list")
        self.assertEqual(len(listing["nodes"]),2)
        self.assertNotIn("token",json.dumps(listing))
        self.assertNotIn("pin",json.dumps(listing))
        self.post("edit",400,**dict(vals,ports="29433"))
        self.post("edit",**dict(vals,ports="18443=19434"))
        self.assertEqual(panel.config("main")["ports"],{"18443":19434})
        old = panel.config("main")
        self.control.side_effect = [OSError("simulated failure"),None]
        self.post("edit",409,**vals)
        self.control.side_effect = None
        self.assertEqual(panel.config("main"),old)
        self.post("remove",400,name="peer",confirm="other")
        self.post("remove",name="peer",confirm="peer")
        self.assertEqual(panel.names(),["main"])
        status = self.root/"run"/"ravan-main"/"status.json"
        status.parent.mkdir(parents=True)
        status.write_text(json.dumps({"ts":time.time(),"active_tcp":3}))
        self.assertEqual(panel.read_status("main")["active_tcp"],3)
        status.write_text(json.dumps({"ts":time.time()-10,"active_tcp":3}))
        self.assertFalse(panel.read_status("main"))


if __name__=="__main__":
    unittest.main()
