"""Persist the already observed public scan via the existing idempotent RPC.
No claims, Telegram sends, trading actions or schema changes.
"""
import json
import os
import re
import sys
import urllib.error
from pathlib import Path
from atlas.research.liquidity_worker import database

def main(path):
    if not os.getenv("SUPABASE_URL") or not os.getenv("SUPABASE_SERVICE_ROLE_KEY"):
        raise RuntimeError("SUPABASE_STORAGE_UNAVAILABLE: configuration missing")
    rows=json.loads(Path(path).read_text())
    if not isinstance(rows,list) or not any(r.get("quant_score") is not None for r in rows):
        raise RuntimeError("SUPABASE_STORAGE_UNAVAILABLE: no verified observations")
    try:
        saved=sum(database("rpc/atlas_save_liquidity",{"p_rows":rows[i:i+50]}) for i in range(0,len(rows),50))
        # Verify the latest exact closed-bar identity was persisted; do not expose any secrets.
        from urllib.parse import urlencode
        sample=next(r for r in rows if r.get("quant_score") is not None)
        query=urlencode({"select":"symbol,candle_close,venue,timeframe","symbol":"eq."+sample["symbol"],"venue":"eq."+sample["venue"],"timeframe":"eq."+sample["timeframe"],"candle_close":"eq."+sample["candle_close"],"model_version":"eq."+sample["model_version"],"limit":1})
        confirmed=database("atlas_liquidity_signals?"+query,method="GET")
        if not confirmed:raise RuntimeError("SUPABASE_STORAGE_READBACK_MISSING")
    except urllib.error.HTTPError as exc:
        # Only expose recognized restriction identifiers, never raw API responses.
        detail=exc.read(16384).decode("utf-8",errors="replace")
        known=sorted(set(re.findall(r"\b(?:exceed(?:ed)?_(?:egress|db_size|storage|compute|functions|realtime|database_size)_quota|overdue_payment)\b",detail,re.I)))
        print("SUPABASE_RESTRICTION_REASON:",",".join(known) if known else "UNVERIFIED",flush=True)
        raise RuntimeError("SUPABASE_STORAGE_HTTP_"+str(exc.code)) from None
    except (OSError,ValueError,TypeError,KeyError) as exc:
        raise RuntimeError("SUPABASE_STORAGE_FAILED_"+type(exc).__name__) from None
    print("SUPABASE_STORAGE_VERIFIED: saved="+str(saved)+"; submitted="+str(len(rows))+"; sample closed-bar readback confirmed")

if __name__=="__main__":
    main(sys.argv[1])
