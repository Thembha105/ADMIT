"""
seed_admin.py — creates the first admin user directly in the database.
Run this once, before any API calls, since there's no admin yet to
create other users through the API (chicken-and-egg problem).

Usage:
    python seed_admin.py
"""

from app.database import SessionLocal
from app import models
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

db = SessionLocal()

# Check if an admin already exists to avoid creating duplicates
existing = db.query(models.User).filter(models.User.username == "admin").first()
if existing:
    print(f"✓ Admin user 'admin' already exists (id={existing.id}). Nothing to do.")
else:
    admin = models.User(
        email="admin@uct.ac.za",
        username="admin",
        hashed_password=pwd_context.hash("ChangeMe123!"),
        full_name="Admin User",
        role=models.UserRole.ADMIN,
        is_active=True,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    print(f"✓ Created admin user (id={admin.id})")
    print("  Username: admin")
    print("  Password: Zhwi khokhonda")
    print("  Change this password after your first login.")

db.close()
