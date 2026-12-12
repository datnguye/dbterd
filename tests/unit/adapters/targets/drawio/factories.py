"""Shared builders for drawio target tests."""

from xml.etree import ElementTree as ET

from dbterd.adapters.targets.drawio import DrawioAdapter
from dbterd.core.models import Column, Ref, Table


def table(name: str, *keys: str, types: tuple[str, ...] = (), resource_type: str = "model") -> Table:
    """A table whose first key is the primary key, then one `attr_<i>` column per extra type."""
    columns = [Column(name=key, data_type="int", is_primary_key=i == 0) for i, key in enumerate(keys)]
    columns += [Column(name=f"attr_{i}", data_type=data_type) for i, data_type in enumerate(types)]
    return Table(name=name, database="db", schema="s", columns=columns, resource_type=resource_type)


def ref(
    parent: str, child: str, parent_column: str = "c0", child_column: str = "c0", *, kind: str = "n1", label=None
) -> Ref:
    """A relationship from parent.parent_column to child.child_column."""
    return Ref(f"{parent}-{child}-{child_column}", (parent, child), ([parent_column], [child_column]), kind, label)


def cells_by_id(xml: str) -> dict[str, ET.Element]:
    """Index every mxCell of a draw.io document by id."""
    return {cell.get("id"): cell for cell in ET.fromstring(xml).iter("mxCell")}


def geometry(cell: ET.Element) -> tuple[float, float, float, float]:
    """Return a vertex's (x, y, width, height)."""
    box = cell.find("mxGeometry")
    return tuple(float(box.get(key)) for key in ("x", "y", "width", "height"))


def table_id(name: str) -> str:
    """The stable id of a table's container cell."""
    return DrawioAdapter.stable_id("t", name)


def column_id(table_name: str, column: str) -> str:
    """The stable id of a table row."""
    return DrawioAdapter.stable_id("c", table_name, column)


def edge_ids(*refs: Ref) -> list[str]:
    """The stable ids of relationship edges, in order."""
    return DrawioAdapter().get_edge_ids(list(refs))
