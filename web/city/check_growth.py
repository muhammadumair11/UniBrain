"""Exercise the bundled page against synthetic responses only."""

import json
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

shell = (Path(__file__).resolve().parents[2] / "src/brain/interfaces/vault_city.html").read_text(
    encoding="utf8"
)
graph = dict(version="0", schema_version=1, records=[], links=[], today="2026-12-21")
html = shell.replace(
    'id="vault-data"></script>', 'id="vault-data">' + json.dumps(graph) + "</script>"
)


def respond(route):
    url = route.request.url
    if "city-data?" in url:
        if url.endswith("=" + graph["version"]):
            route.fulfill(body="null", content_type="application/json")
        else:
            route.fulfill(json=graph)
    elif "record?" in url:
        route.fulfill(json={"path": "8.md", "text": "Version " + graph["version"]})
    else:
        route.fulfill(content_type="text/html", body=html)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 1170, "height": 780}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("http://city.test/**", respond)
    page.goto("http://city.test/city")
    page.evaluate("window.original=document.querySelector('canvas')")
    page.get_by_text("No visible records yet").wait_for()

    def change(n, count):
        graph["version"] = str(n)
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_function(
            "n=>document.querySelector('#count').textContent.startsWith(n+' record')", arg=count
        )
        assert page.evaluate("window.original===document.querySelector('canvas')")
        print("version", n, "records", count, "errors", errors, flush=True)

    graph["records"] = [dict(path=f"{i}.md", title=f"Studio {i}", type="project") for i in range(8)]
    change(1, 8)
    page.click("#night")  # the city opens at night
    graph["records"].extend(
        dict(path=f"{i}.md", title=f"Studio {i}", type="project") for i in range(8, 32)
    )
    graph["links"] = [dict(src="8.md", dst="1.md")]
    change(2, 32)
    assert page.get_attribute("#night", "aria-pressed") == "false"
    page.click("#night")
    page.wait_for_selector("#news")
    page.wait_for_timeout(1400)
    page.screenshot(path=Path(tempfile.gettempdir()) / "island-growth-synthetic.png")
    page.click("#news")
    page.locator(".sourceRead .readerOpen").first.click()
    page.locator("#reader[open]").wait_for()
    page.get_by_text("Version 2", exact=True).wait_for()
    graph["records"][8]["title"] = "Changed studio"
    graph["version"] = "3"
    page.get_by_text("Version 3", exact=True).wait_for()
    assert page.locator("#reader").evaluate("d=>d.open")
    graph["records"].pop(8)
    graph["links"] = []
    change(4, 31)
    assert "Changed studio" not in page.inner_text("body")
    assert not page.locator("#reader").evaluate("d=>d.open")
    graph["records"].clear()
    change(5, 0)
    assert not errors
    browser.close()
