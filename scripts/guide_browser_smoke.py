"""End-to-end opt-in test with a fake, loopback-only model endpoint.

Never calls a real AI provider or incurs charges. Requires Playwright and backend
requirements. The first mock answer is valid, the second deliberately invalid.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
OUT=Path(os.environ.get("FORMA_QA_DIR","/tmp/forma-qa"));OUT.mkdir(parents=True,exist_ok=True)
requests=[]


class MockProvider(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        requests.append(body)
        answer={"target":0,"task":"regression","inputs":[1]} if len(requests)==1 else {"target":91,"task":"regression","inputs":[1]}
        result=json.dumps({"choices":[{"message":{"content":json.dumps(answer)}}]}).encode()
        self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(result)));self.end_headers();self.wfile.write(result)


with tempfile.TemporaryDirectory() as db:
    provider=ThreadingHTTPServer(("127.0.0.1",0),MockProvider)
    serving=threading.Thread(target=provider.serve_forever,daemon=True);serving.start()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    env=os.environ|{"FORMA_DATA_DIR":db,"FORMA_AI_BASE_URL":f"http://127.0.0.1:{provider.server_port}/v1","FORMA_AI_MODEL":"mock-test","FORMA_AI_API_KEY":""}
    backend=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port",str(port)],cwd=ROOT/"backend",env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                with urlopen(base+"/api/health",timeout=.5) as r:
                    if r.status==200:break
            except OSError:time.sleep(.15)
        else:raise RuntimeError("Backend not ready")
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("CHROME"),args=["--no-sandbox","--disable-dev-shm-usage","--no-zygote","--single-process"])
            page=browser.new_page(viewport={"width":1440,"height":1000})
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(base)
            page.get_by_role("button",name="Create your own tool").click()
            page.get_by_label("What should it help you do? (optional)").fill("Estimate duration from items")
            page.get_by_role("radio",name="Number estimator").check()
            records="duration,items,private_note\n"+"\n".join(f"{i*2+3},{i},DO-NOT-SEND-CELL" for i in range(1,65))
            page.locator("input[type=file]").set_input_files({"name":"not-for-provider.csv","mimeType":"text/csv","buffer":records.encode()})
            page.get_by_role("button",name="Define my tool").click()
            page.get_by_text("Local guidance",exact=True).wait_for()
            assert not requests,"A provider was called without consent"
            page.get_by_text("Optional external AI",exact=True).click()
            ask=page.get_by_role("button",name="Ask external AI")
            ask.wait_for()
            assert ask.is_disabled()
            page.screenshot(path=str(OUT/"guide-consent-v04.png"),full_page=True)
            consent=page.get_by_role("checkbox",name="I agree to send this idea and column metadata for this request.")
            consent.check();ask.click()
            page.get_by_text("External AI · validated locally",exact=True).wait_for()
            assert len(requests)==1
            metadata=json.loads(requests[0]["messages"][1]["content"])
            assert set(metadata)=={"idea","intent","columns"}
            assert "DO-NOT-SEND-CELL" not in json.dumps(requests)
            assert "not-for-provider.csv" not in json.dumps(requests)
            page.get_by_role("button",name="Use suggested setup").click()
            assert page.get_by_label("Outcome field").input_value()=="duration"
            assert ask.is_disabled(),"Consent must be per request"
            page.screenshot(path=str(OUT/"guide-external-v04.png"),full_page=True)
            consent.check();ask.click()
            page.get_by_text("Local fallback",exact=True).wait_for()
            assert len(requests)==2 and page.get_by_text("External AI did not return a usable setup.",exact=False).is_visible()
            assert page.get_by_label("Outcome field").input_value()=="duration"
            assert not errors,errors
            print("Loopback mock provider: no request before consent; metadata-only request; validated answer; invalid answer fallback; consent reset; no JavaScript errors.")
            browser.close()
    finally:
        backend.terminate()
        try:backend.wait(timeout=5)
        except subprocess.TimeoutExpired:backend.kill();backend.wait()
        provider.shutdown();provider.server_close()
