import asyncio

import pytest

from buildberry.bus import Bus, Subscription
from buildberry.contracts.events import AgentChanged, HandDown, Heard, Line


def heard(number: int) -> Heard:
    line = Line(id=f"line-{number}", speaker=None, text="Haan", start=0, end=1, settled=True)
    return Heard(at=number, line=line)


async def read(messages: Subscription[Heard]) -> list[int | None]:
    return [message.at async for message in messages]


async def test_everyone_gets_the_kinds_they_asked_for_in_order() -> None:
    bus = Bus()
    lines, both = bus.subscribe(Heard), bus.subscribe(Heard, AgentChanged)
    bus.publish(heard(1))
    bus.publish(AgentChanged(at=2, state="thinking"))
    bus.publish(HandDown(at=3, hand="hand-1", because="ignored"))
    bus.publish(heard(4))
    bus.close()
    assert [message.at async for message in lines] == [1, 4]
    assert [message.at async for message in both] == [1, 2, 4]


async def test_a_slow_reader_holds_nobody_up_and_loses_nothing() -> None:
    bus = Bus()
    with bus.subscribe(Heard) as slow, bus.subscribe(Heard) as quick:
        for number in range(3000):
            bus.publish(heard(number))
        bus.close()
        assert len(await read(quick)) == 3000
        assert len(await read(slow)) == 3000


async def test_a_reader_wakes_up_for_a_message() -> None:
    bus = Bus()
    with bus.subscribe(Heard) as messages:
        waiting = asyncio.create_task(anext(messages))
        await asyncio.sleep(0)
        assert not waiting.done()
        bus.publish(heard(7))
        assert (await waiting).at == 7


async def test_leaving_ends_the_subscription() -> None:
    bus = Bus()
    with bus.subscribe(Heard) as messages:
        bus.publish(heard(1))
    bus.publish(heard(2))
    assert await read(messages) == [1]


async def test_a_part_can_publish_while_it_reads() -> None:
    bus = Bus()
    states = bus.subscribe(AgentChanged)

    async def part() -> None:
        with bus.subscribe(Heard) as messages:
            async for message in messages:
                bus.publish(AgentChanged(at=message.at, state="thinking"))

    async with asyncio.TaskGroup() as group:
        running = group.create_task(part())
        await asyncio.sleep(0)
        bus.publish(heard(5))
        assert (await anext(states)).at == 5
        running.cancel()


async def test_after_closing() -> None:
    bus = Bus()
    bus.close()
    assert await read(bus.subscribe(Heard)) == []
    with pytest.raises(RuntimeError):
        bus.publish(heard(1))
    with pytest.raises(ValueError):
        Bus().subscribe()
