#!/usr/bin/env python3
"""
Codewhiz 2.0 - Coding Habit Monitor  (Python edition, standard library only).
============================================================================
Everything from the PBL report, plus:

  * Multiple e-mails per account ... add / verify / make primary / remove (up to 5)
  * Multiple login options ......... password (e-mail OR username), magic one-time code,
                                     one-click demo personas, CLI code login
  * 5 demo personas ................ Ada (elite), Ben (beginner), Chitra (polyglot),
                                     Dev (comeback), Esha (night owl)  - password Demo@1234
  * 24 badges in 5 tiers ........... bronze > silver > gold > platinum > diamond, with progress
  * XP, levels and titles .......... Rookie -> Mythic, plus a local leaderboard
  * Smart insights ................. best weekday, peak hour, weekly trend, streak nudges
  * High-tech web dashboard ........ 6 colour themes, glass UI, animated score ring, activity
                                     heat-map, language donut, rhythm charts, confetti on
                                     badge unlocks, Ctrl+K command palette, settings centre
  * Colourful terminal dashboard ... theme-aware gradients, tier-coloured badge gallery

Quick start
  python codewhiz.py demo --all             # create all 5 demo accounts (logs in as Ada)
  python codewhiz.py demos                  # list demo accounts and their e-mails
  python codewhiz.py stats                  # terminal dashboard
  python codewhiz.py badges                 # badge gallery with progress
  python codewhiz.py serve                  # web dashboard on http://127.0.0.1:8080
  python codewhiz.py email add me@x.io      # add a second e-mail (verify with the code)
  python codewhiz.py code ada@codewhiz.dev  # request a magic login code
  python codewhiz.py login ada@codewhiz.dev --code
  python codewhiz.py selftest               # built-in tests
  python codewhiz.py -h                     # everything else
"""
from __future__ import annotations

import argparse
import base64
import csv
import getpass
import hashlib
import hmac
import io
import json
import math
import os
import random
import re
import secrets
import signal
import smtplib
import sqlite3
import sys
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

# --------------------------------------------------------------------------- config
HOME = Path(os.environ.get("CODEWHIZ_HOME", Path.home() / ".codewhiz"))
DB_PATH = HOME / "codewhiz.db"
SECRET_PATH = HOME / "secret.key"
TOKEN_PATH = HOME / "token"
JWT_TTL = 60 * 60 * 24 * 7           # 7 days
PBKDF2_ITERS = 200_000
DEFAULT_DAILY_GOAL = 30              # minutes
REMINDER_HOUR = int(os.environ.get("CODEWHIZ_REMINDER_HOUR", "20"))
CODE_TTL = 600                       # one-time codes live 10 minutes
CODE_COOLDOWN = 20                   # seconds between code requests per e-mail
MAX_EMAILS = 5
DEMO_PASSWORD = "Demo@1234"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,24}$")
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

DEV_CODES = False                    # serve --dev: also return one-time codes in API replies
ALLOW_DEMO = True                    # serve --no-demo disables one-click demo login
QUIET = False                        # suppress console "mail" output (tests)

THEMES = {                           # key -> (label, terminal accent RGB)
    "cyber": ("Cyber Teal", (94, 234, 212)),
    "aurora": ("Aurora Violet", (192, 132, 252)),
    "sunset": ("Sunset Blaze", (251, 146, 60)),
    "matrix": ("Matrix Green", (74, 222, 128)),
    "ocean": ("Deep Ocean", (56, 189, 248)),
    "paper": ("Paper Light", (99, 102, 241)),
}
TIERS = {"bronze": (205, 127, 50), "silver": (200, 208, 222), "gold": (255, 208, 64),
         "platinum": (125, 235, 250), "diamond": (179, 136, 255)}

# (key, name, symbol, tier, description, metric, target)
BADGES = [
    ("first", "First Commit", "🌱", "bronze", "Log your very first session", "sessions", 1),
    ("streak3", "Spark", "✨", "bronze", "Reach a 3-day streak", "longest", 3),
    ("streak7", "Blaze", "🔥", "silver", "Reach a 7-day streak", "longest", 7),
    ("streak14", "Inferno", "🌋", "gold", "Reach a 14-day streak", "longest", 14),
    ("streak30", "Unstoppable", "⚡", "platinum", "Reach a 30-day streak", "longest", 30),
    ("streak100", "Immortal", "👑", "diamond", "Reach a 100-day streak", "longest", 100),
    ("hours10", "Warm-up", "⏱️", "bronze", "Code for 10 hours in total", "hours", 10),
    ("hours50", "Deep Diver", "🤿", "silver", "Code for 50 hours in total", "hours", 50),
    ("hours100", "Centurion", "🛡️", "gold", "Code for 100 hours in total", "hours", 100),
    ("hours500", "Time Lord", "⌛", "diamond", "Code for 500 hours in total", "hours", 500),
    ("prob10", "Problem Solver", "🧩", "bronze", "Solve 10 problems", "problems", 10),
    ("prob50", "Puzzle Master", "🧠", "silver", "Solve 50 problems", "problems", 50),
    ("prob250", "Algorithm Ace", "♠️", "gold", "Solve 250 problems", "problems", 250),
    ("prob1000", "Grandmaster", "♟️", "diamond", "Solve 1000 problems", "problems", 1000),
    ("poly3", "Polyglot", "🌐", "silver", "Code in 3 different languages", "languages", 3),
    ("poly6", "Tower of Babel", "🗼", "platinum", "Code in 6 different languages", "languages", 6),
    ("topics10", "Curious Mind", "🔭", "bronze", "Practise 10 different topics", "topics", 10),
    ("marathon", "Marathoner", "🏃", "gold", "One session of 3 hours or more", "longest_session", 180),
    ("night", "Night Owl", "🦉", "silver", "5 sessions started between 22:00 and 04:59", "night", 5),
    ("early", "Early Bird", "🐦", "silver", "5 sessions started between 05:00 and 07:59", "early", 5),
    ("weekend", "Weekend Warrior", "🏖️", "silver", "Meet your goal on 8 weekend days", "weekend_days", 8),
    ("perfect", "Perfect Week", "💎", "gold", "Meet your goal all 7 days of a calendar week", "perfect_weeks", 1),
    ("crusher", "Goal Crusher", "💥", "silver", "Reach 200% of your daily goal in one day", "best_ratio", 200),
    ("days50", "Consistent", "📅", "gold", "Meet your daily goal on 50 days", "goal_days", 50),
]
TITLES = [(1, "Rookie", "🌱"), (3, "Coder", "💻"), (5, "Hacker", "🕶️"), (8, "Architect", "🏛️"),
          (12, "Wizard", "🧙"), (18, "Legend", "🐉"), (25, "Mythic", "🌌")]

DEMOS = {
    "ada": dict(name="Ada Lovelace", emails=["ada@codewhiz.dev", "ada.work@codewhiz.dev"], avatar="🦄", theme="aurora",
                goal=60, days=150, p_old=0.9, p_new=1.0, cut=110, langs={"Python": 5, "Rust": 3, "C++": 2, "TypeScript": 2},
                hours=[5, 6, 7, 20, 21], problems=(2, 8), marathon=True, tagline="Elite habit, 100+ day streak"),
    "ben": dict(name="Ben Carter", emails=["ben@codewhiz.dev"], avatar="🚀", theme="cyber",
                goal=20, days=24, p_old=0.5, p_new=0.65, cut=7, langs={"Python": 4, "JavaScript": 2},
                hours=[17, 18, 19], problems=(0, 2), tagline="Just getting started"),
    "chitra": dict(name="Chitra Rao", emails=["chitra@codewhiz.dev", "chitra.dev@codewhiz.dev", "chitra.home@codewhiz.dev"],
                   avatar="🌐", theme="ocean", goal=40, days=100, p_old=0.8, p_new=0.88, cut=30,
                   langs={"Python": 3, "Java": 3, "Go": 2, "SQL": 2, "C": 2, "Kotlin": 1, "Swift": 1, "Rust": 1},
                   hours=[9, 13, 19], problems=(1, 6), tagline="Polyglot who codes in 8 languages"),
    "dev": dict(name="Dev Malhotra", emails=["dev@codewhiz.dev"], avatar="🐉", theme="sunset",
                goal=45, days=120, p_old=0.92, p_new=0.92, cut=60, gap=(2, 7), langs={"Java": 4, "SQL": 2, "Python": 2},
                hours=[8, 12, 21], problems=(1, 5), tagline="Comeback after a 7-day break"),
    "esha": dict(name="Esha Nair", emails=["esha@codewhiz.dev", "esha.night@codewhiz.dev"], avatar="🦉", theme="matrix",
                 goal=45, days=90, p_old=0.55, p_new=0.6, cut=20, p_weekend=1.0, langs={"C++": 4, "Python": 3, "Go": 1},
                 hours=[22, 23, 0, 1], problems=(2, 7), tagline="Night owl and weekend warrior"),
}

ACCENT = THEMES["cyber"][1]


