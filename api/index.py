"""Vercel serverless entry point — re-exports the FastAPI app from app/main.py.

Vercel's rewrite now routes using the rewritten destination path
(/api/index.py/<original-path>), so strip that prefix before FastAPI
sees the request.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.main import app as _fastapi_app  # noqa: E402,F401


class _StripApiIndexPrefix:
    """ASGI wrapper that removes a leading /api/index.py from the path."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            path = scope.get("path", "")
            if path == "/api/index.py":
                scope["path"] = "/"
            elif path.startswith("/api/index.py/"):
                scope["path"] = path[len("/api/index.py"):]
            scope["raw_path"] = scope["path"].encode()
            scope["root_path"] = ""
        await self.app(scope, receive, send)


app = _StripApiIndexPrefix(_fastapi_app)
