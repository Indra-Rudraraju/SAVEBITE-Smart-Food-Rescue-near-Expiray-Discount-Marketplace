"""Upload SaveBite to an alwaysdata account and set it up there.

Run it with deploy.bat. It uses the ssh and scp programs built into Windows, which
ask for your password themselves: this script never sees it.
"""
import os
import re
import shutil
import subprocess
import sys
import zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = os.path.join(BASE, "savebite-host.zip")
FOLDERS = ("database", "models", "routes", "services", "static", "templates")
FILES = ("app.py", "cli.py", "config.py", "extensions.py", "forms.py", "requirements.txt",
         "setup_host.py", "wsgi.py", ".flaskenv")


def build_package():
    """Pack only what the server needs: no .env, database, tests or uploads."""
    with zipfile.ZipFile(PACKAGE, "w", zipfile.ZIP_DEFLATED) as package:
        for name in FILES:
            package.write(os.path.join(BASE, name), name)
        for folder in FOLDERS:
            for root, dirs, files in os.walk(os.path.join(BASE, folder)):
                dirs[:] = [d for d in dirs if d not in ("__pycache__", "uploads")]
                for name in files:
                    path = os.path.join(root, name)
                    package.write(path, os.path.relpath(path, BASE).replace(os.sep, "/"))
    return PACKAGE


def main():
    package = build_package()
    print(f"Packed {package}")
    if "--package-only" in sys.argv:
        return
    if not (shutil.which("ssh") and shutil.which("scp")):
        sys.exit("ssh was not found. In Windows, add the optional feature 'OpenSSH Client'.")
    account = input("Your alwaysdata account name: ").strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", account):
        sys.exit("That does not look like an account name.")
    server = f"{account}@ssh-{account}.alwaysdata.net"
    print("\nThe first time, type yes to trust the server. Then enter your SSH password.\n"
          "You are asked for it twice: once to upload, once to set up.\n")
    if subprocess.run(["scp", os.path.basename(package), f"{server}:savebite-host.zip"],
                      cwd=BASE).returncode:
        sys.exit("The upload failed. Check the account name and password, and that password "
                 "login is on under Remote access > SSH/SFTP.")
    steps = ("python -m zipfile -e savebite-host.zip savebite && rm savebite-host.zip "
             "&& cd savebite && python setup_host.py")
    if subprocess.run(["ssh", "-t", server, steps]).returncode:
        sys.exit("Setup did not finish. The message above says why. You can run this again.")
    print(f"Your address will be https://{account}.alwaysdata.net")


if __name__ == "__main__":
    main()