# --------------------------------------------------------------------------- tiny ANSI helpers
def _tty() -> bool:
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def c(text, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _tty() else str(text)


def bold(t): return c(t, "1")
def dim(t): return c(t, "2")
def green(t): return c(t, "92")
def yellow(t): return c(t, "93")
def red(t): return c(t, "91")
def cyan(t): return c(t, "96")
def magenta(t): return c(t, "95")


def rgb(text, r: int, g: int, b: int) -> str:
    return f"\033[38;2;{r};{g};{b}m{text}\033[0m" if _tty() else str(text)


def acc(t): return rgb(t, *ACCENT)


def grad(text: str, c1, c2) -> str:
    if not _tty() or len(text) < 2:
        return text
    n = len(text) - 1
    return "".join(rgb(ch, *(int(c1[i] + (c2[i] - c1[i]) * k / n) for i in range(3))) for k, ch in enumerate(text))


def bar(frac: float, width: int = 28, col=None) -> str:
    frac = max(0.0, min(1.0, frac))
    full = int(round(frac * width))
    colour = col or (green if frac >= 1 else (yellow if frac >= .5 else red))
    return colour("█" * full) + dim("░" * (width - full))


def sparkline(values: list) -> str:
    ticks = "▁▂▃▄▅▆▇█"
    if not values:
        return ""
    hi = max(values) or 1
    return "".join(acc(ticks[min(7, int(v / hi * 7.999))]) if v > 0 else dim("·") for v in values)


def fmt_min(m) -> str:
    h, mm = divmod(int(m), 60)
    return f"{h}h {mm:02d}m" if h else f"{mm}m"


# --------------------------------------------------------------------------- database
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  daily_goal_minutes INTEGER NOT NULL DEFAULT 30,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  date TEXT NOT NULL,
  start_time TEXT,
  duration_minutes INTEGER NOT NULL CHECK(duration_minutes > 0),
  language TEXT NOT NULL,
  topic TEXT NOT NULL DEFAULT '',
  problems_solved INTEGER NOT NULL DEFAULT 0 CHECK(problems_solved >= 0),
  notes TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_user_date ON sessions(user_id, date);
CREATE TABLE IF NOT EXISTS goals(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type TEXT NOT NULL CHECK(type IN ('daily','weekly')),
  target_minutes INTEGER NOT NULL DEFAULT 0,
  target_problems INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS achievements(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  badge_name TEXT NOT NULL,
  earned_on TEXT NOT NULL,
  UNIQUE(user_id, badge_name)
);
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL,
  read INTEGER NOT NULL DEFAULT 0,
  UNIQUE(user_id, day)
);
CREATE TABLE IF NOT EXISTS user_emails(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  email TEXT NOT NULL UNIQUE,
  is_primary INTEGER NOT NULL DEFAULT 0,
  verified INTEGER NOT NULL DEFAULT 0,
  added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS login_codes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL,
  purpose TEXT NOT NULL,
  code_hash TEXT NOT NULL,
  expires_at REAL NOT NULL,
  created_at REAL NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_codes ON login_codes(email, purpose);
"""


def _migrate(conn: sqlite3.Connection):
    """Upgrade databases created by Codewhiz 1.x in place."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    for col, ddl in (("username", "TEXT"), ("avatar", "TEXT NOT NULL DEFAULT '💻'"),
                     ("theme", "TEXT NOT NULL DEFAULT 'cyber'")):
        if col not in cols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username ON users(username)")
    conn.execute("INSERT OR IGNORE INTO user_emails(user_id,email,is_primary,verified,added_at) "
                 "SELECT id,email,1,1,created_at FROM users")
    for r in conn.execute("SELECT id,email FROM users WHERE username IS NULL").fetchall():
        conn.execute("UPDATE users SET username=? WHERE id=?", (_free_username(conn, r["email"].split("@")[0]), r["id"]))
    conn.commit()


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    if path is None:
        HOME.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(HOME, 0o700)
        except OSError:
            pass
    conn = sqlite3.connect(str(path or DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.DatabaseError:
        pass
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


# --------------------------------------------------------------------------- security
class AuthError(Exception):
    pass


class ValidationError(Exception):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERS)
    return f"pbkdf2${PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, dk = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(calc.hex(), dk)
    except (ValueError, TypeError):
        return False


_DUMMY = None


def _dummy_hash() -> str:
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password("dummy-password-1")
    return _DUMMY


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def secret_key() -> bytes:
    env = os.environ.get("CODEWHIZ_SECRET")
    if env:
        return env.encode()
    HOME.mkdir(parents=True, exist_ok=True)
    if not SECRET_PATH.exists():
        SECRET_PATH.write_text(secrets.token_hex(32))
        try:
            os.chmod(SECRET_PATH, 0o600)
        except OSError:
            pass
    return SECRET_PATH.read_text().strip().encode()


def jwt_encode(uid: int, key: bytes, ttl: int = JWT_TTL, now: float | None = None) -> str:
    now = now if now is not None else time.time()
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"sub": uid, "iat": int(now), "exp": int(now + ttl)}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(key, f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


def jwt_decode(token: str, key: bytes, now: float | None = None) -> int:
    try:
        head, body, sig = token.split(".")
        good = _b64(hmac.new(key, f"{head}.{body}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            raise AuthError("bad signature")
        if json.loads(_unb64(head)).get("alg") != "HS256":
            raise AuthError("bad algorithm")
        claims = json.loads(_unb64(body))
        if claims["exp"] < (now if now is not None else time.time()):
            raise AuthError("token expired")
        return int(claims["sub"])
    except AuthError:
        raise
    except Exception as e:                      # malformed token
        raise AuthError("invalid token") from e


class LoginThrottle:
    """Simple in-memory brute-force guard: 5 failures -> 5 minute lockout per key."""

    def __init__(self, limit=5, window=300):
        self.limit, self.window, self.fails = limit, window, defaultdict(list)
        self.lock = threading.Lock()

    def blocked(self, key: str) -> bool:
        with self.lock:
            now = time.time()
            self.fails[key] = [t for t in self.fails[key] if now - t < self.window]
            return len(self.fails[key]) >= self.limit

    def fail(self, key: str):
        with self.lock:
            self.fails[key].append(time.time())

    def clear(self, key: str):
        with self.lock:
            self.fails.pop(key, None)


THROTTLE = LoginThrottle()


# --------------------------------------------------------------------------- e-mail delivery & one-time codes
def send_email(to: str, subject: str, body: str) -> bool:
    host = os.environ.get("CODEWHIZ_SMTP_HOST")
    if not host:
        return False
    msg = EmailMessage()
    msg["From"] = os.environ.get("CODEWHIZ_SMTP_FROM", "codewhiz@localhost")
    msg["To"], msg["Subject"] = to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, int(os.environ.get("CODEWHIZ_SMTP_PORT", "587")), timeout=15) as s:
            s.starttls()
            if os.environ.get("CODEWHIZ_SMTP_USER"):
                s.login(os.environ["CODEWHIZ_SMTP_USER"], os.environ.get("CODEWHIZ_SMTP_PASS", ""))
            s.send_message(msg)
        return True
    except Exception as e:
        print(f"[mail] e-mail to {to} failed: {e}", file=sys.stderr)
        return False


def deliver_code(email: str, code: str, purpose: str):
    """E-mail the code via SMTP; without SMTP settings print it to the console (local mode)."""
    what = "sign-in" if purpose == "login" else "verification"
    ok = send_email(email, f"Your Codewhiz {what} code",
                    f"Your Codewhiz {what} code is {code}. It expires in {CODE_TTL // 60} minutes.\n")
    if not ok and not QUIET:
        print(f"[mail] {what} code for {email}: {bold(code)}  (valid {CODE_TTL // 60} min)")


def _code_hash(email: str, code: str) -> str:
    return hmac.new(secret_key(), f"{email}|{code}".encode(), hashlib.sha256).hexdigest()


def issue_code(conn, email: str, purpose: str, now: float | None = None) -> str:
    now = now if now is not None else time.time()
    last = conn.execute("SELECT MAX(created_at) m FROM login_codes WHERE email=? AND purpose=?",
                        (email, purpose)).fetchone()["m"]
    if last and now - last < CODE_COOLDOWN:
        raise AuthError("please wait a few seconds before requesting another code")
    conn.execute("DELETE FROM login_codes WHERE email=? AND purpose=?", (email, purpose))
    code = f"{secrets.randbelow(10 ** 6):06d}"
    conn.execute("INSERT INTO login_codes(email,purpose,code_hash,expires_at,created_at) VALUES(?,?,?,?,?)",
                 (email, purpose, _code_hash(email, code), now + CODE_TTL, now))
    conn.commit()
    return code


def check_code(conn, email: str, purpose: str, code: str, now: float | None = None):
    now = now if now is not None else time.time()
    row = conn.execute("SELECT * FROM login_codes WHERE email=? AND purpose=? ORDER BY id DESC LIMIT 1",
                       (email, purpose)).fetchone()
    if not row or row["expires_at"] < now:
        raise AuthError("invalid or expired code")
    if row["attempts"] >= 5:
        raise AuthError("too many attempts - request a new code")
    conn.execute("UPDATE login_codes SET attempts=attempts+1 WHERE id=?", (row["id"],))
    if not hmac.compare_digest(row["code_hash"], _code_hash(email, str(code).strip())):
        conn.commit()
        raise AuthError("invalid or expired code")
    conn.execute("DELETE FROM login_codes WHERE id=?", (row["id"],))
    conn.commit()


# --------------------------------------------------------------------------- users, e-mails & login options
def _norm_email(e: str) -> str:
    e = (e or "").strip().lower()
    if not EMAIL_RE.match(e) or len(e) > 120:
        raise ValidationError("invalid e-mail address")
    return e


def _valid_username(u: str) -> str:
    u = (u or "").strip().lower()
    if not USERNAME_RE.match(u):
        raise ValidationError("username must be 3-24 characters: a-z 0-9 . _ -")
    return u


def _free_username(conn, base: str) -> str:
    base = (re.sub(r"[^a-z0-9_.-]", "", base.lower())[:20] or "coder").ljust(3, "0")
    cand, n = base, 1
    while conn.execute("SELECT 1 FROM users WHERE username=?", (cand,)).fetchone():
        n += 1
        cand = f"{base}{n}"
    return cand


def register_user(conn, name: str, email: str, password: str, goal: int = DEFAULT_DAILY_GOAL,
                  created: date | None = None, username: str | None = None, extra_emails=(),
                  avatar: str | None = None, theme: str | None = None) -> int:
    name, email = (name or "").strip(), _norm_email(email)
    if not (1 <= len(name) <= 60):
        raise ValidationError("name must be 1-60 characters")
    if len(password) < 8 or password.isalpha() or password.isdigit():
        raise ValidationError("password needs 8+ characters with letters and digits/symbols")
    if not (1 <= goal <= 1440):
        raise ValidationError("daily goal must be 1-1440 minutes")
    extras = [_norm_email(e) for e in extra_emails]
    uname = _valid_username(username) if username else _free_username(conn, email.split("@")[0])
    day = (created or date.today()).isoformat()
    try:
        cur = conn.execute(
            "INSERT INTO users(name,email,password_hash,daily_goal_minutes,created_at,username,avatar,theme)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (name, email, hash_password(password), goal, day, uname, avatar or "💻", theme or "cyber"))
        uid = cur.lastrowid
        for i, e in enumerate([email, *extras]):
            conn.execute("INSERT INTO user_emails(user_id,email,is_primary,verified,added_at) VALUES(?,?,?,1,?)",
                         (uid, e, 1 if i == 0 else 0, day))
        conn.execute("INSERT INTO goals(user_id,type,target_minutes) VALUES(?,?,?)", (uid, "daily", goal))
        conn.commit()
        return uid
    except sqlite3.IntegrityError:
        conn.rollback()
        raise ValidationError("an account with this e-mail or username already exists")


def find_user(conn, ident: str):
    """Login identifier = any verified e-mail of the account, or the username."""
    ident = (ident or "").strip().lower()
    if "@" in ident:
        return conn.execute("SELECT u.* FROM users u JOIN user_emails e ON e.user_id=u.id "
                            "WHERE e.email=? AND e.verified=1", (ident,)).fetchone()
    return conn.execute("SELECT * FROM users WHERE username=?", (ident,)).fetchone()


def authenticate(conn, ident: str, password: str) -> sqlite3.Row:
    """Login option 1: password with e-mail (any verified one) or username."""
    ident = (ident or "").strip().lower()
    if THROTTLE.blocked(ident):
        raise AuthError("too many failed attempts - try again in a few minutes")
    row = find_user(conn, ident)
    ok = verify_password(password, row["password_hash"] if row else _dummy_hash())   # keep timing similar
    if not (row and ok):
        THROTTLE.fail(ident)
        raise AuthError("invalid e-mail/username or password")
    THROTTLE.clear(ident)
    return row


def request_login_code(conn, email: str, now: float | None = None) -> str | None:
    """Login option 2: magic one-time code. Returns the code (or None if no such account)."""
    email = _norm_email(email)
    if not find_user(conn, email):
        return None                                   # callers answer generically (no account enumeration)
    code = issue_code(conn, email, "login", now)
    deliver_code(email, code, "login")
    return code


def login_with_code(conn, email: str, code: str, now: float | None = None) -> sqlite3.Row:
    email = (email or "").strip().lower()
    if THROTTLE.blocked(email):
        raise AuthError("too many failed attempts - try again in a few minutes")
    row = find_user(conn, email)
    try:
        if not row:
            raise AuthError("invalid or expired code")
        check_code(conn, email, "login", code, now)
    except AuthError:
        THROTTLE.fail(email)
        raise
    THROTTLE.clear(email)
    return row


def list_emails(conn, uid: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT email,is_primary,verified,added_at FROM user_emails WHERE user_id=? ORDER BY is_primary DESC,id", (uid,))]


def add_email(conn, uid: int, email: str) -> str:
    email = _norm_email(email)
    row = conn.execute("SELECT * FROM user_emails WHERE email=?", (email,)).fetchone()
    if row and (row["user_id"] != uid or row["verified"]):
        raise ValidationError("this e-mail is already registered")
    if not row:
        if conn.execute("SELECT COUNT(*) n FROM user_emails WHERE user_id=?", (uid,)).fetchone()["n"] >= MAX_EMAILS:
            raise ValidationError(f"you can link at most {MAX_EMAILS} e-mail addresses")
        conn.execute("INSERT INTO user_emails(user_id,email,is_primary,verified,added_at) VALUES(?,?,0,0,?)",
                     (uid, email, date.today().isoformat()))
        conn.commit()
    code = issue_code(conn, email, "verify")
    deliver_code(email, code, "verify")
    return code


def _own_email(conn, uid: int, email: str):
    row = conn.execute("SELECT * FROM user_emails WHERE email=? AND user_id=?", (_norm_email(email), uid)).fetchone()
    if not row:
        raise ValidationError("e-mail not found on your account")
    return row


def verify_email(conn, uid: int, email: str, code: str):
    row = _own_email(conn, uid, email)
    try:
        check_code(conn, row["email"], "verify", code)
    except AuthError as e:
        raise ValidationError(str(e))
    conn.execute("UPDATE user_emails SET verified=1 WHERE id=?", (row["id"],))
    conn.commit()


def set_primary_email(conn, uid: int, email: str):
    row = _own_email(conn, uid, email)
    if not row["verified"]:
        raise ValidationError("verify this e-mail first")
    conn.execute("UPDATE user_emails SET is_primary=0 WHERE user_id=?", (uid,))
    conn.execute("UPDATE user_emails SET is_primary=1 WHERE id=?", (row["id"],))
    conn.execute("UPDATE users SET email=? WHERE id=?", (row["email"], uid))
    conn.commit()


def remove_email(conn, uid: int, email: str):
    row = _own_email(conn, uid, email)
    if row["is_primary"]:
        raise ValidationError("the primary e-mail cannot be removed - make another one primary first")
    conn.execute("DELETE FROM user_emails WHERE id=?", (row["id"],))
    conn.commit()


def update_profile(conn, uid: int, name=None, username=None, avatar=None, theme=None):
    if name is not None:
        name = name.strip()
        if not 1 <= len(name) <= 60:
            raise ValidationError("name must be 1-60 characters")
        conn.execute("UPDATE users SET name=? WHERE id=?", (name, uid))
    if username is not None:
        try:
            conn.execute("UPDATE users SET username=? WHERE id=?", (_valid_username(username), uid))
        except sqlite3.IntegrityError:
            conn.rollback()
            raise ValidationError("that username is taken")
    if avatar is not None:
        if not 1 <= len(avatar.strip()) <= 8:
            raise ValidationError("avatar must be one emoji")
        conn.execute("UPDATE users SET avatar=? WHERE id=?", (avatar.strip(), uid))
    if theme is not None:
        if theme not in THEMES:
            raise ValidationError("unknown theme")
        conn.execute("UPDATE users SET theme=? WHERE id=?", (theme, uid))
    conn.commit()


def change_password(conn, uid: int, old: str, new: str):
    row = conn.execute("SELECT password_hash FROM users WHERE id=?", (uid,)).fetchone()
    if not verify_password(old, row["password_hash"]):
        raise ValidationError("current password is incorrect")
    if len(new) < 8 or new.isalpha() or new.isdigit():
        raise ValidationError("password needs 8+ characters with letters and digits/symbols")
    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new), uid))
    conn.commit()


# --------------------------------------------------------------------------- sessions CRUD
def _clean_text(v, field, maxlen, required=False) -> str:
    v = (v or "").strip()
    if required and not v:
        raise ValidationError(f"{field} is required")
    if len(v) > maxlen:
        raise ValidationError(f"{field} is too long (max {maxlen})")
    return v


def validate_session(d: dict, today: date | None = None) -> dict:
    today = today or date.today()
    try:
        minutes = int(d.get("duration_minutes"))
        problems = int(d.get("problems_solved", 0) or 0)
    except (TypeError, ValueError):
        raise ValidationError("minutes and problems must be whole numbers")
    if not (1 <= minutes <= 1440):
        raise ValidationError("duration must be between 1 and 1440 minutes")
    if not (0 <= problems <= 1000):
        raise ValidationError("problems solved must be between 0 and 1000")
    day = str(d.get("date") or today.isoformat())
    try:
        dd = date.fromisoformat(day)
    except ValueError:
        raise ValidationError("date must be YYYY-MM-DD")
    if dd > today:
        raise ValidationError("date cannot be in the future")
    return {
        "date": dd.isoformat(), "duration_minutes": minutes, "problems_solved": problems,
        "language": _clean_text(d.get("language"), "language", 40, True),
        "topic": _clean_text(d.get("topic"), "topic", 60),
        "notes": _clean_text(d.get("notes"), "notes", 500),
        "start_time": d.get("start_time") or None,
    }


def add_session(conn, uid: int, d: dict, today: date | None = None) -> tuple[int, list[dict]]:
    s = validate_session(d, today)
    cur = conn.execute(
        "INSERT INTO sessions(user_id,date,start_time,duration_minutes,language,topic,problems_solved,notes)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (uid, s["date"], s["start_time"], s["duration_minutes"], s["language"], s["topic"],
         s["problems_solved"], s["notes"]))
    conn.commit()
    return cur.lastrowid, evaluate_badges(conn, uid, today)


def update_session(conn, uid: int, sid: int, d: dict):
    row = conn.execute("SELECT * FROM sessions WHERE id=? AND user_id=?", (sid, uid)).fetchone()
    if not row:
        raise ValidationError("session not found")
    merged = {k: row[k] for k in row.keys()}
    merged.update({k: v for k, v in d.items() if v is not None})
    s = validate_session(merged)
    conn.execute("UPDATE sessions SET date=?,duration_minutes=?,language=?,topic=?,problems_solved=?,notes=?"
                 " WHERE id=? AND user_id=?",
                 (s["date"], s["duration_minutes"], s["language"], s["topic"], s["problems_solved"], s["notes"], sid, uid))
    conn.commit()


def delete_session(conn, uid: int, sid: int):
    cur = conn.execute("DELETE FROM sessions WHERE id=? AND user_id=?", (sid, uid))
    conn.commit()
    if not cur.rowcount:
        raise ValidationError("session not found")


def list_sessions(conn, uid: int, limit: int = 50):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM sessions WHERE user_id=? ORDER BY date DESC, id DESC LIMIT ?", (uid, limit))]


# --------------------------------------------------------------------------- analytics (report Section 6 + XP/badges)
def current_streak(active_days: set, today: date | None = None) -> int:
    """Algorithm 6.1: count back from today (or yesterday if today is still in progress)."""
    today = today or date.today()
    day = today if today in active_days else today - timedelta(days=1)
    streak = 0
    while day in active_days:
        streak += 1
        day -= timedelta(days=1)
    return streak


def longest_streak(active_days: set) -> int:
    best = run = 0
    prev = None
    for d in sorted(active_days):
        run = run + 1 if prev and d - prev == timedelta(days=1) else 1
        best, prev = max(best, run), d
    return best


def habit_score(active_days_30: int, goals_met_30: int, goals_set_30: int, streak: int) -> int:
    """Algorithm 6.2 (guards the division by zero noted in Section 6.7)."""
    consistency = active_days_30 / 30
    goal_rate = (goals_met_30 / goals_set_30) if goals_set_30 else 0.0
    streak_part = min(streak, 30) / 30
    return round(50 * consistency + 30 * goal_rate + 20 * streak_part)


def score_label(score: int) -> str:
    if score >= 85: return "Elite habit"
    if score >= 65: return "Strong habit"
    if score >= 40: return "Good, can improve"
    if score >= 20: return "Building up"
    return "Practice is irregular"


def level_info(xp: int) -> dict:
    lvl = int((1 + math.sqrt(1 + xp / 12.5)) / 2)
    title, sym = next((t, s) for m, t, s in reversed(TITLES) if lvl >= m)
    return {"level": lvl, "title": title, "symbol": sym, "floor_xp": 50 * lvl * (lvl - 1),
            "next_xp": 50 * (lvl + 1) * lvl}


def _insights(per_day, weekday, hours, today, goal, cur, today_min, n_sessions, total_min) -> list[dict]:
    out = []
    if sum(weekday):
        out.append(("📈", f"Your most productive day is {DAYS[max(range(7), key=lambda k: weekday[k])]}."))
    if sum(hours):
        out.append(("🕒", f"You focus best around {max(range(24), key=lambda k: hours[k]):02d}:00."))
    this7 = sum(per_day.get(today - timedelta(days=i), 0) for i in range(7))
    prev7 = sum(per_day.get(today - timedelta(days=i), 0) for i in range(7, 14))
    if prev7:
        pct = round((this7 - prev7) * 100 / prev7)
        out.append(("🚀" if pct >= 0 else "📉",
                    f"Last 7 days: {abs(pct)}% {'more' if pct >= 0 else 'less'} coding than the 7 days before."))
    elif this7:
        out.append(("🌟", "Great start - keep the momentum going!"))
    if n_sessions:
        out.append(("⏳", f"Your average session is {round(total_min / n_sessions)} minutes."))
    if cur and today_min < goal:
        out.append(("🔥", f"Code {goal - today_min} more minute(s) today to protect your {cur}-day streak."))
    return [{"icon": i, "text": t} for i, t in out]


def analytics(conn, uid: int, today: date | None = None) -> dict:
    today = today or date.today()
    user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    goal = user["daily_goal_minutes"]
    rows = conn.execute("SELECT date,start_time,duration_minutes m,language,topic,problems_solved p "
                        "FROM sessions WHERE user_id=?", (uid,)).fetchall()
    per_day: dict = defaultdict(int)
    lang: dict = defaultdict(int)
    topic: dict = defaultdict(int)
    weekday, hours = [0] * 7, [0] * 24
    problems = longest_sess = night = early = 0
    for r in rows:
        d = date.fromisoformat(r["date"])
        per_day[d] += r["m"]
        lang[r["language"]] += r["m"]
        weekday[d.weekday()] += r["m"]
        if r["topic"]:
            topic[r["topic"]] += r["m"]
        problems += r["p"]
        longest_sess = max(longest_sess, r["m"])
        if r["start_time"]:
            try:
                hr = datetime.fromisoformat(str(r["start_time"])[:19]).hour
                hours[hr] += r["m"]
                night += hr >= 22 or hr < 5
                early += 5 <= hr < 8
            except ValueError:
                pass
    active = {d for d, m in per_day.items() if m >= goal}
    cur, lng = current_streak(active, today), longest_streak(active)

    created = date.fromisoformat(user["created_at"])
    first = min([created] + list(per_day)) if per_day else created
    window = max(1, min(30, (today - first).days + 1))
    goals_set = window                                     # one daily goal per elapsed day
    goals_met = sum(1 for i in range(window) if (today - timedelta(days=i)) in active)
    active30 = sum(1 for i in range(30) if (today - timedelta(days=i)) in active)
    score = habit_score(active30, goals_met, goals_set, cur)

    wk0 = today - timedelta(days=today.weekday())
    week_min = sum(per_day.get(wk0 + timedelta(days=i), 0) for i in range(7))
    week_prob = sum(r["p"] for r in rows if date.fromisoformat(r["date"]) >= wk0)
    wg = conn.execute("SELECT target_minutes,target_problems FROM goals WHERE user_id=? AND type='weekly' AND active=1"
                      " ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    daily30 = [{"date": (today - timedelta(days=i)).isoformat(), "minutes": per_day.get(today - timedelta(days=i), 0)}
               for i in range(29, -1, -1)]

    weeks = {d - timedelta(days=d.weekday()) for d in active}
    metrics = {
        "sessions": len(rows), "longest": lng, "hours": sum(per_day.values()) / 60, "problems": problems,
        "languages": len(lang), "topics": len(topic), "longest_session": longest_sess, "night": night, "early": early,
        "weekend_days": sum(1 for d in active if d.weekday() >= 5),
        "perfect_weeks": sum(1 for w in weeks if all((w + timedelta(days=i)) in active for i in range(7))),
        "best_ratio": int(max(per_day.values()) * 100 / goal) if per_day else 0, "goal_days": len(active),
    }
    earned_on = {r["badge_name"]: r["earned_on"] for r in conn.execute(
        "SELECT badge_name,earned_on FROM achievements WHERE user_id=?", (uid,))}
    badges = []
    for key, name, sym, tier, desc, metric, target in BADGES:
        val = metrics[metric]
        badges.append({"key": key, "name": name, "symbol": sym, "tier": tier, "desc": desc,
                       "value": round(val, 1) if isinstance(val, float) else val, "target": target,
                       "progress": round(min(1.0, val / target), 3), "earned": val >= target or key in earned_on,
                       "earned_on": earned_on.get(key)})
    n_earned = sum(b["earned"] for b in badges)
    nxt = next((b for b in badges if not b["earned"] and BADGES[[x[0] for x in BADGES].index(b["key"])][5] == "longest"), None)
    total_min = sum(per_day.values())
    xp = int(total_min + 10 * problems + 5 * len(active) + 40 * n_earned)
    return {
        "user": {"name": user["name"], "email": user["email"]},
        "profile": {"username": user["username"], "avatar": user["avatar"], "theme": user["theme"]},
        "today": today.isoformat(), "daily_goal": goal, "today_minutes": per_day.get(today, 0),
        "current_streak": cur, "longest_streak": lng,
        "habit_score": score, "score_label": score_label(score),
        "components": {
            "consistency": round(active30 / 30, 3), "goal_rate": round(goals_met / goals_set, 3),
            "streak_part": round(min(cur, 30) / 30, 3), "active_days_30": active30,
            "goals_met": goals_met, "goals_set": goals_set},
        "xp": xp, "level": level_info(xp),
        "total_minutes": total_min, "total_problems": problems, "total_sessions": len(rows),
        "week": {"minutes": week_min, "problems": week_prob,
                 "target_minutes": wg["target_minutes"] if wg else 0,
                 "target_problems": wg["target_problems"] if wg else 0},
        "daily30": daily30,
        "heatmap": {d.isoformat(): m for d, m in per_day.items() if (today - d).days < 7 * 27},
        "languages": sorted(({"name": k, "minutes": v} for k, v in lang.items()), key=lambda x: -x["minutes"]),
        "topics": sorted(({"name": k, "minutes": v} for k, v in topic.items()), key=lambda x: -x["minutes"])[:8],
        "weekday": weekday, "hours": hours,
        "insights": _insights(per_day, weekday, hours, today, goal, cur, per_day.get(today, 0), len(rows), total_min),
        "badges": badges, "metrics": metrics,
        "next_badge": ({"name": nxt["name"], "symbol": nxt["symbol"], "days_left": max(0, nxt["target"] - cur)}
                       if nxt else None),
    }


def evaluate_badges(conn, uid: int, today: date | None = None) -> list[dict]:
    """Award every newly eligible badge once; returns the badges unlocked by this call."""
    earned = []
    for b in analytics(conn, uid, today)["badges"]:
        if b["value"] >= b["target"] or b["progress"] >= 1:
            cur = conn.execute("INSERT OR IGNORE INTO achievements(user_id,badge_name,earned_on) VALUES(?,?,?)",
                               (uid, b["key"], (today or date.today()).isoformat()))
            if cur.rowcount:
                earned.append({k: b[k] for k in ("key", "name", "symbol", "tier")})
    conn.commit()
    return earned


def leaderboard(conn, today: date | None = None, limit: int = 10) -> list[dict]:
    rows = []
    for u in conn.execute("SELECT id,name,username,avatar FROM users").fetchall():
        a = analytics(conn, u["id"], today)
        rows.append({"id": u["id"], "name": u["name"], "username": u["username"], "avatar": u["avatar"],
                     "xp": a["xp"], "level": a["level"]["level"], "title": a["level"]["title"],
                     "streak": a["current_streak"], "score": a["habit_score"]})
    rows.sort(key=lambda r: (-r["xp"], r["name"]))
    return rows[:limit]


def set_goals(conn, uid: int, daily, weekly, problems):
    if daily is not None:
        if not 1 <= daily <= 1440:
            raise ValidationError("daily goal must be 1-1440 minutes")
        conn.execute("UPDATE users SET daily_goal_minutes=? WHERE id=?", (daily, uid))
        conn.execute("UPDATE goals SET active=0 WHERE user_id=? AND type='daily'", (uid,))
        conn.execute("INSERT INTO goals(user_id,type,target_minutes) VALUES(?,?,?)", (uid, "daily", daily))
    if weekly is not None or problems is not None:
        if (weekly is not None and not 0 <= weekly <= 10080) or (problems is not None and not 0 <= problems <= 10000):
            raise ValidationError("weekly goal out of range")
        conn.execute("UPDATE goals SET active=0 WHERE user_id=? AND type='weekly'", (uid,))
        conn.execute("INSERT INTO goals(user_id,type,target_minutes,target_problems) VALUES(?,?,?,?)",
                     (uid, "weekly", weekly or 0, problems or 0))
    conn.commit()


# --------------------------------------------------------------------------- reminders (Section 6.9)
def reminder_for(conn, uid: int, today: date | None = None) -> str | None:
    a = analytics(conn, uid, today)
    left = a["daily_goal"] - a["today_minutes"]
    if left <= 0:
        return None
    msg = f"{left} more minute{'s' if left != 1 else ''} of coding needed today to reach your {a['daily_goal']}-minute goal."
    if a["current_streak"] > 0:
        msg += f" Keep your {a['current_streak']}-day streak alive!"
    return msg


def notify_user(conn, uid: int, today: date | None = None, email: bool = True) -> str | None:
    """Create today's reminder (once per day) and optionally mail it to every verified address."""
    today = today or date.today()
    msg = reminder_for(conn, uid, today)
    if not msg:
        return None
    cur = conn.execute("INSERT OR IGNORE INTO notifications(user_id,day,message,created_at) VALUES(?,?,?,?)",
                       (uid, today.isoformat(), msg, datetime.now().isoformat(timespec="seconds")))
    conn.commit()
    if not cur.rowcount:
        return None
    if email:
        name = conn.execute("SELECT name FROM users WHERE id=?", (uid,)).fetchone()["name"]
        for e in conn.execute("SELECT email FROM user_emails WHERE user_id=? AND verified=1", (uid,)).fetchall():
            send_email(e["email"], "Codewhiz reminder", f"Hi {name},\n\n{msg}\n")
    return msg


def run_reminders(conn, today: date | None = None, email: bool = True) -> list[tuple]:
    sent = []
    for u in conn.execute("SELECT id,email FROM users").fetchall():
        msg = notify_user(conn, u["id"], today, email)
        if msg:
            sent.append((u["email"], msg))
    return sent


def scheduler_loop(stop: threading.Event):
    """Evening job, like the node-cron task in the report."""
    last = None
    while not stop.wait(30):
        now = datetime.now()
        if now.hour == REMINDER_HOUR and last != now.date():
            last = now.date()
            try:
                c2 = connect()
                for e, m in run_reminders(c2):
                    print(f"[reminder] {e}: {m}")
                c2.close()
            except Exception as ex:
                print("[reminder] job failed:", ex, file=sys.stderr)


# --------------------------------------------------------------------------- demo personas
def _purge(conn, emails, username):
    ids = {r[0] for r in conn.execute(
        f"SELECT user_id FROM user_emails WHERE email IN ({','.join('?' * len(emails))})", emails)}
    ids |= {r[0] for r in conn.execute("SELECT id FROM users WHERE username=?", (username,))}
    for i in ids:
        conn.execute("DELETE FROM users WHERE id=?", (i,))
    conn.commit()


def seed_demo(conn, key: str = "ada") -> int:
    if key not in DEMOS:
        raise ValidationError("unknown demo - choose one of: " + ", ".join(DEMOS))
    cfg = DEMOS[key]
    _purge(conn, cfg["emails"], key)
    today = date.today()
    goal = cfg["goal"]
    uid = register_user(conn, cfg["name"], cfg["emails"][0], DEMO_PASSWORD, goal, created=today - timedelta(days=cfg["days"]),
                        username=key, extra_emails=cfg["emails"][1:], avatar=cfg["avatar"], theme=cfg["theme"])
    set_goals(conn, uid, goal, goal * 5, 15)
    rng = random.Random(f"codewhiz-{key}")
    langs, weights = list(cfg["langs"]), list(cfg["langs"].values())
    topics = ["arrays", "recursion", "strings", "graphs", "dp", "REST API", "linked lists", "sorting", "OOP",
              "trees", "hashing", "SQL joins"]

    def put(d, mins, hour):
        conn.execute(
            "INSERT INTO sessions(user_id,date,start_time,duration_minutes,language,topic,problems_solved,notes)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (uid, d.isoformat(), f"{d.isoformat()}T{hour:02d}:{rng.randint(0, 59):02d}:00", mins,
             rng.choices(langs, weights)[0], rng.choice(topics), rng.randint(*cfg["problems"]), ""))

    for i in range(cfg["days"], 0, -1):                 # today stays empty so reminders / streak "in progress" show
        d = today - timedelta(days=i)
        gap = cfg.get("gap")
        if gap and gap[0] <= i < gap[0] + gap[1]:
            continue
        p = cfg["p_new"] if i <= cfg["cut"] else cfg["p_old"]
        if d.weekday() >= 5:
            p = cfg.get("p_weekend", p)
        if rng.random() > p:
            if rng.random() < 0.35:                     # a short, below-goal session
                put(d, max(5, goal // 3), rng.choice(cfg["hours"]))
            continue
        total = max(goal, int(goal * rng.uniform(1.0, 1.9)))
        if cfg.get("marathon") and i % 37 == 0:
            total = 200
        parts = rng.choice([1, 1, 2])
        for k in range(parts):
            put(d, total // parts + (total % parts if k == 0 else 0), rng.choice(cfg["hours"]))
    conn.commit()
    evaluate_badges(conn, uid)
    return uid


def demo_login(conn, key: str) -> int:
    """Return the demo user id, (re)seeding the sandbox when it is missing or stale."""
    if key not in DEMOS:
        raise ValidationError("unknown demo")
    row = conn.execute("SELECT u.id FROM users u JOIN user_emails e ON e.user_id=u.id WHERE e.email=?",
                       (DEMOS[key]["emails"][0],)).fetchone()
    if row:
        last = conn.execute("SELECT MAX(date) d FROM sessions WHERE user_id=?", (row["id"],)).fetchone()["d"]
        if last and (date.today() - date.fromisoformat(last)).days <= 3:
            return row["id"]
    return seed_demo(conn, key)


# --------------------------------------------------------------------------- terminal views
def heat_cell(m: int, goal: int) -> str:
    if m <= 0:
        return rgb("■", 60, 64, 72)
    f = m / max(goal, 1)
    base = ACCENT
    k = .35 if f < .5 else .6 if f < 1 else .85 if f < 1.5 else 1.0
    return rgb("■", *(int(v * k) for v in base))


def render_calendar(a: dict, weeks: int = 26) -> str:
    today = date.fromisoformat(a["today"])
    start = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    heat, goal = a["heatmap"], a["daily_goal"]
    lines, labels = [], ["Mon", "   ", "Wed", "   ", "Fri", "   ", "Sun"]
    months = ""
    for w in range(weeks):
        d = start + timedelta(weeks=w)
        months += (d.strftime("%b")[:2] if d.day <= 7 else "  ") + " "
    lines.append("    " + dim(months.rstrip()))
    for dow in range(7):
        row = ""
        for w in range(weeks):
            d = start + timedelta(weeks=w, days=dow)
            row += "  " if d > today else heat_cell(heat.get(d.isoformat(), 0), goal) + " "
        lines.append(f"{dim(labels[dow])} {row}")
    legend = "    less " + " ".join(heat_cell(x, 100) for x in (0, 30, 80, 120, 180)) + " more"
    return "\n".join(lines + [dim(legend)])


def render_dashboard(a: dict) -> str:
    global ACCENT
    ACCENT = THEMES.get(a["profile"]["theme"], THEMES["cyber"])[1]
    L, w, out = a["level"], 66, []
    out.append(acc("╔" + "═" * w + "╗"))
    out.append(acc("║") + grad("  CODEWHIZ · Coding Habit Monitor".ljust(w), ACCENT, (129, 140, 248)) + acc("║"))
    out.append(acc("║") + bold(f"  {a['user']['name']}  (@{a['profile']['username']})   Lv {L['level']} · {L['title']}".ljust(w)) + acc("║"))
    out.append(acc("╚" + "═" * w + "╝"))
    frac = (a["xp"] - L["floor_xp"]) / max(1, L["next_xp"] - L["floor_xp"])
    out.append(f"\n {a['profile']['avatar']} {L['symbol']} {bold('LEVEL ' + str(L['level']))}  {bar(frac, 26, acc)}  "
               f"{a['xp']} / {L['next_xp']} XP")
    s, cp = a["habit_score"], a["components"]
    out.append(f"\n {bold('HABIT SCORE')}  {bold(str(s).rjust(3))}/100  {bar(s / 100, 30)}  {magenta(a['score_label'])}")
    out.append(dim(f"   consistency {cp['active_days_30']}/30 (×50) · goals {cp['goals_met']}/{cp['goals_set']} (×30)"
                   f" · streak {min(a['current_streak'], 30)}/30 (×20)"))
    fire = "🔥" if a["current_streak"] else "💤"
    out.append(f"\n {fire} {bold('Current streak')} {green(str(a['current_streak']))} days    "
               f"🏆 {bold('Longest')} {yellow(str(a['longest_streak']))} days")
    tm, g = a["today_minutes"], a["daily_goal"]
    out.append(f"\n {bold('Today ')}  {bar(tm / g)}  {fmt_min(tm)} / {fmt_min(g)}"
               + (green("  ✔ goal met") if tm >= g else yellow(f"  {fmt_min(g - tm)} to go")))
    wk = a["week"]
    if wk["target_minutes"]:
        out.append(f" {bold('Week  ')}  {bar(wk['minutes'] / wk['target_minutes'])}  "
                   f"{fmt_min(wk['minutes'])} / {fmt_min(wk['target_minutes'])}")
    if wk["target_problems"]:
        out.append(f" {bold('Solved ')}  {bar(wk['problems'] / wk['target_problems'])}  "
                   f"{wk['problems']} / {wk['target_problems']} problems")
    out.append(f"\n {bold('Last 30 days')}  {sparkline([d['minutes'] for d in a['daily30']])}")
    out.append(f" {bold('Totals')}  {fmt_min(a['total_minutes'])} coded · {a['total_problems']} problems · "
               f"{a['total_sessions']} sessions")
    if a["languages"]:
        tot = sum(x["minutes"] for x in a["languages"]) or 1
        out.append(f"\n {bold('Languages')}")
        for x in a["languages"][:6]:
            out.append(f"   {x['name'][:12].ljust(12)} {bar(x['minutes'] / tot, 24, acc)} {x['minutes'] * 100 // tot:>3}%")
    if a["topics"]:
        out.append(f"\n {bold('Top topics')}  " + dim(" · ").join(f"{t['name']} ({fmt_min(t['minutes'])})" for t in a["topics"][:5]))
    got = [b for b in a["badges"] if b["earned"]]
    out.append(f"\n {bold('Badges')}  {len(got)}/{len(a['badges'])} unlocked   "
               + (" ".join(rgb(b["symbol"], *TIERS[b["tier"]]) for b in got) or dim("none yet")))
    if a["next_badge"]:
        nb = a["next_badge"]
        out.append(dim(f"   next streak badge: {nb['symbol']} {nb['name']} in {nb['days_left']} day(s)   ·   run `badges` for the full gallery"))
    if a["insights"]:
        out.append(f"\n {bold('Insights')}")
        out.extend(f"   {i['icon']} {i['text']}" for i in a["insights"][:4])
    out.append(f"\n {bold('Activity')}\n{render_calendar(a)}")
    return "\n".join(out)


def render_badges(a: dict) -> str:
    out = [bold(f"Badge gallery · {sum(b['earned'] for b in a['badges'])}/{len(a['badges'])} unlocked\n")]
    for tier in TIERS:
        group = [b for b in a["badges"] if b["tier"] == tier]
        if not group:
            continue
        out.append(rgb(f"━━ {tier.upper()} ━━", *TIERS[tier]))
        for b in group:
            if b["earned"]:
                out.append(f"  {rgb(b['symbol'], *TIERS[tier])}  {bold(b['name']):<26} {dim(b['desc'])}  "
                           + green("✔ " + (b["earned_on"] or "earned")))
            else:
                out.append(f"  {dim('🔒')}  {b['name']:<18} {dim(b['desc'])}  {bar(b['progress'], 10, dim)} "
                           f"{dim(str(b['value']) + '/' + str(b['target']))}")
        out.append("")
    return "\n".join(out)


# --------------------------------------------------------------------------- CLI plumbing
def save_token(tok: str):
    HOME.mkdir(parents=True, exist_ok=True)
    TOKEN_PATH.write_text(tok)
    try:
        os.chmod(TOKEN_PATH, 0o600)
    except OSError:
        pass


def current_uid(conn) -> int:
    try:
        uid = jwt_decode(TOKEN_PATH.read_text().strip(), secret_key())
    except (OSError, AuthError):
        raise AuthError("not logged in - run: codewhiz login <e-mail or username>")
    if not conn.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
        raise AuthError("account no longer exists - please log in again")
    return uid


def ask_password(prompt="Password: ") -> str:
    return getpass.getpass(prompt) if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")


def ask_line(prompt: str) -> str:
    return input(prompt).strip() if sys.stdin.isatty() else sys.stdin.readline().strip()


def announce(badges: list):
    for b in badges:
        print(rgb(f"  🎉 Badge unlocked: {b['symbol']} {b['name']} ({b['tier']})", *TIERS[b["tier"]]))


def cmd_register(conn, a):
    pw = ask_password()
    if pw != ask_password("Confirm : "):
        raise ValidationError("passwords do not match")
    uid = register_user(conn, a.name, a.email, pw, a.goal, username=a.username)
    save_token(jwt_encode(uid, secret_key()))
    print(green(f"Account created and logged in as {a.email}"))


def cmd_login(conn, a):
    if a.code:
        row = login_with_code(conn, a.identifier, ask_line("One-time code: "))
    else:
        row = authenticate(conn, a.identifier, ask_password())
    save_token(jwt_encode(row["id"], secret_key()))
    print(green(f"Welcome back, {row['name']}!"))


def cmd_code(conn, a):
    request_login_code(conn, a.email)
    print("If an account uses that e-mail, a sign-in code has been sent (valid 10 minutes).")
    print(dim("Then run: codewhiz login " + a.email + " --code"))


def cmd_logout(conn, a):
    TOKEN_PATH.unlink(missing_ok=True)
    print("Logged out.")


def cmd_whoami(conn, a):
    u = conn.execute("SELECT * FROM users WHERE id=?", (current_uid(conn),)).fetchone()
    print(f"{u['avatar']} {u['name']} (@{u['username']}) <{u['email']}>  ·  daily goal {u['daily_goal_minutes']} min  ·  theme {u['theme']}")


def cmd_email(conn, a):
    uid = current_uid(conn)
    if a.action == "list":
        for e in list_emails(conn, uid):
            tags = [green("primary")] if e["is_primary"] else []
            tags.append(green("verified") if e["verified"] else yellow("unverified"))
            print(f"  {e['email']:<36} {' · '.join(tags)}")
        return
    if not a.address:
        raise ValidationError("an e-mail address is required")
    if a.action == "add":
        add_email(conn, uid, a.address)
        print(green(f"Verification code sent to {a.address}. Run: codewhiz email verify {a.address} <code>"))
    elif a.action == "verify":
        verify_email(conn, uid, a.address, a.code or ask_line("Code: "))
        print(green("E-mail verified."))
    elif a.action == "primary":
        set_primary_email(conn, uid, a.address)
        print(green(f"{a.address} is now your primary e-mail."))
    elif a.action == "remove":
        remove_email(conn, uid, a.address)
        print(green("E-mail removed."))


def cmd_profile(conn, a):
    uid = current_uid(conn)
    update_profile(conn, uid, a.name, a.username, a.avatar, a.theme)
    print(green("Profile updated.") + dim("   themes: " + ", ".join(THEMES)))


def cmd_passwd(conn, a):
    change_password(conn, current_uid(conn), ask_password("Current password: "), ask_password("New password: "))
    print(green("Password changed."))


def cmd_add(conn, a):
    uid = current_uid(conn)
    sid, badges = add_session(conn, uid, dict(
        duration_minutes=a.minutes, language=a.lang, topic=a.topic, problems_solved=a.problems,
        notes=a.notes, date=a.date, start_time=datetime.now().isoformat(timespec="seconds") if not a.date else None))
    print(green(f"Session #{sid} saved ({a.minutes} min {a.lang})."))
    announce(badges)


def cmd_start(conn, a):
    uid = current_uid(conn)
    started = datetime.now()
    stop = {"flag": False}
    signal.signal(signal.SIGINT, lambda *_: stop.update(flag=True))
    print(f"⏱  Timer started for {bold(a.lang)}{' / ' + a.topic if a.topic else ''}. Press Ctrl+C to stop & save.")
    while not stop["flag"]:
        el = int((datetime.now() - started).total_seconds())
        sys.stdout.write(f"\r  {cyan(f'{el // 3600:02d}:{el % 3600 // 60:02d}:{el % 60:02d}')}   ")
        sys.stdout.flush()
        time.sleep(0.2)
    secs = int((datetime.now() - started).total_seconds())
    print()
    if secs < 10:
        print(yellow("Under 10 seconds - discarded."))
        return
    minutes = max(1, round(secs / 60))
    sid, badges = add_session(conn, uid, dict(
        duration_minutes=minutes, language=a.lang, topic=a.topic, problems_solved=a.problems,
        start_time=started.isoformat(timespec="seconds"), date=started.date().isoformat()))
    print(green(f"Saved session #{sid}: {minutes} min."))
    announce(badges)


def cmd_log(conn, a):
    rows = list_sessions(conn, current_uid(conn), a.limit)
    print(bold(f"{'ID':>4}  {'Date':10}  {'Min':>4}  {'Language':10}  {'Topic':16}  Solved"))
    for r in rows:
        print(f"{r['id']:>4}  {r['date']}  {r['duration_minutes']:>4}  {r['language'][:10]:10}  {r['topic'][:16]:16}  {r['problems_solved']:>4}")
    if not rows:
        print(dim("  no sessions yet - try `add` or `start`"))


def cmd_edit(conn, a):
    update_session(conn, current_uid(conn), a.id, dict(
        duration_minutes=a.minutes, language=a.lang, topic=a.topic, problems_solved=a.problems, date=a.date))
    print(green(f"Session #{a.id} updated."))


def cmd_rm(conn, a):
    delete_session(conn, current_uid(conn), a.id)
    print(green(f"Session #{a.id} deleted."))


def cmd_goal(conn, a):
    uid = current_uid(conn)
    if a.daily is None and a.weekly is None and a.problems is None:
        raise ValidationError("give at least one of --daily, --weekly, --problems")
    set_goals(conn, uid, a.daily, a.weekly, a.problems)
    print(green("Goals updated."))


def cmd_stats(conn, a):
    data = analytics(conn, current_uid(conn))
    print(json.dumps(data, indent=2) if a.json else render_dashboard(data))


def cmd_calendar(conn, a):
    data = analytics(conn, current_uid(conn))
    global ACCENT
    ACCENT = THEMES.get(data["profile"]["theme"], THEMES["cyber"])[1]
    print(render_calendar(data, a.weeks))


def cmd_badges(conn, a):
    print(render_badges(analytics(conn, current_uid(conn))))


def cmd_leaderboard(conn, a):
    me = current_uid(conn)
    print(bold(f"{'#':>2}  {'Coder':<22} {'Lv':>3}  {'XP':>6}  {'Streak':>6}  Score"))
    for i, r in enumerate(leaderboard(conn), 1):
        medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(i, "  ")
        line = f"{i:>2}  {r['avatar']} {r['name'][:19]:<19} {r['level']:>3}  {r['xp']:>6}  {r['streak']:>6}  {r['score']:>5}  {medal}"
        print(green(line) if r["id"] == me else line)


def cmd_remind(conn, a):
    if a.now:
        sent = run_reminders(conn, email=not a.no_email)
        for e, m in sent:
            print(f"→ {e}: {m}")
        if not sent:
            print(green("Everyone has met today's goal (or was already reminded)."))
    else:
        print(reminder_for(conn, current_uid(conn)) or green("Goal already met today - no reminder needed."))


def cmd_export(conn, a):
    rows = list_sessions(conn, current_uid(conn), 100000)
    if a.format == "json":
        print(json.dumps(rows, indent=2))
        return
    w = csv.DictWriter(sys.stdout, fieldnames=["id", "date", "start_time", "duration_minutes", "language",
                                              "topic", "problems_solved", "notes"], extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)


def cmd_demos(conn, a):
    print(bold("Demo accounts") + dim(f"   (password for all: {DEMO_PASSWORD})\n"))
    for k, d in DEMOS.items():
        print(f" {d['avatar']}  {bold(d['name']):<22} {dim('@' + k):<10} {d['tagline']}")
        print(dim(f"      e-mails: {', '.join(d['emails'])}   ·   theme: {d['theme']}"))
    print(dim("\nCreate them with `codewhiz demo --all` (or `demo ada`), then log in with any e-mail or username."))


def cmd_demo(conn, a):
    keys = list(DEMOS) if a.all else [a.key or "ada"]
    first = None
    for k in keys:
        uid = seed_demo(conn, k)
        first = first or uid
        print(green(f"Created demo '{k}'") + dim(f"  ({DEMOS[k]['name']} · {', '.join(DEMOS[k]['emails'])})"))
    print(f"  password for every demo: {DEMO_PASSWORD}")
    save_token(jwt_encode(first, secret_key()))
    print(f"  you're now logged in as the first one - try `stats`, `badges`, `leaderboard` or `serve`")


# --------------------------------------------------------------------------- web server
def _int(v, default=None):
    if v in (None, ""):
        return default
    try:
        return int(v)
    except (TypeError, ValueError):
        raise ValidationError("a whole number is expected")


class Handler(BaseHTTPRequestHandler):
    server_version = "Codewhiz/2.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if os.environ.get("CODEWHIZ_VERBOSE"):
            super().log_message(fmt, *args)

    # -- helpers
    def _send(self, code: int, body: bytes, ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; base-uri 'none'; form-action 'self'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj).encode())

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536:
            raise ValidationError("request too large")
        if not n:
            return {}
        try:
            data = json.loads(self.rfile.read(n))
        except ValueError:
            raise ValidationError("invalid JSON")
        if not isinstance(data, dict):
            raise ValidationError("JSON object expected")
        return data

    def _uid(self, conn) -> int:
        h = self.headers.get("Authorization", "")
        if not h.startswith("Bearer "):
            raise AuthError("missing token")
        uid = jwt_decode(h[7:], secret_key())
        if not conn.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
            raise AuthError("unknown user")
        return uid

    # -- routing
    def do_GET(self): self._route("GET")
    def do_POST(self): self._route("POST")
    def do_PUT(self): self._route("PUT")
    def do_DELETE(self): self._route("DELETE")

    def _route(self, method: str):
        u = urlparse(self.path)
        path = u.path.rstrip("/") or "/"
        if method == "GET" and path == "/":
            return self._send(200, WEB_UI.encode(), "text/html")
        if not path.startswith("/api/"):
            return self._json(404, {"error": "not found"})
        conn = connect()
        try:
            self._api(conn, method, path, parse_qs(u.query))
        except AuthError as e:
            self._json(401, {"error": str(e)})
        except ValidationError as e:
            self._json(400, {"error": str(e)})
        except Exception as e:
            print("[server] error:", repr(e), file=sys.stderr)
            self._json(500, {"error": "internal error"})
        finally:
            conn.close()

    def _token(self, uid):
        return self._json(200, {"token": jwt_encode(uid, secret_key())})

    def _api(self, conn, method, path, q):
        # ---- public: every way to get a token
        if method == "GET" and path == "/api/demos":
            if not ALLOW_DEMO:
                raise ValidationError("demo logins are disabled on this server")
            return self._json(200, [{"key": k, "name": v["name"], "avatar": v["avatar"], "tagline": v["tagline"],
                                     "theme": v["theme"]} for k, v in DEMOS.items()])
        if method == "POST" and path == "/api/auth/register":
            b = self._body()
            uid = register_user(conn, str(b.get("name", "")), str(b.get("email", "")), str(b.get("password", "")),
                                _int(b.get("daily_goal"), DEFAULT_DAILY_GOAL), username=(b.get("username") or None))
            return self._json(201, {"token": jwt_encode(uid, secret_key())})
        if method == "POST" and path == "/api/auth/login":
            b = self._body()
            row = authenticate(conn, str(b.get("identifier") or b.get("email") or ""), str(b.get("password", "")))
            return self._token(row["id"])
        if method == "POST" and path == "/api/auth/code/request":
            code = request_login_code(conn, str(self._body().get("email", "")))
            return self._json(200, {"ok": True, **({"dev_code": code} if DEV_CODES and code else {})})
        if method == "POST" and path == "/api/auth/code/verify":
            b = self._body()
            row = login_with_code(conn, str(b.get("email", "")), str(b.get("code", "")))
            return self._token(row["id"])
        if method == "POST" and path == "/api/auth/demo":
            if not ALLOW_DEMO:
                raise ValidationError("demo logins are disabled on this server")
            return self._token(demo_login(conn, str(self._body().get("key", ""))))

        uid = self._uid(conn)                                   # everything below needs a valid JWT
        if method == "GET" and path == "/api/analytics":
            return self._json(200, analytics(conn, uid))
        if method == "GET" and path == "/api/leaderboard":
            return self._json(200, [dict(r, you=r["id"] == uid) for r in leaderboard(conn)])
        if method == "GET" and path == "/api/sessions":
            return self._json(200, list_sessions(conn, uid, min(_int(q.get("limit", ["50"])[0], 50), 500)))
        if method == "POST" and path == "/api/sessions":
            sid, badges = add_session(conn, uid, self._body())
            return self._json(201, {"id": sid, "new_badges": badges})
        m = re.fullmatch(r"/api/sessions/(\d+)", path)
        if m and method == "PUT":
            update_session(conn, uid, int(m[1]), self._body())
            return self._json(200, {"ok": True})
        if m and method == "DELETE":
            delete_session(conn, uid, int(m[1]))
            return self._json(200, {"ok": True})
        if method == "GET" and path == "/api/export":
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=["id", "date", "start_time", "duration_minutes", "language", "topic",
                                                "problems_solved", "notes"], extrasaction="ignore")
            w.writeheader()
            w.writerows(list_sessions(conn, uid, 100000))
            return self._send(200, buf.getvalue().encode(), "text/csv",
                              {"Content-Disposition": 'attachment; filename="codewhiz-sessions.csv"'})
        if method == "PUT" and path == "/api/goals":
            b = self._body()
            set_goals(conn, uid, _int(b.get("daily")), _int(b.get("weekly")), _int(b.get("problems")))
            return self._json(200, {"ok": True})
        if method == "GET" and path == "/api/notifications":
            if q.get("refresh"):
                notify_user(conn, uid, email=False)
            rows = [dict(r) for r in conn.execute(
                "SELECT id,day,message,read FROM notifications WHERE user_id=? ORDER BY day DESC LIMIT 20", (uid,))]
            return self._json(200, rows)
        if method == "POST" and path == "/api/notifications/read":
            conn.execute("UPDATE notifications SET read=1 WHERE user_id=?", (uid,))
            conn.commit()
            return self._json(200, {"ok": True})
        # ---- profile, e-mails, security
        if method == "GET" and path == "/api/profile":
            u = conn.execute("SELECT name,username,avatar,theme FROM users WHERE id=?", (uid,)).fetchone()
            return self._json(200, dict(u))
        if method == "PUT" and path == "/api/profile":
            b = self._body()
            update_profile(conn, uid, b.get("name"), b.get("username"), b.get("avatar"), b.get("theme"))
            return self._json(200, {"ok": True})
        if method == "GET" and path == "/api/emails":
            return self._json(200, list_emails(conn, uid))
        if method == "POST" and path == "/api/emails":
            code = add_email(conn, uid, str(self._body().get("email", "")))
            return self._json(200, {"ok": True, **({"dev_code": code} if DEV_CODES else {})})
        if method == "POST" and path == "/api/emails/verify":
            b = self._body()
            verify_email(conn, uid, str(b.get("email", "")), str(b.get("code", "")))
            return self._json(200, {"ok": True})
        if method == "POST" and path == "/api/emails/primary":
            set_primary_email(conn, uid, str(self._body().get("email", "")))
            return self._json(200, {"ok": True})
        if method == "POST" and path == "/api/emails/remove":
            remove_email(conn, uid, str(self._body().get("email", "")))
            return self._json(200, {"ok": True})
        if method == "POST" and path == "/api/password":
            b = self._body()
            change_password(conn, uid, str(b.get("old", "")), str(b.get("new", "")))
            return self._json(200, {"ok": True})
        return self._json(404, {"error": "not found"})


def cmd_serve(conn, a):
    global DEV_CODES, ALLOW_DEMO
    DEV_CODES, ALLOW_DEMO = a.dev, not a.no_demo
    stop = threading.Event()
    threading.Thread(target=scheduler_loop, args=(stop,), daemon=True).start()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    url = f"http://{a.host}:{a.port}"
    print(f"🚀 Codewhiz dashboard: {bold(url)}   (Ctrl+C to stop)")
    print(dim(f"   reminder job at {REMINDER_HOUR:02d}:00 · demo logins {'ON' if ALLOW_DEMO else 'OFF'}"
              f" · one-time codes are {'returned to the page (dev)' if DEV_CODES else 'printed here or e-mailed (SMTP)'}"))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        srv.server_close()


# --------------------------------------------------------------------------- self-test
def cmd_selftest(conn, a):
    import unittest
    os.environ.setdefault("CODEWHIZ_SECRET", "selftest-secret-key")

    class T(unittest.TestCase):
        def setUp(self):
            globals()["QUIET"] = True
            self.db = connect(":memory:")
            self.today = date(2026, 12, 18)           # a Friday, as in Table 6.5

        def test_streak_table_6_5(self):
            mon = date(2026, 12, 14)
            active = {mon, mon + timedelta(1), mon + timedelta(3)}      # Mon, Tue, Thu active
            self.assertEqual(current_streak(active, self.today), 1)     # Fri in progress -> count from Thu
            self.assertEqual(longest_streak(active), 2)

        def test_streak_edges(self):
            self.assertEqual(current_streak(set(), self.today), 0)
            self.assertEqual(current_streak({self.today}, self.today), 1)
            self.assertEqual(current_streak({self.today - timedelta(2)}, self.today), 0)

        def test_habit_score_table_6_6(self):
            self.assertEqual(habit_score(30, 30, 30, 30), 100)
            self.assertEqual(habit_score(18, 20, 25, 5), 57)
            self.assertEqual(habit_score(3, 3, 10, 0), 14)
            self.assertEqual(habit_score(0, 0, 0, 0), 0)                # no-goals guard

        def test_passwords_and_jwt(self):
            h = hash_password("Secret#123")
            self.assertTrue(verify_password("Secret#123", h))
            self.assertFalse(verify_password("secret#123", h))
            k = b"k" * 32
            t = jwt_encode(7, k)
            self.assertEqual(jwt_decode(t, k), 7)
            with self.assertRaises(AuthError): jwt_decode(t[:-2] + "xx", k)
            with self.assertRaises(AuthError): jwt_decode(t, b"other-key")
            with self.assertRaises(AuthError): jwt_decode(jwt_encode(7, k, ttl=-5), k)
            with self.assertRaises(AuthError): jwt_decode("garbage", k)

        def test_validation(self):
            uid = register_user(self.db, "A", "a@x.io", "Passw0rd!", 30, created=self.today - timedelta(5))
            for bad in (dict(duration_minutes=0, language="Py"), dict(duration_minutes=30, language=""),
                        dict(duration_minutes=30, language="Py", date="2027-01-01"),
                        dict(duration_minutes=30, language="Py", problems_solved=-1)):
                with self.assertRaises(ValidationError): add_session(self.db, uid, bad, self.today)
            with self.assertRaises(ValidationError): register_user(self.db, "B", "a@x.io", "Passw0rd!")
            with self.assertRaises(ValidationError): register_user(self.db, "B", "bad", "Passw0rd!")
            with self.assertRaises(ValidationError): register_user(self.db, "B", "b@x.io", "short")
            with self.assertRaises(ValidationError): register_user(self.db, "B", "b@x.io", "Passw0rd!", username="a!")

        def test_badges_once_and_isolation(self):
            u1 = register_user(self.db, "A", "a@x.io", "Passw0rd!", 30, created=self.today - timedelta(10))
            u2 = register_user(self.db, "B", "b@x.io", "Passw0rd!", 30, created=self.today - timedelta(10))
            seen = []
            for i in range(3):
                _, b = add_session(self.db, u1, dict(duration_minutes=30, language="Py",
                                                      date=(self.today - timedelta(2 - i)).isoformat()), self.today)
                seen.append([x["key"] for x in b])
            self.assertEqual(seen, [["first"], [], ["streak3"]])
            self.assertEqual(evaluate_badges(self.db, u1, self.today), [])          # stored only once
            self.assertEqual([b for b in analytics(self.db, u2, self.today)["badges"] if b["earned"]], [])
            sid = list_sessions(self.db, u1)[0]["id"]
            with self.assertRaises(ValidationError): delete_session(self.db, u2, sid)

        def test_badge_catalog_and_levels(self):
            self.assertEqual(len({b[0] for b in BADGES}), len(BADGES))              # unique keys
            self.assertTrue(all(b[3] in TIERS for b in BADGES))
            self.assertEqual(level_info(0)["level"], 1)
            self.assertEqual(level_info(100)["level"], 2)
            self.assertEqual(level_info(99)["level"], 1)
            self.assertGreater(level_info(5000)["level"], level_info(1000)["level"])

        def test_analytics_and_reminder(self):
            u = register_user(self.db, "A", "a@x.io", "Passw0rd!", 45, created=self.today - timedelta(3))
            add_session(self.db, u, dict(duration_minutes=20, language="Py", topic="dp", problems_solved=2,
                                         date=self.today.isoformat(), start_time="2026-12-18T23:10:00"), self.today)
            add_session(self.db, u, dict(duration_minutes=30, language="Java",
                                         date=self.today.isoformat()), self.today)
            a = analytics(self.db, u, self.today)
            self.assertEqual(a["today_minutes"], 50)                    # sessions summed per day
            self.assertEqual(a["current_streak"], 1)
            self.assertEqual(a["metrics"]["night"], 1)
            self.assertIsNone(reminder_for(self.db, u, self.today))     # goal met -> no reminder
            self.assertEqual(len(run_reminders(self.db, self.today + timedelta(1), email=False)), 1)
            self.assertEqual(len(run_reminders(self.db, self.today + timedelta(1), email=False)), 0)  # once/day

        def test_multiple_emails_and_logins(self):
            uid = register_user(self.db, "Ann", "ann@x.io", "Passw0rd!", 30, username="ann_c")
            code = add_email(self.db, uid, "ann.two@x.io")
            with self.assertRaises(AuthError): authenticate(self.db, "ann.two@x.io", "Passw0rd!")   # unverified
            with self.assertRaises(ValidationError): verify_email(self.db, uid, "ann.two@x.io", "000000" if code != "000000" else "111111")
            verify_email(self.db, uid, "ann.two@x.io", code)
            for ident in ("ann@x.io", "ann.two@x.io", "ANN_C", "Ann.Two@X.io"):
                self.assertEqual(authenticate(self.db, ident, "Passw0rd!")["id"], uid)
            set_primary_email(self.db, uid, "ann.two@x.io")
            self.assertEqual(self.db.execute("SELECT email FROM users WHERE id=?", (uid,)).fetchone()[0], "ann.two@x.io")
            with self.assertRaises(ValidationError): remove_email(self.db, uid, "ann.two@x.io")      # primary
            remove_email(self.db, uid, "ann@x.io")
            self.assertEqual(len(list_emails(self.db, uid)), 1)
            other = register_user(self.db, "Bob", "bob@x.io", "Passw0rd!")
            with self.assertRaises(ValidationError): add_email(self.db, other, "ann.two@x.io")       # taken
            for i in range(MAX_EMAILS - 1): add_email(self.db, other, f"bob{i}@x.io")
            with self.assertRaises(ValidationError): add_email(self.db, other, "one.too.many@x.io")

        def test_magic_code_login(self):
            register_user(self.db, "Cy", "cy@x.io", "Passw0rd!")
            now = time.time()
            self.assertIsNone(request_login_code(self.db, "ghost@x.io", now))                         # no enumeration
            code = request_login_code(self.db, "cy@x.io", now)
            with self.assertRaises(AuthError): request_login_code(self.db, "cy@x.io", now + 1)        # cooldown
            wrong = "000000" if code != "000000" else "111111"
            with self.assertRaises(AuthError): login_with_code(self.db, "cy@x.io", wrong, now + 2)
            self.assertEqual(login_with_code(self.db, "cy@x.io", code, now + 3)["name"], "Cy")
            with self.assertRaises(AuthError): login_with_code(self.db, "cy@x.io", code, now + 4)    # single use
            code2 = request_login_code(self.db, "cy@x.io", now + 100)
            with self.assertRaises(AuthError): login_with_code(self.db, "cy@x.io", code2, now + 100 + CODE_TTL + 5)  # expired

        def test_demo_personas(self):
            ids = {k: seed_demo(self.db, k) for k in DEMOS}
            self.assertEqual(len(set(ids.values())), len(DEMOS))
            for k, uid in ids.items():
                a = analytics(self.db, uid)
                self.assertTrue(0 <= a["habit_score"] <= 100, k)
                self.assertEqual(len(a["badges"]), len(BADGES))
                self.assertEqual(len(list_emails(self.db, uid)), len(DEMOS[k]["emails"]))
                for e in DEMOS[k]["emails"]:
                    self.assertEqual(authenticate(self.db, e, DEMO_PASSWORD)["id"], uid)
                self.assertEqual(authenticate(self.db, k, DEMO_PASSWORD)["id"], uid)
            ada = analytics(self.db, ids["ada"])
            self.assertGreaterEqual(ada["current_streak"], 100)
            self.assertTrue(next(b for b in ada["badges"] if b["key"] == "streak100")["earned"])
            self.assertGreaterEqual(analytics(self.db, ids["chitra"])["metrics"]["languages"], 6)
            self.assertGreaterEqual(analytics(self.db, ids["esha"])["metrics"]["night"], 5)
            self.assertLessEqual(analytics(self.db, ids["dev"])["current_streak"], 1)                # comeback persona
            self.assertEqual(seed_demo(self.db, "ben") > 0, True)                                    # re-seed is idempotent
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0], len(DEMOS))
            self.assertEqual(leaderboard(self.db)[0]["username"], "ada")

        def test_throttle(self):
            th = LoginThrottle(limit=3, window=60)
            for _ in range(3): th.fail("x")
            self.assertTrue(th.blocked("x"))
            th.clear("x")
            self.assertFalse(th.blocked("x"))

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(T)
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if res.wasSuccessful() else 1)


