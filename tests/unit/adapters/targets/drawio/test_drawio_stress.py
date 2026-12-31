"""Stress test for the drawio layout: a synthetic warehouse that hits every hard case at once.

Asserts layout invariants rather than a golden file, so layout tweaks don't churn fixtures
but regressions (overlaps, merged trunks, right-to-left edges) still fail.
"""

from itertools import pairwise
import random

import pytest

from dbterd.adapters.targets.drawio import DrawioAdapter
from dbterd.core.models import Ref, Table
from tests.unit.adapters.targets.drawio.factories import cells_by_id, geometry, ref, table


TYPES = ["int", "varchar", "date", "timestamp_ntz", "numeric(18,2)", "boolean", "timestamp without time zone"]
SALES_DIMS = ["date", "customer", "product", "store", "promotion", "currency", "channel"]
CHAIN = ["stg_ad_events", "int_ad_sessions", "int_ad_touchpoints", "int_attribution", "mart_attribution", "mart_roas"]
BACKWARD = "exitX=0;entryX=1;"
SELF_LOOP = "entryX=1;"


def make_table(rng: random.Random, name: str, keys: list[str], extra: int, resource: str = "model") -> Table:
    return table(name, *keys, types=tuple(rng.choice(TYPES) for _ in range(extra)), resource_type=resource)


