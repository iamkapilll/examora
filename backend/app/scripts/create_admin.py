import getpass
import re
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError

from app.db.session import SessionLocal
from app.services.admin import create_admin
from app.services.auth import DuplicateEmailError


def main() -> int:
    print("Create an Examora administrator (credentials are never written to source files).")
    full_name = input("Full name: ").strip()
    email = input("Email: ").strip().lower()
    try:
        TypeAdapter(EmailStr).validate_python(email)
    except (ValidationError, TypeError, ValueError):
        print("Enter a valid email address.", file=sys.stderr)
        return 1

    password = getpass.getpass("Password (at least 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if len(password) < 12:
        print("The password must contain at least 12 characters.", file=sys.stderr)
        return 1
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        print("Use at least one letter and one number.", file=sys.stderr)
        return 1
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    if len(full_name) < 2:
        print("Enter a full name of at least two characters.", file=sys.stderr)
        return 1

    with SessionLocal() as database:
        try:
            user = create_admin(database, full_name, email, password)
        except DuplicateEmailError:
            print("An account already uses that email address.", file=sys.stderr)
            return 1

    print(f"Administrator account created: {user.email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
