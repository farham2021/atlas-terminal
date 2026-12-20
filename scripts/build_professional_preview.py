"""Build a static professional preview, no market/private snapshots or credentials."""
from pathlib import Path
import shutil
import subprocess
import sys
root=Path(__file__).resolve().parents[1]
subprocess.run(["node","--test","tests/atlas-copilot.test.cjs","tests/atlas-market-sessions.test.cjs"],cwd=root,check=True)
out=root/"_professional"
if out.exists():shutil.rmtree(out)
out.mkdir()
for name in ("desk","docs","assets","jev"):(out/name).mkdir()
allowed={".html",".css",".js",".mjs",".svg",".png",".webmanifest",".ico",".woff",".woff2"}
for src,dsts in [(root/"docs",[out/"desk",out/"docs"]),(root/"assets",[out/"assets"])]:
    for p in src.iterdir():
        if p.is_file() and p.suffix in allowed:
            for dst in dsts:shutil.copy2(p,dst/p.name)
from v7_release_surface import render as render_v7
release_sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
v7_overview,v7_research=render_v7(root,release_sha)
for target in (out/"desk/index.html",out/"docs/index.html"):
    page=target.read_text()
    overview='<div data-v61-pane="overview" class="v61-pane">'
    performance='<div data-v61-pane="performance" class="v61-pane" hidden>'
    if page.count(overview)!=1 or page.count(performance)!=1:raise ValueError("V7_SURFACE_ANCHORS")
    live_details='<div id="v61-performance-details"></div>'
    if page.count(live_details)!=1:raise ValueError("V7_LIVE_JOURNAL_ANCHOR")
    page=page.replace(overview,overview+v7_overview).replace(live_details,live_details+v7_research)
    target.write_text(page)
shutil.copy2(root/"jev.html",out/"jev/index.html")
shutil.copy2(root/"atlas-dashboard.html",out/"atlas-dashboard.html")
(out/"index.html").write_text('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="0;url=./desk/"><title>ATLAS Professional Terminal</title></head><body><a href="./desk/">Launch ATLAS Terminal</a></body></html>',encoding="utf8")
(out/"404.html").write_text('<!doctype html><title>ATLAS | Not found</title><p>Resource not found.</p><a href="/desk/">Open terminal</a>',encoding="utf8")
(out/"release.txt").write_text(subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()+"\n",encoding="ascii")
(out/"_redirects").write_text("/ /desk/ 302\n",encoding="utf8")
(out/"_headers").write_text("/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n  Strict-Transport-Security: max-age=31536000\n  Content-Security-Policy: object-src 'none'; base-uri 'self'; frame-ancestors 'self' https://web.telegram.org; form-action 'self'; upgrade-insecure-requests\n  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()\n  X-Permitted-Cross-Domain-Policies: none\n/desk/sw.js\n  Cache-Control: no-cache\n/docs/sw.js\n  Cache-Control: no-cache\n",encoding="utf8")
subprocess.run([sys.executable,str(root/"scripts/build_atlas_app.py"),"--site",str(out)],check=True)
assert not list(out.rglob("*.json"))
assert not list(out.rglob("*.py"))
assert all(p.stat().st_size<=25*1024*1024 for p in out.rglob("*") if p.is_file())
print("PROFESSIONAL_STATIC_BUILD_PASS",sum(p.is_file() for p in out.rglob("*")))
