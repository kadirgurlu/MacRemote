"""Real browser smoke test (optional dev dependency: playwright + Chromium)."""
import base64
import re
import ssl
import subprocess
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
from macremote.auth import Sessions
from macremote.bridge import Frame
from macremote.server import App, PrivateHTTPServer
from macremote.tls import context, generate

ROOT=Path(__file__).resolve().parents[1]
WEB=ROOT/"web"

class TestBridge:
    def __init__(self):
        self.events=[]
        self.frame_data=Frame((WEB/"demo.jpg").read_bytes(),1)
    def frame(self): return self.frame_data
    def input(self,events): self.events.extend(events)
    def release(self): self.events.append({"type":"release"})

def pin_for_test_cert(cert):
    pub=subprocess.check_output(["openssl","x509","-in",str(cert),"-pubkey","-noout"])
    der=subprocess.check_output(["openssl","pkey","-pubin","-outform","DER"],input=pub)
    import hashlib
    return base64.b64encode(hashlib.sha256(der).digest()).decode()

def run():
    with tempfile.TemporaryDirectory() as d:
        certs=Path(d)/"certs"
        generate(certs,["127.0.0.1"])
        messages=[]
        bridge=TestBridge()
        sessions=Sessions(bridge.release,messages.append)
        app=App(["127.0.0.1"],0,bridge,sessions,WEB,True)
        server=PrivateHTTPServer(("127.0.0.1",0),app,context(certs/"server.crt",certs/"server.key"))
        host=f"127.0.0.1:{server.server_port}"
        app.allowed_hosts={host}
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with sync_playwright() as p:
                # Test-only trust exception pinned to the ephemeral fixture's key.
                # The production app never sets this flag or bypasses TLS verification.
                browser=p.chromium.launch(args=["--ignore-certificate-errors-spki-list="+pin_for_test_cert(certs/"server.crt")])
                for viewport in [{"width":1024,"height":768},{"width":400,"height":850}]:
                    page=browser.new_page(viewport=viewport)
                    page.goto("https://"+host+"/")
                    expect(page.locator("#pairView")).to_be_visible()
                    page.locator("#pairCode").fill("invalid")
                    page.locator("#pairButton").click()
                    expect(page.locator("#pairError")).to_be_visible()
                    code=re.findall(r"Eşleştirme kodu \(tek kullanımlık\): ([A-Za-z0-9_-]{24})","\n".join(messages))[-1]
                    page.locator("#pairCode").fill(code)
                    page.locator("#pairButton").click()
                    expect(page.locator("#remoteView")).to_be_visible(timeout=8000)
                    expect(page.locator("#screen")).to_be_visible(timeout=8000)
                    expect(page.locator("#demoNotice")).to_be_visible()
                    page.locator("#screen").click(position={"x":50,"y":50})
                    page.wait_for_timeout(400)
                    assert any(e.get("type")=="button" and e.get("down") is True for e in bridge.events)
                    page.locator("#trackpadMode").click()
                    expect(page.locator("#trackpadMode")).to_have_attribute("aria-pressed","true")
                    page.locator("#keyboardBtn").click()
                    expect(page.locator("#keyboardOverlay")).to_be_visible()
                    page.locator("#textInput").fill("MacRemote Türkçe")
                    page.locator("#sendText").click()
                    page.wait_for_timeout(400)
                    assert {"type":"text","text":"MacRemote Türkçe"} in bridge.events
                    page.locator("#closeKeyboard").click()
                    page.locator("#fullscreenBtn").click()
                    expect(page.locator("#exitFullscreen")).to_be_visible()
                    page.locator("#exitFullscreen").click()
                    page.locator("#logoutBtn").click()
                    expect(page.locator("#pairView")).to_be_visible()
                    page.close()
                browser.close()
                print("PASS: Chromium tablet + phone-size browser smoke tests")
        finally:
            sessions.stop()
            server.shutdown()
            server.server_close()
            thread.join(1)

if __name__=="__main__":run()
