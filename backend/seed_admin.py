"""Securely provision an admin account from environment variables.

Usage:
    ADMIN_EMAIL=admin@krikbuzz.local ADMIN_PASSWORD=StrongPassword123 py -m backend.seed_admin
"""
import os
import sys
import time
from dotenv import load_dotenv
from sqlalchemy import select
from . import auth, database


def main():
    load_dotenv()
    database.ensure_schema(database.engine)
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("ADMIN_PASSWORD", "")
    name = os.getenv("ADMIN_NAME", "Krikbuzz Admin").strip() or "Krikbuzz Admin"
    if not email or "@" not in email:
        print("Error: set a valid ADMIN_EMAIL in environment or .env", file=sys.stderr)
        sys.exit(1)
    if len(password) < 8:
        print("Error: set ADMIN_PASSWORD (at least 8 characters) in environment or .env", file=sys.stderr)
        sys.exit(1)
    with database.Session.begin() as db:
        existing = db.scalar(select(database.User).where(database.User.email == email))
        if existing:
            existing.name = name
            existing.password_hash = auth.hash_password(password)
            existing.role = "admin"
            existing.is_active = True
            existing.token_version += 1
            print(f"Updated admin account: {email}")
        else:
            db.add(
                database.User(
                    name=name,
                    email=email,
                    password_hash=auth.hash_password(password),
                    role="admin",
                    is_active=True,
                    created_at=time.time(),
                )
            )
            print(f"Created admin account: {email}")


if __name__ == "__main__":
    main()
