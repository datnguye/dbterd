import pytest

from dbterd.core.layout.engine import ErdLayout
from dbterd.core.layout.ids import table_id
from dbterd.core.layout.metrics import LayoutMetrics
from dbterd.core.layout.palette import PALETTE, mix
from dbterd.core.layout.table_box import TableBox
from tests.unit.adapters.targets.drawio.factories import ref, table


ORDERS = table("orders", "order_id", "customer_id", types=("text",))
CUSTOMERS = table("customers", "customer_id", resource_type="source")
REF = ref("customers", "orders", "customer_id", "customer_id", kind="1n")


def colors_of(tables: list, edges: list[tuple[str, str]]) -> dict[str, str]:
    layout = ErdLayout()
    return layout.get_colors(layout.get_components(tables, layout.get_neighbours(edges)), edges)


class TestErdLayout:
    @pytest.mark.parametrize(
        "item, expected",
        [(table("x" * 40, "c" * 50), 32 + int(61 * 6.5)), (table("x" * 40), 32 + 360), (table("x"), 200)],
        ids=["widest row", "title", "minimum"],
    )
    def test_width_fits_content(self, item, expected):
        assert ErdLayout().get_width(item) == expected

    def test_layout_ranks_children_right_and_grids_unrelated_tables_below(self):
        lonely = table("lonely")
        refs = [REF, ref("orders", "customers", "x", "y"), ref("orders", "orders", "x", "y")]
        layout = ErdLayout().get_layout([ORDERS, CUSTOMERS, lonely], refs)
        assert layout["lonely"].x == 0
        assert layout["lonely"].y > layout["orders"].height

    def test_components_become_separate_bands_tallest_first(self):
        tables = [table("a", "c0"), table("b", "c0"), table("x", *(f"c{i}" for i in range(8))), table("y"), table("z")]
        layout = ErdLayout().get_layout(tables, [ref("x", "y"), ref("y", "z"), ref("a", "b")])
        assert (layout["x"].x, layout["x"].y) == (0, 0)
        band_xyz, band_ab = (
            [(box.x, box.y, box.x + box.width, box.y + box.height) for box in boxes]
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
        assert ErdLayout().get_ranks(edges)[name] == expected

    def test_cycles_do_not_inflate_ranks(self):
        ranks = ErdLayout().get_ranks([("a", "b"), ("b", "c"), ("c", "a"), ("c", "d")])
        assert ranks == {"a": 0, "b": 1, "c": 2, "d": 3}

    def test_short_bands_stack_into_columns_beside_the_tallest(self):
        band = ({}, 100.0, 50.0, 0.0)
        tall = ({}, 300.0, 400.0, 0.0)
        ordered, positions = ErdLayout().pack_bands([band, tall, band, band, band], 1000)
        assert ordered[0] is tall and positions[0] == (0, 0)
        assert positions[1:4] == [(420.0, 0.0), (420.0, 170.0), (420.0, 340.0)]
        assert positions[4] == (640.0, 0.0)

    def test_small_bands_share_a_shelf(self):
        tables = [table(n, "c0") for n in ("a", "b", "c", "d", "x", "y", "u", "v")]
        refs = [ref("a", "b"), ref("b", "c"), ref("c", "d"), ref("x", "y"), ref("u", "v")]
        layout = ErdLayout().get_layout(tables, refs)
        assert layout["x"].y == layout["u"].y > layout["a"].y
        assert layout["u"].x > layout["y"].x

    def test_only_very_tall_columns_wrap_keeping_order_and_balance(self):
        tall = [table(f"t{i}", "c0", "c1") for i in range(60)]
        wrapped = ErdLayout().wrap_columns([[table("hub", "c0")], tall, tall[:3]])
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
        assert ErdLayout().walk_lane(y, direction, [(90, 130)], taken) == expected

    def test_barycenter_ordering_uncrosses_edges(self):
        parents, children = [table("p1"), table("p2")], [table("c2"), table("c1")]
        neighbours = ErdLayout().get_neighbours([("p1", "c1"), ("p2", "c2"), ("p1", "lone")])
        ordered = ErdLayout().order_columns([parents, children], neighbours)
        assert [t.name for t in ordered[1]] == ["c1", "c2"]

    def test_isolated_tables_fill_the_shortest_grid_column(self):
        tables = [table("tall", *(f"c{i}" for i in range(10))), table("s1"), table("s2"), table("s3")]
        layout = ErdLayout().get_layout(tables, [])
        assert layout["s3"].x == layout["s1"].x != layout["tall"].x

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
        assert mix(color, base, amount) == expected

    def test_metrics_size_the_cards(self):
        roomy = ErdLayout(LayoutMetrics(row_pitch=30, row_top=60, row_bottom=20))
        assert roomy.get_height(ORDERS) == 60 + 30 * 3 + 20
        assert roomy.get_layout([ORDERS], [])["orders"].rows["customer_id"] == 60 + 30 + 14 / 2


class TestPinning:
    def test_pinned_tables_stay_and_new_ones_go_below_as_a_block(self):
        lonely = table("lonely", "c0")
        layout = ErdLayout().get_layout([ORDERS, CUSTOMERS, lonely], [REF], pinned={"orders": (900.0, 40.0)})

        assert (layout["orders"].x, layout["orders"].y) == (900.0, 40.0)
        assert layout["orders"].rows["customer_id"] == 40.0 + 49 + 20 + 7
        below = 40.0 + layout["orders"].height + 120
        assert min(layout[name].y for name in ("customers", "lonely")) == below
        assert min(layout[name].x for name in ("customers", "lonely")) == 900.0

    def test_unknown_pins_change_nothing(self):
        fresh = ErdLayout().get_layout([ORDERS, CUSTOMERS], [REF])
        pinned = ErdLayout().get_layout([ORDERS, CUSTOMERS], [REF], pinned={"gone": (5.0, 5.0)})
        assert pinned == fresh

    def test_all_pinned_leaves_nothing_to_move_below(self):
        layout = ErdLayout().get_layout(
            [ORDERS, CUSTOMERS], [REF], pinned={"orders": (0.0, 0.0), "customers": (500.0, 0.0)}
        )
        assert (layout["customers"].x, layout["orders"].x) == (500.0, 0.0)

    @pytest.mark.parametrize(
        "pinned, routed",
        [({}, True), ({"orders": (900.0, 900.0)}, False), ({"orders": (0.0, 0.0), "customers": (0.0, 0.0)}, False)],
        ids=["fresh", "one end pinned", "both pinned apart"],
    )
    def test_routes_survive_only_between_cards_that_moved_together(self, pinned, routed):
        engine = ErdLayout()
        layout = engine.get_layout([ORDERS, CUSTOMERS], [REF], pinned=pinned)
        parent, child = layout["customers"], layout["orders"]
        route = engine.get_route(parent, child, "customer_id", "customer_id", parent.channels.get("customer_id"))
        assert bool(route) is routed


class TestTableBox:
    def test_shift_moves_everything_and_records_the_offset(self):
        box = TableBox(
            id=table_id("t"), x=0, y=0, width=10, height=10, columns={}, rows={"c": 5}, gutter_x=10, column=0
        )
        box.channels, box.corridors, box.inlets = {"c": 20}, {"c": 30}, {("c", 1): 40}
        box.shift(1, 2)
        assert (box.x, box.y, box.gutter_x, box.rows, box.offset) == (1, 2, 11, {"c": 7}, (1, 2))
        assert (box.channels, box.corridors, box.inlets) == ({"c": 21}, {"c": 32}, {("c", 1): 41})
