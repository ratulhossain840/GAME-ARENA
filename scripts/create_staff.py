#!/usr/bin/env python3
# scripts/create_staff.py
"""Creates a staff account (use it once to create the first 'management' account).

Run from the project folder, with the same environment variables as the server:

    export FIREBASE_CREDENTIALS_FILE=/path/to/service-account.json
    export JWT_SECRET=...            # any 32+ character value is fine for this script
    python scripts/create_staff.py you@example.com "Your Name" management

The password is typed at a hidden prompt, so it never appears in your shell history.
Roles: management, operations, support, team.
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services import staff  # noqa: E402


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    email, name, role = sys.argv[1], sys.argv[2], sys.argv[3]
    if role not in staff.ROLES:
        print(f"Role must be one of: {', '.join(staff.ROLES)}")
        return 2
    password = getpass.getpass(f"Password (at least {staff.MIN_PASSWORD} characters): ")
    if password != getpass.getpass("Repeat password: "):
        print("Passwords do not match.")
        return 1
    try:
        new_id = staff.create_account(email, name, role, password)
    except staff.StaffError as e:
        print(f"Could not create the account: {e.code}")
        return 1
    print(f"Created {role} account for {email} (id {new_id}).")
    print("Next: sign in to the dashboard and turn on two-factor authentication.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
