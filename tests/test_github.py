"""GitHub enrichment with a fake HTTP session: no network in tests."""
from datetime import date

from profileur.entities import SkillDictionary
from profileur.github import fetch, login_from_url
from profileur.profile import Profiler
from profileur.schema import Palier, check_invariants
from tests.test_entities import doc_of
from tests.test_profile import FixedLabels

REPLIES = {
    "/users/amine": {"created_at": "2021-03-04T10:00:00Z", "public_repos": 4},
    "/users/amine/repos": [
        {"full_name": "amine/rag", "fork": False, "size": 900, "pushed_at": "2026-10-01T00:00:00Z"},
        {"full_name": "amine/linux", "fork": True, "size": 90000, "pushed_at": "2026-10-01T00:00:00Z"},  # a fork
        {"full_name": "amine/empty", "fork": False, "size": 1, "pushed_at": "2026-10-01T00:00:00Z"},  # too small
        {"full_name": "amine/old", "fork": False, "size": 500, "pushed_at": "2020-01-01T00:00:00Z"},  # inactive
    ],
    "/repos/amine/rag/languages": {"Python": 90000, "Rust": 3000, "Dockerfile": 7000},
}


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeSession:
    def __init__(self):
        self.calls = []

    def get(self, url, headers=None, params=None, timeout=None):
        path = url.replace("https://api.github.com", "")
        self.calls.append(path)
        return FakeResponse(REPLIES[path])


def test_only_own_active_non_trivial_repositories_count():
    s = fetch("amine", date(2026, 12, 1), session=FakeSession())
    assert s.depots_retenus == 1 and s.compte_cree == date(2021, 3, 4)
    assert s.langages == {"Python": 0.9, "Dockerfile": 0.07, "Rust": 0.03}


def test_login_from_url():
    assert login_from_url("https://github.com/dev-user01") == "dev-user01"
    assert login_from_url("linkedin.com/in/x") is None


def test_a_declared_language_used_on_github_becomes_practised():
    lines = ["Amine", "github.com/amine", "Skills", "Python, Rust"]
    doc = doc_of(lines)
    skills = SkillDictionary()
    for t in ("Python", "Rust"):
        skills.add(t, "tech")
    session = FakeSession()
    profiler = Profiler(FixedLabels(["CONTACT", "CONTACT", "SECTION_HEADER", "SKILLS"]), skills,
                        github=True, github_session=session)
    p = profiler.profile_document(doc, date(2026, 12, 1))
    tiers = {s.libelle_brut: s for s in p.competences}
    assert tiers["Python"].palier is Palier.PRATIQUE  # 90% of the code
    assert tiers["Python"].justifications[0].text == "github.com/amine"
    assert tiers["Rust"].palier is Palier.DECLARE  # 3%: below 5%
    assert p.github.login == "amine" and check_invariants(p) == []


def test_github_is_off_by_default():
    doc = doc_of(["Amine", "github.com/amine"])
    session = FakeSession()
    p = Profiler(FixedLabels(["CONTACT", "CONTACT"]), None, github_session=session).profile_document(doc, date(2026, 12, 1))
    assert p.github is None and session.calls == []
