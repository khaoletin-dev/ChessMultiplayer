import tempfile
import threading
import time
import wave
import webbrowser
from io import BytesIO
from pathlib import Path
from tkinter import TclError, filedialog, messagebox

import customtkinter as ctk

from network.cloudinary_upload import (
    CLOUDINARY_CLOUD_NAME,
    describe_upload,
    upload_file
)
from network.udp_call import UDPCallClient

VOICE_SAMPLE_RATE = 16000
MAX_VOICE_NOTE_SECONDS = 30


def _widget_exists(widget):
    if widget is None:
        return False
    try:
        return bool(widget.winfo_exists())
    except TclError:
        return False


class LobbyWindow(ctk.CTk):
    def __init__(self, username="Người chơi", on_logout=None, on_close=None):
        super().__init__()
        self._window_destroyed = False
        self.username = username
        self.on_logout = on_logout
        self.on_close = on_close
        self.tcp_client = None
        self.match_history = []
        self.profile_window = None
        self._lobby_chat_messages = []
        self._direct_chat_messages = {}
        self._active_direct_peer_uid = None
        self._active_direct_peer_name = None
        self.friends = []
        self.incoming_friend_requests = []
        self.user_search_results = []
        self.online_users = []
        self.friends_window = None
        self.lobby_call_window = None
        self._pending_lobby_call_id = None
        self._match_chat_dialogs = {}
        self._voice_stream = None
        self._voice_chunks = []
        self._voice_recording_started = 0.0
        self._voice_recording = False
        self._voice_stop_after_id = None
        self._voice_note_recipient_uid = None
        self._voice_lock = threading.Lock()
        self._upload_in_progress = False

        self.title("Chess Online · Sảnh chờ")
        self.geometry("1180x740")
        self.minsize(1000, 640)
        self.configure(fg_color="#080E1B")
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(
            self,
            width=230,
            corner_radius=0,
            fg_color="#0D1728"
        )
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        ctk.CTkFrame(
            self.sidebar,
            height=3,
            corner_radius=0,
            fg_color="#73A7FF"
        ).pack(fill="x")
        ctk.CTkLabel(
            self.sidebar,
            text="♞  CHESS",
            font=("Roboto", 23, "bold"),
            text_color="#73A7FF"
        ).pack(anchor="w", padx=24, pady=(28, 4))
        ctk.CTkLabel(
            self.sidebar,
            text="ONLINE",
            font=("Roboto", 11, "bold"),
            text_color="#91A2BA"
        ).pack(anchor="w", padx=61, pady=(0, 28))

        ctk.CTkLabel(
            self.sidebar,
            text="TẠO TRẬN ĐẤU",
            font=("Roboto", 11, "bold"),
            text_color="#91A2BA"
        ).pack(anchor="w", padx=22, pady=(8, 8))
        self.btn_1vs1 = ctk.CTkButton(
            self.sidebar,
            text="♟   Phòng 1 vs 1",
            height=44,
            anchor="w",
            fg_color="#1B2A40",
            hover_color="#263A56",
            command=self.create_1vs1
        )
        self.btn_1vs1.pack(fill="x", padx=14, pady=5)
        ctk.CTkLabel(
            self.sidebar,
            text="KẾT NỐI",
            font=("Roboto", 11, "bold"),
            text_color="#91A2BA"
        ).pack(anchor="w", padx=22, pady=(18, 8))
        self.btn_friends = ctk.CTkButton(
            self.sidebar,
            text="♙   Bạn bè",
            height=44,
            anchor="w",
            fg_color="#1B2A40",
            hover_color="#263A56",
            command=self.open_friends
        )
        self.btn_friends.pack(fill="x", padx=14, pady=5)
        self.profile_card = ctk.CTkFrame(
            self.sidebar,
            fg_color="#17243A",
            corner_radius=14,
            border_width=1,
            border_color="#2A3F60"
        )
        self.profile_card.pack(side="bottom", fill="x", padx=14, pady=(8, 14))
        ctk.CTkLabel(
            self.profile_card,
            text="ĐANG ĐĂNG NHẬP",
            font=("Roboto", 10, "bold"),
            text_color="#91A2BA"
        ).pack(anchor="w", padx=12, pady=(12, 2))
        self.welcome_label = ctk.CTkLabel(
            self.profile_card,
            text=username,
            font=("Roboto", 14, "bold"),
            text_color="#F3F6FC",
            anchor="w"
        )
        self.welcome_label.pack(fill="x", padx=12, pady=(0, 10))
        self.btn_profile = ctk.CTkButton(
            self.profile_card,
            text="Hồ sơ trận đấu",
            height=36,
            fg_color="#263F66",
            hover_color="#335785",
            command=self.show_profile
        )
        self.btn_profile.pack(fill="x", padx=10, pady=(0, 8))
        self.btn_logout = ctk.CTkButton(
            self.profile_card,
            text="Đăng xuất",
            height=36,
            fg_color="#7B3442",
            hover_color="#963D4F",
            command=self.logout
        )
        self.btn_logout.pack(fill="x", padx=10, pady=(0, 10))

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=28, pady=26)
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(1, weight=3)
        self.content.grid_rowconfigure(2, weight=2)

        self.header_shadow = ctk.CTkFrame(
            self.content,
            width=1,
            height=1,
            fg_color="#060B14",
            corner_radius=18
        )
        self.header_shadow.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=(3, 0),
            pady=(5, 14)
        )
        self.header = ctk.CTkFrame(
            self.content,
            fg_color="#111C2E",
            corner_radius=18,
            border_width=1,
            border_color="#2A3F60"
        )
        self.header.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        ctk.CTkLabel(
            self.header,
            text="Sẵn sàng cho ván tiếp theo?",
            font=("Roboto", 23, "bold"),
            text_color="#F3F6FC"
        ).pack(anchor="w", padx=22, pady=(18, 2))
        ctk.CTkLabel(
            self.header,
            text="Chọn một phòng đang chờ hoặc tạo trận mới.",
            font=("Roboto", 13),
            text_color="#91A2BA"
        ).pack(anchor="w", padx=22, pady=(0, 18))

        self.columns = ctk.CTkFrame(self.content, fg_color="transparent")
        self.columns.grid(row=1, column=0, sticky="nsew")
        self.columns.grid_columnconfigure(0, weight=1)
        self.columns.grid_columnconfigure(1, weight=0, minsize=250)
        self.columns.grid_rowconfigure(0, weight=1)

        self.rooms_panel = ctk.CTkFrame(
            self.columns,
            fg_color="#111C2E",
            corner_radius=18,
            border_width=1,
            border_color="#2A3F60"
        )
        self.rooms_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.rooms_panel.grid_rowconfigure(1, weight=1)
        self.rooms_panel.grid_columnconfigure(0, weight=1)
        self.rooms_label = ctk.CTkLabel(
            self.rooms_panel,
            text="Phòng đang chờ",
            font=("Roboto", 17, "bold"),
            text_color="#F3F6FC"
        )
        self.rooms_label.grid(row=0, column=0, sticky="w", padx=18, pady=(17, 8))
        self.rooms_list = ctk.CTkScrollableFrame(
            self.rooms_panel,
            fg_color="transparent"
        )
        self.rooms_list.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))

        self.online_frame = ctk.CTkFrame(
            self.columns,
            width=250,
            fg_color="#111C2E",
            corner_radius=18,
            border_width=1,
            border_color="#2A3F60"
        )
        self.online_frame.grid(row=0, column=1, sticky="nsew")
        self.online_frame.grid_propagate(False)
        self.online_frame.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(
            self.online_frame,
            text="Người chơi online",
            font=("Roboto", 16, "bold"),
            text_color="#F3F6FC"
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(17, 8))
        self.online_list = ctk.CTkScrollableFrame(
            self.online_frame,
            width=220,
            fg_color="transparent"
        )
        self.online_list.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self._show_empty(self.rooms_list, "Chưa có phòng nào.\nTạo phòng mới để bắt đầu.")

        self.chat_panel = ctk.CTkFrame(
            self.content,
            fg_color="#111C2E",
            corner_radius=18,
            border_width=1,
            border_color="#2A3F60"
        )
        self.chat_panel.grid(row=2, column=0, sticky="nsew")
        self.chat_panel.grid_rowconfigure(1, weight=1)
        self.chat_panel.grid_columnconfigure(0, weight=1)
        chat_header = ctk.CTkFrame(self.chat_panel, fg_color="transparent")
        chat_header.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 4))
        chat_header.grid_columnconfigure(0, weight=1)
        self.chat_title_label = ctk.CTkLabel(
            chat_header,
            text="Chat sảnh · chia sẻ tin nhắn và bản ghi trận",
            font=("Roboto", 15, "bold"),
            text_color="#F3F6FC"
        )
        self.chat_title_label.grid(row=0, column=0, sticky="w")
        self.chat_back_button = ctk.CTkButton(
            chat_header,
            text="← Sảnh",
            width=76,
            height=30,
            command=self.show_lobby_chat
        )
        self.chat_back_button.grid(row=0, column=1, sticky="e")
        self.chat_back_button.grid_remove()
        self.lobby_chat_display = ctk.CTkScrollableFrame(
            self.chat_panel,
            height=115,
            fg_color="#0B1525",
            corner_radius=12
        )
        self.lobby_chat_display.grid(
            row=1, column=0, sticky="nsew", padx=12, pady=(0, 7)
        )
        chat_controls = ctk.CTkFrame(self.chat_panel, fg_color="transparent")
        chat_controls.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        chat_controls.grid_columnconfigure(0, weight=1)
        self.lobby_chat_input = ctk.CTkEntry(
            chat_controls,
            height=38,
            placeholder_text="Viết tin nhắn sảnh..."
        )
        self.lobby_chat_input.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.lobby_chat_input.bind("<Return>", self._send_lobby_chat_on_enter)
        self.chat_status_label = ctk.CTkLabel(
            chat_controls,
            text="",
            width=0,
            text_color="#91A2BA",
            font=("Roboto", 10)
        )
        self.chat_status_label.grid(row=1, column=0, columnspan=5, sticky="w")
        self.attach_file_button = ctk.CTkButton(
            chat_controls,
            text="📎",
            width=38,
            height=38,
            command=self.choose_chat_file
        )
        self.attach_file_button.grid(row=0, column=1, padx=(0, 5))
        self.emoji_button = ctk.CTkButton(
            chat_controls,
            text="😊",
            width=38,
            height=38,
            command=self.open_emoji_picker
        )
        self.emoji_button.grid(row=0, column=2, padx=(0, 5))
        self.voice_note_button = ctk.CTkButton(
            chat_controls,
            text="🎙",
            width=42,
            height=38,
            fg_color="#7B3442",
            hover_color="#963D4F",
            command=self.toggle_voice_note_recording
        )
        self.voice_note_button.grid(row=0, column=3, padx=(0, 5))
        self.send_chat_button = ctk.CTkButton(
            chat_controls,
            text="Gửi",
            width=62,
            height=38,
            command=self.send_lobby_message
        )
        self.send_chat_button.grid(row=0, column=4, padx=(0, 5))
        self.share_match_button = ctk.CTkButton(
            chat_controls,
            text="Chia sẻ ván gần nhất",
            width=140,
            height=38,
            fg_color="#263F66",
            hover_color="#335785",
            command=self.share_latest_match
        )
        self.share_match_button.grid(row=0, column=5)

    def _show_empty(self, parent, text):
        ctk.CTkLabel(
            parent,
            text=text,
            justify="center",
            text_color="#91A2BA",
            font=("Roboto", 13)
        ).pack(expand=True, pady=28)

    def add_online_user(self, username):
        frame = ctk.CTkFrame(
            self.online_list,
            fg_color="#17243A",
            corner_radius=10,
            border_width=1,
            border_color="#263957"
        )
        frame.pack(fill="x", pady=4, padx=4)
        ctk.CTkLabel(
            frame,
            text=f"●  {username}",
            text_color="#9BD9AE",
            anchor="w"
        ).pack(side="left", padx=10, pady=9)

    def add_room_item(self, room_id, host, players):
        frame = ctk.CTkFrame(
            self.rooms_list,
            fg_color="#17243A",
            corner_radius=12,
            border_width=1,
            border_color="#263957"
        )
        frame.pack(fill="x", pady=5, padx=4)
        info = ctk.CTkFrame(frame, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True, padx=13, pady=11)
        ctk.CTkLabel(
            info,
            text=f"Đấu 1 vs 1  ·  {players}/2 người",
            font=("Roboto", 13, "bold"),
            text_color="#F3F6FC",
            anchor="w"
        ).pack(anchor="w")
        ctk.CTkLabel(
            info,
            text=f"Phòng {room_id}  ·  Chủ phòng: {host}",
            font=("Roboto", 11),
            text_color="#91A2BA",
            anchor="w"
        ).pack(anchor="w", pady=(3, 0))
        return frame

    def update_rooms_list(self, rooms_data):
        if self._window_destroyed:
            return
        try:
            self.after(0, self._draw_rooms_list, rooms_data)
        except TclError:
            if not self._window_destroyed:
                raise

    def _draw_rooms_list(self, rooms_data):
        if self._window_destroyed:
            return
        for widget in self.rooms_list.winfo_children():
            widget.destroy()
        if not rooms_data:
            self._show_empty(self.rooms_list, "Chưa có phòng nào.\nTạo phòng mới để bắt đầu.")
            return

        for room in rooms_data:
            token = room["token"]
            frame = self.add_room_item(
                room_id=token,
                host=room["host"],
                players=room.get("players", 1)
            )
            if room.get("can_cancel", room.get("is_host", False)):
                text, color, hover, command = (
                    "Hủy phòng",
                    "#7B3442",
                    "#963D4F",
                    lambda room_token=token: self.cancel_room(room_token)
                )
            elif room.get("is_member"):
                text, color, hover, command = (
                    "Vào lại",
                    "#263F66",
                    "#335785",
                    lambda room_token=token: self.join_existing_room(room_token)
                )
            elif not room.get("can_join", True):
                text, color, hover, command = (
                    "Đủ người",
                    "#344257",
                    "#344257",
                    None
                )
            else:
                text, color, hover, command = (
                    "Tham gia",
                    "#28694A",
                    "#32855D",
                    lambda room_token=token: self.join_existing_room(room_token)
                )
            ctk.CTkButton(
                frame,
                text=text,
                width=92,
                height=36,
                fg_color=color,
                hover_color=hover,
                command=command,
                state="disabled" if command is None else "normal"
            ).pack(side="right", padx=12, pady=10)

    def join_existing_room(self, token):
        self._send_lobby_action({"action": "join_room_request", "token": token})

    def cancel_room(self, token):
        self._send_lobby_action({"action": "cancel_room", "token": token})

    def create_1vs1(self):
        self._send_lobby_action({"action": "create_room", "mode": "1vs1"})

    def _send_lobby_action(self, payload):
        if not self.tcp_client or not self.tcp_client.is_connected:
            self.show_server_error("Chưa kết nối tới máy chủ.")
            return
        try:
            self.tcp_client.send_message(payload)
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def show_server_error(self, message):
        if self._pending_lobby_call_id == "requesting":
            self._pending_lobby_call_id = None
        try:
            self.after(0, messagebox.showerror, "Sảnh chờ", message)
        except Exception as exc:
            print(f"[!] Sảnh chờ: {exc}")

    def update_online_users(self, users_data):
        self.after(0, self._draw_online_users, users_data)

    def _draw_online_users(self, users_data):
        if self._window_destroyed:
            return
        self.online_users = users_data if isinstance(users_data, list) else []
        for widget in self.online_list.winfo_children():
            widget.destroy()
        if not self.online_users:
            self._show_empty(self.online_list, "Chưa có người chơi online.")
        else:
            for user in self.online_users:
                username = user.get("username", "Unknown")
                rank = user.get("rank_points", 1000)
                frame = ctk.CTkFrame(
                    self.online_list,
                    fg_color="#17243A",
                    corner_radius=8
                )
                frame.pack(fill="x", pady=4, padx=4)
                ctk.CTkLabel(
                    frame,
                    text=f"●  {username}",
                    text_color="#9BD9AE",
                    anchor="w"
                ).pack(fill="x", padx=10, pady=(8, 0))
                ctk.CTkLabel(
                    frame,
                    text=f"♟  {rank} điểm",
                    text_color="#91A2BA",
                    anchor="w",
                    font=("Roboto", 11)
                ).pack(fill="x", padx=10, pady=(0, 8))
        if self.friends_window and self.friends_window.winfo_exists():
            self.friends_window.update_online_users(self.online_users)

    def open_friends(self):
        if not self.tcp_client or not self.tcp_client.is_connected:
            self.show_server_error("Chưa kết nối tới máy chủ.")
            return
        if self.friends_window and self.friends_window.winfo_exists():
            self.friends_window.focus()
            return
        self.friends_window = FriendsWindow(self)
        self.friends_window.update_social_state(
            self.friends,
            self.incoming_friend_requests,
            self.user_search_results,
            self.online_users
        )

    def handle_social_event(self, message):
        try:
            self.after(0, self._handle_social_event, message)
        except TclError:
            pass

    def _handle_social_event(self, message):
        if self._window_destroyed:
            return
        action = message.get("action")
        if action == "social_state":
            self.friends = message.get("friends", [])
            self.incoming_friend_requests = message.get(
                "incoming_requests",
                []
            )
            if self.friends_window and self.friends_window.winfo_exists():
                self.friends_window.update_social_state(
                    self.friends,
                    self.incoming_friend_requests,
                    self.user_search_results,
                    self.online_users
                )
        elif action == "user_search_results":
            self.user_search_results = message.get("users", [])
            if self.friends_window and self.friends_window.winfo_exists():
                self.friends_window.update_social_state(
                    self.friends,
                    self.incoming_friend_requests,
                    self.user_search_results,
                    self.online_users
                )
        elif action == "friend_action_result":
            result = message.get("result")
            status = {
                "sent": "Đã gửi lời mời kết bạn.",
                "outgoing_pending": "Bạn đã gửi lời mời trước đó.",
                "incoming_pending": "Người này đã gửi lời mời; hãy kiểm tra mục lời mời."
            }.get(result, "")
            if status:
                self.chat_status_label.configure(text=status)
        elif action == "direct_message_history":
            peer_uid = message.get("peer_uid")
            messages = message.get("messages", [])
            if isinstance(peer_uid, str) and isinstance(messages, list):
                current = self._direct_chat_messages.get(peer_uid, [])
                by_id = {
                    item.get("message_id"): item
                    for item in messages
                    if item.get("message_id")
                }
                for item in current:
                    message_id = item.get("message_id")
                    if message_id:
                        by_id[message_id] = item
                merged = list(by_id.values())
                merged.sort(key=lambda item: item.get("created_at", ""))
                self._direct_chat_messages[peer_uid] = merged
                if self._active_direct_peer_uid == peer_uid:
                    self._render_direct_messages()
        elif action == "direct_message":
            peer_uid = message.get("peer_uid")
            direct_message = message.get("message")
            if not isinstance(peer_uid, str) or not isinstance(direct_message, dict):
                return
            messages = self._direct_chat_messages.setdefault(peer_uid, [])
            message_id = direct_message.get("message_id")
            if not message_id or all(
                item.get("message_id") != message_id
                for item in messages
            ):
                messages.append(direct_message)
                messages.sort(key=lambda item: item.get("created_at", ""))
            if self._active_direct_peer_uid == peer_uid:
                self._render_direct_messages()
            elif direct_message.get("sender_uid") != self._get_own_uid():
                self.chat_status_label.configure(
                    text=f"Tin nhắn mới từ {direct_message.get('sender', 'bạn bè')}."
                )
        elif action in (
            "lobby_call_invite",
            "lobby_call_invite_sent",
            "lobby_call_rejected",
            "lobby_call_timeout",
            "lobby_call_cancelled",
            "lobby_call_started",
            "lobby_call_ended"
        ):
            self._handle_lobby_call_event(message)

    def start_lobby_call(self, peer_uid, peer_name):
        if _widget_exists(self.lobby_call_window):
            self.lobby_call_window.focus()
            return
        if self._pending_lobby_call_id:
            self.chat_status_label.configure(
                text="Bạn đang có lời mời gọi chờ xử lý."
            )
            return
        if not self.tcp_client or not self.tcp_client.is_connected:
            self.show_server_error("Chưa kết nối tới máy chủ.")
            return
        try:
            self.tcp_client.start_lobby_call(peer_uid)
            self._pending_lobby_call_id = "requesting"
            self.chat_status_label.configure(
                text=f"Đang gọi {peer_name}..."
            )
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def _respond_to_lobby_call(self, call_id, accepted):
        try:
            self.tcp_client.respond_to_lobby_call(call_id, accepted)
            self._pending_lobby_call_id = call_id if accepted else None
            if not accepted:
                self.chat_status_label.configure(text="Đã từ chối cuộc gọi.")
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def _handle_lobby_call_event(self, message):
        if self._window_destroyed:
            return
        action = message.get("action")
        call_id = message.get("call_id")
        if action == "lobby_call_invite":
            if _widget_exists(self.lobby_call_window):
                self._respond_to_lobby_call(call_id, False)
                return
            caller = message.get("caller_name", "Bạn bè")
            accepted = messagebox.askyesno(
                "Cuộc gọi đến",
                f"{caller} đang gọi cho bạn. Chấp nhận cuộc gọi?",
                parent=self
            )
            self._respond_to_lobby_call(call_id, accepted)
        elif action == "lobby_call_invite_sent":
            self._pending_lobby_call_id = call_id
            self.chat_status_label.configure(
                text=f"Đã gửi lời mời gọi tới {message.get('target_name', 'bạn bè')}."
            )
        elif action == "lobby_call_started":
            self._pending_lobby_call_id = call_id
            self._open_lobby_call_window(message)
        elif action == "lobby_call_rejected":
            self._pending_lobby_call_id = None
            self.chat_status_label.configure(
                text=f"{message.get('target_name', 'Người nhận')} đã từ chối cuộc gọi."
            )
        elif action == "lobby_call_timeout":
            self._pending_lobby_call_id = None
            self.chat_status_label.configure(text="Lời mời gọi đã hết hạn.")
        elif action == "lobby_call_cancelled":
            if self._pending_lobby_call_id == call_id:
                self._pending_lobby_call_id = None
            self.chat_status_label.configure(text="Lời mời gọi đã bị hủy.")
        elif action == "lobby_call_ended":
            if self._pending_lobby_call_id == call_id:
                self._pending_lobby_call_id = None
            window = self.lobby_call_window
            if _widget_exists(window):
                window.close_from_server(message.get("message", "Cuộc gọi đã kết thúc."))
            else:
                self.chat_status_label.configure(
                    text=message.get("message", "Cuộc gọi đã kết thúc.")
                )

    def _open_lobby_call_window(self, message):
        if self._window_destroyed:
            return
        call_id = message.get("call_id")
        if (
            not isinstance(call_id, str)
            or not isinstance(message.get("game_ip"), str)
            or not isinstance(message.get("voice_token"), str)
            or not isinstance(message.get("voice_port"), int)
        ):
            self.show_server_error("Thông tin kết nối cuộc gọi không hợp lệ.")
            self._end_lobby_call(call_id)
            return
        self.lobby_call_window = LobbyCallWindow(
            self,
            call_id,
            message.get("peer_name", "Bạn bè"),
            message["game_ip"],
            message["voice_port"],
            message["voice_token"]
        )

    def _end_lobby_call(self, call_id):
        if not isinstance(call_id, str) or not self.tcp_client:
            return
        try:
            self.tcp_client.end_lobby_call(call_id)
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def _get_own_uid(self):
        if not self.tcp_client:
            return None
        uid = self.tcp_client.user_data.get("uid")
        return uid if isinstance(uid, str) else None

    def open_direct_chat(self, peer_uid, peer_name):
        if not isinstance(peer_uid, str) or not peer_uid:
            return
        self._active_direct_peer_uid = peer_uid
        self._active_direct_peer_name = peer_name
        self.chat_title_label.configure(text=f"Nhắn riêng với {peer_name}")
        self.chat_back_button.grid()
        self.lobby_chat_input.configure(
            placeholder_text=f"Nhắn tin cho {peer_name}..."
        )
        self.share_match_button.configure(
            text="Chia sẻ hồ sơ",
            command=self.share_profile_with_peer
        )
        self._render_direct_messages()
        try:
            self.tcp_client.get_direct_messages(peer_uid)
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def show_lobby_chat(self):
        self._active_direct_peer_uid = None
        self._active_direct_peer_name = None
        self.chat_title_label.configure(
            text="Chat sảnh · chia sẻ tin nhắn và bản ghi trận"
        )
        self.chat_back_button.grid_remove()
        self.lobby_chat_input.configure(
            placeholder_text="Viết tin nhắn sảnh..."
        )
        self.share_match_button.configure(
            text="Chia sẻ ván gần nhất",
            command=self.share_latest_match
        )
        self._set_lobby_chat_history(self._lobby_chat_messages)

    def share_profile_with_peer(self):
        peer_uid = self._active_direct_peer_uid
        if not peer_uid or not self.tcp_client:
            return
        try:
            self.tcp_client.share_profile(peer_uid)
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def _render_direct_messages(self):
        if not self._active_direct_peer_uid:
            return
        for widget in self.lobby_chat_display.winfo_children():
            widget.destroy()
        messages = self._direct_chat_messages.get(
            self._active_direct_peer_uid,
            []
        )
        if not messages:
            self._show_empty(
                self.lobby_chat_display,
                "Chưa có tin nhắn. Hãy bắt đầu trò chuyện."
            )
            return
        for message in messages:
            self._render_chat_message(self.lobby_chat_display, message)
        self.lobby_chat_display.after(
            50, lambda: self.lobby_chat_display._parent_canvas.yview_moveto(1.0)
        )

    def update_match_history(self, records):
        self.after(0, self._set_match_history, records)

    def _set_match_history(self, records):
        self.match_history = records if isinstance(records, list) else []
        if self.profile_window and self.profile_window.winfo_exists():
            self._draw_match_history()

    def show_profile(self):
        if not self.tcp_client or not self.tcp_client.is_connected:
            self.show_server_error("Chưa kết nối tới máy chủ.")
            return
        try:
            self.tcp_client.get_match_history()
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

        if self.profile_window and self.profile_window.winfo_exists():
            self.profile_window.focus()
            return

        self.profile_window = ctk.CTkToplevel(self)
        self.profile_window.title(f"Hồ sơ trận đấu · {self.username}")
        self.profile_window.geometry("680x600")
        self.profile_window.minsize(560, 420)
        self.profile_window.transient(self)
        self.profile_window.grid_columnconfigure(0, weight=1)
        self.profile_window.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(
            self.profile_window,
            text=f"Lịch sử trận đấu của {self.username}",
            font=("Roboto", 21, "bold"),
            text_color="#F3F6FC"
        ).grid(row=0, column=0, sticky="w", padx=20, pady=(18, 12))
        self.profile_history_list = ctk.CTkScrollableFrame(
            self.profile_window,
            fg_color="#111C2E",
            corner_radius=12
        )
        self.profile_history_list.grid(
            row=1, column=0, sticky="nsew", padx=16, pady=(0, 16)
        )
        self._draw_match_history()

    def _draw_match_history(self):
        for widget in self.profile_history_list.winfo_children():
            widget.destroy()
        if not self.match_history:
            self._show_empty(
                self.profile_history_list,
                "Chưa có trận nào được lưu.\nHoàn thành một trận để tạo hồ sơ."
            )
            return

        for record in self.match_history:
            item = ctk.CTkFrame(
                self.profile_history_list,
                fg_color="#17243A",
                corner_radius=10
            )
            item.pack(fill="x", padx=5, pady=5)
            details = ctk.CTkFrame(item, fg_color="transparent")
            details.pack(side="left", fill="x", expand=True, padx=12, pady=10)
            ctk.CTkLabel(
                details,
                text=self._record_title(record),
                font=("Roboto", 13, "bold"),
                text_color="#F3F6FC",
                anchor="w"
            ).pack(anchor="w")
            ctk.CTkLabel(
                details,
                text=self._record_players_text(record),
                font=("Roboto", 11),
                text_color="#91A2BA",
                anchor="w"
            ).pack(anchor="w", pady=(3, 0))
            actions = ctk.CTkFrame(item, fg_color="transparent")
            actions.pack(side="right", padx=10)
            ctk.CTkButton(
                actions,
                text="Nước đi",
                width=78,
                command=lambda saved=record: self.view_match_record(saved)
            ).pack(pady=3)
            ctk.CTkButton(
                actions,
                text="Chia sẻ",
                width=78,
                fg_color="#28694A",
                hover_color="#32855D",
                command=lambda saved=record: self.share_match(saved)
            ).pack(pady=3)
            ctk.CTkButton(
                actions,
                text="Chat trận",
                width=78,
                command=lambda saved=record: self.load_match_chat(saved)
            ).pack(pady=3)

    def _record_title(self, record):
        mode = "2 vs 2" if record.get("mode") == "2vs2" else "1 vs 1"
        result = record.get("result", "—")
        completed_at = record.get("completed_at", "")
        date_text = completed_at.replace("T", " ")[:16] if completed_at else ""
        move_count = record.get("moves_count", len(record.get("moves", [])))
        return f"{mode} · {result} · {move_count} nước · {date_text}"

    @staticmethod
    def _record_players_text(record):
        players = record.get("players", [])
        return "  |  ".join(
            f"{player.get('username', 'Người chơi')} ({'Trắng' if player.get('team') == 'white' else 'Đen'})"
            for player in players
        )

    def view_match_record(self, record):
        dialog = ctk.CTkToplevel(self)
        dialog.title(f"Biên bản trận · {record.get('match_id', '')}")
        dialog.geometry("620x560")
        dialog.transient(self)
        dialog.grid_columnconfigure(0, weight=1)
        dialog.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(
            dialog,
            text=self._record_title(record),
            font=("Roboto", 16, "bold"),
            wraplength=570
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(16, 5))
        moves_text = self._format_moves(record.get("moves", []))
        moves_box = ctk.CTkTextbox(dialog, wrap="word")
        moves_box.grid(row=1, column=0, sticky="nsew", padx=16, pady=8)
        moves_box.insert("1.0", moves_text)
        moves_box.configure(state="disabled")
        ctk.CTkLabel(
            dialog,
            text=f"Kết thúc: {record.get('reason', '')}",
            wraplength=570,
            justify="left"
        ).grid(row=2, column=0, sticky="w", padx=16, pady=(0, 16))

    def load_match_chat(self, record):
        match_id = record.get("match_id")
        if not match_id:
            self.show_server_error("Bản ghi trận thiếu mã trận.")
            return
        try:
            self.tcp_client.get_match_chat(match_id)
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def display_match_chat_history(self, match_id, messages):
        self.after(0, self._show_match_chat_history, match_id, messages)

    def load_shared_match_record(self, match_id):
        try:
            self.tcp_client.get_shared_match_record(match_id)
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def display_shared_match_record(self, record):
        self.after(0, self.view_match_record, record)

    def _show_match_chat_history(self, match_id, messages):
        dialog = self._match_chat_dialogs.get(match_id)
        if dialog and dialog.winfo_exists():
            dialog.destroy()
        dialog = ctk.CTkToplevel(self)
        dialog.title(f"Chat trận · {match_id}")
        dialog.geometry("620x520")
        dialog.transient(self)
        dialog.grid_columnconfigure(0, weight=1)
        dialog.grid_rowconfigure(0, weight=1)
        self._match_chat_dialogs[match_id] = dialog
        chat_list = ctk.CTkScrollableFrame(
            dialog,
            fg_color="#0E1929",
            corner_radius=10
        )
        chat_list.grid(row=0, column=0, sticky="nsew", padx=14, pady=14)
        if not messages:
            self._show_empty(chat_list, "Trận này chưa có tin nhắn được lưu.")
        for message in messages:
            self._render_chat_message(chat_list, message)

    @staticmethod
    def _format_moves(moves):
        if not moves:
            return "Trận đấu chưa có nước đi."
        lines = []
        for index, move in enumerate(moves):
            ply = move.get("ply", index + 1)
            notation = move.get("san", move.get("uci", ""))
            if ply % 2:
                lines.append(f"{(ply + 1) // 2}. {notation}")
            else:
                lines[-1] += f"  {notation}"
        return "\n".join(lines)

    def share_latest_match(self):
        if not self.match_history:
            self.show_server_error("Bạn chưa có hồ sơ trận để chia sẻ.")
            return
        self.share_match(self.match_history[0])

    def share_match(self, record):
        match_id = record.get("match_id")
        if not match_id:
            self.show_server_error("Bản ghi trận thiếu mã trận.")
            return
        try:
            self.tcp_client.send_lobby_chat(
                f"Đã chia sẻ bản ghi trận: {self._record_title(record)}",
                match_id
            )
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def _send_lobby_chat_on_enter(self, _event):
        self.send_lobby_message()
        return "break"

    def send_lobby_message(self):
        text = self.lobby_chat_input.get().strip()
        if not text:
            return
        if not self.tcp_client or not self.tcp_client.is_connected:
            self.show_server_error("Chưa kết nối tới máy chủ.")
            return
        try:
            if self._active_direct_peer_uid:
                self.tcp_client.send_direct_message(
                    self._active_direct_peer_uid,
                    text
                )
            else:
                self.tcp_client.send_lobby_chat(text)
            self.lobby_chat_input.delete(0, "end")
        except (ConnectionError, OSError) as exc:
            self.show_server_error(str(exc))

    def display_lobby_chat(self, message):
        self.after(0, self._append_lobby_chat, message)

    def update_lobby_chat_history(self, messages):
        self.after(0, self._set_lobby_chat_history, messages)

    def _set_lobby_chat_history(self, messages):
        history = list(messages) if isinstance(messages, list) else []
        history_ids = {
            message.get("message_id")
            for message in history
            if message.get("message_id")
        }
        history.extend(
            message
            for message in self._lobby_chat_messages
            if message.get("message_id") not in history_ids
        )
        self._lobby_chat_messages = history
        if self._active_direct_peer_uid:
            return
        for widget in self.lobby_chat_display.winfo_children():
            widget.destroy()
        for message in self._lobby_chat_messages:
            self._render_chat_message(self.lobby_chat_display, message)
        if self._lobby_chat_messages:
            self.lobby_chat_display.after(
                50, lambda: self.lobby_chat_display._parent_canvas.yview_moveto(1.0)
            )

    def _append_lobby_chat(self, message):
        message_id = message.get("message_id")
        if message_id and any(
            previous.get("message_id") == message_id
            for previous in self._lobby_chat_messages
        ):
            return
        self._lobby_chat_messages.append(message)
        if self._active_direct_peer_uid:
            return
        self._render_chat_message(self.lobby_chat_display, message)
        self.lobby_chat_display.after(
            50, lambda: self.lobby_chat_display._parent_canvas.yview_moveto(1.0)
        )

    def _render_chat_message(self, parent, message):
        sender = message.get("sender", "Người chơi")
        row = ctk.CTkFrame(parent, fg_color="#17243A", corner_radius=8)
        row.pack(fill="x", padx=4, pady=4)
        message_text = message.get("message", "")
        if message_text:
            ctk.CTkLabel(
                row,
                text=f"{sender}: {message_text}",
                anchor="w",
                justify="left",
                wraplength=780,
                text_color="#F3F6FC"
            ).pack(fill="x", padx=10, pady=(7, 3))
        profile_card = message.get("profile_card")
        if isinstance(profile_card, dict):
            profile = ctk.CTkFrame(row, fg_color="#20324B", corner_radius=7)
            profile.pack(fill="x", padx=8, pady=(2, 8))
            ctk.CTkLabel(
                profile,
                text=(
                    f"♟ {profile_card.get('username', 'Người chơi')}  ·  "
                    f"{profile_card.get('rank_points', 1000)} điểm\n"
                    f"{profile_card.get('matches_played', 0)} trận gần nhất  |  "
                    f"Thắng: {profile_card.get('wins', 0)}  |  "
                    f"Hòa: {profile_card.get('draws', 0)}  |  "
                    f"Thua: {profile_card.get('losses', 0)}"
                ),
                anchor="w",
                justify="left",
                wraplength=750,
                text_color="#B9C9DF"
            ).pack(fill="x", padx=9, pady=7)
        record = message.get("record") or message.get("record_summary")
        if isinstance(record, dict):
            detail = ctk.CTkFrame(row, fg_color="#20324B", corner_radius=7)
            detail.pack(fill="x", padx=8, pady=(2, 8))
            ctk.CTkLabel(
                detail,
                text=f"{self._record_title(record)}\n{self._record_players_text(record)}",
                anchor="w",
                justify="left",
                wraplength=750,
                text_color="#B9C9DF"
            ).pack(side="left", fill="x", expand=True, padx=9, pady=7)
            ctk.CTkButton(
                detail,
                text="Xem biên bản",
                width=105,
                command=lambda match_id=record.get("match_id"): self.load_shared_match_record(match_id)
            ).pack(side="right", padx=8, pady=6)
        attachment = message.get("attachment")
        if isinstance(attachment, dict):
            attachment_row = ctk.CTkFrame(
                row,
                fg_color="#20324B",
                corner_radius=7
            )
            attachment_row.pack(fill="x", padx=8, pady=(2, 8))
            size_mb = attachment.get("bytes", 0) / (1024 * 1024)
            ctk.CTkLabel(
                attachment_row,
                text=(
                    f"{self._attachment_icon(attachment.get('category'))} "
                    f"{attachment.get('filename', 'Tệp')} · {size_mb:.1f} MB"
                ),
                anchor="w",
                text_color="#B9C9DF"
            ).pack(side="left", fill="x", expand=True, padx=9, pady=7)
            ctk.CTkButton(
                attachment_row,
                text="Mở tệp",
                width=78,
                command=lambda url=attachment.get("secure_url"): self._open_attachment(url)
            ).pack(side="right", padx=8, pady=6)

    @staticmethod
    def _attachment_icon(category):
        return {
            "image": "🖼",
            "video": "🎬",
            "audio": "🎙",
            "document": "📄"
        }.get(category, "📎")

    def _open_attachment(self, url):
        if (
            not isinstance(url, str)
            or not url.startswith(
                f"https://res.cloudinary.com/{CLOUDINARY_CLOUD_NAME}/"
            )
        ):
            self.show_server_error("Đường dẫn tệp không hợp lệ.")
            return
        try:
            webbrowser.open(url)
        except OSError as exc:
            self.show_server_error(f"Không thể mở tệp: {exc}")

    def choose_chat_file(self):
        if self._upload_in_progress:
            return
        filename = filedialog.askopenfilename(
            parent=self,
            title=(
                "Chọn tệp gửi tin nhắn riêng"
                if self._active_direct_peer_uid
                else "Chọn tệp gửi vào chat sảnh"
            ),
            filetypes=[
                ("Tệp được hỗ trợ", "*.jpg *.jpeg *.png *.gif *.webp *.mp4 *.mov *.webm *.pdf *.doc *.docx *.wav *.mp3 *.m4a *.ogg"),
                ("Tất cả tệp", "*.*")
            ]
        )
        if filename:
            self._request_file_upload(
                filename,
                "",
                recipient_uid=self._active_direct_peer_uid
            )

    def open_emoji_picker(self):
        picker = ctk.CTkToplevel(self)
        picker.title("Chọn cảm xúc")
        picker.geometry("300x180")
        picker.resizable(False, False)
        picker.transient(self)
        emojis = ("😀", "😂", "😊", "😍", "🤔", "😮", "😢", "😎", "👍", "👏", "🔥", "❤️")
        for index, emoji in enumerate(emojis):
            button = ctk.CTkButton(
                picker,
                text=emoji,
                width=42,
                height=42,
                font=("Segoe UI Emoji", 20),
                command=lambda selected=emoji: self._insert_emoji(picker, selected)
            )
            button.grid(row=index // 6, column=index % 6, padx=4, pady=5)

    def _insert_emoji(self, picker, emoji):
        self.lobby_chat_input.insert("insert", emoji)
        picker.destroy()
        self.lobby_chat_input.focus_set()

    def toggle_voice_note_recording(self):
        if self._voice_recording:
            self.stop_voice_note_recording()
            return
        if self._upload_in_progress:
            return
        try:
            import sounddevice as sd

            self._voice_chunks = []
            self._voice_recording_started = time.monotonic()
            self._voice_recording = True
            self._voice_note_recipient_uid = self._active_direct_peer_uid
            self._voice_stream = sd.InputStream(
                samplerate=VOICE_SAMPLE_RATE,
                channels=1,
                dtype="int16",
                callback=self._capture_voice_chunk
            )
            self._voice_stream.start()
            self.voice_note_button.configure(
                text="■",
                fg_color="#C62828",
                hover_color="#B71C1C"
            )
            self.chat_status_label.configure(
                text=f"Đang ghi âm · tối đa {MAX_VOICE_NOTE_SECONDS} giây"
            )
            self._voice_stop_after_id = self.after(
                MAX_VOICE_NOTE_SECONDS * 1000,
                self._stop_voice_note_if_active
            )
        except Exception as exc:
            self._voice_recording = False
            if self._voice_stream:
                try:
                    self._voice_stream.close()
                except Exception as close_exc:
                    print(f"[!] Không thể đóng luồng ghi âm: {close_exc}")
                self._voice_stream = None
            self.show_server_error(f"Không thể bắt đầu ghi âm: {exc}")

    def _capture_voice_chunk(self, indata, _frames, _time_info, status):
        if status:
            print(f"[!] Voice note: {status}")
        if not self._voice_recording:
            return
        with self._voice_lock:
            self._voice_chunks.append(indata.copy().tobytes())

    def _stop_voice_note_if_active(self):
        if self._voice_recording:
            self.stop_voice_note_recording()

    def stop_voice_note_recording(self):
        if not self._voice_recording:
            return
        self._voice_recording = False
        if self._voice_stop_after_id:
            try:
                self.after_cancel(self._voice_stop_after_id)
            except TclError:
                pass
            self._voice_stop_after_id = None
        stream = self._voice_stream
        self._voice_stream = None
        if stream:
            try:
                stream.stop()
                stream.close()
            except Exception as exc:
                self.show_server_error(f"Không thể dừng ghi âm: {exc}")
        self.voice_note_button.configure(
            text="🎙",
            fg_color="#7B3442",
            hover_color="#963D4F"
        )
        with self._voice_lock:
            audio_data = b"".join(self._voice_chunks)
            self._voice_chunks.clear()
        if not audio_data:
            self.chat_status_label.configure(text="Không thu được âm thanh.")
            return

        temp_file = tempfile.NamedTemporaryFile(
            prefix="chess-voice-",
            suffix=".wav",
            delete=False
        )
        temp_path = temp_file.name
        temp_file.close()
        try:
            with wave.open(temp_path, "wb") as audio_file:
                audio_file.setnchannels(1)
                audio_file.setsampwidth(2)
                audio_file.setframerate(VOICE_SAMPLE_RATE)
                audio_file.writeframes(audio_data)
            self._request_file_upload(
                temp_path,
                "🎙 Ghi âm",
                cleanup_after_upload=True,
                recipient_uid=self._voice_note_recipient_uid
            )
            self._voice_note_recipient_uid = None
        except Exception as exc:
            self._voice_note_recipient_uid = None
            Path(temp_path).unlink(missing_ok=True)
            self.show_server_error(f"Không thể chuẩn bị tệp ghi âm: {exc}")

    def _request_file_upload(
        self,
        path,
        caption,
        cleanup_after_upload=False,
        recipient_uid=None
    ):
        if not self.tcp_client or not self.tcp_client.is_connected:
            if cleanup_after_upload:
                Path(path).unlink(missing_ok=True)
            self.show_server_error("Chưa kết nối tới máy chủ.")
            return
        try:
            upload = describe_upload(path)
        except (OSError, ValueError) as exc:
            if cleanup_after_upload:
                Path(path).unlink(missing_ok=True)
            self.show_server_error(str(exc))
            return
        self._upload_in_progress = True
        self.attach_file_button.configure(state="disabled")
        self.voice_note_button.configure(state="disabled")
        self.chat_status_label.configure(
            text=f"Đang chuẩn bị tải {upload['filename']}..."
        )

        def signature_ready(response):
            try:
                self.after(
                    0,
                    self._upload_with_signature,
                    path,
                    caption,
                    cleanup_after_upload,
                    recipient_uid,
                    response
                )
            except Exception:
                if cleanup_after_upload:
                    Path(path).unlink(missing_ok=True)

        try:
            self.tcp_client.request_cloudinary_signature(
                upload["resource_type"],
                signature_ready
            )
        except (ConnectionError, OSError) as exc:
            self._finish_upload_error(str(exc), path, cleanup_after_upload)

    def _upload_with_signature(
        self,
        path,
        caption,
        cleanup_after_upload,
        recipient_uid,
        signature
    ):
        if signature.get("status") == "error":
            self._finish_upload_error(
                signature.get("message", "Không thể cấp quyền tải tệp."),
                path,
                cleanup_after_upload
            )
            return
        self.chat_status_label.configure(text="Đang tải tệp lên Cloudinary...")
        threading.Thread(
            target=self._upload_worker,
            args=(
                path,
                caption,
                cleanup_after_upload,
                recipient_uid,
                signature
            ),
            daemon=True
        ).start()

    def _upload_worker(
        self,
        path,
        caption,
        cleanup_after_upload,
        recipient_uid,
        signature
    ):
        try:
            attachment = upload_file(path, signature)
            self.after(
                0,
                self._finish_file_upload,
                caption,
                attachment,
                recipient_uid
            )
        except Exception as exc:
            try:
                self.after(0, self._finish_upload_error, str(exc), path, False)
            except Exception:
                print(f"[!] Cloudinary upload: {exc}")
        finally:
            if cleanup_after_upload:
                Path(path).unlink(missing_ok=True)

    def _finish_file_upload(self, caption, attachment, recipient_uid=None):
        try:
            if recipient_uid:
                self.tcp_client.send_direct_message(
                    recipient_uid,
                    caption,
                    attachment=attachment
                )
            else:
                self.tcp_client.send_lobby_chat(
                    caption,
                    attachment=attachment
                )
        except (ConnectionError, OSError) as exc:
            self.show_server_error(f"Tệp đã tải lên nhưng không gửi được vào chat: {exc}")
        self._upload_in_progress = False
        self.attach_file_button.configure(state="normal")
        self.voice_note_button.configure(state="normal")
        self.chat_status_label.configure(text="")

    def _finish_upload_error(self, message, path=None, cleanup_file=False):
        if cleanup_file and path:
            Path(path).unlink(missing_ok=True)
        self._upload_in_progress = False
        self.attach_file_button.configure(state="normal")
        self.voice_note_button.configure(state="normal")
        self.chat_status_label.configure(text="")
        self.show_server_error(f"Tải tệp thất bại: {message}")

    def logout(self):
        self._window_destroyed = True
        self._discard_voice_note_recording()
        if self.tcp_client:
            self.tcp_client.disconnect()
        if self.on_logout:
            self.on_logout()
        self.destroy()

    def on_closing(self):
        self._window_destroyed = True
        self._discard_voice_note_recording()
        if self.tcp_client:
            self.tcp_client.disconnect()
        if self.on_close:
            self.on_close()
        self.destroy()
        self.quit()

    def destroy(self):
        self._window_destroyed = True
        super().destroy()

    def _discard_voice_note_recording(self):
        self._voice_recording = False
        if self._voice_stop_after_id:
            try:
                self.after_cancel(self._voice_stop_after_id)
            except TclError:
                pass
            self._voice_stop_after_id = None
        stream = self._voice_stream
        self._voice_stream = None
        if stream:
            try:
                stream.stop()
                stream.close()
            except Exception as exc:
                print(f"[!] Không thể dừng ghi âm khi đóng sảnh: {exc}")
        with self._voice_lock:
            self._voice_chunks.clear()


class FriendsWindow(ctk.CTkToplevel):
    def __init__(self, lobby):
        super().__init__(lobby)
        self.lobby = lobby
        self.friends = []
        self.requests = []
        self.search_results = []
        self.online_uids = None
        self.title("Bạn bè")
        self.geometry("900x700")
        self.minsize(760, 560)
        self.configure(fg_color="#0B1423")
        self.transient(lobby)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.grid_columnconfigure((0, 1), weight=1, uniform="friends")
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            self,
            text="Bạn bè",
            font=("Roboto", 25, "bold"),
            text_color="#F3F6FC"
        ).grid(row=0, column=0, sticky="w", padx=20, pady=(18, 12))
        ctk.CTkLabel(
            self,
            text="Tìm người chơi, xử lý lời mời và kết nối riêng tư.",
            font=("Roboto", 12),
            text_color="#91A2BA"
        ).grid(row=0, column=1, sticky="e", padx=20, pady=(18, 12))

        left = ctk.CTkFrame(self, fg_color="#111C2E", corner_radius=12)
        left.grid(row=1, column=0, sticky="nsew", padx=(16, 8), pady=(0, 16))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(3, weight=1)
        ctk.CTkLabel(
            left,
            text="Tìm kiếm theo username",
            font=("Roboto", 14, "bold"),
            anchor="w"
        ).grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 8))
        search_row = ctk.CTkFrame(left, fg_color="transparent")
        search_row.grid(row=1, column=0, sticky="ew", padx=12)
        search_row.grid_columnconfigure(0, weight=1)
        self.search_entry = ctk.CTkEntry(
            search_row,
            placeholder_text="Nhập username..."
        )
        self.search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.search_entry.bind("<Return>", self._search)
        ctk.CTkButton(
            search_row,
            text="Tìm",
            width=64,
            command=self._search
        ).grid(row=0, column=1)
        ctk.CTkLabel(
            left,
            text="Kết quả",
            font=("Roboto", 12, "bold"),
            anchor="w",
            text_color="#B9C9DF"
        ).grid(row=2, column=0, sticky="ew", padx=14, pady=(12, 4))
        self.search_list = ctk.CTkScrollableFrame(
            left,
            fg_color="#0D1728",
            corner_radius=8
        )
        self.search_list.grid(
            row=3, column=0, sticky="nsew", padx=10, pady=(0, 12)
        )

        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=1, column=1, sticky="nsew", padx=(8, 16), pady=(0, 16))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(3, weight=1)
        requests_panel = ctk.CTkFrame(
            right,
            fg_color="#111C2E",
            corner_radius=12
        )
        requests_panel.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        requests_panel.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            requests_panel,
            text="Lời mời kết bạn",
            font=("Roboto", 14, "bold"),
            anchor="w"
        ).pack(fill="x", padx=14, pady=(12, 4))
        self.requests_list = ctk.CTkScrollableFrame(
            requests_panel,
            fg_color="#0D1728",
            height=150,
            corner_radius=8
        )
        self.requests_list.pack(fill="x", padx=10, pady=(0, 10))

        friends_panel = ctk.CTkFrame(
            right,
            fg_color="#111C2E",
            corner_radius=12
        )
        friends_panel.grid(row=3, column=0, sticky="nsew")
        friends_panel.grid_columnconfigure(0, weight=1)
        friends_panel.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(
            friends_panel,
            text="Danh sách bạn bè",
            font=("Roboto", 14, "bold"),
            anchor="w"
        ).grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        self.friends_list = ctk.CTkScrollableFrame(
            friends_panel,
            fg_color="#0D1728",
            corner_radius=8
        )
        self.friends_list.grid(
            row=1, column=0, sticky="nsew", padx=10, pady=(0, 10)
        )

    def _close(self):
        self.lobby.friends_window = None
        self.destroy()

    def update_social_state(self, friends, requests, search_results, online_users):
        self.friends = friends if isinstance(friends, list) else []
        self.requests = requests if isinstance(requests, list) else []
        self.search_results = (
            search_results if isinstance(search_results, list) else []
        )
        self.update_online_users(online_users)
        self._render_search_results()
        self._render_requests()
        self._render_friends()

    def update_online_users(self, users):
        self.online_uids = {
            user.get("uid")
            for user in users
            if isinstance(user, dict) and isinstance(user.get("uid"), str)
        }
        self._render_search_results()
        self._render_requests()
        self._render_friends()

    def _is_online(self, user):
        if self.online_uids is None:
            return bool(user.get("online"))
        return user.get("uid") in self.online_uids

    def _search(self, _event=None):
        query = self.search_entry.get().strip()
        if not query:
            self.lobby.chat_status_label.configure(
                text="Nhập username cần tìm."
            )
            return "break"
        try:
            self.lobby.tcp_client.search_users(query)
        except (ConnectionError, OSError) as exc:
            self.lobby.show_server_error(str(exc))
        return "break"

    def _render_search_results(self):
        for widget in self.search_list.winfo_children():
            widget.destroy()
        if not self.search_results:
            self._empty(self.search_list, "Nhập username để tìm người chơi.")
            return
        for user in self.search_results:
            row = self._row(self.search_list)
            online = self._is_online(user)
            ctk.CTkLabel(
                row,
                text=(
                    f"{'●' if online else '○'}  "
                    f"{user.get('username', 'Người chơi')}\n"
                    f"{user.get('rank_points', 1000)} điểm"
                ),
                text_color="#9BD9AE" if online else "#B9C9DF",
                justify="left",
                anchor="w"
            ).pack(side="left", fill="x", expand=True, padx=10, pady=8)
            relationship = user.get("relationship", "none")
            if relationship == "none":
                ctk.CTkButton(
                    row,
                    text="Kết bạn",
                    width=82,
                    command=lambda uid=user.get("uid"): self._send_request(uid)
                ).pack(side="right", padx=6)
            else:
                status = {
                    "friends": "Bạn bè",
                    "outgoing_pending": "Đã gửi",
                    "incoming_pending": "Có lời mời"
                }.get(relationship, "Đã gửi")
                ctk.CTkLabel(
                    row,
                    text=status,
                    text_color="#91A2BA"
                ).pack(side="right", padx=10)

    def _render_requests(self):
        for widget in self.requests_list.winfo_children():
            widget.destroy()
        if not self.requests:
            self._empty(self.requests_list, "Không có lời mời mới.")
            return
        for request in self.requests:
            row = self._row(self.requests_list)
            online = self._is_online(request)
            ctk.CTkLabel(
                row,
                text=(
                    f"{'●' if online else '○'}  "
                    f"{request.get('username', 'Người chơi')}  ·  "
                    f"{request.get('rank_points', 1000)} điểm"
                ),
                text_color="#B9C9DF",
                anchor="w"
            ).pack(side="left", fill="x", expand=True, padx=8, pady=8)
            ctk.CTkButton(
                row,
                text="✓",
                width=38,
                fg_color="#28694A",
                hover_color="#327F5B",
                command=lambda item=request: self._respond(item, True)
            ).pack(side="right", padx=(3, 5))
            ctk.CTkButton(
                row,
                text="×",
                width=38,
                fg_color="#7B3442",
                hover_color="#963D4F",
                command=lambda item=request: self._respond(item, False)
            ).pack(side="right", padx=3)

    def _render_friends(self):
        for widget in self.friends_list.winfo_children():
            widget.destroy()
        if not self.friends:
            self._empty(self.friends_list, "Bạn chưa có bạn bè.")
            return
        for friend in self.friends:
            row = self._row(self.friends_list)
            online = self._is_online(friend)
            ctk.CTkLabel(
                row,
                text=(
                    f"{'●' if online else '○'}  "
                    f"{friend.get('username', 'Người chơi')}\n"
                    f"{friend.get('rank_points', 1000)} điểm · "
                    f"{'Đang online' if online else 'Offline'}"
                ),
                text_color="#9BD9AE" if online else "#B9C9DF",
                justify="left",
                anchor="w"
            ).pack(side="left", fill="x", expand=True, padx=8, pady=8)
            ctk.CTkButton(
                row,
                text="Nhắn",
                width=58,
                state="normal" if online else "disabled",
                command=lambda item=friend: self._open_chat(item)
            ).pack(side="right", padx=(2, 5))
            ctk.CTkButton(
                row,
                text="Gọi",
                width=50,
                state="normal" if online else "disabled",
                command=lambda item=friend: self._start_call(item)
            ).pack(side="right", padx=2)
            ctk.CTkButton(
                row,
                text="Xóa",
                width=48,
                fg_color="#7B3442",
                hover_color="#963D4F",
                command=lambda item=friend: self._remove_friend(item)
            ).pack(side="right", padx=2)

    def _send_request(self, uid):
        if not isinstance(uid, str) or not uid:
            return
        try:
            self.lobby.tcp_client.send_friend_request(uid)
        except (ConnectionError, OSError) as exc:
            self.lobby.show_server_error(str(exc))

    def _respond(self, request, accept):
        try:
            self.lobby.tcp_client.respond_to_friend_request(
                request.get("request_id"),
                accept
            )
        except (ConnectionError, OSError) as exc:
            self.lobby.show_server_error(str(exc))

    def _remove_friend(self, friend):
        username = friend.get("username", "người chơi này")
        if not messagebox.askyesno(
            "Xóa bạn",
            f"Xóa {username} khỏi danh sách bạn bè?\n"
            "Lịch sử tin nhắn cũ vẫn được giữ lại.",
            parent=self
        ):
            return
        try:
            self.lobby.tcp_client.remove_friend(friend.get("uid"))
        except (ConnectionError, OSError) as exc:
            self.lobby.show_server_error(str(exc))

    def _open_chat(self, friend):
        self.lobby.open_direct_chat(
            friend.get("uid"),
            friend.get("username", "bạn bè")
        )
        self.lobby.focus_force()

    def _start_call(self, friend):
        start_call = getattr(self.lobby, "start_lobby_call", None)
        if not callable(start_call):
            self.lobby.show_server_error("Tính năng gọi từ sảnh chưa sẵn sàng.")
            return
        start_call(
            friend.get("uid"),
            friend.get("username", "bạn bè")
        )

    @staticmethod
    def _row(parent):
        row = ctk.CTkFrame(parent, fg_color="#17243A", corner_radius=8)
        row.pack(fill="x", padx=4, pady=4)
        return row

    @staticmethod
    def _empty(parent, text):
        ctk.CTkLabel(
            parent,
            text=text,
            text_color="#91A2BA",
            justify="center"
        ).pack(fill="x", padx=8, pady=12)


