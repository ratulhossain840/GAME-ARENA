# tests/conftest.py
"""Lets the pure-logic tests import router modules on a machine without fastapi installed.
When the real fastapi is available (your computer, CI, Render) it is used and nothing is faked."""
import sys
import types

try:
    import fastapi  # noqa: F401
except ModuleNotFoundError:
    def _passthrough(*a, **k):
        return lambda fn: fn

    class _Router:
        def __init__(self, *a, **k): pass
        get = post = put = patch = delete = websocket = staticmethod(_passthrough)

    class _HTTPException(Exception):
        def __init__(self, status_code, detail=None, headers=None):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail

    fa = types.ModuleType("fastapi")
    fa.APIRouter, fa.HTTPException = _Router, _HTTPException
    fa.Depends = lambda dep=None: dep
    fa.Header = fa.Query = fa.File = fa.Form = lambda default=None, *a, **k: default
    for name in ("Request", "UploadFile", "WebSocket", "WebSocketDisconnect"):
        setattr(fa, name, type(name, (), {}))
    conc = types.ModuleType("fastapi.concurrency")
    conc.run_in_threadpool = lambda fn, *a, **k: fn(*a, **k)
    resp = types.ModuleType("fastapi.responses")
    resp.Response = type("Response", (), {"__init__": lambda self, *a, **k: None})
    sys.modules.update({"fastapi": fa, "fastapi.concurrency": conc, "fastapi.responses": resp})
