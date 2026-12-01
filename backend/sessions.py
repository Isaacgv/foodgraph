"""Isolated demo workspaces: one Relate file per workspace, copied from a pristine seed. Signed tokens carry workspace, user and role.

Reset = delete the copy and copy the seed again. Only the workspace holder can mint tokens for it; nobody can touch another workspace.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import shutil
import time
import uuid
from pathlib import Path

MAX_WORKSPACES = 12
TTL_SECONDS = 4 * 3600


class AuthError(Exception):
    pass


class Workspaces:
    def __init__(self, seed_file: Path, run_dir: Path, open_adapter, secret: str | None = None):
        self.seed_file, self.run_dir, self._open = seed_file, run_dir, open_adapter
        self.secret = (secret or os.environ.get("SESSION_SECRET") or uuid.uuid4().hex).encode()
        self.adapters: dict[str, object] = {}
        self.touched: dict[str, float] = {}
        run_dir.mkdir(parents=True, exist_ok=True)
        for f in run_dir.glob("ws_*.rl*"):          # leftovers from a previous run are not reachable any more
            f.unlink(missing_ok=True)

    # ---- tokens ----------------------------------------------------------------------
    def sign(self, ws: str, user: str, role: str) -> str:
        body = f"{ws}.{user}.{role}"
        sig = hmac.new(self.secret, body.encode(), hashlib.sha256).hexdigest()[:24]
        return base64.urlsafe_b64encode(f"{body}.{sig}".encode()).decode()

    def verify(self, token: str) -> tuple[str, str, str]:
        try:
            ws, user, role, sig = base64.urlsafe_b64decode(token.encode()).decode().rsplit(".", 3)
        except Exception:
            raise AuthError("invalid session token")
        good = hmac.new(self.secret, f"{ws}.{user}.{role}".encode(), hashlib.sha256).hexdigest()[:24]
        if not hmac.compare_digest(sig, good) or role not in ("contributor", "reviewer"):
            raise AuthError("invalid session token")
        if ws not in self.adapters:
            raise AuthError("this demo workspace has expired; start a new one")
        self.touched[ws] = time.time()
        return ws, user, role

    # ---- lifecycle (call on the graph thread) -------------------------------------------
    def create(self) -> tuple[str, str]:
        self._evict()
        ws = "ws_" + uuid.uuid4().hex[:10]
        shutil.copy(self.seed_file, self.run_dir / f"{ws}.rl")
        self.adapters[ws] = self._open(str(self.run_dir / f"{ws}.rl"))
        self.touched[ws] = time.time()
        return ws, self.sign(ws, "user_" + uuid.uuid4().hex[:6], "contributor")

    def mint(self, token: str, role: str) -> str:
        ws, _, _ = self.verify(token)
        return self.sign(ws, "user_" + uuid.uuid4().hex[:6] + "_" + role[:3], role)

    def reset(self, ws: str) -> None:
        self.adapters.pop(ws).close()
        for f in self.run_dir.glob(f"{ws}.rl*"):
            f.unlink(missing_ok=True)
        shutil.copy(self.seed_file, self.run_dir / f"{ws}.rl")
        self.adapters[ws] = self._open(str(self.run_dir / f"{ws}.rl"))

    def _evict(self) -> None:
        now = time.time()
        for ws in [w for w, t in self.touched.items() if now - t > TTL_SECONDS]:
            self._drop(ws)
        while len(self.adapters) >= MAX_WORKSPACES:
            self._drop(min(self.touched, key=self.touched.get))

    def _drop(self, ws: str) -> None:
        a = self.adapters.pop(ws, None)
        self.touched.pop(ws, None)
        if a:
            a.close()
        for f in self.run_dir.glob(f"{ws}.rl*"):
            f.unlink(missing_ok=True)

    def close_all(self) -> None:
        for ws in list(self.adapters):
            self._drop(ws)