class LobbyCallWindow(ctk.CTkToplevel):
    def __init__(self, lobby, call_id, peer_name, host, port, token):
        super().__init__(lobby)
        self.lobby = lobby
        self.call_id = call_id
        self.peer_name = peer_name
        self._closing = False
        self._media_ready = False
        self._microphone_enabled = False
        self._camera_enabled = False
        self._video_labels = {}
        self._video_images = {}
        self.title(f"Gọi với {peer_name}")
        self.geometry("760x520")
        self.minsize(620, 430)
        self.configure(fg_color="#0B1423")
        self.transient(lobby)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.grid_columnconfigure((0, 1), weight=1, uniform="call")
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            self,
            text=f"Cuộc gọi với {peer_name}",
            font=("Roboto", 21, "bold"),
            text_color="#F3F6FC"
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=18, pady=(16, 8))
        self._create_video_tile(
            0,
            "Bạn bè",
            "Đang chờ hình ảnh...",
            "#peer_video"
        )
        self._create_video_tile(
            1,
            "Bạn",
            "Camera đang tắt",
            "#local_video"
        )

        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.grid(row=2, column=0, columnspan=2, pady=(8, 6))
        self.microphone_button = ctk.CTkButton(
            controls,
            text="Mic đang tắt",
            width=130,
            state="disabled",
            command=self._toggle_microphone
        )
        self.microphone_button.pack(side="left", padx=6)
        self.camera_button = ctk.CTkButton(
            controls,
            text="Camera đang tắt",
            width=150,
            state="disabled",
            command=self._toggle_camera
        )
        self.camera_button.pack(side="left", padx=6)
        ctk.CTkButton(
            controls,
            text="Kết thúc",
            width=110,
            fg_color="#7B3442",
            hover_color="#963D4F",
            command=self._close
        ).pack(side="left", padx=6)
        self.status_label = ctk.CTkLabel(
            self,
            text="Đang kết nối media... Mic và camera đang tắt.",
            text_color="#91A2BA"
        )
        self.status_label.grid(
            row=3, column=0, columnspan=2, sticky="ew", padx=18, pady=(0, 12)
        )

        self.media = UDPCallClient(
            host,
            port,
            token,
            on_remote_video=lambda frame: self._schedule_video(False, frame),
            on_local_video=lambda frame: self._schedule_video(True, frame),
            on_error=self._handle_media_error
        )
        self._start_thread = threading.Thread(
            target=self._start_media,
            daemon=True
        )
        self._start_thread.start()

    def _create_video_tile(self, column, title, placeholder, key):
        tile = ctk.CTkFrame(self, fg_color="#111C2E", corner_radius=12)
        tile.grid(
            row=1,
            column=column,
            sticky="nsew",
            padx=(16, 8) if column == 0 else (8, 16),
            pady=8
        )
        tile.grid_rowconfigure(1, weight=1)
        tile.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            tile,
            text=title,
            font=("Roboto", 13, "bold"),
            text_color="#B9C9DF"
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 4))
        label = ctk.CTkLabel(
            tile,
            text=placeholder,
            fg_color="#101B2C",
            corner_radius=8,
            text_color="#91A2BA"
        )
        label.grid(row=1, column=0, sticky="nsew", padx=10, pady=(4, 10))
        self._video_labels[key] = label

    def _start_media(self):
        error = None
        try:
            self.media.start()
        except Exception as exc:
            error = str(exc)
        try:
            self.after(0, self._finish_media_start, error)
        except TclError:
            if not error:
                self.media.stop()

    def _finish_media_start(self, error):
        if self._closing:
            self.media.stop()
            return
        if error:
            self.lobby._end_lobby_call(self.call_id)
            self.lobby.show_server_error(
                f"Không thể khởi động media cuộc gọi: {error}"
            )
            self.close_from_server("Không thể kết nối cuộc gọi.")
            return
        self._media_ready = True
        self.microphone_button.configure(state="normal")
        self.camera_button.configure(state="normal")
        self.status_label.configure(
            text="Đã kết nối. Mic và camera đang tắt."
        )

    def _toggle_microphone(self):
        if not self._media_ready:
            return
        enabled = not self._microphone_enabled
        try:
            self.media.set_microphone_enabled(enabled)
        except Exception as exc:
            self.lobby.show_server_error(f"Không thể bật micro: {exc}")
            return
        self._microphone_enabled = enabled
        self.microphone_button.configure(
            text="Tắt micro" if enabled else "Mic đang tắt",
            fg_color="#28694A" if enabled else "#1F6AA5"
        )
        self._update_status()

    def _toggle_camera(self):
        if not self._media_ready:
            return
        enabled = not self._camera_enabled
        try:
            self.media.set_camera_enabled(enabled)
        except Exception as exc:
            self.lobby.show_server_error(f"Không thể bật camera: {exc}")
            return
        self._camera_enabled = enabled
        self.camera_button.configure(
            text="Tắt camera" if enabled else "Camera đang tắt",
            fg_color="#28694A" if enabled else "#1F6AA5"
        )
        if not enabled:
            self._video_labels["#local_video"].configure(
                image=None,
                text="Camera đang tắt"
            )
            self._video_images.pop("#local_video", None)
        self._update_status()

    def _update_status(self):
        microphone = "mic bật" if self._microphone_enabled else "mic tắt"
        camera = "camera bật" if self._camera_enabled else "camera tắt"
        self.status_label.configure(text=f"{microphone} · {camera}")

    def _schedule_video(self, local, frame_data):
        if self._closing:
            return
        try:
            self.after(0, self._display_video, local, frame_data)
        except TclError:
            pass

    def _display_video(self, local, frame_data):
        if self._closing:
            return
        key = "#local_video" if local else "#peer_video"
        try:
            from PIL import Image

            image = Image.open(BytesIO(frame_data))
            image.thumbnail((360, 270))
            display_image = ctk.CTkImage(
                light_image=image,
                dark_image=image,
                size=image.size
            )
            self._video_images[key] = display_image
            self._video_labels[key].configure(
                image=display_image,
                text=""
            )
        except Exception as exc:
            self._handle_media_error(f"Không thể hiển thị video: {exc}")

    def _handle_media_error(self, message):
        try:
            self.after(0, self._show_media_error, message)
        except TclError:
            pass

    def _show_media_error(self, message):
        if not self._closing:
            self.status_label.configure(text=message)

    def _close(self):
        if self._closing:
            return
        self.lobby._end_lobby_call(self.call_id)
        self.close_from_server("Bạn đã kết thúc cuộc gọi.")

    def close_from_server(self, message):
        if self._closing:
            return
        self._closing = True
        self.media.stop()
        self.lobby._pending_lobby_call_id = None
        self.lobby.lobby_call_window = None
        if (
            not self.lobby._window_destroyed
            and _widget_exists(self.lobby)
        ):
            self.lobby.chat_status_label.configure(text=message)
        try:
            self.destroy()
        except TclError:
            pass


if __name__ == "__main__":
    app = LobbyWindow(username="Khoa")
    app.mainloop()
