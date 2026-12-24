#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 550C 学生学习的 loss 历史画成图并发到飞书（每 10 轮自动一次）。

用法:
  python3 student_loss_feishu.py --send-now      # 立刻发当前曲线到飞书私聊
  python3 student_loss_feishu.py --watch         # 每 60s 检查，完成轮次到达 10/20/30... 发图
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import uuid
from datetime import datetime

from PIL import Image, ImageDraw, ImageFont

REMOTE = "intel@192.168.23.70"
REMOTE_DIR = "/home/intel/zmax_550c/zmax_data/scene_student"
LOCAL_DIR = "/home/ubuntu/zmax/zmax_data/scene_student"
STATE = "/home/ubuntu/zmax/zmax_data/resource_monitor/loss_feishu_state.json"
OUTDIR = "/home/ubuntu/zmax/zmax_data/resource_monitor"
CHAT = "oc_74ef27c7c49782b7ffbf0543cf8a2d75"
FONT_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"


def _fonts(size, bold=False):
    try:
        return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)
    except Exception:
        return ImageFont.load_default()


def fetch_local():
    h = json.load(open(os.path.join(LOCAL_DIR, "loss_history.json"), encoding="utf-8"))
    try:
        s = json.load(open(os.path.join(LOCAL_DIR, "status.json"), encoding="utf-8"))
    except Exception:
        s = {}
    return h, s


def fetch_remote(host=REMOTE, d=REMOTE_DIR, timeout=15):
    def _get(name, optional=False):
        p = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes", host,
             "cat %s/%s" % (d, name)], capture_output=True, text=True, timeout=timeout)
        if p.returncode != 0:
            if optional:
                return None
            raise RuntimeError("ssh fetch %s failed: %s" % (name, (p.stderr or "")[:160]))
        return p.stdout
    h = json.loads(_get("loss_history.json"))
    s_raw = _get("status.json", optional=True)
    s = json.loads(s_raw) if s_raw else {}
    return h, s


def _series(curve, key):
    pts = []
    for i, p in enumerate(curve or []):
        v = p.get(key)
        if isinstance(v, (int, float)):
            pts.append((i, float(v), int(p.get("round") or 1), int(p.get("ep") or 1), p))
    return pts


def _smooth(vals, win=12):
    out = []
    for i in range(len(vals)):
        a = max(0, i - win + 1)
        seg = vals[a:i + 1]
        out.append(sum(seg) / len(seg))
    return out


