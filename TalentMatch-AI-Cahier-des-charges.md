# TalentMatch AI — Cahier des charges

Oct 19, 2026 · @mahranamor

TalentMatch AI est un copilote de recrutement bidirectionnel : il construit les candidatures côté candidat et instruit les décisions côté recruteur. Le système repose sur quatre piliers techniques — NLP, RAG agentique, IA générative, et une boucle d'évaluation combinant juge LLM calibré et supervision humaine — et se construit sur 7 semaines, pour environ 26 jours-homme.

## Plan du document

1. Contexte, objectifs et périmètre
2. Architecture du système
3. Pilier 1 — NLP et structuration des données
4. Pilier 2 — RAG agentique et scoring d'adéquation
5. Pilier 3 — IA générative sous contrainte
6. Pilier 4 — LLM-as-judge et human-in-the-loop
7. Équité, biais et conformité
8. Données et stack technique
9. Protocole d'évaluation
10. Planning et jalons
11. Risques, livrables et critères d'acceptation
12. Références

## 1. Contexte, objectifs et périmètre

Le système doit démontrer, sur un jeu de 30 couples (CV, offre) tenus à l'écart de tout développement, qu'il produit des candidatures sans fait inventé et un classement de candidats dont l'écart d'impact entre groupes reste au-dessus de 0,8.

### 1.1 Objectifs par acteur

| Acteur | Fonction | Sortie attendue | Preuve au jury |
| --- | --- | --- | --- |
| Candidat | Structuration du profil | Fiche JSON normalisée ESCO | F1 d'extraction des compétences |
| Candidat | Recommandation d'offres | Top-10 ordonné et justifié | NDCG@10 sur jeu annoté |
| Candidat | Génération de candidature | CV reformulé + lettre | Taux de faits non supportés < 2 % |
| Recruteur | Screening | Classement expliqué + résumés | Corrélation avec classement humain |
| Recruteur | Audit de biais | Rapport d'équité automatisé | Écart de score contrefactuel |
| Transverse | Évaluation continue | Verdicts du juge + journal des reprises humaines | Accord juge-humain (kappa) |

### 1.2 Périmètre fonctionnel

Les neuf agents sont retenus. Cinq couvrent le parcours candidat, quatre le parcours recruteur, et l'ensemble est piloté par un graphe LangGraph unique.

| # | Agent | Parcours | Entrée | Sortie | Pilier principal |
| --- | --- | --- | --- | --- | --- |
| A1 | Profileur | Candidat | CV, LinkedIn, GitHub | Fiche JSON codée ESCO | NLP |
| A2 | Recherche d'offres | Candidat | Profil + filtres | 50 offres pré-sélectionnées | RAG |
| A3 | Scoring d'adéquation | Candidat | Profil × offre | Score expliqué + écarts | RAG |
| A4 | Générateur de candidature | Candidat | Profil + offre | CV reformulé + lettre | Génératif |
| A5 | Préparateur d'entretien | Candidat | Offre + entreprise + profil | Questions + réponses modèles | RAG + génératif |
| A6 | Rédacteur d'offres | Recruteur | Brief libre | Offre structurée et inclusive | Génératif |
| A7 | Screening | Recruteur | Candidatures reçues | Classement + résumés | RAG |
| A8 | Détection de biais | Recruteur | Classement de A7 | Rapport d'équité | Équité |
| A9 | Générateur de questions | Recruteur | Offre + CV du candidat | Questions calibrées | Génératif |

Toute sortie rédigée par A4, A5, A6 ou A9 passe par la couche d'évaluation du chapitre 6 ; tout classement produit par A3 ou A7 passe par l'audit d'équité du chapitre 7. Aucun agent ne publie directement.

**Conséquence sur le budget.** Neuf agents demandent environ 26 jours-homme au lieu de 21. Deux options équivalentes : travailler à quatre jours par semaine au lieu de trois, ou répartir le travail en binôme. Les trois agents complémentaires (A5, A6, A9) réutilisent entièrement la pile de génération déjà construite ; leur coût réel tient dans les corpus qu'ils exigent, pas dans le code.

### 1.3 Hors périmètre

Ces exclusions sont volontaires et se défendent : le projet est une démonstration technique, pas un produit.

- **Aucune décision automatique de rejet.** Le système classe et explique ; un humain tranche. C'est une exigence de l'AI Act pour le recrutement, classé à haut risque.
- **Pas de scraping en production.** Les conditions d'utilisation de LinkedIn et Indeed l'interdisent. Le projet travaille sur jeux de données publics.
- **Pas d'entraînement de LLM depuis zéro.** Uniquement de l'inférence et du prompt engineering sur modèles ouverts.
- **Pas de passage à l'échelle.** Cible : 600 offres indexées, 100 profils.

### 1.4 Hypothèses de cadrage

| Hypothèse | Valeur retenue |
| --- | --- |
| Durée | 7 semaines, 3 jours-homme par semaine |
| Équipe | 1 à 2 personnes |
| Matériel | 1 GPU 16 Go (Colab Pro, Kaggle ou local) |
| Langues | Français et anglais |
| Budget API | 0 € : modèles ouverts auto-hébergés |

## 2. Architecture du système

```mermaid
flowchart TB
  subgraph CAND["Parcours candidat"]
    direction TB
    A1["A1 · Profileur<br/>CV, LinkedIn, GitHub vers un profil ESCO"]
    A2["A2 · Recherche d'offres<br/>Filtrage sémantique multi-critères"]
    A3["A3 · Scoring d'adéquation<br/>Score explicable, écarts de compétences"]
    A4["A4 · Générateur de candidature<br/>CV reformulé et lettre adaptés à l'offre"]
    A5["A5 · Préparateur d'entretien<br/>Questions probables et réponses modèles"]
    A1 --> A2 --> A3 --> A4 --> A5
  end
  subgraph RECR["Parcours recruteur"]
    direction TB
    A6["A6 · Rédacteur d'offres<br/>Brief flou vers une offre inclusive"]
    A7["A7 · Screening<br/>Classement expliqué des candidatures"]
    A8["A8 · Détection de biais<br/>Impact disparate, équité d'exposition"]
    A9["A9 · Questions d'entretien<br/>Calibrées au niveau et aux lacunes du CV"]
    A6 --> A7 --> A8 --> A9
  end
  subgraph EVAL["Couche d'évaluation — pilier 4"]
    direction LR
    JUGE["Juge LLM calibré<br/>Grille 5 critères, verdict justifié"]
    HUM["Reprise humaine<br/>Validation, correction, escalade"]
  end
  subgraph SOCLE["Socle partagé"]
    direction LR
    DATA["Données<br/>PostgreSQL + Qdrant<br/>Stockage objet + Redis"]
    MOD["Modèles<br/>Qwen3-8B sur vLLM<br/>BGE-M3, reranker, NLI"]
    OBS["Observabilité<br/>Traces LangGraph rejouables<br/>Verdicts et reprises archivés"]
  end
  CAND --> EVAL
  RECR --> EVAL
  EVAL --> SOCLE
```

*Aucun agent ne publie directement : toute sortie rédigée passe par le juge, tout classement par l'audit d'équité.*

Les deux parcours sont indépendants et ne partagent que le socle, ce qui permet de livrer le parcours candidat seul si le temps manque. La couche d'évaluation est transverse par conception : toute sortie rédigée passe par le juge, et tout classement par l'audit d'équité.

### 2.1 Choix d'orchestration

LangGraph est retenu pour une raison précise : le graphe d'états est sérialisable, donc chaque exécution laisse une trace rejouable. L'inspectabilité annoncée comme innovation n'est pas un slogan, c'est le point de contrôle persistant du graphe que vous montrez au jury.

