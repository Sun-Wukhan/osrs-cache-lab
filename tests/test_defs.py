import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cachelab import defs

ITEM = {
    "model_id": 4321, "name": "Round trip blade", "zoom": 1800,
    "rotation_x": 400, "rotation_y": 90, "x_offset": -12,
    "y_offset": 300, "stackable": True, "value": 987654,
    "members": True,
    "ground_actions": ["Take", None, "Steal", None, None],
    "inventory_actions": ["Wield", "Eat", None, None, "Examine"],
    "tradeable": True,
}

NPC = {
    "models": [11, 22, 33], "name": "Round trip imp", "size": 2,
    "stand_animation": 700, "walk_animation": 701,
    "movement_animations": [701, 702, 703, 704],
    "options": ["Talk-to", None, "Trade", None, None],
}


def test_item_round_trip():
    decoded = defs.decode_item(defs.encode_item(ITEM))
    assert decoded["_complete"] is True
    for key, value in ITEM.items():
        assert decoded[key] == value, key


def test_npc_round_trip():
    decoded = defs.decode_npc(defs.encode_npc(NPC))
    assert decoded["_complete"] is True
    for key, value in NPC.items():
        assert decoded[key] == value, key


def test_item_defaults_for_bare_record():
    decoded = defs.decode_item(bytes([0]))
    assert decoded["_complete"] is True
    assert decoded["name"] is None
    assert decoded["stackable"] is False
    assert decoded["ground_actions"] == [None] * 5


def test_unknown_opcode_stops_cleanly():
    # Opcode 2 (name) then opcode 200, which is not interpreted.
    data = bytes([2]) + b"Partial\x00" + bytes([200, 1, 2, 3])
    decoded = defs.decode_item(data)
    assert decoded["_complete"] is False
    assert decoded["_unknown_opcode"] == 200
    assert decoded["_unknown_position"] == 1 + len(b"Partial\x00")
    assert decoded["name"] == "Partial"


def test_unknown_opcode_stops_npc_cleanly():
    data = bytes([2]) + b"Imp\x00" + bytes([99])
    decoded = defs.decode_npc(data)
    assert decoded["_complete"] is False
    assert decoded["_unknown_opcode"] == 99
    assert decoded["name"] == "Imp"


def test_hidden_action_string_decodes_to_none():
    data = bytes([30]) + b"null\x00" + bytes([0])
    decoded = defs.decode_item(data)
    assert decoded["_complete"] is True
    assert decoded["ground_actions"][0] is None
