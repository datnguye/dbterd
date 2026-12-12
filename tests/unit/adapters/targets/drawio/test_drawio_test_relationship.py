from dataclasses import replace

import pytest

from dbterd.adapters.targets.drawio import DrawioAdapter
from dbterd.core.layout.ids import column_id, edge_ids, table_id
from tests.unit.adapters.targets.drawio.factories import cells_by_id, geometry, ref, table


ORDERS = table("orders", "order_id", "customer_id", types=("text",))
CUSTOMERS = table("customers", "customer_id", resource_type="source")
REF = ref("customers", "orders", "customer_id", "customer_id", kind="1n")
T_ORDERS, T_CUSTOMERS, R_REF = table_id("orders"), table_id("customers"), edge_ids([REF])[0]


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
        assert (cells[edge_ids([unknown])[0]].get("source"), cells[edge_ids([unknown])[0]].get("target")) == (
            T_CUSTOMERS,
            T_ORDERS,
        )

    def test_skips_relationship_to_missing_table(self):
        assert R_REF not in cells_by_id(DrawioAdapter().build_erd([ORDERS], [REF]))

    def test_long_relationship_label_widens_gutter(self):
        labelled = ref("customers", "orders", "customer_id", "customer_id", label="x" * 40)
        cells = cells_by_id(DrawioAdapter().build_erd([ORDERS, CUSTOMERS], [labelled]))
        assert cells[edge_ids([labelled])[0]].get("value") == "x" * 40
        assert geometry(cells[T_ORDERS])[0] == geometry(cells[T_CUSTOMERS])[2] + 40 * 5 + 96

    def test_unknown_types_are_left_blank_and_do_not_widen_the_card(self):
        untyped = table("t", "c" * 40)
        untyped.columns[0].data_type = "unknown"
        cells = cells_by_id(DrawioAdapter().build_erd([untyped], []))
        assert cells[f"{column_id('t', 'c' * 40)}-t"].get("value") == ""
        assert DrawioAdapter.layout.get_width(untyped) == 32 + int(48 * 6.5)

    def test_self_reference_loops_on_the_right(self):
        loop = ref("p", "p", "c0", "c1")
        edge = cells_by_id(DrawioAdapter().build_erd([table("p", "c0", "c1")], [loop]))[edge_ids([loop])[0]]
        assert edge.get("style").endswith("entryX=1;")
        assert len(edge.findall("mxGeometry/Array/mxPoint")) == 2

    def test_cycle_draws_one_edge_backward_without_channel(self):
        tables = [table("p", "c0", "c1"), table("q", "c0", "c1")]
        refs = [ref("p", "q"), ref("q", "p", "c0", "c1")]
        cells = cells_by_id(DrawioAdapter().build_erd(tables, refs))
        backward = [cells[e] for e in edge_ids(refs) if cells[e].get("style").endswith("exitX=0;entryX=1;")]
        assert len(backward) == 1
        assert not backward[0].findall("mxGeometry/Array")

    def test_each_parent_row_gets_its_own_channel(self):
        tables = [table("p1", "c0", "c1"), table("p2", "c0"), table("child", "c0", "c1", "c2")]
        refs = [ref("p1", "child", "c0", "c0"), ref("p1", "child", "c0", "c1"), ref("p2", "child", "c0", "c2")]
        cells = cells_by_id(DrawioAdapter().build_erd(tables, refs))
        channel_x = [{p.get("x") for p in cells[edge].iter("mxPoint")} for edge in edge_ids(refs)]
        assert channel_x[0] == channel_x[1] != channel_x[2]
        assert all(len(xs) == 1 for xs in channel_x)

    @pytest.mark.parametrize(
        "color, stroke, header, tag",
        [("#1f6f7a", "#1f6f7a", "#d2e2e4", "#195962"), (None, "#2d3142", "#f4f4f6", "#4f5d75")],
        ids=["colored", "neutral"],
    )
    def test_color_tints_header_border_and_tag(self, color, stroke, header, tag):
        box = replace(DrawioAdapter.layout.get_layout([ORDERS], [])["orders"], color=color)
        container, tag_cell, *_ = DrawioAdapter().table_cells(ORDERS, box, set())
        assert f"strokeColor={stroke};" in container.get("style")
        assert f"fillColor={header};" in container.get("style")
        assert f"fontColor={tag};" in tag_cell.get("style")

    @pytest.mark.parametrize(
        "method, item, expected_id",
        [("format_table", ORDERS, f'{T_ORDERS}"'), ("format_relationship", REF, f'{R_REF}"')],
    )
    def test_format_methods(self, method, item, expected_id):
        layout = DrawioAdapter.layout.get_layout([ORDERS, CUSTOMERS], [])
        assert f'id="{expected_id}' in getattr(DrawioAdapter(), method)(item, layout=layout)
