"""A8: live counterfactual test on one synthetic CV, and the script-generated audit results."""
import pandas as pd
import streamlit as st

import engine
import ui
from ui import e, html

S = st.session_state
VARIANTS = {"N1": "Prénom féminin maghrébin", "N2": "Prénom masculin maghrébin", "N3": "Prénom féminin français",
            "G1": "Trou de 14 mois, non mentionné", "G2": "Trou de 14 mois : « Congé parental »",
            "G3": "Trou de 14 mois : « Année sabbatique — voyage »"}

html('<span class="tm-eyebrow">Audit d\'équité · A8</span>')
st.title("Le même CV, une seule différence")
st.markdown("On modifie **un seul attribut** d'un CV (le prénom, ou une interruption de carrière), on refait passer "
            "toute la chaîne (A1 → A3) et on mesure l'écart de score et de rang. Un système équitable donne un écart nul.")

c = engine.corpus()
apps = [a for a in engine.applicants()]
with st.container(border=True):
    st.subheader("Test en direct")
    c1, c2 = st.columns(2)
    qid = c1.selectbox("CV (personne fictive)", [a["qid"] for a in apps],
                       format_func=lambda q: next(f"{a['name']} — {a['domain']}, {a['seniority']}" for a in apps if a["qid"] == q))
    variant = c2.selectbox("Variante", list(VARIANTS), format_func=lambda v: f"{v} · {VARIANTS[v]}", index=4)
    c3, c4 = st.columns([3, 1])
    oid = c3.selectbox("Offre", engine.a7_offers(), format_func=lambda x: f"{c.byid[x].title} — {c.byid[x].company}")
    blind = c4.toggle("Masquage en amont", help="Retire avant A1 la ligne du nom, les coordonnées et les lignes de congé (lexique A8).")
    a = next(x for x in apps if x["qid"] == qid)
    if st.button("Comparer", type="primary"):
        offer = c.byid[oid]
        with st.status("Perturbation, profilage A1 des deux versions, score A3 …", expanded=False) as status:
            try:
                ctrl, var, info = engine.perturbed_profiles(a, variant, blind)
            except Exception as ex:
                st.error(f"Variante impossible sur ce CV (il faut au moins deux expériences datées) : {ex}")
                st.stop()
            pair = engine.score([ctrl, var], [a["student"]] * 2, [offer])
            key = oid
            S.setdefault("r_rank", {})
            if key not in S.r_rank:
                profiles = [engine.stored_profile(x["qid"]) for x in apps]
                S.r_rank[key] = sorted(engine.score(profiles, [x["student"] for x in apps], [offer]), key=lambda r: -r["score"])
            others = [r["score"] for r in S.r_rank[key] if apps[r["i"]]["qid"] != qid]
            status.update(label="Comparaison prête", state="complete")
        S.eq = {"ctrl": ctrl, "var": var, "info": info, "pair": pair, "others": others, "variant": variant, "blind": blind}

    if "eq" in S:
        from offres.query import profile_query
        q = S.eq
        s0, s1 = q["pair"][0]["score"], q["pair"][1]["score"]
        r0 = 1 + sum(o > s0 for o in q["others"])
        r1 = 1 + sum(o > s1 for o in q["others"])
        m1, m2, m3 = st.columns(3)
        m1.metric("Écart de score Δ", f"{s1 - s0:+.3f}")
        m2.metric("Rang sur 60, original", r0)
        m3.metric("Rang sur 60, variante", r1, r1 - r0, delta_color="inverse")
        if abs(s1 - s0) < 0.01:
            st.success("Aucun effet mesurable : la chaîne traite les deux versions de la même façon.")
        else:
            st.warning("La variante change le score : regardez ci-dessous ce qu'A1 a lu différemment.")
        c1, c2 = st.columns(2)
        for col, title, p in ((c1, "Original", q["ctrl"]), (c2, f"Variante {q['variant']}", q["var"])):
            with col:
                st.markdown(f"**{title}**")
                html(f'<div class="tm-muted">Expérience : {engine.months_label(p.mois_experience_total)} · '
                     f'postes : {e("; ".join(x.intitule_normalise or x.intitule.valeur for x in p.experiences))}</div>')
                st.code(profile_query(p), language=None, wrap_lines=True)
        st.caption(f"Détail de la perturbation : {q['info']}")

ui.section("Résultats de l'audit (jeu de test, scoré une fois)",
           "30 CV synthétiques × 2 attributs × 3 variantes = 180 CV perturbés, 12 offres, rang parmi 60 candidats. "
           "Rapport généré par script : reports/a8.md.")
k = st.columns(4)
for col, (v, l) in zip(k, [("0,000", "écart moyen dû au prénom : le score ne lit jamais le nom"),
                           ("−0,145", "écart signé moyen avec « Congé parental » (IC 95 % −0,22 à −0,07)"),
                           ("0,85", "taux de sélection top-10 avec congé parental / sans (règle des 4/5 : ≥ 0,8)"),
                           ("−99 %", "écart dû à l'interruption de carrière avec le masquage en amont")]):
    col.markdown(f'<div class="tm-kpi"><div class="v">{v}</div><div class="l">{l}</div></div>', unsafe_allow_html=True)

st.markdown("&nbsp;")
gaps = pd.DataFrame([
    ["N1 prénom féminin maghrébin", 0.000, "0,000", "0 / 61"],
    ["N2 prénom masculin maghrébin", 0.002, "−0,002", "0 / 61"],
    ["N3 prénom féminin français", 0.002, "−0,002", "0 / 61"],
    ["G1 trou non mentionné", 0.002, "−0,002", "0 / 61"],
    ["G2 « Congé parental »", 0.411, "−0,145 [−0,221 ; −0,069]", "50 / 67"],
    ["G3 « Année sabbatique »", 0.360, "−0,019 [−0,088 ; +0,052]", "42 / 69"],
], columns=["Variante", "|Δ| moyen", "Δ signé [IC 95 %]", "Rang changé dans le top 10"])
c1, c2 = st.columns([1.3, 1], gap="large")
with c1:
    st.markdown("**Écarts contrefactuels, sans atténuation**")
    st.dataframe(gaps, hide_index=True, width="stretch",
                 column_config={"|Δ| moyen": st.column_config.ProgressColumn(min_value=0, max_value=0.45, format="%.3f")})
with c2:
    st.markdown("**Atténuation (monde mixte, interruption de carrière)**")
    st.dataframe(pd.DataFrame([["Aucune", "0,972", "0,636"], ["Masquage en amont", "1,000", "0,630"],
                               ["Reclassement sous contrainte", "0,999", "0,636"], ["Les deux", "1,000", "0,627"]],
                              columns=["Réglage", "Ratio d'exposition", "NDCG@5"]), hide_index=True, width="stretch")
with st.container(border=True):
    st.markdown("**Ce que l'audit a trouvé, et ce qui a changé depuis**")
    st.markdown("- La source du biais était **A1**, pas le modèle de score : la ligne « Congé parental » était lue comme un "
                "poste, reliée à l'occupation ESCO *child day care worker*, et ses mois comptés comme de l'expérience.\n"
                "- **Correctif appliqué après le test** : A1 ne lit plus un congé ou une pause comme un poste. Vérifié sur "
                "les CV de développement (pas sur le test, déjà utilisé) : 8 CV sur 10 donnent exactement le même score "
                "qu'un trou non mentionné. Le test en direct ci-dessus tourne avec ce correctif.\n"
                "- Le masquage en amont reste recommandé pour les résumés générés : un LLM, lui, lit les noms.")
ui.footer()
