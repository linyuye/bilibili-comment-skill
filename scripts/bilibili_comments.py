"""Bilibili 评论抓取 Skill 的统一 CLI。凭证只从当前进程环境读取。"""
from __future__ import annotations
import argparse, csv, json, os, re, subprocess, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import requests

SUPPORTED = {1: "视频稿件", 11: "相簿（图片动态）", 17: "动态（纯文字动态&分享）"}
TYPE_NAMES = {1:"视频稿件",2:"话题",4:"活动",5:"小视频",6:"小黑屋封禁信息",7:"公告信息",8:"直播活动",9:"活动稿件",10:"直播公告",11:"相簿（图片动态）",12:"专栏",13:"票务",14:"音频",15:"风纪委员会",16:"点评",17:"动态（纯文字动态&分享）",18:"播单",19:"音乐播单",20:"漫画",21:"漫画",22:"漫画",33:"课程"}
BASE = "https://api.bilibili.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
FIELDS = ["comment_id","parent_id","user_id","username","sex","text","like_count","published_at","ip_location","level","reply_count","is_top","target","type","raw_json"]
def parse_formats(value: str) -> list[str]:
    values=[x.strip().lower() for x in value.split(",") if x.strip()]
    if "json" in values: values=["jsonl" if x=="json" else x for x in values]
    unknown=set(values)-{"csv","jsonl","parquet"}
    if unknown: raise ValueError(f"不支持的输出格式: {', '.join(sorted(unknown))}")
    return list(dict.fromkeys(values))

def resolve_credentials() -> tuple[str, str]:
    cookie, jct = os.getenv("BILI_COOKIE", ""), os.getenv("BILI_JCT", "")
    if cookie and jct: return cookie, jct
    try:
        from qr_login import login
        result = login()
        return result["cookie"], result["bili_jct"]
    except Exception as exc:
        raise RuntimeError(f"二维码登录失败：{exc}") from exc

def classify(target: str, explicit_type: int | None = None) -> dict[str, Any]:
    target = target.strip()
    bv = re.search(r"BV[0-9A-Za-z]+", target)
    if bv: return {"kind":"video", "bvid":bv.group(0), "type":1}
    av = re.search(r"(?:/|^)av(\d+)", target, re.I)
    if av: return {"kind":"video", "oid":av.group(1), "type":1}
    if re.search(r"/(opus|dynamic|t)\b", target, re.I):
        nums = re.findall(r"\d+", target); return {"kind":"dynamic", "oid":nums[-1] if nums else target, "type":explicit_type or 17}
    if re.fullmatch(r"\d+", target): return {"kind":"numeric", "oid":target, "type":explicit_type or (17 if len(target) >= 13 else 1)}
    return {"kind":"url", "url":target, "type":explicit_type}

def headers(cookie: str | None = None, jct: str | None = None) -> dict[str,str]:
    h = {"User-Agent": UA, "Accept": "application/json"}
    if cookie: h["Cookie"] = cookie
    if jct: h["csrf"] = jct
    return h

def request_json(session: requests.Session, url: str, **kwargs: Any) -> dict[str,Any]:
    kwargs.setdefault("timeout", 30); r = session.get(url, **kwargs); r.raise_for_status(); payload = r.json()
    if payload.get("code", 0) != 0: raise RuntimeError(f"Bilibili API {payload.get('code')}: {payload.get('message','unknown error')}")
    return payload

def published(ts: Any) -> str | None:
    try: return datetime.fromtimestamp(int(ts), timezone.utc).astimezone().isoformat()
    except (TypeError, ValueError, OSError): return None

def normalize(reply: dict[str,Any], target: str, typ: int, parent_id: str | None = None, is_top: bool = False) -> dict[str,Any]:
    member = reply.get("member") or {}; content = reply.get("content") or {}; control = reply.get("reply_control") or {}
    return {"comment_id":str(reply.get("rpid", "")), "parent_id":parent_id, "user_id":str(member.get("mid", "")), "username":member.get("uname", ""), "sex":member.get("sex", ""), "text":content.get("message", ""), "like_count":reply.get("like", 0), "published_at":published(reply.get("ctime")), "ip_location":str(control.get("location") or "").replace("IP属地：", ""), "level":(member.get("level_info") or {}).get("current_level"), "reply_count":reply.get("rcount", 0), "is_top":bool(is_top), "target":target, "type":typ, "raw_json":json.dumps(reply, ensure_ascii=False, separators=(",", ":"))}

