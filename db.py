import os, time, sqlite3
import bcrypt

# put this near the top, after imports
BASE_DIR = os.path.dirname(os.path.dirname(__file__))
DB_PATH = os.getenv("PROTRACTOR_DB_PATH", os.path.join(BASE_DIR, "app.db"))


DB_TIMEOUT_SEC = 30
BUSY_SLEEP_SEC = 0.25
MAX_BUSY_RETRIES = 20


# ----------------- Connection helpers -----------------
def _open_conn():
    """Open SQLite connection with WAL and busy timeout for better concurrency."""
    conn = sqlite3.connect(DB_PATH, timeout=DB_TIMEOUT_SEC, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


class _DBCtx:
    """Context manager returning a proxy that behaves like a cursor but has .commit()."""

    class _CurProxy:
        def __init__(self, conn, cur):
            self._conn = conn
            self._cur = cur
        def commit(self):
            self._conn.commit()
        def __getattr__(self, name):
            return getattr(self._cur, name)

    def __enter__(self):
        self.conn = _open_conn()
        self.cur = self.conn.cursor()
        return _DBCtx._CurProxy(self.conn, self.cur)

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.conn.commit()
            else:
                self.conn.rollback()
        finally:
            try:
                self.cur.close()
            finally:
                self.conn.close()


def conn():
    """Usage: with db.conn() as c: c.execute(...); c.commit()"""
    return _DBCtx()


def _retry_locked(fn, *args, **kwargs):
    """Retry transient 'database is locked' errors."""
    tries = 0
    while True:
        try:
            return fn(*args, **kwargs)
        except sqlite3.OperationalError as e:
            msg = str(e).lower()
            if ("database is locked" in msg) or ("database table is locked" in msg):
                if tries >= MAX_BUSY_RETRIES:
                    raise
                time.sleep(BUSY_SLEEP_SEC)
                tries += 1
                continue
            raise


# ----------------- Schema bootstrap -----------------
def init_db():
    """Create all tables & indexes if not present."""
    with conn() as c:
        c.execute("PRAGMA foreign_keys = ON;")

        # users
        c.execute("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            role TEXT NOT NULL,          -- 'student' | 'admin'
            password_hash TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT
        );""")

        # candidate_profile
        c.execute("""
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
        );""")

        # documents
        c.execute("""
        CREATE TABLE IF NOT EXISTS documents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            doc_type TEXT,
            filename TEXT, filepath TEXT,
            extracted_text TEXT,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );""")

        # job_profiles
        c.execute("""
        CREATE TABLE IF NOT EXISTS job_profiles(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT, skills TEXT,
            experience_min INTEGER, experience_max INTEGER,
            active INTEGER DEFAULT 1
        );""")

        # questions
        c.execute("""
        CREATE TABLE IF NOT EXISTS questions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_profile_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            FOREIGN KEY(job_profile_id) REFERENCES job_profiles(id) ON DELETE CASCADE
        );""")

        # assignments
        c.execute("""
        CREATE TABLE IF NOT EXISTS assignments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            job_profile_id INTEGER NOT NULL,
            application_id INTEGER,
            status TEXT DEFAULT 'assigned',  -- assigned|in_progress|completed|canceled
            assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(job_profile_id) REFERENCES job_profiles(id) ON DELETE CASCADE
        );""")

        # responses
        c.execute("""
        CREATE TABLE IF NOT EXISTS responses(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assignment_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            answer TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(assignment_id) REFERENCES assignments(id) ON DELETE CASCADE,
            FOREIGN KEY(question_id) REFERENCES questions(id) ON DELETE CASCADE
        );""")

        # scores
        c.execute("""
        CREATE TABLE IF NOT EXISTS scores(
            assignment_id INTEGER PRIMARY KEY,
            verification_score REAL, jd_match_score REAL,
            answer_quality REAL, total_score REAL,
            explanation TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(assignment_id) REFERENCES assignments(id) ON DELETE CASCADE
        );""")

        # applications
        c.execute("""
        CREATE TABLE IF NOT EXISTS applications(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            job_profile_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'applied',  -- applied|shortlisted|rejected|withdrawn|hired
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, job_profile_id),
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(job_profile_id) REFERENCES job_profiles(id) ON DELETE CASCADE
        );""")

        # recruiter_notes
        c.execute("""
        CREATE TABLE IF NOT EXISTS recruiter_notes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            admin_id INTEGER,
            note TEXT, tag TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(admin_id) REFERENCES users(id) ON DELETE SET NULL
        );""")

        # candidate_status
        c.execute("""
        CREATE TABLE IF NOT EXISTS candidate_status(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            stage TEXT NOT NULL,          -- Registered|ProfileComplete|Verified|Assigned|Completed|Shortlisted|Rejected|Hired
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );""")

        # helpful indexes
        c.execute("CREATE INDEX IF NOT EXISTS idx_apps_job ON applications(job_profile_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_assign_user ON assignments(user_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_assign_job ON assignments(job_profile_id)")


# ----------------- Simple user helpers -----------------
def create_user(name, email, phone, role, password_plain):
    """Create a user with hashed password; returns (ok, message)."""
    pw_hash = bcrypt.hashpw(password_plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    def _do():
        with conn() as c:
            c.execute(
                "INSERT INTO users(name, role, password_hash, email, phone) VALUES (?,?,?,?,?)",
                (name, role, pw_hash, email, phone),
            )
            c.commit()
        return True, "User created successfully"

    try:
        return _retry_locked(_do)
    except sqlite3.IntegrityError:
        return False, "User already exists"
    except Exception as e:
        return False, f"Error: {e}"


def get_user(email):
    with conn() as c:
        return c.execute(
            "SELECT id, name, role, password_hash, email, phone FROM users WHERE email=?",
            (email,),
        ).fetchone()


def check_pw(plain, pw_hash):
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), pw_hash.encode("utf-8"))
    except Exception:
        return False