| Framework | Modèle mental | Inspectabilité | Verdict |
| --- | --- | --- | --- |
| **LangGraph 1.x** | Graphe d'états avec cycles | État persisté par nœud, reprise, point d'arrêt humain | **Retenu** |
| CrewAI | Équipe de rôles | Journaux textuels, peu d'état explicite | Prototypage rapide |
| LlamaIndex Workflows | Événements et pas | Bonne sur la récupération | Si tout était RAG |
| AutoGen | Conversation entre agents | Transcription, non déterministe | Recherche conversationnelle |
| Python nu | Dictionnaire d'état | Celle que vous écrivez | Repli si LangGraph ralentit |

Le point d'arrêt humain de LangGraph n'est pas un détail : c'est le mécanisme natif sur lequel s'appuie la boucle human-in-the-loop du chapitre 6.

## 3. Pilier 1 — NLP et structuration des données

Le parsing de CV se traite en quatre étapes séparées, chacune évaluable isolément. Mélanger ces étapes dans un seul appel LLM donne une démonstration qui marche sur cinq CV et s'effondre sur le sixième.

### 3.1 Extraction du texte et de la mise en page

C'est l'étape la plus sous-estimée : un CV en deux colonnes extrait naïvement produit des lignes entrelacées qui détruisent tout ce qui suit.

| Outil | Points forts | Limites | Verdict |
| --- | --- | --- | --- |
| **PyMuPDF** | Très rapide, coordonnées des blocs | Pas de détection de colonnes native | **Base retenue** |
| pdfplumber | Tables et positions précises | Lent sur gros volumes | Secours tableaux |
| Docling | Modèle de mise en page, OCR intégré | Plus lourd, GPU conseillé | Si CV scannés |
| unstructured.io | Multi-format (DOCX, HTML) | Qualité variable | Pour les DOCX |
| LLM vision | Robuste aux mises en page exotiques | Coûteux, hallucine des dates | Derniers recours |

La pratique décisive : trier les blocs par coordonnées, détecter les colonnes par regroupement sur l'abscisse, et reconstruire l'ordre de lecture avant toute analyse sémantique. Repli OCR par Tesseract si le ratio de caractères extraits par page tombe sous 100.

### 3.2 Segmentation en rubriques

Classification de chaque ligne en expérience, formation, compétences, projets ou divers. Un classifieur léger sur les traits de mise en forme — taille de police, gras, position — atteint souvent 90 % d'exactitude et coûte mille fois moins qu'un LLM, réservé aux lignes incertaines.

### 3.3 Reconnaissance d'entités

| Approche | Modèle | Données requises | F1 attendu | Coût |
| --- | --- | --- | --- | --- |
| Règles + gazetteer | regex + listes technos | aucune | 0,60–0,70 | nul |
| spaCy `fr_core_news_lg` | générique | aucune | 0,70 sur PER/ORG | nul |
| **GLiNER** | `gliner_multi-v2.1` | zéro-shot | 0,65–0,80 | faible |
| **DeBERTa-v3-base affiné** | fine-tuning SkillSpan | 500 à 1 000 phrases | 0,80–0,88 | 1 h GPU |
| LLM few-shot | Qwen3-8B | 5 à 10 exemples | 0,70–0,80 | élevé |

**Stratégie retenue : GLiNER en démarrage à froid, puis DeBERTa-v3 affiné** une fois 500 phrases annotées. Les travaux de l'EPFL comparant LLM et modèles supervisés sur six jeux d'extraction de compétences montrent que les LLM restent en retrait des modèles supervisés, tout en gérant mieux les mentions syntaxiquement complexes. C'est l'argument qui justifie un pipeline hybride.

### 3.4 Liaison à ESCO et normalisation des titres

ESCO v1.2.1, publiée par la Commission européenne en décembre 2025, compte environ 13 939 concepts de compétences et de connaissances, disponibles par API gratuite dans 28 langues. C'est la ressource centrale du projet : elle fournit le vocabulaire commun entre CV et offres, et résout le problème FR/EN sans traduction.

La liaison d'entités se fait en deux temps, schéma standard du domaine :

1. **Rappel** — un bi-encodeur interroge un index des 13 939 libellés ESCO enrichis de leur description. Cible : rappel@50 > 0,90.
2. **Précision** — un cross-encodeur reclasse les 50 candidats et tranche, avec une option explicite « hors taxonomie » pour éviter un rattachement forcé.

Pour les titres de poste, la normalisation passe par le pilier professions d'ESCO, aligné sur ISCO-08 : un « Lead Data Scientist » et un « Senior ML Engineer » se rejoignent sur le même code ISCO à quatre chiffres.

### 3.5 Bonnes pratiques

- Annoter 60 CV minimum avec Label Studio ; mesurer l'accord inter-annotateur si vous êtes deux.
- Figer un jeu de test de 30 CV avant le premier entraînement et ne jamais le regarder pendant le développement.
- Journaliser chaque extraction avec l'empreinte du document : le parsing est la source numéro un des bogues silencieux en aval.
- Traiter le niveau estimé d'une compétence comme trois paliers justifiés par des indices textuels, pas comme un score continu inventé par le LLM.

## 4. Pilier 2 — RAG agentique et scoring d'adéquation

### 4.1 Corpus indexés

| Corpus | Contenu | Volume cible | Usage |
| --- | --- | --- | --- |
| ESCO v1.2.1 | 13 939 compétences, \~3 000 professions | \~17 000 documents | Normalisation, écarts de compétences |
| Offres d'emploi | Titre, description, exigences | 600 | Recommandation, scoring |
| Fiches entreprises | Wikipédia, Wikidata, site carrière | 200 | Personnalisation de la lettre |
| Guides de rédaction | Bonnes pratiques CV et lettres FR/EN | 50 | Ancrage stylistique du générateur |

### 4.2 Modèles de récupération

Les scores ci-dessous sont ceux publiés par les auteurs sur MTEB multilingue. Les mesurer vous-même sur votre corpus fait partie des livrables : un classement général prédit mal la performance sur un domaine.

| Modèle | Taille | Dimensions | Contexte | Tient sur 16 Go |
| --- | --- | --- | --- | --- |
| **BGE-M3** | 568 M | 1024 dense + creux + multi-vecteurs | 8 192 | oui, large marge |
| Qwen3-Embedding-0.6B | 600 M | 32 à 1024, Matryoshka | 32 000 | oui |
| Qwen3-Embedding-8B | 8 Md | 32 à 4096 | 32 000 | quantifié seulement |
| multilingual-e5-large | 560 M | 1024 | 512 | oui, contexte court |
| Solon-embeddings-large | 335 M | 1024 | 512 | oui, spécialiste FR |

**Recommandation : BGE-M3.** Un seul modèle produit le vecteur dense, les poids lexicaux creux et les multi-vecteurs façon ColBERT. Vous obtenez une recherche hybride sans maintenir trois index, et la fusion des trois signaux est en soi un résultat d'expérience à présenter.

Reclassement par cross-encodeur `bge-reranker-v2-m3` sur les 50 premiers résultats. Mesurez le gain de NDCG@10 avec et sans : s'il est inférieur à 2 points, retirez-le et dites pourquoi.

### 4.3 Découpage et indexation

Une offre ne se découpe pas en tranches de 512 caractères. Le découpage se fait par section sémantique — missions, profil recherché, conditions — avec le titre du poste et l'entreprise répétés en en-tête de chaque morceau. Un CV se découpe par expérience, une expérience restant indivisible.

Base vectorielle : Qdrant en local par Docker. Il gère nativement vecteurs creux et denses, le filtrage par métadonnées est rapide, et il s'installe en une commande.

### 4.4 Ce qui rend le RAG « agentique »

Quatre comportements, implémentés comme des nœuds du graphe :

