"""Set up SaveBite on a hosting account. deploy.bat runs this on the server.

Safe to run again after an update: settings, data and uploads are kept.
"""
import getpass
import os
import secrets
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ENV = os.path.join(BASE, ".env")
VENV = os.path.join(BASE, ".venv")
PYTHON = os.path.join(VENV, "Scripts" if os.name == "nt" else "bin", "python")


def ask(question, default=""):
    answer = input(f"{question} [{default}]: " if default else f"{question}: ").strip()
    return answer or default


def quoted(value):
    """Quote a value for .env so that symbols in passwords survive."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def write_settings():
    account = getpass.getuser()
    print("\nDatabase details, from the MySQL page of your hosting account.")
    settings = {
        "SECRET_KEY": secrets.token_hex(32),
        "DB_HOST": ask("MySQL host", f"mysql-{account}.alwaysdata.net"),
        "DB_PORT": "3306",
        "DB_NAME": ask("Database name", f"{account}_savebite"),
        "DB_USER": ask("MySQL user", account),
        "DB_PASSWORD": getpass.getpass("MySQL password (nothing shows as you type): "),
        "BUSINESS_TIMEZONE": "Asia/Kolkata",
        "SESSION_COOKIE_SECURE": "1",
        "BEHIND_PROXY": "1",
        "DEMO_SHOP": "1",
    }
    handle = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # only you can read it
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.writelines(f"{key}={quoted(value)}\n" for key, value in settings.items())


def flask(*args, **kwargs):
    return subprocess.run([PYTHON, "-m", "flask", *args], cwd=BASE, **kwargs).returncode == 0


def user_exists(condition):
    code = ("from app import create_app; from models import User\n"
            f"with create_app().app_context(): print('FOUND' if {condition} else 'NONE')")
    done = subprocess.run([PYTHON, "-c", code], cwd=BASE, capture_output=True, text=True)
    if done.returncode:
        sys.exit(done.stderr)
    return "FOUND" in done.stdout


def main():
    if sys.version_info < (3, 10):
        sys.exit("SaveBite needs Python 3.10 or newer. Choose a newer default under "
                 "Environment > Python in your hosting account, then run this again.")
    if not os.path.exists(PYTHON):
        print("Preparing Python...")
        subprocess.run([sys.executable, "-m", "venv", VENV], check=True)
    print("Installing packages. This can take a few minutes...")
    subprocess.run([PYTHON, "-m", "pip", "install", "-q", "--no-cache-dir",
                    "--disable-pip-version-check", "-r",
                    os.path.join(BASE, "requirements.txt")], check=True)

    created = not os.path.exists(ENV)
    if created:
        write_settings()
    if not flask("init-db", stderr=subprocess.DEVNULL):
        if created:
            os.remove(ENV)
        sys.exit("\nCould not use the database. Check that it exists and that the name, user "
                 "and password are right, then run this again.")

    if not user_exists("User.query.filter_by(role='admin').first()"):
        print("\nCreate your administrator login. Use at least 10 characters.")
        while not flask("create-admin"):
            pass
    if not user_exists("User.query.first() and User.query.count() > 1"):
        if ask("Load the demo shop, so the site is not empty? y/n", "y").lower() == "y":
            flask("seed-demo")

    version = ".".join(map(str, sys.version_info[:2]))
    print(f"""
Done. Now open Web > Sites in your hosting account and use these values:

  Type                  Python WSGI
  Application path      {os.path.join(BASE, 'wsgi.py')}
  Working directory     {BASE}
  Virtualenv directory  {VENV}
  Python version        {version}

If the site already exists, just restart it.
""")


if __name__ == "__main__":
    main()
