"""Bilibili Web 二维码登录；Windows 默认弹出独立 PowerShell 显示二维码。"""
from __future__ import annotations
import argparse, json, os, subprocess, sys, tempfile, time
from io import StringIO
from urllib.parse import parse_qs, urlparse
import requests

GENERATE="https://passport.bilibili.com/x/passport-login/web/qrcode/generate"; POLL="https://passport.bilibili.com/x/passport-login/web/qrcode/poll"; HEADERS={"User-Agent":"Mozilla/5.0 Chrome/124.0 Safari/537.36"}

def make_qr():
    payload=requests.get(GENERATE,headers=HEADERS,timeout=20).json()
    if payload.get("code")!=0: raise RuntimeError(f"二维码申请失败：{payload.get('message',payload)}")
    data=payload.get("data") or {}; url,key=data.get("url"),data.get("qrcode_key")
    if not url or not key: raise RuntimeError("二维码接口未返回 url/qrcode_key")
    return url,key

def qr_text(url):
    try:
        import qrcode
        qr=qrcode.QRCode(border=1); qr.add_data(url); qr.make(fit=True); out=StringIO(); qr.print_ascii(out=out,invert=True); return out.getvalue()
    except ImportError as exc: raise RuntimeError("缺少 qrcode 依赖，请运行 pip install qrcode") from exc

def show_qr(url, popup=True):
    art=qr_text(url)
    if not (popup and os.name=="nt"): print(art,end="",flush=True); return None,None
    fd,path=tempfile.mkstemp(prefix="bili_qr_",suffix=".txt"); os.close(fd)
    # 写入 BOM，兼容 Windows PowerShell 5 默认按系统代码页读取文本的行为。
    with open(path,"w",encoding="utf-8-sig") as f: f.write("Bilibili 二维码登录\n请使用手机客户端扫描：\n\n"+art+"\n扫码成功后窗口会自动关闭。\n")
    escaped=path.replace("'","''"); command=f"[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; $Host.UI.RawUI.WindowTitle='Bilibili QR Login'; Clear-Host; Get-Content -LiteralPath '{escaped}' -Raw -Encoding UTF8; Read-Host '等待扫码确认（程序会自动关闭窗口）'"
    proc=subprocess.Popen(["powershell.exe","-NoLogo","-NoProfile","-Command",command],creationflags=getattr(subprocess,"CREATE_NEW_CONSOLE",0))
    print("已弹出独立 PowerShell 二维码窗口，请扫码。",flush=True); return proc,path

def _query_credentials(url):
    query=parse_qs(urlparse(url).query); names=["DedeUserID","DedeUserID__ckMd5","SESSDATA","bili_jct","sid"]
    return {n:query[n][0] for n in names if query.get(n)}

def _ticket_credentials(session, url):
    """新版 crossDomain ticket：只请求第一跳，读取 Set-Cookie，不跟随重定向。"""
    h=dict(HEADERS); h.update({"Referer":"https://passport.bilibili.com/","Origin":"https://passport.bilibili.com","Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
    response=session.get(url,headers=h,allow_redirects=False,timeout=20)
    values={c.name:c.value for c in response.cookies}
    for c in session.cookies: values.setdefault(c.name,c.value)
    return values

def login(timeout=180, interval=2.0, popup=True):
    url,key=make_qr(); proc,path=show_qr(url,popup); deadline=time.monotonic()+timeout
    session=requests.Session()
    try:
        while time.monotonic()<deadline:
            data=(session.get(POLL,params={"qrcode_key":key},headers=HEADERS,timeout=20).json().get("data") or {}); code=data.get("code")
            if code==0:
                success_url=data.get("url","")
                values=_query_credentials(success_url)
                if "ticket=" in success_url or "crossDomain" in success_url:
                    values.update(_ticket_credentials(session,success_url))
                if "bili_jct" not in values or "SESSDATA" not in values: raise RuntimeError(f"扫码成功但 crossDomain 未下发完整凭证，收到 Cookie 名称：{sorted(values)}")
                values["cookie"]="; ".join(f"{k}={v}" for k,v in values.items() if k!="cookie"); return values
            if code==86038: raise RuntimeError("二维码已失效，请重新申请")
            print(f"\r状态：{data.get('message','等待扫码')}        ",end="",flush=True); time.sleep(interval)
        raise TimeoutError("二维码登录超时，请重新申请")
    finally:
        session.close()
        if proc:
            try: proc.terminate()
            except OSError: pass
        if path:
            try: os.unlink(path)
            except OSError: pass

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--timeout",type=int,default=180); ap.add_argument("--interval",type=float,default=2.0); ap.add_argument("--no-popup",action="store_true"); a=ap.parse_args(); print(json.dumps(login(a.timeout,a.interval,not a.no_popup),ensure_ascii=False))
if __name__=="__main__": main()
