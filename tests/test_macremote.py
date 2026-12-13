import http.client
import json
import re
import ssl
import tempfile
import threading
import unittest
from pathlib import Path

from macremote.auth import Sessions, PairingError, COOKIE_NAME, IDLE_TIMEOUT, MAX_AGE
from macremote.bridge import Frame
from macremote.protocol import validate_batch
from macremote.server import App, PrivateHTTPServer
from macremote.tls import context, generate, hosts_from

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"

def code_from(messages):
    return re.findall(r"Eşleştirme kodu \(tek kullanımlık\): ([A-Za-z0-9_-]{24})", "\n".join(messages))[-1]

class RecordingBridge:
    def __init__(self):
        self.events = []
        self.releases = 0
        self.current = Frame((WEB/"demo.jpg").read_bytes(), 7)
    def frame(self): return self.current
    def input(self, events): self.events.extend(events)
    def release(self): self.releases += 1

class ProtocolTests(unittest.TestCase):
    def test_input_valid(self):
        events = [
            {"type":"move","x":0,"y":1},
            {"type":"button","button":"left","down":False,"x":.35,"y":.8},
            {"type":"scroll","dx":-6,"dy":13},
            {"type":"key","code":"MetaLeft","down":True},
            {"type":"text","text":"Türkçe öşü çğı İ 😀"},
            {"type":"release"},
        ]
        self.assertEqual(validate_batch({"events":events}),events)

    def test_reject_invalid_events(self):
        for event in [
            {"type":"exec","cmd":"whoami"}, {"type":"key","code":"unsupported","down":True},
            {"type":"move","x":-1,"y":0}, {"type":"move","x":float("nan"),"y":0},
            {"type":"move","x":True,"y":0}, {"type":"move","x":10**1000,"y":0},
            {"type":"button","button":"left","down":1,"x":.5,"y":.5},
            {"type":"text","text":"bad\u0000"}, {"type":"text","text":"\ud800"},
            {"type":"text","text":"a"*257}, {"type":"scroll","dx":101,"dy":0},
            {"type":"release","unexpected":1}, None, {"type":[]},
        ]:
            with self.subTest(event=repr(event)[:80]), self.assertRaises(ValueError):
                validate_batch({"events":[event]})

    def test_batch_bounds(self):
        for bad in [[], [{"type":"release"}]*65, "bad"]:
            with self.assertRaises(ValueError): validate_batch({"events":bad})

