import json
import socket


MAX_REGISTRATION_BYTES = 256
REGISTRATION_ATTEMPTS = 3


def register_udp_client(udp_socket, host, port, token):
    registration = json.dumps({
        "type": "register",
        "token": token
    }).encode("utf-8")
    expected_host = socket.gethostbyname(host)

    for _ in range(REGISTRATION_ATTEMPTS):
        udp_socket.sendto(registration, (host, port))
        try:
            response, sender = udp_socket.recvfrom(MAX_REGISTRATION_BYTES + 1)
        except socket.timeout:
            continue
        if (
            len(response) > MAX_REGISTRATION_BYTES
            or sender != (expected_host, port)
        ):
            continue
        try:
            payload = json.loads(response.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and payload.get("type") == "registered":
            return

    raise ConnectionError("Không thể đăng ký kết nối UDP với Game Node.")
