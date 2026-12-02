"""Stage 3, level 3: a fine-tuned multilingual token classifier (mDeBERTa-v3) for the entities
that rules and dictionaries cannot find: skills outside any vocabulary, job titles, employers,
schools and degrees.

The CV text is cut into windows of whole lines; each window is tagged token by token with BIO
labels, and tags are turned back into character spans of the stage 1 text, so every entity keeps
the traceability rule: text[start:end] == entity.text. Torch is imported only when a model is used.
"""
from __future__ import annotations

import re
from pathlib import Path

from profileur.entities import Entity, EntityType
from profileur.extract import ExtractedDocument

TYPES = ["SKILL", "JOB_TITLE", "ORGANIZATION", "SCHOOL", "DEGREE"]
TAGS = ["O"] + [f"{p}-{t}" for t in TYPES for p in ("B", "I")]
MAX_TOKENS = 384
WINDOW_WORDS = 120


def windows(doc: ExtractedDocument) -> list[tuple[int, int]]:
    """(start, end) character ranges of consecutive whole lines, about WINDOW_WORDS words each."""
    out, start, words, prev_end = [], None, 0, 0
    for line in doc.lines:
        n = len(line.text.split())
        if start is not None and words + n > WINDOW_WORDS:
            out.append((start, prev_end))
            start, words = None, 0
        if start is None:
            start = line.start
        words += n
        prev_end = line.end
    if start is not None:
        out.append((start, prev_end))
    return out


def token_tags(offsets: list[tuple[int, int]], text: str, spans: list[tuple[int, int, str]]) -> list[int]:
    """BIO tag id per token, -100 for special tokens. A token is B- if it starts its span."""
    tags = []
    for s, e in offsets:
        if s == e:
            tags.append(-100)
            continue
        while s < e and text[s].isspace():  # sentencepiece offsets can include the leading space
            s += 1
        tag = "O"
        for a, b, typ in spans:
            if a <= s < b:
                tag = ("B-" if s == a else "I-") + typ
                break
        tags.append(TAGS.index(tag))
    return tags


# Where each type can appear, by stage 2 section: a job title in the CONTACT block is a headline,
# a "degree" inside a project bullet is a course name. Skills can appear anywhere.
ALLOWED_SECTIONS = {
    "JOB_TITLE": {"EXPERIENCE", "OTHER"},
    "ORGANIZATION": {"EXPERIENCE", "OTHER", "PROJECT"},
    "SCHOOL": {"EDUCATION"},
    "DEGREE": {"EDUCATION"},
}


def section_filter(entities: list[Entity], doc: ExtractedDocument, labels: list[str]) -> list[Entity]:
    """Drop level 3 entities found in a section where their type does not belong."""
    import bisect
    starts = [l.start for l in doc.lines]
    kept = []
    for e in entities:
        allowed = ALLOWED_SECTIONS.get(e.type.value)
        line = max(0, bisect.bisect_right(starts, e.start) - 1)
        if allowed is None or labels[line] in allowed:
            kept.append(e)
    return kept


# A score right after a name: "F1 0,7086", "Precision@k 0.91", "Accuracy 99,3 %" (not "Python 3.11")
_SCORE_AFTER = re.compile(r"\s*[:=]?\s*(?:0[.,]\d+|\d+(?:[.,]\d+)?\s*%)")
_WORD_BEFORE = re.compile(r"(?:^|(?<=[\s(\"'«]))([^\W\d_][\w.+#]*(?:-[\w.+#]+)*)([ -])$")


_EDGE = "\"'«»“”‘’.,;:"
_SUFFIX = re.compile(r"-(?:based|powered|driven|enabled|like)$", re.I)
_FUNCTION_START = re.compile(r"(?:de|des|du|d'|la|le|les|of|the|and|et|en|for|pour)\s", re.I)


def _trim(e: Entity, text: str) -> Entity | None:
    """Quotes and punctuation on the span's edges ('Data Vault"'), and an adjective suffix
    ("YOLOv8-based") are not part of the name."""
    start, end = e.start, e.end
    while start < end and text[start] in _EDGE and text[start] != ".":  # ".NET" keeps its dot
        start += 1
    while end > start and text[end - 1] in _EDGE:
        end -= 1
    m = _SUFFIX.search(text, start, end)
    if m and m.end() == end and m.start() > start:
        end = m.start()
    if end <= start:
        return None
    return e if (start, end) == (e.start, e.end) else e.model_copy(update={"start": start, "end": end,
                                                                            "text": text[start:end]})


