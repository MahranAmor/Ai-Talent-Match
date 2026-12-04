"""Parcours recruteur: A6 inclusive offer → A7 explained ranking of the applicants."""
import re

import streamlit as st

import engine
import ui
from ui import e, html

S = st.session_state
CONTRACTS = {"CDI": "CDI", "CDD": "CDD", "STAGE": "Stage", "FREELANCE": "Freelance"}
REMOTE = {"sur_site": "Sur site", "hybride": "Hybride", "teletravail": "Télétravail"}
SENIORITY = ["Internship", "Entry level", "Associate", "Mid-Senior level", "Director"]
FACT = {"title": "Intitulé", "contract": "Contrat", "city": "Lieu", "skill": "Compétence"}
REASON = {"empty": "aucune proposition", "agentic term kept": "terme genré conservé", "meaning changed": "sens modifié",
          "language changed": "langue changée"}

html('<span class="tm-eyebrow">Parcours recruteur</span>')
st.title("Une offre inclusive, un tri expliqué")
t_offer, t_rank = st.tabs(["01 · Rédiger l'offre (A6)", "02 · Trier les candidats (A7)"])


def highlight(text: str, terms: list[str]) -> str:
    out = e(text)
    for t in sorted(set(terms), key=len, reverse=True):
        out = re.sub(re.escape(e(t)), lambda m: f'<mark class="g">{m.group()}</mark>', out, flags=re.I)
    return out


def show_rewrite(rec: dict, final_label: str) -> None:
    sm = rec["summary"]
    m1, m2, m3 = st.columns(3)
    m1.metric("Termes genrés « agentiques »", sm["after"]["agentic"], sm["after"]["agentic"] - sm["before"]["agentic"],
              delta_color="inverse")
    m2.metric("Densité / 1 000 mots", f"{sm['after']['density']:.1f}", f"{sm['after']['density'] - sm['before']['density']:.1f}",
              delta_color="inverse")
    acc = sum(it["accepted"] for it in rec["items"])
    m3.metric("Propositions acceptées", f"{acc} / {len(rec['items'])}")
    c1, c2 = st.columns([1, 1], gap="large")
    with c1:
        st.markdown(f"**{final_label}**")
        st.markdown(rec["rewritten"])
    with c2:
        st.markdown("**Phrase par phrase**")
        if not rec["items"]:
            st.success("Aucun terme genré détecté : rien à réécrire.")
        for it in rec["items"]:
            ok = it["accepted"]
            why = ", ".join(REASON.get(r.split(":")[0], r) for r in it["reasons"])
            html(f'<div class="tm-card" style="padding:12px 14px;margin-bottom:8px">'
                 f'<div class="tm-diff"><del>{highlight(it["original"], it["terms"])}</del></div>'
                 f'<div class="tm-diff" style="margin-top:4px">{"<ins>" + e(it["proposal"]) + "</ins>" if it["proposal"] else "—"}</div>'
                 f'<div style="margin-top:6px">{ui.badge("acceptée", "ok") if ok else ui.badge("refusée : " + why, "bad")}'
                 f'{" " + ui.badge(f"NLI {it["p_fwd"]:.2f}", "blue") if it.get("p_fwd") is not None else ""}</div></div>')


# ---------------------------------------------------------------- A6
with t_offer:
    mode = st.radio("Point de départ", ["Depuis un brief", "Réécrire une offre existante"], horizontal=True)
    if not engine.ollama_ok():
        st.error("Ollama ne répond pas sur localhost:11434 : lancez `ollama serve` (modèle qwen2.5:latest).")
    if mode == "Depuis un brief":
        with st.form("brief"):
            c1, c2, c3 = st.columns(3)
            title = c1.text_input("Intitulé du poste", "Data Engineer")
            lang = c2.selectbox("Langue de l'offre", ["fr", "en"], format_func={"fr": "Français", "en": "Anglais"}.get)
            contract = c3.selectbox("Contrat", list(CONTRACTS), format_func=CONTRACTS.get)
            c4, c5, c6 = st.columns(3)
            city = c4.text_input("Ville", "Tunis")
            remote = c5.selectbox("Mode de travail", list(REMOTE), format_func=REMOTE.get, index=1)
            seniority = c6.selectbox("Niveau", SENIORITY, index=1)
            skills = st.text_input("Compétences clés (5 au plus, séparées par des virgules)", "Python, SQL, Apache Airflow, Spark, Docker")
            company = st.text_input("Entreprise (affichage seulement)", "Votre entreprise")
            go = st.form_submit_button("Rédiger l'offre", type="primary")
        if go:
            from profileur.entities import _key
            from redacteur.draft import SENIORITY as SEN, title_core
            sk = [s.strip() for s in skills.split(",") if s.strip()][:5]
            b = {"offer_id": "demo-offer", "language": lang, "title": title_core(title), "contract": contract,
                 "city": city or None, "remote": remote, "seniority": SEN[lang].get(seniority),
                 "skills": [{"text": s, "keys": [_key(s)]} for s in sk]}
            with st.status("A6 rédige l'offre …", expanded=True) as status:
                rec = engine.draft_offer(b, log=st.write)
                status.update(label="Offre prête", state="complete", expanded=False)
            S.r_draft = {"brief": b, "rec": rec, "company": company}
        if "r_draft" in S:
            d = S.r_draft
            facts = d["rec"]["facts"]
            st.markdown("**Faits du brief présents dans l'offre finale**")
            html("".join(ui.chips([f"{FACT[f['fact']]} : {f['value']}"], "ok" if f["ok"] else "miss") for f in facts))
            show_rewrite(d["rec"], "Offre finale (après réécriture inclusive)")
            with st.expander("Brouillon avant réécriture"):
                st.markdown(d["rec"]["text"])
            if st.button("Utiliser cette offre pour trier les candidats →", type="primary"):
                b = d["brief"]
                S.r_custom = engine.make_offer(b["title"], d["company"], d["rec"]["rewritten"], b["language"],
                                               b["contract"], b["city"], b["remote"])
                st.success("Offre retenue : ouvrez l'onglet « 02 · Trier les candidats ».")
    else:
        c = engine.corpus()
        src = st.radio("Texte", ["Une offre du corpus", "Coller un texte"], horizontal=True)
        if src == "Une offre du corpus":
            ids = engine.a7_offers()
            oid = st.selectbox("Offre", ids, format_func=lambda x: f"{c.byid[x].title} — {c.byid[x].company}")
            o = c.byid[oid]
            text, lang = o.description, o.language if o.language in ("fr", "en") else "fr"
            with st.expander("Texte original"):
                st.text(text[:6000])
        else:
            text = st.text_area("Texte de l'offre", height=240)
            lang = st.selectbox("Langue", ["fr", "en"], format_func={"fr": "Français", "en": "Anglais"}.get)
        if st.button("Réécrire de façon inclusive", type="primary", disabled=not text.strip()):
            with st.status("A6 réécrit l'offre …", expanded=True) as status:
                S.r_rw = engine.rewrite_offer(text, lang, log=st.write)
                status.update(label="Réécriture prête", state="complete", expanded=False)
        if "r_rw" in S:
            show_rewrite(S.r_rw, "Texte réécrit")

