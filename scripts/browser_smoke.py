"""Browser acceptance test. Starts a temporary backend by default.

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
        page.goto(base,wait_until="networkidle")
        page.get_by_role("button",name="A bakery's next order",exact=False).wait_for()
        page.screenshot(path=str(OUT/"landing-v04.png"),full_page=True)
        collection(page)
        page.get_by_role("heading",name="Let's build something useful.").wait_for()
        train_sample(page,"A bakery's next order")
        page.get_by_label("Tool name",exact=True).fill("Bakery delivery estimator")
        page.get_by_label("Description",exact=True).fill("Estimate completion hours.")
        page.get_by_label("Result label").fill("Estimated delivery time")
        page.get_by_label("Unit (optional)").fill("hours")
        page.get_by_label("Display label").first.fill("Number of items")
        page.get_by_label("Control",exact=True).first.select_option("slider")
        page.get_by_role("radio",name="Ocean").check()
        page.get_by_role("button",name="Test prediction").click()
        page.locator(".prediction-value").wait_for()
        test_value=page.locator(".prediction-value").inner_text()
        print("Studio test:",test_value)
        page.screenshot(path=str(OUT/"studio-v04.png"),full_page=True)
        page.get_by_role("button",name="Save my tool").click()
        page.get_by_role("heading",name="Bakery delivery estimator").first.wait_for()
        page.get_by_text("0 saved predictions").wait_for()
        page.get_by_role("button",name="Make prediction").click()
        page.locator(".prediction-value").wait_for()
        saved_value=page.locator(".prediction-value").inner_text()
        assert test_value==saved_value,(test_value,saved_value)
        page.get_by_text("1 saved prediction",exact=False).first.wait_for()
        page.screenshot(path=str(OUT/"saved-v04.png"),full_page=True)
        collection(page)
        page.get_by_role("heading",name="Bakery delivery estimator").wait_for()
        page.screenshot(path=str(OUT/"collection-v04.png"),full_page=True)
        if managed:
            stop()
            start()
        page.reload(wait_until="networkidle")
        collection(page)
        page.get_by_role("heading",name="Bakery delivery estimator").wait_for()
        page.get_by_role("button",name="Open tool").click()
        page.get_by_role("button",name="Make prediction").click()
        page.locator(".prediction-value").wait_for()
        assert saved_value==page.locator(".prediction-value").inner_text()
        page.get_by_text("2 saved predictions").wait_for()
        print("Saved model reopened after", "server restart + reload" if managed else "reload", "with matching result:",saved_value)
        page.get_by_role("button",name="How reliable is this?").click()
        page.get_by_role("heading",name="How far off were the estimates?").wait_for()
        page.get_by_role("button",name="Hide limitations").click()
        page.get_by_role("button",name="Customize tool").click()
        page.get_by_label("Tool name",exact=True).fill("Bakery dispatch estimator")
        page.get_by_role("radio",name="Plum").check()
        page.get_by_role("button",name="Test prediction").click()
        page.locator(".prediction-value").wait_for()
        page.get_by_role("button",name="Save changes").click()
        page.get_by_text("2 saved predictions").wait_for()
        page.get_by_role("heading",name="Bakery dispatch estimator").first.wait_for()
        assert page.locator(".prediction-tool").get_attribute("data-accent")=="plum"
        train_sample(page,"Keep customers coming back")
        page.get_by_role("button",name="Save my tool").click()
        page.get_by_role("button",name="Make prediction").click()
        page.locator(".prediction-value").wait_for()
        assert page.locator(".prediction-value").inner_text() in ("yes","no")
        collection(page)
        page.get_by_role("heading",name="Customer renewal predictor").wait_for()
        page.get_by_label("Filter tools").select_option("classification")
        assert page.get_by_role("heading",name="Bakery dispatch estimator").count()==0
        page.get_by_role("button",name="Delete Customer renewal predictor").click()
        page.get_by_role("button",name="Delete tool",exact=True).click()
        page.get_by_text("No tools match this search.").wait_for()
        page.get_by_label("Filter tools").select_option("all")
        page.get_by_role("heading",name="Bakery dispatch estimator").wait_for()
        # New data creates a separate version, retaining compatible UI settings.
        page.get_by_role("button",name="Open tool").click()
        page.get_by_role("button",name="Improve with new data").click()
        page.get_by_role("heading",name="Improve your tool with new data.").wait_for()
        records="items,workers,complexity,rush_order,completion_hours\n"+"\n".join(f"{i},{1+i%4},{['simple','standard','custom'][i%3]},{['yes','no'][i%2]},{i*.2/(1+i%4)+1}" for i in range(1,81))
        page.locator("input[type=file]").set_input_files({"name":"fresh.csv","mimeType":"text/csv","buffer":records.encode()})
        page.get_by_role("heading",name="Meet your data").wait_for()
        page.get_by_role("button",name="Define my tool").click()
        assert page.get_by_label("Outcome field").input_value()=="completion_hours"
        page.get_by_role("button",name="Train and build my tool").click()
        page.get_by_role("button",name="Customize my tool").wait_for(timeout=30000)
        page.get_by_role("button",name="Customize my tool").click()
        assert page.get_by_label("Tool name",exact=True).input_value()=="Bakery dispatch estimator (new version)"
        assert page.get_by_label("Unit (optional)").input_value()=="hours"
        assert page.get_by_label("Display label").first.input_value()=="Number of items"
        assert page.get_by_role("radio",name="Plum").is_checked()
        page.get_by_role("button",name="Save my tool").click()
        page.get_by_text("0 saved predictions").wait_for()
        collection(page)
        page.get_by_role("heading",name="Bakery dispatch estimator",exact=True).wait_for()
        page.get_by_role("heading",name="Bakery dispatch estimator (new version)",exact=True).wait_for()
        page.set_viewport_size({"width":390,"height":844})
        page.get_by_role("button",name="Create a tool",exact=True).click()
        page.get_by_role("heading",name="What would you like to build?").wait_for()
        page.get_by_role("radio",name="Number estimator").check()
        page.get_by_label("Tool name (optional)").fill("Custom duration estimator")
        page.get_by_label("What should it help you do? (optional)").fill("Estimate how long a bakery order will take.")
        page.get_by_role("button",name="Help me plan my tool").click()
        page.get_by_role("heading",name="Order completion estimator").wait_for()
        with page.expect_download() as dl:
            page.get_by_role("button",name="Download blank template").click()
        template=Path(dl.value.path()).read_text()
        assert "completion_hours" in template and len(template.splitlines())==1
        page.screenshot(path=str(OUT/"mobile-plan-v04.png"),full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth")<=390
        page.get_by_role("button",name="Use this plan").click()
        # The outcome is intentionally not the last column.
        page.get_by_label("What should it help you do? (optional)").fill("Estimate duration from past records.")
        records="duration,items,record_id\n"+"\n".join(f"{i*2+3},{i},{1000+i}" for i in range(1,65))
        page.locator("input[type=file]").set_input_files({"name":"custom.csv","mimeType":"text/csv","buffer":records.encode()})
        page.get_by_role("heading",name="Meet your data").wait_for()
        page.get_by_role("button",name="Define my tool").click()
        assert page.get_by_label("Outcome field").input_value()==""
        page.get_by_role("button",name="Use suggested setup").wait_for()
        page.screenshot(path=str(OUT/"mobile-guide-v04.png"),full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth")<=390
        assert page.get_by_role("button",name="Train and build my tool").is_disabled()
        page.get_by_role("button",name="Use suggested setup").click()
        assert page.get_by_label("Outcome field").input_value()=="duration"
        assert not page.get_by_role("checkbox",name="Record id").is_checked()
        page.get_by_role("button",name="Train and build my tool").click()
        page.get_by_role("button",name="Customize my tool").wait_for(timeout=30000)
        page.get_by_role("heading",name="Can you rely on your tool?").wait_for()
        page.screenshot(path=str(OUT/"mobile-reliability-v04.png"),full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth")<=390
        page.get_by_role("button",name="Customize my tool").click()
        page.get_by_label("Tool name",exact=True).wait_for()
        assert page.get_by_label("Tool name",exact=True).input_value()=="Custom duration estimator"
        page.screenshot(path=str(OUT/"mobile-studio-v04.png"),full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth")<=390
        page.get_by_role("button",name="Save my tool").click()
        page.get_by_role("button",name="Make prediction").click()
        page.locator(".prediction-value").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth")<=390
        collection(page)
        page.get_by_role("heading",name="Custom duration estimator").wait_for()
        page.screenshot(path=str(OUT/"mobile-collection-v04.png"),full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth")<=390
        print("Browser flows: offline idea planning + blank CSV template, guided outcome not last + identifier exclusion, holdout evidence and advanced details, custom fields/slider/units/theme, save/use/restart/edit, filter/delete, new version from fresh CSV, custom CSV creation, mobile overflow checks")
        print("Uncaught JavaScript errors:",errors)
        assert not errors
        browser.close()
finally:
    stop()
    db.cleanup()
