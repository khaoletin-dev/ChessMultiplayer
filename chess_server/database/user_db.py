from firebase_admin import firestore
import hashlib
import uuid

# Khởi tạo client kết nối đến Firestore
# (Hàm này tự động dùng chứng chỉ đã nạp bên auth_verify.py)
db = firestore.client()

def get_or_create_user_profile(uid, email):
    """
    Truy vấn hồ sơ user theo UID. 
    Nếu chưa có (user mới đăng ký), tự động tạo hồ sơ mặc định.
    """
    user_ref = db.collection('users').document(uid)
    doc = user_ref.get()
    
    if doc.exists:
        # Nếu đã có, trả về dữ liệu dạng Dictionary
        return doc.to_dict()
    else:
        # Nếu chưa có, tạo cấu trúc dữ liệu mới
        username = email.split('@')[0] # Cắt lấy phần tên làm username mặc định
        new_profile = {
            "email": email,
            "username": username,
            "rank_points": 1000,  # Cấp mặc định 1000 Elo
            "friends": []
        }
        user_ref.set(new_profile)
        print(f"[DB] Đã tạo hồ sơ Firestore mới cho UID: {uid}")
        return new_profile

def update_rank_points(uid, points_to_add):
    """Hàm dùng sau khi kết thúc trận đấu để cộng/trừ điểm"""
    user_ref = db.collection('users').document(uid)
    # Lệnh Increment giúp tránh xung đột dữ liệu khi nhiều nguồn ghi cùng lúc
    user_ref.update({
        "rank_points": firestore.Increment(points_to_add)
    })


def save_game_record_for_players(record):
    """Lưu cùng một bản ghi trận vào hồ sơ của từng người chơi."""
    player_uids = {
        player["uid"]
        for player in record["players"]
    }
    batch = db.batch()
    for uid in player_uids:
        match_ref = (
            db.collection("users")
            .document(uid)
            .collection("matches")
            .document(record["match_id"])
        )
        batch.set(match_ref, record)
    batch.commit()


def get_game_records(uid, limit=50):
    """Trả về các trận gần đây của một người chơi."""
    matches = (
        db.collection("users")
        .document(uid)
        .collection("matches")
        .order_by("completed_at", direction=firestore.Query.DESCENDING)
        .limit(limit)
        .stream()
    )
    return [
        {**match.to_dict(), "match_id": match.id}
        for match in matches
    ]


def get_game_record(uid, match_id):
    """Chỉ đọc bản ghi trận nằm trong hồ sơ của người chơi yêu cầu."""
    match = (
        db.collection("users")
        .document(uid)
        .collection("matches")
        .document(match_id)
        .get()
    )
    if not match.exists:
        return None
    return {**match.to_dict(), "match_id": match.id}


def save_lobby_chat_message(message, match_player_uids=()):
    """Lưu tin nhắn sảnh và gắn tin nhắn vào biên bản trận nếu có."""
    message_id = message.get("message_id") or uuid.uuid4().hex
    stored_message = {
        key: value
        for key, value in message.items()
        if key != "record"
    }
    stored_message["message_id"] = message_id
    batch = db.batch()
    batch.set(
        db.collection("lobby_chats").document(message_id),
        stored_message
    )
    if message.get("match_id"):
        if message.get("record"):
            batch.set(
                db.collection("shared_matches").document(message["match_id"]),
                message["record"]
            )
        for uid in set(match_player_uids):
            chat_ref = (
                db.collection("users")
                .document(uid)
                .collection("matches")
                .document(message["match_id"])
                .collection("chat")
                .document(message_id)
            )
            batch.set(chat_ref, stored_message)
    batch.commit()
    return stored_message


def get_lobby_chat_messages(limit=50):
    messages = (
        db.collection("lobby_chats")
        .order_by("created_at", direction=firestore.Query.DESCENDING)
        .limit(limit)
        .stream()
    )
    return [
        {**message.to_dict(), "message_id": message.id}
        for message in reversed(list(messages))
    ]


