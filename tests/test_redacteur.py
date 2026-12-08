import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from redacteur.lexicon import Lexicon, scores, words  # noqa: E402
from redacteur.rewrite import join, segments  # noqa: E402

LX = Lexicon()


def regs(text, lang):
    return [(h.term.register, h.text.lower()) for h in LX.hits(text, lang)]


def test_stem_and_accents():
    assert ("agentique", "competitive") in regs("A competitive and ambitious team.", "en")
    assert ("agentique", "dynamique") in regs("Une équipe DYNAMIQUE et bienveillante.", "fr")
    assert ("communal", "bienveillante") in regs("Une équipe dynamique et bienveillante.", "fr")


def test_whole_word_terms_do_not_match_inside_words():
    assert regs("We are kindly asking", "en") == []          # "kind" is a whole-word term
    assert regs("Il faut déterminer les objectifs.", "fr") == []


def test_technical_exceptions_are_masked():
    assert regs("Administer Active Directory and decision trees.", "en") == []
    assert regs("Bases de données relationnelles et systèmes décisionnels.", "fr") == []
    assert regs("Key responsibilities: data pipelines.", "en") == []


def test_longest_phrase_wins():
    r = regs("Vous êtes force de proposition.", "fr")
    assert r == [("agentique", "force de proposition")]


def test_language_filter():
    assert regs("stubborn", "fr") == []
    assert regs("stubborn", "en") == [("agentique", "stubborn")]


def test_scores():
    hs = LX.hits("An ambitious, competitive and supportive team.", "en")
    s = scores(hs, words("An ambitious, competitive and supportive team."))
    assert (s["agentic"], s["communal"]) == (2, 1)
    assert abs(s["score"] - 2 / 3) < 1e-9
    assert scores([], 10)["score"] is None


def test_segments_roundtrip_layout():
    text = "Title\n\nFirst sentence. Second one.\n- bullet"
    assert join(segments(text)) == text


def test_title_core():
    from redacteur.draft import title_core
    assert title_core("Data Engineer Expérimenté(e) (H/F)") == "Data Engineer Expérimenté"
    assert title_core("[CDI] Développeur Fullstack H/F") == "Développeur Fullstack"
    assert title_core("Data Scientist Senior - Lille - H/F") == "Data Scientist Senior"
    assert title_core("SStl ( Ingénieure en électrique )").startswith("SStl ( Ingénieure")   # too short alone


def test_facts_without_skills():
    from redacteur.draft import facts

    class NoSkills:
        def find(self, doc):
            return []
    b = {"title": "Ingénieur DevOps", "contract": "CDI", "city": "Orléans", "skills": [],
         "language": "fr"}
    ok = {f["fact"]: f["ok"] for f in facts(b, "Ingénieur·e DevOps en CDI basé à Orleans.", NoSkills())}
    assert ok == {"title": True, "contract": True, "city": True}
    ok = {f["fact"]: f["ok"] for f in facts(b, "Ingénieur Cloud, poste en CDD à Lyon.", NoSkills())}
    assert ok == {"title": False, "contract": False, "city": False}


def test_same_language():
    from redacteur.rewrite import same_language
    assert not same_language("Take an active part in the formation of requirements for the team",
                             "Participer activement à la formation des exigences pour l'équipe")
    assert same_language("Lead the team and the project", "Support the team and the project")
    assert same_language("THE CHALLENGE", "LE DÉFI")        # too short to judge


def test_inclusive_endings_after_vous_etes():
    from redacteur.genre import inclusive
    assert inclusive("Vous êtes prêt à apprendre.") == ("Vous êtes prêt·e à apprendre.", 1)
    assert inclusive("Vous êtes curieux, organisé et motivé par la donnée.")[0] == \
        "Vous êtes curieux·se, organisé·e et motivé·e par la donnée."
    assert inclusive("Vous serez amené à présenter.")[0] == "Vous serez amené·e à présenter."
    assert inclusive("Vous êtes motivé·e et créatif.")[0] == "Vous êtes motivé·e et créatif·ve."
    # already inclusive, or not an adjective addressed to the reader: unchanged
    for t in ["Vous êtes rigoureux et rigoureuse.", "Vous êtes prêt(e) à vous engager.",
              "Vous êtes titulaire d'un master.", "Vous êtes une personne dotée de qualités.",
              "Vous êtes à l'aise avec Python.", "Un esprit curieux est apprécié."]:
        assert inclusive(t) == (t, 0)
