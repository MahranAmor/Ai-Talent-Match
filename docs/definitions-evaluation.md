# Agent A1: evaluation definitions

Written before any measurement, so results cannot reshape them.

## Scope
Single-column, text-based CVs in PDF or DOCX, in French or English. Two-column and scanned CVs are detected and rejected.

## Usable profile ("fiche exploitable")
All of these must hold:
- the candidate name is present and correct;
- at least one dated experience;
- at least five skills linked to ESCO;
- no false field.

Target: at least 70% of the 30 closed test CVs.

## Skill extraction F1
TO CONFIRM. Proposal: the target of F1 >= 0.85 applies to `nervaluate` partial matching. Strict F1 is always reported next to it.

## Data split
80 CVs: 40 train, 10 dev, 30 closed test. The test folder is opened once, at the end.