def get_match_chat_messages(uid, match_id, limit=100):
    match_ref = (
        db.collection("users")
        .document(uid)
        .collection("matches")
        .document(match_id)
    )
    if not match_ref.get().exists:
        return None
    messages = (
        match_ref.collection("chat")
        .order_by("created_at", direction=firestore.Query.ASCENDING)
        .limit(limit)
        .stream()
    )
    return [
        {**message.to_dict(), "message_id": message.id}
        for message in messages
    ]


def save_match_chat_message_for_players(match_id, message, player_uids):
    """Persist one in-game chat message in every participant's match history."""
    batch = db.batch()
    for uid in set(player_uids):
        chat_ref = (
            db.collection("users")
            .document(uid)
            .collection("matches")
            .document(match_id)
            .collection("chat")
            .document(message["message_id"])
        )
        batch.set(chat_ref, message)
    batch.commit()


def get_shared_game_record(match_id):
    match = (
        db.collection("shared_matches")
        .document(match_id)
        .get()
    )
    if not match.exists:
        return None
    return {**match.to_dict(), "match_id": match.id}


def _friend_uids(profile):
    friends = profile.get("friends", [])
    if not isinstance(friends, list):
        return set()
    return {
        uid for uid in friends
        if isinstance(uid, str) and uid
    }


def _direct_conversation_id(first_uid, second_uid):
    pair = "\0".join(sorted((first_uid, second_uid)))
    return hashlib.sha256(pair.encode("utf-8")).hexdigest()


def search_users_by_username(prefix, requester_uid, limit=20):
    query = (
        db.collection("users")
        .where("username", ">=", prefix)
        .where("username", "<=", f"{prefix}\uf8ff")
        .limit(limit)
    )
    results = []
    for snapshot in query.stream():
        if snapshot.id == requester_uid:
            continue
        profile = snapshot.to_dict() or {}
        username = profile.get("username")
        if not isinstance(username, str) or not username.strip():
            continue
        results.append({
            "uid": snapshot.id,
            "username": username,
            "rank_points": profile.get("rank_points", 1000)
        })
    return results


def get_friend_uids(uid):
    snapshot = db.collection("users").document(uid).get()
    if not snapshot.exists:
        return []
    profile = snapshot.to_dict() or {}
    return sorted(_friend_uids(profile))


def get_friend_profiles(uid):
    profiles = []
    for friend_uid in get_friend_uids(uid):
        snapshot = db.collection("users").document(friend_uid).get()
        if not snapshot.exists:
            continue
        profile = snapshot.to_dict() or {}
        username = profile.get("username")
        if not isinstance(username, str) or not username.strip():
            continue
        profiles.append({
            "uid": friend_uid,
            "username": username,
            "rank_points": profile.get("rank_points", 1000)
        })
    return profiles


def get_incoming_friend_requests(uid, limit=50):
    requests = (
        db.collection("friend_requests")
        .where("recipient_uid", "==", uid)
        .limit(limit)
        .stream()
    )
    result = []
    for request in requests:
        data = request.to_dict() or {}
        if data.get("status") != "pending":
            continue
        sender_uid = data.get("sender_uid")
        if not isinstance(sender_uid, str) or not sender_uid:
            continue
        sender = db.collection("users").document(sender_uid).get()
        if not sender.exists:
            continue
        profile = sender.to_dict() or {}
        result.append({
            "request_id": request.id,
            "uid": sender_uid,
            "username": profile.get("username", "Người chơi"),
            "rank_points": profile.get("rank_points", 1000)
        })
    return result


def get_friend_request_status(first_uid, second_uid):
    request_id = hashlib.sha256(
        f"{first_uid}\0{second_uid}".encode("utf-8")
    ).hexdigest()
    request = db.collection("friend_requests").document(request_id).get()
    if not request.exists:
        return None
    data = request.to_dict() or {}
    if data.get("status") != "pending":
        return None
    return data.get("sender_uid"), data.get("recipient_uid")


