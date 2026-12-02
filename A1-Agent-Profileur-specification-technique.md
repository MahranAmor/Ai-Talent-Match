# A1 — Agent Profileur : spécification technique

Nov 3, 2026 · @mahranamor

L'agent profileur transforme un CV non structuré en une fiche candidat normalisée et codée ESCO. C'est l'agent dont tout le reste dépend : une compétence mal extraite ici devient un mauvais score d'adéquation en A3 et une lettre hors sujet en A4. Ce document détaille les cinq étapes du pipeline, les modèles à chaque étape, et le protocole d'évaluation.

## 1. Contrat de l'agent

A1 est un agent déterministe à une passe : il ne dialogue pas, ne boucle pas, et rend toujours la même fiche pour le même CV. C'est volontaire — un extracteur non reproductible rend inexploitable toute l'évaluation en aval.

| Élément | Spécification |
| --- | --- |
| Entrée obligatoire | Un fichier CV : PDF natif, PDF scanné, DOCX |
| Entrées optionnelles | Pseudo GitHub, export LinkedIn de l'utilisateur |
| Sortie | Un objet `CandidateProfile` validé par Pydantic, codé ESCO |
| Latence cible | p95 sous 15 s pour un CV de 2 pages natif |
| Déterminisme | Même entrée → même sortie, empreinte SHA-256 du fichier journalisée |
| Échec acceptable | Champs manquants explicitement à `null`, jamais inventés |

### Ce que l'agent ne fait pas

- **Il ne juge pas le candidat.** Aucun score global, aucune note d'employabilité. Le scoring est le travail de A3, sur une offre donnée.
- **Il n'invente aucun champ.** Si la date de fin d'une expérience est absente du document, elle reste nulle. Un LLM qui comble un trou produit une fiche plausible et fausse, et cette erreur se propage jusqu'à la lettre de motivation.
- **Il ne reformule pas.** Le texte source est conservé tel quel dans les champs libres ; la reformulation est le travail de A4.

### La règle de traçabilité

Chaque valeur extraite porte l'intervalle de caractères d'où elle vient dans le texte normalisé. C'est la décision de conception la plus rentable de tout l'agent :

- elle rend le vérificateur de véracité du pilier 3 possible, puisqu'il peut remonter à la phrase source ;
- elle rend le débogage trivial : vous voyez immédiatement si l'erreur vient de l'extraction ou du modèle ;
- elle donne à l'interface de reprise humaine de quoi surligner le passage en question.

Un champ sans span est un champ suspect. Traitez l'absence de span comme un signal d'alerte, pas comme un détail d'implémentation.

## 2. Architecture du pipeline

```mermaid
flowchart TB
  IN["CV — PDF natif, PDF scanné ou DOCX"]
  E1["Étape 1 · Extraction du texte et de la mise en page<br/>PyMuPDF, python-docx, repli OCR PaddleOCR<br/>Sortie : blocs ordonnés avec police, taille, gras, boîte englobante"]
  E2["Étape 2 · Segmentation en rubriques<br/>CRF sur traits typographiques et lexicaux<br/>Sortie : chaque ligne étiquetée, expérience, formation, compétences"]
  E3["Étape 3 · Reconnaissance d'entités<br/>Cascade : regex, gazetteer Aho-Corasick, GLiNER puis DeBERTa<br/>Sortie : spans typés, compétence, entreprise, école, intitulé, date"]
  E4["Étape 4 · Normalisation et liaison ESCO<br/>BGE-M3 et BM25, reclassement cross-encodeur, seuil hors taxonomie<br/>Sortie : URI ESCO, code ISCO-08, périodes parsées, séniorité"]
  E5["Étape 5 · Enrichissement et niveau de compétence<br/>API GitHub, export LinkedIn, règles d'évidence<br/>Sortie : trois paliers justifiés par un extrait du document"]
  OUT["CandidateProfile — JSON tracé, validé Pydantic"]
  IN --> E1 --> E2 --> E3 --> E4 --> E5 --> OUT
```

*Cinq étapes séparées, chacune évaluable isolément. Une erreur d'étape 1 ne se rattrape jamais en étape 4.*

La décision structurante est la séparation stricte des cinq étapes. La tentation, en début de projet, est de tout confier à un seul appel LLM : « voici le texte du CV, rends-moi un JSON ». Cela fonctionne sur cinq CV et s'effondre sur le sixième, sans que vous puissiez dire pourquoi.

Avec cinq étapes séparées, chaque erreur a une adresse. Un intitulé de poste manquant est soit une ligne mal segmentée (étape 2), soit un span non détecté (étape 3), soit un échec de liaison (étape 4) — et vous le savez en regardant la sortie intermédiaire, pas en relançant le LLM avec un prompt différent.

### Les erreurs se propagent vers le bas, jamais vers le haut

| Si l'étape qui échoue est… | Alors tout ce qui suit est faux | Coût de la correction |
| --- | --- | --- |
| 1 — ordre de lecture | Oui, totalement : le texte est incohérent | Élevé, à traiter en priorité |
| 2 — segmentation | Partiellement : une compétence classée en formation | Moyen, rattrapable par règles |
| 3 — entités | Localement : un champ manquant | Faible, le span reste visible |
| 4 — liaison ESCO | Le matching, pas le texte | Faible, repli sur le libellé brut |
| 5 — enrichissement | Rien d'essentiel | Négligeable, l'étape est optionnelle |

