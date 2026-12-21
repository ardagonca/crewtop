"""Local skill and plugin inventory; only public manifest metadata leaves here."""
from __future__ import annotations

import json
import re
from pathlib import Path


def _json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _text(value):
    return value[:2000] if isinstance(value, str) else None


def _skill(path):
    try:
        # Only the front matter, never the body of a skill or command.
        with path.open(encoding="utf-8-sig") as stream:
            if stream.readline().strip() != "---":
                return {"name": path.parent.name if path.name == "SKILL.md" else path.stem,
                        "description": None, "source": str(path)}
            lines = []
            for line in stream:
                if line.strip() == "---" or len(lines) >= 100:
                    break
                lines.append(line)
        fields = {}
        key = None
        for line in lines:
            match = re.match(r"^(name|description):\s*(.*?)\s*$", line)
            if match:
                key, value = match.groups()
                fields[key] = "" if value in ("|", ">", "|-", ">-") else value.strip("\"'")
            elif key and line[:1].isspace():
                fields[key] += " " + line.strip()
            else:
                key = None
        return {"name": fields.get("name") or (path.parent.name if path.name == "SKILL.md" else path.stem),
                "description": _text(fields.get("description")), "source": str(path)}
    except (OSError, UnicodeError):
        return None


def discover(cwd: str, home: Path | None = None) -> dict:
    home, project = home or Path.home(), Path(cwd).expanduser().resolve()
    specs = {
        "claude": ([home / ".claude", project / ".claude"], [home / ".claude" / "plugins", project / ".claude" / "plugins"]),
        "codex": ([home / ".agents", home / ".codex", project / ".agents", project / ".codex"],
                  [home / ".codex" / "plugins", project / ".codex" / "plugins"]),
        "agy": ([home / ".agy", home / ".gemini", home / ".gemini" / "antigravity",
                 home / ".gemini" / "antigravity-cli", home / ".gemini" / "antigravity-cli" / "builtin",
                 home / ".gemini" / "antigravity-ide" / "builtin", project / ".agent", project / ".agents",
                 project / ".agy", project / ".gemini"],
                [home / ".agy" / "plugins", home / ".gemini" / "antigravity-cli" / "plugins",
                 home / ".gemini" / "antigravity-ide" / "plugins",
                 project / ".agy" / "plugins", project / ".gemini" / "plugins"]),
    }
    providers = []
    for backend, (roots, plugin_roots) in specs.items():
        skills, plugins, notes = {}, {}, []

        def scan_skills(root):
            try:
                # Explicitly probe directories: newer pathlib glob versions
                # silently skip permission failures.
                for sub in (root / "skills", root / "commands"):
                    try:
                        next(sub.iterdir(), None)
                    except FileNotFoundError:
                        pass
                    except OSError:
                        notes.append("Some skill folders could not be read.")
                for pattern in ("skills/*/SKILL.md", "skills/.system/*/SKILL.md", "commands/*.md"):
                    for path in root.glob(pattern):
                        if value := _skill(path):
                            skills[str(path)] = value
            except OSError:
                notes.append("Some skill folders could not be read.")

        for root in roots:
            scan_skills(root)
        for root in plugin_roots:
            installed = _json(root / "installed_plugins.json")
            enabled = installed.get("enabledPlugins", {})
            settings = _json(root.parent / "settings.json").get("enabledPlugins", {})
            if isinstance(settings, dict):
                enabled = {**(enabled if isinstance(enabled, dict) else {}), **settings}
            entries = installed.get("plugins", {})
            manifests = {}
            if isinstance(entries, dict):
                for ident, records in entries.items():
                    for record in records if isinstance(records, list) else [records]:
                        if not isinstance(record, dict):
                            continue
                        location = record.get("installPath")
                        folder = Path(location) if isinstance(location, str) else None
                        manifest = {}
                        if folder:
                            manifest = _json(folder / ".claude-plugin" / "plugin.json") or _json(folder / ".codex-plugin" / "plugin.json") or _json(folder / "plugin.json")
                            scan_skills(folder)
                            manifests[str(folder)] = True
                        plugins[ident] = {"name": _text(manifest.get("name")) or ident,
                                          "version": _text(record.get("version")) or _text(manifest.get("version")),
                                          "enabled": enabled.get(ident) if isinstance(enabled, dict) and isinstance(enabled.get(ident), bool) else None,
                                          "description": _text(manifest.get("description"))}
            try:
                for pattern in ("*/plugin.json", "*/.claude-plugin/plugin.json", "*/.codex-plugin/plugin.json",
                                "cache/*/*/*/.claude-plugin/plugin.json", "cache/*/*/*/.codex-plugin/plugin.json",
                                "cache/*/*/.claude-plugin/plugin.json", "cache/*/*/.codex-plugin/plugin.json"):
                    for path in root.glob(pattern):
                        folder = path.parent.parent if path.parent.name.startswith(".") else path.parent
                        if str(folder) in manifests:
                            continue
                        manifest = _json(path)
                        if not isinstance(manifest.get("name"), str):
                            continue
                        name = manifest["name"]
                        plugins[str(folder)] = {"name": name, "version": _text(manifest.get("version")),
                                               "enabled": None, "description": _text(manifest.get("description"))}
                        scan_skills(folder)
            except OSError:
                notes.append("Some plugin folders could not be read.")
        if any(v["enabled"] is None for v in plugins.values()):
            notes.append("Plugin activation could not be determined from local manifests.")
        if not plugins:
            notes.append("No local plugin manifests found; installation and activation are unknown.")
        if any(v["description"] is None for v in skills.values()):
            notes.append("Some skill descriptions are unavailable.")
        if any(v["version"] is None or v["description"] is None for v in plugins.values()):
            notes.append("Some plugin versions or descriptions are unavailable.")
        providers.append({"backend": backend, "skills": list(skills.values()), "plugins": list(plugins.values()),
                          "note": " ".join(dict.fromkeys(notes)) or None})
    return {"providers": providers}
