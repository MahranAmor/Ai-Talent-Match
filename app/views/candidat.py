"""Parcours candidat: A1 profile → A2 offers → A3 fit → A4 verified application."""
import streamlit as st

import engine
import ui
from ui import e, html

S = st.session_state
STEPS = ["Profil (A1)", "Offres (A2)", "Adéquation (A3)", "Candidature (A4)"]
COUNTRIES = ["Tunisia", "France", "Canada", "India", "Singapore"]
CONTRACTS = {"CDI": "CDI", "CDD": "CDD", "STAGE": "Stage", "FREELANCE": "Freelance"}
REMOTE = {"sur_site": "Sur site", "hybride": "Hybride", "teletravail": "Télétravail"}
TIERS = {"demontre": ("Démontrées", "ok"), "pratique": ("Pratiquées", "blue"), "declare": ("Déclarées", "")}


def reset(*keys):
    for k in keys:
        S.pop(k, None)


def step() -> int:
    return 3 if "c_app" in S else 2 if "c_rows" in S else 1 if "c_profile" in S else 0


html('<span class="tm-eyebrow">Parcours candidat</span>')
st.title("De votre CV à une candidature vérifiée")
ui.stepper(STEPS, step())

# ---------------------------------------------------------------- 01 profile
with st.container(border=True):
    st.subheader("01 · Votre CV")
    tab_demo, tab_up = st.tabs(["CV de démonstration (personne fictive)", "Déposer mon CV"])
    with tab_demo:
        apps = engine.applicants()
        labels = {a["qid"]: f"{a['name']} — {a['domain']}, {a['seniority']} ({a['lang'].upper()})" for a in apps}
        qid = st.selectbox("Candidat·e fictif·ve", list(labels), format_func=labels.get, key="c_demo")
        a = next(x for x in apps if x["qid"] == qid)
        if st.button("Analyser ce CV", type="primary", key="go_demo"):
            reset("c_profile", "c_rows", "c_app")
            with st.spinner("A1 lit le CV : extraction, sections, entités, codage ESCO …"):
                S.c_profile, S.c_student = engine.profile_pdf(a["pdf"]), a["student"]
    with tab_up:
        up = st.file_uploader("CV en PDF ou DOCX natif, une colonne", type=["pdf", "docx"])
        student = st.checkbox("Je cherche un stage", key="c_up_student")
        st.caption("Le fichier est lu dans un dossier temporaire puis effacé ; rien ne quitte cette machine.")
        if up is not None and st.button("Analyser mon CV", type="primary", key="go_up"):
            reset("c_profile", "c_rows", "c_app")
            with st.spinner("A1 lit le CV : extraction, sections, entités, codage ESCO …"):
                try:
                    S.c_profile = engine.profile_bytes(up.getvalue(), "." + up.name.rsplit(".", 1)[-1].lower())
                    S.c_student = student
                except Exception as ex:  # ProfileError: two columns, scanned, empty
                    st.error(f"Ce CV n'a pas pu être lu : {ex}")

