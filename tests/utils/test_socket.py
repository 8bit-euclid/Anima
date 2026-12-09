"""Tests for Blender socket communication."""

import queue
import socket

import anima.utils.socket.client as client
from anima.utils.socket.client import BlenderSocketClient
from anima.utils.socket.common import PACKET_SIZE, QUEUE_FULL, QUEUED, STOPPED, receive_data
from anima.utils.socket.server import BlenderSocketServer


class SocketStub:
    def __init__(self, response):
        self.responses = iter([response.encode(), b""])
        self.shutdown_mode = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def settimeout(self, _timeout):
        pass

    def connect(self, _address):
        pass

    def sendall(self, _data):
        pass

    def shutdown(self, how):
        self.shutdown_mode = how

    def recv(self, _size):
        return next(self.responses)


def test_receive_data_combines_short_fragments_until_eof():
    class FragmentedSocket:
        def __init__(self):
            self.packets = iter([b"first", b"second", b""])

        def recv(self, _size):
            return next(self.packets)

    assert receive_data(FragmentedSocket()) == b"firstsecond"


def test_client_half_closes_request_before_waiting_for_server_response(monkeypatch):
    stub = SocketStub(QUEUED)
    monkeypatch.setattr(BlenderSocketClient, "_wait_for_server", lambda: True)
    monkeypatch.setattr(client.socket, "socket", lambda *_args: stub)

    assert BlenderSocketClient._send_request(b"request")
    assert stub.shutdown_mode == socket.SHUT_WR


def test_stop_server_reports_success_after_server_acknowledges(monkeypatch):
    stub = SocketStub(STOPPED)
    monkeypatch.setattr(BlenderSocketClient, "_wait_for_server", lambda: True)
    monkeypatch.setattr(client.socket, "socket", lambda *_args: stub)

    assert BlenderSocketClient.stop_server()


def test_server_acknowledges_queued_command_without_binding_a_port():
    server = BlenderSocketServer()
    server._command_queue = queue.Queue(maxsize=1)
    server_socket, client_socket = socket.socketpair()
    try:
        assert server._queue_command(b"request", server_socket)
        assert client_socket.recv(PACKET_SIZE) == QUEUED.encode()
        assert server._command_queue.get_nowait() == b"request"
    finally:
        server_socket.close()
        client_socket.close()


def test_server_acknowledges_stop_before_shutting_down():
    server = BlenderSocketServer()
    server_socket, client_socket = socket.socketpair()
    try:
        assert not server._handle_request(b"STOP", server_socket, "local")
        assert client_socket.recv(PACKET_SIZE) == STOPPED.encode()
    finally:
        server_socket.close()
        client_socket.close()


def test_server_reports_full_command_queue():
    server = BlenderSocketServer()
    server._command_queue = queue.Queue(maxsize=1)
    server._command_queue.put_nowait(b"already queued")
    server_socket, client_socket = socket.socketpair()
    try:
        assert not server._queue_command(b"request", server_socket)
        assert client_socket.recv(PACKET_SIZE) == QUEUE_FULL.encode()
    finally:
        server_socket.close()
        client_socket.close()