def build_warehouse() -> tuple[list[Table], list[Ref]]:
    """71 tables, 47 relationships: snowflake + multi-fact star, a cycle, a self-reference, a lineage chain
    with skip edges, small islands, unrelated noise, and one ref to a table outside the selection."""
    rng = random.Random(7)
    tables: list[Table] = []
    refs: list[Ref] = []

    dims = {
        "dim_date": [],
        "dim_customer": ["country_key"],
        "dim_product": ["category_key"],
        "dim_store": ["region_key"],
        "dim_promotion": [],
        "dim_currency": [],
        "dim_channel": [],
        "dim_category": ["department_key"],
        "dim_department": [],
        "dim_region": ["country_key"],
        "dim_country": [],
    }
    for name, fks in dims.items():
        tables.append(make_table(rng, name, [f"{name[4:]}_key", *fks], rng.randint(2, 12)))
    refs += [
        ref("dim_category", "dim_product", "category_key", "category_key"),
        ref("dim_department", "dim_category", "department_key", "department_key"),
        ref("dim_region", "dim_store", "region_key", "region_key"),
        ref("dim_country", "dim_region", "country_key", "country_key"),
        ref("dim_country", "dim_customer", "country_key", "country_key"),
    ]
    tables.append(make_table(rng, "fct_sales", ["sales_key"] + [f"{d}_key" for d in SALES_DIMS], 9))
    refs += [ref(f"dim_{d}", "fct_sales", f"{d}_key", f"{d}_key") for d in SALES_DIMS]
    tables.append(make_table(rng, "fct_returns", ["return_key", "sales_key"] + [f"{d}_key" for d in SALES_DIMS[:4]], 5))
    refs.append(
        ref("fct_sales", "fct_returns", "sales_key", "sales_key", kind="11", label="returned_from_original_sale")
    )
    refs += [ref(f"dim_{d}", "fct_returns", f"{d}_key", f"{d}_key") for d in SALES_DIMS[:4]]
    tables.append(
        make_table(rng, "fct_inventory_snapshot", ["snapshot_key", "date_key", "product_key", "store_key"], 4)
    )
    refs += [ref(f"dim_{d}", "fct_inventory_snapshot", f"{d}_key", f"{d}_key") for d in ("date", "product", "store")]
    tables.append(make_table(rng, "agg_sales_daily", ["agg_key", "sales_key"], 6))
    refs.append(ref("fct_sales", "agg_sales_daily", "sales_key", "sales_key", kind="1n"))
    long_name = "agg_sales_monthly_by_region_and_channel_with_a_deliberately_long_name"
    tables.append(make_table(rng, long_name, ["agg_key", "daily_key"], 3))
    refs.append(ref("agg_sales_daily", long_name, "agg_key", "daily_key"))

    tables.append(make_table(rng, "dim_employee", ["employee_key", "manager_key", "hr_department_key", "job_key"], 14))
    tables.append(make_table(rng, "dim_hr_department", ["hr_department_key", "head_employee_key"], 3))
    tables.append(make_table(rng, "dim_job", ["job_key"], 4))
    refs += [
        ref("dim_employee", "dim_employee", "employee_key", "manager_key", label="reports_to"),
        ref("dim_hr_department", "dim_employee", "hr_department_key", "hr_department_key"),
        ref(
            "dim_employee", "dim_hr_department", "employee_key", "head_employee_key", kind="01", label="department_head"
        ),
        ref("dim_job", "dim_employee", "job_key", "job_key"),
    ]
    for fact in ("fct_payroll", "fct_timesheet", "fct_performance_review"):
        tables.append(make_table(rng, fact, [f"{fact[4:]}_key", "employee_key", "job_key"], rng.randint(3, 9)))
        refs += [
            ref("dim_employee", fact, "employee_key", "employee_key"),
            ref("dim_job", fact, "job_key", "job_key", kind="0n"),
        ]

    tables += [make_table(rng, name, [f"{name}_id", "parent_id"], rng.randint(2, 7)) for name in CHAIN]
    refs += [ref(parent, child, f"{parent}_id", "parent_id") for parent, child in pairwise(CHAIN)]
    tables.append(make_table(rng, "dim_campaign", ["campaign_id"], 5))
    refs += [
        ref("dim_campaign", "mart_roas", "campaign_id", "parent_id", kind="nn", label="spend_by_campaign"),
        ref("stg_ad_events", "mart_attribution", "stg_ad_events_id", "parent_id"),
    ]

    for i in range(5):
        tables.append(make_table(rng, f"island_{i}_parent", [f"island_{i}_id"], rng.randint(1, 5)))
        tables.append(make_table(rng, f"island_{i}_child", ["child_id", f"island_{i}_id"], rng.randint(1, 5)))
        refs.append(ref(f"island_{i}_parent", f"island_{i}_child", f"island_{i}_id", f"island_{i}_id"))
        if i % 2:
            tables.append(make_table(rng, f"island_{i}_grandchild", ["gc_id", "child_id"], 2))
            refs.append(ref(f"island_{i}_child", f"island_{i}_grandchild", "child_id", "child_id"))

    for i in range(30):
        name = f"seed_{i:02d}" if i % 3 else f"source.raw_system_{i:02d}.very_wide_landing_table"
        tables.append(make_table(rng, name, [f"id_{i}"], rng.randint(0, 40), "seed" if i % 3 else "source"))
    refs.append(ref("not_selected_table", "fct_sales", "x", "sales_key"))

    rng.shuffle(tables)
    return tables, refs


@pytest.fixture(scope="module")
def diagram() -> dict:
    tables, refs = build_warehouse()
    xml = DrawioAdapter().build_erd(tables, refs)
    cells = cells_by_id(xml)
    boxes = {
        cell.get("value"): geometry(cell) for cell in cells.values() if cell.get("parent") == "1" and cell.get("vertex")
    }
    edges = [cell for cell in cells.values() if cell.get("edge")]
    return {"xml": xml, "cells": cells, "boxes": boxes, "edges": edges, "tables": tables, "refs": refs}