Ce tableau dicte l'ordre d'implémentation du chapitre 10 : vous passez un tiers du temps total sur l'étape 1, et c'est normal.

### Stockage des sorties intermédiaires

Chaque étape écrit son résultat dans un fichier JSON nommé par l'empreinte du CV et le numéro d'étape. Deux bénéfices immédiats : vous rejouez l'étape 4 sans refaire l'OCR, et vous diffez deux versions du pipeline sur le même corpus en quelques secondes.

## 3. Étape 1 — Extraction du texte et de la mise en page

**Le problème à comprendre avant d'écrire une ligne de code : un PDF n'a pas d'ordre de lecture.** Il contient des glyphes positionnés à des coordonnées, dessinés dans l'ordre où le générateur les a produits. Sur un CV en deux colonnes, une extraction naïve rend des lignes entrelacées du type « Python Expérience professionnelle SQL Développeur chez… », et tout le pipeline en aval travaille sur du bruit.

### 3.1 Ce qu'il faut récupérer, et pas seulement le texte

PyMuPDF expose bien plus que des chaînes. `page.get_text("dict")` rend une hiérarchie blocs → lignes → spans, chaque span portant :

| Attribut | Usage en aval |
| --- | --- |
| `bbox` | Détection de colonnes, ordre de lecture, indentation |
| `size` | Signal numéro un pour repérer un titre de rubrique |
| `flags` | Gras et italique, décodés par masque de bits |
| `font` | Changement de police = changement de niveau hiérarchique |
| `color` | Les titres sont souvent colorés dans les CV modernes |

Ces attributs sont la matière première de l'étape 2. Un pipeline qui ne garde que le texte brut se prive du signal le plus discriminant et doit tout rattraper au lexique, ce qui échoue dès qu'un CV écrit « Parcours » au lieu de « Expérience professionnelle ».

### 3.2 Détection de colonnes

La méthode qui marche et qui s'explique en soutenance : **projection des boîtes sur l'axe horizontal**.

1. Collecter les `bbox` de tous les blocs de texte de la page.
2. Construire un histogramme de couverture : pour chaque abscisse, compter les blocs qui la recouvrent.
3. Chercher une vallée — une plage d'abscisses de largeur supérieure à 5 % de la page où la couverture est nulle.
4. Valider : les deux côtés doivent contenir chacun au moins 20 % des blocs. Sinon c'est une marge, pas une colonne.
5. Trier les blocs par `(indice_colonne, y, x)`.

Cette validation par la règle des 20 % évite le faux positif classique : un CV mono-colonne avec une date alignée à droite crée une vallée qui n'est pas une colonne.

### 3.3 Nettoyages indispensables

| Problème | Détection | Traitement |
| --- | --- | --- |
| En-têtes et pieds de page | Bloc dans les 5 % haut ou bas, répété sur plusieurs pages | Suppression |
| Mots césurés en fin de ligne | Tiret final suivi d'une minuscule | `flags=TEXT_DEHYPHENATE` de PyMuPDF |
| Puces et icônes | Caractères de la zone d'usage privé Unicode | Suppression, mais garder le fait qu'il y avait une puce |
| Ligatures et encodage cassé | Taux de caractères non imprimables anormal | Normalisation NFKC, puis alerte si le taux reste élevé |
| CV scanné | Moins de 100 caractères extraits par page | Bascule OCR |

### 3.4 Comparatif des outils

| Outil | Mise en page | Vitesse | Attributs typographiques | Verdict |
| --- | --- | --- | --- | --- |
| pdfplumber | Tables bien détectées | Lent | Partiels | Secours sur CV en tableau |
| pdfminer.six | Analyse de mise en page intégrée | Lent | Partiels | Comparateur académique |
| Docling | Modèle de mise en page appris, sortie Markdown | Moyen, GPU conseillé | Perdus à la conversion | Si beaucoup de CV scannés |
| **python-docx** | Styles nommés directement lisibles | Très rapide | Les styles valent mieux que la police | **Retenu pour DOCX** |
| LLM vision | Robuste aux maquettes exotiques | Très lent | Aucun | Dernier recours, hallucine les dates |
| **PyMuPDF** | Coordonnées brutes, colonnes à coder | Très rapide | Complets | **Base retenue** |

Le cas DOCX est beaucoup plus simple que le PDF et mérite un chemin de code distinct : `python-docx` rend des paragraphes avec un nom de style, et ce nom vaut souvent littéralement `Heading 1`. Ne convertissez pas les DOCX en PDF pour « unifier le pipeline » : vous détruiriez une information déjà structurée.

### 3.5 Le repli OCR

Déclenché par le compteur de caractères, jamais par défaut : l'OCR est cent fois plus lent et introduit ses propres erreurs.

| Moteur | Qualité sur CV | Mise en page | Coût |
| --- | --- | --- | --- |
| Tesseract `--psm 1` | Correcte en français avec `fra` | Faible | CPU, gratuit |
| **PaddleOCR** | Bonne, détection d'orientation incluse | Module `structure` utile | CPU acceptable, GPU rapide |
| docTR | Bonne, pur Python | Moyenne | GPU conseillé |

**Marquez toujours dans la fiche que le CV est passé par OCR.** Les taux d'erreur en aval ne sont pas comparables entre CV natifs et CV scannés, et vous aurez besoin de cette colonne pour expliquer vos résultats d'évaluation.

### 3.6 Sortie de l'étape