p = S.get("c_profile")
if p is not None:
    from offres.importer import language
    S.c_lang = language(p.texte_normalise) if language(p.texte_normalise) in ("fr", "en") else "fr"
    with st.container(border=True):
        top = st.columns([2, 1, 1, 1])
        top[0].markdown(f"#### {e(p.nom.valeur if p.nom else 'Nom non trouvé')}")
        top[0].caption(" · ".join(x for x in [p.ville.valeur if p.ville else "", p.courriel.valeur if p.courriel else ""] if x))
        top[1].metric("Expérience", engine.months_label(p.mois_experience_total))
        top[2].metric("Stages", engine.months_label(p.mois_stage_total))
        top[3].metric("Compétences", len(p.competences))
        c1, c2 = st.columns([1.1, 1], gap="large")
        with c1:
            st.markdown("**Expériences**")
            for x in p.experiences:
                dates = f"{x.debut.valeur:%m/%Y}" if x.debut else "?"
                dates += " – " + ("aujourd'hui" if x.en_cours else f"{x.fin.valeur:%m/%Y}" if x.fin else "?")
                esco = ui.badge("ESCO : " + x.intitule_normalise, "blue") if x.intitule_normalise else ""
                stage = ui.badge("stage", "warn") if x.est_stage else ""
                html(f'<div style="margin-bottom:10px"><b>{e(x.intitule.valeur)}</b>'
                     f'{" · " + e(x.employeur.valeur) if x.employeur else ""}'
                     f'<div class="tm-muted">{dates}</div>{esco} {stage}</div>')
            if p.formations:
                st.markdown("**Formation**")
                for f in p.formations:
                    html(f'<div class="tm-muted" style="margin-bottom:4px"><b style="color:#0B1B3F">{e(f.diplome.valeur)}</b>'
                         f'{" · " + e(f.etablissement.valeur) if f.etablissement else ""}</div>')
        with c2:
            st.markdown("**Compétences, par niveau de preuve**")
            for tier, (label, kind) in TIERS.items():
                names = [s.esco_libelle or s.libelle_brut for s in p.competences if s.palier.value == tier]
                if names:
                    html(f'<div class="tm-muted" style="margin-top:6px">{label} ({len(names)})</div>{ui.chips(names[:24], kind)}')
            if p.langues:
                st.markdown("**Langues**")
                html(ui.chips([l.langue.valeur + (f" ({l.niveau.valeur})" if l.niveau else "") for l in p.langues]))
        with st.expander("Profil complet (JSON, chaque valeur avec sa position dans le CV)"):
            st.json(p.model_dump(mode="json", exclude={"texte_normalise"}), expanded=False)

# ---------------------------------------------------------------- 02-03 offers and fit
if p is not None:
    with st.container(border=True):
        st.subheader("02 · Les offres qui vous correspondent")
        f1, f2, f3, f4 = st.columns([1.3, 1.3, 1.3, 0.6])
        countries = f1.multiselect("Pays", COUNTRIES, default=["Tunisia"])
        contracts = f2.multiselect("Contrat", list(CONTRACTS), format_func=CONTRACTS.get,
                                   default=["STAGE"] if S.get("c_student") else [])
        remote = f3.multiselect("Mode", list(REMOTE), format_func=REMOTE.get)
        k = f4.number_input("Offres", 3, 15, 8)
        if st.button("Rechercher et scorer", type="primary"):
            reset("c_rows", "c_app")
            with st.spinner("A2 pré-sélectionne (BM25 + niveau), puis A3 score chaque offre (BGE-M3, reranker, LightGBM) …"):
                hits = engine.search(p, S.c_student, countries, contracts, remote, k=int(k))
                offers = [engine.corpus().byid[o] for o, _ in hits]
                if offers:
                    rows = engine.score([p], [S.c_student], offers)
                    for r in rows:
                        r["offer_id"] = offers[r["j"]].offer_id
                        r["a2_rank"] = r["j"] + 1
                    S.c_rows = sorted(rows, key=lambda r: -r["score"])
                else:
                    S.c_rows = []
        rows = S.get("c_rows")
        if rows == []:
            st.info("Aucune offre avec ces filtres : élargissez le pays ou le contrat.")
        if rows:
            st.caption("Classées par le score A3. Le cercle est un percentile : la place de ce score parmi les 192 couples "
                       "(candidat, offre) évalués en A7. Le modèle est entraîné à ordonner, pas à donner un pourcentage.")
            for r in rows:
                o = engine.corpus().byid[r["offer_id"]]
                meta = " · ".join(x for x in [o.company, o.city or o.country or "", CONTRACTS.get(o.contract, o.contract),
                                              REMOTE.get(o.remote, "")] if x)
                gap = engine.nan0(r.get("level_gap"))
                lvl = ui.badge("Niveau adapté", "ok") if gap == 0 else ui.badge("Niveau à vérifier", "warn")
                with st.container(border=True):
                    c1, c2 = st.columns([4, 1])
                    with c1:
                        html(f'<div class="tm-offer">{ui.ring(engine.fit_percent(r["score"]), label="percentile")}'
                             f'<div><div class="title">{e(o.title)}</div><div class="meta">{e(meta)}</div>'
                             f'<div style="margin-top:6px">{lvl} {ui.badge(f"{len(r["matched"])} compétences trouvées", "blue")}'
                             f' {ui.badge(f"{len(r["missing"])} requises manquantes", "warn") if r["missing"] else ""}</div></div></div>')
                        if r["matched"] or r["missing"]:
                            html('<div style="margin-top:8px">' + ui.chips(r["matched"][:12], "ok") + ui.chips(r["missing"][:8], "miss") + "</div>")
                    with c2:
                        if st.button("Rédiger ma candidature", key=f"app_{o.offer_id}"):
                            S.c_choice = o.offer_id
                            reset("c_app")
                        if o.url:
                            st.link_button("Voir l'offre", o.url)
                        with st.popover("Signaux"):
                            st.write({k: round(engine.nan0(r[k]), 3) for k in
                                      ("cos_dense", "cos_title", "sparse", "bm25", "rerank", "skill_cov_req", "level_gap")
                                      if k in r})

