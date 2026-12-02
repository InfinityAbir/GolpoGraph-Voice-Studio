"""Story projects: an ordered list of scenes, each with its own script, voice and saved take."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path

MAX_SCENES = 300
MAX_SCENE_CHARS = 200_000
MAX_NAME = 120
PROJECT_ID_RE = re.compile(r"^[a-f0-9]{8,32}$")
SAFE_TAKE_RE = re.compile(r"^[A-Za-z0-9_.-]+\.wav$")


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _atomic_write(path: Path, data: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _clean_scene(raw: dict, index: int) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Each scene must be an object.")
    text = str(raw.get("text", ""))
    if len(text) > MAX_SCENE_CHARS:
        raise ValueError(f"Scene {index + 1} is too long (limit {MAX_SCENE_CHARS:,} characters).")
    take = raw.get("take")
    if take is not None and not (isinstance(take, str) and SAFE_TAKE_RE.match(take)):
        take = None
    sid = str(raw.get("id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{4,40}", sid):
        sid = uuid.uuid4().hex[:8]
    lang = raw.get("lang")
    return {
        "id": sid,
        "title": " ".join(str(raw.get("title", "")).split())[:MAX_NAME],
        "text": text,
        "voice": " ".join(str(raw.get("voice", "")).split())[:60],
        "lang": lang if isinstance(lang, str) and re.fullmatch(r"[a-z]{2,4}|auto", lang) else "",
        "take": take,
        "take_text": str(raw.get("take_text", ""))[:64] if take else "",
    }


class ProjectStore:
    """JSON files under ``<output_dir>/projects`` (one file per project, written atomically)."""

    def __init__(self, root: Path):
        self.root = Path(root) / "projects"

    def _path(self, project_id: str) -> Path | None:
        if not PROJECT_ID_RE.match(project_id or ""):
            return None
        return self.root / f"{project_id}.json"

    def list(self) -> list[dict]:
        out: list[dict] = []
        if not self.root.is_dir():
            return out
        for path in self.root.glob("*.json"):
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(doc, dict) or not PROJECT_ID_RE.match(str(doc.get("id", ""))):
                continue
            scenes = doc.get("scenes") or []
            out.append({
                "id": doc["id"], "name": doc.get("name", ""), "updated": doc.get("updated", ""),
                "scenes": len(scenes), "recorded": sum(1 for s in scenes if isinstance(s, dict) and s.get("take")),
            })
        out.sort(key=lambda d: d["updated"], reverse=True)
        return out

    def get(self, project_id: str) -> dict | None:
        path = self._path(project_id)
        if path is None or not path.is_file():
            return None
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return doc if isinstance(doc, dict) else None

    def create(self, name: str, voice: str = "", lang: str = "") -> dict:
        project_id = uuid.uuid4().hex[:12]
        doc = {
            "id": project_id,
            "name": " ".join(str(name).split())[:MAX_NAME] or "Untitled story",
            "created": _now(), "updated": _now(),
            "voice": voice, "lang": lang, "folder": "",
            "scenes": [_clean_scene({"title": "Scene 1"}, 0)],
        }
        _atomic_write(self.root / f"{project_id}.json", doc)
        return doc

    def save(self, project_id: str, body: dict) -> dict:
        path = self._path(project_id)
        existing = self.get(project_id)
        if path is None or existing is None:
            raise KeyError(project_id)
        scenes = body.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise ValueError("A project needs at least one scene.")
        if len(scenes) > MAX_SCENES:
            raise ValueError(f"A project is limited to {MAX_SCENES} scenes.")
        doc = {
            "id": project_id,
            "name": " ".join(str(body.get("name", existing.get("name", ""))).split())[:MAX_NAME] or "Untitled story",
            "created": existing.get("created", _now()),
            "updated": _now(),
            "voice": str(body.get("voice", existing.get("voice", "")))[:60],
            "lang": str(body.get("lang", existing.get("lang", "")))[:8],
            "folder": str(body.get("folder", existing.get("folder", "")))[:500],
            "scenes": [_clean_scene(s, i) for i, s in enumerate(scenes)],
        }
        _atomic_write(path, doc)
        return doc

    def delete(self, project_id: str) -> bool:
        path = self._path(project_id)
        if path is None or not path.is_file():
            return False
        path.unlink()
        return True
