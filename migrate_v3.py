import os, sqlite3

BASE_DIR = os.path.dirname(__file__)
DB_PATH = os.path.join(BASE_DIR, "app.db")

def col_exists(c, table, col):
    return any(r[1] == col for r in c.execute(f"PRAGMA table_info({table})").fetchall())

def add_col(c, table, coldef):
    col = coldef.split()[0]
    if not col_exists(c, table, col):
        c.execute(f"ALTER TABLE {table} ADD COLUMN {coldef}")

with sqlite3.connect(DB_PATH, timeout=30) as c:
    c.execute("PRAGMA foreign_keys = ON;")
    # rely on init_db in app; here we just ensure a few new cols if you had an older DB
    add_col(c, "assignments", "application_id INTEGER")
    c.commit()

print("migrate_v3: OK")
