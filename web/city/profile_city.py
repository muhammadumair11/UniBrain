"""Measure the packaged renderer in Chrome against a fixed, synthetic city."""

import json
from itertools import pairwise
from pathlib import Path

from playwright.sync_api import sync_playwright

# Instrument WebGL in the test page only. Count actual draws, including shadow passes.
PROBE = """
const gl = WebGL2RenderingContext.prototype;
let width=0, target=null;
window.samples=[];
const extensions=new WeakSet();
const getExtension=gl.getExtension;
gl.getExtension=function(name){
  const ext=getExtension.call(this,name);
  if(name==='WEBGL_multi_draw' && ext && !extensions.has(ext)){
    extensions.add(ext);
    for(const method of ['multiDrawArraysWEBGL','multiDrawElementsWEBGL']){
      const draw=ext[method];
      ext[method]=function(...args){
        const f=samples.at(-1);
        if(f)f.draws++;
        return draw.apply(this,args);
      };
    }
  }
  return ext;
};
const wrap=(name,fn)=>{
  const orig=gl[name];
  gl[name]=function(...args){fn(...args);return orig.apply(this,args)};
};
wrap('bindFramebuffer',(mode,f)=>{if(mode!==36008) target=f});
wrap('viewport',(x,y,w)=>width=w);
wrap('clear',mask=>{
  if(!target && (mask&16384)) samples.push({t:performance.now(),draws:0,shadow:0});
});
for(const method of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced']){
  wrap(method,()=>{
    const frame=samples.at(-1);
    if(!frame)return;
    if(target && (width===4096||width===3072))frame.shadow++;
    else frame.draws++;
  });
}
"""
shell = (Path(__file__).resolve().parents[2] / "src/brain/interfaces/vault_city.html").read_text(
    encoding="utf8"
)
records = [
    dict(path=f"{kind}{i}.md", title=f"{kind} {i}", type=kind)
    for kind, n in [("project", 8), ("person", 32), ("note", 80)]
    for i in range(n)
]
graph = dict(
    schema_version=1,
    version="test",
    today="2026-12-21",
    records=records,
    links=[dict(src=f"project{i % 8}.md", dst=r["path"]) for i, r in enumerate(records[8:])],
)
html = shell.replace(
    'id="vault-data"></script>', 'id="vault-data">' + json.dumps(graph) + "</script>"
)


def measure(page, label):
    page.wait_for_timeout(3500)
    page.evaluate("samples.length=0")
    page.wait_for_timeout(3000)
    frames = page.evaluate("samples.slice(0,-1)")
    times = sorted(round(b["t"] - a["t"], 1) for a, b in pairwise(frames))
    print(
        label,
        len(frames),
        "frames, median ms",
        times[len(times) // 2] if times else None,
        "scene and shadow draws/frame",
        [round(sum(f[k] for f in frames) / max(1, len(frames))) for k in ("draws", "shadow")],
        "JS heap MiB",
        page.evaluate("Math.round(performance.memory.usedJSHeapSize/1048576)"),
        flush=True,
    )
    return frames


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 960, "height": 640})
    page.add_init_script(PROBE)
    page.route(
        "http://city.test/**",
        lambda route: (
            route.fulfill(content_type="application/json", body="null")
            if "city-data" in route.request.url
            else route.fulfill(content_type="text/html", body=html)
        ),
    )
    page.goto("http://city.test/city")
    page.locator("#wait").wait_for(state="detached", timeout=60000)
    print("ready ms", page.evaluate("Math.round(performance.now())"), flush=True)
    idle = measure(page, "City")
    assert idle and all(not f["shadow"] for f in idle)
    page.evaluate("samples.length=0")
    page.click("#night")
    page.wait_for_timeout(1000)
    transition = page.evaluate("samples.slice(1,-1)")
    assert transition and not any(f["shadow"] for f in transition)
    print("Lighting transition frames", len(transition), flush=True)
    page.mouse.move(470, 300)
    page.mouse.down()
    page.mouse.move(530, 330, steps=12)
    page.mouse.up()
    page.mouse.move(2, 2)
    page.fill("#q", "project 0")
    page.locator("#hits button").first.click()
    page.mouse.move(2, 2)
    page.locator(".sourceRead").first.wait_for()
    assert page.evaluate("samples.some(f=>f.shadow>0)")
    reading = measure(page, "Open project")
    assert reading and all(not f["shadow"] for f in reading)
    page.evaluate("samples.length=0")
    page.locator("#panel ul button").first.click()
    page.wait_for_timeout(1200)
    assert page.evaluate("samples.some(f=>f.shadow>0)")
    assert not any(f["shadow"] for f in measure(page, "Floor"))
    print("Shadow cache refreshed on floor change", flush=True)
    browser.close()
