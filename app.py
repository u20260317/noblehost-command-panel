# -*- coding: utf-8 -*-
"""
命令粘贴面板（NobleHost 免费 Python 托管专用，单文件 Flask）

用途：把长命令放在一个带口令的网页上，Mac 打开地址就能一键复制，
不用手打。部署在 NobleHost 这类「IP:端口」公网地址上。

安全定版（别改）：
- 没有任何「执行命令」接口。面板只展示、只复制，绝不执行。
  公网 IP 上开执行接口等于把服务器送人，这条是铁律。
- 命令页必须带口令：/p/<口令>。没口令只能看到健康页，看不到命令。
- 口令来源：环境变量 PANEL_TOKEN；没设就每次启动随机生成一个，
  并打印到控制台日志（NobleHost Console 里能看到）。重启后口令会变，
  重新去控制台抄新的。想固定口令：在面板环境变量里设 PANEL_TOKEN，
  或把下面 FALLBACK_TOKEN 改成你自己的（改完别截图外发）。
- 明文 HTTP 传输，命令里不要放密钥、令牌、密码。

数据：同目录 commands.json（没有就用内置示例）。
更新命令两种办法：
1. 在 NobleHost Files 里直接改 commands.json，保存后刷新页面即生效（不用重启）。
2. POST /api/set，请求头 X-Panel-Token: 口令，body 为 JSON 命令单。
"""

import hmac
import json
import os
import secrets
import time
from datetime import datetime, timezone

from flask import Flask, jsonify, request

# ============================================================
# 【核心模块】口令与端口配置
# 作用：决定面板口令从哪来、服务监听哪个端口。
# 设计补记：NobleHost 分配的端口在面板 ADDRESS 里（例 31672），
# 这里按 PORT > SERVER_PORT > 31672 的顺序取，换服务器时优先改
# 环境变量，别改代码。
# ============================================================
FALLBACK_TOKEN = ""  # 想固定口令就填这里（12 位以上）；留空=每次启动随机生成

TOKEN = os.environ.get("PANEL_TOKEN", "").strip() or FALLBACK_TOKEN.strip() or secrets.token_urlsafe(12)
PORT = int(os.environ.get("PORT") or os.environ.get("SERVER_PORT") or 31672)
START_AT = time.time()
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "commands.json")

app = Flask(__name__)

# ============================================================
# 【核心模块】命令数据读写
# 作用：从 commands.json 读命令单；文件不存在或坏了就回退内置示例，
# 保证页面永远打得开（先看到页面，再慢慢改数据）。
# ============================================================
SAMPLE = {
    "title": "示例命令单（改 commands.json 换成你的）",
    "expires_at": None,
    "commands": [
        {"label": "命令 1：看当前用户名", "cmd": "whoami", "note": "跑完把输出发给 Muse 核对"},
        {"label": "命令 2：看系统版本", "cmd": "sw_vers", "note": "Mac 专用，确认系统版本"},
        {"label": "命令 3：长命令示例（整行复制）", "cmd": "echo \"这是一条很长的示例命令，点右边按钮整行复制，不要手打\"", "note": "示例，勿当真命令用"},
    ],
}


def load_data():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("commands"), list):
            return data
    except Exception:
        pass
    return SAMPLE


def save_data(data):
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DATA_FILE)


def is_expired(data):
    exp = data.get("expires_at")
    if not exp:
        return False
    try:
        dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) > dt
    except Exception:
        return False


def token_ok(given):
    return bool(given) and hmac.compare_digest(str(given), TOKEN)


