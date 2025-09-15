# zero_error_seed.py
# Create a brand-new SQLite DB (default: app2.db), build schema, and seed demo data.
import os, sys, sqlite3, time, random, argparse, datetime as dt

try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

parser = argparse.ArgumentParser()
parser.add_argument("--db", default="app2.db", help="Target DB filename or full path")
args = parser.parse_args()

BASE_DIR = os.path.dirname(__file__)
DB_PATH = args.db if os.path.isabs(args.db) else os.path.join(BASE_DIR, args.db)

def log(x): print(x, flush=True)

def now_minus(days):
    return (dt.datetime.utcnow() - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

def open_conn():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn

def ddl(conn):
    c = conn.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        role TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        phone TEXT
    );
    CREATE TABLE IF NOT EXISTS candidate_profile(
        user_id INTEGER UNIQUE,
        education TEXT, experience_years INTEGER,
        skills TEXT, summary TEXT,
        verified INTEGER DEFAULT 0,
        verification_score REAL DEFAULT 0.0,
        verification_notes TEXT,
        current_company TEXT, current_title TEXT,
        current_ctc REAL, expected_ctc REAL,
        notice_period_days INTEGER,
        preferred_location TEXT,
        work_mode TEXT, work_auth TEXT,
        linkedin_url TEXT, github_url TEXT, portfolio_url TEXT,
        certifications TEXT, projects_json TEXT, consent INTEGER DEFAULT 0,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS documents(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        doc_type TEXT,
        filename TEXT, filepath TEXT,
        extracted_text TEXT,
        uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS job_profiles(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT, skills TEXT,
        experience_min INTEGER, experience_max INTEGER,
        active INTEGER DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS questions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_profile_id INTEGER NOT NULL,
        text TEXT NOT NULL,
        FOREIGN KEY(job_profile_id) REFERENCES job_profiles(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS applications(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        job_profile_id INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'applied',
        applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, job_profile_id),
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(job_profile_id) REFERENCES job_profiles(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS assignments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        job_profile_id INTEGER NOT NULL,
        application_id INTEGER,
        status TEXT DEFAULT 'assigned',
        assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(job_profile_id) REFERENCES job_profiles(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS responses(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        assignment_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL,
        answer TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(assignment_id) REFERENCES assignments(id) ON DELETE CASCADE,
        FOREIGN KEY(question_id) REFERENCES questions(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS scores(
        assignment_id INTEGER PRIMARY KEY,
        verification_score REAL, jd_match_score REAL,
        answer_quality REAL, total_score REAL,
        explanation TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(assignment_id) REFERENCES assignments(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS recruiter_notes(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        admin_id INTEGER,
        note TEXT, tag TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY(admin_id) REFERENCES users(id) ON DELETE SET NULL
    );
    CREATE TABLE IF NOT EXISTS candidate_status(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        stage TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_apps_job ON applications(job_profile_id);
    CREATE INDEX IF NOT EXISTS idx_assign_user ON assignments(user_id);
    CREATE INDEX IF NOT EXISTS idx_assign_job ON assignments(job_profile_id);
    """)
    conn.commit()

def seed(conn):
    import bcrypt
    c = conn.cursor()
    random.seed(7)

    admins = [
        ("Admin", "admin@innovationm.com", "9999999999", "Admin@123"),
        ("Anita Recruiter", "anita.recruiter@innovationm.com", "9999991111", "Recruiter1@123"),
        ("Rahul Recruiter", "rahul.recruiter@innovationm.com", "9999992222", "Recruiter2@123"),
    ]
    for nm, em, ph, pw in admins:
        pw_hash = bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        c.execute("""INSERT OR IGNORE INTO users(name, role, password_hash, email, phone)
                     VALUES (?,?,?,?,?)""", (nm, "admin", pw_hash, em, ph))
    conn.commit()
    log("[seed] admins ok")

    jobs = [
        ("Backend Engineer", "Own REST APIs, DB design, CI/CD and AWS for SaaS.", "python, django, rest, sql, aws", 2, 6, 1),
        ("Frontend Engineer", "Build SPA with React, testing and performance.", "javascript, react, typescript, testing", 1, 5, 1),
        ("Data Engineer", "ETL pipelines, streaming, warehousing.", "python, spark, airflow, sql, kafka", 2, 7, 1),
        ("ML Engineer", "Train and deploy ML models at scale.", "python, ml, sklearn, pytorch, mlops", 1, 6, 1),
        ("DevOps Engineer", "CI/CD, IaC, monitoring, reliability.", "aws, docker, kubernetes, terraform, monitoring", 2, 8, 1),
    ]
    for t, d, s, emin, emax, act in jobs:
        c.execute("""INSERT OR IGNORE INTO job_profiles(title, description, skills, experience_min, experience_max, active)
                     VALUES (?,?,?,?,?,?)""", (t, d, s, emin, emax, act))
    conn.commit()
    log("[seed] jobs ok")

    for jid, title in c.execute("SELECT id, title FROM job_profiles"):
        qcount = c.execute("SELECT COUNT(*) FROM questions WHERE job_profile_id=?", (jid,)).fetchone()[0]
        if qcount < 5:
            base = [
                f"{title}: walk through a relevant project and decisions.",
                f"{title}: describe a failure and learning.",
                f"{title}: how do you ensure quality and reliability?",
                f"{title}: what would you improve in a past design?",
                f"{title}: trade-offs you considered in production?",
            ]
            for q in base:
                c.execute("INSERT INTO questions(job_profile_id, text) VALUES (?,?)", (jid, q))
    conn.commit()
    log("[seed] questions ok")

    students = [
        ("Aditi Verma", "aditi1@example.com", 3, "python, django, rest, sql, aws", "Backend developer with multi-tenant SaaS exp."),
        ("Rohan Gupta", "rohan2@example.com", 4, "react, javascript, typescript, testing", "Frontend engineer focused on DX and performance."),
        ("Meera Iyer", "meera3@example.com", 2, "python, spark, airflow, sql, kafka", "Data pipelines and near real-time ETL."),
        ("Kunal Sharma", "kunal4@example.com", 1, "python, ml, sklearn, pytorch", "ML prototyping and deployment on FastAPI."),
        ("Sara Khan", "sara5@example.com", 5, "aws, docker, kubernetes, terraform, monitoring", "DevOps, IaC, cost and reliability."),
        ("Vikram Rao", "vikram6@example.com", 3, "python, rest, sql, kafka", "Backend + data streaming hybrid."),
        ("Nisha Jain", "nisha7@example.com", 2, "react, javascript, testing", "Frontend with testing and accessibility."),
        ("Arjun Das", "arjun8@example.com", 6, "python, django, aws, kubernetes", "Senior backend with cloud ops exposure."),
    ]
    resume_snippets = {
        "Backend Engineer": "Designed REST APIs in Django; Postgres, Celery; AWS ECS; CI/CD with GitHub Actions.",
        "Frontend Engineer": "React + TypeScript; state mgmt; Jest; Lighthouse perf 95+.",
        "Data Engineer": "Spark ETL on EMR; Kafka; Airflow; Snowflake warehouse.",
        "ML Engineer": "Trained classifiers with sklearn & PyTorch; served via FastAPI.",
        "DevOps Engineer": "Terraform IaC, EKS on AWS; Prometheus/Grafana; blue/green deploys.",
    }

    # create students + profiles + resumes
    for nm, em, yrs, skills, summ in students:
        import bcrypt
        pw_hash = bcrypt.hashpw("Student@123".encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        c.execute("""INSERT OR IGNORE INTO users(name, role, password_hash, email, phone)
                     VALUES (?,?,?,?,?)""", (nm, "student", pw_hash, em, "9000000000"))
        uid = c.execute("SELECT id FROM users WHERE email=?", (em,)).fetchone()[0]
        c.execute("""
            INSERT INTO candidate_profile(user_id, education, experience_years, skills, summary, verified, verification_score, verification_notes,
                current_company, current_title, current_ctc, expected_ctc, notice_period_days, preferred_location,
                work_mode, work_auth, linkedin_url, github_url, portfolio_url, certifications, projects_json, consent)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET
                education=excluded.education,
                experience_years=excluded.experience_years,
                skills=excluded.skills,
                summary=excluded.summary,
                verified=1,
                verification_score=0.72,
                verification_notes='seeded ok'
        """, (uid, "B.Tech", yrs, skills, summ, 1, 0.72, "seeded ok",
              "ExampleCo", "Engineer", 12.0, 18.0, 30, "Bengaluru", "hybrid", "India",
              "", "", "", "AWS SA, Scrum", '{"p":"seed"}', 1))
        text = "\n".join([summ, skills, resume_snippets.get("Backend Engineer", "")])
        c.execute("""INSERT INTO documents(user_id, doc_type, filename, filepath, extracted_text)
                     VALUES (?,?,?,?,?)""", (uid, "resume", f"{em}_resume.txt", f"uploads/{em}_resume.txt", text))
    conn.commit()
    log("[seed] students & profiles ok")

    # apps + assignments + sample scores
    job_map = {t: jid for jid, t in c.execute("SELECT id, title FROM job_profiles").fetchall()}

    def pick_roles(sk):
        sk_l = (sk or "").lower()
        picks = []
        if "django" in sk_l or "rest" in sk_l: picks.append(job_map["Backend Engineer"])
        if "react" in sk_l: picks.append(job_map["Frontend Engineer"])
        if "spark" in sk_l or "kafka" in sk_l: picks.append(job_map["Data Engineer"])
        if "pytorch" in sk_l or "ml" in sk_l: picks.append(job_map["ML Engineer"])
        if "kubernetes" in sk_l or "terraform" in sk_l: picks.append(job_map["DevOps Engineer"])
        if not picks: picks = list(job_map.values())[:2]
        return list(dict.fromkeys(picks))[:2]

    rid = c.execute("SELECT id FROM users WHERE email='anita.recruiter@innovationm.com'").fetchone()
    recruiter_id = rid[0] if rid else None

    for nm, em, yrs, skills, summ in students:
        uid = c.execute("SELECT id FROM users WHERE email=?", (em,)).fetchone()[0]
        roles = pick_roles(skills)
        for i, jid in enumerate(roles):
            # application
            c.execute("""INSERT OR IGNORE INTO applications(user_id, job_profile_id, status, applied_at)
                         VALUES (?,?,?,?)""", (uid, jid, "applied" if i == 0 else "shortlisted", now_minus(10 - i)))
            app_id = c.execute("SELECT id FROM applications WHERE user_id=? AND job_profile_id=?", (uid, jid)).fetchone()[0]
            # assignment
            status = "completed" if i == 0 else "assigned"
            c.execute("""INSERT OR IGNORE INTO assignments(user_id, job_profile_id, application_id, status, assigned_at)
                         VALUES (?,?,?,?,?)""", (uid, jid, app_id, status, now_minus(9 - i)))
            asg_id = c.execute("SELECT id FROM assignments WHERE user_id=? AND job_profile_id=?", (uid, jid)).fetchone()[0]

            if status == "completed":
                qs = c.execute("SELECT id, text FROM questions WHERE job_profile_id=? LIMIT 5", (jid,)).fetchall()
                for qid, qtext in qs:
                    c.execute("""INSERT INTO responses(assignment_id, question_id, answer)
                                 VALUES (?,?,?)""", (asg_id, qid, f"Answer about: {qtext} with details from prior project."))
                vscore = 0.72
                ansq = round(random.uniform(0.55, 0.88), 3)
                total = round(0.5 * vscore + 0.5 * ansq, 3)
                c.execute("""INSERT OR REPLACE INTO scores(assignment_id, verification_score, jd_match_score, answer_quality, total_score, explanation)
                             VALUES (?,?,?,?,?,?)""", (asg_id, vscore, ansq, ansq, total, "seeded"))
                c.execute("INSERT INTO candidate_status(user_id, stage, created_at) VALUES (?,?,?)",
                          (uid, "Completed", now_minus(1)))
                if recruiter_id:
                    c.execute("""INSERT INTO recruiter_notes(user_id, admin_id, tag, note)
                                 VALUES (?,?,?,?)""", (uid, recruiter_id, "screening", "Looks solid for client ABC; schedule next week."))
    conn.commit()
    log("[seed] applications & assessments ok")

if __name__ == "__main__":
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = open_conn()
    log(f"[seed] creating {DB_PATH}")
    ddl(conn)
    seed(conn)
    conn.close()
    log("Seeding complete. Demo data ready.")
