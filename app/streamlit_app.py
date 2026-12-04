"""TalentMatch AI: the demonstration interface (spec 11.2, "parcours candidat et recruteur").

  .venv\\Scripts\\streamlit run app\\streamlit_app.py
"""
import streamlit as st

import ui

st.set_page_config(page_title="TalentMatch AI", page_icon="◆", layout="wide")
ui.setup()

pages = [
    st.Page("views/home.py", title="Accueil", icon=":material/home:", default=True),
    st.Page("views/candidat.py", title="Candidat", icon=":material/person:", url_path="candidat"),
    st.Page("views/recruteur.py", title="Recruteur", icon=":material/work:", url_path="recruteur"),
    st.Page("views/equite.py", title="Équité", icon=":material/balance:", url_path="equite"),
]
st.navigation(pages, position="top").run()
