# Kit de test de l'agent A1 (profileur de CV)

Ce dossier contient un modèle de fichier pour chaque partie des données d'A1 : entraînement, développement et test. Toutes les valeurs sont fictives (« Candidat Exemple », `exemple@example.com`) : remplacez-les par les vôtres.

Le dossier `data/` n'est **pas** dans git. Les CV sont des données personnelles et les modèles pèsent plusieurs Go. Les fichiers ci-dessous se copient donc dans `data/` et `splits/` de votre clone.

## 0. Préparer la machine

1. Installez le projet : voir la section *Run* du README principal (`pip install -e ".[dev,ner,link,offres,ui]"`).
2. Récupérez les modèles entraînés (CRF, NER `ner_mdeberta`, encodeur `e5_esco`, fichiers ESCO) :
   - sur le PC qui les a : `python scripts/pack_runtime.py D:\pack` ;
   - sur votre PC : dézippez chaque partie à la racine du clone, puis lancez `python scripts/fetch_public_models.py`.

Sans ces modèles, A1 ne peut ni profiler ni être évalué.

## 1. Essai rapide : profiler un CV

```powershell
.venv\Scripts\python scripts\profile_cv.py mon_cv.pdf --date 2026-12-01
```

Le profil est écrit dans `data/profiles_out/mon_cv.json` et un résumé s'affiche. Aucune étiquette n'est nécessaire pour cet essai, mais il ne donne aucun score.

## 2. Les trois jeux de données

| Jeu | À quoi il sert | Ce qu'il contient | Règle |
|---|---|---|---|
| **train** | entraîner le CRF (étape 2) et le NER (étape 3) | des CV **synthétiques** générés à partir de profils JSON ([`train/profil_synthetique_P999.json`](train/profil_synthetique_P999.json)), chacun rendu en PDF français et anglais | jamais utilisé pour mesurer |
| **dev** | régler les seuils, comparer les méthodes, corriger les erreurs | des CV synthétiques dev et quelques **vrais CV** étiquetés ([`dev/`](dev/)) | on peut le regarder autant qu'on veut, donc son score est optimiste |
| **test** | la mesure finale | des **vrais CV jamais vus**, étiquetés **avant** de lancer le modèle ([`test/`](test/)) | ouvert **une seule fois** ; le résultat est rapporté même s'il est mauvais |

On répartit **par personne**, jamais par fichier. Deux CV de la même personne (version FR et version EN par exemple) vont dans le même jeu ; sinon le test contiendrait des informations déjà vues.

## 3. Tester A1 sur vos propres CV (la vraie évaluation)

1. Copiez vos CV dans `data/incoming/` et renommez-les `cv_real_101.pdf`, `cv_real_102.pdf`, etc.
2. Remplissez [`sources.csv`](sources.csv) → `data/incoming/sources.csv` : une ligne par fichier, un identifiant par **personne** (`R101`…).
3. Remplissez [`splits_real.json`](splits_real.json) → `splits/real.json` : chaque personne en `dev` ou en `test`.
4. **Avant** de lancer A1, écrivez les réponses à la main en lisant chaque CV :
   - dev : `data/incoming/labels/headings.json`, `entities.json`, `profiles.json` (modèles dans [`dev/`](dev/)) ;
   - test : les mêmes fichiers dans `data/incoming/labels/test/` (modèles dans [`test/`](test/)).
5. Lancez l'évaluation :

```powershell
.venv\Scripts\python scripts\eval_final.py --group dev                  # autant de fois que nécessaire
.venv\Scripts\python scripts\eval_final.py --group test --open-test     # UNE fois : écrit test/OPENED.json et refuse ensuite
```

Le rapport est écrit dans `reports/final_dev.md` ou `reports/final_test.md`, et les erreurs CV par CV dans `data/incoming/labels/<groupe>_errors.md`. Ce dernier fichier cite les CV : ne le commitez pas.

## 4. Comment écrire chaque fichier de réponses

### `headings.json` : étape 2, les sections
Pour chaque CV, la liste des **vrais titres de section**, dans l'ordre de lecture : `[texte exact du titre, section qu'il ouvre]`.
- Sections possibles : `SUMMARY`, `EXPERIENCE`, `EDUCATION`, `PROJECT`, `SKILLS`, `LANGUAGE`, `OTHER` (certifications, prix, bénévolat, centres d'intérêt).
- Tout ce qui précède le premier titre est `CONTACT`. Chaque ligne prend la section du titre au-dessus d'elle.
- Le texte doit être **exactement** celui de la ligne du PDF (mêmes majuscules, mêmes accents).

### `entities.json` : étape 3, les entités
Pour chaque CV, les chaînes exactes de 4 types :
- `JOB_TITLE`, `ORGANIZATION` : dans les sections Expérience ou Autre ;
- `SCHOOL`, `DEGREE` : dans la section Formation.

Chaque occurrence du mot entier compte. Les organisations citées dans les projets ne sont pas annotées.

### `profiles.json` : étape 5, le profil complet
- `name`, `email`, `phone`, `city`, `github` : `null` si le CV ne les donne pas. `city` seulement si le bloc de contact l'indique.
- `experiences` : emploi et stages **seulement** (pas le bénévolat ni les clubs) :
  - `title` : l'intitulé tel qu'il est écrit ; `employer` ;
  - `start`, `end` : au format `"YYYY-MM"`, `"YYYY"` ou `"present"`, comme le CV les donne ;
  - `internship` : `true` ou `false` ;
  - `isco` : la liste des codes ISCO-08 à 4 chiffres acceptés (voir `docs/annotation-stage4.md`) ; `[]` pour un intitulé du type « Stage d'été ».
- `formations` : `degree`, `school`, `start`, `end`.
- `languages` : `language`, `level` tels qu'ils sont écrits.

Un profil compte comme **utilisable sans correction** quand le nom est juste, qu'au moins une expérience est trouvée avec ses mois de début et de fin exacts, qu'au moins 5 compétences sont reliées à ESCO, et qu'aucun champ répondu n'est faux, manquant ou en trop.

## 5. Ré-entraîner (optionnel, avancé)

- Les CV synthétiques viennent de profils JSON comme [`train/profil_synthetique_P999.json`](train/profil_synthetique_P999.json), rendus en PDF par les gabarits LaTeX `data/templates/cv_{fr,en}.tex.j2`.
- La répartition est figée dans `splits/synthetic.json` ([modèle](splits_synthetic.json)), produite par `scripts/make_split.py`.
- Le générateur (`data/scripts/`) et les 100 profils sont dans `data/`, hors git : demandez une copie.
- Ensuite :
  - `scripts/train_stage2.py` entraîne le CRF ;
  - `scripts/train_ner.py` entraîne le NER (ou `scripts/kaggle_train_ner.py` sur GPU Kaggle) ;
  - `scripts/kaggle_train_e5_esco.py` entraîne l'encodeur ESCO.
