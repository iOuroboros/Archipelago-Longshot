"""Private development IDs; reuse SoH item names/classifications, not its save IDs."""

import hashlib
import json
from pathlib import Path
from .core import BUILD, stable_id

GAME = "Hookshot (Integration Test)"
CHEST_HASH = "16757992849254467386"
CHEST_NAME = "KF Kokiri Sword Chest"
CHEST_ID = stable_id("chest:" + CHEST_HASH)
ITEMS = {
    "Deku Nuts (5)": {
        "id": 2_100_000_154,
        "actor": "Item_DekuNut",
        "amount": 5,
        "classification": "filler",
        "soh_id": 154,
    },
    "Deku Nuts (10)": {
        "id": 2_100_000_155,
        "actor": "Item_DekuNut",
        "amount": 10,
        "classification": "filler",
        "soh_id": 155,
    },
}
BY_ID = {v["id"]: dict(v, name=k) for k, v in ITEMS.items()}


def registry():
    rows = json.loads(Path(__file__).with_name("catalog.json").read_text())
    result = [
        dict(
            row,
            ap_location_id=stable_id(row["candidate_id"]),
            enabled_in_test=row["candidate_id"] == "chest:" + CHEST_HASH,
            runtime_verified=False,
        )
        for row in rows
    ]
    assert len({r["ap_location_id"] for r in result}) == len(result)
    assert sum(r["enabled_in_test"] for r in result) == 1
    return result


def slot_contract(goal="ganon"):
    if goal not in ("ganon", "ganon_and_medals"):
        raise ValueError("Unsupported goal")
    return {
        "schema": 1,
        "game": GAME,
        "build": BUILD,
        "goal": goal,
        "scope": "kokiri_chest_transport_test",
        "starting_age": "child",
        "locations": {str(CHEST_ID): CHEST_HASH},
        "items": {
            str(v["id"]): {"actor": v["actor"], "amount": v["amount"]}
            for v in ITEMS.values()
        },
        "native_ready": False,
        "required_capabilities": [
            "flags64",
            "ap_save_receipts_v1",
            "ap_reward_interception_v1",
        ],
    }


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
