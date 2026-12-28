"""Mock payments. Every change of state is decided here, never by speech or by a model.

held -> awaiting -> approved | denied | expired, and held -> denied when the vendor is rejected.
An approval belongs to one exact set of details: its hash. Change a detail and it is void.
"""
import hashlib
import json
import time

from . import config, db, hub

FINAL = {"approved", "denied", "expired"}


class Refused(Exception):
    pass


def fingerprint(action: dict) -> str:
    details = {key: action[key] for key in ("vendor_id", "vendor", "country", "owners", "matches", "amount")}
    return hashlib.sha256(json.dumps(details, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _start(action: dict, vendor: dict) -> dict:
    """State, hash and deadline for these details, following the vendor's review."""
    review = vendor.get("review")
    state = "denied" if review == "rejected" else "held" if vendor["matches"] and review != "accepted" else "awaiting"
    return {"state": state, "hash": fingerprint(action), "approved_hash": None,
            "expires": time.time() + config.APPROVAL_SECONDS if state == "awaiting" else None}


def propose(vendor: dict, amount: int) -> int:
    action = {"vendor_id": vendor["id"], "vendor": vendor["company"], "country": vendor["country"],
              "owners": vendor["owners"], "matches": vendor["matches"], "amount": amount}
    return db.save_message("approve", action | {"state": "proposed"} | _start(action, vendor))


def current(action_id: int) -> dict | None:
    """The action as it is now: a passed deadline counts even if nobody has noticed it yet."""
    action = db.message(action_id)
    if action and action["gate"] != "approve":
        return None
    if action and action["state"] in ("awaiting", "approved") and action["hash"] != fingerprint(action):
        action |= {"state": "held", "approved_hash": None}
        db.add_to_message(action_id, state="held", approved_hash=None)
    if action and action["state"] == "awaiting" and time.time() >= action["expires"]:
        action["state"] = "expired"
        db.add_to_message(action_id, state="expired")
    return action


async def change(action_id: int, **details):
    """New details void whatever was decided before and start again."""
    action = current(action_id)
    vendor = action and db.message(action["vendor_id"])
    if not vendor:
        raise Refused("gone")
    action |= details
    await hub.update(action_id, **details, **_start(action, vendor))


async def decide(action_id: int, approve: bool, seen_hash: str):
    """A tap on a paired phone. `seen_hash` proves which details the resident was looking at."""
    action = current(action_id)
    if not action:
        raise Refused("gone")
    if action["state"] == "expired":
        await hub.update(action_id, state="expired")
        raise Refused("expired")
    if approve and action["state"] != "awaiting" or action["state"] in FINAL:
        raise Refused("not_waiting")
    if seen_hash != action["hash"]:
        raise Refused("changed")
    await hub.update(action_id, state="approved" if approve else "denied",
                     approved_hash=action["hash"] if approve else None)


async def review(vendor_id: int, accept: bool):
    """The resident looked at a possible match. Payments held for this vendor move on."""
    vendor = db.message(vendor_id)
    if not vendor or vendor["gate"] != "vendor" or not vendor["matches"] or vendor.get("review"):
        raise Refused("not_waiting")
    await hub.update(vendor_id, review="accepted" if accept else "rejected")
    vendor = db.message(vendor_id)
    for action in db.messages():
        if action["gate"] == "approve" and action["vendor_id"] == vendor_id and action["state"] == "held":
            await hub.update(action["id"], **_start(action, vendor))