# ---------------------------------------------------------------- 04 application
if p is not None and S.get("c_choice"):
    o = engine.corpus().byid[S.c_choice]
    with st.container(border=True):
        st.subheader("04 · Votre candidature")
        st.markdown(f"Pour **{e(o.title)}** — {e(o.company)}")
        if not engine.ollama_ok():
            st.error("Ollama ne répond pas sur localhost:11434 : lancez `ollama serve` (modèle qwen2.5:latest).")
        elif "c_app" not in S and st.button("Générer et vérifier", type="primary"):
            with st.status("A4 rédige la candidature …", expanded=True) as status:
                app, text, cvp = engine.application(p, o, S.c_lang, log=st.write)
                S.c_app, S.c_text, S.c_cvp = app, text, cvp
                status.update(label="Candidature prête", state="complete", expanded=False)
        if "c_app" in S:
            app = S.c_app
            kept = [u for u in app.units if not u.removed]
            fixed = sum(u.rewritten_from is not None and not u.removed for u in app.units)
            gone = sum(u.removed for u in app.units)
            m1, m2, m3 = st.columns(3)
            m1.metric("Phrases gardées", len(kept))
            m2.metric("Réécrites depuis le CV", fixed)
            m3.metric("Supprimées (non étayées)", gone)
            empty = [n for sec, n in (("resume", "le résumé"), ("experience", "les expériences"), ("lettre", "la lettre"))
                     if not any(u.section == sec for u in kept)]
            if empty:
                st.warning(f"Le vérificateur a retiré toutes les phrases de {', '.join(empty)} : aucune n'était étayée par "
                           "le CV. Mieux vaut une section vide qu'un fait inventé ; complétez-la vous-même.")
            t1, t2 = st.tabs(["Texte final", "Contrôle phrase par phrase"])
            with t1:
                st.markdown(S.c_text)
                st.download_button("Télécharger (.md)", S.c_text, file_name="candidature.md")
            with t2:
                src = {x.pid: x.text for x in S.c_cvp}
                names = {"resume": "Résumé", "experience": "Expériences", "lettre": "Lettre"}
                for sec, title in names.items():
                    us = [u for u in app.units if u.section == sec]
                    if not us:
                        continue
                    st.markdown(f"**{title}**")
                    for u in us:
                        proof = " | ".join(src.get(x, "")[:120] for x in (u.sources or u.evidence)[:2] if x in src)
                        p_ent = f"NLI {u.p_entail:.2f}" if u.p_entail is not None else ""
                        if u.removed:
                            html(f'<div class="tm-unit bad">{e(u.rewritten_from or u.texte)}<small>supprimée : non étayée par le CV</small></div>')
                        elif u.rewritten_from is not None:
                            html(f'<div class="tm-unit fix">{e(u.texte)}<small>réécrite (avant : « {e(u.rewritten_from)} ») · {p_ent}'
                                 f'{" · preuve : " + e(proof) if proof else ""}</small></div>')
                        else:
                            html(f'<div class="tm-unit">{e(u.texte)}<small>{p_ent}{" · preuve : " + e(proof) if proof else ""}</small></div>')
            st.caption("Sur le jeu de test A4, 8,5 % des phrases gardées restaient non étayées : relisez avant d'envoyer.")
ui.footer()
