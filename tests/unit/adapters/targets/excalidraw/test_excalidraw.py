import json

import pytest

from dbterd.adapters.targets.excalidraw import ExcalidrawAdapter
from tests.unit.adapters.targets.drawio.factories import column_id, edge_ids, ref, table, table_id


ORDERS = table("orders", "order_id", "customer_id", types=("unknown",))
CUSTOMERS = table("customers", "customer_id", resource_type="source")
REF = ref("customers", "orders", "customer_id", "customer_id", kind="1n", label="places")


def scene(tables, refs, **kwargs) -> dict:
    return json.loads(ExcalidrawAdapter().build_erd(tables, refs, **kwargs))


def by_id(data: dict) -> dict[str, dict]:
    return {element["id"]: element for element in data["elements"]}


def test_build_erd():
    data = scene([ORDERS, CUSTOMERS], [REF])
    elements = by_id(data)
    card, arrow = elements[table_id("orders")], elements[edge_ids(REF)[0]]
    row = column_id("orders", "customer_id")

    assert (data["type"], data["version"], data["files"]) == ("excalidraw", 2, {})
    assert elements[f"{table_id('customers')}-tag"]["text"] == "SOURCE"
    assert elements[row]["text"] == "→ customer_id"
    assert elements[column_id("orders", "order_id")]["text"] == "# order_id"
    assert f"{column_id('orders', 'attr_0')}-t" not in elements
    assert all(f"{card['id']}-g" in elements[i]["groupIds"] for i in (row, f"{table_id('orders')}-h"))
    assert {"id": arrow["id"], "type": "arrow"} in card["boundElements"]
    assert arrow["startBinding"]["elementId"] == table_id("customers")
    assert arrow["endBinding"]["elementId"] == card["id"]
    assert (arrow["startArrowhead"], arrow["endArrowhead"]) == ("crowfoot_many", "crowfoot_one")
    assert arrow["y"] + arrow["points"][-1][1] == elements[row]["y"] + elements[row]["height"] / 2
    assert elements[f"{arrow['id']}-label"]["containerId"] == arrow["id"]


@pytest.mark.parametrize(
    "parent_x, child_x, expected_start, expected_end",
    [(0, 500, "right", "left"), (500, 0, "left", "right"), (0, 50, "right", "right")],
    ids=["child right", "child left", "overlapping"],
)
def test_points_leave_and_enter_on_the_facing_sides(parent_x, child_x, expected_start, expected_end):
    layout = ExcalidrawAdapter.layout.get_layout([CUSTOMERS, ORDERS], [])
    layout["customers"].x, layout["orders"].x = parent_x, child_x
    parent, child = layout["customers"], layout["orders"]

    points = ExcalidrawAdapter().get_points(parent, child, "customer_id", "customer_id")

    side = {"left": lambda box: box.x, "right": lambda box: box.x + box.width}
    assert points[0][0] == side[expected_start](parent)
    assert points[-1][0] == side[expected_end](child)
    assert all(p[0] == q[0] or p[1] == q[1] for p, q in zip(points, points[1:]))


def test_relationship_to_missing_table_is_skipped():
    assert ExcalidrawAdapter().relationship_elements(REF, "r", {}) == []


@pytest.mark.parametrize("method, item", [("format_table", ORDERS), ("format_relationship", REF)])
def test_format_methods(method, item):
    layout = ExcalidrawAdapter.layout.get_layout([ORDERS, CUSTOMERS], [REF])
    assert json.loads(getattr(ExcalidrawAdapter(), method)(item, layout=layout))


def test_user_element_ids_get_a_neutral_seed():
    assert ExcalidrawAdapter().element("rectangle", "mine", (0, 0, 1, 1))["seed"] == 1


def test_unlabelled_relationship_is_a_bare_arrow():
    layout = ExcalidrawAdapter.layout.get_layout([ORDERS, CUSTOMERS], [])
    unlabelled = ref("customers", "orders", "customer_id", "customer_id")
    assert [e["type"] for e in ExcalidrawAdapter().relationship_elements(unlabelled, "r", layout)] == ["arrow"]
