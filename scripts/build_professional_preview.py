"""Build a static professional preview, no market/private snapshots or credentials."""
from pathlib import Path
import shutil
import html
import re
import subprocess
import sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from atlas_reliability_policy import desk_url
subprocess.run(["node", "--test", "tests/atlas-v6-policy.test.cjs", "tests/atlas-v6-transport.test.cjs", "tests/atlas-copilot.test.cjs"], cwd=root, check=True)
subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_v6_policy_adapter.py"], cwd=root, check=True)
out=root/"_professional"
if out.exists():shutil.rmtree(out)
out.mkdir()
for name in ("desk","docs","assets","jev"):(out/name).mkdir()
allowed={".html",".css",".js",".mjs",".svg",".png",".webmanifest",".ico",".woff",".woff2"}
for src,dsts in [(root/"docs",[out/"desk",out/"docs"]),(root/"assets",[out/"assets"])]:
    for p in src.iterdir():
        if p.is_file() and p.suffix in allowed:
            for dst in dsts:shutil.copy2(p,dst/p.name)
shutil.copy2(root/"jev.html",out/"jev/index.html")
shutil.copy2(root/"atlas-dashboard.html",out/"atlas-dashboard.html")
(out/"index.html").write_text('<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="0;url=./desk/"><title>ATLAS Professional Terminal</title></head><body><a href="./desk/">Launch ATLAS Terminal</a></body></html>',encoding="utf8")
(out/"404.html").write_text('<!doctype html><title>ATLAS | Not found</title><p>Resource not found.</p><a href="/desk/">Open terminal</a>',encoding="utf8")
(out/"release.txt").write_text(subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()+"\n",encoding="ascii")
(out/"_redirects").write_text("/ /desk/ 302\n",encoding="utf8")
(out/"_headers").write_text("/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n/desk/sw.js\n  Cache-Control: no-cache\n/docs/sw.js\n  Cache-Control: no-cache\n",encoding="utf8")
subprocess.run([sys.executable,str(root/"scripts/build_atlas_app.py"),"--site",str(out)],check=True)
public_url=html.escape(desk_url(),quote=True)
for page in out.rglob("*.html"):
    body=page.read_text(encoding="utf8")
    if re.search(r"<head(?:\\s[^>]*)?>",body,re.I):
        body=re.sub(r"<head(?:\\s[^>]*)?>",lambda m:m.group(0)+f'<meta name="atlas-public-url" content="{public_url}">',body,count=1,flags=re.I)
        page.write_text(body,encoding="utf8")
assert not list(out.rglob("*.json"))
assert not list(out.rglob("*.py"))
assert all(p.stat().st_size<=25*1024*1024 for p in out.rglob("*") if p.is_file())
print("PROFESSIONAL_STATIC_BUILD_PASS",sum(p.is_file() for p in out.rglob("*")))
