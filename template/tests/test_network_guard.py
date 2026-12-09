import socket

import pytest


def test_an_outside_connection_fails_the_test():
    with socket.socket() as sock, pytest.raises(RuntimeError, match="network"):
        sock.connect(("192.0.2.1", 443))  # TEST-NET-1: never a real host


def test_a_local_test_server_is_allowed():
    with socket.create_server(("127.0.0.1", 0)) as server, socket.socket() as client:
        assert client.connect_ex(server.getsockname()) == 0
