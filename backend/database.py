import os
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

RAW_DB_URL = os.getenv("DATABASE_URL", "").strip()
if RAW_DB_URL.startswith("psql "):
    RAW_DB_URL = RAW_DB_URL[5:].strip()
RAW_DB_URL = RAW_DB_URL.strip("'\"").strip()

if RAW_DB_URL:
    if RAW_DB_URL.startswith("postgres://"):
        DATABASE_URL = RAW_DB_URL.replace("postgres://", "postgresql://", 1)
    else:
        DATABASE_URL = RAW_DB_URL
    IS_SQLITE = DATABASE_URL.startswith("sqlite")
else:
    DATABASE_URL = f"sqlite:///{DB_PATH}"
    IS_SQLITE = True

IS_POSTGRES = DATABASE_URL.startswith("postgresql")

if IS_SQLITE:
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(
        DATABASE_URL,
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
