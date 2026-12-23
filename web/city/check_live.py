"""Optional smoke test for an authorized vault. No screenshots or saved note content."""

import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[2]
runtime = root / ".brain-runtime/Scripts/python.exe"
server = subprocess.Popen(
    [runtime, "-m", "brain", "dashboard", "open", "--city", "--no-browser"],
    cwd=root,
    stdout=subprocess.PIPE,
    text=True,
)
try:
    url = server.stdout.readline().strip().split()[-1]
    assert url.startswith("http://127.0.0.1:") and url.endswith("/city")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(reduced_motion="reduce", viewport={"width": 1280, "height": 850})
        errors = []
        page.on(
            "console",
            lambda msg: (
                errors.append("worker fallback") if "City worker unavailable" in msg.text else None
            ),
        )
        foreign = []
        page.on(
            "request",
            lambda r: (
                foreign.append(True)
                if urlsplit(r.url).netloc not in ("", urlsplit(url).netloc)
                else None
            ),
        )
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.set_default_timeout(20000)
        res = page.goto(url, timeout=90000)
        assert res.status == 200 and res.headers["cache-control"] == "no-store"
        page.locator("#wait").wait_for(state="detached", timeout=60000)
        assert any(w.url.startswith("blob:") for w in page.workers)
        print(page.inner_text("#count").encode(), flush=True)
        page.click("#night")
        assert page.get_attribute("#night", "aria-pressed") == "true"
        page.click("#directory")
        visible = page.locator("#shelf button").count()
        assert visible == int(page.inner_text("#count").split()[0])
        kinds = page.locator("#kind option").evaluate_all(
            "opts=>opts.map(o=>o.value).filter(Boolean)"
        )
        print(len(kinds), "types", flush=True)
        for i, kind in enumerate(kinds):
            if i:
                page.click("#directory")
            page.select_option("#kind", kind)
            button = page.locator("#shelf button").last
            target = button.locator("small").inner_text().split(" · ", 1)[1]
            button.click()
            page.locator("#panel .sourceRead").wait_for()
            assert page.locator("#panel .sourceRead small").first.text_content() == target, i
            if kind in ("project", "note", "person", "opportunity"):
                page.locator(".sourceRead .readerOpen").first.click()
                page.locator("#reader[open]").wait_for()
                page.locator("#readerBody").locator(
                    "p, li, h3, h4, h5, pre, blockquote, .readerEmpty"
                ).first.wait_for()
                page.locator("#readerClose").click()
                page.locator("#reader[open]").wait_for(state="detached")
        page.click("a[href='./']")
        page.click("#vault-views a[href=city]")
        page.locator("#wait").wait_for(state="detached", timeout=60000)
        assert visible == int(page.inner_text("#count").split()[0])
        assert not foreign and not errors and page.evaluate("localStorage.length") == 0
        print("Directory and record reads passed")
        browser.close()
finally:
    server.terminate()
    server.wait()
