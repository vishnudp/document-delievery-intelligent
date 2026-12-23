"""The first account of an installation with sign-in, administrator of the platform and of its first organisation: `python -m app.create_admin NAME`. Asks for the password."""
from __future__ import annotations

import getpass
import re
import sys

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.api.auth import NAME, create
from app.auth import MIN_PASSWORD
from app.config import settings
from app.db import make_engine
from app.migrate import upgrade_to_head


def main() -> None:
    if len(sys.argv) != 2 or not re.match(NAME, sys.argv[1]):
        sys.exit("Use: python -m app.create_admin NAME   (letters, digits and . _ @ -)")
    if sys.stdin.isatty():
        password = getpass.getpass("Password: ")
        if getpass.getpass("Once more: ") != password:
            sys.exit("The two passwords are not the same.")
    else:
        password = sys.stdin.readline().rstrip("\n")
    if len(password) < MIN_PASSWORD:
        sys.exit(f"Use at least {MIN_PASSWORD} characters.")
    engine = make_engine(settings.database_url)
    upgrade_to_head(engine)
    with Session(engine) as db:
        try:
            user = create(db, sys.argv[1], sys.argv[1], password, True, "command line", platform=True).user
        except HTTPException as e:
            sys.exit(str(e.detail))
    print(f"Created the administrator '{user}'." + ("" if settings.auth_mode == "password" else " Set AUTH_MODE=password to switch the sign-in on."))


if __name__ == "__main__":
    main()
