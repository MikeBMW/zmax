#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""canvas 抓图水槽 — 页面把 canvas 送出来, 这里落成真 PNG。

用途: headless 里 browser_vision / Page.captureScreenshot 拍到的是空白(合成器拿不到 WebGL 纹理),
但 canvas 自己是有内容的。定式:

  1) 起水槽(后台):  python3 canvas_sink.py 8899 /tmp/cap.png
  2) 页面里执行:      await fetch('http://127.0.0.1:8899/up',{method:'POST',
                        body:cv.toDataURL('image/png').split(',')[1]})
  3) 然后直接 vision_analyze('/tmp/cap.png')

body 既可以是 base64 文本(上面这种写法), 也可以是二进制 Blob。本脚本自动识别:
能 base64-decode 且结果以 PNG magic 开头 ⇒ 写解码后的字节; 否则原样写。

判据顺序别忘了: 先看 renderer.info.render.calls > 0、再 toDataURL 有内容, 才怀疑截图链路。
页面本身通常一直是好的, 不要为"截图空白"去改页面代码。
"""
import base64
import http.server
import socketserver
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8899
OUT = sys.argv[2] if len(sys.argv) > 2 else '/tmp/cap.png'
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'


def _decode(body: bytes) -> bytes:
    """base64 文本 ⇒ 真 PNG 字节; 已是二进制就原样返回。"""
    if body[:8] == PNG_MAGIC:
        return body
    head = body[:16]
    if head[:5] in (b'iVBOR', b'/9j/4') or all(  # PNG / JPEG 的 base64 开头
        32 <= c < 127 or c in (10, 13) for c in head
    ):
        try:
            dec = base64.b64decode(body, validate=False)
            if dec[:8] == PNG_MAGIC or dec[:3] == b'\xff\xd8\xff':
                return dec
        except Exception:
            pass
    return body


class _H(http.server.BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST,OPTIONS')

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get('Content-Length', 0))
        raw = self.rfile.read(n)
        data = _decode(raw)
        with open(OUT, 'wb') as f:
            f.write(data)
        self.send_response(200)
        self._cors()
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{"ok":true,"recv":%d,"written":%d}' % (len(raw), len(data)))

    def log_message(self, *a):
        pass


socketserver.TCPServer.allow_reuse_address = True
with socketserver.TCPServer(('127.0.0.1', PORT), _H) as srv:
    print('sink on 127.0.0.1:%d -> %s' % (PORT, OUT), flush=True)
    srv.serve_forever()
