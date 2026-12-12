"""Where the layout put one table, and the lanes its relationships use."""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TableBox:
    """A placed table: its card, the height of each column row, and the routing lanes of its edges.

    Attributes:
        id: Stable id of the card
        x, y, width, height: The card, in diagram units
        columns: Stable id of each column row, by column name
        rows: Centre height of each column row, by column name
        gutter_x: Left edge of the gutter right of the card's column, where its edges turn
        column: Index of the layered column the card sits in, within its band
        color: Subject-area colour, None outside any area
        channels: Vertical lane x of each parent row that starts a left-to-right edge
        corridors: Horizontal lane y of each parent row whose edges skip columns
        inlets: Vertical bus x per (parent row, child column) that column-skipping edges drop through
        offset: How far the card moved after its edges were routed; edges keep their routed lanes only
            between cards that moved together (see `ErdLayout.get_route`)

    """

    id: str
    x: float
    y: float
    width: float
    height: float
    columns: dict[str, str]
    rows: dict[str, float]
    gutter_x: float
    column: int
    color: Optional[str] = None
    channels: dict[str, float] = field(default_factory=dict)
    corridors: dict[str, float] = field(default_factory=dict)
    inlets: dict[tuple[str, int], float] = field(default_factory=dict)
    offset: tuple[float, float] = (0.0, 0.0)

    def shift(self, dx: float, dy: float) -> None:
        """Move the card by (dx, dy), with its row anchors, gutter and lanes."""
        self.x += dx
        self.y += dy
        self.gutter_x += dx
        self.rows = {name: y + dy for name, y in self.rows.items()}
        self.channels = {name: x + dx for name, x in self.channels.items()}
        self.corridors = {name: y + dy for name, y in self.corridors.items()}
        self.inlets = {key: x + dx for key, x in self.inlets.items()}
        self.offset = (self.offset[0] + dx, self.offset[1] + dy)
