"""Shared project selection and bounded, read-only Git inspection."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

TIMEOUT = 2
MAX_FILES = 300
MAX_OUTPUT = 512 * 1024


def git(path: Path, *args: str, limit: int = MAX_OUTPUT, allowed=(0,)):
    """Bound both runtime and output, including repositories rooted at home."""
    proc = subprocess.Popen(["git", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false",
                             "-c", "core.untrackedCache=false", "-c", "status.relativePaths=true",
                             "-C", str(path), *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"})
    def kill():
        try:
            if proc.poll() is None:
                proc.kill()
        except OSError:
            pass
    timer = threading.Timer(TIMEOUT, kill)
    timer.daemon = True
    timer.start()
    try:
        data = proc.stdout.read(limit + 1)
        capped = len(data) > limit
        if capped:
            proc.kill()
        code = proc.wait()
        if code not in allowed and not capped:
            raise OSError("Git unavailable, timed out, or folder is not a Git repository")
        return data[:limit], capped
    finally:
        timer.cancel()
        proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
            proc.wait()


class Workspace:
    def __init__(self, path: str | Path, store: Path):
        self.path = Path(path).expanduser().resolve()
        self.store = store
        self.recent = []
        self.revision = 0
        self._changes_lock = threading.Lock()
        self._changes_cache = None
        try:
            data = json.loads((store / "workspace.json").read_text(encoding="utf-8"))
            self.recent = [p for p in data.get("recent", []) if isinstance(p, str)][:20]
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        self.recent = list(dict.fromkeys([str(self.path), *self.recent]))[:20]

    def switch(self, value: str):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("path must name a folder")
        path = (self.path / Path(value).expanduser()).resolve()
        try:
            if not path.is_dir():
                raise ValueError("workspace folder does not exist")
            next(path.iterdir(), None)  # verify access without walking its contents
        except OSError as e:
            raise ValueError("workspace folder access denied or unavailable") from e
        recent = list(dict.fromkeys([str(path), *self.recent]))[:20]
        self.store.mkdir(parents=True, exist_ok=True)
        state = self.store / "workspace.json"
        temp = self.store / "workspace.json.tmp"
        temp.write_text(json.dumps({"path": str(path), "recent": recent}), encoding="utf-8")
        temp.replace(state)
        self.path, self.recent = path, recent
        self.revision += 1

    def view(self):
        path, recent = self.path, self.recent[:]
        try:
            branch = git(path, "symbolic-ref", "--short", "HEAD", limit=4096)[0].decode("utf-8", "replace").strip()
        except OSError:
            try:
                branch = git(path, "rev-parse", "--short", "HEAD", limit=4096)[0].decode().strip()
            except OSError:
                branch = None
        return {"path": str(path), "name": path.name or str(path), "branch": branch, "recent": recent}

    def changes(self):
        path = self.path
        try:
            prefix = os.fsdecode(git(path, "rev-parse", "--show-prefix", limit=4096)[0]).strip()
            raw, truncated = git(path, "status", "--porcelain=v1", "-z", "--untracked-files=normal", "--", ".")
            if truncated and not raw.endswith(b"\0"):
                raw = raw.rpartition(b"\0")[0]
            records, files = iter(raw.split(b"\0")), []
            for record in records:
                if len(record) < 4:
                    continue
                if len(files) == MAX_FILES:
                    truncated = True
                    break
                status, name = record[:2].decode("ascii", "replace"), os.fsdecode(record[3:])
                if prefix and name.startswith(prefix):
                    name = name[len(prefix):]
                if "R" in status or "C" in status:
                    next(records, None)
                files.append({"path": name, "status": status.strip(), "added": None, "removed": None})
            # Diff statistics are bounded too. Untracked directories remain
            # collapsed, so Git never expands a home folder into millions of files.
            try:
                counts, capped = git(path, "diff", "--relative", "--no-ext-diff", "--no-textconv", "--numstat", "-z", "HEAD", "--", ".")
                truncated |= capped
                stats = {}
                count_records = iter(counts.split(b"\0"))
                for record in count_records:
                    parts = record.split(b"\t", 2)
                    if len(parts) == 3:
                        name = parts[2]
                        if not name:  # -z rename format: counts NUL old NUL new
                            next(count_records, None)
                            name = next(count_records, b"")
                        if name:
                            stats[os.fsdecode(name)] = [int(n) if n.isdigit() else None for n in parts[:2]]
                for f in files:
                    if f["path"] in stats:
                        f["added"], f["removed"] = stats[f["path"]]
            except OSError:
                pass  # unborn HEAD / binary statistics: unknown, not zero
            return {"git": True, "files": files, "truncated": truncated,
                    "note": "Untracked folders are collapsed; some line counts may be unavailable." if any(f["added"] is None for f in files) else None}
        except OSError:
            return {"git": False, "files": [], "truncated": False,
                    "note": "Not a Git repository, or Git is unavailable or timed out."}

    def cached_changes(self):
        """Single-flight status scans; back off for the potentially huge home repo."""
        with self._changes_lock:
            key = (str(self.path), self.revision)
            ttl = 30 if self.path == Path.home().resolve() else 3
            cached = self._changes_cache
            if cached and cached[0] == key and time.monotonic() - cached[1] < ttl:
                return cached[2]
            data = self.changes()
            if key == (str(self.path), self.revision):
                self._changes_cache = (key, time.monotonic(), data)
            return data

    def diff(self, value: str):
        if not isinstance(value, str) or not value:
            raise ValueError("path is required")
        root = self.path
        path = (root / value).resolve()
        if not path.is_relative_to(root):
            raise ValueError("path must stay inside the workspace")
        relative = path.relative_to(root).as_posix()
        try:
            data, truncated = git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "HEAD", "--", relative)
        except OSError:
            # A new repository has no HEAD; show its staged diff instead.
            data, truncated = git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--cached", "--", relative)
        if not data and path.is_file():
            try:
                git(root, "ls-files", "--error-unmatch", "--", relative, limit=4096)
            except OSError:
                data, truncated = git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-index",
                                      "--", os.devnull, str(path), allowed=(0, 1))
        return {"path": relative, "diff": data.decode("utf-8", "replace"), "truncated": truncated}


def manager_message(manager, text: str, workspace: Workspace) -> str:
    """Inject at delivery (also covers queued turns), preserving the CLI session."""
    if manager.role == "manager" and getattr(manager, "_workspace_revision", None) != (str(workspace.path), workspace.revision):
        manager._workspace_revision = (str(workspace.path), workspace.revision)
        return f"[crewtop workspace] Current workspace: {workspace.path}. Use this as the base for new workers.\n\n" + text
    return text