Un document normalisé : une chaîne de texte unique en ordre de lecture, accompagnée d'une liste de blocs portant chacun son intervalle de caractères dans cette chaîne, sa boîte, sa taille de police relative à la médiane du document, et ses drapeaux de style. C'est cette chaîne unique qui sert de référence à tous les spans du reste du pipeline.

## 4. Étape 2 — Segmentation en rubriques

La tâche : attribuer à chaque ligne du document une étiquette de rubrique. C'est un **étiquetage de séquence**, pas une classification ligne à ligne indépendante — la distinction est le point technique du chapitre.

### 4.1 Le jeu d'étiquettes

| Étiquette | Contenu typique |
| --- | --- |
| `CONTACT` | Nom, courriel, téléphone, ville, liens |
| `SUMMARY` | Accroche, « à propos », objectif professionnel |
| `EXPERIENCE` | Postes occupés, missions, stages |
| `EDUCATION` | Diplômes, établissements |
| `SKILLS` | Listes de technologies, outils, savoir-faire |
| `PROJECT` | Projets personnels, académiques, open source |
| `LANGUAGE` | Langues et niveaux |
| `OTHER` | Centres d'intérêt, bénévolat, références |
| `SECTION_HEADER` | La ligne de titre elle-même |

Neuf étiquettes suffisent. Résistez à la tentation d'en ajouter : `CERTIFICATION` et `PUBLICATION` apparaissent dans moins de 10 % des CV, et un étiquette rare est un étiquette mal apprise.

### 4.2 Les traits par ligne

| Famille | Traits | Pourquoi il discrimine |
| --- | --- | --- |
| Typographique | Rapport taille / médiane du document, gras, italique, majuscules intégrales | Un titre de rubrique est presque toujours plus grand ou gras |
| Spatial | Espace vertical au-dessus et en dessous, indentation relative à la colonne | Un titre est précédé d'un blanc plus grand que l'interligne |
| Longueur | Nombre de caractères, nombre de mots | Un titre fait 1 à 3 mots ; une mission fait une phrase |
| Motifs | Commence par une puce, contient une plage de dates, contient un courriel | Une ligne à puce n'est jamais un titre |
| Lexical | Similarité avec un gazetteer de titres de rubriques FR et EN | Rattrape les titres écrits en petit |
| Contextuel | Étiquette de la ligne précédente | Le signal le plus fort du jeu |

Le dernier trait est celui qui change tout, et il explique le choix de modèle.

### 4.3 Pourquoi un CRF plutôt qu'un classifieur

Une régression logistique qui classe chaque ligne indépendamment ignore une structure évidente du document : **après un titre « Expérience professionnelle », toutes les lignes sont des expériences jusqu'au titre suivant.** Un champ aléatoire conditionnel modélise exactement cette dépendance, via les probabilités de transition entre étiquettes voisines.

En pratique, le CRF corrige de lui-même les lignes ambiguës — une ligne « Python, SQL, Docker » située dans une expérience reste `EXPERIENCE`, alors qu'un classifieur indépendant la verrait comme `SKILLS`.

| Modèle | Données requises | Exactitude attendue | Coût | Verdict |
| --- | --- | --- | --- | --- |
| Règles + gazetteer | aucune | 0,70–0,80 | nul | Ligne de base à battre |
| Régression logistique | 40 CV | 0,85–0,90 | négligeable | Comparateur |
| **CRF (`sklearn-crfsuite`)** | 60 CV | **0,92–0,95** | quelques secondes | **Retenu** |
| BiLSTM-CRF | 300 CV | 0,93–0,96 | 20 min GPU | Données insuffisantes |
| LayoutLMv3 ou LiLT | 500 CV ou pré-entraîné | 0,95–0,97 | GPU, lourd | Comparateur du mémoire |

**LayoutLMv3 mérite une mention dans l'état de l'art, pas dans le code.** C'est un modèle multimodal qui encode conjointement le texte, la position et l'image de la page, et il domine les classements sur FUNSD et DocBank. Mais il demande un corpus annoté que vous n'avez pas, et sur 60 CV il sera battu par un CRF bien traité. Le dire explicitement en soutenance — « j'ai choisi le CRF parce que mon volume de données ne justifie pas un modèle multimodal, et voici la comparaison » — vaut mieux que d'utiliser LayoutLM sans le maîtriser.

### 4.4 Protocole d'annotation

60 CV, annotés dans Label Studio avec une consigne écrite **avant** la première annotation. La consigne tranche les cas limites à l'avance : une ligne de compétences à l'intérieur d'une expérience reste `EXPERIENCE` ; un intitulé de poste en gras n'est pas un `SECTION_HEADER` ; une ligne vide n'est pas annotée.

Répartition : 40 CV d'entraînement, 10 de développement, 10 de test fermé. Le jeu de test est isolé dans un dossier séparé et n'est ouvert qu'une fois, à la fin.

### 4.5 Métriques

Exactitude au niveau ligne, et surtout **F1 de frontière** : la proportion de transitions de rubrique détectées au bon endroit. La seconde compte plus que la première, parce qu'une frontière décalée d'une ligne déplace une expérience entière dans la mauvaise rubrique, alors qu'elle ne coûte qu'une ligne à l'exactitude.

## 5. Étape 3 — Reconnaissance d'entités

L'erreur de débutant consiste à traiter toutes les entités avec le même outil. Un courriel se reconnaît par une expression régulière avec un taux proche de la perfection ; lui faire traverser un modèle coûte du temps et introduit des erreurs. La bonne architecture est une **cascade par coût croissant**.

