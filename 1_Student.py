import os, io
import streamlit as st
import pandas as pd
from PyPDF2 import PdfReader
from utils import db
from utils.ai import verify_profile_with_resume, rank_jobs, generate_questions, score_answers

db.init_db()
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

st.set_page_config(page_title="Student – Protractor AI", page_icon="🎓", layout="wide")
st.title("Student Portal")

MAX_APPLICATIONS = 5

def _extract_text_from_pdf(file_bytes: bytes) -> str:
    try:
        r = PdfReader(io.BytesIO(file_bytes))
        return "".join((p.extract_text() or "") for p in r.pages)
    except Exception:
        return ""

def _get_resume_text(uid):
    with db.conn() as c:
        drow = c.execute(
            "SELECT extracted_text FROM documents WHERE user_id=? AND doc_type='resume' ORDER BY uploaded_at DESC LIMIT 1",
            (uid,),
        ).fetchone()
    return drow[0] if drow else ""

# Sidebar login/register
st.sidebar.header("Student Login")
if "student" not in st.session_state:
    with st.sidebar.form("login_form"):
        l_email = st.text_input("Email")
        l_pw = st.text_input("Password", type="password")
        ok = st.form_submit_button("Login")
    if ok:
        row = db.get_user(l_email)
        if row and db.check_pw(l_pw, row[3]) and row[2] == "student":
            st.session_state["student"] = {"id": row[0], "name": row[1], "email": l_email}
            st.sidebar.success(f"Welcome {row[1]}")
        else:
            st.sidebar.error("Invalid credentials")
else:
    s = st.session_state["student"]
    st.sidebar.success(f"Logged in as {s['name']}")
    if st.sidebar.button("Logout"):
        st.session_state.pop("student", None)
        st.rerun()

if "student" not in st.session_state:
    st.info("Login from the sidebar, or create an account below.")
    with st.expander("Create New Account"):
        with st.form("reg_form"):
            r_name = st.text_input("Full name")
            r_email = st.text_input("Email")
            r_phone = st.text_input("Phone")
            r_pw = st.text_input("Password", type="password")
            submit = st.form_submit_button("Create Account")
        if submit:
            if not all([r_name, r_email, r_pw]):
                st.error("Name, Email and Password are mandatory.")
            else:
                ok, msg = db.create_user(r_name, r_email, r_phone, "student", r_pw)
                st.success(msg) if ok else st.error(msg)
    st.stop()

user = st.session_state["student"]

# Tabs
tab_profile, tab_apply, tab_tests, tab_results = st.tabs(["Profile & Documents", "Apply to Roles", "Assessments", "Results"])

# 1) Profile
with tab_profile:
    st.subheader("Profile & Documents")
    with db.conn() as c:
        prow = c.execute("""
            SELECT education, experience_years, skills, summary, verified, verification_score, verification_notes
            FROM candidate_profile WHERE user_id=?
        """,(user["id"],)).fetchone()
    education = prow[0] if prow else ""
    experience_years = int(prow[1]) if prow else 0
    skills = prow[2] if prow else ""
    summary = prow[3] if prow else ""
    verified = bool(prow[4]) if prow else False
    vscore = float(prow[5]) if prow else 0.0
    vnotes = prow[6] if prow else ""

    with st.form("profile_form"):
        c1, c2 = st.columns(2)
        with c1:
            education = st.text_input("Education", value=education)
            experience_years = st.number_input("Experience (years)", 0, 50, value=experience_years or 0)
        with c2:
            skills = st.text_input("Skills (comma separated)", value=skills, placeholder="python, sql, rest, aws")
        summary = st.text_area("Professional Summary", value=summary, height=120)
        resume_file = st.file_uploader("Upload Resume (PDF)", type=["pdf"])
        submit = st.form_submit_button("Save & Verify")

    if submit:
        resume_text = _get_resume_text(user["id"])
        if resume_file is not None:
            b = resume_file.read()
            resume_text = _extract_text_from_pdf(b)
            save_path = os.path.join(UPLOAD_DIR, f"user{user['id']}_{resume_file.name}")
            with open(save_path, "wb") as f:
                f.write(b)
            with db.conn() as c:
                c.execute("INSERT INTO documents(user_id, doc_type, filename, filepath, extracted_text) VALUES (?,?,?,?,?)",
                          (user["id"], "resume", resume_file.name, save_path, resume_text))
                c.commit()

        form = dict(name=user["name"], email=user["email"], education=education,
                    experience_years=int(experience_years), skills=skills, summary=summary)
        vscore, vnotes = verify_profile_with_resume(form, resume_text)
        with db.conn() as c:
            c.execute("""
                INSERT INTO candidate_profile(user_id, education, experience_years, skills, summary, verified, verification_score, verification_notes)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET
                    education=excluded.education,
                    experience_years=excluded.experience_years,
                    skills=excluded.skills,
                    summary=excluded.summary,
                    verified=excluded.verified,
                    verification_score=excluded.verification_score,
                    verification_notes=excluded.verification_notes
            """, (user["id"], education, int(experience_years), skills, summary, 1 if vscore>=0.5 else 0, float(vscore), vnotes))
            c.commit()
        st.success(f"Verified: {vscore:.2f}")
        st.caption(vnotes)
        st.rerun()

    st.caption(f"Verification status: {'✅' if verified else '⏳'}  | Score: {vscore:.2f}")

