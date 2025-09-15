import streamlit as st
import pandas as pd
from utils import db

db.init_db()
st.set_page_config(page_title="Admin – Protractor AI", page_icon="🛠️", layout="wide")
st.title("Admin / Recruiter Console")

# Sidebar login
st.sidebar.header("Admin Login")
if "admin" not in st.session_state:
    with st.sidebar.form("admin_login"):
        email = st.text_input("Email", value="admin@innovationm.com")
        pw = st.text_input("Password", type="password", value="Admin@123")
        ok = st.form_submit_button("Login")
    if ok:
        row = db.get_user(email)
        if row and row[2] == "admin" and db.check_pw(pw, row[3]):
            st.session_state["admin"] = {"id": row[0], "name": row[1], "email": email}
            st.sidebar.success(f"Welcome {row[1]}")
        else:
            st.sidebar.error("Invalid credentials")
else:
    a = st.session_state["admin"]
    st.sidebar.success(f"Logged in as {a['name']}")
    if st.sidebar.button("Logout"):
        st.session_state.pop("admin", None)
        st.rerun()

with db.conn() as c:
    if c.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0] == 0:
        st.warning("No admin exists. Use Quick Seed to create one.")
        st.stop()

tabs = st.tabs([
    "Dashboard",
    "Applications",
    "Candidate Drilldown",
    "Shortlist & Client Pack",
    "Job Profiles",
    "Question Bank",
    "Recruiters",
    "Quick Seed"
])

# Dashboard
with tabs[0]:
    c1,c2,c3,c4,c5,c6 = st.columns(6)
    with db.conn() as c:
        regs = c.execute("SELECT COUNT(*) FROM users WHERE role='student'").fetchone()[0] or 0
        apps = c.execute("SELECT COUNT(*) FROM applications").fetchone()[0] or 0
        active_jobs = c.execute("SELECT COUNT(*) FROM job_profiles WHERE active=1").fetchone()[0] or 0
        completed = c.execute("SELECT COUNT(*) FROM assignments WHERE status='completed'").fetchone()[0] or 0
        verified = c.execute("SELECT COUNT(*) FROM candidate_profile WHERE verified=1").fetchone()[0] or 0
        avg_score = c.execute("SELECT ROUND(AVG(total_score),3) FROM scores").fetchone()[0] or 0.0
    c1.metric("Candidates", regs)
    c2.metric("Applications", apps)
    c3.metric("Active Jobs", active_jobs)
    c4.metric("Completed Tests", completed)
    c5.metric("Verified Profiles", verified)
    c6.metric("Avg Score", avg_score)

# Applications
with tabs[1]:
    st.subheader("Applications by Job")
    with db.conn() as c:
        jobs = c.execute("SELECT id, title FROM job_profiles ORDER BY id DESC").fetchall()
    job_sel = st.selectbox("Filter by Job", ["All"] + [f"{j[0]} • {j[1]}" for j in jobs])
    job_id = None if job_sel=="All" else int(job_sel.split("•")[0].strip())

    with db.conn() as c:
        sql = """
        SELECT a.id, u.id, u.name, u.email, jp.id, jp.title, a.status, a.applied_at
        FROM applications a
        JOIN users u ON u.id=a.user_id
        JOIN job_profiles jp ON jp.id=a.job_profile_id
        """
        rows = c.execute(sql + (" WHERE a.job_profile_id=? " if job_id else " ") + "ORDER BY a.applied_at DESC",
                         (job_id,) if job_id else ()).fetchall()
    if rows:
        df = pd.DataFrame(rows, columns=["AppID","UserID","Name","Email","JobID","Role","Status","AppliedAt"])
        st.dataframe(df, use_container_width=True)
        st.download_button("Download CSV", df.to_csv(index=False).encode("utf-8"), "applications.csv", "text/csv")
    else:
        st.info("No applications yet.")

    st.markdown("### Update Application Status")
    with st.form("update_app_status"):
        app_id = st.number_input("Application ID", min_value=1, step=1)
        new_status = st.selectbox("Set status", ["applied","shortlisted","rejected","withdrawn","hired"])
        submit = st.form_submit_button("Update")
    if submit:
        try:
            with db.conn() as c:
                c.execute("UPDATE applications SET status=? WHERE id=?", (new_status, int(app_id)))
                if new_status in ("shortlisted","rejected","hired"):
                    uid = c.execute("SELECT user_id FROM applications WHERE id=?", (int(app_id),)).fetchone()[0]
                    c.execute("INSERT INTO candidate_status(user_id, stage) VALUES (?,?)", (uid, new_status.capitalize()))
                c.commit()
            st.success("Updated.")
        except Exception as e:
            st.error(f"Update failed: {e}")