```mermaid
flowchart TB
  IN["Texte segmenté par rubrique"]
  N1["Niveau 1 · Déterministe<br/>Regex validées : courriel, téléphone, URL, dates, code postal<br/>Bibliothèques phonenumbers et dateparser, aucun modèle<br/>Part visée 25 % · F1 cible 0,99"]
  N2["Niveau 2 · Gazetteer<br/>Aho-Corasick sur ~40 000 libellés ESCO, préférés et alternatifs<br/>Technologies, outils, diplômes, établissements connus<br/>Part visée 40 % · F1 cible 0,85"]
  N3["Niveau 3 · Modèle appris<br/>GLiNER zéro-shot au départ, DeBERTa-v3 affiné ensuite<br/>Intitulés, employeurs, compétences noyées dans la prose<br/>Part visée 35 % · F1 attendu 0,65 à 0,88"]
  OUT["Spans typés et dédoublonnés"]
  IN --> N1
  N1 -->|"ce qui reste"| N2
  N2 -->|"ce qui reste"| N3
  N3 --> OUT
```

*Chaque entité au niveau le moins cher qui sait la traiter. Un courriel ne passe jamais par un modèle appris.*

### 5.1 Les types à extraire, et par quel niveau

| Type | Niveau | Méthode | Difficulté réelle |
| --- | --- | --- | --- |
| Courriel | 1 | Regex + validation de domaine | Triviale |
| Téléphone | 1 | `phonenumbers`, parsing avec région `FR` | Triviale une fois la bibliothèque trouvée |
| URL, LinkedIn, GitHub | 1 | Regex + normalisation du pseudo | Triviale |
| Dates et périodes | 1 | `dateparser` + motifs maison | **Piégeuse** : formats très variés |
| Technologies | 2 | Gazetteer ESCO + liste tech | Facile sur l'explicite |
| Établissements | 2 | Gazetteer d'écoles et universités | Facile pour les connus |
| Nom du candidat | 2 et 3 | Heuristique de position + vérification | **Piégeuse** : voir 5.5 |
| Intitulé de poste | 3 | Modèle appris | Difficile, très variable |
| Employeur | 3 | Modèle appris | Difficile hors grandes entreprises |
| Compétence en prose | 3 | Modèle appris | **La plus difficile** |
| Séniorité | 2 | Petit lexique dédié | Facile, à isoler du titre |

### 5.2 Niveau 1 — le déterministe

N'écrivez pas vos propres regex de téléphone ni de date. `phonenumbers` est le portage Python de la bibliothèque de Google et connaît les plans de numérotation de tous les pays ; `dateparser` couvre des dizaines de langues et de formats.

Le vrai travail est sur les **plages de dates**, qui n'ont pas de bibliothèque dédiée. Motifs à couvrir en français :

- `03/2019 – 05/2021`, `2019-2021`, `Mars 2019 – Mai 2021`
- `Depuis janvier 2021`, `2021 – aujourd'hui`, `2021 – présent`, ` 2021 –  ` suivi de rien
- `Sept. 2020 – Juin 2021` avec abréviations françaises
- Durées sans dates : `3 ans`, `6 mois`

Sortie normalisée : `(debut, fin, en_cours)`. Les dates partielles restent partielles — un `2019` sans mois devient `2019-01` avec un drapeau `precision="annee"`, jamais une date inventée au jour près.

### 5.3 Niveau 2 — le gazetteer

Un dictionnaire de \~40 000 chaînes construit depuis ESCO : pour chaque concept, son libellé préféré et tous ses libellés alternatifs, dans les deux langues.

**Utilisez un automate d'Aho-Corasick**, via `pyahocorasick`. Il trouve toutes les occurrences de 40 000 motifs en une seule passe sur le texte, en temps linéaire. Une boucle `for terme in gazetteer: if terme in texte` sur le même volume prend des secondes par CV au lieu de millisecondes.

Trois précautions qui évitent la majorité des faux positifs :

1. **Normaliser avant de matcher** : minuscules, suppression des accents, espaces unifiés — mais conserver la correspondance vers les positions du texte d'origine, sinon vos spans sont décalés.
2. **Exiger des frontières de mot.** Sans cela, `R` (le langage) matche dans chaque mot contenant un r, et `Go` matche dans « Google ».
3. **Liste noire d'ambiguïtés.** Les termes courts et polysémiques — `R`, `Go`, `C`, `SAS`, `Rust` — ne sont acceptés que dans une rubrique `SKILLS` ou entourés d'autres technologies.

### 5.4 Niveau 3 — le modèle appris

| Modèle | Entraînement | F1 attendu sur CV | Coût | Quand l'utiliser |
| --- | --- | --- | --- | --- |
| spaCy `fr_core_news_lg` | aucun | 0,70 sur PER, faible sur ORG | nul | Comparateur seulement |
| **GLiNER** | zéro-shot | 0,65–0,80 selon le type | faible | **Semaine 1, immédiat** |
| **DeBERTa-v3-base affiné** | 500–1 000 phrases | 0,80–0,88 | 1 h GPU | **Une fois annoté** |
| JobBERT (`jjzha/jobbert_skill_extraction`) | pré-entraîné sur offres | 0,75–0,85 sur compétences | nul | Excellent point de départ |
| LLM few-shot contraint | 5–10 exemples | 0,70–0,80, frontières floues | élevé | Cas difficiles seulement |

