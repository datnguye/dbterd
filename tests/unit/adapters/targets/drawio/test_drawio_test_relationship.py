import pytest

from dbterd.adapters.targets.drawio import DrawioAdapter
from tests.unit.adapters.targets.drawio.factories import cells_by_id, geometry, ref, table


ORDERS = table("orders", "order_id", "customer_id", types=("text",))
CUSTOMERS = table("customers", "customer_id", resource_type="source")
REF = ref("customers", "orders", "customer_id", "customer_id", kind="1n")


class TestDrawioAdapter:
    def test_build_erd(self):
        cells = cells_by_id(DrawioAdapter().build_erd([ORDERS, CUSTOMERS], [REF]))

        assert cells["t0"].get("value") == "orders"
        assert geometry(cells["t0"])[3] == 49 + 20 * 3 + 11
        assert cells["t1-tag"].get("value") == "SOURCE"
        assert geometry(cells["t1"])[0] == 0
        assert geometry(cells["t0"])[0] == geometry(cells["t1"])[2] + 120
        assert [cells[f"t0-c{i}"].get("value") for i in range(3)] == ["# order_id", "→ customer_id", "attr_0"]
        assert cells["t0-c2-t"].get("value") == "text"
        assert (cells["r0"].get("source"), cells["r0"].get("target")) == ("t1-c0", "t0-c1")
        assert (cells["r0-src"].get("value"), cells["r0-dst"].get("value")) == ("N", "1")

    def test_edge_falls_back_to_table_when_column_unknown(self):
        cells = cells_by_id(DrawioAdapter().build_erd([ORDERS, CUSTOMERS], [ref("customers", "orders", "x", "y")]))
        assert (cells["r0"].get("source"), cells["r0"].get("target")) == ("t1", "t0")

    def test_skips_relationship_to_missing_table(self):
        assert "r0" not in cells_by_id(DrawioAdapter().build_erd([ORDERS], [REF]))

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
        assert cells["r0"].get("value") == "x" * 40
        assert geometry(cells["t0"])[0] == geometry(cells["t1"])[2] + 40 * 5 + 96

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
        assert cells["t0-c0-t"].get("value") == ""
        assert DrawioAdapter.get_width(untyped) == 32 + int(48 * 6.5)

    def test_small_bands_share_a_shelf(self):
        tables = [table(n, "c0") for n in ("a", "b", "c", "d", "x", "y", "u", "v")]
        refs = [ref("a", "b"), ref("b", "c"), ref("c", "d"), ref("x", "y"), ref("u", "v")]
        layout = DrawioAdapter().get_layout(tables, refs)
        assert layout["x"]["y"] == layout["u"]["y"] > layout["a"]["y"]
        assert layout["u"]["x"] > layout["y"]["x"]

    def test_self_reference_loops_on_the_right(self):
        cells = cells_by_id(DrawioAdapter().build_erd([table("p", "c0", "c1")], [ref("p", "p", "c0", "c1")]))
        assert cells["r0"].get("style").endswith("entryX=1;")
        assert len(cells["r0"].findall("mxGeometry/Array/mxPoint")) == 2

    def test_cycle_draws_one_edge_backward_without_channel(self):
        tables = [table("p", "c0", "c1"), table("q", "c0", "c1")]
        cells = cells_by_id(DrawioAdapter().build_erd(tables, [ref("p", "q"), ref("q", "p", "c0", "c1")]))
        backward = [cells[e] for e in ("r0", "r1") if cells[e].get("style").endswith("exitX=0;entryX=1;")]
        assert len(backward) == 1
        assert not backward[0].findall("mxGeometry/Array")

    def test_barycenter_ordering_uncrosses_edges(self):
        parents, children = [table("p1"), table("p2")], [table("c2"), table("c1")]
        ordered = DrawioAdapter().order_columns([parents, children], [("p1", "c1"), ("p2", "c2"), ("p1", "lone")])
        assert [t.name for t in ordered[1]] == ["c1", "c2"]

    def test_each_parent_row_gets_its_own_channel(self):
        tables = [table("p1", "c0", "c1"), table("p2", "c0"), table("child", "c0", "c1", "c2")]
        refs = [ref("p1", "child", "c0", "c0"), ref("p1", "child", "c0", "c1"), ref("p2", "child", "c0", "c2")]
        cells = cells_by_id(DrawioAdapter().build_erd(tables, refs))
        channel_x = [{p.get("x") for p in cells[f"r{i}"].iter("mxPoint")} for i in range(3)]
        assert channel_x[0] == channel_x[1] != channel_x[2]
        assert all(len(xs) == 1 for xs in channel_x)

    def test_isolated_tables_fill_the_shortest_grid_column(self):
        tables = [table("tall", *(f"c{i}" for i in range(10))), table("s1"), table("s2"), table("s3")]
        layout = DrawioAdapter().get_layout(tables, [])
        assert layout["s3"]["x"] == layout["s1"]["x"] != layout["tall"]["x"]

    @pytest.mark.parametrize(
        "method, item, expected_id",
        [("format_table", ORDERS, 't0"'), ("format_relationship", REF, 'r0"')],
    )
    def test_format_methods(self, method, item, expected_id):
        layout = DrawioAdapter().get_layout([ORDERS, CUSTOMERS], [])
        assert f'id="{expected_id}' in getattr(DrawioAdapter(), method)(item, layout=layout)
