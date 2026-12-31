"""Excalidraw target adapter for dbterd.

This module converts parsed dbt artifacts into an Excalidraw scene (.excalidraw JSON),
laid out by the same engine as the draw.io target.
"""

import json
from typing import Any, ClassVar

from dbterd.core.adapters.target import BaseTargetAdapter
from dbterd.core.layout.engine import ErdLayout
from dbterd.core.layout.ids import ID_PREFIX, edge_ids
from dbterd.core.layout.metrics import LayoutMetrics
from dbterd.core.layout.palette import INK, MUTED, WHITE, header_color, tag_color
from dbterd.core.layout.table_box import TableBox
from dbterd.core.models import Ref, Table
from dbterd.core.registry.decorators import register_target


EXCALIFONT = 5
COMIC_SHANNS = 8
ARTIST = 1
CHAR_RATIO = 0.6
LINE_HEIGHT = 1.25
ROW_FONT_SIZE = 10
TAG_FONT_SIZE = 8
NAME_FONT_SIZE = 14
NAME_TOP = 20
METRICS = LayoutMetrics()
Element = dict[str, Any]
Point = tuple[float, float]


@register_target("excalidraw", description="Excalidraw scene (.excalidraw JSON)")
class ExcalidrawAdapter(BaseTargetAdapter):
    """Excalidraw format target adapter.

    Draws the shared ERD layout (subject-area colours, layered bands, routed channels)
    as Excalidraw shapes: each table is a group of a card, a header and text rows, and each
    relationship an elbow arrow bound to both cards with crow's-foot ends. Open the file at
    https://excalidraw.com, in the Excalidraw VS Code extension, or in Obsidian Excalidraw.
    """

    file_extension = ".excalidraw"
    default_filename = "output.excalidraw"
    layout = ErdLayout(METRICS)

    RELATIONSHIP_SYMBOLS: ClassVar[dict[str, str]] = {
        "0n": "crowfoot_many:crowfoot_many",
        "1n": "crowfoot_many:crowfoot_one",
        "01": "crowfoot_one:crowfoot_many",
        "11": "crowfoot_one:crowfoot_one",
        "nn": "crowfoot_many:crowfoot_many",
    }
    DEFAULT_SYMBOL = "crowfoot_one:crowfoot_many"  # n1, as parent:child arrowheads

    def build_erd(self, tables: list[Table], relationships: list[Ref], **kwargs) -> str:
        """Build the Excalidraw scene."""
        layout = self.layout.get_layout(tables, relationships)
        foreign_keys = self.layout.get_foreign_keys(relationships)

        elements: list[Element] = []
        for edge_id, relationship in zip(edge_ids(relationships), relationships, strict=True):
            elements.extend(self.relationship_elements(relationship, edge_id, layout))
        for table in tables:
            elements.extend(self.table_elements(table, layout[table.name], foreign_keys.get(table.name, set())))
        self.bind(elements)

        scene = {
            "type": "excalidraw",
            "version": 2,
            "source": "https://github.com/datnguye/dbterd",
            "elements": elements,
            "appState": {"viewBackgroundColor": WHITE, "gridSize": 20},
            "files": {},
        }
        return json.dumps(scene, indent=2, ensure_ascii=False) + "\n"

    def format_table(self, table: Table, **kwargs) -> str:
        """Format a single table as Excalidraw elements (required by base class)."""
        box = self.layout.get_layout([table], [])[table.name]
        return json.dumps(self.table_elements(table, box, kwargs.get("foreign_keys", set())))

    def format_relationship(self, relationship: Ref, **kwargs) -> str:
        """Format a single relationship as Excalidraw elements (required by base class)."""
        edge_id = edge_ids([relationship])[0]
        return json.dumps(self.relationship_elements(relationship, edge_id, kwargs.get("layout", {})))

    def element(self, kind: str, element_id: str, box: tuple[float, float, float, float], **props) -> Element:
        """Build an element with every base field set, seeded from its id so output is stable run to run."""
        x, y, width, height = box
        return {
            "id": element_id,
            "type": kind,
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "angle": 0,
            "strokeColor": INK,
            "backgroundColor": "transparent",
            "fillStyle": "solid",
            "strokeWidth": 1,
            "strokeStyle": "solid",
            "roughness": ARTIST,
            "opacity": 100,
            "groupIds": [],
            "frameId": None,
            "index": None,
            "roundness": None,
            "seed": int(element_id.removeprefix(ID_PREFIX)[:8], 16),
            "version": 1,
            "versionNonce": 0,
            "isDeleted": False,
            "boundElements": [],
            "updated": 1,
            "link": None,
            "locked": False,
            **props,
        }

    @staticmethod
    def text_width(value: str, size: int = ROW_FONT_SIZE) -> float:
        """Estimate a text's width: Excalidraw does not re-measure free-standing text on load."""
        return len(value) * size * CHAR_RATIO

    def text(self, element_id: str, value: str, origin: Point, size: int = ROW_FONT_SIZE, **props) -> Element:
        """Build a free-standing text element."""
        box = (origin[0], origin[1], self.text_width(value, size), size * LINE_HEIGHT)
        return self.element(
            "text",
            element_id,
            box,
            text=value,
            originalText=value,
            fontSize=size,
            fontFamily=props.pop("fontFamily", COMIC_SHANNS),
            autoResize=True,
            lineHeight=LINE_HEIGHT,
            **({"textAlign": "left", "verticalAlign": "top", "containerId": None} | props),
        )

    def table_elements(self, table: Table, box: TableBox, foreign_keys: set[str]) -> list[Element]:
        """Build a table's card, header and text rows, grouped so the table moves as one."""
        x, y, width, height, color = box.x, box.y, box.width, box.height, box.color
        stroke = color or INK
        group = {"groupIds": [f"{box.id}-g"]}
        elements = [
            self.element(
                "rectangle", box.id, (x, y, width, height), strokeColor=stroke, backgroundColor=WHITE, **group
            ),
            self.element(
                "rectangle",
                f"{box.id}-h",
                (x, y, width, METRICS.header_height),
                strokeColor=stroke,
                backgroundColor=header_color(color),
                **group,
            ),
            self.text(
                f"{box.id}-tag",
                table.resource_type.upper(),
                (x + METRICS.padding, y + METRICS.tag_top),
                TAG_FONT_SIZE,
                strokeColor=tag_color(color),
                **group,
            ),
            self.text(
                f"{box.id}-name",
                table.name,
                (x + METRICS.padding, y + NAME_TOP),
                NAME_FONT_SIZE,
                fontFamily=EXCALIFONT,
                **group,
            ),
        ]
        for col in table.columns or []:
            row_y = box.rows[col.name] - ROW_FONT_SIZE * LINE_HEIGHT / 2
            row_id = box.columns[col.name]
            elements.append(
                self.text(
                    row_id,
                    self.layout.row_name(col, foreign_keys),
                    (x + METRICS.padding, row_y),
                    **group,
                )
            )
            type_label = self.layout.type_label(col)
            if type_label:
                type_x = x + width - METRICS.padding - self.text_width(type_label)
                elements.append(
                    self.text(
                        f"{row_id}-t",
                        type_label,
                        (type_x, row_y),
                        strokeColor=MUTED,
                        textAlign="right",
                        **group,
                    )
                )
        return elements

    def get_points(self, parent: TableBox, child: TableBox, parent_column: str, child_column: str) -> list[Point]:
        """Return the absolute points of an orthogonal edge from the parent row to the child row.

        Left to right it leaves the parent's right side and follows the routed channel when the layout has one;
        a child to the left is entered from its right side; overlapping columns (self references) loop right.
        """
        source_y = parent.rows.get(parent_column, parent.y + parent.height / 2)
        target_y = child.rows.get(child_column, child.y + child.height / 2)
        parent_right, child_right = parent.x + parent.width, child.x + child.width
        side = self.layout.side(parent, child)
        if side == "right":
            start, end, middle = (parent_right, source_y), (child.x, target_y), (parent_right + child.x) / 2
        elif side == "left":
            start, end, middle = (parent.x, source_y), (child_right, target_y), (parent.x + child_right) / 2
        else:
            start, end = (parent_right, source_y), (child_right, target_y)
            middle = max(parent_right, child_right) + METRICS.card_room / 2
        route = (
            self.layout.get_route(parent, child, parent_column, child_column, parent.channels.get(parent_column))
            if side == "right"
            else []
        )
        points = [start, *(route or [(middle, source_y), (middle, target_y)]), end]
        return [point for index, point in enumerate(points) if index == 0 or point != points[index - 1]]

    @staticmethod
    def binding(box: TableBox, point: Point) -> dict:
        """Bind an arrow end to a card at a fixed point, as ratios of the card size (Excalidraw 0.18 shape;
        newer versions migrate it on load)."""
        ratio = ((point[0] - box.x) / box.width, (point[1] - box.y) / box.height)
        return {"elementId": box.id, "focus": 0, "gap": 0, "fixedPoint": [round(r, 4) for r in ratio]}

    def relationship_elements(self, relationship: Ref, edge_id: str, layout: dict[str, TableBox]) -> list[Element]:
        """Build an elbow arrow from the parent's key row to the child's row, with crow's-foot ends and a label."""
        parent, child = layout.get(relationship.table_map[0]), layout.get(relationship.table_map[1])
        if not parent or not child:
            return []
        points = self.get_points(parent, child, relationship.column_map[0][0], relationship.column_map[1][0])
        (x0, y0), xs, ys = points[0], [p[0] for p in points], [p[1] for p in points]
        start_arrowhead, end_arrowhead = self.get_rel_symbol(relationship.type).split(":")
        arrow = self.element(
            "arrow",
            edge_id,
            (x0, y0, max(xs) - min(xs), max(ys) - min(ys)),
            strokeColor=MUTED,
            points=[[px - x0, py - y0] for px, py in points],
            lastCommittedPoint=None,
            startBinding=self.binding(parent, points[0]),
            endBinding=self.binding(child, points[-1]),
            startArrowhead=start_arrowhead,
            endArrowhead=end_arrowhead,
            elbowed=True,
            fixedSegments=None,
            startIsSpecial=None,
            endIsSpecial=None,
        )
        if not relationship.relationship_label:
            return [arrow]
        middle = points[len(points) // 2]
        label = self.text(
            f"{edge_id}-label",
            relationship.relationship_label,
            middle,
            strokeColor=MUTED,
            textAlign="center",
            verticalAlign="middle",
            containerId=edge_id,
        )
        arrow["boundElements"] = [{"id": label["id"], "type": "text"}]
        return [arrow, label]

    @staticmethod
    def bind(elements: list[Element]) -> None:
        """List each arrow on the cards it is bound to: Excalidraw expects both sides of a binding."""
        by_id = {element["id"]: element for element in elements}
        for arrow in (element for element in elements if element["type"] == "arrow"):
            bound = {"id": arrow["id"], "type": "arrow"}
            for end in ("startBinding", "endBinding"):
                target = by_id[arrow[end]["elementId"]]
                if bound not in target["boundElements"]:
                    target["boundElements"].append(bound)
