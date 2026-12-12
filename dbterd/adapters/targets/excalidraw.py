"""Excalidraw target adapter for dbterd.

This module converts parsed dbt artifacts into an Excalidraw scene (.excalidraw JSON),
laid out by the same engine as the draw.io target.
"""

import json
from typing import Any

from dbterd.adapters.targets.drawio import (
    CARD_ROOM,
    ID_PREFIX,
    INK,
    MUTED,
    NEUTRAL_HEADER,
    PADDING,
    SHADE,
    TINT,
    DrawioAdapter,
)
from dbterd.core.models import Ref, Table
from dbterd.core.registry.decorators import register_target


EXCALIFONT = 5
COMIC_SHANNS = 8
ARTIST = 1
CHAR_RATIO = 0.6
LINE_HEIGHT = 1.25
HEADER_HEIGHT = 40
ROW_FONT_SIZE = 10
BACKGROUND = "#ffffff"
ARROWHEADS = {"1": "crowfoot_one", "N": "crowfoot_many", "0..N": "crowfoot_many"}
Element = dict[str, Any]
Point = tuple[float, float]


@register_target("excalidraw", description="Excalidraw scene (.excalidraw JSON)")
class ExcalidrawAdapter(DrawioAdapter):
    """Excalidraw format target adapter.

    Reuses the draw.io layout (subject-area colours, layered bands, routed channels) and draws it
    as Excalidraw shapes: each table is a group of a card, a header and text rows, and each
    relationship an elbow arrow bound to both cards with crow's-foot ends. Open the file at
    https://excalidraw.com, in the Excalidraw VS Code extension, or in Obsidian Excalidraw.
    """

    file_extension = ".excalidraw"
    default_filename = "output.excalidraw"

    def build_erd(self, tables: list[Table], relationships: list[Ref], **kwargs) -> str:
        """Build the Excalidraw scene."""
        layout = self.get_layout(tables, relationships)
        foreign_keys = self.get_foreign_keys(relationships)

        elements: list[Element] = []
        for edge_id, relationship in zip(self.get_edge_ids(relationships), relationships):
            elements.extend(self.relationship_elements(relationship, edge_id, layout))
        for table in tables:
            elements.extend(self.table_elements(table, layout[table.name], foreign_keys.get(table.name, set())))
        self.bind(elements)

        scene = {
            "type": "excalidraw",
            "version": 2,
            "source": "https://github.com/datnguye/dbterd",
            "elements": elements,
            "appState": {"viewBackgroundColor": BACKGROUND, "gridSize": 20},
            "files": {},
        }
        return json.dumps(scene, indent=2, ensure_ascii=False) + "\n"

    def format_table(self, table: Table, **kwargs) -> str:
        """Format a single table as Excalidraw elements (required by base class)."""
        box = self.get_layout([table], [])[table.name]
        return json.dumps(self.table_elements(table, box, kwargs.get("foreign_keys", set())))

    def format_relationship(self, relationship: Ref, **kwargs) -> str:
        """Format a single relationship as Excalidraw elements (required by base class)."""
        edge_id = self.get_edge_ids([relationship])[0]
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
            "seed": int(element_id[len(ID_PREFIX) :][:8], 16) if element_id.startswith(ID_PREFIX) else 1,
            "version": 1,
            "versionNonce": 0,
            "isDeleted": False,
            "boundElements": [],
            "updated": 1,
            "link": None,
            "locked": False,
            **props,
        }

    def text(self, element_id: str, value: str, origin: Point, size: int, family: int, **props) -> Element:
        """Build a free-standing text element, sized from its characters (Excalidraw does not re-measure on load)."""
        box = (origin[0], origin[1], len(value) * size * CHAR_RATIO, size * LINE_HEIGHT)
        return self.element(
            "text",
            element_id,
            box,
            text=value,
            originalText=value,
            fontSize=size,
            fontFamily=family,
            autoResize=True,
            lineHeight=LINE_HEIGHT,
            **{"textAlign": "left", "verticalAlign": "top", "containerId": None, **props},
        )

    def table_elements(self, table: Table, box: dict, foreign_keys: set[str]) -> list[Element]:
        """Build a table's card, header and text rows, grouped so the table moves as one."""
        x, y, width, height, color = box["x"], box["y"], box["width"], box["height"], box["color"]
        stroke = color or INK
        group = {"groupIds": [f"{box['id']}-g"]}
        header = self.mix(color, "#ffffff", TINT) if color else NEUTRAL_HEADER
        tag_color = self.mix(color, "#000000", SHADE) if color else MUTED
        elements = [
            self.element(
                "rectangle", box["id"], (x, y, width, height), strokeColor=stroke, backgroundColor=BACKGROUND, **group
            ),
            self.element(
                "rectangle",
                f"{box['id']}-h",
                (x, y, width, HEADER_HEIGHT),
                strokeColor=stroke,
                backgroundColor=header,
                **group,
            ),
            self.text(
                f"{box['id']}-tag",
                table.resource_type.upper(),
                (x + PADDING, y + 8),
                8,
                COMIC_SHANNS,
                strokeColor=tag_color,
                **group,
            ),
            self.text(f"{box['id']}-name", table.name, (x + PADDING, y + 20), 14, EXCALIFONT, **group),
        ]
        for col in table.columns or []:
            row_y = box["rows"][col.name] - ROW_FONT_SIZE * LINE_HEIGHT / 2
            marker = "# " if col.is_primary_key else "→ " if col.name in foreign_keys else ""
            row_id = box["columns"][col.name]
            elements.append(
                self.text(row_id, f"{marker}{col.name}", (x + PADDING, row_y), ROW_FONT_SIZE, COMIC_SHANNS, **group)
            )
            type_label = self.type_label(col)
            if type_label:
                type_x = x + width - PADDING - len(type_label) * ROW_FONT_SIZE * CHAR_RATIO
                elements.append(
                    self.text(
                        f"{row_id}-t",
                        type_label,
                        (type_x, row_y),
                        10,
                        COMIC_SHANNS,
                        strokeColor=MUTED,
                        textAlign="right",
                        **group,
                    )
                )
        return elements

    def get_points(self, parent: dict, child: dict, parent_column: str, child_column: str) -> list[Point]:
        """Return the absolute points of an orthogonal edge from the parent row to the child row.

        Left to right it leaves the parent's right side and follows the routed channel when the layout has one;
        a child to the left is entered from its right side; overlapping columns (self references) loop right.
        """
        source_y = parent["rows"].get(parent_column, parent["y"] + parent["height"] / 2)
        target_y = child["rows"].get(child_column, child["y"] + child["height"] / 2)
        parent_right, child_right = parent["x"] + parent["width"], child["x"] + child["width"]
        if child["x"] >= parent_right:
            start, end = (parent_right, source_y), (child["x"], target_y)
            route = self.get_route(parent, child, parent_column, child_column, parent["channels"].get(parent_column))
            middle = (parent_right + child["x"]) / 2
        elif child_right <= parent["x"]:
            start, end, route = (parent["x"], source_y), (child_right, target_y), []
            middle = (parent["x"] + child_right) / 2
        else:
            start, end, route = (parent_right, source_y), (child_right, target_y), []
            middle = max(parent_right, child_right) + CARD_ROOM / 2
        points = [start, *(route or [(middle, source_y), (middle, target_y)]), end]
        return [point for index, point in enumerate(points) if index == 0 or point != points[index - 1]]

    @staticmethod
    def binding(box: dict, point: Point) -> dict:
        """Bind an arrow end to a card at a fixed point, as ratios of the card size (Excalidraw 0.18 shape;
        newer versions migrate it on load)."""
        ratio = ((point[0] - box["x"]) / box["width"], (point[1] - box["y"]) / box["height"])
        return {"elementId": box["id"], "focus": 0, "gap": 0, "fixedPoint": [round(r, 4) for r in ratio]}

    def relationship_elements(self, relationship: Ref, edge_id: str, layout: dict[str, dict]) -> list[Element]:
        """Build an elbow arrow from the parent's key row to the child's row, with crow's-foot ends and a label."""
        parent, child = layout.get(relationship.table_map[0]), layout.get(relationship.table_map[1])
        if not parent or not child:
            return []
        points = self.get_points(parent, child, relationship.column_map[0][0], relationship.column_map[1][0])
        (x0, y0), xs, ys = points[0], [p[0] for p in points], [p[1] for p in points]
        parent_end, child_end = self.get_rel_symbol(relationship.type).split(":")
        arrow = self.element(
            "arrow",
            edge_id,
            (x0, y0, max(xs) - min(xs), max(ys) - min(ys)),
            strokeColor=MUTED,
            points=[[px - x0, py - y0] for px, py in points],
            lastCommittedPoint=None,
            startBinding=self.binding(parent, points[0]),
            endBinding=self.binding(child, points[-1]),
            startArrowhead=ARROWHEADS.get(parent_end, "crowfoot_many"),
            endArrowhead=ARROWHEADS.get(child_end, "crowfoot_many"),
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
            10,
            COMIC_SHANNS,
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
            for end in ("startBinding", "endBinding"):
                target = by_id.get((arrow.get(end) or {}).get("elementId"))
                if target is not None and {"id": arrow["id"], "type": "arrow"} not in target["boundElements"]:
                    target["boundElements"].append({"id": arrow["id"], "type": "arrow"})