def skill_filter(entities: list[Entity], doc: ExtractedDocument) -> list[Entity]:
    """Clean level 3 skills (measured on the real dev CVs, docs in reports/stage3_level3.md):

    - a name followed by a score is a metric, not a skill: "F1 0,7086", "Silhouette 0,7134";
    - a capitalised span whose previous word is also capitalised, but not an acronym and not the
      line's first word, is a cut name, extended to that word: "Dense Retrieval", "Multi-Task
      Learning" (but "CRDT Yjs" and "WAN MPLS" are two skills); a lower-case span after an
      acronym too: "IA générative".
    Names on dated entry headers ("PaperPilot | Oct 2026 - Present") are left alone: project titles
    often name real skills ("Distributed Rate Limiter in Rust | Feb 2026"). Other types are
    returned unchanged.
    """
    import bisect
    starts = [l.start for l in doc.lines]
    kept = []
    for e in entities:
        if e.type is not EntityType.SKILL:
            kept.append(e)
            continue
        line = doc.lines[max(0, bisect.bisect_right(starts, e.start) - 1)]
        if _SCORE_AFTER.match(doc.text, e.end):
            continue
        e = _trim(e, doc.text)
        if e is None:
            continue
        if _FUNCTION_START.match(e.text):
            # "de données" is the end of "traitement de données": take the head word, or drop
            m = _WORD_BEFORE.search(doc.text[line.start:e.start])
            if not m:
                continue
            start = line.start + m.start(1)
            kept.append(e.model_copy(update={"start": start, "text": doc.text[start:e.end]}))
            continue
        start = e.start
        for _ in range(3):  # at most three words added
            m = _WORD_BEFORE.search(doc.text[line.start:start])
            if not m or line.start + m.start(1) == line.start:
                break  # nothing before, or the line's first word (often a verb: "Built", "Développé")
            word, here = m.group(1), doc.text[start]
            acronym = word.isupper() and len(word) >= 2
            joins = (word[0].isupper() and here.isupper() and not acronym) or (here.islower() and acronym)
            if not joins:
                break
            start = line.start + m.start(1)
        if start != e.start:
            e = e.model_copy(update={"start": start, "text": doc.text[start:e.end]})
        kept.append(e)
    return kept


_EVENT_LINE = re.compile(r"\b(?:ieee|challenge|hackathon|congress|congr[eè]s|competition|comp[ée]tition|concours|"
                         r"[ée]dition|organi[sz]er|organisateur|olympiad\w*)\b", re.I)
_EVENT_ACRONYM = re.compile(r"[A-Z]{2,6}(?: \d{1,3})?")
_NAMED_BEFORE = re.compile(r"\b(?:projet|project)\s*:\s*$", re.I)
_NAMED_AFTER = re.compile(r"\s*,\s*(?:un|une|a|an)\s", re.I)


def name_filter(entities: list[Entity], doc: ExtractedDocument) -> list[Entity]:
    """Drop level 3 "skills" that name an event or the candidate's own product (real dev CVs):

    - an upper-case acronym on a line about an event: "IEEE TRYP 13 PES & YP Technical Challenge";
    - a name the CV introduces: "Projet : Workflow Maturity Scoring System", "CodeAtlas, a
      LangGraph multi-agent system", "XAI-Derm, un assistant". Every mention of that name in
      the CV is dropped ("Mots-clés : ..., Plant Hub" too).
    """
    import bisect
    from profileur.entities import _key
    starts = [l.start for l in doc.lines]
    line_of = lambda e: doc.lines[max(0, bisect.bisect_right(starts, e.start) - 1)]
    named = set()
    for e in entities:
        if e.type is EntityType.SKILL:
            line = line_of(e)
            if _NAMED_BEFORE.search(doc.text[line.start:e.start]) or _NAMED_AFTER.match(doc.text, e.end):
                named.add(_key(e.text))
    kept = []
    for e in entities:
        if e.type is EntityType.SKILL:
            if _key(e.text) in named:
                continue
            line = line_of(e)
            if _EVENT_ACRONYM.fullmatch(e.text) and _EVENT_LINE.search(line.text):
                continue
        kept.append(e)
    return kept


# Pieces of an entry header: "PaperPilot | In progress", "Projet : WMSS (WMSS)", "Table Helper - Assistant ..."
_HEADER_PIECES = re.compile(r"\t|\s[|•·]\s|\s[–—-]\s|[():,;]")
_LIST_LINE = re.compile(r"^\s*(stack|tools|outils|technologies|tech|mots-cl[ée]s|keywords|environnement|"
                        r"environment|comp[ée]tences|skills)\b", re.I)
_HEADER_SECTIONS = {"EXPERIENCE", "PROJECT", "EDUCATION", "OTHER"}