class SessionTests(unittest.TestCase):
    def setUp(self):
        self.t = 100.0
        self.logs = []
        self.bridge = RecordingBridge()
        self.s = Sessions(self.bridge.release, self.logs.append, lambda: self.t)
        self.code = code_from(self.logs)
    def test_pair_consumed_logout_rotates(self):
        token = self.s.pair(self.code)
        self.assertTrue(self.s.valid(token))
        with self.assertRaises(PairingError) as e: self.s.pair(self.code)
        self.assertEqual(e.exception.status,409)
        self.assertTrue(self.s.logout(token))
        self.assertFalse(self.s.valid(token))
        self.assertNotEqual(code_from(self.logs),self.code)
        with self.assertRaises(PairingError): self.s.pair(self.code)
        self.assertEqual(self.bridge.releases,1)
    def test_timeout_and_max_age(self):
        token = self.s.pair(self.code)
        self.t += IDLE_TIMEOUT
        self.s.tick()
        self.assertFalse(self.s.valid(token))
        token = self.s.pair(code_from(self.logs))
        # Keep touching the session to ensure the absolute deadline also works.
        for _ in range(MAX_AGE // (IDLE_TIMEOUT-1)):
            self.t += IDLE_TIMEOUT-1
            self.assertTrue(self.s.valid(token))
        self.t += MAX_AGE % (IDLE_TIMEOUT-1)
        self.assertFalse(self.s.valid(token))
    def test_rate_limit(self):
        for _ in range(5):
            with self.assertRaises(PairingError) as e: self.s.pair("wrong")
            self.assertEqual(e.exception.status,401)
        with self.assertRaises(PairingError) as e: self.s.pair(self.code)
        self.assertEqual(e.exception.status,429)
        self.t += 60
        self.assertTrue(self.s.pair(self.code))
    def test_one_concurrent_pair(self):
        results = []
        def try_pair():
            try: results.append(self.s.pair(self.code))
            except PairingError: results.append(None)
        threads = [threading.Thread(target=try_pair) for _ in range(6)]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertEqual(sum(bool(x) for x in results),1)
    def test_stop_revokes(self):
        token = self.s.pair(self.code)
        self.s.stop()
        self.assertFalse(self.s.valid(token))
        self.assertFalse(self.s.authorized_call(token,lambda:self.fail("ran revoked callback")))

class TLSHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.certs=Path(cls.temp.name)/"certs"
        cls.fingerprint=generate(cls.certs,["127.0.0.1","localhost"])
        cls.client_context=ssl.create_default_context(cafile=str(cls.certs/"ca.crt"))
        cls.ctx=context(cls.certs/"server.crt",cls.certs/"server.key")
    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()
    def setUp(self):
        self.logs=[]
        self.bridge=RecordingBridge()
        self.sessions=Sessions(self.bridge.release,self.logs.append)
        app=App(["127.0.0.1"], 0, self.bridge, self.sessions, WEB, demo=True)
        self.server=PrivateHTTPServer(("127.0.0.1",0),app,self.ctx)
        self.port=self.server.server_port
        self.host=f"127.0.0.1:{self.port}"
        app.allowed_hosts={self.host}
        self.run=threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":.03},daemon=True)
        self.run.start()
    def tearDown(self):
        self.sessions.stop()
        self.server.shutdown()
        self.server.server_close()
        self.run.join(1)
    def req(self,method,path,obj=None,cookie=None,override=None,raw=None):
        headers={"Host":self.host}
        if method=="POST":
            headers.update({"Origin":"https://"+self.host,"Content-Type":"application/json"})
        if cookie: headers["Cookie"]=cookie
        if override:headers.update(override)
        payload=raw if raw is not None else json.dumps(obj).encode() if obj is not None else None
        conn=http.client.HTTPSConnection("127.0.0.1",self.port,timeout=3,context=self.client_context)
        try:
            conn.request(method,path,body=payload,headers=headers)
            r=conn.getresponse()
            return r.status,{k.lower():v for k,v in r.getheaders()},r.read()
        finally:conn.close()
    def pair(self):
        status,h,_=self.req("POST","/api/pair",{"code":code_from(self.logs)})
        self.assertEqual(status,200)
        return h["set-cookie"].split(";",1)[0]
    def test_tls_certificate_and_public_assets(self):
        self.assertEqual(len(self.fingerprint),64)
        self.assertEqual((self.certs/"server.key").stat().st_mode & 0o777,0o600)
        self.assertFalse((self.certs/"ca.key").exists())
        for path in ["/","/app.js","/style.css","/manifest.webmanifest","/sw.js","/icons/icon-192.png"]:
            status,h,data=self.req("GET",path)
            self.assertEqual(status,200)
            self.assertEqual(h["cache-control"],"no-store")
            self.assertIn("frame-ancestors 'none'",h["content-security-policy"])
            self.assertTrue(data)
    def test_unauthorized_routes(self):
        for path in ["/api/status","/api/frame"]:
            self.assertEqual(self.req("GET",path)[0],401)
        self.assertEqual(self.req("POST","/api/input",{"events":[{"type":"release"}]})[0],401)
        self.assertEqual(self.bridge.events,[])
    def test_pair_cookie_and_frame(self):
        status,h,_=self.req("POST","/api/pair",{"code":code_from(self.logs)})
        self.assertEqual(status,200)
        for attr in [COOKIE_NAME+"=","Secure","HttpOnly","SameSite=Strict","Path=/","Max-Age=28800"]:
            self.assertIn(attr,h["set-cookie"])
        cookie=h["set-cookie"].split(";",1)[0]
        self.assertEqual(self.req("GET","/api/status",cookie=cookie)[0],200)
        status,h,data=self.req("GET","/api/frame",cookie=cookie)
        self.assertEqual(status,200);self.assertEqual(h["content-type"],"image/jpeg")
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertEqual(self.req("GET","/api/frame?after=7",cookie=cookie)[0],204)
    def test_input_and_logout(self):
        cookie=self.pair()
        events=[{"type":"move","x":.2,"y":.8},{"type":"key","code":"Enter","down":True},{"type":"key","code":"Enter","down":False}]
        self.assertEqual(self.req("POST","/api/input",{"events":events},cookie)[0],204)
        self.assertEqual(self.bridge.events,events)
        self.assertEqual(self.req("POST","/api/logout",{},cookie)[0],204)
        self.assertEqual(self.req("GET","/api/frame",cookie=cookie)[0],401)
        self.assertEqual(self.req("POST","/api/input",{"events":events},cookie)[0],401)
        self.assertEqual(self.bridge.releases,1)
    def test_cross_origin_and_wrong_host(self):
        code=code_from(self.logs)
        self.assertEqual(self.req("POST","/api/pair",{"code":code},override={"Origin":"https://attacker.example"})[0],403)
        self.assertEqual(self.req("POST","/api/pair",{"code":code},override={"Origin":""})[0],403)
        self.assertEqual(self.req("GET","/",override={"Host":"attacker.example"})[0],421)
        cookie=self.pair()
        self.assertEqual(self.req("GET","/api/frame",cookie=cookie,override={"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.req("GET","/api/frame",cookie=cookie,override={"Sec-Fetch-Site":"same-site"})[0],403)
    def test_invalid_input_does_not_forward(self):
        cookie=self.pair()
        self.assertEqual(self.req("POST","/api/input",{"events":[{"type":"exec","command":"test"}]},cookie)[0],400)
        self.assertEqual(self.req("POST","/api/input",cookie=cookie,raw=b'{"events":[{"type":"move","x":NaN,"y":0}]}')[0],400)
        self.assertEqual(self.req("POST","/api/input",cookie=cookie,raw=b'{"events":[],"events":[{"type":"release"}]}')[0],400)
        self.assertEqual(self.req("POST","/api/input",cookie=cookie,raw=b'x'*65537)[0],413)
        self.assertEqual(self.bridge.events,[])
    def test_no_filesystem_route(self):
        for path in ["/certs/server.key","/native/MacRemoteAgent.swift","/../macremote/auth.py","/demo.jpg"]:
            self.assertEqual(self.req("GET",path)[0],404)
    def test_native_failure(self):
        cookie=self.pair();self.bridge.current=None
        self.assertEqual(self.req("GET","/api/frame",cookie=cookie)[0],503)
        self.assertEqual(self.req("POST","/api/input",{"events":[{"type":"move","x":.3,"y":.3}]},cookie)[0],503)
        self.assertEqual(self.req("POST","/api/input",{"events":[{"type":"release"}]},cookie)[0],204)
    def test_plain_http_rejected(self):
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=2)
        try:
            conn.request("GET","/api/frame")
            with self.assertRaises((OSError,http.client.HTTPException)):conn.getresponse()
        finally: conn.close()
    def test_untrusted_ca_rejected(self):
        conn=http.client.HTTPSConnection("127.0.0.1",self.port,timeout=2,context=ssl.create_default_context())
        try:
            with self.assertRaises(ssl.SSLCertVerificationError):conn.request("GET","/")
        finally:conn.close()
    def test_wrong_content_type(self):
        self.assertEqual(self.req("POST","/api/pair",{"code":code_from(self.logs)},override={"Content-Type":"text/plain"})[0],415)

class HostTests(unittest.TestCase):
    def test_hostnames(self):
        self.assertEqual(hosts_from("LOCALHOST,127.0.0.1,100.64.0.1,localhost"),["localhost","127.0.0.1","100.64.0.1"])
        for invalid in ["", "localhost:8443","https://localhost","foo\nbar","*.example.com","2001:db8::1%en0"]:
            with self.assertRaises(ValueError):hosts_from(invalid)

if __name__=="__main__":unittest.main()
