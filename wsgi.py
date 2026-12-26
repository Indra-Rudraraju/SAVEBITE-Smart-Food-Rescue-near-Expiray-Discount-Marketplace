"""Entry point for a hosting service. Point its WSGI setting at this file.

Settings come from .env, which setup_host.py writes.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from werkzeug.middleware.proxy_fix import ProxyFix  # noqa: E402

from app import create_app  # noqa: E402
from config import Config  # noqa: E402


class HostedConfig(Config):
    DEBUG = False
    DEMO_LOGIN = False  # never offer passwordless logins on the internet


application = create_app(HostedConfig)

if os.getenv("BEHIND_PROXY") == "1":
    # The host's proxy sets these headers and removes any that visitors send.
    application.wsgi_app = ProxyFix(application.wsgi_app, x_for=1, x_proto=1)
