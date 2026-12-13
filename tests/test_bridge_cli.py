"""Exercise actual local pipes and CLI listeners with synthetic data only."""
import http.client
import json
import os
from pathlib import Path
import queue
import re
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from macremote.bridge import NativeBridge

ROOT=Path(__file__).resolve().parents[1]

def wait_for(predicate, timeout=4):
    stop=time.monotonic()+timeout
    while time.monotonic()<stop:
        value=predicate()
        if value:return value
        time.sleep(.03)
    raise AssertionError("timed out")

class BridgeTests(unittest.TestCase):
    def test_ordered_pipes_and_eof_release(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);helper=root/"fake-native";events=root/"events.jsonl"
            helper.write_text(f"""#!{sys.executable}
import sys, struct, pathlib, json
data=pathlib.Path({str(ROOT/'web/demo.jpg')!r}).read_bytes()
sys.stdout.buffer.write(struct.pack('>I',len(data))+data)
sys.stdout.buffer.flush()
with open({str(events)!r}, 'w') as out:
    for line in sys.stdin:
        out.write(line)
        out.flush()
""")
            helper.chmod(0o700)
            bridge=NativeBridge(helper,1280,10,.68)
            try:
                frame=wait_for(bridge.frame)
                self.assertEqual(frame.number,1)
                self.assertTrue(frame.jpeg.startswith(b"\xff\xd8"))
                sent=[{"type":"move","x":.4,"y":.6},{"type":"key","code":"Enter","down":True}]
                bridge.input(sent)
                wait_for(lambda:events.exists() and len(events.read_text().splitlines())>=2)
                self.assertEqual([json.loads(s) for s in events.read_text().splitlines()[:2]],sent)
                bridge.release()
                wait_for(lambda:len(events.read_text().splitlines())>=3)
                self.assertEqual(json.loads(events.read_text().splitlines()[2]),{"type":"release"})
            finally:bridge.close()
            self.assertIsNotNone(bridge.process.poll())

    def test_corrupt_native_frame_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            helper=Path(d)/"bad-native"
            helper.write_text(f"""#!{sys.executable}
import sys,struct
sys.stdout.buffer.write(struct.pack('>I',4)+b'bad!')
sys.stdout.buffer.flush()
""")
            helper.chmod(0o700)
            bridge=NativeBridge(helper,1280,10,.68)
            try:
                wait_for(bridge.failed.is_set)
                self.assertIsNone(bridge.frame())
                with self.assertRaises(RuntimeError):bridge.input([{"type":"release"}])
            finally:bridge.close()

@unittest.skipUnless(sys.platform.startswith("linux"),"multiple loopback alias smoke test is Linux-specific")
class CLITests(unittest.TestCase):
    def test_cli_dual_listener_demo_and_shutdown(self):
        with tempfile.TemporaryDirectory() as d:
            certs=Path(d)/"certs"
            output=subprocess.check_output([sys.executable,"-m","macremote","cert","--hosts","127.0.0.1,127.0.0.2","--out",str(certs)],cwd=ROOT,text=True)
            self.assertIn("CA SHA-256",output)
            with socket.socket() as s:
                s.bind(("127.0.0.1",0));port=s.getsockname()[1]
            proc=subprocess.Popen([sys.executable,"-m","macremote","serve","--demo",
                "--listen",f"127.0.0.1:{port}","--listen",f"127.0.0.2:{port}",
                "--hosts","127.0.0.1,127.0.0.2","--cert",str(certs/"server.crt"),
                "--key",str(certs/"server.key")],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            ctx=ssl.create_default_context(cafile=str(certs/"ca.crt"))
            def request(ip, method, path, payload=None, cookie=None):
                h={"Origin":f"https://{ip}:{port}","Content-Type":"application/json"}
                if cookie:h["Cookie"]=cookie
                conn=http.client.HTTPSConnection(ip,port,context=ctx,timeout=2)
                try:
                    conn.request(method,path,json.dumps(payload).encode() if payload is not None else None,h)
                    res=conn.getresponse()
                    return res.status,res.getheader("Set-Cookie"),res.read()
                finally:conn.close()
            lines=queue.Queue()
            def read_lines():
                for line in proc.stdout:lines.put(line)
            reader=threading.Thread(target=read_lines,daemon=True);reader.start()
            try:
                code=None;end=time.monotonic()+5
                while not code and time.monotonic()<end:
                    line=lines.get(timeout=5)
                    m=re.search(r"Eşleştirme kodu \(tek kullanımlık\): ([A-Za-z0-9_-]{24})",line)
                    if m:code=m.group(1)
                self.assertIsNotNone(code)
                def ready():
                    try:return request("127.0.0.1","GET","/")[0]==200
                    except (OSError,http.client.HTTPException):return False
                wait_for(ready)
                self.assertEqual(request("127.0.0.2","GET","/")[0],200)
                result=request("127.0.0.1","POST","/api/pair",{"code":code})
                self.assertEqual(result[0],200)
                cookie=result[1].split(";",1)[0]
                status,_,body=request("127.0.0.1","GET","/api/status",cookie=cookie)
                self.assertEqual(status,200);self.assertTrue(json.loads(body)["demo"])
                self.assertEqual(request("127.0.0.1","GET","/api/frame",cookie=cookie)[0],200)
                self.assertEqual(request("127.0.0.1","POST","/api/logout",{},cookie)[0],204)
            finally:
                proc.send_signal(signal.SIGTERM)
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
                reader.join(1);proc.stdout.close()
            self.assertEqual(proc.returncode,0)