def render_chart(hist, status=None, out_path=None):
    status = status or {}
    lc = hist.get("left_curve") or []
    rc = hist.get("right_curve") or []
    rounds = hist.get("rounds") or []
    done_rounds = [int(r.get("round") or 0) for r in rounds if r.get("round")]
    max_done = max(done_rounds) if done_rounds else 0
    cur_round = status.get("round")
    W, H = 1600, 1120
    img = Image.new("RGB", (W, H), (250, 251, 253))
    dr = ImageDraw.Draw(img)
    f_title = _fonts(30, True)
    f_sub = _fonts(19)
    f_lab = _fonts(20, True)
    f_tick = _fonts(16)
    f_small = _fonts(15)
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    title = "学生学习 Loss 曲线（左 SmolVLA / 右 INTACT）"
    sub = "已完成 %d 轮" % len(done_rounds)
    if max_done:
        sub += "（R1–R%d）" % max_done
    if cur_round and status.get("state") == "running":
        sub += "  当前第 %s 轮 %s" % (cur_round, status.get("stage") or "")
    sub += "   生成时间 " + ts
    dr.text((60, 34), title, fill=(30, 36, 48), font=f_title)
    dr.text((60, 78), sub, fill=(95, 105, 120), font=f_sub)

    def draw_panel(y0, h, curve, vs_key, color, title_txt, unit, val_fmt, val_unit):
        x0, x1 = 110, W - 80
        dr.rounded_rectangle([60, y0, W - 60, y0 + h], radius=14, fill=(255, 255, 255),
                             outline=(225, 229, 236), width=2)
        dr.text((90, y0 + 16), title_txt, fill=color, font=f_lab)
        series = _series(curve, "loss")
        if not series:
            dr.text((90, y0 + 60), "暂无数据", fill=(120, 120, 120), font=f_small)
            return
        vals = [v for (_, v, _, _, _) in series]
        ymin = min(vals)
        ymax = max(vals)
        if ymax - ymin < 1e-12:
            ymax = ymin + 1e-9
        pad = (ymax - ymin) * 0.12
        ylo, yhi = ymin - pad, ymax + pad
        px0, px1 = x0 + 30, x1 - 30
        py0, py1 = y0 + 70, y0 + h - 60

        def tx(i):
            return px0 + (px1 - px0) * (i / max(1, len(series) - 1))

        def ty(v):
            return py1 - (py1 - py0) * ((v - ylo) / max(1e-12, yhi - ylo))

        # grid + y ticks
        for k in range(5):
            yv = ylo + (yhi - ylo) * k / 4.0
            yy = ty(yv)
            dr.line([(px0, yy), (px1, yy)], fill=(235, 238, 243), width=1)
            lab = ("%.4f" % yv) if yv < 0.1 else ("%.3f" % yv)
            dr.text((x0 - 15 - dr.textlength(lab, font=f_tick), yy - 9), lab, fill=(120, 128, 140), font=f_tick)
        # round separators & x labels
        seen = set()
        for i, v, rnd, ep, _ in series:
            if rnd not in seen:
                seen.add(rnd)
                if rnd == 1 or rnd % 10 == 0 or rnd == max_done or rnd == max(seen):
                    pass
        rounds_in_series = sorted({rnd for _, _, rnd, _, _ in series})
        for rnd in rounds_in_series:
            idx = next(i for i, _, r, _, _ in series if r == rnd)
            xx = tx(idx)
            dr.line([(xx, py0), (xx, py1)], fill=(238, 240, 244), width=1)
        label_rounds = [rnd for rnd in rounds_in_series if rnd == 1 or rnd % 10 == 0 or rnd == rounds_in_series[-1]]
        # thin raw loss
        pts = [(tx(i), ty(v)) for (i, v, _, _, _) in series]
        if len(pts) > 1:
            dr.line(pts, fill=color + (110,) if len(color) == 4 else tuple(int(c * 0.55 + 255 * 0.45) for c in color),
                    width=2)
        # smooth line (window = 12 epochs)
        sm = _smooth(vals, 12)
        pts2 = [(tx(i), ty(v)) for i, v in enumerate(sm)]
        if len(pts2) > 1:
            dr.line(pts2, fill=color, width=4)
        # round x labels
        for rnd in label_rounds:
            idx = next(i for i, _, r, _, _ in series if r == rnd)
            xx = tx(idx)
            lab = "R%d" % rnd
            wlab = dr.textlength(lab, font=f_tick)
            dr.text((max(px0, min(px1 - wlab, xx - wlab / 2)), py1 + 14), lab, fill=(90, 98, 110), font=f_tick)
        # latest value marker
        last_i, last_v, last_r, last_ep, last_p = series[-1]
        xx, yy = tx(last_i), ty(last_v)
        dr.ellipse([xx - 6, yy - 6, xx + 6, yy + 6], fill=color)
        lab = "R%d ep%d loss=%.4f" % (last_r, last_ep, last_v)
        dr.text((px0 + 8, py0 + 6), lab, fill=color, font=f_small)
        # validation summary (from rounds)
        vpts = []
        for r in rounds:
            rn = int(r.get("round") or 0)
            if rn in rounds_in_series:
                vv = r.get("left_after" if vs_key == "left" else "right_after")
                if isinstance(vv, (int, float)):
                    vpts.append((rn, float(vv)))
        if vpts:
            best = min(v for _, v in vpts)
            txt = "val %s: R1 %s -> R%d %s   best %.3f%s" % (
                "tcp_err" if vs_key == "left" else "mae",
                (val_fmt % vpts[0][1]), vpts[-1][0], (val_fmt % vpts[-1][1]), best, val_unit)
        else:
            txt = "val: -"
        dr.text((x1 - 10 - dr.textlength(txt, font=f_small), y0 + 22), txt, fill=(90, 98, 110), font=f_small)
        dr.text((90, y0 + h - 30), "细线=每 epoch loss   粗线=12-epoch 滑动平均   橙色数字=留出验证集",
                fill=(130, 138, 150), font=f_small)

    draw_panel(125, 420, lc, "left", (110, 70, 200), "左臂 SmolVLA（紫）— 训练 loss", "mm", "%.2fmm", "mm")
    draw_panel(575, 420, rc, "right", (0, 145, 160), "右臂 INTACT（青）— 训练 loss", "deg", "%.3f°", "°")
    # footer
    foot = "每 10 轮自动发送一次；数据源 550C scene_student/loss_history.json"
    dr.text((60, H - 42), foot, fill=(130, 138, 150), font=f_small)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    img.save(out_path, "PNG")
    return {
        "path": out_path,
        "max_done": max_done,
        "done_rounds": len(done_rounds),
        "left_last": (lc[-1].get("loss") if lc else None),
        "right_last": (rc[-1].get("loss") if rc else None),
        "current_round": cur_round,
        "status": status.get("state"),
        "left_val": (rounds[-1].get("left_after") if rounds else None),
        "right_val": (rounds[-1].get("right_after") if rounds else None),
    }


def _env_creds():
    env = {}
    for line in open("/home/ubuntu/.hermes/.env", encoding="utf-8", errors="ignore"):
        m = re.match(r"\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$", line)
        if m:
            k, v = m.groups()
            env[k] = v.strip().strip('"').strip("'")
    return (env.get("FEISHU_APP_ID") or env.get("LARK_APP_ID"),
            env.get("FEISHU_APP_SECRET") or env.get("LARK_APP_SECRET"))


