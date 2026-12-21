"""Opaque, persistent upload references. Files are data; never unpacked or run."""
from __future__ import annotations

import base64
import json
import mimetypes
import re
from pathlib import Path

from .agent import STORE

MAX_UPLOAD = 25 * 1024 * 1024
UPLOADS = STORE / "uploads"
ID = re.compile(r"[a-f0-9]{32}\Z")
IMAGES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


def safe_name(name: str) -> str:
    name = re.split(r"[/\\]", name)[-1]
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', "_", name).strip(" .")[:180]
    if not name or name.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10))}:
        name = "upload" + (Path(name).suffix if name else "")
    if name.casefold() == "meta.json":
        name = "upload-meta.json"
    return name


def resolve(ids, root: Path | None = None) -> list[dict]:
    root = (root or UPLOADS).resolve()
    if not isinstance(ids, list) or any(not isinstance(i, str) or not ID.fullmatch(i) for i in ids):
        raise ValueError("attachments must be a list of upload ids")
    out = []
    for ident in dict.fromkeys(ids):
        try:
            folder = root / ident
            if folder.is_symlink() or folder.resolve().parent != root:
                raise ValueError()
            data = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            name = data["name"]
            if not isinstance(name, str) or safe_name(name) != name:
                raise ValueError()
            path = folder / name
            if path.is_symlink() or not path.is_file() or path.resolve().parent != folder:
                raise ValueError()
            out.append({"id": ident, "name": name, "mime": mimetypes.guess_type(name)[0] or "application/octet-stream", "path": str(path.resolve())})
        except (OSError, ValueError, KeyError, TypeError):
            raise ValueError(f"unknown upload id: {ident}") from None
    return out


def public(files: list[dict]) -> list[dict]:
    return [{k: f[k] for k in ("id", "name", "mime")} for f in files]


def prompt(text: str, files: list[dict]) -> str:
    if not files:
        return text
    return text + "\n\nAttachments (local data files):\n" + "\n".join(
        f"- {f['id']} ({f['mime']}): {json.dumps(f['path'], ensure_ascii=False)}" for f in files)


def claude_content(text: str, files: list[dict]):
    blocks = [{"type": "text", "text": prompt(text, files)}]
    for f in files:
        if f["mime"] in IMAGES or f["mime"] == "application/pdf":
            blocks.append({"type": "document" if f["mime"] == "application/pdf" else "image",
                           "source": {"type": "base64", "media_type": f["mime"],
                                      "data": base64.b64encode(Path(f["path"]).read_bytes()).decode("ascii")}})
    return blocks if files else text


async def deliver(ad, text: str, files: list[dict]) -> None:
    if files:
        await ad.send_attachments(text, files)
    else:
        await ad.send(text)