# Candidate Drilldown
with tabs[2]:
    st.caption("Search by Assignment ID or Application ID")
    aid = st.text_input("Assignment ID")
    appid = st.text_input("Application ID")
    if st.button("Load"):
        if aid.strip().isdigit():
            aid_i = int(aid)
            with db.conn() as c:
                meta = c.execute("""
                    SELECT u.id, u.name, u.email, jp.title, COALESCE(cp.verification_score,0), COALESCE(cp.verified,0),
                           COALESCE(cp.verification_notes,''), s.answer_quality, s.total_score, s.explanation
                    FROM assignments a
                    JOIN users u ON u.id=a.user_id
                    JOIN job_profiles jp ON jp.id=a.job_profile_id
                    LEFT JOIN candidate_profile cp ON cp.user_id=u.id
                    LEFT JOIN scores s ON s.assignment_id=a.id
                    WHERE a.id=?
                """,(aid_i,)).fetchone()
                resp = c.execute("""SELECT q.text, r.answer
                                    FROM responses r JOIN questions q ON q.id=r.question_id
                                    WHERE r.assignment_id=? ORDER BY r.id""",(aid_i,)).fetchall()
                notes = c.execute("""SELECT tag, note, created_at FROM recruiter_notes
                                     WHERE user_id=? ORDER BY created_at DESC""",(meta[0],)).fetchall() if meta else []
            if not meta:
                st.error("Assignment not found.")
            else:
                st.subheader(f"{meta[1]} • {meta[2]}"); st.caption(f"Role: {meta[3]}")
                c1,c2,c3 = st.columns(3)
                c1.metric("Verification", f"{(meta[4] or 0):.2f}")
                c2.metric("AnswerQ", f"{(meta[7] or 0):.2f}")
                c3.metric("Total", f"{(meta[8] or 0):.2f}")
                with st.expander("Verification Notes"): st.write(meta[6] or "—")
                with st.expander("Answers"):
                    if resp:
                        for i,(q,a) in enumerate(resp,1):
                            st.markdown(f"**Q{i}. {q}**"); st.write(a or "—")
                    else: st.write("No answers.")
                with st.expander("Recruiter Notes"):
                    st.dataframe(pd.DataFrame(notes, columns=["Tag","Note","Created"]), use_container_width=True)

        elif appid.strip().isdigit():
            app_i = int(appid)
            with db.conn() as c:
                meta = c.execute("""
                    SELECT a.id, u.id, u.name, u.email, jp.title, a.status, a.applied_at
                    FROM applications a
                    JOIN users u ON u.id=a.user_id
                    JOIN job_profiles jp ON jp.id=a.job_profile_id
                    WHERE a.id=?
                """,(app_i,)).fetchone()
            if meta:
                st.subheader(f"{meta[2]} • {meta[3]}"); st.caption(f"Role: {meta[4]} • Status: {meta[5]}")
            else:
                st.error("Application not found.")
        else:
            st.info("Provide either an Assignment ID or an Application ID.")

# Shortlist & Client Pack
with tabs[3]:
    st.subheader("Shortlist by Score Threshold")
    thr = st.slider("Min total score", 0.0, 1.0, 0.6, 0.01)
    with db.conn() as c:
        rows = c.execute("""
            SELECT s.assignment_id, u.name, u.email, jp.title, s.verification_score, s.answer_quality, s.total_score
            FROM scores s
            JOIN assignments a ON a.id=s.assignment_id
            JOIN users u ON u.id=a.user_id
            JOIN job_profiles jp ON jp.id=a.job_profile_id
        """).fetchall()
    if rows:
        df = pd.DataFrame(rows, columns=["Assignment","Candidate","Email","Role","Verification","AnswerQ","Total"])
        view = df[df["Total"] >= thr].sort_values("Total", ascending=False)
        st.dataframe(view, use_container_width=True)
        st.download_button("Download shortlist CSV", view.to_csv(index=False).encode("utf-8"), "shortlist.csv","text/csv")

        # Client Pack (TXT)
        lines = ["CLIENT SHORTLIST PACK\n"]
        for _, r in view.iterrows():
            lines += [
                f"Candidate: {r['Candidate']}  |  Email: {r['Email']}",
                f"Role: {r['Role']}  |  Score: {r['Total']:.2f} (Verification {r['Verification']:.2f} / Answers {r['AnswerQ']:.2f})",
                f"Pitch: Strong alignment with JD, relevant projects and stack coverage.\n"
            ]
        txt = "\n".join(lines)
        st.download_button("Download Client Pack (TXT)", txt.encode("utf-8"), "client_pack.txt", "text/plain")
    else:
        st.info("No scores yet.")

