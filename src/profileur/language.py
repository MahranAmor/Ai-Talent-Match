"""Guess whether a CV is written in French or English, from common function words."""
from __future__ import annotations

import re

_FR = set("""le la les des du un une et en est pour avec dans sur par au aux ce cette ces qui que mon ma mes
nous vous ont été sont plus entre chez lors depuis""".split())
_EN = set("""the and of to in for with on at by an is are was were my our from as this that these have has
which into over""".split())
_WORD = re.compile(r"[a-zà-ÿ]+")


def guess_language(text: str) -> str:
    """'fr' or 'en' (ties and texts without function words count as English)."""
    fr = en = 0
    for w in _WORD.findall(text.lower()):
        fr += w in _FR
        en += w in _EN
    return "fr" if fr > en else "en"
