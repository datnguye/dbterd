"""Colours shared by the diagram targets: subject-area palette, ink, and tint/shade mixing."""

from typing import Optional


WHITE = "#ffffff"
BLACK = "#000000"
INK = "#2d3142"
MUTED = "#4f5d75"
NEUTRAL_HEADER = "#f4f4f6"
PALETTE = ("#1f6f7a", "#b3401c", "#3d4f99", "#5b6b1f", "#7a3e72", "#a05a00", "#2f6b4a", "#a33a4f")


def mix(color: str, base: str, amount: float) -> str:
    """Blend two #rrggbb colours: amount 0 gives base, 1 gives color (white base tints, black base shades)."""
    pairs = ((int(color[i : i + 2], 16), int(base[i : i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(b + (c - b) * amount):02x}" for c, b in pairs)


def header_color(color: Optional[str]) -> str:
    """A table header: its subject-area colour tinted, or neutral outside any area."""
    return mix(color, WHITE, 0.2) if color else NEUTRAL_HEADER


def tag_color(color: Optional[str]) -> str:
    """A table's resource-type tag: its subject-area colour shaded, or muted outside any area."""
    return mix(color, BLACK, 0.8) if color else MUTED