def header_name_filter(entities: list[Entity], doc: ExtractedDocument, labels: list[str]) -> list[Entity]:
    """Drop level 3 skills that fill a whole piece of an entry header: on "PaperPilot | In progress
    Oct 2026" or "Plant Hub | Nexsoft (PFA)", the names are the project and the employer.

    A header is a line of an entry section that is bold, or holds a date, and is not a list line
    ("Stack: Python, PyTorch" or "Mots-clés : Figma, Excalidraw" keep their skills). A skill that is
    only part of a piece stays: "Distributed Rate Limiter in Rust" keeps Rust.
    """
    import bisect
    from profileur.entities import _key, dates
    starts = [l.start for l in doc.lines]
    pieces_of: dict[int, set[str]] = {}
    kept = []
    for e in entities:
        if e.type is not EntityType.SKILL:
            kept.append(e)
            continue
        k = max(0, bisect.bisect_right(starts, e.start) - 1)
        if k not in pieces_of:
            line = doc.lines[k]
            is_header = (labels[k] in _HEADER_SECTIONS and not _LIST_LINE.match(line.text)
                         and line.text.count(",") < 2 and (line.bold >= 0.5 or dates(line.text)))
            pieces_of[k] = {_key(p) for p in _HEADER_PIECES.split(line.text) if p.strip()} if is_header else set()
        if _key(e.text) not in pieces_of[k]:
            kept.append(e)
    return kept


class NerModel:
    def __init__(self, path: str | Path, device: str | None = None):
        import torch
        from transformers import AutoModelForTokenClassification, AutoTokenizer
        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.tokenizer = AutoTokenizer.from_pretrained(str(path))
        self.model = AutoModelForTokenClassification.from_pretrained(str(path)).to(self.device).eval()
        self.name = Path(str(path)).name

    def predict(self, doc: ExtractedDocument, min_score: float = 0.5) -> list[Entity]:
        entities = []
        for w_start, w_end in windows(doc):
            text = doc.text[w_start:w_end]
            for typ, s, e, scores in self._tag_window(text):
                entity = self._entity(doc, w_start, text, typ, s, e, scores, min_score)
                if entity:
                    entities.append(entity)
        return entities

    def _tag_window(self, text: str) -> list[tuple[str, int, int, list[float]]]:
        """(type, start, end, word scores) of each tagged span, offsets within the window.

        Decisions are made word by word, from each word's first sub-word piece ("d'Ingénieurs" is
        cut into d ' In géni eurs): a span always covers whole words, never "géni".
        """
        enc = self.tokenizer(text, return_offsets_mapping=True, truncation=True, max_length=MAX_TOKENS,
                             return_tensors="pt")
        word_ids = enc.word_ids()
        offsets = enc.pop("offset_mapping")[0].tolist()
        with self.torch.no_grad():
            probs = self.model(**{k: v.to(self.device) for k, v in enc.items()}).logits[0].softmax(-1).cpu().tolist()
        words: dict[int, list] = {}  # word id -> [start, end, probabilities of its first piece]
        for wid, (s, e), p in zip(word_ids, offsets, probs):
            if wid is None or s == e:
                continue
            while s < e and text[s].isspace():
                s += 1
            if wid not in words:
                words[wid] = [s, e, p]
            else:
                words[wid][1] = e
        spans, current = [], None
        for wid in sorted(words):
            s, e, p = words[wid]
            tag_id = max(range(len(p)), key=p.__getitem__)
            tag = TAGS[tag_id]
            if current is not None and tag == f"I-{current[0]}":
                current[2] = e
                current[3].append(p[tag_id])
                continue
            if current:
                spans.append(tuple(current))
            current = [tag[2:], s, e, [p[tag_id]]] if tag != "O" else None  # a stray I- starts a span
        if current:
            spans.append(tuple(current))
        return spans

    def _entity(self, doc, w_start, text, typ, s, e, scores, min_score):
        # Trim trailing punctuation, but keep a closing bracket that has its opening one: "(INSAT)"
        while e > s and (text[e - 1] in " ,;:.|" or (text[e - 1] == ")" and text[s:e].count("(") < text[s:e].count(")"))):
            e -= 1
        while s < e and (text[s] in " ,;:.|" or (text[s] == "(" and ")" not in text[s:e])):
            s += 1
        if not any(c.isalpha() for c in text[s:e]):
            return None  # "964", "-": no letters, not an entity
        score = sum(scores) / len(scores)
        if e <= s or score < min_score:
            return None
        start, end = w_start + s, w_start + e
        return Entity(type=EntityType(typ), start=start, end=end, text=doc.text[start:end], level=3,
                      method=self.name, value={"score": round(score, 3)})
