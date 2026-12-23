"""Capture real UniBrain City scenes at 1280x720 for the v2 motion film.

CDP screencast at 720p gives smooth, full-frame footage. UI bounding boxes are
saved alongside the clips so the HyperFrames overlay can draw callouts, rings
and connectors around real elements.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).parent))
from demo_vault import make_vault
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[3]
PROJECT = Path(__file__).resolve().parents[1]
ASSETS = PROJECT / "assets/v2"
FRAMES = ASSETS / "frames"
CLIPS = ASSETS / "clips"
CLIPS.mkdir(parents=True, exist_ok=True)
SHELL = (ROOT / "src/brain/interfaces/vault_city.html").read_text(encoding="utf8")
W, H = 1280, 720

OVERLAY_CSS = """
#hf-cursor{position:fixed;left:0;top:0;width:20px;height:20px;margin:-10px 0 0 -10px;border-radius:50%;
  background:#132a52;border:2.5px solid #fff;box-shadow:0 0 0 1.5px #132a52,0 6px 14px rgba(5,20,45,.35);
  pointer-events:none;z-index:2147483647;opacity:0;transition:opacity .15s,width .1s,height .1s,margin .1s,background .1s;
  will-change:transform}
#hf-cursor.on{opacity:1}
#hf-cursor.click{width:14px;height:14px;margin:-7px 0 0 -7px;background:#ffc93c;border-color:#132a52}
.hf-ring{position:fixed;width:24px;height:24px;margin:-12px 0 0 -12px;border-radius:50%;border:2.5px solid #ffc93c;
  box-shadow:0 0 0 1px #132a52aa;pointer-events:none;z-index:2147483646;animation:hf-ring .6s ease-out forwards}
@keyframes hf-ring{from{opacity:.95;transform:scale(.35)}to{opacity:0;transform:scale(2.4)}}
#hint{display:none!important}
"""

CURSOR_JS = """
() => {
  const c = document.createElement('div');
  c.id = 'hf-cursor';
  document.body.appendChild(c);
  const place = (x, y) => { c.style.transform = `translate(${x}px,${y}px)`; };
  window.addEventListener('pointermove', e => { place(e.clientX, e.clientY); c.classList.add('on'); }, true);
  window.addEventListener('pointerdown', e => {
    place(e.clientX, e.clientY); c.classList.add('on'); c.classList.add('click');
    const r = document.createElement('div'); r.className = 'hf-ring';
    r.style.left = e.clientX + 'px'; r.style.top = e.clientY + 'px';
    document.body.appendChild(r); setTimeout(() => r.remove(), 660);
  }, true);
  window.addEventListener('pointerup', () => c.classList.remove('click'), true);
}
"""

MEASURE_SELECTORS = {
    "q": "#q",
    "hits_first": "#hits button",
    "directory": "#directory",
    "night": "#night",
    "refresh": "#refresh",
    "panel": "#panel",
    "readerCard": ".sourceRead .readerOpen",
    "reader": "#reader",
    "readerSheet": "#readerSheet",
    "readerHead": ".readerHead",
    "readerTitle": "#readerTitle",
    "readerPath": "#readerPath",
    "readerKind": "#readerKind",
    "readerMeta": "#readerMeta",
    "readerProps": "#readerProps",
    "readerToc": "#readerToc",
    "readerBody": "#readerBody",
    "readerScroll": "#readerScroll",
    "readerBarWrap": ".readerProgress",
    "readerClose": "#readerClose",
    "readerSize": "#readerSize",
    "news": "#news",
    "count": "#count",
}


def make_state() -> dict:
    vault = make_vault()
    return {"graph": vault["graph"], "docs": vault["docs"]}


def html_for(state: dict) -> str:
    return SHELL.replace(
        'id="vault-data"></script>',
        'id="vault-data">' + json.dumps(state["graph"]) + "</script>",
    )


def route_handler(state: dict):
    async def respond(route):
        url = route.request.url
        if "city-data" in url:
            qs = parse_qs(urlparse(url).query)
            version = qs.get("version", [""])[0]
            body = "null" if version == state["graph"]["version"] else json.dumps(state["graph"])
            await route.fulfill(content_type="application/json", body=body)
        elif "record?" in url:
            qs = parse_qs(urlparse(url).query)
            path = qs.get("path", [""])[0]
            doc = state["docs"].get(path)
            if doc:
                await route.fulfill(content_type="application/json", body=json.dumps(doc))
            else:
                await route.fulfill(status=404, content_type="text/plain", body="missing")
        else:
            await route.fulfill(content_type="text/html", body=html_for(state))

    return respond


class Recorder:
    def __init__(self, context, page, name: str):
        self.context = context
        self.page = page
        self.name = name
        self.dir = FRAMES / name
        shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cdp = None
        self.frames: list[tuple[float, str]] = []
        self.events: dict[str, float] = {}
        self.active = False
        self.t0 = None
        self.wall0 = None

    async def init(self):
        self.cdp = await self.context.new_cdp_session(self.page)
        self.cdp.on("Page.screencastFrame", self._on_frame)
        return self

    async def _on_frame(self, params):
        if not self.active:
            return
        try:
            idx = len(self.frames) + 1
            fn = self.dir / f"f{idx:05d}.jpg"
            fn.write_bytes(base64.b64decode(params["data"]))
            ts = params["metadata"]["timestamp"]
            if self.t0 is None:
                self.t0 = ts
            self.frames.append((ts - self.t0, str(fn)))
            try:
                await self.cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
            except Exception:
                pass
        except Exception as exc:  # pragma: no cover
            print("frame error", exc, flush=True)

    async def start(self):
        self.active = True
        self.wall0 = time.monotonic()
        await self.cdp.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 88, "maxWidth": W, "maxHeight": H, "everyNthFrame": 1},
        )
        await asyncio.sleep(0.05)

    def mark(self, name: str):
        t = round(time.monotonic() - self.wall0, 2)
        self.events[name] = t
        print(f"  [{self.name}] {t:5.2f}s {name}", flush=True)

    async def stop_and_encode(self, keep_frames=False):
        self.active = False
        try:
            await self.cdp.send("Page.stopScreencast")
        except Exception:
            pass
        await asyncio.sleep(0.15)
        frames = self.frames
        assert len(frames) > 5, f"{self.name}: too few frames ({len(frames)})"
        t_end = frames[-1][0] + 0.04
        concat = self.dir / "frames.txt"
        lines = []
        for i, (t, fn) in enumerate(frames):
            nxt = frames[i + 1][0] if i + 1 < len(frames) else t_end
            lines.append(f"file '{Path(fn).resolve().as_posix()}'")
            lines.append(f"duration {max(0.002, nxt - t):.4f}")
        concat.write_text("\n".join(lines), encoding="utf8")
        out = CLIPS / f"{self.name}.mp4"
        cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
            "-vf", f"fps=30,scale={W}:{H}:flags=lanczos,format=yuv420p",
            "-r", "30", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-g", "30",
            "-keyint_min", "30", "-sc_threshold", "0", "-threads", "4",
            "-movflags", "+faststart", str(out),
        ]
        last = None
        for attempt in range(3):
            last = subprocess.run(cmd, capture_output=True, text=True)
            if last.returncode == 0:
                break
            print(f"  ffmpeg attempt {attempt + 1} failed: {last.stderr[-240:]}", flush=True)
            time.sleep(0.8)
        if last is None or last.returncode != 0:
            raise RuntimeError(f"ffmpeg failed for {self.name}: {last.stderr[-600:]}")
        duration = round(t_end, 2)
        info = {
            "name": self.name,
            "frames": len(frames),
            "duration": duration,
            "captured_fps": round(len(frames) / max(0.01, frames[-1][0]), 1),
            "events": self.events,
            "mp4": str(out),
        }
        (CLIPS / f"{self.name}.json").write_text(json.dumps(info, indent=2), encoding="utf8")
        print(
            f"  -> {out.name}: {duration}s, {len(frames)} frames ({info['captured_fps']} fps), {out.stat().st_size // 1024} KB",
            flush=True,
        )
        if not keep_frames:
            shutil.rmtree(self.dir, ignore_errors=True)
        return info


class Cursor:
    def __init__(self, page, x=800, y=420):
        self.page = page
        self.x = x
        self.y = y

    async def glide(self, x, y, ms=380, steps=22):
        x0, y0 = self.x, self.y
        delay = max(4, int(ms / steps) - 2)
        for i in range(1, steps + 1):
            k = i / steps
            e = k * k * (3 - 2 * k)
            await self.page.mouse.move(x0 + (x - x0) * e, y0 + (y - y0) * e)
            await self.page.wait_for_timeout(delay)
        self.x, self.y = x, y

    async def click(self, locator, wait_after=120, ms=380):
        box = await locator.bounding_box()
        assert box, "locator has no box"
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        await self.glide(x, y, ms=ms)
        await self.page.wait_for_timeout(70)
        await self.page.mouse.down()
        await self.page.wait_for_timeout(70)
        await self.page.mouse.up()
        await self.page.wait_for_timeout(wait_after)


async def measure(page, selectors=MEASURE_SELECTORS):
    result = await page.evaluate(
        """(sels) => {
          const out = {};
          for (const [key, sel] of Object.entries(sels)) {
            const el = document.querySelector(sel);
            if (!el) continue;
            const r = el.getBoundingClientRect();
            if (!r.width || !r.height) continue;
            out[key] = {x: Math.round(r.x*10)/10, y: Math.round(r.y*10)/10,
                        w: Math.round(r.width*10)/10, h: Math.round(r.height*10)/10};
          }
          return out;
        }""",
        selectors,
    )
    return result


async def measure_all(page, boxes: dict, group: str):
    data = await measure(page)
    data["signs"] = await page.evaluate(
        """() => [...document.querySelectorAll('#signs .sign')].map(e => {
          const r = e.getBoundingClientRect();
          return {text: e.textContent.trim(), x: Math.round(r.x*10)/10, y: Math.round(r.y*10)/10,
                  w: Math.round(r.width*10)/10, h: Math.round(r.height*10)/10};
        }).filter(s => s.w > 0 && s.h > 0)"""
    )
    data["panelRows"] = await page.evaluate(
        """() => [...document.querySelectorAll('#panel .rows button')].slice(0,14).map(e => {
          const r = e.getBoundingClientRect();
          return {text: e.textContent.trim().slice(0,40), x: Math.round(r.x*10)/10, y: Math.round(r.y*10)/10,
                  w: Math.round(r.width*10)/10, h: Math.round(r.height*10)/10};
        })"""
    )
    boxes[group] = data
    print(f"  measured {group}: {list(data)[:8]}", flush=True)


async def new_scene(browser, state: dict | None = None, *, cursor=True, wait_after=600, extra_css=""):
    state = state or make_state()
    context = await browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
    page = await context.new_page()
    await page.route("http://city.test/**", route_handler(state))
    await page.goto("http://city.test/city", wait_until="domcontentloaded")
    await page.locator("#wait").wait_for(state="detached", timeout=90000)
    await page.add_style_tag(content=OVERLAY_CSS + extra_css)
    if cursor:
        await page.evaluate(CURSOR_JS)
    await page.wait_for_timeout(wait_after)
    return context, page, state


async def capture_opening(browser, boxes):
    print("Scene: opening_night", flush=True)
    context, page, state = await new_scene(browser, cursor=False)
    await page.click("#night")
    await page.wait_for_timeout(1500)
    rec = await Recorder(context, page, "opening_night").init()
    await rec.start()
    rec.mark("start")
    await page.mouse.move(800, 460)
    await page.mouse.down()
    for i in range(1, 70):
        k = i / 70
        e = k * k * (3 - 2 * k)
        await page.mouse.move(800 - 105 * e, 460 - 10 * e)
        await page.wait_for_timeout(42)
    await page.mouse.up()
    for _ in range(2):
        await page.mouse.wheel(0, -105)
        await page.wait_for_timeout(520)
    await page.wait_for_timeout(700)
    rec.mark("end")
    await rec.stop_and_encode()
    await context.close()


async def capture_day(browser, boxes):
    print("Scene: day_overview", flush=True)
    context, page, state = await new_scene(browser, cursor=False)
    await measure_all(page, boxes, "day_start")
    rec = await Recorder(context, page, "day_overview").init()
    await rec.start()
    rec.mark("start")
    # hold the overview so pins can point at real district labels
    await page.wait_for_timeout(2600)
    rec.mark("orbit_start")
    await page.mouse.move(720, 450)
    await page.mouse.down()
    for i in range(1, 64):
        k = i / 64
        e = k * k * (3 - 2 * k)
        await page.mouse.move(720 + 96 * e, 450 - 16 * e)
        await page.wait_for_timeout(42)
    await page.mouse.up()
    await page.mouse.wheel(0, 95)
    await page.wait_for_timeout(700)
    rec.mark("end")
    await rec.stop_and_encode()
    await context.close()


async def capture_city_open(browser, boxes):
    print("Scene: city_open", flush=True)
    context, page, state = await new_scene(browser, cursor=True)
    cur = Cursor(page, 800, 430)
    rec = await Recorder(context, page, "city_open").init()
    await rec.start()
    rec.mark("start")
    await cur.click(page.locator("#q"), ms=320)
    await page.keyboard.type("City of Becoming", delay=32)
    await page.wait_for_timeout(360)
    rec.mark("search_typed")
    await measure_all(page, boxes, "search_typed")
    await cur.click(page.locator("#hits button").first, ms=360)
    rec.mark("building_clicked")
    await page.wait_for_timeout(3100)
    rec.mark("building_open")
    await measure_all(page, boxes, "building_open")
    sign = page.locator("#signs .sign").filter(has_text="Research").first
    await cur.click(sign, ms=380)
    rec.mark("floor_clicked")
    await page.wait_for_timeout(1850)
    rec.mark("floor_open")
    await measure_all(page, boxes, "floor_open")
    item = page.locator("#panel .rows button").filter(has_text="A Room That Reads With You").first
    await cur.click(item, ms=380)
    rec.mark("note_clicked")
    await page.wait_for_timeout(1300)
    card = page.locator(".sourceRead .readerOpen").first
    box = await card.bounding_box()
    await cur.glide(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5, ms=380)
    await page.wait_for_timeout(450)
    rec.mark("note_ready")
    await measure_all(page, boxes, "note_ready")
    await rec.stop_and_encode()
    await context.close()


async def setup_reader_state(page):
    await page.locator("#q").click()
    await page.keyboard.type("City of Becoming", delay=8)
    await page.wait_for_timeout(120)
    await page.locator("#hits button").first.click()
    await page.wait_for_timeout(3100)
    await page.locator("#signs .sign").filter(has_text="Research").first.click()
    await page.wait_for_timeout(1850)
    await page.locator("#panel .rows button").filter(has_text="A Room That Reads With You").first.click()
    await page.wait_for_timeout(1300)


async def capture_reader(browser, boxes):
    print("Scene: reader", flush=True)
    context, page, state = await new_scene(
        browser,
        cursor=True,
        wait_after=400,
        extra_css="#reader::backdrop{backdrop-filter:none!important;background:rgba(7,21,44,.82)!important}",
    )
    await setup_reader_state(page)
    await measure_all(page, boxes, "reader_setup")
    cur = Cursor(page, 800, 260)
    await page.wait_for_timeout(250)
    rec = await Recorder(context, page, "reader").init()
    await page.evaluate(
        "() => { window.__wake = setInterval(() => document.dispatchEvent(new MouseEvent('click', {bubbles: true})), 120); }"
    )
    await rec.start()
    rec.mark("start")
    card = page.locator(".sourceRead .readerOpen").first
    await cur.click(card, ms=360, wait_after=120)
    rec.mark("reader_clicked")
    await page.locator("#reader[open]").wait_for()
    await page.locator("#readerBody h3").first.wait_for()
    await page.wait_for_timeout(1700)
    rec.mark("reader_open")
    await measure_all(page, boxes, "reader_open")
    # measure props and toc items too
    boxes["reader_open"]["props"] = await page.evaluate(
        """() => [...document.querySelectorAll('.readerProp')].map(e => {
          const r = e.getBoundingClientRect();
          return {text: e.textContent.trim().slice(0,30), x: Math.round(r.x*10)/10, y: Math.round(r.y*10)/10,
                  w: Math.round(r.width*10)/10, h: Math.round(r.height*10)/10};
        })"""
    )
    boxes["reader_open"]["toc"] = await page.evaluate(
        """() => [...document.querySelectorAll('#readerToc button')].map(e => {
          const r = e.getBoundingClientRect();
          return {text: e.textContent.trim(), x: Math.round(r.x*10)/10, y: Math.round(r.y*10)/10,
                  w: Math.round(r.width*10)/10, h: Math.round(r.height*10)/10};
        })"""
    )
    await cur.glide(660, 520, ms=320)
    total = 620
    steps = 62
    for _ in range(steps):
        await page.mouse.wheel(0, total / steps)
        await page.wait_for_timeout(46)
    rec.mark("scrolled")
    await measure_all(page, boxes, "reader_scrolled")
    await page.wait_for_timeout(600)
    rec.mark("end")
    await rec.stop_and_encode()
    await page.evaluate("() => clearInterval(window.__wake)")
    await context.close()


async def capture_night(browser, boxes):
    print("Scene: night_demo", flush=True)
    context, page, state = await new_scene(browser, cursor=True)
    cur = Cursor(page, 800, 430)
    await page.mouse.move(800, 430)
    await page.wait_for_timeout(100)
    rec = await Recorder(context, page, "night_demo").init()
    await rec.start()
    rec.mark("start")
    await cur.click(page.locator("#night"), ms=400)
    rec.mark("night_clicked")
    await page.wait_for_timeout(1650)
    rec.mark("night_on")
    await cur.glide(760, 470, ms=320)
    await page.mouse.down()
    for i in range(1, 58):
        k = i / 58
        e = k * k * (3 - 2 * k)
        await page.mouse.move(760 - 76 * e, 470 - 9 * e)
        await page.wait_for_timeout(44)
    await page.mouse.up()
    await page.wait_for_timeout(550)
    rec.mark("end")
    await rec.stop_and_encode()
    await context.close()


async def capture_growth(browser, boxes):
    print("Scene: growth", flush=True)
    state = make_state()
    context, page, state = await new_scene(browser, state, cursor=False)
    rec = await Recorder(context, page, "growth").init()
    await rec.start()
    rec.mark("start")
    await page.wait_for_timeout(900)
    new_record = {
        "path": "Projects/lantern-festival.md",
        "id": "demo:Projects/lantern-festival.md",
        "title": "Lantern Festival",
        "type": "project",
        "created": "2026-12-23",
        "updated": "2026-12-23",
        "status": "todo",
        "revision": "ab12cd34ef56",
        "details": {"phase": "Seed"},
        "tags": ["community", "celebration"],
    }
    state["graph"] = copy.deepcopy(state["graph"])
    state["graph"]["version"] = "v2-fictional-demo"
    state["graph"]["records"].append(new_record)
    state["graph"]["links"].extend(
        [
            {"src": "Projects/lantern-festival.md", "dst": "Projects/city-of-becoming.md", "relation": "part of",
             "field": "links", "line": None, "target": None, "heading": None},
            {"src": "Projects/lantern-festival.md", "dst": "Organizations/common-ground.md", "relation": "hosted at",
             "field": "links", "line": None, "target": None, "heading": None},
        ]
    )
    state["docs"]["Projects/lantern-festival.md"] = {
        "path": "Projects/lantern-festival.md",
        "properties": {"id": new_record["id"], "title": "Lantern Festival", "type": "project",
                       "status": "todo", "phase": "Seed", "tags": ["community", "celebration"], "date": "2026-12-23"},
        "text": "## A new light on the waterfront\n\nA small winter festival of lanterns, warm drinks and open studios.",
    }
    rec.mark("vault_changed")
    await page.locator("#news:not([hidden])").wait_for(timeout=9000)
    rec.mark("news_visible")
    await measure_all(page, boxes, "growth_news")
    await page.wait_for_timeout(1000)
    rec.mark("rise")
    await page.wait_for_timeout(3000)
    rec.mark("end")
    info = await rec.stop_and_encode()
    info["news_offset"] = round(info["events"]["news_visible"], 2)
    (CLIPS / "growth.json").write_text(json.dumps(info, indent=2), encoding="utf8")
    await context.close()


async def capture_closing(browser, boxes):
    print("Scene: closing_night", flush=True)
    context, page, state = await new_scene(browser, cursor=False)
    await page.click("#night")
    await page.wait_for_timeout(1500)
    rec = await Recorder(context, page, "closing_night").init()
    await rec.start()
    rec.mark("start")
    await page.mouse.move(690, 430)
    await page.mouse.down()
    for i in range(1, 58):
        k = i / 58
        e = k * k * (3 - 2 * k)
        await page.mouse.move(690 + 90 * e, 430 - 12 * e)
        await page.wait_for_timeout(46)
    await page.mouse.up()
    for _ in range(2):
        await page.mouse.wheel(0, 70)
        await page.wait_for_timeout(480)
    await page.wait_for_timeout(600)
    rec.mark("end")
    await rec.stop_and_encode()
    await context.close()


SCENES = {
    "opening": capture_opening,
    "day": capture_day,
    "city_open": capture_city_open,
    "reader": capture_reader,
    "night": capture_night,
    "growth": capture_growth,
    "closing": capture_closing,
}


async def main():
    names = sys.argv[1:] or list(SCENES)
    boxes_path = ASSETS / "boxes.json"
    boxes = json.loads(boxes_path.read_text(encoding="utf8")) if boxes_path.exists() else {}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", args=["--hide-scrollbars"])
        for name in names:
            await SCENES[name](browser, boxes)
            boxes_path.write_text(json.dumps(boxes, indent=2), encoding="utf8")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
