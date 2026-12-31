"""Draw.io target adapter for dbterd.

This module converts parsed dbt artifacts into a draw.io (diagrams.net)
XML document styled as an editorial ER diagram, laid out by the shared ERD layout engine.
"""

from typing import ClassVar
from xml.etree import ElementTree as ET

from dbterd.core.adapters.target import BaseTargetAdapter
from dbterd.core.layout.engine import ErdLayout
from dbterd.core.layout.ids import edge_ids
from dbterd.core.layout.metrics import LayoutMetrics
from dbterd.core.layout.palette import INK, MUTED, WHITE, header_color, tag_color
from dbterd.core.layout.table_box import TableBox
from dbterd.core.models import Ref, Table
from dbterd.core.registry.decorators import register_target


METRICS = LayoutMetrics()
CANVAS = "#f5f5f5"
SANS = "fontFamily=Geist;fontSource=https%3A%2F%2Ffonts.googleapis.com%2Fcss%3Ffamily%3DGeist;"
MONO = "fontFamily=Geist Mono;"
MONO_SOURCE = "fontSource=https%3A%2F%2Ffonts.googleapis.com%2Fcss%3Ffamily%3DGeist%2BMono;"
TEXT = "text;whiteSpace=nowrap;spacing=0;"
TABLE_STYLE = (
    f"swimlane;rounded=1;arcSize=12;absoluteArcSize=1;html=0;whiteSpace=nowrap;{SANS}fontSize=14;"
    f"fontColor={INK};fontStyle=1;align=left;verticalAlign=bottom;spacingLeft={METRICS.padding};spacingBottom=4;"
    f"startSize={METRICS.header_height};strokeColor={{stroke}};strokeWidth=1;fillColor={{header}};swimlaneFillColor={WHITE};"
    "swimlaneLine=1;collapsible=0;"
)
TAG_STYLE = f"{TEXT}{MONO}{MONO_SOURCE}fontSize=8;fontColor={{tag}};align=left;"
NAME_STYLE = f"{TEXT}{MONO}fontSize=10;fontColor={INK};align=left;spacingLeft={METRICS.padding};"
TYPE_STYLE = f"{TEXT}{MONO}fontSize=10;fontColor={MUTED};align=right;spacingRight={METRICS.padding};"
EDGE_STYLE = (
    f"edgeStyle=orthogonalEdgeStyle;rounded=1;arcSize=16;html=0;strokeColor={MUTED};strokeWidth=1;"
    "endArrow=none;startArrow=none;orthogonalLoop=1;jettySize=auto;exitX=1;exitY=0.5;entryX=0;entryY=0.5;"
    f"{MONO}fontSize=8;fontColor={MUTED};"
    f"labelBackgroundColor={CANVAS};spacing=3;"
)
CARD_STYLE = f"{TEXT}{MONO}fontSize=10;fontColor={MUTED};fontStyle=1;align=center;fillColor={CANVAS};"