# --------------------------------------------------------------------------- web UI (single page, no external assets)
WEB_UI = r"""<!doctype html><html lang="en" data-theme="cyber"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Codewhiz</title>
<meta name="color-scheme" content="dark light">
<style>
:root,[data-theme=cyber]{--bg:#060a12;--bg2:#0c1424;--card:rgba(16,24,40,.72);--line:rgba(120,150,200,.18);--tx:#e8eefb;--mut:#8b99b5;--acc:#5eead4;--acc2:#818cf8;--glow:rgba(94,234,212,.35);--on:#04201c;--h0:#18233a;--h1:#0d4a45;--h2:#117a70;--h3:#22b8a6;--h4:#5eead4}
[data-theme=aurora]{--bg:#0b0715;--bg2:#171028;--card:rgba(26,17,48,.72);--line:rgba(170,130,240,.2);--acc:#c084fc;--acc2:#f472b6;--glow:rgba(192,132,252,.38);--on:#1a0a2b;--h0:#231a3d;--h1:#4a1f7a;--h2:#7e35c4;--h3:#a45cf0;--h4:#e0a6ff}
[data-theme=sunset]{--bg:#120806;--bg2:#241210;--card:rgba(40,20,16,.72);--line:rgba(250,150,100,.2);--acc:#fb923c;--acc2:#f43f5e;--glow:rgba(251,146,60,.38);--on:#2a1204;--h0:#2e1a15;--h1:#6b2a12;--h2:#b8460f;--h3:#f0741f;--h4:#ffb870}
[data-theme=matrix]{--bg:#020a05;--bg2:#06150b;--card:rgba(8,28,16,.74);--line:rgba(90,230,130,.18);--acc:#4ade80;--acc2:#a3e635;--glow:rgba(74,222,128,.35);--on:#03200d;--h0:#0c2414;--h1:#0f4a24;--h2:#168a3f;--h3:#2fc05d;--h4:#8cf5ac}
[data-theme=ocean]{--bg:#030d18;--bg2:#08213a;--card:rgba(10,30,52,.72);--line:rgba(90,170,240,.2);--acc:#38bdf8;--acc2:#6366f1;--glow:rgba(56,189,248,.38);--on:#031a2a;--h0:#10294a;--h1:#0c4a78;--h2:#0e78b8;--h3:#2aa5e8;--h4:#8fdcff}
[data-theme=paper]{--bg:#eef1f9;--bg2:#e0e6f5;--card:rgba(255,255,255,.82);--line:rgba(60,80,130,.16);--tx:#111a30;--mut:#5a6785;--acc:#4f46e5;--acc2:#0ea5e9;--glow:rgba(79,70,229,.25);--on:#fff;--h0:#e3e8f4;--h1:#c7d2fe;--h2:#a5b4fc;--h3:#818cf8;--h4:#4f46e5}
:root{--ok:#34d399;--warn:#fbbf24;--bad:#f87171}
[hidden]{display:none!important}*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);font:15px/1.5 "Segoe UI",system-ui,-apple-system,Roboto,sans-serif;min-height:100vh;overflow-x:hidden}
body::before{content:"";position:fixed;inset:0;z-index:-2;background:radial-gradient(900px 500px at 12% -10%,var(--glow),transparent 60%),radial-gradient(700px 500px at 100% 10%,color-mix(in srgb,var(--acc2) 30%,transparent),transparent 60%),linear-gradient(var(--bg),var(--bg2))}
body::after{content:"";position:fixed;inset:0;z-index:-1;opacity:.5;background-image:linear-gradient(var(--line) 1px,transparent 1px),linear-gradient(90deg,var(--line) 1px,transparent 1px);background-size:46px 46px;-webkit-mask-image:radial-gradient(circle at 50% 0,#000,transparent 75%);mask-image:radial-gradient(circle at 50% 0,#000,transparent 75%)}
h1{font-size:19px;margin:0;letter-spacing:.2px}.grad{background:linear-gradient(90deg,var(--acc),var(--acc2));-webkit-background-clip:text;background-clip:text;color:transparent}
.mut{color:var(--mut)}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
header{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:12px 20px;border-bottom:1px solid var(--line);position:sticky;top:0;backdrop-filter:blur(16px);background:color-mix(in srgb,var(--bg) 70%,transparent);z-index:5}
.logo{display:inline-grid;place-items:center;width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,var(--acc),var(--acc2));color:var(--on);font:700 14px ui-monospace,Consolas,monospace;margin-right:8px}
main{max-width:1180px;margin:0 auto;padding:16px;display:grid;gap:14px;grid-template-columns:repeat(12,1fr)}
.card{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:16px;min-width:0;backdrop-filter:blur(14px);box-shadow:0 18px 50px -28px var(--glow);transition:border-color .25s}
.card:hover{border-color:color-mix(in srgb,var(--acc) 45%,var(--line))}
.card h2{font-size:13px;color:var(--mut);margin:0 0 10px;font-weight:600;letter-spacing:.02em}
.s3{grid-column:span 3}.s4{grid-column:span 4}.s5{grid-column:span 5}.s6{grid-column:span 6}.s7{grid-column:span 7}.s8{grid-column:span 8}.s12{grid-column:span 12}
@media(max-width:900px){.s3,.s4,.s5,.s6,.s7,.s8{grid-column:span 12}}
.big{font-size:42px;font-weight:700;line-height:1;font-variant-numeric:tabular-nums}
input,select,button{font:inherit;color:var(--tx);background:color-mix(in srgb,var(--bg) 70%,transparent);border:1px solid var(--line);border-radius:10px;padding:8px 11px;min-width:0}
input:focus,button:focus-visible{outline:2px solid var(--acc);outline-offset:1px}
button{cursor:pointer;background:linear-gradient(135deg,var(--acc),var(--acc2));color:var(--on);border:0;font-weight:600;transition:transform .15s,filter .15s}
button:hover:not(:disabled){transform:translateY(-1px);filter:brightness(1.08)}button:disabled{opacity:.45;cursor:default}
button.ghost{background:transparent;color:var(--tx);border:1px solid var(--line)}button.ghost:hover:not(:disabled){border-color:var(--acc)}
button.danger{background:transparent;color:var(--bad);border:1px solid var(--line);padding:3px 9px}
form{display:grid;gap:8px}.g2{display:grid;grid-template-columns:1fr 1fr;gap:8px}label{display:grid;gap:4px;font-size:12px}
.pbar{height:9px;border-radius:9px;background:var(--h0);overflow:hidden}.pbar i{display:block;height:100%;background:linear-gradient(90deg,var(--acc2),var(--acc));border-radius:9px;transition:width .8s cubic-bezier(.2,.8,.2,1)}
table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left}th{color:var(--mut);font-weight:600}
svg text{fill:var(--mut);font-size:10px}
.timer{font:700 36px ui-monospace,Menlo,Consolas,monospace;letter-spacing:2px}.timer.run{color:var(--acc);text-shadow:0 0 18px var(--glow)}
.hero{display:flex;gap:14px;align-items:center}.avatar{width:68px;height:68px;border-radius:20px;display:grid;place-items:center;font-size:36px;background:linear-gradient(135deg,color-mix(in srgb,var(--acc) 30%,transparent),color-mix(in srgb,var(--acc2) 30%,transparent));border:1px solid var(--line)}
.lvl{display:inline-block;padding:2px 10px;border-radius:99px;background:linear-gradient(90deg,var(--acc),var(--acc2));color:var(--on);font-weight:700;font-size:12px}
.flame{display:inline-block;font-size:30px;filter:grayscale(1);opacity:.5}.flame.on{filter:none;opacity:1;animation:fl 1.6s ease-in-out infinite}
@keyframes fl{50%{transform:scale(1.14) rotate(-4deg)}}
.note{border-left:3px solid var(--acc);padding:6px 10px;margin:6px 0;background:color-mix(in srgb,var(--bg) 55%,transparent);border-radius:8px;font-size:14px}
.bgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.bcard{--tc:#999;position:relative;padding:12px;border-radius:14px;border:1px solid var(--line);display:grid;gap:3px;text-align:center;overflow:hidden;background:color-mix(in srgb,var(--bg) 40%,transparent)}
.bcard.bronze{--tc:#cd7f32}.bcard.silver{--tc:#c8d0de}.bcard.gold{--tc:#ffd040}.bcard.platinum{--tc:#7debfa}.bcard.diamond{--tc:#b388ff}
.bcard .bsym{font-size:32px;filter:grayscale(1);opacity:.45}.bcard small{color:var(--mut);font-size:12px}
.bcard.on{border-color:var(--tc);box-shadow:0 0 22px -6px var(--tc),inset 0 0 28px -18px var(--tc)}.bcard.on .bsym{filter:none;opacity:1;text-shadow:0 0 16px var(--tc)}
.bcard.on::after{content:"";position:absolute;inset:0;background:linear-gradient(115deg,transparent 40%,rgba(255,255,255,.18) 50%,transparent 60%);transform:translateX(-120%);transition:transform .7s}.bcard.on:hover::after{transform:translateX(120%)}
.tier{font-size:11px;color:var(--tc);font-weight:700;text-transform:capitalize}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}.tabs button{background:transparent;color:var(--mut);border:1px solid var(--line);padding:6px 11px;font-weight:500}.tabs button.on{background:linear-gradient(135deg,var(--acc),var(--acc2));color:var(--on);border:0;font-weight:700}
#auth{min-height:100vh;display:grid;place-items:center;padding:16px}.authcard{width:min(460px,100%);padding:24px}.err{color:var(--bad);min-height:1.3em;font-size:13px}
.demos{display:grid;grid-template-columns:1fr 1fr;gap:8px}.demo{display:grid;gap:2px;text-align:left;background:color-mix(in srgb,var(--bg) 55%,transparent);color:var(--tx);border:1px solid var(--line);padding:10px;font-weight:400}.demo:hover:not(:disabled){border-color:var(--acc)}.demo .dav{font-size:26px}.demo small{color:var(--mut)}
.sw{width:22px;height:22px;border-radius:50%;padding:0;border:2px solid var(--line)}.chip{padding:4px 8px;font-size:20px;background:transparent;border:1px solid var(--line)}.chip.on{border-color:var(--acc);background:color-mix(in srgb,var(--acc) 20%,transparent)}
#modal,#pal{position:fixed;inset:0;background:rgba(0,0,0,.55);backdrop-filter:blur(5px);display:grid;place-items:start center;padding-top:8vh;z-index:20}.sheet{width:min(660px,94vw);max-height:84vh;overflow:auto}
.erow{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:7px 0;border-bottom:1px solid var(--line)}.erow .em{flex:1;min-width:160px;word-break:break-all}
.tag{font-size:11px;padding:2px 8px;border-radius:99px;border:1px solid var(--line)}.tag.ok{color:var(--ok);border-color:var(--ok)}.tag.warn{color:var(--warn);border-color:var(--warn)}
.pi{padding:9px 12px;border-radius:9px;cursor:pointer}.pi:hover,.pi.sel{background:color-mix(in srgb,var(--acc) 18%,transparent)}
.lb{display:grid;grid-template-columns:30px 34px 1fr auto;gap:8px;align-items:center;padding:6px 8px;border-radius:10px}.lb.you{background:color-mix(in srgb,var(--acc) 16%,transparent)}
#toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:var(--card);backdrop-filter:blur(12px);border:1px solid var(--acc);padding:10px 18px;border-radius:12px;display:none;z-index:30;box-shadow:0 0 30px -6px var(--glow)}
#fx{position:fixed;inset:0;pointer-events:none;z-index:40}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}

/* CodeWhiz readability refresh: clear hierarchy, larger text, calmer badge area. */
body{font-size:17px;line-height:1.65}
h1{font-size:30px;line-height:1.2;letter-spacing:.1px}
.card h2{font-size:19px;line-height:1.3;color:var(--tx);font-weight:750;margin-bottom:14px}
header{padding:15px 24px}
.logo{width:38px;height:38px;font-size:17px;border-radius:11px}
main{gap:17px;padding:22px}
.card{padding:21px}
label{font-size:15px}
input,select,button{font-size:16px;padding:11px 14px}
table{font-size:16px}
td,th{padding:10px 11px}
.timer{font-size:44px}
.authcard h1{font-size:32px}
.tabs button{font-size:15px;padding:9px 13px}
.authcard .mut,.mut{font-size:14px}
/* Keep all 24 achievements, but reduce badge-card clutter and improve scanning. */
.bgrid{grid-template-columns:repeat(auto-fill,minmax(145px,1fr));gap:9px}
.bcard{padding:9px 10px;border-radius:12px;gap:3px;box-shadow:none}
.bcard .bsym{font-size:26px}
.bcard small{font-size:12px;line-height:1.35}
.tier{font-size:11px;letter-spacing:.04em}
.tag{font-size:13px;padding:4px 9px}
.note{font-size:15px;padding:8px 11px}
.pi{font-size:16px;padding:11px 13px}
@media(max-width:600px){
  body{font-size:16px}
  header{padding:11px 14px}
  main{padding:12px;gap:11px}
  .card{padding:16px;border-radius:15px}
  h1{font-size:26px}
  .card h2{font-size:17px}
  .big{font-size:38px}
  .timer{font-size:36px}
  .bgrid{grid-template-columns:repeat(2,minmax(0,1fr))}
  .demos{grid-template-columns:1fr}
}
</style></head><body>
<div id="auth" hidden><div class="card authcard">
 <div class="row" style="margin-bottom:4px"><span class="logo">&lt;/&gt;</span><h1>Code<span class="grad">whiz</span></h1></div>
 <p class="mut" style="margin:0 0 6px">Build a coding habit that sticks. Pick how you want to sign in.</p>
 <div class="tabs" id="tabs"><button data-t="pw" class="on">🔑 Password</button><button data-t="code">✉️ One-time code</button><button data-t="demo">🎮 Try a demo</button><button data-t="reg">✨ Sign up</button></div>
 <form id="f-pw"><input id="pid" placeholder="E-mail or username" autocomplete="username" required><input id="ppw" type="password" placeholder="Password" autocomplete="current-password" required><button>Log in</button></form>
 <small class="mut" style="display:block;margin-top:8px">Demo password: <b>Demo@1234</b>. Use <b>ada@codewhiz.dev</b> or choose “Try a demo”.</small>
 <form id="f-code" hidden><input id="cem" type="email" placeholder="Any e-mail linked to your account" required><input id="ccode" placeholder="6-digit code" maxlength="6" inputmode="numeric" hidden><button id="cbtn">Send code</button><small class="mut" id="chint">We send a code that works once and expires in 10 minutes.</small></form>
 <div id="f-demo" class="demos" hidden></div>
 <form id="f-reg" hidden><div class="g2"><input id="rname" placeholder="Name" maxlength="60" required><input id="runame" placeholder="Username (optional)" maxlength="24"></div><input id="rem" type="email" placeholder="E-mail" required><div class="g2"><input id="rpw" type="password" placeholder="Password (8+ chars)" autocomplete="new-password" required><input id="rgoal" type="number" min="1" max="1440" value="30" title="Daily goal in minutes"></div><button>Create account</button></form>
 <div class="err" id="aerr"></div>
 <div class="row mut" style="font-size:12px;gap:6px">Theme: <span id="authThemes" class="row" style="gap:6px"></span></div>
</div></div>

<div id="app" hidden>
<header><div class="row"><span class="logo">&lt;/&gt;</span><h1>Code<span class="grad">whiz</span></h1></div>
<div class="row"><span id="themes" class="row" style="gap:6px"></span><button class="ghost" id="kbtn" title="Command palette (Ctrl+K)">⌘K</button><button class="ghost" id="bell" title="Notifications">🔔 <span id="nn">0</span></button><button class="ghost" id="setbtn">⚙️ Settings</button><button class="ghost" id="logout">Log out</button></div></header>
<main>
 <section class="card s4"><div class="hero"><div class="avatar" id="hav">💻</div><div style="min-width:0"><div style="font-weight:700;font-size:18px" id="hname"></div><div class="mut" id="huser"></div><div class="row" style="gap:8px;margin-top:4px"><span class="lvl" id="lvl">Lv 1</span><span id="htitle"></span></div></div></div>
  <div class="pbar" style="margin-top:14px"><i id="xpbar" style="width:0"></i></div><div class="mut" style="font-size:12px;margin-top:4px" id="xptxt"></div></section>
 <section class="card s4"><h2>Habit score</h2><div class="row" style="flex-wrap:nowrap"><svg id="ring" width="118" height="118" viewBox="0 0 120 120"></svg><div><div class="big" id="score">0</div><div class="mut" id="slabel"></div></div></div><div class="mut" id="comp" style="font-size:12px;margin-top:8px"></div></section>
 <section class="card s4"><h2>Streaks</h2><div class="row" style="gap:26px"><div><div class="big" id="cur">0</div><div class="mut"><span class="flame" id="flame" style="font-size:16px">🔥</span> current</div></div><div><div class="big" id="lng">0</div><div class="mut">🏆 longest</div></div></div><div class="mut" id="nextb" style="margin-top:10px;font-size:13px"></div></section>

 <section class="card s4"><h2>Today and this week</h2><div id="today" class="mut"></div><div class="pbar"><i id="tbar" style="width:0"></i></div><div id="week" class="mut" style="margin-top:12px"></div><div class="pbar"><i id="wbar" style="width:0"></i></div><div id="notes" style="margin-top:10px"></div></section>
 <section class="card s4"><h2>Focus timer</h2><div class="timer" id="clock">00:00:00</div><form id="timerForm" style="margin-top:8px" onsubmit="return false"><div class="g2"><input id="tlang" placeholder="Language" value="Python" required maxlength="40"><input id="ttopic" placeholder="Topic" maxlength="60"></div><div class="row"><button type="button" id="tstart">Start</button><button type="button" class="ghost" id="tstop" disabled>Stop and save</button></div></form></section>
 <section class="card s4"><h2>Log a session</h2><form id="manual"><div class="g2"><input id="mmin" type="number" min="1" max="1440" placeholder="Minutes" required><input id="mprob" type="number" min="0" placeholder="Problems solved"></div><div class="g2"><input id="mlang" placeholder="Language" required maxlength="40"><input id="mtopic" placeholder="Topic" maxlength="60"></div><input id="mdate" type="date"><button>Add session</button></form></section>

 <section class="card s12"><h2>Activity, last 26 weeks</h2><div style="overflow-x:auto"><svg id="heat"></svg></div></section>
 <section class="card s8"><h2>Minutes per day, last 30 days</h2><svg id="bars" viewBox="0 0 600 170" style="width:100%"></svg></section>
 <section class="card s4"><h2>Languages</h2><div class="row" style="flex-wrap:nowrap;align-items:flex-start"><svg id="donut" width="120" height="120" viewBox="0 0 120 120"></svg><div id="langs" style="font-size:13px;min-width:0"></div></div></section>
 <section class="card s6"><h2>Your rhythm</h2><svg id="wd" viewBox="0 0 300 100" style="width:100%"></svg><svg id="hr" viewBox="0 0 300 64" style="width:100%;margin-top:6px"></svg></section>
 <section class="card s6"><h2>Insights and goals</h2><div id="ins"></div><form id="goals" style="margin-top:10px"><div class="g2"><label class="mut">Daily minutes<input id="gd" type="number" min="1" max="1440"></label><label class="mut">Weekly minutes<input id="gw" type="number" min="0"></label></div><label class="mut">Weekly problems<input id="gp" type="number" min="0"></label><button>Save goals</button></form></section>

 <section class="card s12"><div class="row" style="justify-content:space-between"><h2 style="margin:0">Badges <span id="bsum" class="mut"></span></h2><div class="tabs" id="bf" style="margin:0"><button data-f="all" class="on">All</button><button data-f="earned">Unlocked</button><button data-f="locked">Locked</button></div></div><div class="bgrid" id="bgrid" style="margin-top:12px"></div></section>
 <section class="card s5"><h2>Leaderboard</h2><div id="lb"></div></section>
 <section class="card s7"><h2>Recent sessions</h2><div style="overflow-x:auto"><table><thead><tr><th>Date</th><th>Min</th><th>Language</th><th>Topic</th><th>Solved</th><th></th></tr></thead><tbody id="rows"></tbody></table></div></section>
</main></div>
<div id="modal" hidden><div class="card sheet" id="sheet"></div></div><div id="pal" hidden><div class="card sheet" style="width:min(520px,94vw)" id="psheet"></div></div>
<div id="toast" role="status"></div><canvas id="fx"></canvas>
<script>
const $=id=>document.getElementById(id),NS="http://www.w3.org/2000/svg";
const PAL=["#5eead4","#818cf8","#f472b6","#fbbf24","#34d399","#60a5fa","#fb923c"];
const THEMES=[["cyber","Cyber Teal","#5eead4"],["aurora","Aurora Violet","#c084fc"],["sunset","Sunset Blaze","#fb923c"],["matrix","Matrix Green","#4ade80"],["ocean","Deep Ocean","#38bdf8"],["paper","Paper Light","#4f46e5"]];
const AVATARS=["💻","🦄","🚀","🧠","🐍","🦊","🐉","🤖","👾","🧙","🦉","⚡"];
let token=null,t0=null,tick=null,bf="all",codeSent=false;
try{token=sessionStorage.getItem("cw")}catch(e){}
const store=(k,v)=>{try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){return null}};
function h(t,p,...c){const e=document.createElement(t);for(const k in(p||{})){if(k==="class")e.className=p[k];else if(k.startsWith("on"))e[k]=p[k];else e.setAttribute(k,p[k])}
  c.flat().filter(x=>x!==null&&x!==undefined&&x!==false).forEach(x=>e.append(x.nodeType?x:document.createTextNode(x)));return e}
function el(tag,attrs={},text){const e=document.createElementNS(NS,tag);for(const k in attrs)e.setAttribute(k,attrs[k]);if(text!=null)e.textContent=text;return e}
function toast(m,ms=3800){const t=$("toast");t.textContent=m;t.style.display="block";clearTimeout(toast.h);toast.h=setTimeout(()=>t.style.display="none",ms)}
async function api(path,method="GET",body){
  const r=await fetch("/api"+path,{method,headers:{"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{})},body:body?JSON.stringify(body):undefined});
  const d=await r.json().catch(()=>({}));if(r.status===401&&token&&!path.startsWith("/auth")){logout();throw new Error("Session expired - please sign in again")}
  if(!r.ok)throw new Error(d.error||"Request failed");return d}
function setToken(t){token=t;try{sessionStorage.setItem("cw",t)}catch(e){}}
function logout(){token=null;try{sessionStorage.removeItem("cw")}catch(e){}closeAll();show()}
function applyTheme(t,save){document.documentElement.dataset.theme=t;store("cwtheme",t);if(save&&token)api("/profile","PUT",{theme:t}).catch(()=>{})}
function swatches(box){box.replaceChildren(...THEMES.map(([k,n,c])=>h("button",{type:"button",class:"sw",title:n,"aria-label":n,style:"background:"+c,onclick:()=>applyTheme(k,true)})))}
function show(){$("auth").hidden=!!token;$("app").hidden=!token;if(token){load();resumeTimer()}else tab("pw")}
/* ---------- sign-in */
function tab(t){document.querySelectorAll("#tabs button").forEach(b=>b.classList.toggle("on",b.dataset.t===t));["pw","code","demo","reg"].forEach(x=>$("f-"+x).hidden=x!==t);$("aerr").textContent="";if(t==="demo")loadDemos()}
document.querySelectorAll("#tabs button").forEach(b=>b.onclick=()=>tab(b.dataset.t));
async function doAuth(path,body){$("aerr").textContent="";try{const d=await api(path,"POST",body);setToken(d.token);show()}catch(x){$("aerr").textContent=x.message}}
$("f-pw").onsubmit=e=>{e.preventDefault();doAuth("/auth/login",{identifier:$("pid").value,password:$("ppw").value});$("ppw").value=""};
$("f-code").onsubmit=async e=>{e.preventDefault();$("aerr").textContent="";
  if(!codeSent){try{const d=await api("/auth/code/request","POST",{email:$("cem").value});codeSent=true;$("ccode").hidden=false;$("ccode").focus();$("cbtn").textContent="Verify and log in";
     $("chint").textContent=d.dev_code?"Dev mode - your code is "+d.dev_code:"If that e-mail is linked to an account, a code is on its way. Without SMTP it is printed in the server console."}catch(x){$("aerr").textContent=x.message}}
  else doAuth("/auth/code/verify",{email:$("cem").value,code:$("ccode").value})};
$("f-reg").onsubmit=e=>{e.preventDefault();doAuth("/auth/register",{name:$("rname").value,username:$("runame").value,email:$("rem").value,password:$("rpw").value,daily_goal:+$("rgoal").value})};
async function loadDemos(){const box=$("f-demo");try{const ds=await api("/demos");box.replaceChildren(h("div",{class:"mut",style:"grid-column:1/-1;margin-bottom:4px"},"Choose a persona to enter instantly. Password login also works with ada@codewhiz.dev / Demo@1234."),...ds.map(d=>h("button",{class:"demo",type:"button",onclick:()=>{applyTheme(d.theme);doAuth("/auth/demo",{key:d.key})}},h("span",{class:"dav"},d.avatar),h("b",{},d.name),h("small",{},d.tagline))))}catch(x){box.textContent=x.message}}
/* ---------- helpers */
const fm=m=>m>=60?Math.floor(m/60)+"h "+String(m%60).padStart(2,"0")+"m":m+"m";
function count(e,to){const from=+e.dataset.v||0;e.dataset.v=to;const s=performance.now();(function f(n){const k=Math.min(1,(n-s)/700);e.textContent=Math.round(from+(to-from)*(1-Math.pow(1-k,3)));if(k<1)requestAnimationFrame(f)})(s)}
function ring(v){const g=$("ring");g.replaceChildren();const r=48,C=2*Math.PI*r;
  const d=el("defs"),lg=el("linearGradient",{id:"rg",x1:0,y1:0,x2:1,y2:1});lg.append(el("stop",{offset:"0%",style:"stop-color:var(--acc)"}),el("stop",{offset:"100%",style:"stop-color:var(--acc2)"}));d.append(lg);g.append(d);
  g.append(el("circle",{cx:60,cy:60,r,fill:"none","stroke-width":10,stroke:"var(--h0)"}));
  const c=el("circle",{cx:60,cy:60,r,fill:"none","stroke-width":10,stroke:"url(#rg)","stroke-linecap":"round","stroke-dasharray":C,"stroke-dashoffset":C,transform:"rotate(-90 60 60)",style:"transition:stroke-dashoffset 1.1s cubic-bezier(.2,.8,.2,1)"});g.append(c);
  requestAnimationFrame(()=>c.setAttribute("stroke-dashoffset",C*(1-v/100)))}
function heat(a){const g=$("heat");g.replaceChildren();const W=26,cs=15,today=new Date(a.today+"T00:00:00");
  const dow=(today.getDay()+6)%7,start=new Date(today);start.setDate(start.getDate()-dow-7*(W-1));
  g.setAttribute("width",W*cs+34);g.setAttribute("height",7*cs+22);
  ["Mon","Wed","Fri"].forEach((t,i)=>g.append(el("text",{x:0,y:34+i*2*cs-2},t)));
  for(let w=0;w<W;w++)for(let d=0;d<7;d++){const dt=new Date(start);dt.setDate(dt.getDate()+w*7+d);if(dt>today)continue;
   const k=dt.toLocaleDateString("sv-SE"),m=a.heatmap[k]||0,f=m/a.daily_goal,lv=m<=0?0:f<.5?1:f<1?2:f<1.5?3:4;
   const r=el("rect",{x:30+w*cs,y:18+d*cs,width:cs-3,height:cs-3,rx:4,fill:`var(--h${lv})`});r.append(el("title",{},k+": "+fm(m)));g.append(r);
   if(d===0&&dt.getDate()<=7)g.append(el("text",{x:30+w*cs,y:11},dt.toLocaleString("en",{month:"short"})))}}
function bars(a){const g=$("bars");g.replaceChildren();const mx=Math.max(a.daily_goal,...a.daily30.map(d=>d.minutes),1),bw=600/30;
  a.daily30.forEach((d,i)=>{const hh=d.minutes/mx*140;const r=el("rect",{x:i*bw+2,y:150-hh,width:bw-4,height:Math.max(hh,1),rx:3,fill:d.minutes>=a.daily_goal?"var(--acc)":"var(--acc2)",opacity:d.minutes?1:.25});
   r.append(el("title",{},d.date+": "+fm(d.minutes)));g.append(r)});
  const y=150-a.daily_goal/mx*140;g.append(el("line",{x1:0,x2:600,y1:y,y2:y,stroke:"#fbbf24","stroke-dasharray":"4 4"}));g.append(el("text",{x:2,y:y-3},"goal "+a.daily_goal+"m"));
  g.append(el("text",{x:0,y:166},a.daily30[0].date.slice(5)));g.append(el("text",{x:570,y:166},a.daily30[29].date.slice(5)))}
function donut(a){const g=$("donut"),L=$("langs");g.replaceChildren();L.replaceChildren();const r=42,C=2*Math.PI*r,tot=a.languages.reduce((s,x)=>s+x.minutes,0)||1;let off=0;
  g.append(el("circle",{cx:60,cy:60,r,fill:"none",stroke:"var(--h0)","stroke-width":16}));
  a.languages.slice(0,7).forEach((x,i)=>{const f=x.minutes/tot,c=el("circle",{cx:60,cy:60,r,fill:"none",stroke:PAL[i],"stroke-width":16,"stroke-dasharray":`${Math.max(0,f*C-1.5)} ${C}`,"stroke-dashoffset":-off*C,transform:"rotate(-90 60 60)"});c.append(el("title",{},x.name+" "+fm(x.minutes)));g.append(c);off+=f;
   L.append(h("div",{style:"margin:3px 0"},h("span",{style:`color:${PAL[i]}`},"● "),x.name+" "+Math.round(f*100)+"%"))});
  g.append(el("text",{x:60,y:64,"text-anchor":"middle",style:"font-size:12px;fill:var(--tx)"},a.languages.length+" langs"))}
function rhythm(a){const w=$("wd"),k=$("hr");w.replaceChildren();k.replaceChildren();const mx=Math.max(...a.weekday,1),D=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
  a.weekday.forEach((m,i)=>{const hh=m/mx*64,r=el("rect",{x:8+i*41,y:76-hh,width:30,height:Math.max(hh,2),rx:6,fill:m===mx&&m>0?"var(--acc)":"var(--acc2)",opacity:m?1:.25});r.append(el("title",{},D[i]+": "+fm(m)));w.append(r,el("text",{x:23+i*41,y:93,"text-anchor":"middle"},D[i]))});
  const hx=Math.max(...a.hours,1);a.hours.forEach((m,i)=>{const hh=m/hx*40,r=el("rect",{x:4+i*12.2,y:46-hh,width:9,height:Math.max(hh,1.5),rx:2,fill:"var(--acc)",opacity:m?1:.2});r.append(el("title",{},String(i).padStart(2,"0")+":00 - "+fm(m)));k.append(r);if(i%6===0)k.append(el("text",{x:4+i*12.2,y:60},String(i).padStart(2,"0")+"h"))})}
function badges(a){const g=$("bgrid");g.replaceChildren();
  a.badges.filter(b=>bf==="all"||(bf==="earned")===b.earned).forEach(b=>g.append(h("div",{class:"bcard "+b.tier+(b.earned?" on":""),title:b.desc},
    h("div",{class:"bsym"},b.symbol),h("b",{},b.name),h("small",{},b.desc),
    b.earned?h("span",{class:"tier"},b.tier+(b.earned_on?" · "+b.earned_on:"")):h("div",{class:"pbar"},h("i",{style:`width:${Math.round(b.progress*100)}%`})),
    b.earned?null:h("small",{},`🔒 ${b.value} / ${b.target}`))));
  $("bsum").textContent=`${a.badges.filter(b=>b.earned).length} of ${a.badges.length} unlocked`}
document.querySelectorAll("#bf button").forEach(b=>b.onclick=()=>{bf=b.dataset.f;document.querySelectorAll("#bf button").forEach(x=>x.classList.toggle("on",x===b));if(window.A)badges(window.A)});
/* ---------- load + render */
async function load(){
  try{const [a,rows]=await Promise.all([api("/analytics"),api("/sessions?limit=15")]);window.A=a;
  applyTheme(a.profile.theme,false);const L=a.level;
  $("hav").textContent=a.profile.avatar;$("hname").textContent=a.user.name;$("huser").textContent="@"+a.profile.username;$("lvl").textContent="Lv "+L.level;$("htitle").textContent=L.symbol+" "+L.title;
  $("xpbar").style.width=Math.min(100,(a.xp-L.floor_xp)/(L.next_xp-L.floor_xp)*100)+"%";$("xptxt").textContent=`${a.xp} XP · ${L.next_xp-a.xp} to level ${L.level+1}`;
  count($("score"),a.habit_score);$("slabel").textContent=a.score_label;ring(a.habit_score);
  const c=a.components;$("comp").textContent=`consistency ${c.active_days_30}/30 · goals ${c.goals_met}/${c.goals_set} · streak ${Math.min(a.current_streak,30)}/30`;
  count($("cur"),a.current_streak);count($("lng"),a.longest_streak);$("flame").className="flame"+(a.current_streak?" on":"");
  $("nextb").textContent=a.next_badge?`Next: ${a.next_badge.symbol} ${a.next_badge.name} in ${a.next_badge.days_left} day(s)`:"Every streak badge unlocked 👑";
  const left=a.daily_goal-a.today_minutes;$("today").textContent=`Today ${fm(a.today_minutes)} / ${fm(a.daily_goal)}`+(left>0?` - ${fm(left)} to go`:" ✔ goal met");
  $("tbar").style.width=Math.min(100,a.today_minutes/a.daily_goal*100)+"%";
  const w=a.week;$("week").textContent=`Week ${fm(w.minutes)}`+(w.target_minutes?` / ${fm(w.target_minutes)}`:"")+` · ${w.problems}`+(w.target_problems?` / ${w.target_problems}`:"")+" problems";
  $("wbar").style.width=Math.min(100,w.target_minutes?w.minutes/w.target_minutes*100:0)+"%";
  $("gd").value=a.daily_goal;$("gw").value=w.target_minutes||"";$("gp").value=w.target_problems||"";
  heat(a);bars(a);donut(a);rhythm(a);badges(a);
  $("ins").replaceChildren(...(a.insights.length?a.insights.map(i=>h("div",{class:"note"},i.icon+" "+i.text)):[h("div",{class:"mut"},"Log a few sessions to unlock insights.")]));
  const T=$("rows");T.replaceChildren();
  if(!rows.length)T.append(h("tr",{},h("td",{colspan:6,class:"mut"},"No sessions yet. Start the timer or log one above.")));
  rows.forEach(r=>T.append(h("tr",{},[r.date,r.duration_minutes,r.language,r.topic,r.problems_solved].map(v=>h("td",{},String(v))),
    h("td",{},h("button",{class:"danger",title:"Delete session","aria-label":"Delete session",onclick:async()=>{if(confirm("Delete this session?")){await api("/sessions/"+r.id,"DELETE");load()}}},"✕")))));
  loadLB();loadNotes();
  }catch(x){toast(x.message)}}
async function loadLB(){try{const rows=await api("/leaderboard");$("lb").replaceChildren(...rows.map((r,i)=>h("div",{class:"lb"+(r.you?" you":"")},h("b",{},["🥇","🥈","🥉"][i]||String(i+1)),h("span",{style:"font-size:22px"},r.avatar),
   h("div",{style:"min-width:0"},h("div",{},r.name+(r.you?" (you)":"")),h("small",{class:"mut"},`Lv ${r.level} ${r.title} · 🔥 ${r.streak}`)),h("b",{},r.xp+" XP"))))}catch(x){}}
async function loadNotes(){try{const n=await api("/notifications?refresh=1");window.NOTES=n;const un=n.filter(x=>!x.read);$("nn").textContent=un.length;$("notes").replaceChildren(...un.slice(0,2).map(x=>h("div",{class:"note"},"⏰ "+x.message)))}catch(x){}}
/* ---------- actions */
async function save(b){try{const d=await api("/sessions","POST",b);
  if(d.new_badges.length){toast("🎉 "+d.new_badges.map(x=>x.symbol+" "+x.name).join(", ")+" unlocked!",5000);confetti()}else toast("Session saved ✔");load();return true}catch(x){toast(x.message);return false}}
$("manual").onsubmit=async e=>{e.preventDefault();if(await save({duration_minutes:+$("mmin").value,problems_solved:+$("mprob").value||0,language:$("mlang").value,topic:$("mtopic").value,date:$("mdate").value||undefined,start_time:$("mdate").value?undefined:localISO(Date.now())}))e.target.reset()};
$("goals").onsubmit=async e=>{e.preventDefault();const n=v=>v===""?null:+v;try{await api("/goals","PUT",{daily:n($("gd").value),weekly:n($("gw").value),problems:n($("gp").value)});toast("Goals saved ✔");load()}catch(x){toast(x.message)}};
const localISO=ms=>new Date(ms-new Date().getTimezoneOffset()*6e4).toISOString().slice(0,19);
function runTimer(){$("tstart").disabled=true;$("tstop").disabled=false;$("clock").classList.add("run");
  tick=setInterval(()=>{const s=Math.floor((Date.now()-t0)/1e3),t=[s/3600|0,s%3600/60|0,s%60].map(v=>String(v).padStart(2,"0")).join(":");$("clock").textContent=t;document.title=t+" · Codewhiz"},250)}
function resumeTimer(){try{const v=sessionStorage.getItem("cwt0");if(v&&!tick){t0=+v;runTimer()}}catch(e){}}
$("tstart").onclick=()=>{t0=Date.now();try{sessionStorage.setItem("cwt0",t0)}catch(e){}runTimer()};
$("tstop").onclick=async()=>{clearInterval(tick);tick=null;const s=(Date.now()-t0)/1e3,st=t0;try{sessionStorage.removeItem("cwt0")}catch(e){}
  $("tstart").disabled=false;$("tstop").disabled=true;$("clock").textContent="00:00:00";$("clock").classList.remove("run");document.title="Codewhiz";
  if(s<10){toast("Under 10 seconds - discarded");return}
  await save({duration_minutes:Math.max(1,Math.round(s/60)),language:$("tlang").value||"Other",topic:$("ttopic").value,start_time:localISO(st)})};
async function exportCsv(){try{const r=await fetch("/api/export",{headers:{Authorization:"Bearer "+token}});const b=await r.blob(),a=h("a",{href:URL.createObjectURL(b),download:"codewhiz-sessions.csv"});document.body.append(a);a.click();a.remove()}catch(x){toast("Export failed")}}
/* ---------- modals */
function openModal(title,node){const s=$("sheet");s.replaceChildren(h("div",{class:"row",style:"justify-content:space-between;margin-bottom:8px"},h("h1",{},title),h("button",{class:"ghost",onclick:closeAll,"aria-label":"Close"},"✕")),node);$("modal").hidden=false}
function closeAll(){$("modal").hidden=true;$("pal").hidden=true}
$("modal").onclick=e=>{if(e.target.id==="modal")closeAll()};$("pal").onclick=e=>{if(e.target.id==="pal")closeAll()};
async function openNotes(){await loadNotes();const n=window.NOTES||[];openModal("🔔 Notifications",h("div",{},n.length?n.map(x=>h("div",{class:"note",style:x.read?"opacity:.55":""},`${x.day} · ${x.message}`)):h("div",{class:"mut"},"Nothing yet."),
  h("button",{style:"margin-top:8px",onclick:async()=>{await api("/notifications/read","POST");closeAll();loadNotes()}},"Mark all read")))}
async function openSettings(){
  const [p,em]=await Promise.all([api("/profile"),api("/emails")]);
  const name=h("input",{value:p.name,maxlength:60}),user=h("input",{value:p.username,maxlength:24});let av=p.avatar;
  const chips=h("div",{class:"row",style:"gap:6px"},AVATARS.map(x=>h("button",{type:"button",class:"chip"+(x===av?" on":""),onclick:()=>{av=x;[...chips.children].forEach(c=>c.classList.toggle("on",c.textContent===x))}},x)));
  const th=h("div",{class:"row"});swatches(th);
  const emailBox=h("div"),newEm=h("input",{type:"email",placeholder:"Add another e-mail",style:"flex:1"});
  const act=async(path,b)=>{try{const d=await api(path,"POST",b);toast(d.dev_code?"Dev code: "+d.dev_code:"Done ✔");await refresh();load()}catch(x){toast(x.message)}};
  const rowFor=e=>{const code=h("input",{placeholder:"6-digit code",maxlength:6,style:"width:120px"});
    return h("div",{class:"erow"},h("span",{class:"em"},e.email),e.is_primary?h("span",{class:"tag ok"},"primary"):null,h("span",{class:"tag "+(e.verified?"ok":"warn")},e.verified?"verified":"unverified"),
     !e.verified?[code,h("button",{onclick:()=>act("/emails/verify",{email:e.email,code:code.value})},"Verify"),h("button",{class:"ghost",onclick:()=>act("/emails",{email:e.email})},"Resend")]:null,
     e.verified&&!e.is_primary?h("button",{class:"ghost",onclick:()=>act("/emails/primary",{email:e.email})},"Make primary"):null,
     !e.is_primary?h("button",{class:"danger",title:"Remove","aria-label":"Remove e-mail",onclick:()=>act("/emails/remove",{email:e.email})},"✕"):null)};
  async function refresh(){emailBox.replaceChildren(...(await api("/emails")).map(rowFor))}
  emailBox.replaceChildren(...em.map(rowFor));
  const old=h("input",{type:"password",placeholder:"Current password",autocomplete:"current-password"}),nw=h("input",{type:"password",placeholder:"New password (8+ chars)",autocomplete:"new-password"});
  openModal("⚙️ Settings",h("div",{style:"display:grid;gap:14px"},
   h("section",{style:"display:grid;gap:8px"},h("h2",{},"Profile"),h("div",{class:"g2"},name,user),chips,h("div",{class:"row"},h("span",{class:"mut"},"Theme"),th),
     h("button",{onclick:async()=>{try{await api("/profile","PUT",{name:name.value,username:user.value,avatar:av});toast("Profile saved ✔");load()}catch(x){toast(x.message)}}},"Save profile")),
   h("section",{},h("h2",{},"E-mail addresses (up to 5) - sign in with any verified one"),emailBox,
     h("div",{class:"row",style:"margin-top:8px;flex-wrap:nowrap"},newEm,h("button",{onclick:()=>{act("/emails",{email:newEm.value});newEm.value=""}},"Add e-mail")),
     h("small",{class:"mut"},"New addresses get a verification code (printed in the server console unless SMTP is configured). Reminders go to every verified address.")),
   h("section",{style:"display:grid;gap:8px"},h("h2",{},"Security"),h("div",{class:"g2"},old,nw),h("button",{class:"ghost",onclick:async()=>{try{await api("/password","POST",{old:old.value,new:nw.value});toast("Password changed ✔");old.value=nw.value=""}catch(x){toast(x.message)}}},"Change password")),
   h("section",{},h("h2",{},"Your data"),h("button",{class:"ghost",onclick:exportCsv},"⬇ Export sessions (CSV)"))))}
$("setbtn").onclick=openSettings;$("bell").onclick=openNotes;$("logout").onclick=logout;
/* ---------- command palette */
function openPalette(){const cmds=[["⏱ Start timer",()=>$("tstart").click()],["⏹ Stop and save timer",()=>$("tstop").click()],["➕ Log a session",()=>$("mmin").focus()],["⚙️ Settings",openSettings],["🔔 Notifications",openNotes],["⬇ Export CSV",exportCsv],["🚪 Log out",logout],...THEMES.map(([k,n])=>["🎨 Theme: "+n,()=>applyTheme(k,true)])];
  const list=h("div"),inp=h("input",{placeholder:"Type a command...",style:"width:100%;margin-bottom:6px"});let sel=0,cur=[];
  const draw=()=>{cur=cmds.filter(c=>c[0].toLowerCase().includes(inp.value.toLowerCase()));sel=Math.min(sel,Math.max(0,cur.length-1));list.replaceChildren(...cur.map((c,i)=>h("div",{class:"pi"+(i===sel?" sel":""),onclick:()=>{closeAll();c[1]()}},c[0])))};
  inp.oninput=draw;inp.onkeydown=e=>{if(e.key==="Enter"&&cur[sel]){closeAll();cur[sel][1]()}else if(e.key==="ArrowDown"){sel=Math.min(cur.length-1,sel+1);draw();e.preventDefault()}else if(e.key==="ArrowUp"){sel=Math.max(0,sel-1);draw();e.preventDefault()}};
  $("psheet").replaceChildren(inp,list);$("pal").hidden=false;draw();inp.focus()}
$("kbtn").onclick=openPalette;
addEventListener("keydown",e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"&&token){e.preventDefault();openPalette()}else if(e.key==="Escape")closeAll()});
/* ---------- confetti */
function confetti(){if(matchMedia("(prefers-reduced-motion:reduce)").matches)return;const c=$("fx"),x=c.getContext("2d");c.width=innerWidth;c.height=innerHeight;
  const cols=["#5eead4","#818cf8","#f472b6","#fbbf24","#34d399","#fb923c"],P=Array.from({length:170},()=>({x:innerWidth/2,y:innerHeight/3,vx:(Math.random()-.5)*15,vy:Math.random()*-13-3,s:Math.random()*7+3,c:cols[Math.random()*6|0],r:Math.random()*6}));let f=0;
  (function d(){x.clearRect(0,0,c.width,c.height);P.forEach(p=>{p.vy+=.35;p.x+=p.vx;p.y+=p.vy;p.r+=.2;x.fillStyle=p.c;x.save();x.translate(p.x,p.y);x.rotate(p.r);x.fillRect(-p.s/2,-p.s/2,p.s,p.s*.6);x.restore()});if(++f<160)requestAnimationFrame(d);else x.clearRect(0,0,c.width,c.height)})()}
/* ---------- boot */
applyTheme(store("cwtheme")||"cyber");swatches($("themes"));swatches($("authThemes"));show();
</script></body></html>"""