def fetch_comments(target: str, typ: int, pages: int, cookie: str, jct: str, ps: int = 20, delay: float = .35, checkpoint: Path | None = None, pause_file: Path | None = None):
    if pages <= 0 or ps <= 0: raise ValueError("pages 和 ps 必须为正数")
    if typ not in SUPPORTED: raise RuntimeError(f"已识别 type={typ}（{TYPE_NAMES.get(typ,'未知')}），首版暂不支持抓取")
    rows: list[dict[str,Any]] = []; seen: set[str] = set(); failures: list[str] = []; raw_count = 0; completed_pages: set[int] = set()
    if checkpoint and checkpoint.exists():
        try:
            saved=json.loads(checkpoint.read_text(encoding="utf-8")); rows=saved.get("rows",[]); seen=set(saved.get("seen",[])); completed_pages=set(saved.get("completed_pages",[])); raw_count=int(saved.get("raw_count",len(rows)))
        except (OSError, ValueError): pass
    with requests.Session() as s:
        h = headers(cookie, jct)
        first = request_json(s, f"{BASE}/x/v2/reply/main", params={"next":1,"type":typ,"oid":target,"ps":ps,"mode":3}, headers=h)
        top = [] if completed_pages else ((first.get("data") or {}).get("top_replies") or [])
        def add(reply: dict[str,Any], parent: str|None=None, top_flag: bool=False):
            nonlocal raw_count
            raw_count += 1
            rid = str(reply.get("rpid", ""))
            if rid and rid not in seen: seen.add(rid); rows.append(normalize(reply, target, typ, parent, top_flag))
        for reply in top: add(reply, None, True)
        for page in range(1, pages + 1):
            if pause_file and pause_file.exists():
                if checkpoint: checkpoint.write_text(json.dumps({"rows":rows,"seen":list(seen),"completed_pages":list(completed_pages),"raw_count":raw_count},ensure_ascii=False),encoding="utf-8")
                raise RuntimeError("任务已暂停")
            if page in completed_pages: continue
            try:
                payload = request_json(s, f"{BASE}/x/v2/reply/main", params={"next":page,"type":typ,"oid":target,"ps":ps,"mode":3}, headers=h)
                replies = ((payload.get("data") or {}).get("replies") or [])
                if not replies: break
                for reply in replies:
                    root = str(reply.get("rpid", "")); add(reply); count = int(reply.get("rcount") or 0)
                    for pn in range(1, (count + ps - 1) // ps + 1):
                        try:
                            child = request_json(s, f"{BASE}/x/v2/reply/reply", params={"type":typ,"oid":target,"ps":ps,"pn":pn,"root":root}, headers=h)
                            for sub in ((child.get("data") or {}).get("replies") or []): add(sub, root)
                        except Exception as exc: failures.append(f"reply:{root}:{pn}:{exc}")
                        time.sleep(delay)
                time.sleep(delay)
                completed_pages.add(page)
                if checkpoint: checkpoint.write_text(json.dumps({"rows":rows,"seen":list(seen),"completed_pages":list(completed_pages),"raw_count":raw_count},ensure_ascii=False),encoding="utf-8")
            except Exception as exc: failures.append(f"main:{page}:{exc}"); time.sleep(min(8, delay * (len(failures)+1)))
    return rows, {"pages_requested":pages,"pages_failed":failures,"raw_count":raw_count,"deduplicated":max(0,raw_count-len(rows))}

def write_outputs(rows: list[dict[str,Any]], out_dir: Path, formats: list[str]) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True); paths=[]
    if "json" in formats or "jsonl" in formats:
        p=out_dir/"comments.jsonl"; p.write_text("\n".join(json.dumps(r,ensure_ascii=False) for r in rows)+("\n" if rows else ""),encoding="utf-8"); paths.append(str(p))
    if "csv" in formats:
        p=out_dir/"comments.csv"
        with p.open("w",newline="",encoding="utf-8-sig") as f: w=csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
        paths.append(str(p))
    if "parquet" in formats:
        try:
            import pandas as pd
            p=out_dir/"comments.parquet"; pd.DataFrame(rows, columns=FIELDS).to_parquet(p,index=False); paths.append(str(p))
        except ImportError: raise RuntimeError("Parquet 输出需要 pandas 和 pyarrow，请运行 pip install pandas pyarrow")
    return paths