# ============================================================
# 【核心模块】页面渲染
# 作用：健康页（无口令可见，不含命令）+ 命令页（带口令才渲染）。
# 设计补记：风格沿用用户原演示页的黑绿终端风；复制按钮走
# navigator.clipboard，失败时回退到选中文本框手动 Cmd+C，
# 保证在 http://IP:端口 这种非安全上下文里也能复制。
# ============================================================
PAGE_HEAD = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>命令粘贴面板</title>
<style>
body{background:#000;color:#33ff66;font-family:ui-monospace,Menlo,Consolas,monospace;margin:0;padding:16px}
.box{border:2px solid #33ff66;border-radius:8px;padding:16px;max-width:900px;margin:0 auto;background:rgba(0,40,0,.35)}
h1{font-size:18px;margin:0 0 4px}.sub{color:#8fdc9f;font-size:13px;margin-bottom:14px}
.card{border:1px solid #2a9d4a;border-radius:6px;padding:10px;margin:10px 0;background:rgba(0,60,0,.25)}
.label{font-size:14px;margin-bottom:6px}.note{color:#8fdc9f;font-size:12px;margin-top:6px}
textarea{width:100%;box-sizing:border-box;background:#001a00;color:#ccffcc;border:1px solid #2a9d4a;border-radius:4px;padding:8px;font-family:inherit;font-size:13px}
button{background:#003d00;color:#33ff66;border:1px solid #33ff66;border-radius:4px;padding:8px 14px;font-family:inherit;cursor:pointer;margin-top:8px}
button:active{background:#33ff66;color:#000}.warn{color:#ffcc33}.bad{color:#ff6666}
</style></head><body><div class="box">"""

PAGE_FOOT = """</div>
<script>
function copyCmd(btn){
  var ta=btn.parentElement.querySelector('textarea');
  function done(){var old=btn.textContent;btn.textContent='已复制';setTimeout(function(){btn.textContent=old;},1500);}
  if(navigator.clipboard&&navigator.clipboard.writeText){
    navigator.clipboard.writeText(ta.value).then(done).catch(function(){ta.select();document.execCommand('copy');done();});
  }else{ta.select();document.execCommand('copy');done();}
}
</script></body></html>"""


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


@app.route("/")
def index():
    up = int(time.time() - START_AT)
    html = (PAGE_HEAD
            + "<h1>SYSTEM: ONLINE</h1>"
            + '<div class="sub">命令粘贴面板 · 健康页（不含命令）</div>'
            + f"<div>已运行：{up // 3600} 小时 {(up % 3600) // 60} 分 {up % 60} 秒</div>"
            + '<div class="note">看命令请打开带口令的地址：/p/你的口令（口令在 NobleHost 控制台日志里，搜 PANEL TOKEN）</div>'
            + PAGE_FOOT)
    return html, 200, {"Cache-Control": "no-store"}


@app.route("/health")
def health():
    data = load_data()
    return jsonify({
        "status": "ok",
        "uptime_sec": int(time.time() - START_AT),
        "commands": len(data.get("commands", [])),
        "expired": is_expired(data),
    }), 200, {"Cache-Control": "no-store"}


@app.route("/p/<token>")
def panel(token):
    if not token_ok(token):
        return (PAGE_HEAD + '<h1 class="bad">口令不对</h1>'
                + '<div class="sub">去 NobleHost 控制台日志里抄最新的 PANEL TOKEN，地址格式：/p/口令</div>'
                + PAGE_FOOT), 403, {"Cache-Control": "no-store"}
    data = load_data()
    parts = [PAGE_HEAD, f"<h1>{esc(data.get('title', '命令单'))}</h1>"]
    if is_expired(data):
        parts.append('<div class="warn">这份命令单已过期（expires_at 已过），内容仅供核对，别再执行。</div>')
    parts.append('<div class="sub">用法：点每条下面的「复制整行」→ 切到终端 Cmd+V → 回车。不要手打。</div>')
    for i, c in enumerate(data.get("commands", []), 1):
        label = esc(c.get("label") or f"命令 {i}")
        cmd = esc(c.get("cmd") or "")
        note = esc(c.get("note") or "")
        rows = max(1, min(6, (len(str(c.get("cmd") or "")) // 70) + 1))
        parts.append(
            f'<div class="card"><div class="label">{i}. {label}</div>'
            f'<textarea rows="{rows}" readonly>{cmd}</textarea>'
            f'<button onclick="copyCmd(this)">复制整行</button>'
            + (f'<div class="note">{note}</div>' if note else "")
            + "</div>"
        )
    parts.append(PAGE_FOOT)
    return "".join(parts), 200, {"Cache-Control": "no-store"}


# ============================================================
# 【核心模块】命令更新接口
# 作用：POST /api/set 整体替换命令单（写 commands.json）。
# 设计补记：只写数据、不执行任何东西；必须带口令头；
# 字段逐个清洗，只留 label/cmd/note 三个字符串字段。
# ============================================================
@app.route("/api/set", methods=["POST"])
def api_set():
    if not token_ok(request.headers.get("X-Panel-Token", "")):
        return jsonify({"ok": False, "error": "bad token"}), 403
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not isinstance(body.get("commands"), list):
        return jsonify({"ok": False, "error": "need JSON {title, expires_at, commands:[{label,cmd,note}]}"}), 400
    cmds = []
    for c in body["commands"][:100]:
        if not isinstance(c, dict):
            continue
        cmds.append({
            "label": str(c.get("label") or "")[:200],
            "cmd": str(c.get("cmd") or "")[:4000],
            "note": str(c.get("note") or "")[:500],
        })
    data = {
        "title": str(body.get("title") or "命令单")[:200],
        "expires_at": body.get("expires_at"),
        "commands": cmds,
    }
    save_data(data)
    return jsonify({"ok": True, "commands": len(cmds)})


@app.after_request
def no_index(resp):
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    resp.headers["Cache-Control"] = "no-store"
    return resp


if __name__ == "__main__":
    # 口令只打到控制台日志（你自己在 NobleHost Console 里看），别截图外发
    print(f"PANEL TOKEN: {TOKEN}", flush=True)
    print(f"命令页地址: http://<你的IP>:{PORT}/p/{TOKEN}", flush=True)
    app.run(host="0.0.0.0", port=PORT)
