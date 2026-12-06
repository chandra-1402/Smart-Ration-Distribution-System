import os
import ssl
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
DATA_DIR = os.getenv("DATA_DIR", "").strip()

if DATA_DIR:
    os.makedirs(DATA_DIR, exist_ok=True)
    DB_PATH = os.path.join(DATA_DIR, "database.sqlite")
    UPLOADS_DIR = os.path.join(DATA_DIR, "uploads")
else:
    DB_DIR = os.path.join(PROJECT_ROOT, "database")
    os.makedirs(DB_DIR, exist_ok=True)
    DB_PATH = os.path.join(DB_DIR, "database.sqlite")
    UPLOADS_DIR = os.path.join(BACKEND_DIR, "uploads")

FACES_DIR = os.path.join(UPLOADS_DIR, "faces")
AUDIT_DIR = os.path.join(UPLOADS_DIR, "audit")
os.makedirs(FACES_DIR, exist_ok=True)
os.makedirs(AUDIT_DIR, exist_ok=True)

def _clean_db_url(raw: str) -> str:
    val = (raw or "").strip()
    if val.startswith("DATABASE_URL="):
        val = val[len("DATABASE_URL="):].strip()
    if val.startswith("psql "):
        val = val[5:].strip()
    val = val.strip("'\"").strip()
    if val.startswith("postgres://"):
        val = val.replace("postgres://", "postgresql://", 1)
    return val

def _select_postgres_driver_and_args(pg_url: str):
    """Pick the first importable PostgreSQL DBAPI driver (psycopg3 -> psycopg2 -> pg8000)."""
    parsed = urlparse(pg_url)
    base_scheme = parsed.scheme.split("+", 1)[0]

    for mod_name, driver_suffix in (("psycopg", "psycopg"), ("psycopg2", "psycopg2")):
        try:
            __import__(mod_name)
            return pg_url.replace(f"{parsed.scheme}://", f"{base_scheme}+{driver_suffix}://", 1), {}
        except ImportError:
            continue

    # Pure-Python fallback (pg8000) does not accept libpq query params like sslmode/channel_binding
    try:
        __import__("pg8000")
        q_pairs = [(k, v) for k, v in parse_qsl(parsed.query) if k not in ("sslmode", "channel_binding")]
        clean_parsed = parsed._replace(scheme=f"{base_scheme}+pg8000", query=urlencode(q_pairs))
        ssl_mode = dict(parse_qsl(parsed.query)).get("sslmode", "")
        c_args = {"ssl_context": ssl.create_default_context()} if ssl_mode in ("require", "verify-ca", "verify-full") else {}
        return urlunparse(clean_parsed), c_args
    except ImportError:
        return pg_url, {}

RAW_DB_URL = _clean_db_url(os.getenv("DATABASE_URL", ""))
if RAW_DB_URL:
    DATABASE_URL = RAW_DB_URL
    IS_SQLITE = DATABASE_URL.startswith("sqlite")
else:
    DATABASE_URL = f"sqlite:///{DB_PATH}"
    IS_SQLITE = True

IS_POSTGRES = DATABASE_URL.startswith("postgresql")

if IS_SQLITE:
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    pg_url, pg_connect_args = _select_postgres_driver_and_args(DATABASE_URL)
    engine = create_engine(
        pg_url,
        connect_args=pg_connect_args,
        pool_pre_ping=True,
        pool_recycle=240,
        pool_size=5,
        max_overflow=10
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
