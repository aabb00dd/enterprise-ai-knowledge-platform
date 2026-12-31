"""Recover cells from a clearly ruled grid and OCR word positions."""

from bisect import bisect_right
from collections import defaultdict
from itertools import groupby

_DARK = bytes(1 if value < 125 else 0 for value in range(256))


def _centres(positions):
    groups = groupby(enumerate(positions), key=lambda pair: pair[1] - pair[0])
    for _, group in groups:
        line = [position for _, position in group]
        if len(line) <= 16:
            yield (line[0] + line[-1]) // 2


def _rulings(samples: bytes, width: int, height: int) -> tuple[list[int], list[int]]:
    ink = samples.translate(_DARK)
    rows = list(
        _centres(y for y in range(height) if ink[y * width : (y + 1) * width].count(1) >= width * 0.25)
    )
    if not 3 <= len(rows) <= 61 or rows[-1] - rows[0] < 24:
        return [], []
    band = ink[rows[0] * width : rows[-1] * width]
    columns = list(
        _centres(x for x in range(width) if band[x::width].count(1) >= (rows[-1] - rows[0]) * 0.76)
    )
    if not 3 <= len(columns) <= 25:
        return [], []
    left, right = columns[0], columns[-1]
    rows = [y for y in rows if ink[y * width + left : y * width + right].count(1) >= (right - left) * 0.77]
    if len(rows) < 3 or any(
        right - left < 12 for axis in (rows, columns) for left, right in zip(axis, axis[1:])
    ):
        return [], []
    return rows, columns


def prepare_grid(samples: bytes, width: int, height: int):
    rows, columns = _rulings(samples, width, height)
    if not rows:
        return None, (rows, columns)
    ink = bytearray(samples)
    left, right = max(0, columns[0] - 3), min(width, columns[-1] + 4)
    top, bottom = max(0, rows[0] - 3), min(height, rows[-1] + 4)
    for y in rows:
        for line in range(max(0, y - 3), min(height, y + 4)):
            ink[line * width + left : line * width + right] = b"\xff" * (right - left)
    for x in columns:
        for column in range(max(0, x - 3), min(width, x + 4)):
            ink[top * width + column : bottom * width + column : width] = b"\xff" * (bottom - top)
    return bytes(ink), (rows, columns)


def ocr_layout(tsv: str, grid: tuple[list[int], list[int]]) -> str:
    """Use page OCR once and fall back to ordinary text on uncertain grids."""
    lines = defaultdict(list)
    for record in tsv.splitlines()[1:]:
        parts = record.split("\t", 11)
        if len(parts) != 12 or parts[0] != "5" or not parts[11].strip():
            continue
        x, y, w, h = map(int, parts[6:10])
        lines[tuple(parts[1:5])].append((x, y, w, h, parts[11].strip()))
    rows, columns = grid
    if not rows:
        return "\n".join(" ".join(word[4] for word in line) for line in lines.values())
    cells = defaultdict(list)
    outside = []
    for line in lines.values():
        plain = []
        for x, y, w, h, text in line:
            row = bisect_right(rows, y + h // 2) - 1
            column = bisect_right(columns, x + w // 2) - 1
            if 0 <= row < len(rows) - 1 and 0 <= column < len(columns) - 1:
                cells[row, column].append((y, x, text.replace("|", "¦")))
            else:
                plain.append(text)
        if plain:
            outside.append((line[0][1], " ".join(plain)))
    table_rows = []
    for row in range(len(rows) - 1):
        values = [
            " ".join(
                word for _, _, word in sorted(cells[row, col], key=lambda item: (item[0] // 10, item[1]))
            )
            for col in range(len(columns) - 1)
        ]
        if any(values):
            table_rows.append(values)
    if (
        len(table_rows) < 2
        or not all(table_rows[0])
        or sum(bool(value) for row in table_rows[1:] for value in row) < 2
    ):
        return "\n".join(" ".join(word[4] for word in line) for line in lines.values())
    table_rows.insert(1, ["---"] * (len(columns) - 1))
    table = "\n".join("| " + " | ".join(values) + " |" for values in table_rows)
    return "\n".join(text for _, text in sorted([*outside, (rows[0], table)]))
