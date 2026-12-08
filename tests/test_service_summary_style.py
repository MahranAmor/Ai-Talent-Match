"""A7 summaries in CV style: no pronoun subject, at the start or inside a sentence (engine.no_subject)."""
import pytest

from service.engine import no_subject


@pytest.mark.parametrize("before, after", [
    ("Il a migré des pipelines.", "A migré des pipelines."),
    ("Le candidat est data engineer depuis 2022.", "Data engineer depuis 2022."),
    ("She is a data analyst.", "A data analyst."),
    ("J'ai réalisé des prévisions.", "Réalisé des prévisions."),
    ("I built a pipeline.", "Built a pipeline."),
    ("Data Science Intern chez Medina, où il a réalisé des prévisions.", "Data Science Intern chez Medina ; a réalisé des prévisions."),
    ("Research project, where he fine-tuned a classifier.", "Research project ; fine-tuned a classifier."),
    ("Ingénieure depuis 2021, elle a défini l'architecture.", "Ingénieure depuis 2021 ; a défini l'architecture."),
    ("En tant que Data Science Intern chez Medina, j'ai réalisé des prévisions.", "Data Science Intern chez Medina ; a réalisé des prévisions."),
    ("Stagiaire chez X, j'ai migré 70 DAG.", "Stagiaire chez X ; a migré 70 DAG."),
])
def test_subject_removed(before, after):
    assert no_subject(before) == after


@pytest.mark.parametrize("text", [
    "Il y a une équipe.", "Il faut Python.", "Ilona Group ; a migré 70 DAG.", "Basée à Marseille, utilise Python.",
    "Data engineer chez Spreeline depuis 2025.",
])
def test_left_alone(text):
    assert no_subject(text) == text
