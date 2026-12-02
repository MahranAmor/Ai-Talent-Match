"""Stage 2: line-level section segmentation.

Every line of the stage 1 output gets one of nine labels (spec, section 4.1). This is sequence
labelling, not independent classification: after a heading "Experience", every line is
EXPERIENCE until the next heading, and a CRF learns exactly that dependency.

Three segmenters share one interface, `predict(doc) -> list[str]`:
- RuleSegmenter: heading dictionary plus layout clues, the baseline to beat;
- LineClassifier: logistic regression, each line on its own;
- CrfSegmenter: conditional random field over the whole line sequence (the spec's choice).

The heading dictionary is learned from the section titles of the training CVs only, never
written by hand: a hand-written list would quietly include the wording of the styles it is
later tested on. A title whose words were never seen in training must be recognised by layout.

Annotation rules (the same for automatic and hand labelling, see docs/annotation-stage2.md):
- the heading line itself is SECTION_HEADER;
- everything above the first heading (name, headline, contact) is CONTACT;
- a line belongs to the section of the heading above it, whatever it contains.
"""
from __future__ import annotations

import pickle
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from enum import Enum
from pathlib import Path
from typing import Iterable

from pydantic import BaseModel

from profileur.extract import ExtractedDocument

STAGE_VERSION = "stage2-0.3.0"


class Label(str, Enum):
    CONTACT = "CONTACT"
    SUMMARY = "SUMMARY"
    EXPERIENCE = "EXPERIENCE"
    EDUCATION = "EDUCATION"
    SKILLS = "SKILLS"
    PROJECT = "PROJECT"
    LANGUAGE = "LANGUAGE"
    OTHER = "OTHER"
    SECTION_HEADER = "SECTION_HEADER"


# ---------------------------------------------------------------- heading dictionary

# Words too generic to point to one section ("Professional Experience", "Professional Summary")
STOPWORDS = {"and", "et", "de", "des", "du", "d", "la", "le", "les", "l", "the", "of", "en", "a", "my", "mes",
             "key", "main", "other", "autres", "professional", "professionnel", "professionnelle",
             "professionnelles", "professionnels", "personal", "personnel", "personnels", "selected", "relevant"}


def _fold(s: str) -> str:
    """Lower case, no accents, single spaces: 'Expériences  Professionnelles' -> 'experiences professionnelles'."""
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _tokens(text: str) -> list[str]:
    return [t for t in _fold(text).split() if len(t) > 1 and t not in STOPWORDS]


# Words of a heading about student life or volunteering: such a section is OTHER even when its title
# also says "experience" ("Expérience associative", "Leadership & Extracurricular Experience"), so
# that its roles (treasurer, member, chair) are never read as jobs.
VOLUNTEER_HEADING = {"associative", "associatif", "associatifs", "associatives", "association", "associations",
                     "benevolat", "benevole", "benevoles", "volunteering", "volunteer", "extracurricular",
                     "curricular", "parascolaire", "parascolaires", "leadership", "engagement", "engagements",
                     "activities", "activites", "club", "clubs", "community", "communautaire", "scout", "scouts"}


def volunteer_heading(text: str) -> bool:
    return len(text.split()) <= 8 and any(t in VOLUNTEER_HEADING for t in _fold(text).split())


def volunteer_sections(doc: "ExtractedDocument", labels: list[str]) -> list[str]:
    """A section opened by a volunteering heading is OTHER, never EXPERIENCE (see VOLUNTEER_HEADING)."""
    out, inside = list(labels), False
    for i, lab in enumerate(out):
        if lab == "SECTION_HEADER":
            inside = volunteer_heading(doc.lines[i].text)
        elif inside and lab == "EXPERIENCE":
            out[i] = "OTHER"
    return out


