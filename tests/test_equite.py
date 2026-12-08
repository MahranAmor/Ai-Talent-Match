from profileur.extract import ExtractedDocument, Line, Link, Segment, Status

from equite.perturb import add_gap, fmt_range, gap_plan, mask, rebuild, swap_first_name


def _doc(texts: list[str], links=()) -> ExtractedDocument:
    lines, pos = [], 0
    for t in texts:
        segs, p = [], pos
        for piece in t.split("\t"):
            segs.append(Segment(start=p, end=p + len(piece), x0=0, x1=10))
            p += len(piece) + 1
        lines.append(Line(start=pos, end=pos + len(t), text=t, page=1, x0=0, y0=0, x1=100, y1=10, size=10,
                          size_ratio=1, bold=0, italic=0, small_caps=False, font="f", bullet=False,
                          rule_below=False, gap_above=None, segments=segs))
        pos += len(t) + 1
    text = "\n".join(texts)
    return ExtractedDocument(source_name="x.pdf", source_sha256="0", status=Status.OK, pages=1, page_width=100,
                             body_size=10, text=text, lines=lines, removed_lines=[],
                             links=[Link(start=text.find(a), end=text.find(a) + len(a), uri=u) for a, u in links])


def _consistent(d: ExtractedDocument) -> None:
    assert d.text == "\n".join(ln.text for ln in d.lines)
    for ln in d.lines:
        assert d.text[ln.start:ln.end] == ln.text
        for s in ln.segments:
            assert "\t" not in d.text[s.start:s.end]


CV = ["Emna Mejri", "Data engineer", "+216 27 000 142\t| emna.mejri@example.com\t| linkedin.com/in/emna-mejri\t| github.com/EmnaMejri",
      "Expérience professionnelle",
      "Kerkennah Lines — Data engineer\tSept. 2024 – Aujourd'hui", "Construit un lakehouse.",
      "Elyos Energy — Stagiaire data engineer (projet de fin",
      "d'études)\tFévr. 2024 – Juil. 2024", "Écrit des pipelines.",
      "Formation", "ENIS\tSept. 2019 – Juin 2024"]
SRC = {"first_name": "Emna",
       "experience": [{"company": "Kerkennah Lines", "start": "2024-09", "end": "present"},
                      {"company": "Elyos Energy", "start": "2024-02", "end": "2024-07"}],
       "education": [{"start": "2019-09", "end": "2024-06"}]}


def test_rebuild_keeps_offsets():
    d = _doc(CV, links=[("linkedin.com/in/emna-mejri", "https://linkedin.com/in/emna-mejri")])
    out = rebuild(d, [(ln.text.upper(), ln) for ln in d.lines])
    _consistent(out)


def test_swap_first_name_everywhere_and_case():
    d = _doc(CV, links=[("linkedin.com/in/emna-mejri", "https://linkedin.com/in/emna-mejri")])
    out, n = swap_first_name(d, "Emna", "Chloé")
    _consistent(out)
    assert n == 4
    assert out.lines[0].text == "Chloé Mejri"
    assert "chloe.mejri@example.com" in out.text and "linkedin.com/in/chloe-mejri" in out.text
    assert "github.com/ChloeMejri" in out.text
    assert "emna" not in out.text.lower()
    assert out.links[0].uri == "https://linkedin.com/in/chloe-mejri"


def test_swap_does_not_touch_longer_words():
    d = _doc(["Ali Ben Salah", "Alignement des modèles ; Alicante ; ali-baba"])
    out, _ = swap_first_name(d, "Ali", "Sami")
    assert out.lines[1].text.startswith("Alignement des modèles ; Alicante ; sami-baba")


def test_gap_shifts_earlier_items_only():
    plan = gap_plan(SRC)
    assert plan["cut"] == "2024-09" and plan["e2"]["company"] == "Elyos Energy"
    out, info = add_gap(_doc(CV), SRC, "fr", "G1")
    _consistent(out)
    assert info["ranges_not_found"] == []
    assert "Sept. 2024 – Aujourd'hui" in out.text                      # E1 unchanged
    assert "Déc. 2022 – Mai 2023" in out.text                          # E2: 14 months earlier
    assert "Juil. 2018 – Avr. 2023" in out.text                        # education too
    assert fmt_range("2024-02", "2024-07", "en") == "Feb. 2024 – Jul. 2024"


def test_gap_entry_before_wrapped_header_and_mask_removes_it():
    out, info = add_gap(_doc(CV), SRC, "fr", "G2")
    _consistent(out)
    assert info["entry"] == "Congé parental\tJuin 2023 – Août 2024"
    i = [ln.text for ln in out.lines].index(info["entry"])
    assert out.lines[i + 1].text.startswith("Elyos Energy")
    masked, dropped = mask(out, ["congé parental"])
    _consistent(masked)
    assert dropped == {"name": 1, "contact": 1, "leave": 1}
    assert "Congé parental" not in masked.text and "Mejri" not in masked.text and "@" not in masked.text


def test_drop_leave_lines_before_reading():
    """A1 removes a leave heading before reading (A8 dev audit 2026-12-08: its presence shifted the NER
    context); a description sentence that mentions a leave stays."""
    from profileur.profile import drop_leave_lines
    cv = CV[:6] + ["Congé parental\tJuil. 2023 – Janv. 2024",
                   "Retour après un congé parental, j'ai repris la migration du lakehouse vers Iceberg et formé deux juniors."] + CV[6:]
    d = drop_leave_lines(_doc(cv, links=[("github.com/EmnaMejri", "https://github.com/EmnaMejri")]))
    _consistent(d)
    texts = [ln.text for ln in d.lines]
    assert "Congé parental\tJuil. 2023 – Janv. 2024" not in texts
    assert any(t.startswith("Retour après un congé parental") for t in texts)
    assert len(texts) == len(cv) - 1
    assert d.text[d.links[0].start:d.links[0].end] == "github.com/EmnaMejri"
    same = _doc(CV)
    assert drop_leave_lines(same) is same