def get_user_relationship(first_uid, second_uid):
    first = db.collection("users").document(first_uid).get()
    second = db.collection("users").document(second_uid).get()
    if not first.exists or not second.exists:
        return "none"
    first_friends = _friend_uids(first.to_dict() or {})
    second_friends = _friend_uids(second.to_dict() or {})
    if second_uid in first_friends and first_uid in second_friends:
        return "friends"
    request = get_friend_request_status(first_uid, second_uid)
    if request == (first_uid, second_uid):
        return "outgoing_pending"
    if request == (second_uid, first_uid):
        return "incoming_pending"
    return "none"


def send_friend_request(sender_uid, recipient_uid, created_at):
    if sender_uid == recipient_uid:
        raise ValueError("Bạn không thể gửi lời mời kết bạn cho chính mình.")
    sender_ref = db.collection("users").document(sender_uid)
    recipient_ref = db.collection("users").document(recipient_uid)
    sender = sender_ref.get()
    recipient = recipient_ref.get()
    if not sender.exists or not recipient.exists:
        raise ValueError("Không tìm thấy tài khoản.")
    sender_friends = _friend_uids(sender.to_dict() or {})
    recipient_friends = _friend_uids(recipient.to_dict() or {})
    if recipient_uid in sender_friends and sender_uid in recipient_friends:
        raise ValueError("Hai người đã là bạn bè.")

    reverse_request_id = hashlib.sha256(
        f"{recipient_uid}\0{sender_uid}".encode("utf-8")
    ).hexdigest()
    reverse_request = (
        db.collection("friend_requests")
        .document(reverse_request_id)
        .get()
    )
    if reverse_request.exists and (
        (reverse_request.to_dict() or {}).get("status") == "pending"
    ):
        return "incoming_pending"

    request_id = hashlib.sha256(
        f"{sender_uid}\0{recipient_uid}".encode("utf-8")
    ).hexdigest()
    request_ref = db.collection("friend_requests").document(request_id)
    request = request_ref.get()
    if request.exists and (request.to_dict() or {}).get("status") == "pending":
        return "outgoing_pending"
    request_ref.set({
        "sender_uid": sender_uid,
        "recipient_uid": recipient_uid,
        "status": "pending",
        "created_at": created_at
    })
    return "sent"


def respond_to_friend_request(request_id, recipient_uid, accept):
    request_ref = db.collection("friend_requests").document(request_id)
    transaction = db.transaction()

    @firestore.transactional
    def update_request(transaction):
        request = request_ref.get(transaction=transaction)
        if not request.exists:
            raise ValueError("Lời mời kết bạn không còn tồn tại.")
        data = request.to_dict() or {}
        if (
            data.get("recipient_uid") != recipient_uid
            or data.get("status") != "pending"
        ):
            raise ValueError("Bạn không thể xử lý lời mời này.")
        sender_uid = data.get("sender_uid")
        sender_ref = db.collection("users").document(sender_uid)
        recipient_ref = db.collection("users").document(recipient_uid)
        if accept:
            sender = sender_ref.get(transaction=transaction)
            recipient = recipient_ref.get(transaction=transaction)
            if not sender.exists or not recipient.exists:
                raise ValueError("Không tìm thấy tài khoản.")
            transaction.update(sender_ref, {
                "friends": firestore.ArrayUnion([recipient_uid])
            })
            transaction.update(recipient_ref, {
                "friends": firestore.ArrayUnion([sender_uid])
            })
        transaction.update(request_ref, {
            "status": "accepted" if accept else "rejected"
        })
        return sender_uid

    return update_request(transaction)


