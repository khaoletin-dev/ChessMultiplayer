import hashlib
import hmac
import json
import time


TICKET_LIFETIME_SECONDS = 300


def create_join_ticket(secret, room, mode, seat, username, uid, now=None):
    if not secret:
        raise ValueError("Chưa cấu hình bí mật xác thực handoff.")
    claims = {
        "room": room,
        "mode": mode,
        "seat": seat,
        "username": username,
        "uid": uid,
        "expires_at": int(time.time() if now is None else now)
        + TICKET_LIFETIME_SECONDS
    }
    payload = json.dumps(
        claims,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")
    signature = hmac.new(
        secret.encode("utf-8"),
        payload,
        hashlib.sha256
    ).hexdigest()
    return {**claims, "signature": signature}


def verify_join_ticket(
    secret,
    ticket,
    room,
    mode,
    seat,
    username,
    uid,
    now=None
):
    if not secret or not isinstance(ticket, dict):
        return False
    claims = {
        key: ticket.get(key)
        for key in ("room", "mode", "seat", "username", "uid", "expires_at")
    }
    if (
        claims["room"] != room
        or claims["mode"] != mode
        or claims["seat"] != seat
        or claims["username"] != username
        or claims["uid"] != uid
        or not isinstance(claims["expires_at"], int)
        or isinstance(claims["expires_at"], bool)
        or claims["expires_at"] <= int(time.time() if now is None else now)
    ):
        return False
    signature = ticket.get("signature")
    if not isinstance(signature, str):
        return False
    payload = json.dumps(
        claims,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")
    expected = hmac.new(
        secret.encode("utf-8"),
        payload,
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(signature, expected)
