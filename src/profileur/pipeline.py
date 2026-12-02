"""Runs the five stages in order: the public entry point of agent A1.

    from profileur.pipeline import profile_cv
    profile = profile_cv("cv.pdf")             # or a .docx; date_reference defaults to today

The stages live in extract (1), segment (2), entities and ner (3), link_esco (4) and profile (5);
profile.Profiler assembles them. See README.md for the command line.
"""
from profileur.profile import PIPELINE_VERSION, ProfileError, Profiler, profile_cv

__all__ = ["profile_cv", "Profiler", "ProfileError", "PIPELINE_VERSION"]