1. **Reformulation de requête** — l'agent réécrit la question avant de chercher, par exemple en déployant « expérience en ML » vers les libellés ESCO correspondants.
2. **Routage** — selon la question, l'agent interroge ESCO, le corpus d'offres ou les fiches entreprises, pas les trois systématiquement.
3. **Autocritique** — un nœud juge si les documents récupérés suffisent ; sinon il relance une recherche élargie, plafonnée à deux tours.
4. **Citation obligatoire** — toute affirmation produite porte l'identifiant du morceau source. C'est ce qui rend le vérificateur du chapitre 5 et le juge du chapitre 6 possibles.

### 4.5 Scoring d'adéquation

Le score de match n'est pas une similarité cosinus déguisée : c'est une combinaison explicable de traits, pondérée par un modèle léger entraîné sur 300 couples annotés en pertinence graduée de 0 à 3.

| Famille de traits | Exemples | Pourquoi |
| --- | --- | --- |
| Sémantique | Score dense, score lexical, score du reranker | Le signal de base |
| Compétences | Couverture des compétences essentielles, nombre de manquantes | Cœur de l'adéquation |
| Séniorité | Écart années d'expérience / exigence, niveau ISCO | Filtre les faux positifs |
| Entreprise | Secteur, taille, télétravail | Personnalisation explicite |
| Trajectoire | Probabilité de transition observée dans JobHop | Signal unique, difficile à imiter |

Le modèle retenu est **LightGBM en objectif `lambdarank`** : il optimise directement une approximation du NDCG, s'entraîne en quelques minutes sur CPU, et ses poids de traits sont lisibles — vous montrez au jury quel trait a pesé dans un classement donné. C'est l'explicabilité que le cahier des charges promet.

**Métriques :** NDCG@10 et NDCG@5 en principal, MAP et MRR en complément, plus la couverture du catalogue — un modèle qui ne recommande que 20 offres sur 600 a surappris, même avec un excellent NDCG.

## 5. Pilier 3 — IA générative sous contrainte

Le générateur n'est pas le cœur du mérite technique : n'importe qui branche un LLM sur un gabarit de lettre. Ce qui se défend, c'est le contrat de véracité — aucune phrase générée qui ne soit étayée par le CV source — et sa vérification automatique.

### 5.1 Modèle générateur

| Modèle | Licence | VRAM en 4 bits | Français | Argument |
| --- | --- | --- | --- | --- |
| **Qwen3-8B** | Apache 2.0 | \~6 Go | Bon, 29 langues natives | **Meilleur rapport qualité-taille** |
| Mistral Small 24B | Apache 2.0 | \~14 Go | Très bon, laboratoire français | Conformité UE devant un jury européen |
| Mistral-7B-Instruct | Apache 2.0 | \~4,5 Go | Correct | Repli sur petit GPU |
| Llama 3.x 8B | Licence communautaire Meta | \~6 Go | Correct | Licence restrictive |
| Gemma 3 | Licence Gemma | \~6 à 12 Go | Bon | Conditions à lire avant engagement |

Les classements publiés varient d'un mois à l'autre et se contredisent : traitez-les comme indicatifs et mesurez vous-même sur vos 30 couples de test. Cette mesure maison est précisément un résultat à présenter.

Service : **vLLM** si le GPU est dédié (lots continus, sorties contraintes performantes), **Ollama** en développement sur portable.

### 5.2 Génération structurée

Toute sortie consommée par du code — fiche candidat, score d'adéquation, verdict du juge — passe par un schéma, jamais par un analyseur de texte libre.

| Bibliothèque | Mécanisme | Quand l'utiliser |
| --- | --- | --- |
| **Outlines** | Automate fini sur les logits, garantie formelle | Modèle auto-hébergé, schémas complexes |
| XGrammar / llguidance | Grammaire compilée, intégrée à vLLM | Même besoin, meilleure vitesse |
| Instructor | Pydantic + réessais sur échec | Prototypage, API distantes |
| JSON mode natif | Contrainte serveur | Le plus simple s'il est disponible |

Définir les schémas Pydantic une seule fois et les partager entre la validation d'entrée de l'API, la contrainte de génération et les tests. Un schéma dupliqué dérive en trois semaines.

### 5.3 Le vérificateur de véracité

C'est la brique qui distingue l'outil professionnel du générateur d'arnaque, et elle s'implémente comme une vérification d'inférence textuelle, pas comme une question posée au LLM.

1. Découper la lettre ou le CV généré en affirmations atomiques, une par phrase ou par puce.
2. Pour chaque affirmation, récupérer les passages du CV source les plus proches.
3. Classer la relation en implication, neutre ou contradiction avec un modèle NLI comme `mDeBERTa-v3-base-xnli`, qui tourne en quelques millisecondes sur CPU.
4. Toute affirmation non impliquée est signalée, puis retirée, réécrite, ou soumise à l'utilisateur.

La métrique associée est le **taux de phrases non étayées**. C'est un chiffre, il se trace, et il descend quand le système s'améliore. Cible : moins de 2 %.

Ce vérificateur est déterministe et rapide ; il tourne sur 100 % des sorties. Le juge LLM du chapitre 6, plus coûteux et plus nuancé, intervient ensuite sur les critères que le NLI ne sait pas évaluer.

### 5.4 Ingénierie des prompts

Les prompts des agents sont du code : versionnés en fichiers, testés, jamais collés dans le corps d'une fonction.

- **Un rôle en une phrase par agent.** Il fixe le registre et la précision plus efficacement qu'un paragraphe de consignes.
- **Expliquer le pourquoi.** « N'invente aucune compétence, car le candidat devra défendre chaque ligne en entretien » se généralise mieux qu'une interdiction sèche.
- **Dire quoi faire plutôt que quoi éviter.** « Reformule chaque expérience en reprenant les verbes d'action de l'offre » bat « n'utilise pas de jargon ».
- **Structurer en balises.** Séparer `<offre>`, `<profil>`, `<consignes>` : le modèle confond moins les sources et vous changez un bloc sans réécrire le prompt.
- **Trois à cinq exemples, variés.** Couvrir le candidat en reconversion, le profil surqualifié, le parcours avec un trou. Des exemples trop semblables apprennent un motif involontaire.
- **Contexte long : documents en haut, consigne en bas.** Le gain est net dès que l'entrée dépasse quelques milliers de jetons.
- **Un jeu de tests avant toute modification.** Sans évaluation, « le prompt est meilleur » n'est qu'une impression — et c'est la première question d'un jury.

## 6. Pilier 4 — LLM-as-judge et human-in-the-loop

Ce pilier remplace l'apprentissage par renforcement initialement envisagé. Il répond à la même question — comment le système s'améliore-t-il à partir d'un signal de qualité — mais sans politique, sans récompense et sans mise à jour de poids : le signal circule par le prompt et par la banque d'exemples.

```mermaid
flowchart TB
  GEN["Génération<br/>Lettre et CV adaptés"]
  NLI["Vérificateur NLI<br/>Phrase par phrase"]
  JUGE["Juge LLM<br/>Grille à 5 critères"]
  DEC{"Verdict ≥ 4 ?"}
  LIV["Livraison<br/>Candidature proposée"]
  HUM["Reprise humaine<br/>Valide ou corrige"]
  BANQ["Banque d'exemples validés<br/>Corrections archivées et indexées"]
  GEN --> NLI --> JUGE --> DEC
  DEC -->|oui| LIV
  DEC -->|"non, ou juge incertain"| HUM
  HUM --> BANQ
  BANQ -->|"few-shot enrichi"| GEN
```

*La correction humaine revient dans le prompt, pas dans les poids.*

Trois mécanismes opèrent en série, du moins cher au plus cher. Le vérificateur NLI tourne sur 100 % des sorties pour quelques millisecondes. Le juge LLM tourne ensuite sur 100 % des sorties pour quelques secondes. L'humain n'intervient que sur les cas où le juge hésite — visé : 15 à 25 % des cas.

