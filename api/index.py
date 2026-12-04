"""Vercel serverless entry point — re-exports the FastAPI app from app/main.py."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.main import app as _fastapi_app  # noqa: E402,F401


class _StripApiIndexPrefix:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            path = scope.get("path", "")
            if "__debug__" in path:
                body = json.dumps({"path": path, "root_path": scope.get("root_path"), "raw_path": scope.get("raw_path", b"").decode(errors="ignore"), "query_string": scope.get("query_string", b"").decode(errors="ignore"), "method": scope.get("method"), "headers": {k.decode(errors="ignore"): v.decode(errors="ignore") for k, v in scope.get("headers", [])}}).encode()
                await send({"type": "http.response.start", "status": 200, "headers": [[b"content-type", b"application/json"]]})
                await send({"type": "http.response.body", "body": body})
                return
            if path == "/api/index.py":
                scope["path"] = "/"
            elif path.startswith("/api/index.py/"):
                scope["path"] = path[len("/api/index.py"):]
            scope["raw_path"] = scope["path"].encode()
            scope["root_path"] = ""
        await self.app(scope, receive, send)


app = _StripApiIndexPrefix(_fastapi_app)
