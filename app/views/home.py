import streamlit as st

import ui
from ui import html

left, right = st.columns([1.15, 1], gap="large")
with left:
    html("""
<div class="tm-hero">
  <span class="tm-eyebrow">Copilote de recrutement bidirectionnel</span>
  <div class="tm-h1">Des candidatures <em>vraies</em>,<br>des classements <em>équitables</em>.</div>
  <div class="tm-sub">TalentMatch lit un CV, trouve les offres qui lui correspondent, explique l'écart et rédige une
  candidature dont chaque phrase est vérifiée contre le CV. Côté recruteur : une offre inclusive, un tri expliqué
  des candidats et un audit de biais mesuré.</div>
  <div class="tm-trust"><b>100 % local</b> · aucun CV envoyé à un service externe · chaque chiffre renvoie à un rapport du dépôt</div>
</div>""")
    c1, c2 = st.columns(2)
    c1.page_link("views/candidat.py", label="Je suis candidat·e", icon=":material/arrow_forward:")
    c2.page_link("views/recruteur.py", label="Je recrute", icon=":material/arrow_forward:")

with right:
    html(f"""
<div class="tm-card" style="margin-top:6px">
  <div class="tm-muted" style="margin-bottom:10px">Aperçu d'un rapport d'adéquation</div>
  <div class="tm-offer">{ui.ring(78)}
    <div><div class="title">Data Engineer — Spark / Airflow</div>
    <div class="meta">CDI · Tunis · hybride · niveau junior</div>
    <div style="margin-top:6px">{ui.badge("Niveau adapté", "ok")} {ui.badge("3 compétences à combler", "warn")}</div></div>
  </div>
  <div style="margin-top:16px">
    {ui.bar("Compétences requises trouvées", 0.7, "7 / 10")}
    {ui.bar("Proximité sémantique (BGE-M3)", 0.62, "0,62")}
    {ui.bar("Phrases de la candidature étayées par le CV", 0.92, "vérifiées par NLI")}
  </div>
  <div style="margin-top:6px">{ui.chips(["Python", "SQL", "Airflow", "Spark"], "ok")}{ui.chips(["Kafka", "dbt"], "miss")}</div>
  <div class="tm-muted" style="margin-top:10px;font-size:.78rem">Illustration : les vrais rapports se calculent dans le parcours.</div>
</div>""")

ui.section("Comment ça marche", "Deux parcours, sept agents, une seule chaîne de modèles locaux.")
html('<div class="tm-muted" style="font-weight:700;margin-bottom:6px">PARCOURS CANDIDAT</div>')
cols = st.columns(4)
steps = [("01", "Profil", "Le CV (PDF ou DOCX) devient un profil codé ESCO ; chaque valeur garde sa source dans le texte.", "A1 · Profileur"),
         ("02", "Offres", "Pré-sélection BM25 + niveau sur 600 offres réelles, avec vos filtres.", "A2 · Recherche"),
         ("03", "Adéquation", "Score LightGBM sur 14 signaux, compétences trouvées et manquantes.", "A3 · Scoring"),
         ("04", "Candidature", "Résumé, puces et lettre ; chaque phrase est vérifiée contre le CV.", "A4 · Rédaction")]
for c, (n, t, d, a) in zip(cols, steps):
    c.markdown(f'<div class="tm-step"><div class="n">{n}</div><div class="t">{t}</div><div class="d">{d}</div>'
               f'<span class="a">{a}</span></div>', unsafe_allow_html=True)
html('<div class="tm-muted" style="font-weight:700;margin:18px 0 6px">PARCOURS RECRUTEUR</div>')
cols = st.columns(3)
steps = [("01", "Offre inclusive", "Rédaction depuis un brief, puis réécriture des termes genrés sans perdre une compétence.", "A6 · Rédacteur"),
         ("02", "Tri des candidats", "Classement expliqué, résumés vérifiés, mode « CV anonymes ».", "A7 · Présélection"),
         ("03", "Audit d'équité", "Variantes contrefactuelles (prénom, interruption de carrière) et écart de score mesuré.", "A8 · Biais")]
for c, (n, t, d, a) in zip(cols, steps):
    c.markdown(f'<div class="tm-step"><div class="n">{n}</div><div class="t">{t}</div><div class="d">{d}</div>'
               f'<span class="a">{a}</span></div>', unsafe_allow_html=True)

ui.section("Ce qui a été mesuré", "Jeux de test tenus à l'écart et ouverts une seule fois. Les cibles manquées sont affichées comme telles.")
kpis = [("A4", "−75 %", "phrases non étayées : 34,2 % (CV entier, texte libre) → 8,5 % (RAG + schéma + NLI) (cible ≤ 2 % manquée)"),
        ("A6", "−47 %", "densité de termes genrés après réécriture (cible −50 %) ; 97,8 % des faits du brief gardés"),
        ("A7", "0,63", "NDCG@5 du tri, meilleur que cosinus et BM25 ; ρ de Spearman 0,33 (cible 0,6 manquée)"),
        ("A8", "−99 %", "écart de score dû à une interruption de carrière, avec le masquage (cible −50 % atteinte)")]
cols = st.columns(4)
for c, (a, v, l) in zip(cols, kpis):
    c.markdown(f'<div class="tm-kpi"><div class="agent">{a}</div><div class="v">{v}</div><div class="l">{l}</div></div>',
               unsafe_allow_html=True)

ui.section("Questions fréquentes")
with st.expander("Mon CV est-il envoyé quelque part ?"):
    st.write("Non. Le CV est lu dans un dossier temporaire effacé aussitôt ; les modèles (segmentation, NER, BGE-M3, "
             "LightGBM, Qwen 2.5 via Ollama) tournent sur cette machine.")
with st.expander("La candidature peut-elle inventer des faits ?"):
    st.write("Le modèle ne voit que des passages du CV et doit citer leur identifiant. Un vérificateur NLI relit chaque "
             "phrase : une phrase non étayée est réécrite une fois depuis les preuves, puis supprimée si elle échoue encore. "
             "Sur le jeu de test, 8,5 % des phrases gardées restaient non étayées : relisez avant d'envoyer.")
with st.expander("Comment le tri évite-t-il les biais ?"):
    st.write("Le score ne lit ni le nom ni les coordonnées. L'audit A8 a montré qu'une mention « congé parental » "
             "pénalisait le score ; le masquage en amont supprime 99 % de cet écart et A1 ne lit plus un congé comme un poste.")
with st.expander("Quels CV sont proposés en démonstration ?"):
    st.write("Les 60 CV synthétiques des candidats de l'évaluation A7 : des personnes inventées. Vous pouvez aussi "
             "déposer votre propre CV (une colonne, PDF ou DOCX natif).")
ui.footer()
