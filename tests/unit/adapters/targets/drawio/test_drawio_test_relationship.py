import pytest

from dbterd.adapters.targets.drawio import PALETTE, DrawioAdapter
from tests.unit.adapters.targets.drawio.factories import (
    cells_by_id,
    column_id,
    edge_ids,
    geometry,
    ref,
    table,
    table_id,
)


ORDERS = table("orders", "order_id", "customer_id", types=("text",))
CUSTOMERS = table("customers", "customer_id", resource_type="source")
REF = ref("customers", "orders", "customer_id", "customer_id", kind="1n")
T_ORDERS, T_CUSTOMERS, R_REF = table_id("orders"), table_id("customers"), edge_ids(REF)[0]


def colors_of(tables: list, edges: list[tuple[str, str]]) -> dict[str, str]:
    adapter = DrawioAdapter()
    return adapter.get_colors(adapter.get_components(tables, adapter.get_neighbours(edges)), edges)


class TestDrawioAdapter:
    def test_build_erd(self):
        cells = cells_by_id(DrawioAdapter().build_erd([ORDERS, CUSTOMERS], [REF]))

        rows = [column_id("orders", name) for name in ("order_id", "customer_id", "attr_0")]
        assert cells[T_ORDERS].get("value") == "orders"
        assert geometry(cells[T_ORDERS])[3] == 49 + 20 * 3 + 11
        assert cells[f"{T_CUSTOMERS}-tag"].get("value") == "SOURCE"
        assert geometry(cells[T_CUSTOMERS])[0] == 0
        assert geometry(cells[T_ORDERS])[0] == geometry(cells[T_CUSTOMERS])[2] + 120
        assert [cells[row].get("value") for row in rows] == ["# order_id", "→ customer_id", "attr_0"]
        assert cells[f"{rows[2]}-t"].get("value") == "text"
        assert (cells[R_REF].get("source"), cells[R_REF].get("target")) == (
            column_id("customers", "customer_id"),
            rows[1],
        )
        assert (cells[f"{R_REF}-src"].get("value"), cells[f"{R_REF}-dst"].get("value")) == ("N", "1")

    def test_edge_falls_back_to_table_when_column_unknown(self):
        unknown = ref("customers", "orders", "x", "y")
        cells = cells_by_id(DrawioAdapter().build_erd([ORDERS, CUSTOMERS], [unknown]))
        assert (cells[edge_ids(unknown)[0]].get("source"), cells[edge_ids(unknown)[0]].get("target")) == (
            T_CUSTOMERS,
            T_ORDERS,
        )

    def test_skips_relationship_to_missing_table(self):
        assert R_REF not in cells_by_id(DrawioAdapter().build_erd([ORDERS], [REF]))

    @pytest.mark.parametrize(
        "item, expected",
        [(table("x" * 40, "c" * 50), 32 + int(61 * 6.5)), (table("x" * 40), 32 + 360), (table("x"), 200)],
        ids=["widest row", "title", "minimum"],
    )
    def test_width_fits_content(self, item, expected):
        assert DrawioAdapter.get_width(item) == expected

    def test_layout_ranks_children_right_and_grids_unrelated_tables_below(self):
        lonely = table("lonely")
        refs = [REF, ref("orders", "customers", "x", "y"), ref("orders", "orders", "x", "y")]
        layout = DrawioAdapter().get_layout([ORDERS, CUSTOMERS, lonely], refs)
        assert layout["lonely"]["x"] == 0
        assert layout["lonely"]["y"] > layout["orders"]["height"]

    def test_long_relationship_label_widens_gutter(self):
        labelled = ref("customers", "orders", "customer_id", "customer_id", label="x" * 40)
        cells = cells_by_id(DrawioAdapter().build_erd([ORDERS, CUSTOMERS], [labelled]))
        assert cells[edge_ids(labelled)[0]].get("value") == "x" * 40
        assert geometry(cells[T_ORDERS])[0] == geometry(cells[T_CUSTOMERS])[2] + 40 * 5 + 96

    def test_components_become_separate_bands_tallest_first(self):
        tables = [table("a", "c0"), table("b", "c0"), table("x", *(f"c{i}" for i in range(8))), table("y"), table("z")]
        layout = DrawioAdapter().get_layout(tables, [ref("x", "y"), ref("y", "z"), ref("a", "b")])
        assert (layout["x"]["x"], layout["x"]["y"]) == (0, 0)
        band_xyz, band_ab = (
            [(box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]) for box in boxes]
            for boxes in ([layout[n] for n in "xyz"], [layout[n] for n in "ab"])
        )
        left, top, right, bottom = (f(edge[i] for edge in band_xyz) for i, f in enumerate((min, min, max, max)))
        assert all(x1 > right or y1 > bottom or x2 < left or y2 < top for x1, y1, x2, y2 in band_ab)

    @pytest.mark.parametrize(
        "edges, name, expected",
        [
            ([("a", "b"), ("b", "c"), ("dim", "c")], "dim", 1),
            (
                [
                    ("country", "region"),
                    ("region", "store"),
                    ("store", "fact"),
                    ("country", "customer"),
                    ("customer", "fact"),
                ],
                "customer",
                2,
            ),
        ],
        ids=["root", "non-root parent"],
    )
    def test_parents_are_pulled_next_to_their_nearest_child(self, edges, name, expected):
        assert DrawioAdapter().get_ranks(edges)[name] == expected

    def test_cycles_do_not_inflate_ranks(self):
        ranks = DrawioAdapter().get_ranks([("a", "b"), ("b", "c"), ("c", "a"), ("c", "d")])
        assert ranks == {"a": 0, "b": 1, "c": 2, "d": 3}

    def test_unknown_types_are_left_blank_and_do_not_widen_the_card(self):
        untyped = table("t", "c" * 40)
        untyped.columns[0].data_type = "unknown"
        cells = cells_by_id(DrawioAdapter().build_erd([untyped], []))
        assert cells[f"{column_id('t', 'c' * 40)}-t"].get("value") == ""
        assert DrawioAdapter.get_width(untyped) == 32 + int(48 * 6.5)

    def test_short_bands_stack_into_columns_beside_the_tallest(self):
        band = ({}, 100.0, 50.0, 0.0)
        tall = ({}, 300.0, 400.0, 0.0)
        ordered, positions = DrawioAdapter.pack_bands([band, tall, band, band, band], 1000)
        assert ordered[0] is tall and positions[0] == (0, 0)
        assert positions[1:4] == [(420.0, 0.0), (420.0, 170.0), (420.0, 340.0)]
        assert positions[4] == (640.0, 0.0)

    def test_small_bands_share_a_shelf(self):
        tables = [table(n, "c0") for n in ("a", "b", "c", "d", "x", "y", "u", "v")]
        refs = [ref("a", "b"), ref("b", "c"), ref("c", "d"), ref("x", "y"), ref("u", "v")]
        layout = DrawioAdapter().get_layout(tables, refs)
        assert layout["x"]["y"] == layout["u"]["y"] > layout["a"]["y"]
        assert layout["u"]["x"] > layout["y"]["x"]

    def test_self_reference_loops_on_the_right(self):
        loop = ref("p", "p", "c0", "c1")
        edge = cells_by_id(DrawioAdapter().build_erd([table("p", "c0", "c1")], [loop]))[edge_ids(loop)[0]]
        assert edge.get("style").endswith("entryX=1;")
        assert len(edge.findall("mxGeometry/Array/mxPoint")) == 2

    def test_cycle_draws_one_edge_backward_without_channel(self):
        tables = [table("p", "c0", "c1"), table("q", "c0", "c1")]
        refs = [ref("p", "q"), ref("q", "p", "c0", "c1")]
        cells = cells_by_id(DrawioAdapter().build_erd(tables, refs))
        backward = [cells[e] for e in edge_ids(*refs) if cells[e].get("style").endswith("exitX=0;entryX=1;")]
        assert len(backward) == 1
        assert not backward[0].findall("mxGeometry/Array")

    def test_only_very_tall_columns_wrap_keeping_order_and_balance(self):
        tall = [table(f"t{i}", "c0", "c1") for i in range(60)]
        wrapped = DrawioAdapter().wrap_columns([[table("hub", "c0")], tall, tall[:3]])
        assert wrapped[0] == [wrapped[0][0]] and wrapped[-1] == tall[:3]
        slices = wrapped[1:-1]
        assert len(slices) > 1 and [t for part in slices for t in part] == tall
        assert max(map(len, slices)) - min(map(len, slices)) <= 1

    @pytest.mark.parametrize(
        "y, direction, taken, expected",
        [
            (100, 1, [], 130),
            (100, 1, [130], 142),
            (100, -1, [85, 90], 73),
            (40, 1, [], 40),
        ],
        ids=["jumps the card", "then clears a taken lane", "upwards past two lanes", "already free"],
    )
    def test_walk_lane_finds_the_nearest_free_height(self, y, direction, taken, expected):
        assert DrawioAdapter.walk_lane(y, direction, [(90, 130)], taken) == expected

    def test_barycenter_ordering_uncrosses_edges(self):
        parents, children = [table("p1"), table("p2")], [table("c2"), table("c1")]
        neighbours = DrawioAdapter.get_neighbours([("p1", "c1"), ("p2", "c2"), ("p1", "lone")])
        ordered = DrawioAdapter.order_columns([parents, children], neighbours)
        assert [t.name for t in ordered[1]] == ["c1", "c2"]

    def test_each_parent_row_gets_its_own_channel(self):
        tables = [table("p1", "c0", "c1"), table("p2", "c0"), table("child", "c0", "c1", "c2")]
        refs = [ref("p1", "child", "c0", "c0"), ref("p1", "child", "c0", "c1"), ref("p2", "child", "c0", "c2")]
        cells = cells_by_id(DrawioAdapter().build_erd(tables, refs))
        channel_x = [{p.get("x") for p in cells[edge].iter("mxPoint")} for edge in edge_ids(*refs)]
        assert channel_x[0] == channel_x[1] != channel_x[2]
        assert all(len(xs) == 1 for xs in channel_x)

    def test_isolated_tables_fill_the_shortest_grid_column(self):
        tables = [table("tall", *(f"c{i}" for i in range(10))), table("s1"), table("s2"), table("s3")]
        layout = DrawioAdapter().get_layout(tables, [])
        assert layout["s3"]["x"] == layout["s1"]["x"] != layout["tall"]["x"]

    def test_shared_hub_stays_neutral_and_splits_the_stars_it_joins(self):
        edges = [("date", "f1"), ("a1", "f1"), ("a2", "f1"), ("date", "f2"), ("b1", "f2"), ("b2", "f2")]
        colors = colors_of([table(n) for n in ("date", "f1", "a1", "a2", "f2", "b1", "b2", "lonely")], edges)
        assert "date" not in colors and "lonely" not in colors
        assert colors["f1"] == colors["a1"] == colors["a2"] != colors["f2"] == colors["b1"] == colors["b2"]

    @pytest.mark.parametrize(
        "edges",
        [
            [("a", "b"), ("b", "c"), ("c", "d"), ("d", "e")],
            [("d1", "fact"), ("d2", "fact"), ("d3", "fact")],
            [("p", "c1"), ("p", "c2"), ("c1", "x"), ("c2", "x")],
        ],
        ids=["chain", "lone star", "diamond"],
    )
    def test_groups_without_a_splitting_hub_keep_one_color(self, edges):
        names = sorted({name for edge in edges for name in edge})
        colors = colors_of([table(n) for n in names], edges)
        assert set(colors) == set(names) and len(set(colors.values())) == 1

    def test_palette_wraps_around(self):
        edges = [(f"p{i}", f"c{i}") for i in range(len(PALETTE) + 1)]
        colors = colors_of([table(name) for edge in edges for name in edge], edges)
        assert colors["p0"] == colors[f"p{len(PALETTE)}"] == PALETTE[0]

    @pytest.mark.parametrize(
        "color, base, amount, expected",
        [
            ("#000000", "#ffffff", 0.1, "#e6e6e6"),
            ("#ffffff", "#000000", 0.5, "#808080"),
            ("#1f6f7a", "#ffffff", 1, "#1f6f7a"),
            ("#1f6f7a", "#ffffff", 0, "#ffffff"),
        ],
        ids=["tint", "shade", "all colour", "all base"],
    )
    def test_mix(self, color, base, amount, expected):
        assert DrawioAdapter.mix(color, base, amount) == expected

    @pytest.mark.parametrize(
        "color, stroke, header, tag",
        [("#1f6f7a", "#1f6f7a", "#d2e2e4", "#195962"), (None, "#2d3142", "#f4f4f6", "#4f5d75")],
        ids=["colored", "neutral"],
    )
    def test_color_tints_header_border_and_tag(self, color, stroke, header, tag):
        box = {**DrawioAdapter().get_layout([ORDERS], [])["orders"], "color": color}
        container, tag_cell, *_ = DrawioAdapter().table_cells(ORDERS, box, set())
        assert f"strokeColor={stroke};" in container.get("style")
        assert f"fillColor={header};" in container.get("style")
        assert f"fontColor={tag};" in tag_cell.get("style")

    @pytest.mark.parametrize(
        "method, item, expected_id",
        [("format_table", ORDERS, f'{T_ORDERS}"'), ("format_relationship", REF, f'{R_REF}"')],
    )
    def test_format_methods(self, method, item, expected_id):
        layout = DrawioAdapter().get_layout([ORDERS, CUSTOMERS], [])
        assert f'id="{expected_id}' in getattr(DrawioAdapter(), method)(item, layout=layout)