# Job Profiles CRUD
with tabs[4]:
    st.subheader("Job Profiles")
    with db.conn() as c:
        jobs = c.execute("SELECT id,title,skills,experience_min,experience_max,active FROM job_profiles").fetchall()
    if jobs:
        st.dataframe(pd.DataFrame(jobs, columns=["ID","Title","Skills","Exp Min","Exp Max","Active"]).set_index("ID"), use_container_width=True)

    st.markdown("### Create / Update / Delete")
    with st.form("job_crud"):
        mode = st.selectbox("Mode", ["Create","Update","Delete"])
        jid = st.number_input("Job ID (for Update/Delete)", min_value=0, step=1, value=0)
        title = st.text_input("Title", value="Backend Engineer")
        skills = st.text_input("Skills (comma)", value="python, django, rest, sql, aws")
        exp_min = st.number_input("Experience Min", 0, 50, 2)
        exp_max = st.number_input("Experience Max", 0, 50, 6)
        desc = st.text_area("Job Description", value="Own REST APIs, DB design, CI/CD, AWS for SaaS.", height=100)
        active = st.checkbox("Active", True)
        go = st.form_submit_button("Execute")
    if go:
        try:
            with db.conn() as c:
                if mode == "Create":
                    c.execute("""INSERT INTO job_profiles(title, description, skills, experience_min, experience_max, active)
                                 VALUES (?,?,?,?,?,?)""",(title, desc, skills, int(exp_min), int(exp_max), 1 if active else 0))
                elif mode == "Update":
                    c.execute("""UPDATE job_profiles SET title=?, description=?, skills=?, experience_min=?, experience_max=?, active=? WHERE id=?""",
                              (title, desc, skills, int(exp_min), int(exp_max), 1 if active else 0, int(jid)))
                else:
                    c.execute("DELETE FROM job_profiles WHERE id=?", (int(jid),))
                c.commit()
            st.success(f"{mode} OK"); st.rerun()
        except Exception as e:
            st.error(f"{mode} failed: {e}")

# Question Bank
with tabs[5]:
    st.subheader("Question Bank")
    with db.conn() as c:
        job_opts = c.execute("SELECT id, title FROM job_profiles ORDER BY id DESC").fetchall()
    labels = [f"{j[0]} • {j[1]}" for j in job_opts] if job_opts else ["— no jobs —"]
    sel = st.selectbox("Select Job", labels)
    jid = int(sel.split("•")[0].strip()) if job_opts else -1
    if jid > 0:
        with db.conn() as c:
            qs = c.execute("SELECT id, text FROM questions WHERE job_profile_id=? ORDER BY id DESC", (jid,)).fetchall()
        if qs:
            st.dataframe(pd.DataFrame(qs, columns=["QID","Question"]).set_index("QID"), use_container_width=True)
        with st.form("q_crud"):
            mode = st.selectbox("Mode", ["Add","Delete"])
            qid = st.number_input("QID (for Delete)", min_value=0, step=1, value=0)
            qtxt = st.text_area("Question text", value="Describe a scaling challenge you solved in production.")
            go = st.form_submit_button("Execute")
        if go:
            try:
                with db.conn() as c:
                    if mode == "Add":
                        c.execute("INSERT INTO questions(job_profile_id, text) VALUES (?,?)", (jid, qtxt.strip()))
                    else:
                        c.execute("DELETE FROM questions WHERE id=? AND job_profile_id=?", (int(qid), jid))
                    c.commit()
                st.success(f"{mode} OK"); st.rerun()
            except Exception as e:
                st.error(f"{mode} failed: {e}")

# Recruiters
with tabs[6]:
    st.subheader("Recruiters")
    with db.conn() as c:
        recs = c.execute("SELECT id, name, email, phone FROM users WHERE role='admin' ORDER BY id").fetchall()
    if recs:
        st.dataframe(pd.DataFrame(recs, columns=["ID","Name","Email","Phone"]).set_index("ID"), use_container_width=True)

    with st.form("add_recruiter"):
        st.markdown("### Add Recruiter")
        nm = st.text_input("Name", value="New Recruiter")
        em = st.text_input("Email", value="new.recruiter@innovationm.com")
        ph = st.text_input("Phone", value="9000001111")
        pw = st.text_input("Password", type="password", value="Recruiter@123")
        go = st.form_submit_button("Create Recruiter")
    if go:
        ok, msg = db.create_user(nm, em, ph, "admin", pw)
        st.success(msg) if ok else st.error(msg)

# Quick Seed
with tabs[7]:
    st.subheader("Quick Seed")
    st.write("Run the full demo seed script from terminal:")
    st.code("python seed_full_demo.py", language="bash")