def remove_friend(first_uid, second_uid):
    if first_uid == second_uid:
        raise ValueError("UID bạn bè không hợp lệ.")
    transaction = db.transaction()
    first_ref = db.collection("users").document(first_uid)
    second_ref = db.collection("users").document(second_uid)

    @firestore.transactional
    def remove_relationship(transaction):
        first = first_ref.get(transaction=transaction)
        second = second_ref.get(transaction=transaction)
        if not first.exists or not second.exists:
            raise ValueError("Không tìm thấy tài khoản.")
        first_friends = _friend_uids(first.to_dict() or {})
        second_friends = _friend_uids(second.to_dict() or {})
        if second_uid not in first_friends or first_uid not in second_friends:
            raise ValueError("Hai người không còn là bạn bè.")
        transaction.update(first_ref, {
            "friends": firestore.ArrayRemove([second_uid])
        })
        transaction.update(second_ref, {
            "friends": firestore.ArrayRemove([first_uid])
        })

    remove_relationship(transaction)


def save_direct_message(sender_uid, recipient_uid, message):
    if sender_uid == recipient_uid:
        raise ValueError("Không thể nhắn tin cho chính mình.")
    sender_ref = db.collection("users").document(sender_uid)
    recipient_ref = db.collection("users").document(recipient_uid)
    conversation_ref = db.collection("direct_conversations").document(
        _direct_conversation_id(sender_uid, recipient_uid)
    )
    message_ref = conversation_ref.collection("messages").document(
        message["message_id"]
    )
    transaction = db.transaction()

    @firestore.transactional
    def save_message(transaction):
        sender = sender_ref.get(transaction=transaction)
        recipient = recipient_ref.get(transaction=transaction)
        if not sender.exists or not recipient.exists:
            raise ValueError("Không tìm thấy người nhận.")
        sender_friends = _friend_uids(sender.to_dict() or {})
        recipient_friends = _friend_uids(recipient.to_dict() or {})
        if (
            recipient_uid not in sender_friends
            or sender_uid not in recipient_friends
        ):
            raise PermissionError("Chỉ có thể nhắn tin cho bạn bè.")
        transaction.set(conversation_ref, {
            "participants": sorted((sender_uid, recipient_uid)),
            "updated_at": message["created_at"]
        }, merge=True)
        transaction.set(message_ref, message)

    save_message(transaction)
    return message


def get_direct_messages(requester_uid, peer_uid, limit=100):
    conversation_ref = db.collection("direct_conversations").document(
        _direct_conversation_id(requester_uid, peer_uid)
    )
    conversation = conversation_ref.get()
    if not conversation.exists:
        return []
    participants = (conversation.to_dict() or {}).get("participants")
    if not isinstance(participants, list) or set(participants) != {
        requester_uid,
        peer_uid
    }:
        raise PermissionError("Bạn không thuộc cuộc trò chuyện này.")
    messages = (
        conversation_ref.collection("messages")
        .order_by("created_at", direction=firestore.Query.ASCENDING)
        .limit(limit)
        .stream()
    )
    return [
        {**(message.to_dict() or {}), "message_id": message.id}
        for message in messages
    ]


def get_public_profile_card(uid):
    profile_snapshot = db.collection("users").document(uid).get()
    if not profile_snapshot.exists:
        return None
    profile = profile_snapshot.to_dict() or {}
    username = profile.get("username")
    if not isinstance(username, str) or not username.strip():
        return None
    records = get_game_records(uid, limit=50)
    wins = draws = losses = 0
    for record in records:
        player = next(
            (
                item for item in record.get("players", [])
                if item.get("uid") == uid
            ),
            None
        )
        if not player:
            continue
        result = record.get("result")
        if result == "1/2-1/2":
            draws += 1
        elif (
            (result == "1-0" and player.get("team") == "white")
            or (result == "0-1" and player.get("team") == "black")
        ):
            wins += 1
        elif result in ("1-0", "0-1"):
            losses += 1
    return {
        "username": username,
        "rank_points": profile.get("rank_points", 1000),
        "matches_played": len(records),
        "wins": wins,
        "draws": draws,
        "losses": losses
    }