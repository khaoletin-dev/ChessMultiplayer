import unittest

from join_ticket import create_join_ticket, verify_join_ticket
from room_seats import (
    create_room_seats,
    first_open_room_seat,
    remove_room_uid,
    room_member_count,
    room_seat_for_uid
)


class JoinTicketTests(unittest.TestCase):
    def setUp(self):
        self.claims = {
            "room": "room-1",
            "mode": "2vs2",
            "seat": 2,
            "username": "player",
            "uid": "firebase-uid"
        }

    def test_ticket_is_bound_to_room_identity_and_seat(self):
        ticket = create_join_ticket(
            "shared-secret",
            **self.claims,
            now=100
        )

        self.assertTrue(verify_join_ticket(
            "shared-secret",
            ticket,
            **self.claims,
            now=101
        ))
        self.assertFalse(verify_join_ticket(
            "shared-secret",
            ticket,
            **{**self.claims, "seat": 1},
            now=101
        ))
        self.assertFalse(verify_join_ticket(
            "different-secret",
            ticket,
            **self.claims,
            now=101
        ))

    def test_ticket_expiry_and_missing_secret_are_rejected(self):
        ticket = create_join_ticket(
            "shared-secret",
            **self.claims,
            now=100
        )

        self.assertFalse(verify_join_ticket(
            "shared-secret",
            ticket,
            **self.claims,
            now=400
        ))
        with self.assertRaises(ValueError):
            create_join_ticket("", **self.claims, now=100)


class StableRoomSeatTests(unittest.TestCase):
    def test_removed_member_does_not_shift_remaining_seats(self):
        seats = create_room_seats("host", 4)
        seats[1] = "player-1"
        seats[2] = "player-2"

        self.assertTrue(remove_room_uid(seats, "player-1"))
        self.assertEqual(seats, ["host", None, "player-2", None])
        self.assertEqual(room_seat_for_uid(seats, "player-2"), 2)
        self.assertEqual(first_open_room_seat(seats), 1)
        self.assertEqual(room_member_count(seats), 2)


if __name__ == "__main__":
    unittest.main()