class TestDrawioStress:
    def test_every_drawable_relationship_is_wired_to_existing_cells(self, diagram):
        assert len(diagram["boxes"]) == len(diagram["tables"]) == 71
        assert len(diagram["edges"]) == len(diagram["refs"]) - 1
        for edge in diagram["edges"]:
            assert {edge.get("source"), edge.get("target")} <= diagram["cells"].keys()

    def test_no_tables_overlap(self, diagram):
        boxes = sorted(diagram["boxes"].values())
        for i, (x1, y1, w1, h1) in enumerate(boxes):
            for x2, y2, _, h2 in boxes[i + 1 :]:
                if x2 >= x1 + w1:
                    break
                assert y2 >= y1 + h1 or y1 >= y2 + h2

    def test_forward_edges_run_left_to_right(self, diagram):
        cells, forward = diagram["cells"], 0
        for edge in diagram["edges"]:
            if edge.get("style").endswith((BACKWARD, SELF_LOOP)):
                continue
            source, target = (cells[cells[edge.get(end)].get("parent")] for end in ("source", "target"))
            assert geometry(source)[0] + geometry(source)[2] < geometry(target)[0]
            forward += 1
        assert forward == len(diagram["edges"]) - 2

    def test_routed_edges_never_pass_behind_a_card(self, diagram):
        cells, boxes = diagram["cells"], diagram["boxes"]
        routed = 0
        for edge in diagram["edges"]:
            points = [(float(p.get("x")), float(p.get("y"))) for p in edge.findall("mxGeometry/Array/mxPoint")]
            parent, child = (cells[cells[edge.get(end)].get("parent")].get("value") for end in ("source", "target"))
            if edge.get("style").endswith(SELF_LOOP) or len(points) < 2:
                continue
            routed += 1
            ends = {parent, child}
            parent_right, child_left = boxes[parent][0] + boxes[parent][2], boxes[child][0]
            path = [(parent_right, points[0][1]), *points, (child_left, points[-1][1])]
            for (x1, y1), (x2, y2) in pairwise(path):
                for name, (bx, by, bw, bh) in boxes.items():
                    if name in ends:
                        continue
                    crosses_x = min(x1, x2) < bx + bw and max(x1, x2) > bx
                    crosses_y = min(y1, y2) < by + bh and max(y1, y2) > by
                    assert not (crosses_x and crosses_y), f"{edge.get('id')} passes behind {name}"
        assert routed > 30

    def test_cycle_and_self_reference_each_get_one_special_edge(self, diagram):
        styles = [edge.get("style") for edge in diagram["edges"]]
        assert sum(style.endswith(BACKWARD) for style in styles) == 1
        assert sum(style.endswith(SELF_LOOP) and not style.endswith(BACKWARD) for style in styles) == 1

    def test_distinct_parent_rows_never_share_a_channel_segment(self, diagram):
        segments: dict[str, list[tuple[str, float, float]]] = {}
        for edge in diagram["edges"]:
            points = edge.findall("mxGeometry/Array/mxPoint")
            if points and not edge.get("style").endswith(SELF_LOOP):
                ys = sorted(float(point.get("y")) for point in points)
                segments.setdefault(points[0].get("x"), []).append((edge.get("source"), ys[0], ys[1]))
        assert len(segments) > 10
        for runs in segments.values():
            for i, (source1, top1, bottom1) in enumerate(runs):
                for source2, top2, bottom2 in runs[i + 1 :]:
                    assert source1 == source2 or bottom1 < top2 or bottom2 < top1

    def test_parents_sit_next_to_their_nearest_child(self, diagram):
        layout = DrawioAdapter.layout
        ranks = layout.get_ranks(layout.get_edges(diagram["tables"], diagram["refs"]))
        assert ranks["dim_customer"] == ranks["fct_sales"] - 1

    def test_small_groups_share_a_shelf(self, diagram):
        lefts = {diagram["boxes"][f"island_{i}_parent"][0] for i in range(5)}
        assert len(lefts) > 1

    def test_subject_areas_get_distinct_colors_and_unrelated_tables_stay_neutral(self, diagram):
        stroke = {
            cell.get("value"): cell.get("style").split("strokeColor=")[1].split(";")[0]
            for cell in diagram["cells"].values()
            if cell.get("parent") == "1" and cell.get("vertex")
        }
        assert len({stroke["fct_sales"], stroke["dim_employee"], stroke["mart_roas"], stroke["seed_01"]}) == 4
        assert stroke["seed_01"] == "#2d3142"

    def test_output_is_deterministic(self, diagram):
        tables, refs = build_warehouse()
        assert DrawioAdapter().build_erd(tables, refs) == diagram["xml"]