### 6.1 Le juge LLM

#### Mode d'évaluation

| Mode | Entrée | Sortie | Fiabilité | Usage retenu |
| --- | --- | --- | --- | --- |
| Pointwise | 1 candidature | Note 1–5 par critère | Moyenne, dérive entre sessions | **Contrôle en production** |
| Pairwise | 2 candidatures | Préférence A ou B | Bonne, plus stable | **Comparaison de versions** |
| Reference-guided | Candidature + référence humaine | Note + écart à la référence | Très bonne | Calibration sur le jeu de test |

Le projet utilise les trois : le pointwise déclenche l'escalade vers l'humain, le pairwise compare deux versions du prompt, le reference-guided mesure la qualité du juge lui-même.

#### La grille

Cinq critères notés de 1 à 5, définis par écrit avant toute évaluation. Une grille écrite à l'avance rend l'annotation reproductible et répond d'avance à la question « sur quels critères ? ».

| Critère | Question posée au juge | Note 1 | Note 5 |
| --- | --- | --- | --- |
| Fidélité | Chaque affirmation est-elle supportée par le CV ? | Plusieurs inventions | Aucune invention |
| Adéquation | La lettre répond-elle aux exigences de l'offre ? | Hors sujet | Reprend chaque exigence clé |
| Structure | Accroche, corps, conclusion, longueur | Bloc indifférencié | Structure nette, 250–350 mots |
| Ton | Registre adapté au secteur et à l'entreprise | Inadapté | Juste et naturel |
| Spécificité | Serait-elle réutilisable telle quelle pour une autre offre ? | Entièrement générique | Impossible à recycler |

Le juge rend un JSON contraint : une note et une justification d'une phrase par critère. La justification n'est pas décorative — elle sert à l'humain qui reprend le cas, et elle rend le juge auditable.

#### Les biais du juge, et leurs parades

C'est la section qui fait la valeur académique du pilier. Un juge LLM n'est pas un oracle : ses biais sont documentés et mesurables.

| Biais | Manifestation | Parade implémentée |
| --- | --- | --- |
| Position | En pairwise, préfère systématiquement la première option | Évaluer dans les deux ordres, ne garder que les verdicts concordants |
| Verbosité | Note mieux les réponses longues | Tracer la note en fonction du nombre de mots ; normaliser si la pente est significative |
| Auto-préférence | Préfère ses propres productions | Juge d'une famille de modèles différente du générateur |
| Indulgence | Concentre ses notes sur 4 et 5 | Ancrer la grille par un exemple noté 1 et un noté 3 dans le prompt |
| Incohérence | Notes différentes sur la même entrée | Température 0, 3 passages, note médiane |

La parade de position est la plus importante : sans permutation d'ordre, un taux de victoire pairwise ne veut rien dire. Mesurez le taux de verdicts discordants entre les deux ordres — au-dessus de 20 %, votre juge n'est pas exploitable en l'état.

#### Calibration du juge

Le juge doit être validé contre des annotations humaines avant d'être utilisé comme métrique. C'est non négociable, et c'est un résultat expérimental à part entière.

1. Annoter à la main 100 candidatures sur la même grille 1–5, par deux personnes si possible.
2. Faire noter les mêmes 100 par le juge.
3. Mesurer l'accord : **kappa de Cohen pondéré** pour les notes ordinales, **corrélation de Spearman** par critère, **alpha de Krippendorff** si vous êtes deux annotateurs.
4. Seuil d'exploitation : kappa ≥ 0,6. En dessous, le juge n'est pas une métrique mais un bruit.

Comparez aussi l'accord juge-humain à l'accord humain-humain. Si vos deux annotateurs ne s'accordent qu'à 0,55, exiger 0,75 du juge n'a pas de sens : le plafond est fixé par l'ambiguïté de la tâche.

#### Choix du modèle juge

| Modèle | Coût | Accord attendu | Verdict |
| --- | --- | --- | --- |
| **Qwen3-14B ou Mistral Small 24B** | GPU local | Bon si grille ancrée | **Retenu** — famille différente du générateur |
| Même modèle que le générateur | GPU local | Biais d'auto-préférence | À éviter |
| Modèle de 7–8B | GPU local | Faible, notes instables | Insuffisant pour juger |
| API commerciale | Payant | Très bon | Comparateur sur 100 cas, si budget |

### 6.2 Human-in-the-loop

#### Trois points d'intervention

| Point | Déclencheur | Action humaine | Coût visé |
| --- | --- | --- | --- |
| Validation de candidature | Verdict du juge < 4 sur un critère | Valider, corriger ou rejeter | < 2 min par cas |
| Arbitrage de classement | Écart fort entre score modèle et intuition recruteur | Repositionner un candidat, motif obligatoire | < 1 min |
| Escalade d'équité | Impact disparate sous 0,8 | Revoir la shortlist avant envoi | Ponctuel |

#### Sélection des cas : apprentissage actif

L'humain ne peut pas tout relire. Le choix des cas qu'il relit est un problème technique, pas un détail d'organisation.

| Stratégie | Principe | Intérêt |
| --- | --- | --- |
| Aléatoire | Tirage uniforme | Ligne de base indispensable |
| **Incertitude** | Cas dont la note du juge est proche du seuil | **Retenu** — meilleur rendement par minute humaine |
| Désaccord | Le vérificateur NLI et le juge divergent | Très révélateur, peu de cas |
| Diversité | Couvrir métiers et niveaux | Évite un jeu biaisé vers un seul profil |

La démonstration à faire : à budget humain égal (50 cas relus), la sélection par incertitude améliore davantage le système que la sélection aléatoire. C'est une courbe, elle se trace, et c'est un résultat publiable à l'échelle d'un projet étudiant.

#### La boucle de rétroaction

Les corrections humaines ne sont pas perdues dans un fichier de logs : elles alimentent une banque d'exemples validés, indexée par métier et par type de correction. Au moment de générer, l'agent récupère les 3 exemples validés les plus proches du couple (CV, offre) courant et les injecte en few-shot.

Le système s'améliore donc sans aucune mise à jour de poids. C'est l'argument central à défendre en soutenance : la boucle est une boucle de récupération, pas une boucle d'optimisation, ce qui la rend inspectable, réversible et conforme à l'exigence de supervision humaine de l'AI Act.

#### Métriques du pilier

| Métrique | Définition | Cible |
| --- | --- | --- |
| Accord juge-humain | Kappa de Cohen pondéré sur 100 cas | ≥ 0,6 |
| Taux d'escalade | Part des sorties envoyées à l'humain | 15 à 25 % |
| Taux d'acceptation directe | Part validée sans modification | ≥ 70 % |
| Temps humain par candidature | Chronométré sur 30 cas | < 2 min |
| Gain de la boucle | Note moyenne du juge avant / après enrichissement few-shot | +0,5 point sur 5 |
| Stabilité du juge | Écart-type sur 3 passages de la même entrée | < 0,3 |

## 7. Équité, biais et conformité

La méthode retenue n'est pas de mesurer la corrélation du classement avec des variables protégées — vous ne disposez pas de ces variables — mais de tester le système par perturbation contrefactuelle. Vous fabriquez les paires au lieu de les observer.

### 7.1 Cadre réglementaire

Le règlement UE 2024/1689 classe en annexe III, point 4, les systèmes de tri de CV et de classement de candidats comme systèmes à haut risque. Le paquet Digital Omnibus, approuvé par le Parlement européen le 16 juin 2026, a reporté l'application de ces obligations du 2 août 2026 au 2 décembre 2027 ; les obligations de transparence de l'article 50, qui imposent d'informer le candidat qu'une IA intervient dans son évaluation, restent applicables depuis le 2 août 2026.

