"""Stable element ids, derived from names so the same table keeps its id from one run to the next."""

from collections import Counter
import hashlib

from dbterd.core.models import Ref


ID_PREFIX = "dbterd-"


def _stable_id(*parts: str) -> str:
    """Derive an id from names: same names, same id."""
    digest = hashlib.blake2b("\x1f".join(parts).encode("utf-8"), digest_size=5).hexdigest()
    return f"{ID_PREFIX}{digest}"


def table_id(table_name: str) -> str:
    """The id of a table's card."""
    return _stable_id("t", table_name)


def column_id(table_name: str, column_name: str) -> str:
    """The id of a table's column row."""
    return _stable_id("c", table_name, column_name)


def edge_ids(relationships: list[Ref]) -> list[str]:
    """Return one stable id per relationship, suffixed when two relationships share tables and columns."""
    seen: Counter[str] = Counter()
    ids = []
    for ref in relationships:
        edge_id = _stable_id("r", *ref.table_map, *ref.column_map[0], "|", *ref.column_map[1])
        seen[edge_id] += 1
        ids.append(edge_id if seen[edge_id] == 1 else f"{edge_id}-{seen[edge_id]}")
    return ids