def task_dir(work_dir: str|None) -> Path:
    p=Path(work_dir or f"bilibili-task-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"); p.mkdir(parents=True,exist_ok=True); return p
def save_state(p: Path, state: dict[str,Any]): (p/"manifest.json").write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding="utf-8")

def run_single(args: argparse.Namespace, p: Path, task_id: str) -> dict[str,Any]:
    parsed=classify(args.target,args.type); typ=parsed.get("type"); oid=parsed.get("oid")
    cookie, jct = resolve_credentials()
    if parsed.get("bvid"):
        with requests.Session() as s:
            view=request_json(s,f"{BASE}/x/web-interface/view",params={"bvid":parsed["bvid"]},headers=headers(cookie,jct))
            oid=str((view.get("data") or {}).get("aid"))
    if not typ: raise RuntimeError("无法确定评论区 type，请使用 --type（例如 1、11、17）")
    if not oid: raise RuntimeError("无法从目标解析 oid")
    rows,meta=fetch_comments(oid,typ,args.pages,cookie,jct,args.ps,checkpoint=p/"checkpoint.json",pause_file=p/"pause.request")
    paths=write_outputs(rows,p,parse_formats(args.formats))
    meta.update({"task_id":task_id,"status":"completed","target":args.target,"oid":oid,"type":typ,"count":len(rows),"output_files":paths}); save_state(p,meta); return meta

