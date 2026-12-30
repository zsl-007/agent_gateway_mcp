import os
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db import SessionLocal
from app.models.user import User


def main() -> None:
    username = os.getenv("BOOTSTRAP_ADMIN_USERNAME", "").strip().lower()
    password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
    if not username or len(password) < 12:
        raise SystemExit("Set BOOTSTRAP_ADMIN_USERNAME and BOOTSTRAP_ADMIN_PASSWORD (12+ chars)")

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(
                username=username,
                password_hash=hash_password(password),
                display_name="System Administrator",
                status="active",
                system_role="admin",
            )
            db.add(user)
        else:
            user.system_role = "admin"
            user.status = "active"
            user.password_hash = hash_password(password)
        db.commit()
    print(f"System administrator ready: {username}")


if __name__ == "__main__":
    main()
