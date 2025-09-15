import streamlit as st

st.set_page_config(page_title="Protractor AI Platform", page_icon="⚙️", layout="wide")

st.title("Protractor AI – Talent Outsourcing Platform")

st.markdown("""
Welcome to **Protractor AI**, a smart outsourcing + staffing platform.

- 🎓 **Students / Candidates** → Register, upload resume, verify profile, see **top-5 AI-recommended roles**, apply (max 5), take AI assessments.
- 🛠️ **Recruiters / Admins** → Manage jobs, applications, candidate assessments, shortlist by score, export client packs, manage recruiters.

Use the sidebar navigation to open:
- **Student Portal** (pages/1_Student.py)
- **Admin / Recruiter Console** (pages/2_Admin.py)
""")
