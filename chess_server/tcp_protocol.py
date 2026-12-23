import json


MAX_MESSAGE_BYTES = 1024 * 1024


def encode_json_message(message):
    payload = json.dumps(message).encode("utf-8")
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ValueError("Gói tin TCP vượt quá giới hạn cho phép.")
    return payload + b"\n"


def receive_json_message(connection, buffered_data):
    while True:
        newline_index = buffered_data.find(b"\n")
        if newline_index >= 0:
            if newline_index > MAX_MESSAGE_BYTES:
                raise ValueError("Gói tin TCP vượt quá giới hạn cho phép.")
            message_data = buffered_data[:newline_index]
            buffered_data = buffered_data[newline_index + 1:]
            if not message_data:
                continue
            return json.loads(message_data.decode("utf-8")), buffered_data

        if len(buffered_data) > MAX_MESSAGE_BYTES:
            raise ValueError("Gói tin TCP vượt quá giới hạn cho phép.")
        data = connection.recv(2048)
        if not data:
            if buffered_data:
                raise ConnectionError(
                    "Client đóng kết nối giữa một thông điệp TCP."
                )
            return None, buffered_data
        buffered_data += data
