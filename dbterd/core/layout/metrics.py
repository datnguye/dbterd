"""Card and spacing sizes the layout works with."""

from dataclasses import dataclass


@dataclass(frozen=True)
class LayoutMetrics:
    """Sizes of a table card and the space around it, in diagram units.

    The defaults fit a 14px title and 10px monospace rows. A target whose fonts run wider or
    taller passes its own, and the layout spaces everything to match.
    """

    padding: int = 16
    header_height: int = 40
    tag_top: int = 8
    title_char_width: float = 9
    row_char_width: float = 6.5
    label_char_width: float = 5
    row_top: int = 49
    row_pitch: int = 20
    row_height: int = 14
    row_bottom: int = 11
    min_width: int = 200
    gap: int = 120
    card_room: int = 48
    channel_step: int = 12

    @property
    def stack_gap(self) -> int:
        """Vertical space between cards stacked in one column."""
        return self.gap // 2
