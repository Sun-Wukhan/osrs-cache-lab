"""Decoders for configuration definitions.

The config archive stores one small binary record per game entity:
an item, a non-player character, and so on. Each record is a stream
of fields introduced by a one byte opcode, finished by an opcode of
zero. There is no schema header and no field count; the opcode alone
says what operand follows and how long it is. Strings are stored as
raw bytes closed by a zero byte.

This design means a decoder is a switch statement, and an honest one
has to decide what to do with opcodes it does not know. Guessing an
operand length would corrupt every field after it, so the decoders
here take the conservative path: on meeting an unrecognised opcode
they stop, keep everything decoded so far, and report the offending
opcode and its byte position in the result under the keys
``_unknown_opcode`` and ``_unknown_position``, with ``_complete``
set to False. Records that end cleanly get ``_complete`` True.

Only the opcodes listed in the tables below are interpreted. That is
a deliberate, documented subset: every interpreted opcode is also
implemented by the matching encoder in this module, and the test
suite proves each one by round trip. Anything outside the subset
takes the clean stop path instead of a guessed meaning.
"""

from __future__ import annotations

from typing import Optional

ENCODING = "latin-1"
HIDDEN_ACTION = "null"


class _Cursor:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def u8(self) -> int:
        value = self.data[self.pos]
        self.pos += 1
        return value

    def u16(self) -> int:
        value = int.from_bytes(self.data[self.pos:self.pos + 2], "big")
        self.pos += 2
        return value

    def i16(self) -> int:
        value = int.from_bytes(self.data[self.pos:self.pos + 2], "big",
                               signed=True)
        self.pos += 2
        return value

    def u32(self) -> int:
        value = int.from_bytes(self.data[self.pos:self.pos + 4], "big")
        self.pos += 4
        return value

    def string(self) -> str:
        end = self.data.index(0, self.pos)
        value = self.data[self.pos:end].decode(ENCODING)
        self.pos = end + 1
        return value


class _Writer:
    def __init__(self):
        self.out = bytearray()

    def u8(self, value: int) -> None:
        self.out.append(value & 0xFF)

    def u16(self, value: int) -> None:
        self.out += (value & 0xFFFF).to_bytes(2, "big")

    def i16(self, value: int) -> None:
        self.out += value.to_bytes(2, "big", signed=True)

    def u32(self, value: int) -> None:
        self.out += (value & 0xFFFFFFFF).to_bytes(4, "big")

    def string(self, value: str) -> None:
        self.out += value.encode(ENCODING)
        self.out.append(0)

    def bytes(self) -> bytes:
        return bytes(self.out)


def _action(value: str) -> Optional[str]:
    return None if value == HIDDEN_ACTION else value


# ---------------------------------------------------------------- items

def decode_item(data: bytes) -> dict:
    """Decode one item definition record.

    Interpreted opcodes: 1 model id, 2 name, 4 zoom, 5 and 6 model
    rotations, 7 and 8 model offsets (signed), 11 stackable flag,
    12 value, 16 members flag, 30 to 34 ground actions, 35 to 39
    inventory actions, 65 tradeable flag. Action strings equal to
    "null" mean the slot is hidden and decode to None.
    """
    cursor = _Cursor(data)
    result: dict = {
        "name": None,
        "ground_actions": [None] * 5,
        "inventory_actions": [None] * 5,
        "stackable": False,
        "members": False,
        "tradeable": False,
        "_complete": False,
    }
    while True:
        position = cursor.pos
        opcode = cursor.u8()
        if opcode == 0:
            result["_complete"] = True
            return result
        if opcode == 1:
            result["model_id"] = cursor.u16()
        elif opcode == 2:
            result["name"] = cursor.string()
        elif opcode == 4:
            result["zoom"] = cursor.u16()
        elif opcode == 5:
            result["rotation_x"] = cursor.u16()
        elif opcode == 6:
            result["rotation_y"] = cursor.u16()
        elif opcode == 7:
            result["x_offset"] = cursor.i16()
        elif opcode == 8:
            result["y_offset"] = cursor.i16()
        elif opcode == 11:
            result["stackable"] = True
        elif opcode == 12:
            result["value"] = cursor.u32()
        elif opcode == 16:
            result["members"] = True
        elif 30 <= opcode <= 34:
            result["ground_actions"][opcode - 30] = _action(cursor.string())
        elif 35 <= opcode <= 39:
            result["inventory_actions"][opcode - 35] = \
                _action(cursor.string())
        elif opcode == 65:
            result["tradeable"] = True
        else:
            result["_unknown_opcode"] = opcode
            result["_unknown_position"] = position
            return result


