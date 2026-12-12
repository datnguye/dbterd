"""The ERD layout engine, shared by every target that draws tables as cards.

Places each connected group of tables as a layered band (parents left of children, crossings cut,
tall columns wrapped), packs the bands onto a screen-shaped canvas, grids the unrelated tables
below, colours subject areas, and routes every relationship through its own lane. Targets only
turn the resulting `TableBox`es and routes into their own shapes.
"""

from bisect import bisect_left, bisect_right, insort
from collections import Counter, deque
from collections.abc import Iterable, Iterator
from graphlib import TopologicalSorter
import heapq
import math
from typing import Optional

from dbterd.core.layout.ids import column_id, table_id
from dbterd.core.layout.metrics import LayoutMetrics
from dbterd.core.layout.palette import PALETTE
from dbterd.core.layout.table_box import TableBox
from dbterd.core.models import Column, Ref, Table


UNKNOWN_TYPE = "unknown"
ASPECT = 16 / 9
BARYCENTER_SWEEPS = 4
WRAP_SLACK = 3  # wrapping turns adjacent edges into detours, so only wrap columns far taller than a 16:9 band


class ErdLayout:
    """Lays out tables and routes relationships; see the module docstring for the steps."""

    def __init__(self, metrics: Optional[LayoutMetrics] = None) -> None:
        """Lay out with the given card sizes (the defaults fit 14px titles and 10px monospace rows)."""
        self.metrics = metrics or LayoutMetrics()

    @staticmethod
    def get_foreign_keys(relationships: list[Ref]) -> dict[str, set[str]]:
        """Return the foreign key column names of each child table."""
        foreign_keys: dict[str, set[str]] = {}
        for relationship in relationships:
            foreign_keys.setdefault(relationship.table_map[1], set()).update(relationship.column_map[1])
        return foreign_keys

    def get_width(self, table: Table) -> int:
        """Estimate a table width that fits its title and widest row."""
        rows = [len(col.name) + len(self.type_label(col)) + 8 for col in table.columns or []]
        title = int(len(table.name) * self.metrics.title_char_width)
        return 2 * self.metrics.padding + max(
            self.metrics.min_width - 2 * self.metrics.padding,
            title,
            int(max(rows, default=0) * self.metrics.row_char_width),
        )

    @staticmethod
    def row_name(column: Column, foreign_keys: set[str]) -> str:
        """Return a row's name, marked `#` for a primary key or `→` for a foreign key."""
        marker = "# " if column.is_primary_key else "→ " if column.name in foreign_keys else ""
        return f"{marker}{column.name}"

    @staticmethod
    def type_label(column: Column) -> str:
        """Return the column type to print, blank when unknown (no catalog) rather than noise on every row."""
        return "" if column.data_type == UNKNOWN_TYPE else column.data_type

    def row_top(self, index: int) -> int:
        """Return the top of a table's `index`-th column row, relative to its card."""
        return self.metrics.row_top + self.metrics.row_pitch * index

    @staticmethod
    def side(parent: TableBox, child: TableBox) -> str:
        """Where an edge's child card sits against its parent: `right`, `left`, or `loop` when they share
        a column (self references included)."""
        if child.x >= parent.x + parent.width:
            return "right"
        if child.x + child.width <= parent.x:
            return "left"
        return "loop"

    def get_height(self, table: Table) -> int:
        """Return the table height: header, rows, and bottom padding."""
        return self.metrics.row_top + self.metrics.row_pitch * len(table.columns or []) + self.metrics.row_bottom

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
    ) -> tuple[dict[str, TableBox], float]:
        """Stack each column of tables top-down, columns left to right; return the layout and its bottom.

        gaps[i] is the gutter right of column i. With center, shorter columns are centred against
        the tallest one, so a hub sits among its spokes.
        """
        heights = [
            sum(self.get_height(table) + self.metrics.stack_gap for table in column) - self.metrics.stack_gap
            for column in columns
        ]
        tallest = max(heights, default=0)
        layout: dict[str, TableBox] = {}
        x = 0
        for index, (column, height, gap) in enumerate(zip(columns, heights, gaps)):
            y = top + ((tallest - height) / 2 if center else 0)
            column_width = max((self.get_width(table) for table in column), default=0)
            for table in column:
                layout[table.name] = TableBox(
                    id=table_id(table.name),
                    x=x,
                    y=y,
                    width=self.get_width(table),
                    height=self.get_height(table),
                    columns={col.name: column_id(table.name, col.name) for col in table.columns or []},
                    rows={
                        col.name: y + self.row_top(idc) + self.metrics.row_height / 2
                        for idc, col in enumerate(table.columns or [])
                    },
                    gutter_x=x + column_width,
                    column=index,
                )
                y += self.get_height(table) + self.metrics.stack_gap
            x += column_width + gap
        return layout, top + tallest

    def get_layout(
        self,
        tables: list[Table],
        relationships: list[Ref],
        pinned: Optional[dict[str, tuple[float, float]]] = None,
    ) -> dict[str, TableBox]:
        """Lay out each connected group of tables as its own layered band, then grid the unrelated tables below.

        Inside a band, parents sit left of children (columns by rank) and column order is tuned to
        cut crossings. Bands are packed tallest first (see pack_bands) and the grid fills the same width:
        one canvas sized for 16:9 from the total area. Tables in `pinned` then move to their given
        position, with the rest below them (see `pin`).
        """
        edges = self.get_edges(tables, relationships)
        ranks = self.get_ranks(edges)
        labels = [len(ref.relationship_label or "") for ref in relationships]
        gutter = max(
            self.metrics.gap, int(max(labels, default=0) * self.metrics.label_char_width) + 2 * self.metrics.card_room
        )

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
        widths = [self.get_width(table) + self.metrics.gap for table in isolated]
        grid_area = sum(
            width * (self.get_height(table) + self.metrics.stack_gap) for width, table in zip(widths, isolated)
        )
        area = grid_area + sum(
            (width + self.metrics.gap) * (height + self.metrics.gap) for _, width, height, _ in bands
        )
        canvas_width = math.sqrt(area * ASPECT)

        shelf_width = max([canvas_width] + [width for _, width, _, _ in bands])
        layout: dict[str, TableBox] = {}
        bottom = 0.0
        for (band, _, height, band_top), (x, y) in zip(*self.pack_bands(bands, shelf_width)):
            self.shift(band, x, y - band_top)
            for name, box in band.items():
                box.color = colors.get(name)
            layout |= band
            bottom = max(bottom, y + height + self.metrics.gap)
        layout |= self.place_grid(isolated, bottom, shelf_width)
        if pinned:
            self.pin(layout, pinned)
        return layout

    def pin(self, layout: dict[str, TableBox], pinned: dict[str, tuple[float, float]]) -> None:
        """Keep tables where an existing diagram has them, and move the new ones, as one block, below them.

        This is the layout half of merging into an existing diagram: a target reads where each table
        already sits and passes it as `pinned` (table name to its card's x, y). New tables keep their
        arrangement from the fresh layout, so relationships among them keep their routed lanes.
        """
        kept = [name for name in layout if name in pinned]
        if not kept:
            return
        for name in kept:
            box = layout[name]
            box.shift(pinned[name][0] - box.x, pinned[name][1] - box.y)
        new = {name: box for name, box in layout.items() if name not in pinned}
        if new:
            left = min(layout[name].x for name in kept)
            bottom = max(layout[name].y + layout[name].height for name in kept)
            top = min(box.y for box in new.values())
            self.shift(new, left - min(box.x for box in new.values()), bottom + self.metrics.gap - top)

    def pack_bands(
        self, bands: list[tuple[dict[str, TableBox], float, float, float]], width: float
    ) -> tuple[list[tuple[dict[str, TableBox], float, float, float]], list[tuple[float, float]]]:
        """Place bands tallest first in one pass, O(B): each shelf opens with its tallest band, and the
        following bands stack into columns beside it, up to that band's height, before a new shelf opens.

        Returns the bands in placement order and the (x, y) of each.
        """
        ordered = sorted(bands, key=lambda item: -item[2])
        positions: list[tuple[float, float]] = []
        top = shelf_height = column_x = column_y = column_width = 0.0
        for _, band_width, height, _ in ordered:
            if positions and column_y and column_y + height > shelf_height:
                column_x, column_y, column_width = column_x + column_width + self.metrics.gap, 0.0, 0.0
            if not positions or column_x + band_width > width:
                top += shelf_height + self.metrics.gap if positions else 0
                positions.append((0, top))
                shelf_height, column_x, column_y, column_width = height, band_width + self.metrics.gap, 0.0, 0.0
                continue
            positions.append((column_x, top + column_y))
            column_y += height + self.metrics.gap
            column_width = max(column_width, band_width)
        return ordered, positions

    def build_band(
        self,
        component: list[Table],
        refs: list[Ref],
        ranks: dict[str, int],
        neighbours: dict[str, set[str]],
        gutter: float,
    ) -> tuple[dict[str, TableBox], float, float, float]:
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
            max(
                gutter,
                2 * self.metrics.card_room
                + self.metrics.channel_step * (len(sources.get(index, ())) - 1 + inlets[index + 1]),
            )
            for index in range(len(columns))
        ]
        band, _ = self.place(columns, 0, gaps, center=True)
        self.assign_channels(band, sources.values())
        top, bottom = self.route_skips(band, skips)
        return band, max(box.x + box.width for box in band.values()), bottom - top, top

    def place_grid(self, tables: list[Table], top: float, width: float) -> dict[str, TableBox]:
        """Pack unrelated tables into as many columns as fit the width, each table into the shortest column."""
        mean_width = sum(self.get_width(table) + self.metrics.gap for table in tables) / len(tables) if tables else 1
        grid_columns = max(1, min(len(tables), round(width / mean_width)))
        columns: list[list[Table]] = [[] for _ in range(grid_columns)]
        shortest_first = [(0, index) for index in range(grid_columns)]
        for table in tables:
            height, index = heapq.heappop(shortest_first)
            columns[index].append(table)
            heapq.heappush(shortest_first, (height + self.get_height(table), index))
        return self.place(columns, top, [self.metrics.gap] * grid_columns)[0]

    @staticmethod
    def shift(band: dict[str, TableBox], dx: float, dy: float) -> None:
        """Move a placed band by (dx, dy), with its row anchors, gutters, channels, corridors and inlets."""
        for box in band.values():
            box.shift(dx, dy)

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

    def route_skips(self, band: dict[str, TableBox], skips: list[Ref]) -> tuple[float, float]:
        """Route column-skipping edges through free space instead of behind cards; return the band's vertical extent.

        Each parent row gets one corridor: the free height nearest to the row itself across the columns it
        jumps (straight across when the row is already clear, else the nearest gap between stacked cards,
        else above or below the band), and one inlet bus in the gutter left of each child column it reaches,
        so the edge runs: parent channel, corridor, inlet bus, row.
        """
        top = min(box.y for box in band.values())
        bottom = max(box.y + box.height for box in band.values())
        routable = [
            ref
            for ref in skips
            if ref.column_map[0][0] in band[ref.table_map[0]].channels
            and ref.column_map[1][0] in band[ref.table_map[1]].rows
        ]

        spans: dict[int, list[tuple[float, float]]] = {}
        for box in band.values():
            spans.setdefault(box.column, []).append(
                (box.y - self.metrics.channel_step, box.y + box.height + self.metrics.channel_step)
            )
        reach: dict[tuple[str, str], int] = {}
        for ref in routable:
            source = (ref.table_map[0], ref.column_map[0][0])
            reach[source] = max(reach.get(source, 0), band[ref.table_map[1]].column)

        taken: list[float] = []
        for table, row in sorted(reach, key=lambda source: (band[source[0]].rows[source[1]], source)):
            jumped = range(band[table].column + 1, reach[(table, row)])
            blocked = self.merge_spans(sorted(span for column in jumped for span in spans.get(column, ())))
            preferred = band[table].rows[row]
            lane = min(
                (self.walk_lane(preferred, direction, blocked, taken) for direction in (-1, 1)),
                key=lambda y: (abs(y - preferred), y),
            )
            insort(taken, lane)
            band[table].corridors[row] = lane

        column_x = {box.column: box.x for box in band.values()}
        column_of = {name: box.column for name, box in band.items()}
        by_column: dict[int, list[tuple[str, str]]] = {}
        for source, column in self.get_inlet_keys(routable, column_of):
            by_column.setdefault(column, []).append(source)
        for column, sources in by_column.items():
            sources.sort(key=lambda source: band[source[0]].rows[source[1]])
            for k, (table, row) in enumerate(sources):
                band[table].inlets[(row, column)] = (
                    column_x[column] - self.metrics.card_room - self.metrics.channel_step * k
                )

        return min([top] + [lane - self.metrics.channel_step for lane in taken]), max(
            [bottom] + [lane + self.metrics.channel_step for lane in taken]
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

    def walk_lane(self, y: float, direction: int, blocked: list[tuple[float, float]], taken: list[float]) -> float:
        """From y, move up (-1) or down (+1) to the first height outside every blocked span and a lane apart
        from every taken corridor; each step jumps a whole span or lane, so the walk is short.
        """
        starts = [start for start, _ in blocked]
        while True:
            index = bisect_right(starts, y) - 1
            if index >= 0 and blocked[index][0] < y < blocked[index][1]:
                y = blocked[index][1] if direction > 0 else blocked[index][0]
                continue
            near = taken[
                bisect_right(taken, y - self.metrics.channel_step) : bisect_left(taken, y + self.metrics.channel_step)
            ]
            if not near:
                return y
            y = near[-1] + self.metrics.channel_step if direction > 0 else near[0] - self.metrics.channel_step

    def wrap_columns(self, columns: list[list[Table]]) -> list[list[Table]]:
        """Split columns over WRAP_SLACK times the band's screen-shaped (16:9) height into side-by-side sub-columns.

        Order is kept, so each sub-column is a contiguous, height-balanced slice; edges into later
        sub-columns skip a column and are routed through free space like any other skip.
        """
        tables = [table for column in columns for table in column]
        area = sum(
            (self.get_width(table) + self.metrics.gap) * (self.get_height(table) + self.metrics.stack_gap)
            for table in tables
        )
        limit = max([math.sqrt(area / ASPECT) * WRAP_SLACK] + [self.get_height(table) for table in tables])
        wrapped = []
        for column in columns:
            heights = [self.get_height(table) + self.metrics.stack_gap for table in column]
            parts = math.ceil((sum(heights) - self.metrics.stack_gap) / limit)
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

    def assign_channels(self, band: dict[str, TableBox], source_groups: Iterable[set[tuple[str, str]]]) -> None:
        """Give every parent row its own vertical channel in the gutter, top rows nearest the cards.

        Edges from one row share a channel (a fan-out trunk); edges from different rows never overlap.
        """
        for group in source_groups:
            ordered = sorted(group, key=lambda source: (band[source[0]].rows.get(source[1], 0), source))
            for k, (table, column) in enumerate(ordered):
                band[table].channels[column] = (
                    band[table].gutter_x + self.metrics.card_room + self.metrics.channel_step * k
                )

    @staticmethod
    def get_route(
        parent: TableBox, child: TableBox, parent_column: str, child_column: str, channel: Optional[float]
    ) -> list[tuple[float, float]]:
        """Bend points from the parent row to the child row through the parent's channel, and through a corridor
        and an inlet bus when the edge skips columns.

        Empty when there is no channel, when the rows are unknown, and when one end moved without the
        other after routing (a pinned table, see `pin`): the lanes belong to where the tables used to be.
        """
        rows_known = parent_column in parent.rows and child_column in child.rows
        if channel is None or not rows_known or parent.offset != child.offset:
            return []
        source_y, target_y = parent.rows[parent_column], child.rows[child_column]
        corridor = parent.corridors.get(parent_column)
        inlet = parent.inlets.get((parent_column, child.column))
        if child.column - parent.column > 1 and corridor is not None and inlet is not None:
            return [(channel, source_y), (channel, corridor), (inlet, corridor), (inlet, target_y)]
        return [(channel, source_y), (channel, target_y)]
