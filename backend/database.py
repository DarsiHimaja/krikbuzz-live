import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text, Integer, String, Text, JSON, Boolean, Float, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

load_dotenv()
default_db = "sqlite:////tmp/krikbuzz.db" if os.getenv("VERCEL") == "1" else "sqlite:///./krikbuzz.db"
url = os.getenv("DATABASE_URL") or default_db
if url.startswith("postgres://"):
    url = url.replace("postgres://", "postgresql+psycopg://", 1)
elif url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {}, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="fan")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[float] = mapped_column(Float)

class Ball(Base):
    __tablename__ = "balls"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)
    line: Mapped[str] = mapped_column(Text)

class Chat(Base):
    __tablename__ = "chat"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[float]

class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (UniqueConstraint("name", "innings", "over"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    innings: Mapped[int]
    over: Mapped[int]
    choice: Mapped[int]
    score: Mapped[int] = mapped_column(default=0)
    settled: Mapped[bool] = mapped_column(default=False)

class InningsSummary(Base):
    __tablename__ = "innings_summaries"
    innings: Mapped[int] = mapped_column(primary_key=True)
    highlights: Mapped[list] = mapped_column(JSON)

class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(Text)
    auth: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[float] = mapped_column(Float)

class MatchConfig(Base):
    __tablename__ = "match_config"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[float] = mapped_column(Float, default=0.0)

def ensure_schema(target_engine=None):
    """Create all tables if missing and migrate legacy users table cleanly."""
    eng = target_engine or engine
    inspector = inspect(eng)
    if inspector.has_table("users"):
        cols = {c["name"] for c in inspector.get_columns("users")}
        if "email" not in cols or "name" not in cols:
            with eng.begin() as conn:
                conn.execute(text("DROP TABLE users"))
    Base.metadata.create_all(eng)