def encode_item(defn: dict) -> bytes:
    """Encode an item definition using only interpreted opcodes."""
    writer = _Writer()
    if defn.get("model_id") is not None:
        writer.u8(1)
        writer.u16(defn["model_id"])
    if defn.get("name") is not None:
        writer.u8(2)
        writer.string(defn["name"])
    if defn.get("zoom") is not None:
        writer.u8(4)
        writer.u16(defn["zoom"])
    if defn.get("rotation_x") is not None:
        writer.u8(5)
        writer.u16(defn["rotation_x"])
    if defn.get("rotation_y") is not None:
        writer.u8(6)
        writer.u16(defn["rotation_y"])
    if defn.get("x_offset") is not None:
        writer.u8(7)
        writer.i16(defn["x_offset"])
    if defn.get("y_offset") is not None:
        writer.u8(8)
        writer.i16(defn["y_offset"])
    if defn.get("stackable"):
        writer.u8(11)
    if defn.get("value") is not None:
        writer.u8(12)
        writer.u32(defn["value"])
    if defn.get("members"):
        writer.u8(16)
    for slot, action in enumerate(defn.get("ground_actions") or []):
        if action is not None:
            writer.u8(30 + slot)
            writer.string(action)
    for slot, action in enumerate(defn.get("inventory_actions") or []):
        if action is not None:
            writer.u8(35 + slot)
            writer.string(action)
    if defn.get("tradeable"):
        writer.u8(65)
    writer.u8(0)
    return writer.bytes()


# ------------------------------------------------------------------ npcs

def decode_npc(data: bytes) -> dict:
    """Decode one NPC definition record.

    Interpreted opcodes: 1 model id list (count byte then that many
    two byte ids), 2 name, 12 size in tiles, 13 stand animation,
    14 walk animation, 17 movement animation set (walk, rotate back,
    rotate right, rotate left), 30 to 34 interaction options, with
    "null" meaning a hidden option.
    """
    cursor = _Cursor(data)
    result: dict = {
        "name": None,
        "options": [None] * 5,
        "_complete": False,
    }
    while True:
        position = cursor.pos
        opcode = cursor.u8()
        if opcode == 0:
            result["_complete"] = True
            return result
        if opcode == 1:
            count = cursor.u8()
            result["models"] = [cursor.u16() for _ in range(count)]
        elif opcode == 2:
            result["name"] = cursor.string()
        elif opcode == 12:
            result["size"] = cursor.u8()
        elif opcode == 13:
            result["stand_animation"] = cursor.u16()
        elif opcode == 14:
            result["walk_animation"] = cursor.u16()
        elif opcode == 17:
            result["movement_animations"] = [cursor.u16() for _ in range(4)]
        elif 30 <= opcode <= 34:
            result["options"][opcode - 30] = _action(cursor.string())
        else:
            result["_unknown_opcode"] = opcode
            result["_unknown_position"] = position
            return result


def encode_npc(defn: dict) -> bytes:
    """Encode an NPC definition using only interpreted opcodes."""
    writer = _Writer()
    if defn.get("models") is not None:
        writer.u8(1)
        writer.u8(len(defn["models"]))
        for model in defn["models"]:
            writer.u16(model)
    if defn.get("name") is not None:
        writer.u8(2)
        writer.string(defn["name"])
    if defn.get("size") is not None:
        writer.u8(12)
        writer.u8(defn["size"])
    if defn.get("stand_animation") is not None:
        writer.u8(13)
        writer.u16(defn["stand_animation"])
    if defn.get("walk_animation") is not None:
        writer.u8(14)
        writer.u16(defn["walk_animation"])
    if defn.get("movement_animations") is not None:
        writer.u8(17)
        for value in defn["movement_animations"]:
            writer.u16(value)
    for slot, option in enumerate(defn.get("options") or []):
        if option is not None:
            writer.u8(30 + slot)
            writer.string(option)
    writer.u8(0)
    return writer.bytes()
