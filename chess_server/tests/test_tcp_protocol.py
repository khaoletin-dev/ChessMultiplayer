import unittest
from unittest.mock import patch

from tcp_protocol import encode_json_message, receive_json_message


class ChunkedSocket:
    def __init__(self, chunks):
        self.chunks = iter(chunks)

    def recv(self, _size):
        return next(self.chunks, b"")


class TCPProtocolTests(unittest.TestCase):
    def test_reads_split_frame_and_keeps_following_frame(self):
        connection = ChunkedSocket([
            b'{"action":"join',
            b'"}\n{"action":"move"}\n'
        ])

        message, buffered = receive_json_message(connection, b"")
        self.assertEqual(message, {"action": "join"})
        self.assertEqual(buffered, b'{"action":"move"}\n')

        message, buffered = receive_json_message(connection, buffered)
        self.assertEqual(message, {"action": "move"})
        self.assertEqual(buffered, b"")

    def test_skips_blank_frames_and_rejects_truncated_frame(self):
        message, buffered = receive_json_message(
            ChunkedSocket([b"\n{\"action\":\"ok\"}\n"]),
            b""
        )
        self.assertEqual(message, {"action": "ok"})
        self.assertEqual(buffered, b"")

        with self.assertRaises(ConnectionError):
            receive_json_message(ChunkedSocket([b'{"action":']), b"")

    def test_rejects_oversized_frame_with_delimiter(self):
        with patch("tcp_protocol.MAX_MESSAGE_BYTES", 8):
            with self.assertRaises(ValueError):
                receive_json_message(
                    ChunkedSocket([]),
                    b'{"action":"long"}\n'
                )
            with self.assertRaises(ValueError):
                encode_json_message({"action": "long"})


if __name__ == "__main__":
    unittest.main()
