"""Carries alerts to the resident's phones and their taps back to waiting conversations."""
import asyncio
import time
from collections import defaultdict

from . import db

ACK_SECONDS = 2.0

phones: set = set()  # connected resident sockets, each with an async send_json
_acks: dict[int, asyncio.Event] = {}
_watchers: dict[int, list[asyncio.Queue]] = defaultdict(list)


def view(item: dict, waiting: bool | None = None) -> dict:
    """An item as the phone sees it. `waiting` means that a visitor can still hear an answer."""
    return item | {"waiting": being_watched(item["id"]) if waiting is None else waiting}


async def push(message: dict):
    message |= {"now": time.time()}  # the phone's own clock may be wrong
    for phone in list(phones):
        try:
            await phone.send_json(message)
        except Exception:  # a dead socket; its own handler removes it
            phones.discard(phone)


async def deliver(message_id: int) -> bool:
    """True only if a phone confirmed that it is showing this message."""
    if not phones:
        return False
    event = _acks[message_id] = asyncio.Event()
    try:
        async with asyncio.timeout(ACK_SECONDS):
            await push({"type": "item", "item": view(db.message(message_id), True)})
            await event.wait()
        return True
    except TimeoutError:
        await show(message_id)  # take the answer buttons away again
        return False
    finally:
        _acks.pop(message_id, None)


def acknowledged(message_id: int):
    if event := _acks.get(message_id):
        event.set()


async def show(message_id: int):
    if item := db.message(message_id):
        await push({"type": "item", "item": view(item)})


async def update(message_id: int, **more):
    """Change a stored message, show it on the phones and wake whoever is waiting for it."""
    db.add_to_message(message_id, **more)
    item = db.message(message_id)
    for queue in _watchers.get(message_id, []):
        queue.put_nowait(item)
    await show(message_id)


def being_watched(message_id: int) -> bool:
    return bool(_watchers.get(message_id))


def watch(message_id: int) -> asyncio.Queue:
    queue = asyncio.Queue()
    _watchers[message_id].append(queue)
    return queue


async def unwatch(message_id: int, queue: asyncio.Queue):
    if queue in _watchers.get(message_id, []):
        _watchers[message_id].remove(queue)
    if not _watchers.get(message_id):
        _watchers.pop(message_id, None)
        await show(message_id)
