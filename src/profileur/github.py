"""Stage 5, GitHub enrichment (spec 7.1): which languages the candidate really writes.

Public REST API, no login needed (60 requests per hour; a token in GITHUB_TOKEN raises that).
Only the candidate's own active repositories count: forks, repositories under a few kilobytes and
repositories not pushed for two years are left out ("80 repositories, 75 forks, says nothing").
Languages are weighted by bytes of code (/repos/{o}/{r}/languages), not by repository count.

This sends the GitHub user name written in the CV to api.github.com, so it only runs when asked
(Profiler(..., github=True) or scripts/profile_cv.py --github). Checking that the candidate made the
commits would cost one more request per repository; it is not done, and the README says so.
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime

from pydantic import BaseModel

API = "https://api.github.com"
MIN_KB = 5
ACTIVE_DAYS = 730
MAX_REPOS = 30  # the most recently pushed, to stay well under the hourly limit


class GithubSummary(BaseModel):
    login: str
    compte_cree: date | None
    depots_publics: int
    depots_retenus: int  # own, non-trivial, active
    langages: dict[str, float]  # share of code bytes, largest first
    recupere_le: date


def login_from_url(url: str) -> str | None:
    m = re.search(r"github\.com/([A-Za-z0-9-]+)", url)
    return m.group(1) if m and m.group(1).lower() not in {"orgs", "settings", "features"} else None


def fetch(login: str, reference: date, session=None, token: str | None = None) -> GithubSummary:
    if session is None:
        import requests
        session = requests.Session()
    token = token or os.environ.get("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})}

    def get(path: str, **params):
        r = session.get(f"{API}{path}", headers=headers, params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    user = get(f"/users/{login}")
    repos = get(f"/users/{login}/repos", per_page=100, sort="pushed")
    kept = []
    for repo in repos:
        pushed = (repo.get("pushed_at") or "")[:10]
        recent = pushed and (reference - date.fromisoformat(pushed)).days <= ACTIVE_DAYS
        if not repo.get("fork") and (repo.get("size") or 0) >= MIN_KB and recent:
            kept.append(repo)
    total: dict[str, int] = {}
    for repo in kept[:MAX_REPOS]:
        for lang, n in get(f"/repos/{repo['full_name']}/languages").items():
            total[lang] = total.get(lang, 0) + n
    all_bytes = sum(total.values()) or 1
    shares = {k: round(v / all_bytes, 3) for k, v in sorted(total.items(), key=lambda x: -x[1])}
    created = user.get("created_at")
    return GithubSummary(login=login, compte_cree=datetime.fromisoformat(created[:10]).date() if created else None,
                         depots_publics=user.get("public_repos", len(repos)), depots_retenus=len(kept),
                         langages=shares, recupere_le=reference)
