"""Independent private backup of completed ATLAS cold archive. No source mutations."""
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path,PurePosixPath
from atlas_cold_archive import Client,BASELINE,MAX_TOTAL,sha,verify_chunk,canonical
DATASET="Alijafarital/ATLAS-Cold-History"
def stage(c,folder):
    files={};total=0;summary=[]
    for table,inv in BASELINE.items():
        prefix=f"{table}/{inv['digest']}/full/"
        path=prefix+"manifest.json";raw=c.get(path);m=json.loads(raw)
        if m.get("schema")!="ATLAS_COLD_ARCHIVE_V1" or m.get("status")!="FULL_VERIFIED" or m.get("table")!=table or m.get("inventory")!=inv or m.get("manifest_object")!=path:raise ValueError("source manifest not verified")
        h=hashlib.sha256();n=0;last=0
        def save(name,blob):
            nonlocal total
            if not name.startswith(prefix) or not re.fullmatch(r"[A-Za-z0-9_./-]+",name) or ".." in PurePosixPath(name).parts or name in files:raise ValueError("archive path")
            total+=len(blob)
            if total>MAX_TOTAL+2_000_000:raise ValueError("archive budget")
            p=folder/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(blob);files[name]=sha(blob)
        for item in m["chunks"]:
            name=item["object"]
            if not name.startswith(prefix) or ".." in PurePosixPath(name).parts or item["first_id"]<=last:raise ValueError("chunk order")
            blob=c.get(name);hashes,last=verify_chunk(blob,item)
            for x in hashes:h.update(x.encode("ascii"))
            n+=len(hashes);save(name,blob)
        if n!=inv["count"] or last!=inv["max_id"] or h.hexdigest()!=inv["digest"]:raise ValueError("independent source digest")
        save(path,raw);summary.append({"table":table,"rows":n,"digest":h.hexdigest()})
    return files,total,summary
def main():
    from huggingface_hub import HfApi,hf_hub_download
    token=os.environ["HF_TOKEN"];api=HfApi(token=token)
    who=api.whoami()
    if who.get("name","").casefold()!="alijafarital" or who.get("isPro") is not False or who.get("type")!="user":raise ValueError("free personal HF account not confirmed; no upload")
    c=Client();c.bucket()
    with tempfile.TemporaryDirectory(prefix="atlas-cold-") as root:
        folder=Path(root)/"stage";folder.mkdir()
        files,total,summary=stage(c,folder)
        # Create only this dedicated repository, with private visibility. Never change existing repo visibility.
        api.create_repo(DATASET,repo_type="dataset",private=True,exist_ok=True)
        info=api.repo_info(DATASET,repo_type="dataset")
        if info.private is not True or info.id.casefold()!=DATASET.casefold():raise ValueError("private destination not confirmed")
        evidence={"schema":"ATLAS_INDEPENDENT_BACKUP_V1","tables":summary,"files":files,"bytes":total}
        raw=canonical(evidence);(folder/"backup-manifest.json").write_bytes(raw)
        files["backup-manifest.json"]=sha(raw)
        commit=api.upload_folder(repo_id=DATASET,repo_type="dataset",folder_path=folder,commit_message="Verified private ATLAS historical backup")
        rev=commit.oid
        if not re.fullmatch(r"[a-f0-9]{40}",rev):raise ValueError("backup revision")
        readback=Path(root)/"independent-readback";readback.mkdir()
        for name,digest in files.items():
            p=hf_hub_download(repo_id=DATASET,repo_type="dataset",filename=name,revision=rev,token=token,force_download=True,cache_dir=str(Path(root)/"readback"))
            blob=Path(p).read_bytes()
            if sha(blob)!=digest:raise ValueError("independent backup readback")
            dest=readback/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(blob)
        if api.repo_info(DATASET,repo_type="dataset",revision=rev).private is not True:raise ValueError("private destination changed")
        print("INDEPENDENT_PRIVATE_BACKUP_VERIFIED",rev,"rows",sum(x["rows"] for x in summary),"bytes",total,flush=True)
        from atlas_cold_restore import restore
        proof=restore(readback)
        print("ATLAS_RESTORE_ACCEPTANCE",json.dumps({"revision":rev,"backup":DATASET,**proof}),flush=True)
        # Explicitly enabled only by the authorized migration workflow after all independent checks.
        if os.environ.get("ATLAS_COMPACT_VERIFIED_HISTORY")=="1":
            if proof!={"status":"PASS","tables":2,"rows":89835}:raise ValueError("restore acceptance mismatch")
            # Test precisely the same SQL against the isolated restored data first.
            from atlas_cold_restore import test_compaction
            test_compaction(Path(__file__).resolve().parents[1]/"ops/compact-verified-history.sql",rev)
            result=c.rpc("atlas_compact_history_v1",{"p_revision":rev,"p_run_id":os.environ["GITHUB_RUN_ID"],"p_restore_rows":89835})
            if result.get("atlas_deep_4h_snapshots",{}).get("hot_count")!=162 or result.get("atlas_tse_snapshots",{}).get("hot_count")!=5020:raise ValueError("compaction receipt mismatch")
            print("ATLAS_COMPACTION_COMMITTED",json.dumps(result),flush=True)

if __name__=="__main__":
    try:main()
    except Exception as e:
        print("INDEPENDENT_BACKUP_FAILED",type(e).__name__,str(e)[:120] if isinstance(e,ValueError) else "check private repository permission or storage quota",file=sys.stderr);sys.exit(1)
