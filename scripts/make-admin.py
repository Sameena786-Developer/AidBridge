"""Give the admin role to one registered email.

Usage:
  backend/venv/Scripts/python.exe scripts/make-admin.py you@example.com
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app import db  # noqa: E402

if len(sys.argv) < 2:
    print("Usage: make-admin.py <email>")
    sys.exit(2)

email = sys.argv[1].strip().lower()
db.init_db()
row = db.one("SELECT id, role FROM users WHERE email = ?", (email,))
if not row:
    print(f"No user with the email {email}. Register in the page first.")
    sys.exit(1)
db.execute("UPDATE users SET role = 'admin' WHERE id = ?", (row["id"],))
db.audit(row["id"], "admin_granted", email)
print(f"{email} is now an admin. Log in again to see the Admin tab.")