# 2) Apply to Roles (AI recommends; limit 5)
with tab_apply:
    st.subheader("AI-Recommended Roles (Top-5)")
    resume_text = _get_resume_text(user["id"])
    with db.conn() as c:
        jobs = c.execute("SELECT id,title,description,skills,experience_min,experience_max,active FROM job_profiles WHERE active=1").fetchall()
        apps = c.execute("""
            SELECT a.id, a.job_profile_id, a.status, jp.title
            FROM applications a JOIN job_profiles jp ON jp.id=a.job_profile_id
            WHERE a.user_id=?
        """, (user["id"],)).fetchall()

    jobs_dicts = [dict(id=j[0], title=j[1], description=j[2] or "", skills=j[3] or "", experience_min=j[4] or 0, experience_max=j[5] or 50) for j in jobs]
    current_apps = {row[1]: {"app_id": row[0], "status": row[2], "title": row[3]} for row in apps}
    applied_count = len(current_apps)

    # load basic profile values from top tab
    form = dict(name=user["name"], email=user["email"], education=education, experience_years=int(experience_years), skills=skills, summary=summary)
    ranked = rank_jobs(form, resume_text, jobs_dicts, top_k=5)

    if not ranked:
        st.info("No suitable active jobs found for your experience. Check back later.")
    else:
        st.caption(f"You can apply to **{MAX_APPLICATIONS - applied_count}** more role(s).")
        cols = st.columns(max(1, min(5, len(ranked))))
        for i, (j, sc) in enumerate(ranked):
            col = cols[i % len(cols)]
            with col:
                st.markdown(f"**{j['title']}**")
                st.caption(f"JobID {j['id']} • Exp {j['experience_min']}-{j['experience_max']} yrs • AI score {sc:.3f}")
                jd_preview = (j["description"] or "").strip()
                if len(jd_preview) > 160: jd_preview = jd_preview[:160] + "…"
                st.write(jd_preview or "_No description_")
                with st.expander("JD skills"): st.write(j.get("skills") or "—")

                already = j["id"] in current_apps
                disabled = (applied_count >= MAX_APPLICATIONS and not already)
                btn_label = "Applied" if already else "Apply"
                clicked = st.button(btn_label, key=f"apply_{j['id']}", disabled=disabled or already)

                if clicked:
                    success = False; err = None
                    if already:
                        st.info("You already applied to this role.")
                    elif applied_count >= MAX_APPLICATIONS:
                        st.error("You’ve reached the 5-application limit.")
                    else:
                        try:
                            with db.conn() as c:
                                c.execute("INSERT INTO applications(user_id, job_profile_id, status) VALUES (?,?, 'applied')", (user["id"], j["id"]))
                                app_id = c.execute("SELECT last_insert_rowid()").fetchone()[0]
                                c.execute("INSERT INTO assignments(user_id, job_profile_id, application_id, status) VALUES (?,?,?, 'assigned')",
                                          (user["id"], j["id"], app_id))
                                c.commit()
                            success = True
                        except Exception as e:
                            err = e
                    if success:
                        st.success("Applied. Assessment created for this role."); st.rerun()
                    elif err:
                        st.error(f"Apply failed: {err}")

    st.divider()
    st.subheader("My Applications")
    if current_apps:
        rows = [[meta["app_id"], jid, meta["title"], meta["status"]] for jid, meta in current_apps.items()]
        st.dataframe(pd.DataFrame(rows, columns=["ApplicationID","JobID","Title","Status"]).set_index("ApplicationID"),
                     use_container_width=True)
        with st.form("withdraw_form"):
            wid = st.number_input("ApplicationID to withdraw", min_value=1, step=1)
            wgo = st.form_submit_button("Withdraw")
        if wgo:
            ok=False; err=None
            try:
                with db.conn() as c:
                    c.execute("UPDATE applications SET status='withdrawn' WHERE id=? AND user_id=?", (int(wid), user["id"]))
                    c.execute("""UPDATE assignments SET status='canceled'
                                 WHERE application_id=? AND user_id=? AND status IN ('assigned','in_progress')""",
                              (int(wid), user["id"]))
                    c.commit()
                ok=True
            except Exception as e:
                err=e
            if ok: st.success("Application withdrawn."); st.rerun()
            else: st.error(f"Withdraw failed: {err}")
    else:
        st.info("You have not applied to any roles yet.")

