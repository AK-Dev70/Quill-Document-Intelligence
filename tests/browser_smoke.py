import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

os.environ.pop("QUILL_LLM_URL", None)
os.environ.pop("QUILL_LOCAL_QWEN", None)

with tempfile.TemporaryDirectory() as d:
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8814"],
        env=dict(os.environ, QUILL_DATA=d),
    )
    try:
        for i in range(60):
            try:
                urllib.request.urlopen("http://127.0.0.1:8814/health")
                break
            except OSError:
                time.sleep(0.3)
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=os.getenv("QUILL_BROWSER"))
            p = b.new_page(viewport={"width": 1400, "height": 875})
            p.on("console", lambda m: print("console", m.text[:250]))
            p.on("pageerror", lambda e: print("error", e))
            p.set_default_timeout(20000)

            def snap(name):
                p.wait_for_timeout(350)
                if "--capture" in sys.argv:
                    p.screenshot(path="docs/" + name + ".png")

            def click(a):
                p.locator('[data-a="' + a + '"]').first.click()

            p.goto("http://127.0.0.1:8814")
            p.fill("[name=name]", "Aniket")
            p.fill("[name=password]", secrets.token_hex(14))
            p.click("#auth button")
            click("demo")
            p.wait_for_selector(".suggest", timeout=70000)
            p.wait_for_timeout(5100)
            snap("workspace")
            p.fill("textarea", "lodging for one night")
            click("find")
            p.wait_for_selector("dialog .source")
            assert "5,000" in p.locator("dialog .paper").first.inner_text()
            click("close")
            click("suggest")
            p.wait_for_selector(".source")
            snap("answer")
            click("source")
            p.wait_for_selector("mark")
            snap("citation")
            click("close")
            p.fill("textarea", "What about 2025?")
            p.press("textarea", "Enter")
            p.get_by_text("INR 4,000", exact=False).first.wait_for()
            click("compare")
            p.click("#diff button")
            p.wait_for_selector(".pair")
            snap("comparison")
            click("library")
            p.wait_for_selector(".item")
            snap("documents")
            click("summary")
            p.wait_for_selector("dialog article")
            click("close")
            click("upload")
            p.set_input_files(
                "input[type=file]",
                {
                    "name": "manual.txt",
                    "mimeType": "text/plain",
                    "buffer": b"The lab is located on the seventh floor.",
                },
            )
            p.click("#upload button")
            p.get_by_text("manual.txt").wait_for()
            click("users")
            click("member")
            p.fill("[name=name]", "Member")
            p.fill("[name=password]", secrets.token_hex(14))
            p.click("#member button")
            p.get_by_text("Member", exact=True).wait_for()
            click("activity")
            p.wait_for_selector("table")
            click("chat")
            p.set_viewport_size({"width": 390, "height": 844})
            p.wait_for_selector(".suggest")
            p.wait_for_timeout(5000)
            snap("mobile")
            assert p.evaluate("document.documentElement.scrollWidth") <= 390
            click("menu")
            click("logout")
            p.wait_for_selector("#auth")
            print("Browser test OK")
            b.close()
    except OSError:
        raise
    finally:
        proc.terminate()
        proc.wait()
