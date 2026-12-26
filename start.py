"""Run SaveBite on this computer with no setup: `start.bat` or `python start.py`.

It uses its own private MySQL server, with its data in instance/. That server
has no password, so it only accepts connections from this computer. Any other MySQL
you have is not touched. This is for local use; see the README for hosting.
"""
import glob
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser

import pymysql

BASE = os.path.dirname(os.path.abspath(__file__))
INSTANCE = os.path.join(BASE, "instance")
# Names the data folder. Written only once MySQL has finished creating it, so a
# first run that was interrupted is simply started afresh.
DATA_NAME = os.path.join(INSTANCE, "mysql-folder.txt")
LOG = os.path.join(INSTANCE, "mysql.log")
DB_PORTS = range(3407, 3427)
WEB_PORTS = range(5000, 5020)


def find_mysqld():
    found = shutil.which("mysqld")
    if found:
        return found
    for root in (os.getenv("ProgramFiles"), os.getenv("ProgramFiles(x86)")):
        matches = sorted(glob.glob(os.path.join(root or "", "MySQL", "MySQL Server 8*", "bin",
                                                "mysqld.exe")))
        if matches:
            return matches[-1]
    sys.exit("MySQL 8 was not found. Install MySQL Community Server 8, then try again:\n"
             "https://dev.mysql.com/downloads/mysql/")


def is_free(port):
    with socket.socket() as probe:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def free_port(ports):
    for port in ports:
        if is_free(port):
            return port
    sys.exit("No free network port was found. Close some programs and try again.")


def connect(port):
    return pymysql.connect(host="127.0.0.1", port=port, user="root", connect_timeout=3)


def data_folder():
    try:
        with open(DATA_NAME, encoding="utf-8") as file:
            return os.path.join(INSTANCE, os.path.basename(file.read().strip()))
    except FileNotFoundError:
        return None


def running_port(data):
    """The port of our own server if an earlier run left it open, else None."""
    for port in DB_PORTS:
        if is_free(port):  # nothing is listening; connecting would be slow
            continue
        try:
            with connect(port) as link, link.cursor() as cursor:
                cursor.execute("SELECT @@datadir")
                if os.path.samefile(cursor.fetchone()[0], data):
                    return port
        except (pymysql.Error, OSError):
            continue
    return None


def start_mysql():
    mysqld = find_mysqld()
    os.makedirs(INSTANCE, exist_ok=True)
    data = data_folder()
    if data is None:
        print("Creating the database. This happens once and takes a few seconds...", flush=True)
        name = f"mysql-{secrets.token_hex(3)}"
        data = os.path.join(INSTANCE, name)
        with open(LOG, "ab") as log:
            done = subprocess.run([mysqld, "--no-defaults", "--initialize-insecure",
                                   f"--datadir={data}", "--console"], stdout=log, stderr=log)
        if done.returncode:
            sys.exit(f"MySQL could not create its files. Details: {LOG}")
        with open(DATA_NAME, "w", encoding="utf-8") as file:
            file.write(name)

    port = running_port(data)
    if port:
        return None, port
    port = free_port(DB_PORTS)
    with open(LOG, "ab") as log:
        server = subprocess.Popen(
            [mysqld, "--no-defaults", f"--datadir={data}", f"--port={port}",
             "--bind-address=127.0.0.1", "--mysqlx=OFF", "--console"],
            stdout=log, stderr=log,
            # Ctrl+C should reach this script, which then stops MySQL cleanly.
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    for _ in range(120):
        if server.poll() is not None:
            break
        try:
            connect(port).close()
            return server, port
        except pymysql.Error:
            time.sleep(0.5)
    server.poll() is None and server.kill()
    sys.exit(f"MySQL did not start. Details: {LOG}")


def stop_mysql(server, port):
    if server is None:
        return
    try:
        with connect(port) as link, link.cursor() as cursor:
            cursor.execute("SHUTDOWN")
        server.wait(30)
    except (pymysql.Error, subprocess.TimeoutExpired):
        server.terminate()


def prepare_demo(app):
    """Create the tables and the demo shop."""
    import cli
    from extensions import db

    with app.app_context():
        db.create_all()
        if cli.load_demo_data():
            print("Demo shop loaded.")
        cli.ensure_demo_admin()
        db.session.remove()


def main():
    server, port = start_mysql()
    try:
        with connect(port) as link, link.cursor() as cursor:
            cursor.execute("CREATE DATABASE IF NOT EXISTS savebite "
                           "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")

        key_file = os.path.join(INSTANCE, "secret-key.txt")
        if not os.path.exists(key_file):
            with open(key_file, "w", encoding="utf-8") as file:
                file.write(secrets.token_hex(32))
        with open(key_file, encoding="utf-8") as file:
            os.environ["SECRET_KEY"] = file.read().strip()
        # These win over .env, so this always uses the private database.
        os.environ["DATABASE_URL"] = (
            f"mysql+pymysql://root@127.0.0.1:{port}/savebite?charset=utf8mb4")
        os.environ["DEMO_LOGIN"] = "1"
        os.environ["DEMO_SHOP"] = "1"
        os.environ["SESSION_COOKIE_SECURE"] = "0"

        from app import create_app
        app = create_app()
        prepare_demo(app)

        web_port = free_port(WEB_PORTS)
        address = f"http://127.0.0.1:{web_port}"
        print(f"\n  SaveBite is running at {address}\n"
              "  Keep this window open. Press Ctrl+C to stop.\n", flush=True)
        if "--no-browser" not in sys.argv:
            threading.Timer(1.5, webbrowser.open, [address]).start()
        app.run(host="127.0.0.1", port=web_port, threaded=True)
    except KeyboardInterrupt:
        pass
    finally:
        print("Stopping...")
        stop_mysql(server, port)


if __name__ == "__main__":
    main()