# 3) Assessments (only for applied roles)
with tab_tests:
    st.subheader("Take Assessment for an Applied Role")
    with db.conn() as c:
        arows = c.execute("""
            SELECT a.id, a.application_id, a.job_profile_id, jp.title, jp.description, jp.skills, a.status
            FROM assignments a JOIN job_profiles jp ON jp.id=a.job_profile_id
            WHERE a.user_id=? AND a.status IN ('assigned','in_progress')
            ORDER BY a.assigned_at DESC
        """, (user["id"],)).fetchall()

    if not arows:
        st.info("No active assessments. Apply for a role in the previous tab.")
    else:
        labels = [f"{r[0]} • App {r[1]} • {r[3]}" for r in arows]
        sel = st.selectbox("Select assessment", labels)
        assignment_id = int(sel.split("•")[0].strip())
        row = next(r for r in arows if r[0] == assignment_id)
        _, application_id, job_id, title, desc, skills_jd, status = row
        jd_text = " ".join([title or "", desc or "", skills_jd or ""])
        resume_text = _get_resume_text(user["id"])

        with db.conn() as c:
            qrows = c.execute("SELECT id, text FROM questions WHERE job_profile_id=?", (job_id,)).fetchall()
        if not qrows:
            qs = generate_questions(resume_text, jd_text, k=5)
            with db.conn() as c:
                for q in qs: c.execute("INSERT INTO questions(job_profile_id, text) VALUES (?,?)", (job_id, q["text"]))
                c.commit()
            with db.conn() as c:
                qrows = c.execute("SELECT id, text FROM questions WHERE job_profile_id=?", (job_id,)).fetchall()

        st.caption(f"Role: {title} • Status: {status}")
        answers = []
        for qid, qtext in qrows[:5]:
            st.markdown(f"**Q{qid}**: {qtext}")
            ans = st.text_area(f"Your answer to Q{qid}", key=f"ans_{assignment_id}_{qid}")
            answers.append((qid, ans))

        if st.button("Submit Assessment"):
            with db.conn() as c:
                for qid, ans in answers:
                    c.execute("INSERT INTO responses(assignment_id, question_id, answer) VALUES (?,?,?)",
                              (assignment_id, qid, ans))
                c.execute("UPDATE assignments SET status='completed' WHERE id=?", (assignment_id,))
                c.commit()

            # Anti-plagiarism (semantic similarity vs previous answers for same job)
            try:
                from sklearn.feature_extraction.text import TfidfVectorizer
                from sklearn.metrics.pairwise import cosine_similarity
                this_text = "\n".join([a for _, a in answers if a])
                with db.conn() as c:
                    corpus_rows = c.execute("""
                        SELECT r.answer
                        FROM responses r
                        JOIN assignments a ON a.id = r.assignment_id
                        WHERE a.job_profile_id=? AND a.id <> ?
                    """, (job_id, assignment_id)).fetchall()
                corpus = [r[0] for r in corpus_rows if r and r[0]]
                plag_flag = False; plag_penalty = 0.0
                if corpus and this_text.strip():
                    vec = TfidfVectorizer(stop_words="english")
                    M = vec.fit_transform([this_text] + corpus[:200])
                    sims = cosine_similarity(M[0], M[1:]).ravel()
                    mx = float(sims.max()) if sims.size else 0.0
                    if mx >= 0.92:
                        plag_flag = True; plag_penalty = 0.4
            except Exception:
                plag_flag = False; plag_penalty = 0.0

            score, expl = score_answers([a for _, a in answers], jd_text, resume_text)
            if plag_flag:
                score = max(0.0, min(1.0, score * (1.0 - plag_penalty)))
                expl += " | Similarity warning: high overlap with prior answers; soft cap applied."

            with db.conn() as c:
                vs = c.execute("SELECT verification_score FROM candidate_profile WHERE user_id=?", (user["id"],)).fetchone()
                vscore = float(vs[0]) if vs else 0.0
                total = round(0.5 * score + 0.5 * vscore, 3)
                c.execute("""INSERT OR REPLACE INTO scores(assignment_id, verification_score, jd_match_score,
                             answer_quality, total_score, explanation) VALUES (?,?,?,?,?,?)""",
                          (assignment_id, vscore, score, score, total, expl))
                c.commit()

            st.success(f"Submitted. Total score: {total:.2f}")
            st.caption(expl)
            st.rerun()

# 4) Results
with tab_results:
    st.subheader("My Results")
    with db.conn() as c:
        rows = c.execute("""
            SELECT s.assignment_id, jp.title, s.verification_score, s.answer_quality, s.total_score, s.created_at
            FROM scores s JOIN assignments a ON a.id=s.assignment_id
            JOIN job_profiles jp ON jp.id=a.job_profile_id
            WHERE a.user_id=?
            ORDER BY s.created_at DESC
        """, (user["id"],)).fetchall()
    if rows:
        st.dataframe(pd.DataFrame(rows, columns=["Assignment","Role","Verification","AnswerQ","Total","Scored At"]).set_index("Assignment"),
                     use_container_width=True)
    else:
        st.info("No scores yet.")
