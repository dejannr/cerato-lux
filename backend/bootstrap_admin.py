"""Create the first Luks Elektro administrator for a new database."""
from __future__ import annotations

import getpass

from dotenv import load_dotenv

load_dotenv()

from backend.main import SessionLocal, User, password_hash


def main() -> None:
    username = input("Admin username: ").strip().lower()
    full_name = input("Luks Elektro admin full name: ").strip()
    password = getpass.getpass("Initial password: ")
    if not password:
        raise SystemExit("Password cannot be empty.")
    session = SessionLocal()
    try:
        if session.query(User).filter_by(role="admin", active=True).count():
            raise SystemExit("An active administrator already exists.")
        if session.query(User).filter_by(username=username).first():
            raise SystemExit("That username is already in use.")
        session.add(User(username=username, full_name=full_name, password_hash=password_hash(password), role="admin", active=True))
        session.commit()
        print("Administrator created.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
