#!/usr/bin/env python3
"""随身WiFi局域网电话 —— 零依赖原型服务。

手机连同一局域网，浏览器打开 http://<设备IP>:8765 即可拨号/接听/短信。
访问口令：环境变量 LAN_CALL_TOKEN（强烈建议设置；未设置时仅警告）。
监听地址：环境变量 LAN_CALL_HOST，默认 0.0.0.0（局域网）。切勿端口映射到公网。
调制解调器：LAN_CALL_MODE=mock（默认模拟）| at（真机串口，LAN_CALL_PORT=/dev/ttyUSB2）
"""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from modem import make_modem, ModemError

TOKEN = os.environ.get("LAN_CALL_TOKEN", "")
MODEM = make_modem(os.environ.get("LAN_CALL_MODE", "mock"),
                   os.environ.get("LAN_CALL_PORT", "/dev/ttyUSB2"))
CALL_LOG = []  # {number, direction, start, end, result}


def log_call(number, direction, result="ended", start=None):
    CALL_LOG.append({"number": number, "direction": direction,
                     "start": start or time.time(), "end": time.time(), "result": result})


PAGE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>随身WiFi局域网电话</title>
<style>body{font-family:sans-serif;max-width:480px;margin:20px auto;padding:0 16px}
input,button,textarea{font-size:18px;padding:10px;margin:4px 0;width:100%;box-sizing:border-box}
button{border:0;border-radius:8px;background:#07c160;color:#fff}
button.red{background:#e64340}button.gray{background:#888}
#state{font-size:20px;text-align:center;margin:16px 0}
li{margin:6px 0;word-break:break-all}</style></head><body>
<h2>📞 随身WiFi局域网电话</h2>
<div id="state">加载中…</div>
<input id="num" type="tel" placeholder="输入电话号码">
<button onclick="act('dial')">拨号</button>
<button onclick="act('answer')">接听</button>
<button class="red" onclick="act('hangup')">挂断</button>
<button class="gray" onclick="act('simulate_incoming')">模拟来电（mock演示）</button>
<h3>发短信</h3>
<textarea id="sms" placeholder="短信内容"></textarea>
<button onclick="sendSms()">发送短信</button>
<h3>短信收件箱</h3><ul id="inbox"></ul>
<h3>通话记录</h3><ul id="log"></ul>
<p style="color:#888;font-size:13px">原型说明：双向音频桥接未实现，见 README。当前为信令/短信演示。</p>
<script>
const T=new URLSearchParams(location.search).get('token')||'';
const H={'Content-Type':'application/json','X-Token':T};
async function api(p,m='GET',b){const r=await fetch(p,{method:m,headers:H,body:b?JSON.stringify(b):undefined});return r.json()}
async function refresh(){const s=await api('/api/status');
 document.getElementById('state').textContent='状态：'+s.state+(s.number?' · '+s.number:'')+'（'+s.modem+'）';
 const inbox=await api('/api/sms');document.getElementById('inbox').innerHTML=inbox.map(m=>'<li>'+m.from+'：'+m.text+'</li>').join('');
 const log=await api('/api/log');document.getElementById('log').innerHTML=log.slice().reverse().map(c=>'<li>'+new Date(c.start*1000).toLocaleString()+' '+c.direction+' '+c.number+' '+c.result+'</li>').join('')}
async function act(a){const n=document.getElementById('num').value;
 const r=await api('/api/'+a,'POST',{number:n});if(r.error)alert(r.error);refresh()}
async function sendSms(){const r=await api('/api/sms','POST',{number:document.getElementById('num').value,text:document.getElementById('sms').value});
 alert(r.error||'已发送');refresh()}
refresh();setInterval(refresh,2000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth_ok(self):
        if not TOKEN:
            return True
        q = parse_qs(urlparse(self.path).query)
        return self.headers.get("X-Token") == TOKEN or q.get("token", [""])[0] == TOKEN

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            if not self._auth_ok():
                return self._json({"error": "需要口令：网址后加 ?token=你的口令"}, 401)
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if not self._auth_ok():
            return self._json({"error": "unauthorized"}, 401)
        if path == "/api/status":
            return self._json(MODEM.status())
        if path == "/api/sms":
            return self._json(MODEM.list_sms())
        if path == "/api/log":
            return self._json(CALL_LOG)
        if path == "/api/audio":
            # 音频桥接占位：未来在此升级 WebSocket 传 PCM，或协商 WebRTC。
            return self._json({"implemented": False,
                               "note": "双向音频未实现：计划 WebSocket PCM 8kHz 或 WebRTC，见 README"}, 501)
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not self._auth_ok():
            return self._json({"error": "unauthorized"}, 401)
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "bad json"}, 400)
        try:
            if path == "/api/dial":
                number = str(data.get("number", "")).strip()
                if not number:
                    return self._json({"error": "号码为空"}, 400)
                r = MODEM.dial(number)
                log_call(number, "outgoing", "dialing")
                return self._json(r)
            if path == "/api/answer":
                return self._json(MODEM.answer())
            if path == "/api/hangup":
                r = MODEM.hangup()
                if CALL_LOG:
                    CALL_LOG[-1].update(end=time.time(), result="ended")
                return self._json(r)
            if path == "/api/simulate_incoming":
                if MODEM.name != "mock":
                    return self._json({"error": "仅 mock 模式可模拟来电"}, 400)
                r = MODEM.simulate_incoming(str(data.get("number") or "13800000000"))
                log_call(r["number"], "incoming", "ringing")
                return self._json(r)
            if path == "/api/sms":
                number, text = str(data.get("number", "")).strip(), str(data.get("text", ""))
                if not number or not text:
                    return self._json({"error": "号码和内容不能为空"}, 400)
                return self._json(MODEM.send_sms(number, text))
        except ModemError as e:
            return self._json({"error": str(e)}, 409)
        return self._json({"error": "not found"}, 404)


def main():
    host = os.environ.get("LAN_CALL_HOST", "0.0.0.0")
    port = int(os.environ.get("LAN_CALL_PORT_HTTP", "8765"))
    if not TOKEN:
        print("⚠️ 未设置 LAN_CALL_TOKEN，局域网内任何人可拨号！请设置口令。")
    print(f"随身WiFi局域网电话启动：http://{host}:{port}  模式={MODEM.name}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
