"""Actual browser acceptance smoke against the offline API. Requires playwright/chromium."""
import argparse, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,default=Path("artifacts/console"));a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as d:
        env={**os.environ,"RAGSCALE_DATA_DIR":d}
        # Prevent remote model integration and custom auth from affecting the lab test.
        for k in list(env):
            if k.startswith("RAGSCALE_") and k!="RAGSCALE_DATA_DIR":env.pop(k)
        proc=subprocess.Popen([sys.executable,"-m","uvicorn","ragscale.api:app","--host","127.0.0.1","--port","8791"],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(80):
                try:
                    urllib.request.urlopen("http://127.0.0.1:8791/health",timeout=1).close();break
                except Exception:time.sleep(.15)
            else:raise RuntimeError("lab API did not start")
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True,args=["--no-sandbox"])
                page=browser.new_page(viewport={"width":1440,"height":1100},device_scale_factor=1)
                errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
                page.goto("http://127.0.0.1:8791",wait_until="networkidle")
                page.locator("#health-text").wait_for()
                page.wait_for_function("document.querySelector('#profile-label').textContent.includes('LOCAL EVALUATION')")
                page.locator("#connect").click();page.wait_for_function("document.querySelector('#auth-message').textContent==='Authenticated'")
                page.locator("#run").click();page.wait_for_function("document.querySelector('#status').textContent==='answered'")
                assert "0 PTO days" in page.locator("#answer").text_content()
                page.locator("#run").click();page.wait_for_function("document.querySelector('#cache').textContent==='L1'")
                page.screenshot(path=str(a.output/"desktop-local-lab.png"),full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.locator("#disconnect").click();page.locator("#token").fill("northwind-demo-token");page.locator("#connect").click()
                page.wait_for_function("document.querySelector('#auth-message').textContent==='Authenticated'")
                page.locator("#run").click();page.wait_for_function("document.querySelector('#status').textContent==='answered'")
                assert "5 PTO days" in page.locator("#answer").text_content()
                assert not errors,errors
                page.set_viewport_size({"width":390,"height":844})
                page.screenshot(path=str(a.output/"mobile-local-lab.png"),full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                browser.close()
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
    print("Browser smoke passed; actual local-profile screenshots saved.")

if __name__=="__main__":main()
