"""基于 Python 标准库的 HTTP 服务：托管前端静态资源 + 提供 JSON API。

无需 Flask/FastAPI 等第三方 Web 框架，降低部署与离线运行门槛。
    python run.py            # 启动并自动打开浏览器
    python -m foodrec.server # 仅启动服务
"""
from __future__ import annotations

import json
import mimetypes
import posixpath
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from . import config
from .api import Api

_API = Api()

# 静态资源 MIME
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


class Handler(BaseHTTPRequestHandler):
    server_version = "ShaoyangFoodRec/1.0"

    # ---------- 工具 ----------
    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def _static(self, path: str):
        # 归一化并防止目录穿越
        path = posixpath.normpath(path.lstrip("/"))
        if path in ("", "."):
            path = "index.html"
        target = (config.WEB_DIR / path).resolve()
        try:
            target.relative_to(config.WEB_DIR.resolve())
        except ValueError:
            self.send_error(403, "Forbidden")
            return
        if not target.exists() or not target.is_file():
            self.send_error(404, "Not Found")
            return
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # ---------- GET ----------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path == "/api/meta":
                return self._json(_API.meta())
            if path == "/api/stores":
                return self._json(_API.stores())
            if path == "/api/map":
                return self._json(_API.map_data())
            if path == "/api/overview":
                return self._json(_API.overview())
            if path == "/api/evaluation":
                return self._json(_API.evaluation())
            if path == "/api/hallucination":
                return self._json(_API.hallucination())
            if path == "/api/references":
                return self._json(_API.references())
            if path == "/api/culture":
                sid = (qs.get("store_id") or [""])[0]
                use_llm = (qs.get("llm") or ["0"])[0] in ("1", "true", "yes")
                return self._json(_API.culture(sid, use_llm=use_llm))
            if path.startswith("/api/"):
                return self._json({"error": "未知接口"}, 404)
            # 其它视为静态资源
            return self._static(path)
        except Exception as exc:  # noqa: BLE001
            return self._json({"error": str(exc)}, 500)

    # ---------- POST ----------
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/recommend":
                payload = self._read_json()
                return self._json(_API.recommend(payload))
            return self._json({"error": "未知接口"}, 404)
        except Exception as exc:  # noqa: BLE001
            return self._json({"error": str(exc)}, 500)

    def log_message(self, fmt, *args):  # 精简日志
        print("[api]", self.command, self.path)


def run(open_browser: bool = True):
    httpd = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    url = f"http://{config.HOST}:{config.PORT}/"
    print("=" * 58)
    print("  邵阳美食个性化推荐系统 已启动")
    print(f"  访问地址: {url}")
    print(f"  嵌入方案: {_API.engine.embedder_name}")
    print("  按 Ctrl+C 停止服务")
    print("=" * 58)
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务…")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    run(open_browser=False)
