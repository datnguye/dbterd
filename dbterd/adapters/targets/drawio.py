"""Draw.io target adapter for dbterd.

This module converts parsed dbt artifacts into a draw.io (diagrams.net)
XML document styled as an editorial ER diagram.
"""

from bisect import bisect_left, bisect_right, insort
from collections import Counter, deque
from collections.abc import Iterable, Iterator
from graphlib import TopologicalSorter
import hashlib
import heapq
import math
from typing import ClassVar, Optional
from xml.etree import ElementTree as ET

from dbterd.core.adapters.target import BaseTargetAdapter
from dbterd.core.models import Column, Ref, Table
from dbterd.core.registry.decorators import register_target


INK = "#2d3142"
MUTED = "#4f5d75"
CANVAS = "#f5f5f5"
SANS = "fontFamily=Geist;fontSource=https%3A%2F%2Ffonts.googleapis.com%2Fcss%3Ffamily%3DGeist;"
MONO = "fontFamily=Geist Mono;"
MONO_SOURCE = "fontSource=https%3A%2F%2Ffonts.googleapis.com%2Fcss%3Ffamily%3DGeist%2BMono;"
TEXT = "text;whiteSpace=nowrap;spacing=0;"
UNKNOWN_TYPE = "unknown"
ID_PREFIX = "dbterd-"
ASPECT = 16 / 9

PADDING = 16
TITLE_CHAR_WIDTH = 9
ROW_CHAR_WIDTH = 6.5
LABEL_CHAR_WIDTH = 5
ROW_TOP = 49
ROW_PITCH = 20
ROW_HEIGHT = 14
ROW_BOTTOM = 11
MIN_WIDTH = 200
GAP = 120
STACK_GAP = GAP // 2
CARD_ROOM = 48
CHANNEL_STEP = 12
BARYCENTER_SWEEPS = 4
WRAP_SLACK = 3  # wrapping turns adjacent edges into detours, so only wrap columns far taller than a 16:9 band

