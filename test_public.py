"""Loopback HTTPS tests. No system service or external certificate request."""
import asyncio
import json
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import aiohttp
from aiohttp import web
import gateway
import menu
import panel
import public_panel as public


class PublicPanel(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        for obj,name,value in [(public,"BASE",root),(menu,"ENDPOINT",root/"endpoint.json"),
                               (menu,"ROOT",root/"main"),(panel,"EXTRA",root/"more")]:
            ctx = patch.object(obj,name,value)
            ctx.start()
            self.addCleanup(ctx.stop)
        public.credentials("127.0.0.1",9443,True)

    def test_reserved(self):
        for port in (9380,9443,80):
            with self.assertRaises(ValueError):
                menu.check_panel_ports(dict(role="iran",ports={str(port):443},tunnel=24443))
        with self.assertRaises(ValueError):
            menu.check_panel_ports(dict(role="kharej",ports={"443":9443},tunnel=24443))

    def test_renew(self):
        with patch.object(public,"certbot") as acme, patch.object(public,"install_cert") as install, \
                patch.object(public,"run") as run:
            install.return_value = False
            public.renew()
            run.assert_not_called()
            install.return_value = True
            public.renew()
            run.assert_called_once_with("systemctl","try-restart","ravan-public.service")
            self.assertEqual(acme.call_count,2)

    async def test_gateway(self):
        cert,key = self.root/"cert.pem",self.root/"key.pem"
        subprocess.run(["openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:P-256",
                        "-nodes","-days","1","-subj","/CN=localhost","-addext","subjectAltName=IP:127.0.0.1",
                        "-keyout",str(key),"-out",str(cert)],check=True,stderr=subprocess.DEVNULL)
        async def dispatch(data):
            return public.handle_rpc(data)
        sock = socket.socket()
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
        public.credentials("127.0.0.1",port,True)
        cfg = public.settings()
        login = (self.root/"login").read_text()
        self.assertNotIn(login,json.dumps(cfg))
        runner = web.AppRunner(gateway.app_for(cfg,dispatch),access_log=None)
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.SockSite(runner,sock,ssl_context=gateway.tls(cert,key)).start()
        ctx = ssl.create_default_context(cafile=str(cert))
        with patch.object(public.ssl,"create_default_context",return_value=ctx):
            await asyncio.to_thread(public.probe)
        host = f"https://127.0.0.1:{port}"
        base = host+"/"+cfg["path"]+"/"
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=ctx)) as client:
            for url in [host+"/",host+"/api",host+"/wrong/",host+"/app.js"]:
                async with client.get(url) as r:
                    self.assertEqual(r.status,404)
            for url in ["","app.css","app.js","geist.woff2","geist-mono.woff2"]:
                async with client.get(base+url) as r:
                    self.assertEqual(r.status,200)
                    self.assertNotIn(login.encode(),await r.read())
            async def post(expected,token=login,origin=host,body=None):
                headers = {"Origin":origin,"Authorization":"Bearer "+token}
                async with client.post(base+"api",headers=headers,json=body or {"action":"list"}) as r:
                    self.assertEqual(r.status,expected)
                    if expected==200:
                        self.assertEqual(await r.json(),{"nodes":[]})
            await post(403,origin="https://example.org")
            await post(401,token="")
            await post(401,token="a"*43)
            await post(413,body={"x":"y"*17000})
            await post(200)
            public.credentials("127.0.0.1",port,True)
            self.assertNotEqual(cfg["path"],public.settings()["path"])
            for _ in range(12):
                await post(401)
            await post(429)


if __name__=="__main__":
    unittest.main()
