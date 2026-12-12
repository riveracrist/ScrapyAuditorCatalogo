"""Run the complete synthetic HTML demo with Python socket access explicitly blocked."""

import socket
import sys


def blocked(*args, **kwargs):
    raise RuntimeError("The offline demonstration forbids network access")


socket.socket.connect = blocked
socket.socket.connect_ex = blocked
socket.create_connection = blocked
socket.getaddrinfo = blocked

from catalog_auditor.cli import main  # noqa: E402

sys.exit(main(["demo", *sys.argv[1:]]))