**GLiNER est le bon choix de démarrage** : vous lui passez les étiquettes en langage naturel — `["compétence technique", "intitulé de poste", "entreprise", "établissement de formation"]` — et il extrait sans aucun entraînement. Le dépôt propose plusieurs variantes : `gliner-community/gliner_small-v2.5` comme modèle par défaut, et `knowledgator/gliner-bi-base-v2.0`, une version bi-encodeur conçue pour les très grands ensembles d'étiquettes. L'API tient en deux lignes : `GLiNER.from_pretrained(...)` puis `model.predict_entities(texte, labels, threshold=0.5)`.

Une remarque importante : ne passez pas les 13 939 concepts ESCO comme étiquettes à GLiNER. Vous lui demandez des **types** d'entités, pas des concepts. Le rattachement aux 13 939 concepts est le travail de l'étape 4.

JobBERT mérite un essai immédiat : il est pré-entraîné sur des offres d'emploi, donc déjà adapté au domaine, et il vient de l'équipe qui a publié SkillSpan. Comparer GLiNER zéro-shot, JobBERT tel quel et DeBERTa affiné sur votre jeu de test est une ablation complète en soi.

### 5.5 Le cas du nom du candidat

Il paraît trivial et il ne l'est pas. L'heuristique « le texte le plus grand en haut de la première page » échoue quand le CV commence par « DÉVELOPPEUR FULL-STACK » en gros et le nom en dessous. La règle robuste combine trois signaux :

1. Position dans les 20 % supérieurs de la première page.
2. Deux à quatre tokens, chacun commençant par une majuscule, sans chiffre.
3. **Ne correspond à aucun intitulé de poste connu** — c'est ce test négatif qui fait la différence.

En cas d'échec, laissez le champ nul et remontez le cas à l'humain. Un nom inventé dans une lettre de motivation est l'erreur la plus visible et la plus coûteuse du système entier.

### 5.6 Fusion des trois niveaux

Les niveaux produisent des spans qui se chevauchent. Règles de résolution, appliquées dans cet ordre :

1. **Priorité au niveau le plus bas** à chevauchement égal : une date trouvée par regex l'emporte sur une date trouvée par GLiNER.
2. **Span le plus long** entre deux candidats de même niveau : « machine learning » l'emporte sur « learning ».
3. **Score le plus élevé** si les deux premières règles ne tranchent pas.
4. Les chevauchements partiels non résolus sont **journalisés**, pas silencieusement écartés : ils alimentent votre liste de cas difficiles.

### 5.7 Évaluation

Utilisez `nervaluate`, qui implémente le schéma d'évaluation SemEval : il distingue les correspondances **strictes** (frontières et type exacts), **exactes** (frontières bonnes, type faux), **partielles** (chevauchement) et **de type** (type bon, frontières approximatives).

Cette distinction compte beaucoup ici. Un modèle qui extrait « développement d'applications web » là où la référence dit « applications web » n'est pas faux de la même manière qu'un modèle qui n'a rien trouvé. Rapportez les deux chiffres — strict et partiel — et commentez l'écart : un écart large signale un problème de consigne d'annotation, pas un problème de modèle.

## 6. Étape 4 — Normalisation et liaison ESCO

Un span « développement d'applications web » n'a de valeur que s'il devient le même identifiant que « web development » trouvé dans une offre anglophone. C'est la tâche de **liaison d'entités** : rattacher une mention en contexte à un concept d'une taxonomie.

La difficulté vient du nombre de candidats. Avec 13 939 concepts, une comparaison exhaustive par cross-encodeur coûterait des minutes par mention. L'architecture standard du domaine est donc en deux temps : **rappel puis précision**.

### 6.1 Construction de l'index

Tous les concepts ESCO ne s'indexent pas de la même façon. La décision qui fait le plus de différence sur le rappel :

**Indexez chaque libellé alternatif comme un point séparé, pas seulement le libellé préféré.** Le concept « utiliser des techniques d'apprentissage automatique » porte une dizaine de libellés alternatifs ; un CV emploiera presque toujours l'un d'eux plutôt que la forme canonique. Un index à un point par concept rate ces cas, un index multi-vecteurs les attrape.

| Champ indexé | Contenu | Rôle |
| --- | --- | --- |
| Vecteur dense | Libellé + « : » + description, encodé par BGE-M3 | Capte la proximité sémantique |
| Vecteur creux | Même texte, poids lexicaux BGE-M3 | Rattrape les sigles et les noms propres |
| Charge utile | URI du concept, type, groupe, langue, est\_préféré | Filtrage et remontée à l'URI |

### 6.2 Le rappel

Recherche hybride sur l'index, fusion des deux listes par **RRF** (fusion de rang réciproque), top-50 conservé.

La mention seule ne suffit pas comme requête : « modèles » est ambigu, « développement de modèles prédictifs pour la prévision de la demande » ne l'est pas. **Encodez la mention avec sa phrase d'origine**, pas isolée. L'écart de rappel entre les deux approches est typiquement de 10 à 15 points.

Cible : rappel@50 supérieur à 0,90. C'est le plafond de tout ce qui suit — un concept absent du top-50 ne pourra jamais être choisi par le reclassement.

### 6.3 Le reclassement et le seuil hors taxonomie

| Approche | Précision | Coût | Verdict |
| --- | --- | --- | --- |
| Cosinus brut du rappel | Faible : confond les concepts voisins | nul | Ligne de base |
| **Cross-encodeur `bge-reranker-v2-m3`** | Bonne | \~50 ms pour 50 paires | **Retenu** |
| LLM sur les 10 meilleurs | Très bonne sur les cas tordus | \~2 s | Sur les mentions où le reranker hésite |