# --------------------------------------------------------------------------- argument parser / main
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="codewhiz", description="Codewhiz 2.0 - Coding Habit Monitor",
                                epilog="Run `codewhiz demo --all` for sample accounts, then `codewhiz stats` or `codewhiz serve`.")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="command")

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(fn=fn)
        return sp

    sp = add("register", cmd_register, "create an account"); sp.add_argument("name"); sp.add_argument("email")
    sp.add_argument("--username"); sp.add_argument("--goal", type=int, default=DEFAULT_DAILY_GOAL, help="daily goal in minutes")
    sp = add("login", cmd_login, "log in with password (or --code for a one-time code)")
    sp.add_argument("identifier", help="any verified e-mail or your username"); sp.add_argument("--code", action="store_true")
    sp = add("code", cmd_code, "request a one-time sign-in code"); sp.add_argument("email")
    add("logout", cmd_logout, "log out"); add("whoami", cmd_whoami, "show current user")
    sp = add("email", cmd_email, "manage linked e-mails: list | add | verify | primary | remove")
    sp.add_argument("action", choices=["list", "add", "verify", "primary", "remove"])
    sp.add_argument("address", nargs="?"); sp.add_argument("code", nargs="?")
    sp = add("profile", cmd_profile, "change name / username / avatar / theme")
    sp.add_argument("--name"); sp.add_argument("--username"); sp.add_argument("--avatar"); sp.add_argument("--theme", choices=list(THEMES))
    add("passwd", cmd_passwd, "change password")
    sp = add("add", cmd_add, "manual session entry")
    sp.add_argument("minutes", type=int); sp.add_argument("--lang", required=True)
    sp.add_argument("--topic", default=""); sp.add_argument("--problems", type=int, default=0)
    sp.add_argument("--notes", default=""); sp.add_argument("--date", help="YYYY-MM-DD (default today)")
    sp = add("start", cmd_start, "start a live timer (Ctrl+C to stop & save)")
    sp.add_argument("--lang", required=True); sp.add_argument("--topic", default=""); sp.add_argument("--problems", type=int, default=0)
    sp = add("log", cmd_log, "list recent sessions"); sp.add_argument("-n", "--limit", type=int, default=20)
    sp = add("edit", cmd_edit, "edit a session"); sp.add_argument("id", type=int)
    sp.add_argument("--minutes", type=int); sp.add_argument("--lang"); sp.add_argument("--topic")
    sp.add_argument("--problems", type=int); sp.add_argument("--date")
    sp = add("rm", cmd_rm, "delete a session"); sp.add_argument("id", type=int)
    sp = add("goal", cmd_goal, "set daily / weekly goals")
    sp.add_argument("--daily", type=int, help="minutes per day"); sp.add_argument("--weekly", type=int, help="minutes per week")
    sp.add_argument("--problems", type=int, help="problems per week")
    sp = add("stats", cmd_stats, "terminal dashboard"); sp.add_argument("--json", action="store_true")
    sp = add("calendar", cmd_calendar, "activity heat-map"); sp.add_argument("--weeks", type=int, default=26)
    add("badges", cmd_badges, "badge gallery with progress")
    add("leaderboard", cmd_leaderboard, "XP ranking of all local users")
    sp = add("remind", cmd_remind, "check reminder (or --now to run the job for all users)")
    sp.add_argument("--now", action="store_true"); sp.add_argument("--no-email", action="store_true")
    sp = add("export", cmd_export, "export sessions"); sp.add_argument("--format", choices=["csv", "json"], default="csv")
    add("demos", cmd_demos, "list the demo personas")
    sp = add("demo", cmd_demo, "create demo account(s) with realistic history")
    sp.add_argument("key", nargs="?", choices=list(DEMOS)); sp.add_argument("--all", action="store_true", help="create all demos")
    sp = add("serve", cmd_serve, "run web dashboard + reminder scheduler")
    sp.add_argument("--host", default="127.0.0.1"); sp.add_argument("--port", type=int, default=8080)
    sp.add_argument("--dev", action="store_true", help="return one-time codes in API replies (local testing only)")
    sp.add_argument("--no-demo", action="store_true", help="disable one-click demo logins")
    add("selftest", cmd_selftest, "run built-in tests (report's worked examples + new features)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "selftest":
        return cmd_selftest(None, args)
    conn = connect()
    try:
        args.fn(conn, args)
    except (ValidationError, AuthError) as e:
        print(red(f"error: {e}"), file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