def fetch_user_targets(uid: str, cookie: str, jct: str, max_targets: int, typ_filter: int | None = None, since: str | None = None, until: str | None = None) -> list[dict[str,Any]]:
    out=[]; offset=""
    def in_range(item: dict[str,Any]) -> bool:
        author=((item.get("modules") or {}).get("module_author") or {}); raw=author.get("pub_ts") or item.get("pub_ts")
        if not (since or until) or raw is None: return True
        try: ts=float(raw); return (not since or ts >= datetime.fromisoformat(since).timestamp()) and (not until or ts <= datetime.fromisoformat(until).timestamp())
        except ValueError: return True
    with requests.Session() as s:
        for _ in range(max(1, (max_targets + 19)//20)):
            payload=request_json(s, f"{BASE}/x/polymer/web-dynamic/v1/feed/space", params={"host_mid":uid,"offset":offset,"timezone_offset":-480,"platform":"web","features":"itemOpusStyle"}, headers=headers(cookie,jct))
            data=payload.get("data") or {}; items=data.get("items") or []
            if not items: break
            for item in items:
                if not in_range(item): continue
                basic=item.get("basic") or {}; oid=basic.get("comment_id_str") or item.get("id_str") or item.get("id"); typ=basic.get("comment_type") or item.get("type")
                if oid and typ and (typ_filter is None or int(typ)==typ_filter): out.append({"oid":str(oid),"type":int(typ)})
                if len(out)>=max_targets: return out
            offset=str(data.get("offset") or "")
            if not data.get("has_more") or not offset: break
    return out

def run_batch(args: argparse.Namespace, p: Path, task_id: str) -> dict[str,Any]:
    cookie, jct = resolve_credentials()
    targets=fetch_user_targets(args.uid,cookie,jct,args.max_targets,args.type,args.since,args.until); failed=[]; total=0; files=[]
    for i,t in enumerate(targets):
        try:
            if (p/"pause.request").exists(): raise RuntimeError("任务已暂停")
            rows,_=fetch_comments(t["oid"],t["type"],args.pages,cookie,jct,args.ps,checkpoint=p/f"checkpoint-{i+1:03d}.json",pause_file=p/"pause.request"); sub=p/f"target-{i+1:03d}-{t['oid']}"; files.extend(write_outputs(rows,sub,parse_formats(args.formats))); total+=len(rows)
        except Exception as exc: failed.append({"target":t,"error":str(exc)})
    (p/"failed_targets.json").write_text(json.dumps(failed,ensure_ascii=False,indent=2),encoding="utf-8")
    state={"task_id":task_id,"status":"completed" if not failed else "completed_with_failures","uid":args.uid,"targets":len(targets),"failed_targets":len(failed),"comments":total,"output_files":files}; save_state(p,state); return state

def worker(args: argparse.Namespace):
    p=Path(args.work_dir); tid=args.task_id; save_state(p,{"task_id":tid,"status":"running","work_dir":str(p),"started_at":datetime.now().isoformat()})
    try: run_single(args,p,tid)
    except Exception as exc: save_state(p,{"task_id":tid,"status":"paused" if "已暂停" in str(exc) else "failed","error":str(exc),"work_dir":str(p)})

def batch_worker(args: argparse.Namespace):
    p=Path(args.work_dir); tid=args.task_id; save_state(p,{"task_id":tid,"status":"running","work_dir":str(p),"uid":args.uid,"started_at":datetime.now().isoformat()})
    try: run_batch(args,p,tid)
    except Exception as exc: save_state(p,{"task_id":tid,"status":"paused" if "已暂停" in str(exc) else "failed","error":str(exc),"work_dir":str(p)})

def main() -> None:
    ap=argparse.ArgumentParser(description="Bilibili comments skill"); sp=ap.add_subparsers(dest="cmd",required=True)
    c=sp.add_parser("crawl"); c.add_argument("--target",required=True); c.add_argument("--type",type=int); c.add_argument("--pages",type=int,default=20); c.add_argument("--ps",type=int,default=20); c.add_argument("--formats",default="csv,jsonl,parquet"); c.add_argument("--work-dir"); c.add_argument("--background",action="store_true")
    b=sp.add_parser("crawl-user"); b.add_argument("--uid",required=True); b.add_argument("--type",type=int); b.add_argument("--pages",type=int,default=20); b.add_argument("--ps",type=int,default=20); b.add_argument("--max-targets",type=int,default=100); b.add_argument("--since"); b.add_argument("--until"); b.add_argument("--formats",default="csv,jsonl,parquet"); b.add_argument("--work-dir"); b.add_argument("--background",action="store_true")
    w=sp.add_parser("_worker"); w.add_argument("--task-id",required=True); w.add_argument("--target",required=True); w.add_argument("--type",type=int); w.add_argument("--pages",type=int,default=20); w.add_argument("--ps",type=int,default=20); w.add_argument("--formats",default="csv,jsonl,parquet"); w.add_argument("--work-dir",required=True)
    bw=sp.add_parser("_batch-worker"); bw.add_argument("--task-id",required=True); bw.add_argument("--uid",required=True); bw.add_argument("--type",type=int); bw.add_argument("--pages",type=int,default=20); bw.add_argument("--ps",type=int,default=20); bw.add_argument("--max-targets",type=int,default=100); bw.add_argument("--since"); bw.add_argument("--until"); bw.add_argument("--formats",default="csv,jsonl,parquet"); bw.add_argument("--work-dir",required=True)
    for n in ("status","resume","pause","cancel"): x=sp.add_parser(n); x.add_argument("--work-dir",required=True)
    a=ap.parse_args()
    if a.cmd=="_worker": worker(a); return
    if a.cmd=="_batch-worker": batch_worker(a); return
    if a.cmd=="crawl-user":
        if a.max_targets>100: ap.error("超过默认批量上限 100 个目标，请先获得用户确认")
        if a.pages<=0 or a.ps<=0: ap.error("pages 和 ps 必须为正数")
        p=task_dir(a.work_dir); tid=str(uuid.uuid4()); save_state(p,{"task_id":tid,"status":"queued","work_dir":str(p),"uid":a.uid}); (p/"request.json").write_text(json.dumps({"kind":"crawl-user","uid":a.uid,"type":a.type,"pages":a.pages,"ps":a.ps,"max_targets":a.max_targets,"since":a.since,"until":a.until,"formats":a.formats},ensure_ascii=False),encoding="utf-8")
        if getattr(a,"background",False):
            child_env=os.environ.copy()
            if not child_env.get("BILI_COOKIE") or not child_env.get("BILI_JCT"):
                child_env["BILI_COOKIE"], child_env["BILI_JCT"] = resolve_credentials()
            cmd=[sys.executable,str(Path(__file__).resolve()),"_batch-worker","--task-id",tid,"--uid",a.uid,"--pages",str(a.pages),"--ps",str(a.ps),"--max-targets",str(a.max_targets),"--formats",a.formats,"--work-dir",str(p)]
            if a.type is not None: cmd += ["--type",str(a.type)]
            if a.since: cmd += ["--since",a.since]
            if a.until: cmd += ["--until",a.until]
            flags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0)|getattr(subprocess,"DETACHED_PROCESS",0); proc=subprocess.Popen(cmd,env=child_env,creationflags=flags,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); (p/"pid.txt").write_text(str(proc.pid),encoding="utf-8"); print(json.dumps({"task_id":tid,"status":"queued","work_dir":str(p)},ensure_ascii=False)); return
        try: print(json.dumps(run_batch(a,p,tid),ensure_ascii=False))
        except Exception as exc: save_state(p,{"task_id":tid,"status":"failed","error":str(exc)}); ap.error(str(exc))
        return
    if a.cmd=="crawl":
        if a.pages>20: ap.error("超过默认单目标上限 20 页，请先获得用户确认")
        if a.pages<=0 or a.ps<=0: ap.error("pages 和 ps 必须为正数")
        try: parse_formats(a.formats)
        except ValueError as exc: ap.error(str(exc))
        p=task_dir(a.work_dir); tid=str(uuid.uuid4()); save_state(p,{"task_id":tid,"status":"queued","work_dir":str(p),"target":a.target})
        (p/"request.json").write_text(json.dumps({"kind":"crawl","target":a.target,"type":a.type,"pages":a.pages,"ps":a.ps,"formats":a.formats},ensure_ascii=False),encoding="utf-8")
        if a.background:
            child_env=os.environ.copy()
            if not child_env.get("BILI_COOKIE") or not child_env.get("BILI_JCT"):
                child_env["BILI_COOKIE"], child_env["BILI_JCT"] = resolve_credentials()
            cmd=[sys.executable,str(Path(__file__).resolve()),"_worker","--task-id",tid,"--target",a.target,"--pages",str(a.pages),"--ps",str(a.ps),"--formats",a.formats,"--work-dir",str(p)]; flags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0)|getattr(subprocess,"DETACHED_PROCESS",0); proc=subprocess.Popen(cmd,env=child_env,creationflags=flags,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); (p/"pid.txt").write_text(str(proc.pid),encoding="utf-8"); print(json.dumps({"task_id":tid,"status":"queued","work_dir":str(p)},ensure_ascii=False))
        else:
            try: print(json.dumps(run_single(a,p,tid),ensure_ascii=False))
            except Exception as exc: save_state(p,{"task_id":tid,"status":"failed","error":str(exc)}); ap.error(str(exc))
    else:
        p=Path(a.work_dir); state=json.loads((p/"manifest.json").read_text(encoding="utf-8"));
        if a.cmd=="resume" and (p/"request.json").exists():
            req=json.loads((p/"request.json").read_text(encoding="utf-8")); ns=argparse.Namespace(**{k:v for k,v in req.items() if k!="kind"}); ns.work_dir=str(p)
            try: print(json.dumps(run_single(ns,p,state.get("task_id","")) if req.get("kind")=="crawl" else run_batch(ns,p,state.get("task_id","")),ensure_ascii=False))
            except Exception as exc: save_state(p,{"task_id":state.get("task_id"),"status":"failed","error":str(exc),"work_dir":str(p)}); ap.error(str(exc))
            return
        if a.cmd=="pause":
            (p/"pause.request").write_text("pause",encoding="utf-8"); state["status"]="pause_requested"; save_state(p,state)
        if a.cmd=="resume":
            (p/"pause.request").unlink(missing_ok=True); state["status"]="resume_requested"; save_state(p,state)
        if a.cmd=="cancel":
            pid_file=p/"pid.txt"
            if pid_file.exists():
                try: subprocess.run(["taskkill","/PID",pid_file.read_text(encoding="utf-8"),"/T","/F"],capture_output=True)
                except OSError: pass
            state["status"]="cancel_requested"; save_state(p,state)
        print(json.dumps(state,ensure_ascii=False))
if __name__=="__main__": main()