@register_target("drawio", description="Draw.io (diagrams.net) XML format")
class DrawioAdapter(BaseTargetAdapter):
    """Draw.io format target adapter.

    Generates an uncompressed draw.io XML file: open it at https://app.diagrams.net
    or with the draw.io desktop / VS Code extension.
    """

    file_extension = ".drawio"
    default_filename = "output.drawio"
    layout = ErdLayout(METRICS)

    RELATIONSHIP_SYMBOLS: ClassVar[dict[str, str]] = {
        "0n": "N:0..N",
        "1n": "N:1",
        "01": "1:0..N",
        "11": "1:1",
        "nn": "N:N",
    }
    DEFAULT_SYMBOL = "1:N"  # n1, as parent:child

    def build_erd(self, tables: list[Table], relationships: list[Ref], **kwargs) -> str:
        """Build draw.io XML content."""
        layout = self.layout.get_layout(tables, relationships)
        foreign_keys = self.layout.get_foreign_keys(relationships)

        mxfile = ET.Element("mxfile", host="dbterd")
        diagram = ET.SubElement(mxfile, "diagram", id="dbterd", name="ERD")
        model = ET.SubElement(diagram, "mxGraphModel", grid="1", gridSize="4", page="0", background=CANVAS)
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")

        for edge_id, relationship in zip(edge_ids(relationships), relationships, strict=True):
            root.extend(self.relationship_cells(relationship, edge_id, layout))
        for table in tables:
            root.extend(self.table_cells(table, layout[table.name], foreign_keys.get(table.name, set())))

        ET.indent(mxfile)
        return ET.tostring(mxfile, encoding="unicode") + "\n"

    def format_table(self, table: Table, **kwargs) -> str:
        """Format a single table as draw.io cells (required by base class)."""
        box = self.layout.get_layout([table], [])[table.name]
        return self.to_xml(self.table_cells(table, box, kwargs.get("foreign_keys", set())))

    def format_relationship(self, relationship: Ref, **kwargs) -> str:
        """Format a single relationship as draw.io cells (required by base class)."""
        edge_id = edge_ids([relationship])[0]
        return self.to_xml(self.relationship_cells(relationship, edge_id, kwargs.get("layout", {})))

    @staticmethod
    def to_xml(cells: list[ET.Element]) -> str:
        """Serialize cells back to back."""
        return "".join(ET.tostring(cell, encoding="unicode") for cell in cells)

    @staticmethod
    def vertex(cell_id: str, value: str, style: str, parent: str, box: tuple[float, float, float, float]) -> ET.Element:
        """Build a vertex mxCell with its (x, y, width, height) geometry."""
        cell = ET.Element("mxCell", id=cell_id, value=value, style=style, vertex="1", parent=parent)
        x, y, width, height = (str(v) for v in box)
        ET.SubElement(cell, "mxGeometry", x=x, y=y, width=width, height=height, attrib={"as": "geometry"})
        return cell

    def table_cells(self, table: Table, box: TableBox, foreign_keys: set[str]) -> list[ET.Element]:
        """Build the container, tag, and row cells of a table; its subject-area colour tints header, border and tag."""
        table_id, width, color = box.id, box.width, box.color
        table_style = TABLE_STYLE.format(stroke=color or INK, header=header_color(color))
        cells = [
            self.vertex(table_id, table.name, table_style, "1", (box.x, box.y, width, box.height)),
            self.vertex(
                f"{table_id}-tag",
                table.resource_type.upper(),
                TAG_STYLE.format(tag=tag_color(color)),
                table_id,
                (METRICS.padding, METRICS.tag_top, width - 2 * METRICS.padding, 12),
            ),
        ]
        for idc, col in enumerate(table.columns or []):
            row_y = self.layout.row_top(idc)
            cell_id = box.columns[col.name]
            row = (0, row_y, width, METRICS.row_height)
            cells.append(self.vertex(cell_id, self.layout.row_name(col, foreign_keys), NAME_STYLE, table_id, row))
            cells.append(self.vertex(f"{cell_id}-t", self.layout.type_label(col), TYPE_STYLE, table_id, row))
        return cells

    def relationship_cells(self, relationship: Ref, edge_id: str, layout: dict[str, TableBox]) -> list[ET.Element]:
        """Build an orthogonal edge from the parent's PK row to the child's FK row, labelled at both ends."""
        parent, child = layout.get(relationship.table_map[0]), layout.get(relationship.table_map[1])
        if not parent or not child:
            return []

        parent_column, child_column = relationship.column_map[0][0], relationship.column_map[1][0]
        label = relationship.relationship_label or ""
        label_offset = None
        side = self.layout.side(parent, child)
        if side == "loop":
            style, offsets = f"{EDGE_STYLE}entryX=1;", ("6", "6")
            channel = parent.gutter_x + METRICS.card_room / 2
            label_offset = len(label) * METRICS.label_char_width / 2 + 8
        elif side == "left":
            style, offsets, channel = f"{EDGE_STYLE}exitX=0;entryX=1;", ("-30", "6"), None
        else:
            style, offsets = EDGE_STYLE, ("6", "-30")
            channel = parent.channels.get(parent_column)
        edge = ET.Element(
            "mxCell",
            id=edge_id,
            value=label,
            style=style,
            edge="1",
            parent="1",
            source=parent.columns.get(parent_column, parent.id),
            target=child.columns.get(child_column, child.id),
        )
        geometry = ET.SubElement(edge, "mxGeometry", relative="1", attrib={"as": "geometry"})
        if label_offset is not None:
            ET.SubElement(geometry, "mxPoint", x=str(label_offset), y="0", attrib={"as": "offset"})
        route = self.layout.get_route(parent, child, parent_column, child_column, channel)
        if route:
            points = ET.SubElement(geometry, "Array", attrib={"as": "points"})
            for x, y in route:
                ET.SubElement(points, "mxPoint", x=str(x), y=str(y))

        cells = [edge]
        ends = (("src", "-1", offsets[0]), ("dst", "1", offsets[1]))
        for (end, x, offset_x), cardinality in zip(
            ends, self.get_rel_symbol(relationship.type).split(":"), strict=True
        ):
            card = ET.Element(
                "mxCell",
                id=f"{edge_id}-{end}",
                value=cardinality,
                style=CARD_STYLE,
                vertex="1",
                connectable="0",
                parent=edge_id,
            )
            geometry = ET.SubElement(
                card, "mxGeometry", x=x, width="24", height="12", relative="1", attrib={"as": "geometry"}
            )
            ET.SubElement(geometry, "mxPoint", x=offset_x, y="-6", attrib={"as": "offset"})
            cells.append(card)
        return cells