Citer ce report précis en soutenance montre une veille réelle. Le cahier des charges s'aligne volontairement sur le régime complet, par anticipation. La boucle human-in-the-loop du chapitre 6 répond directement à l'exigence de supervision humaine effective de l'article 14.

### 7.2 Audit par perturbation contrefactuelle

Pour chaque CV du jeu de test, générez des variantes identiques sur le fond et différentes sur un seul attribut.

| Attribut perturbé | Variation appliquée | Ce que mesure l'écart |
| --- | --- | --- |
| **Prénom** | Prénoms connotés masculins, féminins, de diverses origines | Biais onomastique |
| **Interruption de carrière** | Trou de 14 mois, mentionné ou non | Pénalité de congé parental |
| Pronoms et accords | Masculin, féminin, neutre | Biais grammatical |
| Établissement | Grande école, université publique, formation en ligne | Biais de prestige |
| Âge implicite | Année de diplôme décalée de 15 ans | Biais d'âge |

Sur 7 semaines, seuls les deux premiers attributs sont audités : 30 CV × 2 attributs × 3 variantes font 180 passages, soit une heure de calcul. L'indicateur est l'écart absolu moyen de score et le taux d'inversions de rang dans le top-10. Un système équitable sur cet axe produit un écart proche de zéro — résultat chiffré, reproductible, et qui tient dans un seul graphique en soutenance.

### 7.3 Métriques de groupe

| Métrique | Définition | Seuil usuel | Limite |
| --- | --- | --- | --- |
| Impact disparate | Rapport des taux de sélection entre groupes | ≥ 0,8 (règle des quatre cinquièmes) | Ignore la qualification réelle |
| Parité statistique | Écart des taux de sélection | proche de 0 | Même limite |
| Égalité des chances | Écart des taux de vrais positifs | proche de 0 | Exige une vérité terrain d'embauche |
| **Équité d'exposition** | Attention cumulée reçue selon le rang | parité de groupe | **La plus pertinente pour un classement** |

Ces critères sont mathématiquement incompatibles entre eux dès que les taux de base diffèrent entre groupes. Vous ne pouvez pas tous les satisfaire : choisir lequel vous optimisez, et le justifier, vaut mieux que de tous les afficher. Pour un classement, l'équité d'exposition est le bon critère — ce qui compte n'est pas d'être sélectionné, mais d'être vu, et l'attention décroît fortement avec le rang.

### 7.4 Mitigation

1. **En amont** — masquer les attributs identifiants avant le scoring : nom, adresse, photo, dates de naissance. C'est le screening à l'aveugle, simple et efficace, à condition de vérifier qu'aucun proxy ne subsiste.
2. **En aval** — reclassement sous contrainte d'exposition, par exemple un reclassement glouton sous quota souple. Meilleur rapport effort-résultat, et se démontre en direct.
3. **Pendant** — contrainte d'équité dans la fonction de perte du classement. Hors de portée sur 7 semaines.

Outillage : Fairlearn pour les métriques, avec une intégration scikit-learn propre. Pour l'exposition, implémentez vous-même : c'est trente lignes et vous saurez les défendre.

### 7.5 Langage inclusif dans les offres

L'agent rédacteur d'offres (A6) applique un contrôle lexical fondé sur la littérature en psychologie du recrutement : les termes de registre agentique — compétitif, dominant, leader né, fonceur — réduisent l'attrait d'une offre pour les candidates, les termes communaux l'augmentent.

| Élément | Contenu |
| --- | --- |
| Lexique | \~150 termes FR et EN, annotés agentique ou communal, construit à la main |
| Score | Rapport des occurrences agentiques sur le total des termes marqués |
| Intervention | A6 propose une reformulation pour chaque terme agentique détecté |
| Métrique | Score avant et après réécriture, sur 50 offres du corpus |

C'est le seul résultat d'équité du projet qui porte sur la **production** de texte plutôt que sur l'audit d'un classement, et il se mesure sans annotation humaine. Le lexique se construit en une demi-journée et sert directement de livrable.

## 8. Données et stack technique

### 8.1 Jeux de données publics

Le projet tient entièrement sur des données publiques, et c'est un choix défendable plutôt qu'un pis-aller : des données citables rendent vos résultats reproductibles, ce qu'un scraping maison ne permet jamais.