**Le point que la plupart des projets ratent : l'option « aucune correspondance ».** ESCO ne couvre pas tout — un framework sorti l'an dernier, un outil interne, une compétence de niche n'y figurent pas. Forcer chaque mention dans la taxonomie produit des rattachements absurdes qui empoisonnent le scoring d'adéquation.

La parade : calibrer un seuil sur le jeu de développement. Sous le seuil, la mention est conservée telle quelle avec `esco_uri = null` et un drapeau `hors_taxonomie = true`. Rapportez le **F1 de détection NIL** comme une métrique à part entière, distincte de l'exactitude de liaison.

### 6.4 Normalisation des intitulés de poste

Même mécanique, mais sur le pilier professions d'ESCO, aligné sur **ISCO-08**. Le code à quatre chiffres devient votre mesure de proximité métier : deux postes partageant les trois premiers chiffres sont du même sous-groupe professionnel.

**Extrayez la séniorité avant de matcher.** Un lexique d'une vingtaine de termes — junior, confirmé, senior, lead, principal, stagiaire, alternant, chef de, responsable de — retire le qualificatif de l'intitulé avant la liaison, et le stocke dans un champ distinct. Sans cette séparation, « Senior Data Scientist » et « Data Scientist » tombent sur des concepts différents, ce qui est faux : c'est le même métier à un niveau différent.

### 6.5 Calcul de l'expérience

Une fois les périodes parsées, l'ancienneté totale n'est pas la somme des durées : les stages, missions parallèles et cumuls se chevauchent. **Calculez l'union des intervalles**, puis sa durée.

Trois règles à fixer explicitement, parce qu'elles changent le résultat et qu'un jury peut les questionner :

- Les stages comptent-ils dans l'ancienneté professionnelle ? Par défaut non, mais dans un champ séparé.
- Une expérience en cours se calcule jusqu'à la date du jour, journalisée avec la fiche.
- Une période sans date de fin ni mention « en cours » est traitée comme une durée inconnue, pas comme une expérience en cours.

### 6.6 Métriques

| Métrique | Définition | Cible |
| --- | --- | --- |
| Rappel@50 | Le bon concept figure dans les 50 candidats | ≥ 0,90 |
| Exactitude@1 | Le concept choisi est le bon | ≥ 0,70 |
| Exactitude@5 | Le bon concept est dans les 5 premiers | ≥ 0,90 |
| F1 de détection NIL | Les mentions hors taxonomie sont reconnues comme telles | ≥ 0,70 |
| Exactitude ISCO à 3 chiffres | Le sous-groupe professionnel est correct | ≥ 0,80 |

Annotez 150 mentions à la main pour ce jeu de test, en incluant volontairement une dizaine de cas hors taxonomie. Sans ces cas négatifs, vous ne pouvez pas calibrer le seuil, et votre système rattachera tout.

## 7. Étape 5 — Enrichissement et niveau de compétence

### 7.1 GitHub

L'API REST de GitHub est publique, documentée et sans authentification jusqu'à 60 requêtes par heure — largement suffisant avec un jeton personnel.

| Point d'entrée | Donnée récupérée | Signal exploitable |
| --- | --- | --- |
| `/users/{login}` | Date de création, nombre de dépôts | Ancienneté de la pratique |
| `/users/{login}/repos` | Liste, `fork`, `stargazers_count`, `pushed_at` | Activité réelle |
| `/repos/{o}/{r}/languages` | Octets par langage | **Pondération des langages maîtrisés** |

Le dernier point est le plus utile : GitHub rend le nombre d'octets de code par langage, ce qui donne une pondération bien plus honnête qu'un simple décompte de dépôts.

**Filtrez avant d'agréger**, sinon le signal est du bruit : écartez les forks, les dépôts sans commit de l'utilisateur, ceux de moins de quelques kilo-octets, et les dépôts de cours clonés. Un profil de 80 dépôts dont 75 sont des forks ne dit rien.

### 7.2 LinkedIn — la réponse honnête

Il n'existe pas d'API publique permettant de lire un profil LinkedIn tiers, et le scraping viole les conditions d'utilisation. Deux voies légitimes, et aucune autre :

1. **L'export de données personnelles.** LinkedIn permet à chaque utilisateur de télécharger son archive en CSV. Le candidat la dépose dans votre interface : vous obtenez ses postes, formations et compétences déjà structurés, avec son consentement explicite.
2. **Le copier-coller assisté.** Un champ texte libre où le candidat colle la section qu'il souhaite, traitée par le même pipeline que le CV.

Écrivez cette limite dans le mémoire plutôt que de la contourner. Un jury qui voit « scraping LinkedIn » dans une architecture pose immédiatement la question juridique, et la réponse « je savais, et voici ce que j'ai fait à la place » est la seule qui tienne.

### 7.3 Le niveau de compétence estimé

C'est l'endroit où les projets de recrutement mentent le plus. Un LLM à qui l'on demande « note cette compétence de 1 à 10 » rend un chiffre, toujours, et ce chiffre n'est adossé à rien.

La méthode défendable : **trois paliers, chacun défini par un type d'évidence textuelle**, et chaque attribution accompagnée de l'extrait qui la justifie.

