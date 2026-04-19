"""A small Gerber (RS-274X) parser.

Features:
- Parses format statement (%FS), units (%MO), and aperture definitions (%ADD).
- Parses D-code operations in G01/G02/G03 interpolation modes.
- Converts coordinate words according to the active FS setting.
- Produces a structured list of drawing operations (move/draw/flash/arc).

This parser aims to be practical and easy to extend, not a full spec implementation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any
import re


@dataclass
class FormatSpec:
    zero_omission: str = "L"  # L=leading, T=trailing
    notation: str = "A"  # A=absolute, I=incremental
    x_int: int = 2
    x_dec: int = 5
    y_int: int = 2
    y_dec: int = 5

    def parse_coord(self, axis: str, raw: str) -> float:
        if axis not in {"X", "Y", "I", "J"}:
            raise ValueError(f"Unsupported axis: {axis}")

        if axis in {"X", "I"}:
            int_digits, dec_digits = self.x_int, self.x_dec
        else:
            int_digits, dec_digits = self.y_int, self.y_dec

        sign = -1 if raw.startswith("-") else 1
        s = raw[1:] if raw and raw[0] in "+-" else raw

        total = int_digits + dec_digits
        if len(s) < total:
            if self.zero_omission == "L":
                s = s.rjust(total, "0")
            else:
                s = s.ljust(total, "0")
        elif len(s) > total:
            # Some files emit extra precision; keep rightmost decimal partition.
            s = s[-total:]

        i = int(s[:int_digits]) if int_digits > 0 else 0
        d = int(s[int_digits:]) if dec_digits > 0 else 0
        return sign * (i + d / (10 ** dec_digits))


@dataclass
class Aperture:
    code: int
    shape: str
    modifiers: List[float] = field(default_factory=list)


@dataclass
class ParserState:
    fs: FormatSpec = field(default_factory=FormatSpec)
    units: str = "IN"
    apertures: Dict[int, Aperture] = field(default_factory=dict)
    current_aperture: Optional[int] = None
    interpolation: str = "G01"  # linear / clockwise arc / ccw arc
    quadrant_mode: str = "G74"  # single-quadrant default
    x: float = 0.0
    y: float = 0.0


class GerberParser:
    FS_RE = re.compile(r"^FS([LT])([AI])X(\d)(\d)Y(\d)(\d)$")
    MO_RE = re.compile(r"^MO(IN|MM)$")
    ADD_RE = re.compile(r"^ADD(\d+)([A-Z_\$\.]+),?(.+)?$")

    def __init__(self) -> None:
        self.state = ParserState()
        self.operations: List[Dict[str, Any]] = []

    def parse(self, text: str) -> Dict[str, Any]:
        tokens = self._tokenize(text)
        for token in tokens:
            if token.startswith("%") and token.endswith("%"):
                self._handle_extended(token[1:-1])
            else:
                self._handle_command(token)

        return {
            "units": self.state.units,
            "format": {
                "zero_omission": self.state.fs.zero_omission,
                "notation": self.state.fs.notation,
                "x": [self.state.fs.x_int, self.state.fs.x_dec],
                "y": [self.state.fs.y_int, self.state.fs.y_dec],
            },
            "apertures": {
                code: {
                    "shape": ap.shape,
                    "modifiers": ap.modifiers,
                }
                for code, ap in self.state.apertures.items()
            },
            "operations": self.operations,
        }

    def _tokenize(self, text: str) -> List[str]:
        cleaned = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("G04"):
                # comment line
                continue
            cleaned.append(line)

        stream = "".join(cleaned)
        tokens: List[str] = []
        i = 0
        n = len(stream)
        while i < n:
            if stream[i] == "%":
                end = stream.find("*%", i)
                if end == -1:
                    raise ValueError("Unclosed extended command (%...%)")
                tokens.append(stream[i : end + 2])
                i = end + 2
                continue

            end = stream.find("*", i)
            if end == -1:
                # Ignore trailing incomplete command without '*'.
                break
            token = stream[i:end]
            if token:
                tokens.append(token)
            i = end + 1

        return tokens

    def _handle_extended(self, ext: str) -> None:
        ext = ext.rstrip("*")
        if m := self.FS_RE.match(ext):
            self.state.fs = FormatSpec(
                zero_omission=m.group(1),
                notation=m.group(2),
                x_int=int(m.group(3)),
                x_dec=int(m.group(4)),
                y_int=int(m.group(5)),
                y_dec=int(m.group(6)),
            )
            return

        if m := self.MO_RE.match(ext):
            self.state.units = m.group(1)
            return

        if m := self.ADD_RE.match(ext):
            code = int(m.group(1))
            shape = m.group(2)
            modifiers_raw = m.group(3)
            modifiers = []
            if modifiers_raw:
                for seg in modifiers_raw.split("X"):
                    seg = seg.strip()
                    if seg:
                        modifiers.append(float(seg))
            self.state.apertures[code] = Aperture(code, shape, modifiers)
            return

        # Ignore unsupported extended commands for now.

    def _handle_command(self, cmd: str) -> None:
        if cmd in {"M02", "M00"}:
            return
        if cmd in {"G01", "G02", "G03"}:
            self.state.interpolation = cmd
            return
        if cmd in {"G74", "G75"}:
            self.state.quadrant_mode = cmd
            return
        if cmd.startswith("D") and cmd[1:].isdigit():
            dcode = int(cmd[1:])
            if dcode >= 10:
                self.state.current_aperture = dcode
                return

        self._handle_coord_op(cmd)

    def _handle_coord_op(self, cmd: str) -> None:
        fields = dict(re.findall(r"([XYIJDG])(\-?\d+)", cmd))
        d_match = re.search(r"D(\d+)", cmd)
        dcode = int(d_match.group(1)) if d_match else None

        new_x = self.state.x
        new_y = self.state.y

        if "X" in fields:
            new_x = self.state.fs.parse_coord("X", fields["X"])
        if "Y" in fields:
            new_y = self.state.fs.parse_coord("Y", fields["Y"])

        if self.state.fs.notation == "I":
            new_x += self.state.x
            new_y += self.state.y

        if dcode == 2:
            op = {
                "type": "move",
                "from": (self.state.x, self.state.y),
                "to": (new_x, new_y),
            }
            self.operations.append(op)
            self.state.x, self.state.y = new_x, new_y
            return

        if dcode == 3:
            op = {
                "type": "flash",
                "at": (new_x, new_y),
                "aperture": self.state.current_aperture,
            }
            self.operations.append(op)
            self.state.x, self.state.y = new_x, new_y
            return

        if dcode == 1:
            if self.state.interpolation == "G01":
                op = {
                    "type": "draw",
                    "from": (self.state.x, self.state.y),
                    "to": (new_x, new_y),
                    "aperture": self.state.current_aperture,
                }
            else:
                i = self.state.fs.parse_coord("I", fields["I"]) if "I" in fields else 0.0
                j = self.state.fs.parse_coord("J", fields["J"]) if "J" in fields else 0.0
                center = (self.state.x + i, self.state.y + j)
                op = {
                    "type": "arc",
                    "from": (self.state.x, self.state.y),
                    "to": (new_x, new_y),
                    "center_offset": (i, j),
                    "center": center,
                    "direction": "CW" if self.state.interpolation == "G02" else "CCW",
                    "quadrant_mode": self.state.quadrant_mode,
                    "aperture": self.state.current_aperture,
                }
            self.operations.append(op)
            self.state.x, self.state.y = new_x, new_y
            return

        # If no D code, keep moving parser state for coordinate mode shifts.
        self.state.x, self.state.y = new_x, new_y


def parse_gerber(text: str) -> Dict[str, Any]:
    return GerberParser().parse(text)


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    p = argparse.ArgumentParser(description="Parse Gerber RS-274X file.")
    p.add_argument("input", type=Path, help="Path to Gerber file")
    args = p.parse_args()

    data = parse_gerber(args.input.read_text(encoding="utf-8", errors="ignore"))
    print(json.dumps(data, indent=2, ensure_ascii=False))
