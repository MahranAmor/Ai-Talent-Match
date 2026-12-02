"""Build the annotation sheet for job titles -> ESCO occupations (ISCO-08), spec 6.4 and 6.6.

Titles come from development data only: the roles of the synthetic dev profiles (T00 dev, varied
T05-T06, French and English) and the experience titles the pipeline finds in the real dev CVs.
Each title is shown as the linker will see it (profileur.profile.occupation_query: no seniority or
internship words), with candidate occupations in alphabetical order and without scores: the 10
best dense candidates and up to 5 occupations with a label containing every word of the title.
Each title also keeps the skills of its entry (synthetic: the Stack line and bold bullet terms of
that experience; real: the skills found inside the entry) and of its whole CV, for the skill-based
reranking (the profile uses the whole CV: an entry alone has 1.5 ESCO skills on average).
Writes data/esco/eval/title_pool.json and title_sheet.md.
"""
import json
import re
from datetime import date

from autolabel import DATA, ROOT, load, real_files
from build_skills import BOLD, profile_skills
from profileur.entities import _key
from profileur.link_esco import DEFAULT_MODEL, EscoLinker
from profileur.profile import Profiler, occupation_query

OUT = DATA / "esco" / "eval"


def title_key(title: str) -> str:
    """Titles are kept once per query; a title whose query is empty ("Stage d'été") stands for itself."""
    q = occupation_query(title)
    return _key(q) if q else "title:" + _key(title)


def main() -> None:
    titles, skills_of, cv_skills_of = {}, {}, {}
    profiles = [DATA / "data" / "profiles" / f"{pid}.json" for pid in load(ROOT / "splits" / "synthetic.json")["dev"]]
    profiles += [DATA / "varied" / "data" / "profiles_varied" / f"{pid}.json" for pid in load(ROOT / "splits" / "varied.json")["dev"]]
    for path in profiles:
        profile = load(path)
        for x in profile["experience"]:
            for lang in ("en", "fr"):
                key = title_key(x["role"][lang])
                titles.setdefault(key, (x["role"][lang], lang, "synthetic dev"))
                cv_skills_of.setdefault(key, profile_skills(profile, lang))
                # the entry's skills: its Stack line and bold terms of its bullets
                skills_of.setdefault(key, list(dict.fromkeys((x.get("stack") or []) +
                                                             [t for b in x["bullets"] for t in BOLD.findall(b[lang])])))
    profiler = Profiler.load(DATA / "models", None)  # no ESCO: only the extracted titles are needed here
    for pdf in real_files("dev"):
        from profileur.extract import extract
        p = profiler.profile_document(extract(pdf), date(2026, 12, 1))
        for e in p.experiences:
            key = title_key(e.intitule.valeur)
            titles.setdefault(key, (e.intitule.valeur, "?", f"real dev {pdf.name}"))
            cv_skills_of.setdefault(key, [s.libelle_brut for s in p.competences])
            skills_of.setdefault(key, [s.libelle_brut for s in p.competences
                                       if any(e.span.start <= sp.start < e.span.end for sp in s.spans)])

    linker = EscoLinker(DATA / "esco" / "esco_occupations.jsonl", DATA / "models", DEFAULT_MODEL)
    rows = [json.loads(l) for l in (DATA / "esco" / "esco_occupations.jsonl").read_text(encoding="utf-8").splitlines()]
    code = {r["uri"]: r.get("code") for r in rows}
    items = sorted(titles.values(), key=lambda t: (t[2], t[0].lower()))
    queries = [occupation_query(t[0]) for t in items]
    dense = linker.candidates(queries, k=10)
    lines = ["# Job titles -> ESCO occupations: annotation sheet", "",
             "Guideline: docs/annotation-stage4.md (job titles). Candidates in alphabetical order, without scores.", ""]
    pool = []
    for n, ((title, lang, source), q, cands) in enumerate(zip(items, queries, dense), 1):
        words = [w for w in re.findall(r"\w+", _key(q)) if len(w) > 2]
        lexical = []
        for form, owner in zip(linker.forms, linker.owner):
            if words and all(re.search(rf"\b{re.escape(w)}\b", _key(form)) for w in words) and int(owner) not in lexical:
                lexical.append(int(owner))
                if len(lexical) == 5:
                    break
        ids = sorted(set([j for j, _ in cands] + lexical), key=lambda j: linker.concepts[j][1].lower())
        tid = f"J{n:03d}"
        pool.append({"id": tid, "title": title, "query": q, "lang": lang, "source": source,
                     "skills": skills_of.get(title_key(title), []), "cv_skills": cv_skills_of.get(title_key(title), [])})
        lines.append(f"## {tid} `{title}` -> query `{q}` ({lang}, {source})")
        lines += [f"- {linker.concepts[j][1]} | {code[linker.concepts[j][0]]} | {linker.concepts[j][0].rsplit('/', 1)[-1]}"
                  for j in ids] + [""]
    (OUT / "title_pool.json").write_text(json.dumps(pool, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "title_sheet.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(pool)} titles")


if __name__ == "__main__":
    main()
