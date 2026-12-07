"""One-time, group-only non-trading acceptance probe; no uncertain retries."""
import datetime
import json
import os
from pathlib import Path
from atlas.research.backup_alert_delivery import git
from atlas.research.liquidity_worker import send_telegram

def main():
    root=Path(os.environ["GITHUB_WORKSPACE"])
    path=root/"p0-telegram-probe.json"
    if path.exists():
        existing=json.loads(path.read_text())
        print("P0_TELEGRAM_PROBE_PREVIOUS:",existing["status"],flush=True)
        return
    dest=os.getenv("TELEGRAM_GROUP_CHAT_ID","").strip()
    if not dest or not os.getenv("TELEGRAM_TOKEN"):
        raise RuntimeError("P0 Telegram group not configured")
    def save(status):
        state={"status":status,"run_id":os.getenv("GITHUB_RUN_ID",""),
               "at":datetime.datetime.now(datetime.timezone.utc).isoformat()}
        path.write_text(json.dumps(state,sort_keys=True,separators=(",",":")))
        git(root,"add",path.name)
        git(root,"-c","user.name=ATLAS","-c","user.email=github-actions[bot]@users.noreply.github.com",
            "commit","-m","Record P0 Telegram diagnostic "+status)
        git(root,"push","origin","HEAD:refs/heads/atlas-market-feed")
    save("CLAIMED")
    result,response,_=send_telegram(dest,"ATLAS V4 | تست یک‌باره سلامت ارسال تلگرام — پیام آزمایشی، بدون سیگنال یا سفارش معاملاتی.")
    mid=(response or {}).get("result",{}).get("message_id")
    status="API_ACKNOWLEDGED" if result=="sent" and type(mid) is int and mid>0 else "UNCONFIRMED"
    save(status)
    print("P0_TELEGRAM_PROBE:",status,flush=True)
    if status!="API_ACKNOWLEDGED":raise RuntimeError("P0 diagnostic delivery not confirmed; no automatic retry")

if __name__=="__main__":
    main()
