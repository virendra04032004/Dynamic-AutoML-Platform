"""Account and sharing acceptance test. Starts a temporary backend by default.

Set CHROME to a Chromium binary when not using Playwright's bundled browser.
Set FORMA_URL to an already-running local preview to skip managed restart.
Never run this against a real user collection; it uses a fresh browser context.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
OUT=Path(os.environ.get("FORMA_QA_DIR","/tmp/forma-qa"))
OUT.mkdir(parents=True,exist_ok=True)
managed=not os.environ.get("FORMA_URL")
process=None
db=tempfile.TemporaryDirectory()
if managed:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
else:
    base=os.environ["FORMA_URL"].rstrip("/")


def start():
    global process
    if not managed:return
    process=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port",str(port)],cwd=ROOT/"backend",env=os.environ|{"FORMA_DATA_DIR":db.name},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            with urlopen(base+"/api/health",timeout=.5) as response:
                if response.status==200:return
        except OSError:pass
        if process.poll() is not None:raise RuntimeError("Test backend exited")
        time.sleep(.15)
    raise RuntimeError("Test backend failed to start")


def stop():
    global process
    if process is not None:
        process.terminate()
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:process.kill();process.wait()
        process=None


def train_sample(page,name):
    page.get_by_role("navigation").get_by_role("button",name="Discover").click()
    page.get_by_role("button",name=name,exact=False).click()
    page.get_by_role("heading",name="Meet your data").wait_for()
    page.get_by_role("button",name="Define my tool").click()
    page.get_by_text("Local guidance",exact=True).wait_for()
    if "bakery" in name.lower():
        page.get_by_role("heading",name="Let Forma suggest a setup").wait_for()
        page.screenshot(path=str(OUT/"sample-setup-v04.png"),full_page=True)
    page.get_by_role("button",name="Train and build my tool").click()
    page.get_by_role("button",name="Customize my tool").wait_for(timeout=30000)
    page.get_by_role("heading",name="Can you rely on your tool?").wait_for()
    page.get_by_text("Simple rule",exact=True).wait_for()
    page.get_by_role("heading",name="How to improve your tool").wait_for()
    if "bakery" in name.lower():
        page.screenshot(path=str(OUT/"reliability-v04.png"),full_page=True)
        page.get_by_role("button",name="See technical details").click()
        page.get_by_role("heading",name="Model comparison").wait_for()
        page.locator(".recharts-surface").first.wait_for()
        chart=page.locator(".recharts-surface").first.bounding_box()
        table=page.locator(".model-review .table-wrap").bounding_box()
        assert chart and table and chart["y"]+chart["height"]<=table["y"]+1, "Chart overlaps model table"
        page.screenshot(path=str(OUT/"technical-v04.png"),full_page=True)
        page.get_by_role("button",name="Hide technical details").click()
    else:
        page.get_by_role("heading",name="How many answers were right?").wait_for()
    page.get_by_role("button",name="Customize my tool").click()
    page.get_by_role("heading",name="Make your model a tool.").wait_for()


def collection(page):
    page.get_by_role("navigation").get_by_role("button",name="My tools").click()
    page.get_by_role("heading",name="My tools.").wait_for()


try:
    start()
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME"),args=["--no-sandbox","--disable-dev-shm-usage","--no-zygote","--single-process"])
        page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("dialog",lambda dialog:dialog.accept())
        page.goto(base,wait_until="networkidle")
        train_sample(page,"A bakery's next order")
        page.get_by_role("button",name="Save my tool").click()
        page.get_by_role("button",name="Make prediction").click()
        page.locator(".prediction-value").wait_for()
        before=page.locator(".prediction-value").inner_text()
        page.get_by_text("1 saved prediction",exact=False).wait_for()
        page.get_by_role("button",name="Sign in to share").click()
        page.get_by_role("button",name="New here? Create an account").click()
        page.get_by_label("Username").fill("reviewer")
        page.get_by_label("Password",exact=True).fill("Preview password 2026!")
        page.screenshot(path=str(OUT/"registration-v06.png"),full_page=True)
        page.get_by_role("button",name="Create account",exact=True).click()
        page.get_by_role("button",name="Move browser tools").wait_for()
        page.get_by_role("button",name="Move browser tools").click()
        page.get_by_text("1 tool moved into your account.").wait_for()
        page.screenshot(path=str(OUT/"account-v06.png"),full_page=True)
        page.get_by_role("button",name="Open my tools").click()
        page.get_by_role("button",name="Open tool").click()
        page.get_by_text("1 saved prediction",exact=False).wait_for()
        page.get_by_role("checkbox",name="I reviewed",exact=False).check()
        page.get_by_role("button",name="Publish shared link").click()
        page.get_by_label("Shareable link").wait_for()
        link=page.get_by_label("Shareable link").input_value()
        page.screenshot(path=str(OUT/"owner-share-v06.png"),full_page=True)
        assert link.startswith(base+"/share/")
        if managed:
            stop();start();page.reload(wait_until="networkidle")
        collection(page)
        page.get_by_role("button",name="Open tool").click()
        assert page.get_by_label("Shareable link").input_value()==link
        page.get_by_role("button",name="Account",exact=True).click()
        page.get_by_role("button",name="Sign out").click()
        page.get_by_role("button",name="Sign in",exact=True).last.wait_for()
        collection(page)
        page.get_by_role("heading",name="Let's build something useful.").wait_for()
        page.goto(link,wait_until="networkidle")
        page.get_by_role("heading",name="Use this tool.").wait_for()
        page.get_by_role("button",name="Make prediction").click()
        page.locator(".prediction-value").wait_for()
        assert page.locator(".prediction-value").inner_text()==before
        assert page.get_by_role("heading",name="Recent predictions").count()==0
        page.screenshot(path=str(OUT/"shared-tool-v06.png"),full_page=True)
        page.set_viewport_size({"width":390,"height":844})
        page.screenshot(path=str(OUT/"shared-tool-mobile-v06.png"),full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth")<=390
        page.goto(base,wait_until="networkidle")
        page.get_by_role("navigation").get_by_role("button",name="Sign in").click()
        page.get_by_label("Username").fill("reviewer")
        page.get_by_label("Password",exact=True).fill("Preview password 2026!")
        page.get_by_role("button",name="Sign in",exact=True).last.click()
        page.get_by_role("button",name="Open my tools").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth")<=390
        page.get_by_role("button",name="Open my tools").click()
        page.get_by_role("button",name="Open tool").click()
        page.get_by_text("1 saved prediction",exact=False).wait_for()
        page.get_by_role("button",name="Stop sharing").click()
        page.get_by_role("button",name="Publish shared link").wait_for()
        page.goto(link,wait_until="networkidle")
        page.get_by_role("heading",name="This tool isn't available.").wait_for()
        page.goto(base,wait_until="networkidle")
        page.get_by_role("navigation").get_by_role("button",name="Account",exact=True).click()
        page.get_by_role("button",name="Delete account",exact=True).click()
        page.get_by_label("Confirm your password").fill("Preview password 2026!")
        page.get_by_role("checkbox",name="I understand",exact=False).check()
        page.get_by_role("button",name="Permanently delete").click()
        page.get_by_role("heading",name="Welcome back.").wait_for()
        collection(page)
        page.get_by_role("heading",name="Let's build something useful.").wait_for()
        assert not errors,errors
        print("Account and sharing flows: guest tool+history migrated, persistent session and link after restart, signed-out guest cannot see account tool, identical shared prediction, no shared history entry, sign-in, revocation, password-confirmed account deletion, mobile overflow, zero JS errors.")
        browser.close()
finally:
    stop()
    db.cleanup()
