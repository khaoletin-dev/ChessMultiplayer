def create_room_seats(host_uid, capacity):
    return [host_uid] + [None] * (capacity - 1)


def room_member_count(seats):
    return sum(uid is not None for uid in seats)


def room_seat_for_uid(seats, uid):
    try:
        return seats.index(uid)
    except ValueError:
        return None


def first_open_room_seat(seats):
    return next(
        (seat for seat, uid in enumerate(seats) if uid is None),
        None
    )


def remove_room_uid(seats, uid):
    seat = room_seat_for_uid(seats, uid)
    if seat is None:
        return False
    seats[seat] = None
    return True
