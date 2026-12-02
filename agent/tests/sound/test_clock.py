import pytest

from buildberry.contracts.sound import MICROPHONE_BYTES
from buildberry.sound.clock import Piece, ServiceClock, SoundClock

SILENCE = bytes(MICROPHONE_BYTES)


def test_time_is_counted_from_the_numbers() -> None:
    clock = SoundClock()
    clock.new_microphone(first=100)  # it was already open when the meeting began
    placed = [clock.place(number, SILENCE) for number in (100, 101, 101, 100, 105, 106)]
    assert [piece and piece.at for piece in placed] == [0, 20, None, None, 100, 120]
    assert (clock.reached, clock.next) == (140, 107)


def test_another_microphone_goes_on_from_there() -> None:
    clock = SoundClock(reached=60_000)
    clock.place(0, SILENCE)
    clock.new_microphone()
    assert clock.next == 0
    piece = clock.place(0, SILENCE)
    assert piece and piece.at == 60_020


def test_a_piece_of_another_size_is_refused() -> None:
    with pytest.raises(ValueError, match="10 bytes"):
        Piece(0, bytes(10))


def test_a_services_times_become_the_meetings() -> None:
    clock = ServiceClock()
    with pytest.raises(ValueError, match="no sound"):
        clock.span(0, 1)
    # It's sent 0 to 1000 ms, then 1000 ms are lost, then 2000 to 3000 ms.
    for at in (*range(0, 1000, 20), *range(2000, 3000, 20)):
        clock.sent(Piece(at, SILENCE))
    assert clock.span(100, 900) == (100, 900)
    assert clock.span(500, 1000) == (500, 1000)  # ends before what was lost
    assert clock.span(1000, 1500) == (2000, 2500)  # begins after it
    assert clock.span(900, 1100) == (900, 2100)  # said across it
    assert clock.span(1900, 9999) == (2900, 3000)

    clock.connected()  # the service counts from 0 again
    clock.sent(Piece(5000, SILENCE))
    assert clock.span(0, 20) == (5000, 5020)
