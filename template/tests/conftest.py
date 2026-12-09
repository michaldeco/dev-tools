import socket

import pytest

LOCAL_HOSTS = ("127.0.0.1", "::1", "localhost")
"""Addresses a test may connect to: a test server on this machine."""


def guarded(connect):
    """A socket connect method that refuses everything but local addresses."""

    def connect_locally(sock, address, *args):
        local_socket = sock.family == getattr(socket, "AF_UNIX", None)
        if local_socket or (isinstance(address, tuple) and address[0] in LOCAL_HOSTS):
            return connect(sock, address, *args)
        raise RuntimeError(f"a test tried to use the network: {address}")

    return connect_locally


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never talk to outside services: a connection anywhere but this
    machine fails the test (connect and connect_ex, which HTTP clients use)."""
    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, guarded(getattr(socket.socket, name)))