NEUTRAL_HEADER = "#f4f4f6"
PALETTE = ("#1f6f7a", "#b3401c", "#3d4f99", "#5b6b1f", "#7a3e72", "#a05a00", "#2f6b4a", "#a33a4f")
TINT = 0.2
SHADE = 0.8
TABLE_STYLE = (
    f"swimlane;rounded=1;arcSize=12;absoluteArcSize=1;html=0;whiteSpace=nowrap;{SANS}fontSize=14;"
    f"fontColor={INK};fontStyle=1;align=left;verticalAlign=bottom;spacingLeft={PADDING};spacingBottom=4;"
    "startSize=40;strokeColor={stroke};strokeWidth=1;fillColor={header};swimlaneFillColor=#ffffff;"
    "swimlaneLine=1;collapsible=0;"
)
TAG_STYLE = f"{TEXT}{MONO}{MONO_SOURCE}fontSize=8;fontColor={{tag}};align=left;"
NAME_STYLE = f"{TEXT}{MONO}fontSize=10;fontColor={INK};align=left;spacingLeft={PADDING};"
TYPE_STYLE = f"{TEXT}{MONO}fontSize=10;fontColor={MUTED};align=right;spacingRight={PADDING};"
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
        layout = self.get_layout(tables, relationships)
        foreign_keys = self.get_foreign_keys(relationships)

        mxfile = ET.Element("mxfile", host="dbterd")
        diagram = ET.SubElement(mxfile, "diagram", id="dbterd", name="ERD")
        model = ET.SubElement(diagram, "mxGraphModel", grid="1", gridSize="4", page="0", background=CANVAS)
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")

        for edge_id, relationship in zip(self.get_edge_ids(relationships), relationships):
            root.extend(self.relationship_cells(relationship, edge_id, layout))
        for table in tables:
            root.extend(self.table_cells(table, layout[table.name], foreign_keys.get(table.name, set())))

        ET.indent(mxfile)
        return ET.tostring(mxfile, encoding="unicode") + "\n"

    def format_table(self, table: Table, **kwargs) -> str:
        """Format a single table as draw.io cells (required by base class)."""
        box = self.get_layout([table], [])[table.name]
        return self.to_xml(self.table_cells(table, box, kwargs.get("foreign_keys", set())))

    def format_relationship(self, relationship: Ref, **kwargs) -> str:
        """Format a single relationship as draw.io cells (required by base class)."""
        edge_id = self.get_edge_ids([relationship])[0]
        return self.to_xml(self.relationship_cells(relationship, edge_id, kwargs.get("layout", {})))

    @staticmethod
    def stable_id(*parts: str) -> str:
        """Derive an element id from names, so the same table keeps the same id from one run to the next."""
        digest = hashlib.blake2b("\x1f".join(parts).encode("utf-8"), digest_size=5).hexdigest()
        return f"{ID_PREFIX}{digest}"

    def get_edge_ids(self, relationships: list[Ref]) -> list[str]:
        """Return one stable id per relationship, suffixed when two relationships share tables and columns."""
        seen: Counter[str] = Counter()
        ids = []
        for ref in relationships:
            edge_id = self.stable_id("r", *ref.table_map, *ref.column_map[0], "|", *ref.column_map[1])
            seen[edge_id] += 1
            ids.append(edge_id if seen[edge_id] == 1 else f"{edge_id}-{seen[edge_id]}")
        return ids

    @staticmethod
    def to_xml(cells: list[ET.Element]) -> str:
        """Serialize cells back to back."""
        return "".join(ET.tostring(cell, encoding="unicode") for cell in cells)

    @staticmethod
    def get_foreign_keys(relationships: list[Ref]) -> dict[str, set[str]]:
        """Return the foreign key column names of each child table."""
        foreign_keys: dict[str, set[str]] = {}
        for relationship in relationships:
            foreign_keys.setdefault(relationship.table_map[1], set()).update(relationship.column_map[1])
        return foreign_keys

    @staticmethod
    def get_width(table: Table) -> int:
        """Estimate a table width that fits its title and widest row."""
        rows = [len(col.name) + len(DrawioAdapter.type_label(col)) + 8 for col in table.columns or []]
        title = int(len(table.name) * TITLE_CHAR_WIDTH)
        return 2 * PADDING + max(MIN_WIDTH - 2 * PADDING, title, int(max(rows, default=0) * ROW_CHAR_WIDTH))

    @staticmethod
    def type_label(column: Column) -> str:
        """Return the column type to print, blank when unknown (no catalog) rather than noise on every row."""
        return "" if column.data_type == UNKNOWN_TYPE else column.data_type

    @staticmethod
    def get_height(table: Table) -> int:
        """Return the table height: header, rows, and bottom padding."""
        return ROW_TOP + ROW_PITCH * len(table.columns or []) + ROW_BOTTOM

    @staticmethod
    def get_edges(tables: list[Table], relationships: list[Ref]) -> list[tuple[str, str]]:
        """Return the distinct (parent, child) pairs whose tables are both drawn, self-references excluded."""
        names = {table.name for table in tables}
        pairs = (tuple(ref.table_map) for ref in relationships)
        return list(dict.fromkeys(p for p in pairs if set(p) <= names and p[0] != p[1]))

    @staticmethod
    def get_neighbours(edges: list[tuple[str, str]]) -> dict[str, set[str]]:
        """Return each table's directly related tables, ignoring direction."""
        neighbours: dict[str, set[str]] = {}
        for parent, child in edges:
            neighbours.setdefault(parent, set()).add(child)
            neighbours.setdefault(child, set()).add(parent)
        return neighbours

    @staticmethod
    def get_parts(names: list[str], neighbours: dict[str, set[str]]) -> list[set[str]]:
        """Split names into connected parts, walking only edges between the given names; order follows names."""
        allowed, seen, parts = set(names), set(), []
        for name in names:
            if name in seen:
                continue
            part, stack = set(), [name]
            while stack:
                node = stack.pop()
                if node not in part:
                    part.add(node)
                    stack.extend((neighbours.get(node, set()) & allowed) - part)
            seen |= part
            parts.append(part)
        return parts

    def get_components(self, tables: list[Table], neighbours: dict[str, set[str]]) -> list[list[Table]]:
        """Group related tables into connected components; unrelated tables are left out."""
        part_of = {
            name: index
            for index, part in enumerate(self.get_parts([t.name for t in tables if t.name in neighbours], neighbours))
            for name in part
        }
        components: list[list[Table]] = [[] for _ in set(part_of.values())]
        for table in tables:
            if table.name in part_of:
                components[part_of[table.name]].append(table)
        return components

    def get_colors(self, components: list[list[Table]], edges: list[tuple[str, str]]) -> dict[str, str]:
        """Colour each subject area: connected tables, with shared hubs (e.g. a conformed `dim_date`) cut out.

        A root table (no parents, like a conformed dimension) with 2+ children is a hub if removing it
        leaves 2+ parts of 2+ tables each; hubs stay neutral and every part is split again until no hub is
        left. Facts and snowflake levels have parents, so a star keeps its colour around its fact, and
        chains (one child each) never split. Each round finds every hub of a group with one DFS, so the
        cost is O(n + e) per round rather than one walk per candidate.
        """
        neighbours = self.get_neighbours(edges)
        fanout = Counter(parent for parent, _ in edges)
        children = {child for _, child in edges}
        pending = deque({table.name for table in component} for component in components)
        groups: list[set[str]] = []
        while pending:
            group = pending.popleft()
            cuts = self.get_cut_sizes(sorted(group), neighbours)
            hubs = {
                name
                for name in group
                if fanout[name] >= 2 and name not in children and sum(size >= 2 for size in cuts[name]) >= 2
            }
            if hubs:
                pending.extendleft(reversed(self.get_parts(sorted(group - hubs), neighbours)))
            else:
                groups.append(group)
        return {name: PALETTE[index % len(PALETTE)] for index, group in enumerate(groups) for name in group}

    @staticmethod
    def get_cut_sizes(names: list[str], neighbours: dict[str, set[str]]) -> dict[str, list[int]]:
        """Return, for each table, the sizes of the parts left when it is removed: one DFS, O(n + e).

        Iterative Tarjan: a child subtree whose low link never climbs above its parent is cut off by
        removing that parent; whatever is not in those subtrees stays together as one more part.
        """
        allowed = set(names)
        disc: dict[str, int] = {}
        low: dict[str, int] = {}
        size: dict[str, int] = {}
        cuts: dict[str, list[int]] = {name: [] for name in names}
        for root in names:
            if root in disc:
                continue
            tree = [root]
            disc[root] = low[root] = len(disc)
            size[root] = 1
            stack: list[tuple[str, Optional[str], Iterator[str]]] = [
                (root, None, iter(sorted(neighbours[root] & allowed)))
            ]
            while stack:
                node, parent, pending = stack[-1]
                child = next(pending, None)
                if child is None:
                    stack.pop()
                    if parent is not None:
                        low[parent] = min(low[parent], low[node])
                        size[parent] += size[node]
                        if low[node] >= disc[parent]:
                            cuts[parent].append(size[node])
                elif child in disc:
                    if child != parent:
                        low[node] = min(low[node], disc[child])
                else:
                    disc[child] = low[child] = len(disc)
                    size[child] = 1
                    tree.append(child)
                    stack.append((child, node, iter(sorted(neighbours[child] & allowed))))
            for name in tree:
                rest = len(tree) - 1 - sum(cuts[name])
                if rest:
                    cuts[name].append(rest)
        return cuts

    @staticmethod
    def mix(color: str, base: str, amount: float) -> str:
        """Blend two #rrggbb colours: amount 0 gives base, 1 gives color (white base tints, black base shades)."""
        pairs = ((int(color[i : i + 2], 16), int(base[i : i + 2], 16)) for i in (1, 3, 5))
        return "#" + "".join(f"{round(b + (c - b) * amount):02x}" for c, b in pairs)

    @staticmethod
    def get_acyclic(edges: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """Drop the edges that close a cycle (depth-first back edges); those are drawn right to left."""
        children: dict[str, list[str]] = {}
        for parent, child in edges:
            children.setdefault(parent, []).append(child)

        state: dict[str, str] = {}
        back: set[tuple[str, str]] = set()
        for start in dict.fromkeys(name for edge in edges for name in edge):
            if start in state:
                continue
            state[start] = "open"
            stack = [(start, iter(children.get(start, [])))]
            while stack:
                node, pending = stack[-1]
                child = next(pending, None)
                if child is None:
                    state[node] = "done"
                    stack.pop()
                elif state.get(child) == "open":
                    back.add((node, child))
                elif child not in state:
                    state[child] = "open"
                    stack.append((child, iter(children.get(child, []))))
        return [edge for edge in edges if edge not in back]

    def get_ranks(self, edges: list[tuple[str, str]]) -> dict[str, int]:
        """Rank tables so each child sits right of all its parents, and each parent sits next to its nearest child.

        Cycles are broken first, then longest-path ranking in topological order, then every parent is
        pulled right, deepest first, to keep its edges short: a shared dimension lands beside its first
        fact instead of drifting left with its own parents.
        """
        ranks = {name: 0 for edge in edges for name in edge}
        children: dict[str, list[str]] = {}
        sorter = TopologicalSorter({name: set() for name in ranks})
        for parent, child in self.get_acyclic(edges):
            children.setdefault(parent, []).append(child)
            sorter.add(child, parent)

        order = list(sorter.static_order())
        for name in order:
            for child in children.get(name, []):
                ranks[child] = max(ranks[child], ranks[name] + 1)

        for parent in reversed(order):
            if parent in children:
                ranks[parent] = max(ranks[parent], min(ranks[child] for child in children[parent]) - 1)
        return ranks

    @staticmethod
    def order_columns(columns: list[list[Table]], neighbours: dict[str, set[str]]) -> list[list[Table]]:
        """Reduce edge crossings: reorder each column by the mean position of its neighbours (barycenter sweeps)."""
        columns = [list(column) for column in columns]
        sweeps = [range(1, len(columns)), range(len(columns) - 2, -1, -1)] * BARYCENTER_SWEEPS
        for sweep in sweeps:
            for idx in sweep:
                reference = columns[idx - 1] if sweep.step == 1 else columns[idx + 1]
                position = {table.name: pos for pos, table in enumerate(reference)}
                keyed = []
                for pos, table in enumerate(columns[idx]):
                    linked = [position[name] for name in neighbours[table.name] if name in position]
                    keyed.append((sum(linked) / len(linked) if linked else pos, pos, table))
                columns[idx] = [table for *_, table in sorted(keyed, key=lambda item: item[:2])]
        return columns

    def place(
        self, columns: list[list[Table]], top: float, gaps: list[float], center: bool = False
    ) -> tuple[dict[str, dict], float]:
        """Stack each column of tables top-down, columns left to right; return the layout and its bottom.

        gaps[i] is the gutter right of column i. With center, shorter columns are centred against
        the tallest one, so a hub sits among its spokes.
        """
        heights = [sum(self.get_height(table) + STACK_GAP for table in column) - STACK_GAP for column in columns]
        tallest = max(heights, default=0)
        layout: dict[str, dict] = {}
        x = 0
        for index, (column, height, gap) in enumerate(zip(columns, heights, gaps)):
            y = top + ((tallest - height) / 2 if center else 0)
            column_width = max((self.get_width(table) for table in column), default=0)
            for table in column:
                table_id = self.stable_id("t", table.name)
                layout[table.name] = {
                    "id": table_id,
                    "x": x,
                    "y": y,
                    "width": self.get_width(table),
                    "height": self.get_height(table),
                    "columns": {col.name: self.stable_id("c", table.name, col.name) for col in table.columns or []},
                    "rows": {
                        col.name: y + ROW_TOP + ROW_PITCH * idc + ROW_HEIGHT / 2
                        for idc, col in enumerate(table.columns or [])
                    },
                    "gutter_x": x + column_width,
                    "column": index,
                    "color": None,
                    "channels": {},
                    "corridors": {},
                    "inlets": {},
                }
                y += self.get_height(table) + STACK_GAP
            x += column_width + gap
        return layout, top + tallest

    def get_layout(self, tables: list[Table], relationships: list[Ref]) -> dict[str, dict]:
        """Lay out each connected group of tables as its own layered band, then grid the unrelated tables below.

        Inside a band, parents sit left of children (columns by rank) and column order is tuned to
        cut crossings. Bands are packed tallest first (see pack_bands) and the grid fills the same width:
        one canvas sized for 16:9 from the total area.
        """
        edges = self.get_edges(tables, relationships)
        ranks = self.get_ranks(edges)
        labels = [len(ref.relationship_label or "") for ref in relationships]
        gutter = max(GAP, int(max(labels, default=0) * LABEL_CHAR_WIDTH) + 2 * CARD_ROOM)

        neighbours = self.get_neighbours(edges)
        components = self.get_components(tables, neighbours)
        colors = self.get_colors(components, edges)
        component_of = {table.name: index for index, component in enumerate(components) for table in component}
        refs_of: list[list[Ref]] = [[] for _ in components]
        for ref in relationships:
            parent, child = ref.table_map
            if parent in component_of and component_of[parent] == component_of.get(child):
                refs_of[component_of[parent]].append(ref)

        bands = [
            self.build_band(component, refs, ranks, neighbours, gutter) for component, refs in zip(components, refs_of)
        ]

        placed = {name for band, *_ in bands for name in band}
        isolated = [table for table in tables if table.name not in placed]
        widths = [self.get_width(table) + GAP for table in isolated]
        grid_area = sum(width * (self.get_height(table) + STACK_GAP) for width, table in zip(widths, isolated))
        area = grid_area + sum((width + GAP) * (height + GAP) for _, width, height, _ in bands)
        canvas_width = math.sqrt(area * ASPECT)

        shelf_width = max([canvas_width] + [width for _, width, _, _ in bands])
        layout: dict[str, dict] = {}
        bottom = 0.0
        for (band, _, height, band_top), (x, y) in zip(*self.pack_bands(bands, shelf_width)):
            self.shift(band, x, y - band_top)
            for name, box in band.items():
                box["color"] = colors.get(name)
            layout |= band
            bottom = max(bottom, y + height + GAP)
        return layout | self.place_grid(isolated, bottom, shelf_width)

    @staticmethod
    def pack_bands(
        bands: list[tuple[dict[str, dict], float, float, float]], width: float
    ) -> tuple[list[tuple[dict[str, dict], float, float, float]], list[tuple[float, float]]]:
        """Place bands tallest first in one pass, O(B): each shelf opens with its tallest band, and the
        following bands stack into columns beside it, up to that band's height, before a new shelf opens.

        Returns the bands in placement order and the (x, y) of each.
        """
        ordered = sorted(bands, key=lambda item: -item[2])
        positions: list[tuple[float, float]] = []
        top = shelf_height = column_x = column_y = column_width = 0.0
        for _, band_width, height, _ in ordered:
            if positions and column_y and column_y + height > shelf_height:
                column_x, column_y, column_width = column_x + column_width + GAP, 0.0, 0.0
            if not positions or column_x + band_width > width:
                top += shelf_height + GAP if positions else 0
                positions.append((0, top))
                shelf_height, column_x, column_y, column_width = height, band_width + GAP, 0.0, 0.0
                continue
            positions.append((column_x, top + column_y))
            column_y += height + GAP
            column_width = max(column_width, band_width)
        return ordered, positions

    def build_band(
        self,
        component: list[Table],
        refs: list[Ref],
        ranks: dict[str, int],
        neighbours: dict[str, set[str]],
        gutter: float,
    ) -> tuple[dict[str, dict], float, float, float]:
        """Lay out one connected group at the origin: columns by rank, crossings cut, tall columns wrapped,
        gutters sized for their channels, skipping edges routed around; return (band, width, height, top).
        """
        columns = self.wrap_columns(
            self.order_columns(
                [
                    [table for table in component if ranks[table.name] == level]
                    for level in sorted({ranks[table.name] for table in component})
                ],
                neighbours,
            )
        )
        column_of = {table.name: index for index, column in enumerate(columns) for table in column}
        sources = self.get_sources(refs, column_of)
        skips = [ref for ref in refs if self.is_skip(ref, column_of)]
        inlets = Counter(column for _, column in self.get_inlet_keys(skips, column_of))
        gaps = [
            max(gutter, 2 * CARD_ROOM + CHANNEL_STEP * (len(sources.get(index, ())) - 1 + inlets[index + 1]))
            for index in range(len(columns))
        ]
        band, _ = self.place(columns, 0, gaps, center=True)
        self.assign_channels(band, sources.values())
        top, bottom = self.route_skips(band, skips)
        return band, max(box["x"] + box["width"] for box in band.values()), bottom - top, top

    def place_grid(self, tables: list[Table], top: float, width: float) -> dict[str, dict]:
        """Pack unrelated tables into as many columns as fit the width, each table into the shortest column."""
        mean_width = sum(self.get_width(table) + GAP for table in tables) / len(tables) if tables else 1
        grid_columns = max(1, min(len(tables), round(width / mean_width)))
        columns: list[list[Table]] = [[] for _ in range(grid_columns)]
        shortest_first = [(0, index) for index in range(grid_columns)]
        for table in tables:
            height, index = heapq.heappop(shortest_first)
            columns[index].append(table)
            heapq.heappush(shortest_first, (height + self.get_height(table), index))
        return self.place(columns, top, [GAP] * grid_columns)[0]

    @staticmethod
    def shift(band: dict[str, dict], dx: float, dy: float) -> None:
        """Move a placed band by (dx, dy), with its row anchors, gutters, channels, corridors and inlets."""
        for box in band.values():
            box["x"] += dx
            box["y"] += dy
            box["gutter_x"] += dx
            box["rows"] = {name: y + dy for name, y in box["rows"].items()}
            box["channels"] = {name: x + dx for name, x in box["channels"].items()}
            box["corridors"] = {name: y + dy for name, y in box["corridors"].items()}
            box["inlets"] = {key: x + dx for key, x in box["inlets"].items()}

    @staticmethod
    def is_skip(ref: Ref, column_of: dict[str, int]) -> bool:
        """Whether an edge jumps over at least one column of its band, so a straight run would cross cards."""
        parent, child = ref.table_map
        return parent in column_of and child in column_of and column_of[child] - column_of[parent] > 1

    @staticmethod
    def get_inlet_keys(skips: list[Ref], column_of: dict[str, int]) -> list[tuple[tuple[str, str], int]]:
        """Return the distinct (parent row, child column) pairs: each gets one inlet bus shared by its edges."""
        pairs = (((ref.table_map[0], ref.column_map[0][0]), column_of[ref.table_map[1]]) for ref in skips)
        return list(dict.fromkeys(pairs))

    def route_skips(self, band: dict[str, dict], skips: list[Ref]) -> tuple[float, float]:
        """Route column-skipping edges through free space instead of behind cards; return the band's vertical extent.

        Each parent row gets one corridor: the free height nearest to the row itself across the columns it
        jumps (straight across when the row is already clear, else the nearest gap between stacked cards,
        else above or below the band), and one inlet bus in the gutter left of each child column it reaches,
        so the edge runs: parent channel, corridor, inlet bus, row.
        """
        top = min(box["y"] for box in band.values())
        bottom = max(box["y"] + box["height"] for box in band.values())
        routable = [
            ref
            for ref in skips
            if ref.column_map[0][0] in band[ref.table_map[0]]["channels"]
            and ref.column_map[1][0] in band[ref.table_map[1]]["rows"]
        ]

        spans: dict[int, list[tuple[float, float]]] = {}
        for box in band.values():
            spans.setdefault(box["column"], []).append(
                (box["y"] - CHANNEL_STEP, box["y"] + box["height"] + CHANNEL_STEP)
            )
        reach: dict[tuple[str, str], int] = {}
        for ref in routable:
            source = (ref.table_map[0], ref.column_map[0][0])
            reach[source] = max(reach.get(source, 0), band[ref.table_map[1]]["column"])

        taken: list[float] = []
        for table, row in sorted(reach, key=lambda source: (band[source[0]]["rows"][source[1]], source)):
            jumped = range(band[table]["column"] + 1, reach[(table, row)])
            blocked = self.merge_spans(sorted(span for column in jumped for span in spans.get(column, ())))
            preferred = band[table]["rows"][row]
            lane = min(
                (self.walk_lane(preferred, direction, blocked, taken) for direction in (-1, 1)),
                key=lambda y: (abs(y - preferred), y),
            )
            insort(taken, lane)
            band[table]["corridors"][row] = lane

        column_x = {box["column"]: box["x"] for box in band.values()}
        column_of = {name: box["column"] for name, box in band.items()}
        by_column: dict[int, list[tuple[str, str]]] = {}
        for source, column in self.get_inlet_keys(routable, column_of):
            by_column.setdefault(column, []).append(source)
        for column, sources in by_column.items():
            sources.sort(key=lambda source: band[source[0]]["rows"][source[1]])
            for k, (table, row) in enumerate(sources):
                band[table]["inlets"][(row, column)] = column_x[column] - CARD_ROOM - CHANNEL_STEP * k

        return min([top] + [lane - CHANNEL_STEP for lane in taken]), max(
            [bottom] + [lane + CHANNEL_STEP for lane in taken]
        )

    @staticmethod
    def merge_spans(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
        """Merge sorted, possibly overlapping (start, end) spans into disjoint ones."""
        merged: list[tuple[float, float]] = []
        for start, end in spans:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        return merged

    @staticmethod
    def walk_lane(y: float, direction: int, blocked: list[tuple[float, float]], taken: list[float]) -> float:
        """From y, move up (-1) or down (+1) to the first height outside every blocked span and a lane apart
        from every taken corridor; each step jumps a whole span or lane, so the walk is short.
        """
        starts = [start for start, _ in blocked]
        while True:
            index = bisect_right(starts, y) - 1
            if index >= 0 and blocked[index][0] < y < blocked[index][1]:
                y = blocked[index][1] if direction > 0 else blocked[index][0]
                continue
            near = taken[bisect_right(taken, y - CHANNEL_STEP) : bisect_left(taken, y + CHANNEL_STEP)]
            if not near:
                return y
            y = near[-1] + CHANNEL_STEP if direction > 0 else near[0] - CHANNEL_STEP

    def wrap_columns(self, columns: list[list[Table]]) -> list[list[Table]]:
        """Split columns over WRAP_SLACK times the band's screen-shaped (16:9) height into side-by-side sub-columns.

        Order is kept, so each sub-column is a contiguous, height-balanced slice; edges into later
        sub-columns skip a column and are routed through free space like any other skip.
        """
        tables = [table for column in columns for table in column]
        area = sum((self.get_width(table) + GAP) * (self.get_height(table) + STACK_GAP) for table in tables)
        limit = max([math.sqrt(area / ASPECT) * WRAP_SLACK] + [self.get_height(table) for table in tables])
        wrapped = []
        for column in columns:
            heights = [self.get_height(table) + STACK_GAP for table in column]
            parts = math.ceil((sum(heights) - STACK_GAP) / limit)
            share, slices, running = sum(heights) / parts, [[]], 0.0
            for table, height in zip(column, heights):
                if slices[-1] and running + height / 2 > share * len(slices):
                    slices.append([])
                slices[-1].append(table)
                running += height
            wrapped.extend(slices)
        return wrapped

    @staticmethod
    def get_sources(relationships: list[Ref], column_of: dict[str, int]) -> dict[int, set[tuple[str, str]]]:
        """Return the distinct parent rows (table, column) that start a left-to-right edge, grouped by parent column."""
        sources: dict[int, set[tuple[str, str]]] = {}
        for ref in relationships:
            parent, child = ref.table_map
            if parent in column_of and child in column_of and column_of[parent] < column_of[child]:
                sources.setdefault(column_of[parent], set()).add((parent, ref.column_map[0][0]))
        return sources

    @staticmethod
    def assign_channels(band: dict[str, dict], source_groups: Iterable[set[tuple[str, str]]]) -> None:
        """Give every parent row its own vertical channel in the gutter, top rows nearest the cards.

        Edges from one row share a channel (a fan-out trunk); edges from different rows never overlap.
        """
        for group in source_groups:
            ordered = sorted(group, key=lambda source: (band[source[0]]["rows"].get(source[1], 0), source))
            for k, (table, column) in enumerate(ordered):
                band[table]["channels"][column] = band[table]["gutter_x"] + CARD_ROOM + CHANNEL_STEP * k

    @staticmethod
    def vertex(cell_id: str, value: str, style: str, parent: str, box: tuple[float, float, float, float]) -> ET.Element:
        """Build a vertex mxCell with its (x, y, width, height) geometry."""
        cell = ET.Element("mxCell", id=cell_id, value=value, style=style, vertex="1", parent=parent)
        x, y, width, height = (str(v) for v in box)
        ET.SubElement(cell, "mxGeometry", x=x, y=y, width=width, height=height, attrib={"as": "geometry"})
        return cell

    def table_cells(self, table: Table, box: dict, foreign_keys: set[str]) -> list[ET.Element]:
        """Build the container, tag, and row cells of a table; its subject-area colour tints header, border and tag."""
        table_id, width, color = box["id"], box["width"], box["color"]
        header = self.mix(color, "#ffffff", TINT) if color else NEUTRAL_HEADER
        table_style = TABLE_STYLE.format(stroke=color or INK, header=header)
        cells = [
            self.vertex(table_id, table.name, table_style, "1", (box["x"], box["y"], width, box["height"])),
            self.vertex(
                f"{table_id}-tag",
                table.resource_type.upper(),
                TAG_STYLE.format(tag=self.mix(color, "#000000", SHADE) if color else MUTED),
                table_id,
                (PADDING, 8, width - 2 * PADDING, 12),
            ),
        ]
        for idc, col in enumerate(table.columns or []):
            marker = "# " if col.is_primary_key else "→ " if col.name in foreign_keys else ""
            row_y = ROW_TOP + ROW_PITCH * idc
            cell_id = box["columns"][col.name]
            row = (0, row_y, width, ROW_HEIGHT)
            cells.append(self.vertex(cell_id, f"{marker}{col.name}", NAME_STYLE, table_id, row))
            cells.append(self.vertex(f"{cell_id}-t", self.type_label(col), TYPE_STYLE, table_id, row))
        return cells

    @staticmethod
    def get_route(
        parent: dict, child: dict, parent_column: str, child_column: str, channel: Optional[float]
    ) -> list[tuple[float, float]]:
        """Bend points from the parent row to the child row through the parent's channel, and through a corridor
        and an inlet bus when the edge skips columns.

        Empty when there is no channel or the rows are unknown.
        """
        if channel is None or parent_column not in parent["rows"] or child_column not in child["rows"]:
            return []
        source_y, target_y = parent["rows"][parent_column], child["rows"][child_column]
        corridor = parent["corridors"].get(parent_column)
        inlet = parent["inlets"].get((parent_column, child["column"]))
        if child["column"] - parent["column"] > 1 and corridor is not None and inlet is not None:
            return [(channel, source_y), (channel, corridor), (inlet, corridor), (inlet, target_y)]
        return [(channel, source_y), (channel, target_y)]

    def relationship_cells(self, relationship: Ref, edge_id: str, layout: dict[str, dict]) -> list[ET.Element]:
        """Build an orthogonal edge from the parent's PK row to the child's FK row, labelled at both ends."""
        child, parent = layout.get(relationship.table_map[1]), layout.get(relationship.table_map[0])
        if not child or not parent:
            return []

        parent_column, child_column = relationship.column_map[0][0], relationship.column_map[1][0]
        label = relationship.relationship_label or ""
        label_offset = None
        if child["x"] == parent["x"]:
            style, offsets = f"{EDGE_STYLE}entryX=1;", ("6", "6")
            channel = parent["gutter_x"] + CARD_ROOM / 2
            label_offset = len(label) * LABEL_CHAR_WIDTH / 2 + 8
        elif child["x"] < parent["x"]:
            style, offsets, channel = f"{EDGE_STYLE}exitX=0;entryX=1;", ("-30", "6"), None
        else:
            style, offsets = EDGE_STYLE, ("6", "-30")
            channel = parent["channels"].get(parent_column)
        edge = ET.Element(
            "mxCell",
            id=edge_id,
            value=label,
            style=style,
            edge="1",
            parent="1",
            source=parent["columns"].get(parent_column, parent["id"]),
            target=child["columns"].get(child_column, child["id"]),
        )
        geometry = ET.SubElement(edge, "mxGeometry", relative="1", attrib={"as": "geometry"})
        if label_offset is not None:
            ET.SubElement(geometry, "mxPoint", x=str(label_offset), y="0", attrib={"as": "offset"})
        route = self.get_route(parent, child, parent_column, child_column, channel)
        if route:
            points = ET.SubElement(geometry, "Array", attrib={"as": "points"})
            for x, y in route:
                ET.SubElement(points, "mxPoint", x=str(x), y=str(y))

        cells = [edge]
        ends = (("src", "-1", offsets[0]), ("dst", "1", offsets[1]))
        for (end, x, offset_x), cardinality in zip(ends, self.get_rel_symbol(relationship.type).split(":")):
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