class HeadingDictionary:
    """Words of the training section titles, each mapped to the section it opens.

    A word is kept only if at least 80% of the training titles containing it open the same
    section, so ambiguous words ("training" in "Education & Training" and in "Certifications &
    Training") are left out.
    """

    def __init__(self, headings: Iterable[tuple[str, Label]] = ()):
        votes: dict[str, Counter] = defaultdict(Counter)
        for text, label in headings:
            for tok in set(_tokens(text)):
                votes[tok][label] += 1
        self.words = {}
        for tok, c in votes.items():
            label, n = c.most_common(1)[0]
            if n / sum(c.values()) >= 0.8:
                self.words[tok] = label

    def family(self, text: str) -> Label | None:
        """The section a heading-like text opens, by majority of its known words."""
        if volunteer_heading(text):
            return Label.OTHER
        c = Counter(self.words[t] for t in _tokens(text) if t in self.words)
        return c.most_common(1)[0][0] if c else None


EMPTY_DICTIONARY = HeadingDictionary()


# ---------------------------------------------------------------- features

YEAR = re.compile(r"\b(19|20)\d{2}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"\+?\d[\d .-]{7,}\d")
URL = re.compile(r"(https?://|www\.|linkedin\.com|github\.com)", re.I)


def _short(text: str) -> bool:
    return len(text.split()) <= 6 and not YEAR.search(text) and "\t" not in text


# Exact measurements: they let a model memorise one template's sizes and gaps. The "robust"
# feature set keeps only the relative yes/no clues derived from them (bigger, big_gap...).
EXACT_VALUES = ("size_ratio", "gap_ratio", "position", "words", "bold")


def style_heads(doc: ExtractedDocument, own: list[dict], dictionary: HeadingDictionary) -> list[int]:
    """Lines that share the title style of the CV (rules v2).

    Sure titles are short lines with a dictionary word and a title look; their most common style
    (size, bold, capitals) is the CV's title style. Other short lines count as titles if they have
    that style and at least 80% of the sure titles' smallest gap above. Without sure titles, any
    short line with a dictionary word or a title look counts.
    """
    lines = doc.lines
    candidates = [i for i in range(1, len(lines)) if not lines[i].bullet and own[i]["short"]]
    family = {i: dictionary.family(lines[i].text) for i in candidates}

    def looks(i):
        f = own[i]
        return f["bigger"] or f["rule_below"] or f["small_caps"] or (f["all_bold"] and f["upper"])

    def style(i):
        f = own[i]
        return round(lines[i].size_ratio, 1), f["all_bold"], f["upper"] or f["small_caps"]

    sure = [i for i in candidates if family[i] and (looks(i) or own[i]["all_bold"])]
    if not sure:
        return [i for i in candidates if family[i] or looks(i)]
    common = Counter(style(i) for i in sure).most_common(1)[0][0]
    min_gap = min(own[i]["gap_ratio"] for i in sure if style(i) == common)
    return [i for i in candidates if style(i) == common and (i in sure or own[i]["gap_ratio"] >= 0.8 * min_gap)]


def line_features(doc: ExtractedDocument, dictionary: HeadingDictionary = EMPTY_DICTIONARY, *,
                  style: bool = False, namer: "SectionNamer | None" = None, robust: bool = False) -> list[dict]:
    """One feature dict per line: layout clues from stage 1, text clues, and the neighbours' clues.

    style:  add "style_head", true when the line matches the CV's title style (rules v2).
    namer:  add what the content of the section below a style title looks like.
    robust: drop exact measurements, keep relative clues only.
    """
    own = _own_features(doc, dictionary)
    if not own:
        return []
    keys = ["bigger", "all_bold", "upper", "bullet", "rule_below", "big_gap", "short", "family", "has_year", "small_caps"]
    if style or namer:
        # A linear-chain CRF only links a line to the one before it, and every title line has the
        # same label, so it forgets which title opened the section. "section_title" carries the
        # dictionary meaning of the title above (or "unknown") down to every line of the section.
        heads = style_heads(doc, own, dictionary)
        for f in own:
            f["style_head"], f["content"], f["section_content"], f["section_title"] = False, "none", "none", "none"
        for k, i in enumerate(heads):
            end = heads[k + 1] if k + 1 < len(heads) else len(own)
            own[i]["style_head"] = True
            family = dictionary.family(doc.lines[i].text)
            title = family.value if family else "unknown"
            if namer:
                content = namer.name([doc.lines[j].text for j in range(i + 1, end)])
                own[i]["content"] = content.value if content else "none"
            for j in range(i + 1, end):
                own[j]["section_title"] = title
                own[j]["section_content"] = own[i]["content"]
        keys += ["style_head"] + (["content"] if namer else [])
    feats = []
    for i, f in enumerate(own):
        g = dict(f)
        for offset in (-1, 1):
            j = i + offset
            if 0 <= j < len(own):
                for k in keys:
                    g[f"{offset:+d}:{k}"] = own[j][k]
            else:
                g[f"{offset:+d}:edge"] = True
        if robust:
            for k in EXACT_VALUES:
                g.pop(k, None)
        feats.append(g)
    return feats


def _own_features(doc: ExtractedDocument, dictionary: HeadingDictionary) -> list[dict]:
    """The clues of each line on its own."""
    lines = doc.lines
    if not lines:
        return []
    gaps = [l.gap_above for l in lines if l.gap_above is not None]
    median_gap = statistics.median(gaps) if gaps else 1.0
    left = min(l.x0 for l in lines)
    width = doc.page_width or 595.0
    own = []
    for i, l in enumerate(lines):
        text = l.text
        letters = [c for c in text if c.isalpha()]
        upper = sum(c.isupper() for c in letters) / len(letters) if letters else 0.0
        family = dictionary.family(text) if _short(text) else None
        centre = (l.x0 + l.x1) / 2
        own.append({
            "bias": 1.0,
            "size_ratio": l.size_ratio,
            "bigger": l.size_ratio >= 1.08,
            "smaller": l.size_ratio <= 0.95,
            "bold": l.bold,
            "all_bold": l.bold >= 0.9,
            "italic": l.italic >= 0.9,
            "small_caps": l.small_caps,
            "upper": upper >= 0.8 and len(letters) >= 3,
            "bullet": l.bullet,
            "rule_below": l.rule_below,
            "gap_ratio": min((l.gap_above if l.gap_above is not None else 3 * median_gap) / max(median_gap, 0.5), 10.0),
            "big_gap": l.gap_above is None or l.gap_above > 2.5 * median_gap,
            "indented": l.x0 - left > 8,
            "centred": abs(centre - width / 2) < 15 and l.x1 - l.x0 < 0.7 * width,
            "words": min(len(text.split()), 20) / 20,
            "short": _short(text),
            "one_word": len(text.split()) == 1,
            "has_year": bool(YEAR.search(text)),
            "has_email": bool(EMAIL.search(text)),
            "has_phone": bool(PHONE.search(text)),
            "has_url": bool(URL.search(text)),
            "segments": min(len(l.segments), 4),
            "ends_colon": text.rstrip().endswith(":"),
            "starts_lower": text[:1].islower(),
            "first_line": i == 0,
            "position": i / len(lines),
            "family": family.value if family else "none",
        })
    return own


# ---------------------------------------------------------------- segmenters

def _fill(headers: list[Label | None], n: int) -> list[str]:
    """Turn heading decisions into labels: CONTACT before the first heading, then each heading's section."""
    labels, current = [], Label.CONTACT
    for i in range(n):
        if headers[i] is not None:
            labels.append(Label.SECTION_HEADER.value)
            current = headers[i]
        else:
            labels.append(current.value)
    return labels


def sections(doc: ExtractedDocument, labels: list[str]) -> list[tuple[str, list[str]]]:
    """(section label, texts of its lines) for each heading of a labelled CV."""
    out = []
    for line, label in zip(doc.lines, labels):
        if label == Label.SECTION_HEADER.value:
            out.append([None, []])
        elif out:
            out[-1][0] = out[-1][0] or label
            out[-1][1].append(line.text)
    return [(lab, texts) for lab, texts in out if lab]


class SectionNamer:
    """Names a section from the words of its lines, when its title is unknown.

    Multinomial Naive Bayes on the words of the training CVs' sections: a section full of
    "institut", "diplome" and years is EDUCATION. Learned from training data only.
    """

    def fit(self, docs, labels) -> "SectionNamer":
        from sklearn.feature_extraction.text import CountVectorizer
        from sklearn.naive_bayes import MultinomialNB
        texts, ys = [], []
        for doc, seq in zip(docs, labels):
            for label, lines in sections(doc, seq):
                texts.append(" ".join(lines))
                ys.append(label)
        self.vectorizer = CountVectorizer(preprocessor=_fold, token_pattern=r"\b[a-z][a-z]+\b", min_df=2)
        self.model = MultinomialNB(alpha=0.5).fit(self.vectorizer.fit_transform(texts), ys)
        return self

    def name(self, lines: list[str]) -> Label | None:
        if not lines:
            return None
        return Label(self.model.predict(self.vectorizer.transform([" ".join(lines)]))[0])


class RuleSegmenter:
    """Baseline built from hand-written rules, in three versions to measure each idea:

    v1: a short line is a heading if its words are in the dictionary or if it looks like one
        (bigger, rule below, small caps, or bold capitals). Unknown words give OTHER.
    v2 (consistent=True): + all headings of one CV share one style. Sure headings (a dictionary
        word and a heading look) fix that style; other lines must match it and have a gap above.
    v3 (namer given): + a heading with unknown words is named from the content of its section.
    """

    def __init__(self, dictionary: HeadingDictionary = EMPTY_DICTIONARY, consistent: bool = False,
                 namer: SectionNamer | None = None):
        self.dictionary, self.consistent, self.namer = dictionary, consistent, namer
        self.name = "rules v3" if namer else "rules v2" if consistent else "rules v1"

    def predict(self, doc: ExtractedDocument) -> list[str]:
        lines, feats = doc.lines, _own_features(doc, self.dictionary)
        n = len(lines)
        if self.consistent:
            heads = style_heads(doc, feats, self.dictionary)
        else:
            heads = [i for i in range(1, n) if not lines[i].bullet and feats[i]["short"] and (
                self.dictionary.family(lines[i].text) or feats[i]["bigger"] or feats[i]["rule_below"]
                or feats[i]["small_caps"] or (feats[i]["all_bold"] and feats[i]["upper"]))]

        headers: list[Label | None] = [None] * n
        for k, i in enumerate(heads):
            label = self.dictionary.family(lines[i].text)
            if label is None and self.namer:
                end = heads[k + 1] if k + 1 < len(heads) else n
                label = self.namer.name([lines[j].text for j in range(i + 1, end)])
            headers[i] = label or Label.OTHER
        return _fill(headers, n)


def _flat(f: dict) -> dict:
    """Categorical values as one-hot keys, for models that need numbers."""
    return {(f"{k}={v}" if isinstance(v, str) else k): (1.0 if isinstance(v, str) else float(v)) for k, v in f.items()}


class LineClassifier:
    """Logistic regression on each line's features, neighbours included, but no label sequence."""

    name = "logistic regression"

    def __init__(self, dictionary: HeadingDictionary = EMPTY_DICTIONARY, c: float = 1.0):
        from sklearn.feature_extraction import DictVectorizer
        from sklearn.linear_model import LogisticRegression
        self.dictionary = dictionary
        self.vectorizer = DictVectorizer()
        self.model = LogisticRegression(C=c, max_iter=3000)

    def fit(self, docs, labels, weights=None):
        x = [_flat(f) for d in docs for f in line_features(d, self.dictionary)]
        y = [lab for seq in labels for lab in seq]
        w = None if weights is None else [wt for d, wt in zip(docs, weights) for _ in d.lines]
        self.model.fit(self.vectorizer.fit_transform(x), y, sample_weight=w)
        return self

    def predict(self, doc: ExtractedDocument) -> list[str]:
        if not doc.lines:
            return []
        return list(self.model.predict(self.vectorizer.transform([_flat(f) for f in line_features(doc, self.dictionary)])))


class CrfSegmenter:
    """Linear-chain CRF: learns which clues mark a heading and which label follows which.

    style, content and robust switch on the extra clues of line_features. With content, the
    section-content classifier used for the training CVs' features is trained on the other folds
    (cross-fitting): one trained on all of them would describe sections it has already seen, and
    the CRF would learn to trust it far more than it deserves on new CVs.
    """

    def __init__(self, dictionary: HeadingDictionary = EMPTY_DICTIONARY, c1: float = 0.1, c2: float = 0.1,
                 max_iterations: int = 200, style: bool = False, content: bool = False, robust: bool = False,
                 folds: int = 4):
        import sklearn_crfsuite
        self.dictionary = dictionary
        self.style, self.content, self.robust, self.folds = style, content, robust, folds
        self.namer: SectionNamer | None = None
        self.model = sklearn_crfsuite.CRF(algorithm="lbfgs", c1=c1, c2=c2, max_iterations=max_iterations,
                                          all_possible_transitions=True)

    @property
    def name(self) -> str:
        extras = [n for n, on in (("style", self.style), ("content", self.content), ("robust", self.robust)) if on]
        return "CRF" + (" + " + " + ".join(extras) if extras else "")

    def _features(self, doc, namer=None):
        return line_features(doc, self.dictionary, style=self.style, namer=namer, robust=self.robust)

    def _folds(self, n: int, groups: list[str] | None) -> list[int]:
        """Fold of each training CV. A small group (one template) is a fold of its own, so that its
        title wording is unknown when its features are built; a large group is split by pairs (the
        French and English CVs of a profile are listed one after the other)."""
        if groups is None:
            return [(i // 2) % self.folds for i in range(n)]
        size, fold, next_fold, out = Counter(groups), {}, 0, []
        for i, g in enumerate(groups):
            if size[g] > n / self.folds:
                out.append((i // 2) % self.folds)
            else:
                if g not in fold:
                    fold[g], next_fold = next_fold % self.folds, next_fold + 1
                out.append(fold[g])
        return out

    def fit(self, docs, labels, weights=None, groups: list[str] | None = None,
            headings: list[list[tuple[str, Label]]] | None = None):
        """groups: template of each CV; headings: its (title, Label) pairs. With both, the dictionary
        used for a CV's training features is learned without that CV's fold, so the CRF also sees
        titles it does not know, as it will on real CVs."""
        weights = weights or [1] * len(docs)
        crossfit_dictionary = self.style and headings is not None
        if self.content or crossfit_dictionary:
            fold = self._folds(len(docs), groups)
            dictionaries, namers = {}, {}
            for k in range(self.folds):
                keep = [f != k for f in fold]
                dictionaries[k] = (HeadingDictionary(h for hs, ok in zip(headings, keep) if ok for h in hs)
                                   if crossfit_dictionary else self.dictionary)
                namers[k] = (SectionNamer().fit([d for d, ok in zip(docs, keep) if ok],
                                                [s for s, ok in zip(labels, keep) if ok]) if self.content else None)
            feats = [line_features(d, dictionaries[f], style=self.style, namer=namers[f], robust=self.robust)
                     for d, f in zip(docs, fold)]
            self.namer = SectionNamer().fit(docs, labels) if self.content else None
        else:
            feats = [self._features(d) for d in docs]
        x, y = [], []
        for f, seq, w in zip(feats, labels, weights):
            for _ in range(int(w)):  # crfsuite has no sample weights: repeat a sequence to weight it
                x.append(f)
                y.append(seq)
        self.model.fit(x, y)
        return self

    def predict(self, doc: ExtractedDocument) -> list[str]:
        return volunteer_sections(doc, self.model.predict_single(self._features(doc, self.namer))) if doc.lines else []

    def predict_with_confidence(self, doc: ExtractedDocument) -> list[tuple[str, float]]:
        if not doc.lines:
            return []
        feats = self._features(doc, self.namer)
        labels = volunteer_sections(doc, self.model.predict_single(feats))
        marginals = self.model.predict_marginals_single(feats)
        return [(lab, round(m[lab], 3)) for lab, m in zip(labels, marginals)]

    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(pickle.dumps({
            "crf": self.model, "dictionary": self.dictionary.words, "namer": self.namer,
            "style": self.style, "content": self.content, "robust": self.robust,
        }))

    @classmethod
    def load(cls, path: str | Path) -> "CrfSegmenter":
        data = pickle.loads(Path(path).read_bytes())  # only load model files this project wrote
        seg = cls.__new__(cls)
        seg.model, seg.namer = data["crf"], data.get("namer")
        seg.dictionary = HeadingDictionary()
        seg.dictionary.words = data["dictionary"]
        seg.style, seg.content, seg.robust = data.get("style", False), data.get("content", False), data.get("robust", False)
        seg.folds = 4
        return seg


# ---------------------------------------------------------------- stage output

class LineLabel(BaseModel):
    line: int  # index in ExtractedDocument.lines
    label: Label
    confidence: float | None = None


class SegmentedDocument(BaseModel):
    source_sha256: str
    stage_version: str = STAGE_VERSION
    model: str
    labels: list[LineLabel]


def segment(doc: ExtractedDocument, segmenter: "CrfSegmenter") -> SegmentedDocument:
    pairs = segmenter.predict_with_confidence(doc)
    return SegmentedDocument(source_sha256=doc.source_sha256, model=segmenter.name,
                             labels=[LineLabel(line=i, label=lab, confidence=c) for i, (lab, c) in enumerate(pairs)])


# ---------------------------------------------------------------- metrics

def boundaries(labels: list[str]) -> set[int]:
    """Indices where a new section starts (the label changes)."""
    return {i for i in range(1, len(labels)) if labels[i] != labels[i - 1]}


def score(gold: list[list[str]], pred: list[list[str]]) -> dict:
    """Line accuracy, boundary precision/recall/F1 (spec 4.5) and F1 per label (None if the
    label appears neither in the gold labels nor in the predictions)."""
    n = sum(len(g) for g in gold)
    correct = sum(a == b for g, p in zip(gold, pred) for a, b in zip(g, p))
    tp = fp = fn = 0
    for g, p in zip(gold, pred):
        gb, pb = boundaries(g), boundaries(p)
        tp, fp, fn = tp + len(gb & pb), fp + len(pb - gb), fn + len(gb - pb)
    bp = tp / (tp + fp) if tp + fp else 0.0
    br = tp / (tp + fn) if tp + fn else 0.0
    per_label = {}
    for lab in Label:
        t = sum(a == b == lab.value for g, p in zip(gold, pred) for a, b in zip(g, p))
        pg = sum(b == lab.value for p in pred for b in p)
        gg = sum(a == lab.value for g in gold for a in g)
        if not pg and not gg:
            per_label[lab.value] = None
            continue
        prec, rec = (t / pg if pg else 0.0), (t / gg if gg else 0.0)
        per_label[lab.value] = round(2 * prec * rec / (prec + rec), 3) if prec + rec else 0.0
    return {
        "lines": n, "accuracy": round(correct / n, 4) if n else 0.0,
        "boundary_p": round(bp, 4), "boundary_r": round(br, 4),
        "boundary_f1": round(2 * bp * br / (bp + br), 4) if bp + br else 0.0,
        "f1_per_label": per_label,
    }
