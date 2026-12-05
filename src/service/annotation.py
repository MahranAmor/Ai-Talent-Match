"""Human check of Claude's gold labels (Annotation page).

The page shows the blind sample of data/annotation/items.json (scripts/annot_sample.py) and saves each
answer to data/annotation/answers/<annotator>.json. Claude's labels (data/annotation/claude.json) are
never sent while a task is unfinished; once an annotator has finished a task, the page can show the
agreement and the disagreements, and the annotator's adjudication is saved apart from the blind answer.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .engine import DATA

DIR = DATA / "annotation"
router = APIRouter(prefix="/api/annot")
_lock = threading.Lock()

TASKS = {
    "a4": {"title": "A4 · Phrases de candidature", "question": "Chaque fait que la phrase affirme sur le candidat est-il dans le CV ?",
           "labels": ["S", "U", "C", "F"], "guide": "docs/annotation-a4.md"},
    "fit": {"title": "A3 / A7 · Adéquation candidat–offre", "question": "Note d'adéquation de 0 à 3",
            "labels": [0, 1, 2, 3], "guide": "docs/annotation-a3.md"},
    "a2": {"title": "A2 · Domaine et niveau des offres", "question": "Domaines (0, 1 adjacent, 2 cœur) et niveau de l'offre",
           "labels": None, "guide": "docs/annotation-a2.md"},
    "a6": {"title": "A6 · Lignes d'offres rédigées", "question": "La ligne affirme-t-elle un fait absent du brief ?",
           "labels": ["S", "U"], "guide": "docs/annotation-a6.md"},
}
DOMAINS = ["ai_ml", "ds", "dl", "cv", "de", "swe", "web", "emb", "sec", "tel", "net", "act"]
LEVELS = ["stage", "junior", "mid", "senior"]


def _items() -> dict:
    f = DIR / "items.json"
    if not f.exists():
        raise HTTPException(404, "No sample yet: run scripts/annot_sample.py")
    return json.loads(f.read_text(encoding="utf-8"))["tasks"]


def _claude() -> dict:
    return json.loads((DIR / "claude.json").read_text(encoding="utf-8"))


def _who(name: str) -> str:
    n = re.sub(r"[^A-Za-z0-9_-]", "", name.strip())[:32]
    if not n:
        raise HTTPException(400, "Annotator name required (letters, digits, - or _)")
    return n


def _answers(who: str) -> dict:
    f = DIR / "answers" / f"{who}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _save(who: str, data: dict) -> None:
    d = DIR / "answers"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{who}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _valid(task: str, label) -> bool:
    if task == "a2":
        return (isinstance(label, dict) and label.get("level") in LEVELS and isinstance(label.get("domains"), dict)
                and all(k in DOMAINS and v in (1, 2) for k, v in label["domains"].items()))
    return label in TASKS[task]["labels"]


def _same(task: str, a, b) -> bool:
    if task == "a2":
        return a["level"] == b["level"] and {k: v for k, v in a["domains"].items() if v} == {k: v for k, v in b["domains"].items() if v}
    return a == b


@router.get("/tasks")
def tasks(annotator: str = ""):
    items = _items()
    ans = _answers(_who(annotator)) if annotator.strip() else {}
    return [{"task": t, **meta, "n": len(items[t]), "done": len(ans.get(t, {})), "domains": DOMAINS, "levels": LEVELS}
            for t, meta in TASKS.items()]


@router.get("/{task}/items")
def task_items(task: str, annotator: str):
    if task not in TASKS:
        raise HTTPException(404, "Unknown task")
    ans = _answers(_who(annotator)).get(task, {})
    return {"items": _items()[task], "answers": {k: v["label"] for k, v in ans.items()},
            "notes": {k: v.get("note", "") for k, v in ans.items()}}


class AnswerIn(BaseModel):
    annotator: str
    item_id: str
    label: object
    note: str = Field("", max_length=500)


@router.post("/{task}/answer")
def answer(task: str, b: AnswerIn):
    if task not in TASKS:
        raise HTTPException(404, "Unknown task")
    if b.item_id not in {i["id"] for i in _items()[task]}:
        raise HTTPException(404, "Unknown item")
    if not _valid(task, b.label):
        raise HTTPException(400, "Invalid label")
    who = _who(b.annotator)
    with _lock:
        data = _answers(who)
        prev = data.setdefault(task, {}).get(b.item_id, {})
        data[task][b.item_id] = {"label": b.label, "note": b.note, "at": datetime.now().isoformat(timespec="seconds"),
                                 **({"adjudicated": prev["adjudicated"]} if "adjudicated" in prev else {})}
        _save(who, data)
    return {"ok": True, "done": len(data[task])}


@router.get("/{task}/compare")
def compare(task: str, annotator: str):
    """Claude's labels next to the annotator's, only once every item of the task is answered."""
    if task not in TASKS:
        raise HTTPException(404, "Unknown task")
    items = _items()[task]
    ans = _answers(_who(annotator)).get(task, {})
    if len(ans) < len(items):
        raise HTTPException(409, f"Finish the task first ({len(ans)}/{len(items)})")
    gold = _claude()[task]
    rows = [{"item_id": i["id"], "human": ans[i["id"]]["label"], "claude": gold[i["id"]],
             "agree": _same(task, ans[i["id"]]["label"], gold[i["id"]]), "adjudicated": ans[i["id"]].get("adjudicated")}
            for i in items]
    return {"agreement": sum(r["agree"] for r in rows) / len(rows), "rows": rows}


class AdjudicateIn(BaseModel):
    annotator: str
    item_id: str
    label: object


@router.post("/{task}/adjudicate")
def adjudicate(task: str, b: AdjudicateIn):
    """Final label after seeing Claude's, kept apart from the blind answer (which is what the agreement uses)."""
    if task not in TASKS or not _valid(task, b.label):
        raise HTTPException(400, "Invalid task or label")
    who = _who(b.annotator)
    with _lock:
        data = _answers(who)
        if len(data.get(task, {})) < len(_items()[task]) or b.item_id not in data[task]:
            raise HTTPException(409, "Finish the task first")
        data[task][b.item_id]["adjudicated"] = b.label
        _save(who, data)
    return {"ok": True}