| Palier | Condition d'attribution | Extrait justificatif |
| --- | --- | --- |
| **Démontré** | La compétence apparaît dans une expérience datée, ou dans un diplôme, ou avec un impact chiffré | La phrase de l'expérience |
| **Pratiqué** | Elle apparaît dans un projet personnel ou académique, ou dans un dépôt GitHub actif | La ligne du projet |
| **Déclaré** | Elle n'apparaît que dans une liste de compétences | La ligne de la liste |

Trois conséquences pratiques :

- Le palier est **dérivable par règles**, puisqu'il dépend de la rubrique d'où vient le span — information que l'étape 2 a déjà produite. Aucun modèle n'est nécessaire.
- Il est **auditable** : le recruteur voit pourquoi une compétence est classée « démontré », et peut contester.
- Il est **honnête** : vous ne prétendez pas mesurer un niveau de maîtrise, vous mesurez la force de la preuve dans le document. La nuance se défend très bien en soutenance.

Une compétence déclarée dans la liste **et** présente dans une expérience datée prend le palier le plus fort, et conserve les deux extraits. La durée cumulée des expériences où elle apparaît est stockée à part : c'est un trait utile pour le scoring de A3, mais ce n'est pas un niveau.

## 8. Schéma de sortie

Le schéma est défini une seule fois en Pydantic et partagé entre la validation de l'API, la contrainte de génération des agents en aval et les tests. Un schéma dupliqué dérive en trois semaines.

```python
from datetime import date
from enum import Enum
from pydantic import BaseModel, Field

class Span(BaseModel):
    start: int                      # offset dans le texte normalise
    end: int
    text: str                       # extrait verbatim, jamais reformule

class Palier(str, Enum):
    DEMONTRE = "demontre"
    PRATIQUE = "pratique"
    DECLARE = "declare"

class Skill(BaseModel):
    libelle_brut: str               # tel qu'ecrit dans le CV
    esco_uri: str | None            # None si hors taxonomie
    esco_libelle: str | None
    score_liaison: float | None     # confiance du reranker
    hors_taxonomie: bool = False
    palier: Palier
    mois_experience: int | None     # union des periodes, pas la somme
    span: Span
    justification: Span             # l'extrait qui fonde le palier

class Experience(BaseModel):
    intitule_brut: str
    intitule_normalise: str | None
    code_isco: str | None           # 4 chiffres
    seniorite: str | None           # extraite separement de l'intitule
    employeur: str | None
    debut: date | None
    fin: date | None
    en_cours: bool = False
    precision_date: str             # "jour" | "mois" | "annee" | "inconnue"
    description: str | None         # texte source, non reformule
    span: Span

class CandidateProfile(BaseModel):
    nom: str | None                 # None plutot qu'invente
    courriel: str | None
    telephone: str | None
    ville: str | None
    liens: dict[str, str] = Field(default_factory=dict)
    resume: str | None
    experiences: list[Experience] = Field(default_factory=list)
    formations: list[Experience] = Field(default_factory=list)
    competences: list[Skill] = Field(default_factory=list)
    langues: list[dict] = Field(default_factory=list)
    mois_experience_total: int | None
    # tracabilite
    source_sha256: str
    texte_normalise: str
    passe_par_ocr: bool
    version_pipeline: str
    extrait_le: date
```

### 8.1 Les cinq décisions de conception à défendre

| Décision | Pourquoi |
| --- | --- |
| `texte_normalise` conservé dans la fiche | Sans lui, les offsets des spans ne pointent vers rien |
| `libelle_brut` **et** `esco_libelle` | Permet de montrer au candidat ce qui a été interprété, et de revenir en arrière |
| `precision_date` explicite | Distingue « mars 2019 » de « 2019 » sans inventer un jour |
| `justification` obligatoire sur chaque compétence | Rend le palier auditable, nourrit l'interface de reprise humaine |
| `version_pipeline` | Deux fiches extraites par deux versions ne sont pas comparables ; sans ce champ vous ne le verrez pas |

### 8.2 Validation de sortie

Trois invariants vérifiés par des tests, à chaque extraction :

1. **Tout span pointe dans le texte** : `texte_normalise[span.start:span.end] == span.text`. Un échec signale un décalage d'offsets, le bogue silencieux le plus fréquent du pipeline.
2. **Aucune date de fin antérieure à sa date de début**, et aucune date future hors expérience en cours.
3. **Toute compétence a une justification non vide**, et cette justification est elle-même un span valide.

Ces trois tests prennent une heure à écrire et vous feront gagner plusieurs jours de débogage.

## 9. Évaluation de l'agent

### 9.1 Métriques par étape

Chaque étape s'évalue seule, sur sa propre référence. C'est la raison d'être du découpage : une métrique globale ne vous dit pas quoi corriger.

| Étape | Métrique | Ligne de base | Cible | Jeu |
| --- | --- | --- | --- | --- |
| 1 — Extraction | Part des CV dont l'ordre de lecture est correct | extraction naïve | ≥ 0,95 | 30 CV |
| 2 — Segmentation | Exactitude ligne + F1 de frontière | règles + gazetteer | ≥ 0,92 et ≥ 0,85 | 10 CV de test |
| 3 — Entités | F1 strict et partiel par type | regex seules | ≥ 0,85 sur compétences | 30 CV |
| 4 — Liaison | Exactitude@1, @5, F1 NIL | similarité de chaînes | 0,70 / 0,90 / 0,70 | 150 mentions |
| 5 — Enrichissement | Part des profils GitHub correctement rattachés | — | ≥ 0,90 | 20 profils |
| Bout en bout | Part des fiches exploitables sans reprise | — | ≥ 0,70 | 30 CV |