# ---------------------------------------------------------------- A7
with t_rank:
    c = engine.corpus()
    opts = (["custom"] if "r_custom" in S else []) + engine.a7_offers()
    label = lambda x: ("★ Offre rédigée à l'étape 01 : " + S.r_custom.title) if x == "custom" else \
        f"{c.byid[x].title} — {c.byid[x].company}"  # noqa: E731
    c1, c2 = st.columns([3, 1])
    oid = c1.selectbox("Offre", opts, format_func=label)
    blind = c2.toggle("CV anonymes", value=True, help="Masque les noms à l'écran. Le score A3 ne lit jamais le nom ni les coordonnées.")
    offer = S.r_custom if oid == "custom" else c.byid[oid]
    apps = engine.applicants()
    st.caption(f"Candidats : les {len(apps)} CV synthétiques de l'évaluation A7 (personnes fictives), "
               "tous classés pour cette offre.")
    key = oid if oid != "custom" else "custom:" + str(hash(offer.description))
    S.setdefault("r_rank", {})
    if key not in S.r_rank and st.button(f"Classer les {len(apps)} candidats", type="primary"):
        with st.spinner("A7 : signaux A3 pour chaque candidat (BGE-M3, BM25, reranker, compétences, niveau), puis LightGBM …"):
            profiles = [engine.stored_profile(a["qid"]) for a in apps]
            rows = engine.score(profiles, [a["student"] for a in apps], [offer])
            S.r_rank[key] = sorted(rows, key=lambda r: -r["score"])
    rows = S.r_rank.get(key)
    if rows:
        top = st.slider("Afficher les premiers", 5, len(rows), 10)
        for rank, r in enumerate(rows[:top], 1):
            a = apps[r["i"]]
            who = f"Candidat·e {a['qid'][2:]}" if blind else a["name"]
            gap = engine.nan0(r.get("level_gap"))
            with st.container(border=True):
                c1, c2 = st.columns([4, 1.2])
                with c1:
                    lvl = ui.badge("Niveau adapté", "ok") if gap == 0 else ui.badge(f"Écart de niveau : {gap:+.0f}", "warn")
                    html(f'<div class="tm-offer">{ui.ring(engine.fit_percent(r["score"]), 70, "percentile")}'
                         f'<div><div class="title">#{rank} · {e(who)}</div>'
                         f'<div class="meta">{e(a["domain"])} · {e(a["seniority"])} · {engine.months_label(a["months"])} d\'expérience</div>'
                         f'<div style="margin-top:6px">{lvl} {ui.badge(f"{len(r["matched"])} compétences de l’offre", "blue")}'
                         f' {ui.badge(f"{len(r["missing"])} requises manquantes", "warn") if r["missing"] else ""}</div></div></div>')
                    html('<div style="margin-top:8px">' + ui.chips(r["matched"][:10], "ok") + ui.chips(r["missing"][:6], "miss") + "</div>")
                    sk = f"sum_{key}_{a['qid']}"
                    if sk in S:
                        text, units = S[sk]
                        html(f'<div class="tm-card" style="margin-top:8px;padding:12px 16px"><b>Résumé vérifié</b><br>{e(text) or "—"}'
                             f'<div class="tm-muted" style="margin-top:4px">{sum(u.supported for u in units)} / {len(units)} '
                             f'phrases gardées par le vérificateur NLI</div></div>')
                with c2:
                    if rank <= 5 and sk not in S and st.button("Résumé vérifié", key="b" + sk, disabled=not engine.ollama_ok()):
                        with st.spinner("Résumé depuis les passages du CV (sans le nom), puis vérification NLI …"):
                            S[sk] = engine.summary(engine.stored_profile(a["qid"]), offer)
                        st.rerun()
        st.caption("Le percentile situe le score parmi les 192 couples évalués en A7. Sur le test A7, ce classement "
                   "a un NDCG@5 de 0,63 et un ρ de Spearman de 0,33 contre les notes de référence : à utiliser comme aide, "
                   "pas comme décision.")
ui.footer()
