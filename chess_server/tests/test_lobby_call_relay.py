import hashlib
import hmac
import json
import time
import unittest

import game_node


class FakeUDPSocket:
    def __init__(self):
        self.sent = []

    def sendto(self, data, address):
        self.sent.append((data, address))


class LobbyCallRelayTests(unittest.TestCase):
    def setUp(self):
        self.original_secret = game_node.INTERNAL_SERVER_TOKEN
        game_node.INTERNAL_SERVER_TOKEN = "test-internal-secret"
        self.call_id = f"test-call-{time.time_ns()}"
        self.tokens = {
            "caller": "caller-token-for-tests",
            "recipient": "recipient-token-for-tests"
        }

    def tearDown(self):
        with game_node.voice_clients_lock:
            tokens = game_node.active_lobby_calls.pop(self.call_id, {})
            for token in tokens.values():
                client = game_node.voice_clients.pop(token, None)
                if client and client["address"]:
                    game_node.voice_addresses.pop(client["address"], None)
            game_node.used_lobby_call_ids.pop(self.call_id, None)
        game_node.INTERNAL_SERVER_TOKEN = self.original_secret

    def _signed_request(self, action, participants=None):
        payload = {
            "action": action,
            "call_id": self.call_id
        }
        if participants is not None:
            payload["participants"] = participants
        timestamp = int(time.time())
        payload_json = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":")
        )
        signature = hmac.new(
            game_node.INTERNAL_SERVER_TOKEN.encode("utf-8"),
            f"{timestamp}.{payload_json}".encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        return {
            **payload,
            "timestamp": timestamp,
            "signature": signature
        }

    def _participants(self):
        return [
            {
                "uid": "caller",
                "peer_uid": "recipient",
                "token": self.tokens["caller"]
            },
            {
                "uid": "recipient",
                "peer_uid": "caller",
                "token": self.tokens["recipient"]
            }
        ]

    def test_signed_call_registration_relays_only_to_peer_and_cleans_up(self):
        control_socket = object()
        responses = []
        request = self._signed_request(
            "register_lobby_call",
            self._participants()
        )
        original_send = game_node.send_json_message
        game_node.send_json_message = (
            lambda _sock, message: responses.append(message)
        )
        try:
            game_node._handle_master_lobby_call_control(
                control_socket,
                request
            )
        finally:
            game_node.send_json_message = original_send
        self.assertEqual(responses[-1]["status"], "success")

        udp_socket = FakeUDPSocket()
        caller_address = ("127.0.0.1", 41001)
        recipient_address = ("127.0.0.1", 41002)
        game_node.handle_media_datagram(
            udp_socket,
            json.dumps({
                "type": "register",
                "token": self.tokens["caller"]
            }).encode("utf-8"),
            caller_address
        )
        game_node.handle_media_datagram(
            udp_socket,
            json.dumps({
                "type": "register",
                "token": self.tokens["recipient"]
            }).encode("utf-8"),
            recipient_address
        )
        udp_socket.sent.clear()

        packet = game_node.CALL_AUDIO_PACKET_PREFIX + b"\x00" * 320
        game_node.handle_media_datagram(udp_socket, packet, caller_address)
        self.assertEqual(udp_socket.sent, [(packet, recipient_address)])

        end_request = self._signed_request("end_lobby_call")
        game_node.send_json_message = (
            lambda _sock, message: responses.append(message)
        )
        try:
            game_node._handle_master_lobby_call_control(
                control_socket,
                end_request
            )
        finally:
            game_node.send_json_message = original_send
        self.assertEqual(responses[-1]["status"], "success")
        self.assertNotIn(self.call_id, game_node.active_lobby_calls)
        self.assertNotIn(self.tokens["caller"], game_node.voice_clients)

        responses.clear()
        game_node.send_json_message = (
            lambda _sock, message: responses.append(message)
        )
        try:
            game_node._handle_master_lobby_call_control(
                control_socket,
                request
            )
        finally:
            game_node.send_json_message = original_send
        self.assertEqual(responses[-1]["status"], "error")

    def test_rejects_unsigned_call_registration(self):
        responses = []
        original_send = game_node.send_json_message
        game_node.send_json_message = (
            lambda _sock, message: responses.append(message)
        )
        try:
            request = self._signed_request(
                "register_lobby_call",
                self._participants()
            )
            request["signature"] = "invalid"
            game_node._handle_master_lobby_call_control(object(), request)
        finally:
            game_node.send_json_message = original_send
        self.assertEqual(responses[-1]["status"], "error")
        self.assertNotIn(self.call_id, game_node.active_lobby_calls)


if __name__ == "__main__":
    unittest.main()
