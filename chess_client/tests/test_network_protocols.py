import socket
import struct
import threading
import unittest
from unittest.mock import patch

from network.tcp_client import _encode_json_message, _receive_json_message
from network.udp_call import (
    CALL_VIDEO_PACKET_PREFIX,
    UDPCallClient,
    VIDEO_CHUNK_HEADER
)
from network.udp_protocol import register_udp_client


class ChunkedSocket:
    def __init__(self, chunks):
        self.chunks = iter(chunks)

    def recv(self, _size):
        return next(self.chunks, b"")


class RegistrationSocket:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.sent = []

    def sendto(self, payload, address):
        self.sent.append((payload, address))

    def recvfrom(self, _size):
        response = next(self.responses)
        if isinstance(response, BaseException):
            raise response
        return response


class TCPFramingTests(unittest.TestCase):
    def test_reads_fragmented_message_and_preserves_coalesced_message(self):
        connection = ChunkedSocket([
            b'{"action":"first',
            b'"}\n{"action":"second"}\n'
        ])

        message, buffered = _receive_json_message(connection, b"")
        self.assertEqual(message, {"action": "first"})
        self.assertEqual(buffered, b'{"action":"second"}\n')

        message, buffered = _receive_json_message(connection, buffered)
        self.assertEqual(message, {"action": "second"})
        self.assertEqual(buffered, b"")

    def test_skips_empty_frames_without_recursion(self):
        connection = ChunkedSocket([b"\n\n{\"action\":\"ok\"}\n"])

        message, buffered = _receive_json_message(connection, b"")

        self.assertEqual(message, {"action": "ok"})
        self.assertEqual(buffered, b"")

    def test_rejects_oversized_frame_even_when_newline_is_present(self):
        with self.assertRaises(ValueError):
            _receive_json_message(
                ChunkedSocket([]),
                b'{"data":"long"}\n',
                max_bytes=8
            )

    def test_rejects_non_object_json(self):
        with self.assertRaises(ValueError):
            _receive_json_message(ChunkedSocket([b"[]\n"]), b"")

    def test_rejects_connection_close_mid_frame(self):
        with self.assertRaises(ConnectionError):
            _receive_json_message(ChunkedSocket([b'{"action":']), b"")

    def test_rejects_oversized_outbound_message(self):
        with patch("network.tcp_client.MAX_MESSAGE_BYTES", 2):
            with self.assertRaises(ValueError):
                _encode_json_message({"action": "go"})


class UDPRegistrationTests(unittest.TestCase):
    def test_ignores_invalid_responses_until_server_acknowledges(self):
        udp_socket = RegistrationSocket([
            (b'{"type":"registered"}' + b" " * 256, ("127.0.0.1", 9000)),
            (b'{"type":"registered"}', ("192.0.2.2", 9000)),
            (b'{"type":"registered"}', ("127.0.0.1", 9000))
        ])

        register_udp_client(udp_socket, "127.0.0.1", 9000, "room-token")

        self.assertEqual(len(udp_socket.sent), 3)

    def test_fails_after_registration_timeouts(self):
        udp_socket = RegistrationSocket([
            socket.timeout(),
            socket.timeout(),
            socket.timeout()
        ])

        with self.assertRaises(ConnectionError):
            register_udp_client(udp_socket, "127.0.0.1", 9000, "room-token")

        self.assertEqual(len(udp_socket.sent), 3)


class UDPVideoTests(unittest.TestCase):
    def test_discards_completed_frames_that_arrive_out_of_order(self):
        client = UDPCallClient.__new__(UDPCallClient)
        client._frame_chunks = {}
        client._frame_lock = threading.RLock()
        client._last_received_frame_id = None
        frames = []
        client.on_remote_video = frames.append

        def send_frame(frame_id, payload):
            packet = (
                CALL_VIDEO_PACKET_PREFIX
                + VIDEO_CHUNK_HEADER.pack(frame_id, 0, 1)
                + payload
            )
            client._receive_video_chunk(packet)

        send_frame(10, b"new")
        send_frame(9, b"old")

        self.assertEqual(frames, [b"new"])


if __name__ == "__main__":
    unittest.main()
