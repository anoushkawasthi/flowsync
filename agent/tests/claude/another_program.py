"""One call from a program of its own: `another_program.py <limit in USD> <answer|die>`.

It says "ready", waits for a line, and makes the call. Then it prints how many requests were sent.
"""

import asyncio
import os
import sys
from contextlib import suppress

from pydantic import BaseModel

from buildberry.claude import LimitReached, Prompt, client
from buildberry.claude.pretend import Reply, Server


class Word(BaseModel):
    word: str


async def main(limit: float, then: str) -> None:
    server = Server([Reply(pause=0.3)])
    if then == "die":
        server.on_asked = lambda: os._exit(9)
    async with server.claude(limit_building_usd=limit) as claude:
        claude._client()  # what takes long is done before the moment that counts
        print("ready", flush=True)
        sys.stdin.readline()
        with suppress(LimitReached):
            await claude.ask("judge", Prompt("test", 1, "Answer."), "data", reply=Word, check=lambda reply, _: reply)
    print(len(server.asked))


client.FIRST_WAIT = 0.0
asyncio.run(main(float(sys.argv[1]), sys.argv[2]))