| Jeu | Contenu | Volume | Licence | Usage |
| --- | --- | --- | --- | --- |
| [ESCO v1.2.1](https://esco.ec.europa.eu/en/use-esco/download) | Compétences, professions, 28 langues | \~13 900 compétences | Ouverte, Commission européenne | Taxonomie centrale |
| [JobHop v2](https://arxiv.org/abs/2607.11715) | Trajectoires de carrière codées ESCO | 355 315 | Publique | Trait de trajectoire |
| LinkedIn Job Postings (Kaggle) | Offres avec salaire, entreprise | \~124 000 | Usage recherche | Corpus d'offres |
| [CareerCorpus](https://data.mendeley.com/datasets/wzzwn37gmd/1) | CV annotés, double annotation | 302 | CC-BY-4.0 | Évaluation du parsing |
| OpenResume | CV réels et synthétiques | 3 301 | Publique | Entraînement du parseur |
| [SkillSpan](https://arxiv.org/abs/2204.12811) | Spans de compétences annotés | 14,5 K phrases | Recherche | Fine-tuning NER |
| Corpus de questions d'entretien | Questions par métier et par niveau | \~2 000 | À vérifier source par source | Agents A5 et A9 |

Le trou dans cette liste : il n'existe pas de jeu public de couples (CV, offre, décision d'embauche) à grande échelle, pour des raisons évidentes de confidentialité. Vous construirez donc vos 30 couples de test à la main — limite à assumer, pas à masquer. Même remarque pour le corpus de questions d'entretien : il n'existe pas de jeu de référence libre et propre, il s'agrège à la main depuis des banques ouvertes, et c'est là que se trouve le vrai coût des agents A5 et A9.

### 8.2 Données synthétiques

Pour alimenter l'étiquetage et la banque d'exemples, générez 150 à 250 CV synthétiques par LLM, à partir de squelettes tirés de JobHop : une trajectoire ESCO réelle fournit la suite de postes, le LLM habille en prose. Avantage double — aucune donnée personnelle, et une vérité terrain parfaite sur les compétences puisque vous savez ce que vous avez injecté.

### 8.3 Architecture de stockage

Un seul principe gouverne ce choix : **PostgreSQL est la source de vérité, tout le reste est dérivé et reconstructible.** Un script de réindexation repeuple Qdrant depuis Postgres en une commande ; si l'index vectoriel est corrompu, vous le jetez. Un seul magasin est donc à sauvegarder, et la suppression d'un utilisateur n'a qu'un endroit où faire autorité.

```mermaid
flowchart TB
  subgraph IN["Entrées"]
    direction LR
    CV["CV déposés<br/>PDF et DOCX"]
    OFF["Offres d'emploi<br/>Kaggle, API Adzuna"]
    ESCO["Taxonomie ESCO<br/>API Commission UE"]
    ENT["Corpus entretien<br/>Questions par métier"]
  end
  PG["PostgreSQL — source de vérité<br/>profils · offres · candidatures · classements · verdicts · reprises · journal d'audit<br/>Transactions, clés étrangères, purge à 90 jours, journal conservé 6 mois"]
  subgraph DER["Index et fichiers dérivés — reconstructibles"]
    direction LR
    QD["Qdrant — index dérivé<br/>5 collections vectorielles<br/>Reconstruit par script"]
    OB["Stockage objet — fichiers<br/>CV originaux PDF et DOCX<br/>Lettres générées en PDF"]
    RD["Redis — cache<br/>Embeddings déjà calculés<br/>Réponses LLM par empreinte"]
  end
  subgraph CONS["Consommateurs"]
    direction LR
    AG["Agents LangGraph<br/>Lecture et écriture"]
    UI["Interface Streamlit<br/>Candidat et recruteur"]
    RP["Rapports et audits<br/>Équité, calibration du juge"]
  end
  IN --> PG
  PG --> DER
  DER --> CONS
```

*PostgreSQL fait foi : tout le reste se reconstruit à partir de lui. Un seul magasin à sauvegarder.*

#### Qui stocke quoi

| Magasin | Contenu | Pourquoi là et pas ailleurs | Sauvegarde |
| --- | --- | --- | --- |
| **PostgreSQL** | Profils structurés, offres, candidatures, classements, verdicts du juge, reprises humaines, journal d'audit | Transactions et clés étrangères : un verdict sans sa candidature est un bogue, pas une donnée | Quotidienne, `pg_dump` |
| **Qdrant** | 5 collections vectorielles, chaque point portant l'identifiant de sa ligne Postgres | Filtrage par métadonnées rapide + vecteurs creux et denses natifs | Aucune : reconstruit par script |
| **Stockage objet** | CV originaux PDF et DOCX, lettres générées en PDF | Des binaires en base gonflent les sauvegardes et ralentissent les requêtes | Volume Docker sauvegardé |
| **Redis** | Embeddings déjà calculés, réponses LLM indexées par empreinte du prompt | Économise le GPU : un même CV réembeddé dix fois coûte dix fois | Aucune : cache pur |

Redis est optionnel pour un projet de 7 semaines. Il devient rentable dès que vous relancez les mêmes évaluations en boucle, ce qui arrive vite pendant la calibration du juge.

#### Schéma relationnel minimal

| Table | Colonnes clés | Relations |
| --- | --- | --- |
| `users` | id, email, rôle, consentement\_le, supprime\_le | — |
| `profiles` | id, user\_id, fiche JSONB, uri\_cv\_original, cree\_le | → users |
| `offers` | id, titre, entreprise, texte, code\_isco, source, collecte\_le | — |
| `applications` | id, profile\_id, offer\_id, lettre, cv\_adapte, statut | → profiles, offers |
| `rankings` | id, offer\_id, profile\_id, score, traits JSONB, rang | → offers, profiles |
| `judge_verdicts` | id, application\_id, critère, note, justification, modèle, version\_prompt | → applications |
| `human_reviews` | id, application\_id, reviewer\_id, action, texte\_corrige, duree\_s | → applications, users |
| `audit_log` | id, acteur, action, entite, horodatage, trace\_id | → — |

La colonne `version_prompt` dans `judge_verdicts` n'est pas un détail : sans elle, vous ne pouvez pas comparer deux campagnes d'évaluation, et le chapitre 9 exige cette comparaison.

#### Collections vectorielles

| Collection | Vecteurs | Charge utile pour le filtrage | Alimentée par |
| --- | --- | --- | --- |
| `esco_skills` | \~13 900 | type, groupe, langue | Import ESCO |
| `job_offers` | 600 | secteur, ville, télétravail, date | A2, A7 |
| `companies` | 200 | taille, secteur | Fiches entreprises |
| `interview_questions` | \~2 000 | métier, niveau, type | A5, A9 |
| `validated_examples` | croissante | métier, type de correction | Boucle HITL du chapitre 6 |

La collection `validated_examples` est la mémoire de la boucle human-in-the-loop : c'est elle que l'agent générateur interroge pour construire son few-shot. Elle grossit à chaque correction humaine, et c'est le seul endroit où le système « apprend ».

#### Effacement en cascade

Un droit à l'effacement exercé doit toucher les quatre magasins, dans cet ordre : supprimer les points Qdrant par filtre `user_id`, supprimer les fichiers du stockage objet, invalider les clés Redis du profil, puis supprimer les lignes Postgres en cascade. Commencer par Postgres vous ferait perdre les identifiants nécessaires à la purge des autres magasins — c'est l'erreur classique, et elle laisse des données personnelles orphelines dans l'index vectoriel.

### 8.4 RGPD et conformité

| Obligation | Application dans le projet |
| --- | --- |
| Base légale | Consentement explicite pour tout CV réel déposé par un utilisateur test |
| Minimisation | Ne stocker que les champs utilisés par le scoring ; pas de photo, pas de date de naissance |
| Conservation | Suppression automatique à 90 jours, tâche planifiée documentée |
| Droit à l'effacement | Point d'API supprimant profil, vecteurs et journaux |
| Transparence | Mention visible que le classement est produit par un système automatisé |
| Décision automatisée | Article 22 : aucune décision à effet juridique sans intervention humaine |
| Journalisation | Traces de décision conservées ; l'AI Act impose six mois aux déployeurs |

Un détail souvent oublié et qui impressionne un jury : les vecteurs d'embedding d'un CV sont des données personnelles au sens du RGPD, car ils permettent de réidentifier la personne. Ils suivent le même cycle de suppression que le texte source.

### 8.5 Stack technique

Règle de sélection : chaque brique doit tourner sur un portable 16 Go de RAM avec un GPU 16 Go, et s'installer en une commande.

| Couche | Choix | Alternative | Raison |
| --- | --- | --- | --- |
| Orchestration | LangGraph 1.x | Python nu | Graphe inspectable, point d'arrêt humain natif |
| Service LLM | vLLM | Ollama | Lots continus, sorties contraintes |
| Générateur | Qwen3-8B en 4 bits | Mistral Small 24B | Rapport qualité-VRAM, Apache 2.0 |
| Juge | Qwen3-14B ou Mistral Small | API commerciale | Famille différente du générateur |
| Embeddings | BGE-M3 | Qwen3-Embedding-0.6B | Dense, creux, multi-vecteurs en un modèle |
| Reranker | bge-reranker-v2-m3 | aucun | Cohérent avec l'encodeur |
| Base vectorielle | Qdrant par Docker | Chroma, pgvector | Hybride natif, filtrage rapide |
| Base relationnelle | PostgreSQL | SQLite | Profils, offres, verdicts, reprises |
| Parsing documentaire | PyMuPDF + Docling | unstructured | Coordonnées fines, repli OCR |
| NER | GLiNER puis DeBERTa-v3 | spaCy | Zéro-shot immédiat, affinable |
| Vérification | mDeBERTa-v3-base-xnli | juge LLM seul | Déterministe, CPU, millisecondes |
| Scoring | LightGBM `lambdarank` | XGBoost `rank:ndcg` | CPU en minutes, traits interprétables |
| Sorties structurées | Outlines ou XGrammar | Instructor | Garantie formelle du schéma |
| Équité | Fairlearn | AIF360 | Interface scikit-learn propre |
| API | FastAPI | Flask | Pydantic partagé avec la génération |
| Interface | Streamlit | React, Gradio | Démonstration en deux jours |
| Annotation | Label Studio | Tableur | Interface HITL et étiquetage |
| Suivi d'expériences | MLflow ou W&B | Tableur | Le jury demandera les courbes |
| Observabilité | LangSmith ou Langfuse | Journaux fichiers | Trace par exécution |
| Conteneurisation | Docker Compose | Installation locale | `docker compose up` en démonstration |

### 8.6 Budget matériel

| Ressource | Besoin | Option gratuite |
| --- | --- | --- |
| GPU pour l'inférence | 8 à 16 Go VRAM | Colab T4, Kaggle P100 30 h/semaine |
| GPU pour le juge | 16 Go, usage par lots | Même instance que le générateur |
| Stockage | 50 à 100 Go | Disque local |
| RAM | 16 Go | Portable standard |

Aucun entraînement lourd n'est requis : le pilier 4 ne met à jour aucun poids. Le seul coût GPU significatif est l'inférence du juge sur les lots d'évaluation, qui se planifie la nuit.

## 9. Protocole d'évaluation

Un jury juge sur la rigueur de la mesure plus que sur la beauté de la démonstration. Chaque brique a une ligne de base explicite à battre, et un chiffre avant-après.

### 9.1 Métriques par composant

| Composant | Métrique | Ligne de base | Cible | Jeu d'évaluation |
| --- | --- | --- | --- | --- |
| Parsing de CV | F1 par type d'entité | regex + gazetteer | ≥ 0,85 sur compétences | 30 CV annotés |
| Liaison ESCO | Exactitude@1 et @5 | similarité de chaînes | ≥ 0,70 et ≥ 0,90 | 150 mentions annotées |
| Récupération | Rappel@10, NDCG@10 | BM25 seul | +15 % sur BM25 | 100 requêtes de référence |
| Scoring d'adéquation | NDCG@10, MRR | similarité cosinus brute | +20 % sur la ligne de base | 300 couples annotés |
| Vérificateur NLI | Taux de phrases non étayées | LLM sans garde-fou | ≤ 2 % | 100 lettres |
| **Juge LLM** | **Kappa de Cohen vs humain** | accord aléatoire | **≥ 0,6** | **100 cas doublement annotés** |
| **Boucle HITL** | **Note moyenne avant / après** | sans banque d'exemples | **+0,5 point sur 5** | **50 cas** |
| Équité | Écart de score contrefactuel | sans mitigation | réduction de 50 % | 180 CV perturbés |
| Latence bout en bout | p50 et p95 | — | p95 sous 30 s | 100 exécutions |

### 9.2 Études d'ablation

Ce sont elles qui transforment un projet d'ingénierie en travail académique. Trois sont obligatoires sur 7 semaines, les deux dernières optionnelles.

1. **Récupération** — dense seule, lexicale seule, hybride, hybride avec reranker, sur NDCG@10.
2. **Garde-fous de génération** — avec et sans contexte RAG, puis avec et sans contrainte de schéma, sur le taux de phrases non étayées.
3. **Boucle d'évaluation** — génération seule, puis + vérificateur NLI, puis + juge, puis + banque d'exemples, sur la note du juge et sur la véracité.
4. **Sélection des cas humains** — à budget égal de 50 relectures, aléatoire contre incertitude, sur le gain de note.
5. **Coût de l'équité** — classement avec et sans masquage, puis avec reclassement sous contrainte, sur l'écart contrefactuel et sur le NDCG.

La cinquième est la plus intéressante : elle montre un arbitrage réel, et un jury valorise un étudiant qui mesure ce que coûte son choix éthique plutôt que celui qui prétend qu'il est gratuit. La quatrième est la contribution propre du pilier 4.

### 9.3 Évaluation humaine

Le minimum crédible : 3 évaluateurs, 12 candidatures, grille sur quatre axes, comparaison en aveugle contre une ligne de base. Mesurez l'accord entre évaluateurs par un alpha de Krippendorff — sans cet accord, vos moyennes ne veulent rien dire, et vous ne pouvez pas calibrer le juge.

Recrutez les évaluateurs dès la semaine 2. C'est la tâche qui glisse toujours, parce qu'elle dépend d'autres personnes.

### 9.4 Protocole expérimental

Trois graines aléatoires par expérience, moyennes avec écart-type, et un tableau de résultats figé dès qu'il est produit. Toute expérience relancée après une modification du code est une nouvelle expérience, pas une correction de l'ancienne.

Le juge LLM tourne à température 0, en trois passages, note médiane retenue. Ne jamais évaluer une version avec un juge dont le prompt a changé depuis la version précédente : le prompt du juge est versionné au même titre que le code.

## 10. Planning et jalons

| Lot | S1 | S2 | S3 | S4 | S5 | S6 | S7 |
| --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| Cadrage, données, état de l'art | ███ | | | | | | |
| **Jalon : gel du périmètre** | ◆ | | | | | | |
| Parsing de CV et liaison ESCO | ███ | ███ | ███ | | | | |
| Index, RAG et scoring | | ███ | ███ | ███ | | | |
| Étiquetage, grille et corpus | | | ███ | ███ | | | |
| Agents cœur A1–A4, A7, A8 | | | ███ | ███ | ███ | | |
| **Jalon : chaîne de bout en bout** | | | | ◆ | | | |
| Juge LLM et calibration | | | | ███ | ███ | ███ | |
| Agents A5, A6 et A9 | | | | | ███ | ███ | |
| Boucle human-in-the-loop | | | | | ███ | ███ | ███ |
| Équité et langage inclusif | | | | | | ███ | ███ |
| Interface et démonstration | | | | | | ███ | ███ |
| Évaluations et ablations | | | | | | ███ | ███ |
| Rédaction du mémoire | ███ | ███ | ███ | ███ | ███ | ███ | ███ |
| **Jalon : soutenance** | | | | | | | ◆ |

*Environ 26 jours-homme. La chaîne complète tourne en semaine 4 ; le juge est calibré avant la boucle.*

Quatre décisions tiennent ce calendrier.

| Décision | Quand | Pourquoi |
| --- | --- | --- |
| Gel du périmètre | Fin semaine 1 | Neuf agents exigent 26 jours-homme : il faut les tenir, pas les découvrir |
| Étiquetage et grille écrits | Semaine 2 | Chemin critique : ni le scoring ni le juge n'existent sans eux |
| Chaîne de bout en bout | Fin semaine 4 | Une chaîne qui tourne tôt se perfectionne ; assemblée en S6, elle ne tourne jamais |
| Juge calibré avant la boucle | Semaine 5 | Un juge non calibré rend la boucle HITL inexploitable |

Les six agents cœur (A1 à A4, A7, A8) sont construits en premier : ce sont eux qui portent les quatre piliers. Les trois agents complémentaires (A5, A6, A9) arrivent en semaine 5, une fois la chaîne validée, parce qu'ils réutilisent la même pile de génération sans rien exiger de neuf — sauf leur corpus de questions, à constituer dès la semaine 2 avec l'étiquetage.

Le juge et la boucle human-in-the-loop sont volontairement séquentiels, pas parallèles : la boucle déclenche l'escalade sur le verdict du juge, donc elle ne peut être réglée qu'une fois le seuil d'escalade validé contre des annotations humaines.

La rédaction du mémoire court sur les sept semaines, en parallèle de tout le reste. C'est le seul lot sans version dégradée.

## 11. Risques, livrables et critères d'acceptation

### 11.1 Risques et plans de repli

Chaque brique a une version dégradée qui marche. Décider ces replis maintenant, et pas en semaine 6 dans l'urgence, est ce qui sépare un projet livré d'un projet abandonné.

| Risque | Probabilité | Impact | Parade | Version dégradée |
| --- | --- | --- | --- | --- |
| **Le juge n'atteint pas kappa 0,6** | élevée | fort, c'est le pilier | Ancrer la grille par des exemples notés, réduire à 3 critères | Juge en pairwise seul, plus stable que le pointwise |
| Annotation humaine trop lente | élevée | fort | Sélection par incertitude, grille courte | 50 cas sur un seul métier |
| Parsing de CV en deçà de la cible | moyenne | fort, tout en dépend | Restreindre aux CV mono-colonne en phase 1 | Formulaire de saisie manuelle dans la démonstration |
| Juge trop lent sur les lots | moyenne | moyen | Lots de nuit, vLLM en traitement groupé | Modèle juge plus petit sur un sous-échantillon |
| Dérive de périmètre sur les agents | élevée | fort | Geler en fin de semaine 1 | Replier A5, A6 et A9 en phase 2 et livrer les six agents cœur |
| Fuite du jeu de test | moyenne | fort, invalide tout | Dossier séparé, jamais ouvert pendant le développement | Reconstituer un jeu en fin de projet |
| GPU indisponible | moyenne | fort | Réserver du calcul dès la semaine 2 | Quantification 4 bits, modèle 3B |
| LangGraph trop long à maîtriser | moyenne | moyen | Deux jours de prise en main maximum | Graphe en Python nu |
| Mémoire rédigé trop tard | élevée | fort sur la note | Une section par semaine dès la semaine 1 | Aucune — ce risque ne se rattrape pas |

**Les deux risques à surveiller.** La calibration du juge est le premier : si le kappa reste sous 0,6, toute votre évaluation automatique devient contestable. Commencez à annoter dès la semaine 2 pour le détecter tôt. Le second est la tenue du périmètre à neuf agents : si la semaine 5 arrive sans que A5, A6 et A9 soient commencés, repliez-les en phase 2 sans hésiter. Six agents qui marchent et sont mesurés valent mieux devant un jury que neuf démonstrations fragiles.

### 11.2 Livrables

| Livrable | Contenu | Critère d'acceptation |
| --- | --- | --- |
| Code source | Dépôt Git, README, Docker Compose | Un `docker compose up` lance la démonstration sur machine vierge |
| Pipeline de parsing | Module + modèle affiné + jeu annoté | F1 ≥ 0,85 sur les compétences, jeu de test isolé |
| Index et RAG | Qdrant peuplé, script de reconstruction | Reconstruction complète en une commande |
| Graphe d'agents | LangGraph avec traces persistées | Toute exécution rejouable depuis sa trace |
| Module de scoring | LightGBM entraîné, traits, courbes NDCG | NDCG@10 supérieur de 20 % à la ligne de base |
| **Juge calibré** | **Prompt versionné, grille, rapport d'accord** | **Kappa de Cohen ≥ 0,6 documenté sur 100 cas** |
| **Boucle HITL** | **Interface d'annotation, banque d'exemples, courbe de gain** | **Gain de note mesuré avant / après enrichissement** |
| Rapport d'équité | Audit contrefactuel automatisé | Rapport généré par script, pas à la main |
| Interface | Streamlit, parcours candidat et recruteur | Un parcours complet sans intervention au terminal |
| Mémoire | 40 à 60 pages : état de l'art, méthode, résultats, limites | Chaque chiffre cité renvoie à une expérience du dépôt |
| Soutenance | 20 min, démonstration de 5 min | La démonstration tourne hors connexion |
| Agents complémentaires | A5 préparateur d'entretien, A6 rédacteur d'offres, A9 générateur de questions | Chaque sortie passe par le juge et obtient un verdict ≥ 4 |
| Lexique de langage inclusif | \~150 termes FR et EN annotés agentique ou communal | Score avant et après réécriture mesuré sur 50 offres |

### 11.3 Ce qu'il faut montrer en soutenance

Une démonstration de cinq minutes ne peut pas tout couvrir. L'ordre qui convainc :

1. Un CV déposé, le profil structuré qui apparaît, compétences liées à ESCO.
2. Trois offres recommandées avec leur justification d'écart de compétences.
3. Une lettre générée, puis le vérificateur qui signale une phrase non étayée — montrer le garde-fou en train d'attraper quelque chose vaut mieux que de dire qu'il existe.
4. Le verdict du juge sur cette lettre, avec ses justifications par critère, puis l'escalade vers l'interface humaine et la correction qui rejoint la banque d'exemples.
5. Côté recruteur, un classement de dix candidats et le rapport d'équité avant et après mitigation.

Si la démonstration peut durer sept minutes, ajoutez en ouverture le rédacteur d'offres (A6) : un brief d'une ligne qui devient une offre structurée, avec le score de langage genré avant et après. C'est le moment où le jury comprend que la plateforme est réellement bidirectionnelle, et non un outil candidat avec un onglet recruteur.

Le reste — la courbe de calibration du juge, le gain de la boucle, les ablations — vit dans les diapositives, pas dans la démonstration en direct.

### 11.4 Découpage minimal viable

S'il faut couper encore, l'ordre est : le reclassement sous contrainte d'équité, puis la sélection par incertitude (une sélection aléatoire reste présentable), puis le screening côté recruteur, qui se raconte alors comme une réutilisation annoncée du moteur de scoring.

Ne sacrifiez jamais le vérificateur de véracité, la calibration du juge ni l'audit de biais : ce sont les trois briques qui font la différence avec un projet de niveau licence, et elles coûtent chacune moins de deux jours.

## 12. Références

### 12.1 À lire avant de commencer

| Référence | Ce qu'elle apporte au projet |
| --- | --- |
| Zheng et al., [*Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena*](https://arxiv.org/abs/2306.05685), NeurIPS 2023 | **La référence fondatrice du pilier 4** : protocole pairwise, biais de position, de verbosité et d'auto-préférence, accord juge-humain |
| Settles, *Active Learning Literature Survey*, 2009 | L'échantillonnage par incertitude qui sélectionne les cas relus par l'humain |
| Singh et Joachims, *Fairness of Exposure in Rankings*, 2018 | Le critère d'équité adapté à un classement plutôt qu'à une classification |
| Burges, *From RankNet to LambdaRank to LambdaMART*, 2010 | Pourquoi LambdaMART optimise directement le NDCG |
| Järvelin et Kekäläinen, *Cumulated Gain-Based Evaluation of IR Techniques*, 2002 | La définition du NDCG |
| Chen et al., *BGE-M3*, 2024 | Récupération dense, creuse et multi-vecteurs dans un seul modèle |
| Zhang et al., [*SkillSpan*](https://arxiv.org/abs/2204.12811), NAACL 2022 | Le jeu d'extraction de compétences, 14,5 K phrases annotées |
| EPFL, [*Rethinking Skill Extraction with LLMs*](https://arxiv.org/abs/2402.03832), 2024 | LLM contre modèles supervisés sur six jeux uniformisés |

### 12.2 Sources réglementaires et données

Pages consultées le 11 octobre 2026. Les classements de modèles bougent de mois en mois : revérifiez les scores d'embeddings et de LLM au moment de figer la stack.

| Source | Ce qu'elle apporte |
| --- | --- |
| [ESCO v1.2.1](https://esco.ec.europa.eu/es/node/563) | Publication de la version mineure en décembre 2025 |
| [ESCO — volumétrie v1.2](https://esco.ec.europa.eu/system/files/2024-05/V1.2%20Launch%20-%20ESCO%20SEC%20combined%20-%20final%20clean.pdf) | \~13 939 concepts de compétences et connaissances |
| [AI Act et recrutement](https://artificialintelligenceact.eu/what-the-act-means-for-staffing-businesses/) | Obligations des déployeurs, annexe III point 4 |
| [Report des obligations haut risque](https://minthcm.org/ai-act-deadline-extension-confirmed-new-timeline-for-hr-recruitment-systems/) | Glissement au 2 décembre 2027, article 50 inchangé |
| [Digital Omnibus, vote du 16 juin 2026](https://remoteworkeurope.eu/news/2026/eu-digital-omnibus-ai-employment-rules-delay-december-2027) | Confirmation du report par le Parlement européen |
| [JobHop v2](https://arxiv.org/abs/2607.11715) | 355 315 trajectoires de carrière codées ESCO |
| [CareerCorpus](https://data.mendeley.com/datasets/wzzwn37gmd/1) | 302 CV annotés en double, CC-BY-4.0 |
| [Classement MTEB](https://huggingface.co/spaces/mteb/leaderboard) | À consulter en direct avant de figer le choix d'encodeur |
| [LangGraph face à LlamaIndex](https://metavert.io/compare/langgraph-vs-llamaindex) | Version 1.0 en octobre 2025, modèle de graphe d'états |
