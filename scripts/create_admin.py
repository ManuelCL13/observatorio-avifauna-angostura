"""Create an admin account from the terminal (alternative to the first-use screen).

    uv run python scripts/create_admin.py
    uv run python scripts/create_admin.py --username ana

Uses the same database as the app (config.toml). The password is typed hidden.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from observatorio.config import load_settings
from observatorio.data.db import Database
from observatorio.data.repositories import AdminUserRepository
from observatorio.services.auth import AuthError, AuthService
from observatorio.services.i18n import I18n


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--username", help="account name (asked if omitted)")
    args = parser.parse_args()

    settings = load_settings()
    i18n = I18n(settings.ui.language)
    db = Database(settings.data.db_path)
    try:
        db.migrate()
        auth = AuthService(AdminUserRepository(db), settings.admin)
        username = args.username or input(i18n.t("admin.field.username") + ": ")
        password = getpass.getpass(i18n.t("admin.field.password") + ": ")
        confirm = getpass.getpass(i18n.t("admin.field.confirm") + ": ")
        name = auth.create_admin(username, password, confirm)
    except AuthError as error:
        print(i18n.t(error.key, **error.params), file=sys.stderr)
        return 1
    finally:
        db.dispose()
    print(i18n.t("admin.accounts.created", user=name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