La dernière ligne est celle que le jury retiendra. Définissez « exploitable » avant de mesurer : nom, au moins une expérience datée, au moins cinq compétences liées, aucun champ faux. Une définition écrite après coup est une définition arrangée.

### 9.2 Composition du jeu de test

30 CV, choisis pour couvrir la difficulté réelle plutôt que pour flatter le système :

| Catégorie | Nombre | Pourquoi |
| --- | --- | --- |
| Mono-colonne, PDF natif, FR | 8 | Le cas facile, votre plancher |
| Deux colonnes, PDF natif | 8 | Le cas qui casse l'étape 1 |
| DOCX | 4 | Chemin de code distinct |
| Scanné ou photographié | 4 | Chemin OCR |
| Anglais ou bilingue | 3 | Robustesse multilingue |
| Atypique : designer, reconversion, trou | 3 | Les cas où les heuristiques tombent |

### 9.3 Outillage

| Besoin | Outil |
| --- | --- |
| Annotation de spans et de lignes | Label Studio |
| Évaluation NER par span | `nervaluate` |
| Accord inter-annotateur | `scikit-learn` pour le kappa, F1 croisé pour les spans |
| Suivi des expériences | MLflow |
| Tests de régression | `pytest` sur les trois invariants du chapitre 8 |

### 9.4 La règle du jeu de test fermé

Les 10 CV de test ne sont ouverts qu'une fois, à la fin. Tant que vous itérez, vous travaillez sur le jeu de développement. C'est contraignant et c'est exactement ce qui distingue un résultat d'une impression.

Si vous regardez le jeu de test pour comprendre une erreur, il est brûlé : notez-le dans le mémoire et constituez-en un nouveau. L'avouer coûte moins cher qu'un jury qui le découvre en lisant vos chiffres.

## 10. Pièges classiques et plan d'implémentation

### 10.1 Les dix pièges

| Piège | Symptôme | Parade |
| --- | --- | --- |
| CV deux colonnes non détecté | Tout le texte est entrelacé, rien ne marche | Détection par projection, testée dès le jour 1 |
| Offsets décalés après normalisation | Les spans pointent à côté | Garder une table de correspondance, tester l'invariant |
| « Références disponibles sur demande » | Devient une expérience ou une compétence | Liste noire de phrases de cliché |
| Compétences dans une barre latérale avec icônes | Perdues ou collées au texte principal | Traiter la colonne étroite comme une rubrique à part |
| Expérience à cheval sur deux pages | Coupée en deux expériences | Fusionner si la seconde n'a ni intitulé ni date |
| Termes courts polysémiques | « Go » matche dans « Google » | Frontières de mot + liste noire contextuelle |
| Intitulé pris pour le nom | Le candidat s'appelle « Développeur Full-Stack » | Test négatif contre le gazetteer d'intitulés |
| Dates américaines et françaises mélangées | `03/04/2021` interprété à l'envers | Forcer la locale FR, et détecter l'anglais au niveau du document |
| Surapprentissage sur vos 60 CV | Excellent en développement, mauvais ailleurs | Jeu de test fermé, CV de sources variées |
| Données personnelles en clair dans les journaux | Non-conformité RGPD | Masquer courriel et téléphone dans toute sortie de journal |

Le deuxième mérite une insistance particulière. Dès que vous normalisez le texte — accents, espaces, ligatures — les positions changent. Si vous ne gardez pas la correspondance entre les deux systèmes de coordonnées, tous vos spans deviennent silencieusement faux : rien ne plante, et toutes vos justifications pointent à côté. C'est le bogue le plus coûteux du pipeline parce qu'il est invisible.

### 10.2 Plan d'implémentation

L'agent A1 occupe les semaines 0,5 à 3 du planning, soit environ 7 jours-homme.

| Jour | Tâche | Livrable vérifiable |
| --- | --- | --- |
| 1 | Extraction PyMuPDF, attributs typographiques, chemin DOCX | Texte + blocs sur 10 CV |
| 2 | Détection de colonnes, ordre de lecture, nettoyages | Ordre correct sur les 8 CV deux colonnes |
| 3 | Repli OCR, collecte et annotation des 60 CV démarrée | Pipeline d'étape 1 complet |
| 4 | Traits de ligne, CRF, évaluation étape 2 | Exactitude ligne mesurée |
| 5 | Niveau 1 et niveau 2 de la cascade, gazetteer ESCO | F1 sur contacts et dates |
| 6 | GLiNER branché, fusion des spans, évaluation étape 3 | F1 par type, première mesure |
| 7 | Index ESCO, rappel et reclassement, seuil NIL | Exactitude@1 et @5 mesurées |
| — | Enrichissement GitHub et paliers de compétence | En parallèle, peu coûteux |

**L'annotation des 60 CV démarre le jour 3, pas le jour 6.** C'est le chemin critique de l'agent : sans annotations, ni le CRF ni le DeBERTa affiné ne peuvent exister, et aucune évaluation n'est possible. Si vous êtes deux, l'un annote pendant que l'autre code.

### 10.3 Le repli si le temps manque

Dans l'ordre : abandonnez le DeBERTa affiné et restez sur GLiNER zéro-shot ; abandonnez l'enrichissement GitHub ; abandonnez le repli OCR en restreignant le corpus aux PDF natifs, et dites-le.

Ne sacrifiez jamais la détection de colonnes ni l'invariant de span. La première conditionne tout le reste ; le second est ce qui rend votre pipeline défendable.
