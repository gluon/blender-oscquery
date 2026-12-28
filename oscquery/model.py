# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: GPL-3.0-or-later
"""What a Blender property is over OSCQuery: its type, range, address and value."""

from __future__ import annotations

import re

import bpy

UNBOUNDED = 1e6             # past this, a soft range is no range: the panel gives one instead
DEFAULT_RANGE = (-10.0, 10.0)
COLORS = ("COLOR", "COLOR_GAMMA")


class Unsupported(ValueError):
    pass


class Property:
    """One property of a data-block, or one component of a vector (index >= 0)."""

    def __init__(self, block, path: str, index: int = -1):
        self.block, self.path, self.index = block, path, index
        match = re.search(r'\["((?:[^"\\]|\\.)*)"\]$', path)
        if match:                                               # a custom property: obj["speed"]
            owner_path, self.name = path[:match.start()], bpy.utils.unescape_identifier(match.group(1))
            self.key = path[match.start():]
        else:
            owner_path, _, self.name = path.rpartition(".")
            self.key = self.name
        self.custom = bool(match)
        self.owner = block.path_resolve(owner_path) if owner_path else block
        if self.custom:
            self._read_custom()
        else:
            self._read_rna()
        if index >= self.size or (index >= 0 and not self.array):
            raise Unsupported(f"{path} has no component {index}")

    def _read_rna(self) -> None:
        rna = self.owner.bl_rna.properties.get(self.name)
        if rna is None:
            raise Unsupported(f"{self.name} is not a property of {self.owner!r}")
        self.label, self.readonly = rna.name or self.name, rna.is_readonly
        self.kind, self.unit = rna.type, rna.unit if rna.type == "FLOAT" else "NONE"
        self.array = getattr(rna, "is_array", False)
        self.size = rna.array_length if self.array else 1
        self.color = self.array and rna.subtype in COLORS and self.size in (3, 4)
        self.soft = (rna.soft_min, rna.soft_max) if self.kind in ("INT", "FLOAT") else None
        self.names = ()
        if self.kind == "ENUM":
            if rna.is_enum_flag:
                raise Unsupported(f"{self.label}: a choice of several values is not published")
            self.names = tuple(item.identifier for item in rna.enum_items) or (getattr(self.owner, self.name),)
        elif self.kind not in ("BOOLEAN", "INT", "FLOAT", "STRING"):
            raise Unsupported(f"{self.label}: {self.kind.lower()} properties are not published")

    def _read_custom(self) -> None:
        value = self.owner[self.name]
        self.label, self.readonly, self.unit, self.names = self.name, False, "NONE", ()
        self.array = hasattr(value, "to_list")
        items = value.to_list() if self.array else [value]
        self.size, first = len(items), items[0]
        kinds = {bool: "BOOLEAN", int: "INT", float: "FLOAT", str: "STRING"}
        if type(first) not in kinds:
            raise Unsupported(f"{self.name}: {type(first).__name__} is not published")
        self.kind, self.color, self.soft = kinds[type(first)], False, None
        if self.kind in ("INT", "FLOAT"):
            ui = self.owner.id_properties_ui(self.name).as_dict()
            self.soft = (ui.get("soft_min", 0), ui.get("soft_max", 1))
            self.color = ui.get("subtype") in COLORS and self.size in (3, 4)

    @property
    def whole(self) -> bool:
        return self.array and self.index < 0

    @property
    def range(self) -> tuple:
        low, high = self.soft
        if abs(low) >= UNBOUNDED or abs(high) >= UNBOUNDED:
            return DEFAULT_RANGE
        return low, high

    def get(self):
        value = self.owner[self.name] if self.custom else getattr(self.owner, self.name)
        if self.index >= 0:
            return value[self.index]
        return tuple(value) if self.array else value

    def set(self, values: tuple) -> None:
        cast = {"BOOLEAN": bool, "INT": int, "FLOAT": float}.get(self.kind, str)
        values = [cast(v) for v in values]
        if self.index >= 0:
            (self.owner[self.name] if self.custom else getattr(self.owner, self.name))[self.index] = values[0]
        elif self.custom:
            self.owner[self.name] = values if self.array else values[0]
        else:
            setattr(self.owner, self.name, values if self.array else values[0])
        if self.custom:
            self.block.update_tag()                             # RNA properties tag themselves

    def keyframe(self) -> None:
        self.block.keyframe_insert(self.path, index=self.index)

    def add_to(self, server, address: str, low: float, high: float) -> None:
        """Declare the property on the server, with the value it has now."""
        text = f"{self.block.name} / {self.label}"
        if self.index >= 0 and self.size in (2, 3, 4):
            text += " " + ("RGBA" if self.color else "WXYZ" if "quaternion" in self.name else "XYZW")[self.index]
        if self.unit == "ROTATION":
            text += " (radians)"
        options = {"readonly": self.readonly, "description": text}
        value = self.get()
        if self.whole and (self.kind not in ("INT", "FLOAT") or self.size > 4):
            raise Unsupported(f"{self.label}: expose its components one by one")
        if self.kind == "BOOLEAN":
            server.add_bool(address, value, **options)
        elif self.kind == "STRING":
            server.add_string(address, value, **options)
        elif self.kind == "ENUM":
            server.add_menu(address, self.names, value, **options)
        elif self.color and self.whole:
            (server.add_rgb if self.size == 3 else server.add_rgba)(address, value, **options)
        elif self.kind == "INT":
            server.add_int(address, value, int(low), int(high), **options)
        else:
            server.add_float(address, value, low, high, **options)


def segment(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.\-]+", "_", text).strip("_") or "_"


def address_of(block, path: str, index: int = -1) -> str:
    """/object/Cube/location/0, from the type and name of the data-block and the path."""
    parts = [type(block).bl_rna.identifier.lower(), block.name]
    for quoted, plain in re.findall(r'\["((?:[^"\\]|\\.)*)"\]|([^.\[\]"]+)', path):
        parts.append(quoted or plain)
    if index >= 0:
        parts.append(str(index))
    return "/" + "/".join(segment(p) for p in parts)
