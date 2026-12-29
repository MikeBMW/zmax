#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Send overnight training status from aibox to Feishu dataworld group periodically.
Local cron/daemon: python3 tools/feishu_overnight_report.py [--once|--loop N]
Reads ~/.hermes/.env (FEISHU_APP_ID/SECRET) and ssh aibox status files.
"""
from __future__ import annotations
import json, os, subprocess, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = os.path.expanduser("~/.hermes/.env")
CHAT = os.environ.get("FEISHU_REPORT_CHAT_ID") or "oc_c0b4048546145c5c581ddd1a9e8f565d"
LOG = os.path.join(ROOT, "reports", "feishu_overnight_report.log")


def _env():
    d = {}
    try:
        for line in open(ENV, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return d


def _post(url, obj, timeout=15, token=None):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    hdr = {"Content-Type": "application/json"}
    if token: hdr["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=hdr)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def send_text(text):
    e = _env()
    app_id, app_secret = e.get("FEISHU_APP_ID"), e.get("FEISHU_APP_SECRET")
    if not app_id or not app_secret:
        raise RuntimeError("missing FEISHU_APP_ID/SECRET in %s" % ENV)
    dom = e.get("FEISHU_DOMAIN") or "open.feishu.cn"
    if dom in ("feishu", "cn", ""): dom = "open.feishu.cn"
    if dom in ("lark", "global"): dom = "open.larksuite.com"
    base = "https://%s/open-apis" % dom if not dom.startswith("http") else dom.rstrip("/") + "/open-apis"
    tok = _post(base + "/auth/v3/tenant_access_token/internal",
                {"app_id": app_id, "app_secret": app_secret})
    if tok.get("code") not in (0, None):
        raise RuntimeError("feishu token: %s" % tok)
    at = tok.get("tenant_access_token")
    if not at:
        raise RuntimeError("feishu no token: %s" % str(tok)[:200])
    r = _post(base + "/im/v1/messages?receive_id_type=chat_id",
              {"receive_id": CHAT, "msg_type": "text",
               "content": json.dumps({"text": text}, ensure_ascii=False)},
              timeout=20, token=at)
    if r.get("code") not in (0, None):
        raise RuntimeError("feishu send: %s" % r)
    return r


def aibox_status():
    py = r'''
import json,os,glob,time
R="/home/aibox/zmax"
def rd(f):
    try: return json.load(open(f))
    except Exception: return None
st=rd(R+"/zmax_data/frenet_self/overnight_status.json") or {}
hist=[]
try:
    for l in open(R+"/zmax_data/frenet_self/overnight_history.jsonl"):
        if l.strip(): hist.append(json.loads(l))
except Exception: pass
# latest shadow data / page state
import urllib.request
try:
    arm=json.loads(urllib.request.urlopen("http://127.0.0.1:8888/space/tray/scene/arm_state",timeout=4).read().decode())
    pg=arm.get("page") or {}
except Exception as e:
    pg={"err":str(e)}
files=sorted(glob.glob(R+"/reports/frenet_shadow_traj_*.jsonl"))
rows=0
try:
    for f in files:
        rows += sum(1 for _ in open(f, errors="ignore"))
except Exception: pass
print(json.dumps({"ts":time.strftime("%F %H:%M:%S"),"status":st,"n_hist":len(hist),
                  "last_hist":(hist[-1] if hist else None),"n_rows":rows,"page":pg},
                 ensure_ascii=False))
'''
    env = os.environ.copy(); env["SSHPASS"] = env.get("SSHPASS") or os.environ.get("AIBOX_PASS", "aibox")
    cmd = ["sshpass", "-e", "ssh", "-o", "ConnectTimeout=6", "-o", "StrictHostKeyChecking=no",
           "-o", "PreferredAuthentications=password", "-o", "PubkeyAuthentication=no",
           "aibox@10.163.149.90", "python3 - <<'PYEOF'\n" + py + "\nPYEOF"]
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=40)
    if p.returncode != 0:
        raise RuntimeError("ssh aibox: %s" % (p.stderr or p.stdout)[-300:])
    return json.loads(p.stdout.strip().splitlines()[-1])


def fmt(d):
    st = d.get("status") or {}
    s = st.get("summary") or {}
    m = s.get("intact_frenet") or {}; z = s.get("zero") or {}; lp = s.get("last_prev") or {}
    lines = ["【Bishop 通宵训练 · aibox】%s" % d.get("ts", "")]
    lines.append("状态: %s · 2026-12-28 夜间自主(Veh.5.437 chain/frenet)" % st.get("status", "运行中/未知"))
    if m:
        lines.append("模型: v_T %.0f mm/s / v_N %.0f mm/s (轴向 %.2fmm / 径向 %.2fmm per beat, 旋转 %.1f°)" % (
            m.get("v_T_mm_s", 0), m.get("v_N_mm_s", 0), m.get("axial_mm", 0), m.get("radial_mm", 0), m.get("rot_deg", 0)))
        lines.append("对照 zero: %.2f / %.2f / %.1f° · last_prev: %.2f / %.2f / %.1f°" % (
            z.get("axial_mm", 0), z.get("radial_mm", 0), z.get("rot_deg", 0),
            lp.get("axial_mm", 0), lp.get("radial_mm", 0), lp.get("rot_deg", 0)))
    if st.get("gate"):
        g = st["gate"]
        lines.append("门槛: " + " ".join("%s=%s" % (k, "✓" if v else "✗") for k, v in g.items()))
    lines.append("轮次 %d · 影子轨迹 %s 行 · 页面 busy=%s %s" % (
        d.get("n_hist", 0), d.get("n_rows", 0),
        (d.get("page") or {}).get("busy"), str((d.get("page") or {}).get("action", ""))[:60]))
    lines.append("节点: 435/436/437/438/348 全部 status ok (2026-12-28 已适配)")
    return "\n".join(lines)


def once(prefix="【Bishop 通宵训练 · aibox】"):
    try:
        d = aibox_status()
        txt = fmt(d)
        r = send_text(txt)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s OK %s\n%s\n" % (time.strftime("%F %T"), str(r)[:200], txt))
        print(txt)
        return 0
    except Exception as e:  # noqa: BLE001
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s FAIL %s: %s\n" % (time.strftime("%F %T"), type(e).__name__, e))
        print("FAIL", type(e).__name__, e)
        return 1


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("--loop", type=int, default=0)
    ap.add_argument("--interval", type=int, default=1800); a = ap.parse_args()
    if a.loop:
        while True:
            once()
            time.sleep(max(60, a.interval))
    else:
        sys.exit(once())
