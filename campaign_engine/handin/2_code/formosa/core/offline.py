"""Offline guard. Inside `block_network()` any attempt to open a network connection raises OfflineViolation."""
import socket
from contextlib import contextmanager

from formosa.core.errors import OfflineViolation


def _describe(address) -> str:
    if isinstance(address, tuple) and address:
        return str(address[0])
    return str(address)


@contextmanager
def block_network():
    """Patch socket.socket.connect, socket.create_connection and socket.getaddrinfo; restore on exit."""
    original_connect = socket.socket.connect
    original_create = socket.create_connection
    original_getaddrinfo = socket.getaddrinfo

    def blocked_connect(self, address):
        raise OfflineViolation("Offline run: a connection to %s was attempted. The pipeline never uses the network."
                               % _describe(address))

    def blocked_create(address, *args, **kwargs):
        raise OfflineViolation("Offline run: a connection to %s was attempted. The pipeline never uses the network."
                               % _describe(address))

    def blocked_getaddrinfo(host, *args, **kwargs):
        raise OfflineViolation("Offline run: a name lookup for %s was attempted. The pipeline never uses the network."
                               % host)

    socket.socket.connect = blocked_connect
    socket.create_connection = blocked_create
    socket.getaddrinfo = blocked_getaddrinfo
    try:
        yield
    finally:
        socket.socket.connect = original_connect
        socket.create_connection = original_create
        socket.getaddrinfo = original_getaddrinfo