def _post_json(url, payload, token=None):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=h)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def _tenant_token(app, sec):
    d = _post_json("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                   {"app_id": app, "app_secret": sec})
    if d.get("code") != 0:
        raise RuntimeError("feishu token error %s %s" % (d.get("code"), d.get("msg")))
    return d["tenant_access_token"]


def _upload_image(token, path):
    boundary = "----HermesLoss%x" % uuid.uuid4().int
    with open(path, "rb") as fh:
        data = fh.read()
    parts = []
    parts.append(("--%s\r\nContent-Disposition: form-data; name=\"image_type\"\r\n\r\nmessage\r\n" % boundary).encode())
    parts.append(("--%s\r\nContent-Disposition: form-data; name=\"image\"; filename=\"%s\"\r\nContent-Type: image/png\r\n\r\n"
                  % (boundary, os.path.basename(path))).encode())
    parts.append(data)
    parts.append(("\r\n--%s--\r\n" % boundary).encode())
    body = b"".join(parts)
    req = urllib.request.Request(
        "https://open.feishu.cn/open-apis/im/v1/images",
        data=body,
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "multipart/form-data; boundary=" + boundary})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.load(r)
    if d.get("code") != 0:
        raise RuntimeError("feishu image upload error %s %s" % (d.get("code"), d.get("msg")))
    return d["data"]["image_key"]


def send_feishu(path, summary_text, chat=CHAT):
    app, sec = _env_creds()
    if not app or not sec:
        raise RuntimeError("feishu creds not found in ~/.hermes/.env")
    token = _tenant_token(app, sec)
    msg_ids = []
    if summary_text:
        r = _post_json("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                       {"receive_id": chat, "msg_type": "text",
                        "content": json.dumps({"text": summary_text}, ensure_ascii=False)}, token)
        if r.get("code") != 0:
            raise RuntimeError("feishu text send error %s %s" % (r.get("code"), r.get("msg")))
        msg_ids.append((r.get("data") or {}).get("message_id"))
    key = _upload_image(token, path)
    r = _post_json("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id",
                   {"receive_id": chat, "msg_type": "image",
                    "content": json.dumps({"image_key": key})}, token)
    if r.get("code") != 0:
        raise RuntimeError("feishu image send error %s %s" % (r.get("code"), r.get("msg")))
    msg_ids.append((r.get("data") or {}).get("message_id"))
    return msg_ids


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


def save_state(state):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False)


def build_summary(info, hist):
    rounds = hist.get("rounds") or []
    max_done = info.get("max_done") or 0
    left = "%.4f" % info["left_last"] if info.get("left_last") is not None else "-"
    right = "%.6f" % info["right_last"] if info.get("right_last") is not None else "-"
    lv = "%.2fmm" % info["left_val"] if info.get("left_val") is not None else "-"
    rv = "%.3f°" % info["right_val"] if info.get("right_val") is not None else "-"
    txt = "学生学习 loss 曲线（已完成 %d 轮%s）\n左 SmolVLA：最新 loss %s，验证 tcp_err %s\n右 INTACT：最新 loss %s，验证 mae %s" % (
        len(rounds), ("，R1–R%d" % max_done) if max_done else "", left, lv, right, rv)
    if info.get("current_round") and info.get("status") == "running":
        txt += "\n当前第 %s 轮运行中" % info.get("current_round")
    return txt


def do_send(hist, status, state, trigger="manual"):
    info = render_chart(hist, status, os.path.join(
        OUTDIR, "loss_chart_r%d_%s.png" % (info_round(hist), time.strftime("%Y%m%d_%H%M%S"))))
    summary = build_summary(info, hist)
    ids = send_feishu(info["path"], summary)
    state["last_sent_round"] = max(state.get("last_sent_round", 0), info["max_done"] or 0)
    state["last_sent_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    state["last_chart"] = info["path"]
    state["last_msg_ids"] = ids
    state["trigger"] = trigger
    save_state(state)
    print(json.dumps({"ok": True, "sent_round": info["max_done"], "chart": info["path"],
                      "summary": summary, "message_ids": ids}, ensure_ascii=False))
    return info


def info_round(hist):
    rr = [int(r.get("round") or 0) for r in (hist.get("rounds") or [])]
    return max(rr) if rr else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--send-now", action="store_true")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=float, default=60.0)
    ap.add_argument("--local", action="store_true")
    ap.add_argument("--chat", default=CHAT)
    a = ap.parse_args()
    if a.send_now:
        h, s = fetch_local() if a.local else fetch_remote()
        st = load_state()
        do_send(h, s, st, "manual")
        return
    if not a.watch:
        ap.print_help()
        return
    while True:
        try:
            h, s = fetch_local() if a.local else fetch_remote()
            st = load_state()
            max_done = info_round(h)
            last = int(st.get("last_sent_round") or 0)
            if last == 0 and max_done >= 10:
                # 刚启动: 只从下一个整十轮开始, 不补发历史
                last = (max_done // 10) * 10
                if max_done % 10 == 0:
                    last = max_done + 1
                st["last_sent_round"] = last
                save_state(st)
            target = (last // 10 + 1) * 10
            if last < 10:
                target = 10
            if max_done >= target:
                do_send(h, s, st, "round_%d" % target)
        except Exception as e:
            print("watch err:", type(e).__name__, str(e)[:200], flush=True)
        time.sleep(max(15.0, a.interval))


if __name__ == "__main__":
    main()
