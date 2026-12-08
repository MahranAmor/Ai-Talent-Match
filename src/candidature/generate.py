"""A4 generation with a local model through Ollama (spec 5.1, 5.2, 5.4).

Conditions (ablation 2 of spec 9.2):
  profile_free  A1's structured profile only, free text      (no CV wording as context)
  cv_free       the whole CV text, free text                  (plain LLM, no guard: the baseline)
  rag_free      the CV passages closest to the offer, with ids, free text
  rag_schema    the same passages, JSON constrained by GeneratedApplication, each sentence citing ids
The NLI verifier (verify.py) runs after rag_schema to give the full system.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from pathlib import Path

from .schema import Application, GeneratedApplication, Passage, Unit

OLLAMA = "http://localhost:11434/api/chat"
MODEL = os.environ.get("TM_LLM", "qwen2.5:latest")  # TM_LLM: benchmark override (scripts/bench_*)
PROMPTS = Path(__file__).resolve().parents[2] / "prompts" / "a4"
CONDITIONS = ["profile_free", "cv_free", "rag_free", "rag_schema"]
LANG = {"fr": "français", "en": "anglais"}
TEMPLATE = {"fr": ("Madame, Monsieur,", "Je vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées."),
            "en": ("Dear Hiring Manager,", "Kind regards,")}


def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")


def chat(text: str, schema: dict | str | None = None, seed: int = 42, temperature: float = 0.3,
         model: str = MODEL, timeout: int = 600) -> str:
    body = {"model": model, "messages": [{"role": "user", "content": text}], "stream": False,
            "options": {"temperature": temperature, "seed": seed, "num_ctx": 8192, "num_predict": 1500}}
    if schema is not None:
        body["format"] = schema
    req = urllib.request.Request(OLLAMA, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)["message"]["content"]


def unload(model: str = MODEL) -> None:
    """Free the GPU for the verifier (6 GB card: Qwen and BGE-M3 + NLI do not fit together)."""
    body = {"model": model, "keep_alive": 0}
    req = urllib.request.Request("http://localhost:11434/api/generate", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()


def require_ollama_gpu(model: str = MODEL) -> float:
    """Load the model and return the share of it in GPU memory; stop if none (Ollama falls back to the CPU
    silently, see offres.encode.gpu_or_fail). TALENTMATCH_ALLOW_CPU=1 accepts the CPU."""
    import os
    chat("OK", seed=0, temperature=0.0, model=model)
    with urllib.request.urlopen("http://localhost:11434/api/ps", timeout=30) as r:
        running = {m["name"]: m for m in json.load(r).get("models", [])}
    m = running.get(model) or next(iter(running.values()), None)
    share = (m["size_vram"] / m["size"]) if m and m.get("size") else 0.0
    if share == 0.0 and os.environ.get("TALENTMATCH_ALLOW_CPU") != "1":
        raise RuntimeError(f"Ollama runs {model} on the CPU (no GPU memory used). Restart the laptop so the "
                           "RTX 4050 is visible, then restart Ollama; or set TALENTMATCH_ALLOW_CPU=1.")
    return share


def passages_block(ps: list[Passage]) -> str:
    return "\n".join(f"[{p.pid}] {p.text}" for p in ps)


def build_prompt(job: dict, condition: str) -> str:
    if condition == "profile_free":
        evidence = job["digest"]
    elif condition == "cv_free":
        evidence = job["cv_text"]
    else:
        evidence = passages_block([Passage(**p) for p in job["cv_passages"] if p["pid"] in job["rag"]])
    fmt = prompt("format_schema" if condition.endswith("schema") else "format_free")
    return prompt("generate").format(offer=job["offer_text"], evidence=evidence, lang_name=LANG[job["lang"]],
                                     missing=", ".join(job["missing"]) or "aucune", format=fmt)


_H = re.compile(r"^\s*#{2,3}\s*(.+?)\s*$")


def parse_free(text: str) -> tuple[list[Unit], bool]:
    """Read the '## Résumé / ## Expériences / ## Lettre' answer into units (one per sentence or bullet)."""
    from .passages import split_sentences
    units, section, group, para = [], None, -1, []
    seen = set()

    def flush():
        nonlocal para
        if para and section == "lettre":
            units.extend(Unit(section="lettre", group=group, texte=s) for s in split_sentences(" ".join(para)))
        para = []

    for line in text.splitlines():
        h = _H.match(line)
        if h and line.lstrip().startswith("## ") and not line.lstrip().startswith("###"):
            flush()
            name = h.group(1).lower()
            section = ("resume" if name.startswith(("résumé", "resume", "summary", "profil")) else
                       "experience" if name.startswith(("expérience", "experience")) else
                       "lettre" if name.startswith(("lettre", "letter", "cover")) else None)
            seen.add(section)
            group = -1 if section == "experience" else 0
            continue
        if section == "experience" and h:
            group += 1
            continue
        s = line.strip()
        if section == "resume" and s:
            units.extend(Unit(section="resume", texte=x) for x in split_sentences(s.lstrip("-• ")))
        elif section == "experience" and s.startswith(("-", "•", "*")):
            units.append(Unit(section="experience", group=max(group, 0), texte=s.lstrip("-•* ").strip()))
        elif section == "lettre":
            if s:
                para.append(s)
            elif para:
                flush()
                group += 1
    flush()
    units = [u for u in units if u.texte and not (u.section == "lettre" and _TEMPLATE_LINE.match(u.texte))]
    return units, {"resume", "experience", "lettre"} <= seen


# Greeting, closing and signature lines: the letter's frame comes from TEMPLATE and is not graded (the free
# conditions sometimes write it anyway, against the prompt).
_TEMPLATE_LINE = re.compile(
    r"^\s*(dear\b|to whom|madame|monsieur|bonjour|best regards|kind regards|regards|sincerely|yours|"
    r"cordialement|bien cordialement|je vous prie|veuillez agréer|thank you for (your|considering)|"
    r"merci (de|pour) (votre|l'attention)|\[)", re.I)


def parse_schema(text: str) -> tuple[list[Unit], bool]:
    try:
        g = GeneratedApplication.model_validate_json(text)
    except Exception:
        return [], False
    units = [Unit(section="resume", texte=s.texte, sources=s.sources) for s in g.resume]
    for i, e in enumerate(g.experiences):
        units += [Unit(section="experience", group=i, texte=s.texte, sources=s.sources) for s in e.puces]
    for i, p in enumerate(g.lettre):
        units += [Unit(section="lettre", group=i, texte=s.texte, sources=s.sources) for s in p.phrases]
    return [u for u in units if u.texte.strip()], True


def generate(job: dict, condition: str, seed: int = 42) -> Application:
    t0 = time.time()
    schema = GeneratedApplication.model_json_schema() if condition.endswith("schema") else None
    raw = chat(build_prompt(job, condition), schema=schema, seed=seed)
    units, ok = (parse_schema if schema else parse_free)(raw)
    return Application(app_id=job["app_id"], condition=condition, lang=job["lang"], offer_id=job["offer_id"],
                       units=units, raw=raw, seconds=time.time() - t0, parse_ok=ok)


def render(app: Application, name: str = "", subject: str = "") -> str:
    """The application as the candidate would read it (removed units left out). `subject`: a fixed line
    naming the offer, above the greeting (a template line like the greeting, so not a verified unit)."""
    hello, bye = TEMPLATE[app.lang]
    kept = app.kept()
    out = ["## Résumé" if app.lang == "fr" else "## Summary", " ".join(u.texte for u in kept if u.section == "resume"),
           "", "## Expériences" if app.lang == "fr" else "## Experience"]
    for g in sorted({u.group for u in kept if u.section == "experience"}):
        out += [f"- {u.texte}" for u in kept if u.section == "experience" and u.group == g] + [""]
    out += ["## Lettre" if app.lang == "fr" else "## Letter"] + ([subject, ""] if subject else []) + [hello, ""]
    for g in sorted({u.group for u in kept if u.section == "lettre"}):
        out += [" ".join(u.texte for u in kept if u.section == "lettre" and u.group == g), ""]
    return "\n".join(out + [bye, name])
