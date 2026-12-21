"""TLS verification using Python's default roots plus the macOS CA bundle."""
from pathlib import Path
import ssl
import sys


def public_tls_context():
    context = ssl.create_default_context()
    bundle = Path("/etc/ssl/cert.pem")
    if sys.platform == "darwin" and bundle.is_file():
        context.load_verify_locations(cafile=str(bundle))
    return context
