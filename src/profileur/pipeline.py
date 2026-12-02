"""Runs the five stages in order."""
from datetime import date
from pathlib import Path

from profileur.schema import CandidateProfile


def profile_cv(path: Path, date_reference: date) -> CandidateProfile:
    """Turn a CV file into a validated profile. The stages are built from step 2 onwards."""
    raise NotImplementedError
