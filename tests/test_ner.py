"""Stage 3 level 3 tests that need no model: windows of whole lines and BIO tag alignment."""
from profileur.ner import TAGS, token_tags, windows
from tests.test_entities import doc_of


def test_windows_cover_whole_lines_in_order():
    doc = doc_of([" ".join(["word"] * 50)] * 5)  # 250 words: windows of at most about 120
    w = windows(doc)
    assert [doc.text[a:b].count("\n") + 1 for a, b in w] == [2, 2, 1]
    assert w[0][0] == 0 and w[-1][1] == len(doc.text)


def test_token_tags_mark_span_starts_and_skip_special_tokens():
    text = "Built with LangGraph and Python"
    # (start, end) per token as a sentencepiece tokenizer gives them: leading space included
    offsets = [(0, 0), (0, 5), (5, 10), (10, 15), (15, 20), (20, 24), (24, 31), (0, 0)]
    spans = [(11, 20, "SKILL"), (25, 31, "SKILL")]
    tags = [TAGS[t] if t != -100 else None for t in token_tags(offsets, text, spans)]
    assert tags == [None, "O", "O", "B-SKILL", "I-SKILL", "O", "B-SKILL", None]


class FakeModel:
    """Stands in for the trained model: returns fixed level 3 entities."""

    def __init__(self, entities):
        self.entities = entities

    def predict(self, doc):
        return self.entities


def test_cascade_priorities_and_section_rule():
    from profileur.entities import Entity, EntityType, SkillDictionary, extract_entities
    doc = doc_of(["Amina Ben Salah", "Data Engineer", "Data Engineer at Acme, Python and Dagster",
                  "amina@acme.com"])
    labels = ["CONTACT", "CONTACT", "EXPERIENCE", "CONTACT"]
    text = doc.text

    def ent(typ, s):
        start = text.index(s, text.index(s) if typ != "JOB_TITLE" or s != "Data Engineer" else 0)
        return Entity(type=EntityType(typ), start=start, end=start + len(s), text=s, level=3, method="fake")

    line2 = text.index("Data Engineer at")
    headline = ent("JOB_TITLE", "Data Engineer")                       # in the CONTACT block
    title = Entity(type=EntityType.JOB_TITLE, start=line2, end=line2 + 13, text="Data Engineer", level=3, method="fake")
    python = ent("SKILL", "Python")                                     # also found by the dictionary
    dagster = ent("SKILL", "Dagster")                                   # only the model knows it
    email_part = Entity(type=EntityType.SKILL, start=text.index("acme.com"), end=text.index("acme.com") + 4,
                        text="acme", level=3, method="fake")             # inside the email
    d = SkillDictionary()
    d.add("Python", "tech")
    found = extract_entities(doc, labels, d, FakeModel([headline, title, python, dagster, email_part])).entities
    got = {(e.type.value, e.text, e.level) for e in found if e.type.value in ("JOB_TITLE", "SKILL")}
    assert got == {("JOB_TITLE", "Data Engineer", 3), ("SKILL", "Python", 2), ("SKILL", "Dagster", 3)}
    assert [e.start for e in found if e.type.value == "JOB_TITLE"] == [line2]  # not the headline


def test_augmented_spans_match_their_text():
    import json
    import random
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from ner_augment import augment
    root = Path(__file__).resolve().parents[1]
    profiles = sorted((root / "data" / "data" / "profiles").glob("*.json"))[:20]
    if not profiles:
        return  # generator data not present on this machine
    for path in profiles:
        p = json.loads(path.read_text(encoding="utf-8"))
        for lang in ("fr", "en"):
            d = augment(p, lang, random.Random(1))
            assert d.text == "\n".join(l.text for l in d.lines)
            for a, b, t in d.spans:
                piece = d.text[a:b]
                assert piece and piece == piece.strip() and "\n" not in piece, (t, piece)
            roles = {s[2] for s in d.spans}
            assert {"JOB_TITLE", "ORGANIZATION", "SCHOOL", "DEGREE", "SKILL"} <= roles


def test_invented_project_and_event_names_stay_unlabelled():
    import json
    import random
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from ner_augment import NAME_B, augment, label_skills
    root = Path(__file__).resolve().parents[1]
    profiles = sorted((root / "data" / "data" / "profiles").glob("*.json"))[:20]
    if not profiles:
        return
    seen = 0
    for path in profiles:
        p = json.loads(path.read_text(encoding="utf-8"))
        for lang in ("fr", "en"):
            d = augment(p, lang, random.Random(3), negatives=True)
            label_skills(d, p, lang)
            assert d.text == "\n".join(l.text for l in d.lines)
            for line in d.lines:
                if any(w in line.text for w in ("IEEE ", "Projet : ", "Project: ", "Keywords: ", "Mots-clés : ")):
                    seen += 1
                    for b in NAME_B:  # an invented name is never inside a labelled span
                        i = line.text.find(b)
                        if i >= 0:
                            assert not any(a <= line.start + i < e for a, e, _ in d.spans), line.text
    assert seen > 0
