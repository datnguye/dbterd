from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from types import SimpleNamespace
from typing import ClassVar
from unittest import mock

import pytest

from dbterd.adapters.algos.model_contract import (
    ModelContractAlgo,
    _extract_pk_column_names,
    _get_relationship_type,
    _resolve_ref_to_node_id,
    _resolve_to_node_id,
)
from dbterd.core.models import Column, Ref, Table
from tests.unit.adapters.algos import (
    ConstraintType,
    DummyManifestNoConstraintsAttr,
    DummyManifestWithColumnLevelConstraints,
    DummyManifestWithModelLevelConstraints,
    ManifestNodeColumnWithConstraints,
    ManifestNodeConstraint,
    ManifestNodeWithConstraints,
    dependency_chain_tables,
)


class TestResolveToNodeId:
    @dataclass
    class _Node:
        relation_name: str

    NODES: ClassVar[dict] = {
        "model.pkg.customers": _Node(relation_name="db.public.customers"),
        "model.pkg.orders": _Node(relation_name="db.public.orders"),
        "model.other_pkg.customers": _Node(relation_name="db.other.customers"),
        "seed.pkg.raw_data": _Node(relation_name="db.public.raw_data"),
    }

    @pytest.mark.parametrize(
        "to_str, expected",
        [
            # Rendered relation names (a built manifest).
            ("db.public.customers", "model.pkg.customers"),
            ("db.public.orders", "model.pkg.orders"),
            ("db.other.customers", "model.other_pkg.customers"),
            ("db.nonexistent.table", None),
            ("", None),
            # An unrendered ref(...) is delegated to _resolve_ref_to_node_id (covered
            # exhaustively in test_resolve_ref_to_node_id); one case proves the fallback.
            ("ref('orders')", "model.pkg.orders"),
        ],
    )
    def test_resolve_to_node_id(self, to_str, expected):
        result = _resolve_to_node_id(to_str, self.NODES)
        assert result == expected

    @pytest.mark.parametrize(
        "to_str, expected",
        [
            ("ref('orders')", "model.pkg.orders"),
            ('ref("orders")', "model.pkg.orders"),
            ("ref('pkg', 'orders')", "model.pkg.orders"),
            ('ref("pkg", "orders")', "model.pkg.orders"),
            ("ref('nonexistent')", None),
            ("db.public.orders", None),  # not a ref() expression
            ("", None),
        ],
    )
    def test_resolve_ref_to_node_id(self, to_str, expected):
        assert _resolve_ref_to_node_id(to_str, self.NODES) == expected

    def test_model_takes_priority_over_seed(self):
        """When relation_name matches both a model and another resource, model wins."""

        @dataclass
        class _Node:
            relation_name: str

        nodes = {
            "seed.pkg.raw": _Node(relation_name="db.public.raw"),
            "model.pkg.raw": _Node(relation_name="db.public.raw"),
        }
        assert _resolve_to_node_id("db.public.raw", nodes) == "model.pkg.raw"


class TestGetRelationshipType:
    @pytest.mark.parametrize(
        "meta_value, expected",
        [
            ("zero-to-many", "0n"),
            ("zero-to-one", "01"),
            ("one-to-one", "11"),
            ("many-to-many", "nn"),
            ("one-to-many", "1n"),
            ("many-to-one", "n1"),
            ("--irrelevant--", "n1"),
            ("", "n1"),
        ],
    )
    def test_get_relationship_type(self, meta_value, expected):
        assert _get_relationship_type(meta_value) == expected


class TestExtractPkColumnNames:
    def test_model_level_pk(self):
        """Model-level primary_key constraint columns are extracted."""
        node = ManifestNodeWithConstraints(
            columns={},
            constraints=[
                ManifestNodeConstraint(
                    type=ConstraintType("primary_key"),
                    columns=["id", "tenant_id"],
                ),
            ],
        )
        assert _extract_pk_column_names(node) == ["id", "tenant_id"]

    def test_column_level_pk(self):
        """Column-level primary_key constraints are extracted."""
        node = ManifestNodeWithConstraints(
            columns={
                "id": ManifestNodeColumnWithConstraints(
                    name="id",
                    constraints=[ManifestNodeConstraint(type=ConstraintType("primary_key"))],
                ),
            },
        )
        assert _extract_pk_column_names(node) == ["id"]

    def test_no_pk(self):
        """Node with no PK constraints returns empty list."""
        node = ManifestNodeWithConstraints(
            columns={
                "name": ManifestNodeColumnWithConstraints(
                    name="name",
                    constraints=[ManifestNodeConstraint(type=ConstraintType("not_null"))],
                ),
                "empty_col": ManifestNodeColumnWithConstraints(name="empty_col", constraints=[]),
            },
        )
        assert _extract_pk_column_names(node) == []

    def test_node_without_constraints_attr(self):
        """Node without constraints attribute returns empty list."""

        class _Node:
            pass

        assert _extract_pk_column_names(_Node()) == []

    def test_model_level_pk_ignores_non_pk(self):
        """Only primary_key model-level constraints are included."""
        node = ManifestNodeWithConstraints(
            columns={},
            constraints=[
                ManifestNodeConstraint(type=ConstraintType("unique"), columns=["email"]),
                ManifestNodeConstraint(type=ConstraintType("primary_key"), columns=["id"]),
            ],
        )
        assert _extract_pk_column_names(node) == ["id"]


class TestEnrichTablesWithPkInfo:
    def test_marks_pk_columns(self):
        """Columns matching PK constraints have is_primary_key set to True."""
        table = Table(
            name="orders",
            node_name="model.pkg.orders",
            database="db",
            schema="public",
            columns=[
                Column(name="id"),
                Column(name="name"),
            ],
        )

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "id": ManifestNodeColumnWithConstraints(
                            name="id",
                            constraints=[ManifestNodeConstraint(type=ConstraintType("primary_key"))],
                        ),
                    },
                ),
            }

        algo = ModelContractAlgo()
        enriched = algo._enrich_tables_with_pk_info(tables=[table], manifest=_Manifest())
        id_col = next(c for c in enriched[0].columns if c.name == "id")
        name_col = next(c for c in enriched[0].columns if c.name == "name")
        assert id_col.is_primary_key is True
        assert name_col.is_primary_key is False

    def test_no_nodes_attr(self):
        """Manifest without nodes attribute returns tables unchanged."""

        class _Manifest:
            pass

        table = Table(
            name="t1",
            node_name="model.pkg.t1",
            database="db",
            schema="public",
            columns=[Column(name="id")],
        )
        algo = ModelContractAlgo()
        result = algo._enrich_tables_with_pk_info(tables=[table], manifest=_Manifest())
        assert result[0].columns[0].is_primary_key is False

    def test_table_without_matching_node(self):
        """Table with no matching manifest node is left unchanged."""
        table = Table(
            name="orphan",
            node_name="model.pkg.orphan",
            database="db",
            schema="public",
            columns=[Column(name="id")],
        )

        class _Manifest:
            nodes: ClassVar[dict] = {}

        algo = ModelContractAlgo()
        result = algo._enrich_tables_with_pk_info(tables=[table], manifest=_Manifest())
        assert result[0].columns[0].is_primary_key is False


class _CountingNodes(Mapping):
    """A read-only mapping like a lazily read manifest's, which parses on every lookup."""

    def __init__(self, nodes):
        self._nodes = nodes
        self.lookups = Counter()

    def __getitem__(self, key):
        self.lookups[key] += 1
        return self._nodes[key]

    def __iter__(self):
        return iter(self._nodes)

    def __len__(self):
        return len(self._nodes)


class TestAlgoModelContract:
    @pytest.mark.parametrize(
        "call",
        [
            lambda algo, manifest: algo.get_relationships(manifest=manifest),
            lambda algo, manifest: algo.find_related_nodes_by_id(manifest=manifest, node_unique_id="model.pkg.orders"),
        ],
    )
    def test_each_node_is_looked_up_once(self, call):
        manifest = SimpleNamespace(nodes=_CountingNodes(DummyManifestWithColumnLevelConstraints().nodes))
        assert call(ModelContractAlgo(), manifest)
        assert max(manifest.nodes.lookups.values()) == 1

    def test_get_relationships_column_level_fk(self):
        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=DummyManifestWithColumnLevelConstraints())
        assert len(refs) == 2
        assert (
            Ref(
                name="fk_orders_customer_id",  # constraint name used as Ref name
                table_map=["model.pkg.customers", "model.pkg.orders"],
                column_map=(["id"], ["customer_id"]),
                type="n1",
            )
            in refs
        )
        assert (
            Ref(
                name="fk_orders_product_id",  # constraint name used as Ref name
                table_map=["model.pkg.products", "model.pkg.orders"],
                column_map=(["id"], ["product_id"]),
                type="n1",
            )
            in refs
        )

    def test_get_relationships_model_level_fk(self):
        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=DummyManifestWithModelLevelConstraints())
        assert (
            Ref(
                name="fk_orders_customer_id",  # constraint name used as Ref name
                table_map=["model.pkg.customers", "model.pkg.orders"],
                column_map=(["id"], ["customer_id"]),
                type="n1",
            )
            in refs
        )

    def test_get_relationships_model_level_composite_fk(self):
        """Model-level composite FK produces a single Ref with all columns."""
        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=DummyManifestWithModelLevelConstraints())
        assert (
            Ref(
                name="fk_orders_department",  # constraint name used as Ref name
                table_map=["model.pkg.departments", "model.pkg.orders"],
                column_map=(["org_id", "dept_id"], ["org_id", "dept_id"]),
                type="n1",
            )
            in refs
        )

    def test_get_relationships_non_fk_ignored(self):
        """Nodes with only primary_key/not_null/unique constraints produce no refs."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.t1": ManifestNodeWithConstraints(
                    columns={
                        "id": ManifestNodeColumnWithConstraints(
                            name="id",
                            constraints=[
                                ManifestNodeConstraint(type=ConstraintType("primary_key")),
                                ManifestNodeConstraint(type=ConstraintType("not_null")),
                                ManifestNodeConstraint(type=ConstraintType("unique")),
                            ],
                        ),
                    },
                ),
            }

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_get_relationships_fk_without_to(self):
        """FK constraint without `to` field (pre-v12) is skipped."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.t1": ManifestNodeWithConstraints(
                    columns={
                        "fk_col": ManifestNodeColumnWithConstraints(
                            name="fk_col",
                            constraints=[
                                ManifestNodeConstraint(type=ConstraintType("foreign_key"), to=None),
                            ],
                        ),
                    },
                ),
            }

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_get_relationships_no_constraints_attr(self):
        """Nodes from older manifests without constraints attr produce no refs."""
        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=DummyManifestNoConstraintsAttr()) == []

    def test_get_relationships_empty_manifest(self):
        class _Manifest:
            nodes: ClassVar[dict] = {}

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_get_relationships_no_nodes_attr(self):
        class _Manifest:
            pass

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_get_relationships_skips_non_model_nodes(self):
        class _Manifest:
            nodes: ClassVar[dict] = {
                "seed.pkg.raw_data": ManifestNodeWithConstraints(columns={}),
                "test.pkg.some_test": ManifestNodeWithConstraints(columns={}),
                "snapshot.pkg.snap1": ManifestNodeWithConstraints(columns={}),
            }

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_get_relationships_unresolvable_ref(self):
        """FK with ref to a deleted/nonexistent model is skipped."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.t1": ManifestNodeWithConstraints(
                    columns={
                        "fk_col": ManifestNodeColumnWithConstraints(
                            name="fk_col",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    to="db.public.deleted_model",
                                    to_columns=["id"],
                                ),
                            ],
                        ),
                    },
                ),
            }

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_get_relationships_fk_without_to_columns(self):
        """FK with to but no to_columns falls back to from column name."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "customer_id": ManifestNodeColumnWithConstraints(
                            name="customer_id",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    to="db.public.customers",
                                    to_columns=None,
                                ),
                            ],
                        ),
                    },
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].column_map == (["customer_id"], ["customer_id"])

    def test_get_relationships_fk_with_multiple_to_columns(self):
        """Column-level FK with multiple to_columns generates one Ref per to_column."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "fk_col": ManifestNodeColumnWithConstraints(
                            name="fk_col",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    to="db.public.locations",
                                    to_columns=["city_id", "country_id"],
                                ),
                            ],
                        ),
                    },
                ),
                "model.pkg.locations": ManifestNodeWithConstraints(columns={}, relation_name="db.public.locations"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 2
        assert refs[0].column_map == (["city_id"], ["fk_col"])
        assert refs[1].column_map == (["country_id"], ["fk_col"])

    def test_get_relationships_self_referential(self):
        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.employee": ManifestNodeWithConstraints(
                    relation_name="db.public.employee",
                    columns={
                        "manager_id": ManifestNodeColumnWithConstraints(
                            name="manager_id",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    to="db.public.employee",
                                    to_columns=["id"],
                                ),
                            ],
                        ),
                    },
                ),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].table_map == ["model.pkg.employee", "model.pkg.employee"]

    def test_get_relationships_with_relationship_type(self):
        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "customer_id": ManifestNodeColumnWithConstraints(
                            name="customer_id",
                            meta={"relationship_type": "one-to-one"},
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    to="db.public.customers",
                                    to_columns=["id"],
                                ),
                            ],
                        ),
                    },
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].type == "11"

    def test_get_relationships_model_level_fk_no_columns(self):
        """Model-level FK without columns field is skipped."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            to="db.public.customers",
                            to_columns=["id"],
                            columns=None,
                        ),
                    ],
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_get_relationships_model_level_fk_no_to_columns(self):
        """Model-level FK without to_columns falls back to columns."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            to="db.public.customers",
                            to_columns=None,
                            columns=["customer_id"],
                        ),
                    ],
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].column_map == (["customer_id"], ["customer_id"])

    def test_get_relationships_model_level_with_relationship_type(self):
        """Model-level meta.relationship_type is ignored (not supported), defaults to n1."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={},
                    meta={"relationship_type": "one-to-many"},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            to="db.public.customers",
                            to_columns=["id"],
                            columns=["customer_id"],
                        ),
                    ],
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].type == "n1"

    def test_get_relationships_model_level_relationship_types_dict_by_constraint_name(self):
        """Node meta relationship_types dict keyed by constraint name is used as relationship type."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={},
                    meta={"relationship_types": {"fk_orders_customer": "one-to-one"}},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            name="fk_orders_customer",
                            to="db.public.customers",
                            to_columns=["id"],
                            columns=["customer_id"],
                        ),
                    ],
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].type == "11"

    def test_get_relationships_column_level_constraint_name_as_ref_name(self):
        """Column-level FK uses constraint name as Ref.name when available."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "customer_id": ManifestNodeColumnWithConstraints(
                            name="customer_id",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    name="fk_orders_customer",
                                    to="db.public.customers",
                                    to_columns=["id"],
                                ),
                            ],
                        ),
                    },
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].name == "fk_orders_customer"

    def test_get_relationships_column_level_fallback_to_node_name_when_no_constraint_name(self):
        """Column-level FK without constraint name falls back to node_name as Ref.name."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "customer_id": ManifestNodeColumnWithConstraints(
                            name="customer_id",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    to="db.public.customers",
                                    to_columns=["id"],
                                ),
                            ],
                        ),
                    },
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].name == "model.pkg.orders"

    def test_get_relationships_column_level_no_relationship_label_without_labels_dict(self):
        """Column-level FK with no node meta relationship_labels dict yields None relationship_label."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "customer_id": ManifestNodeColumnWithConstraints(
                            name="customer_id",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    name="fk_orders_customer",
                                    to="db.public.customers",
                                    to_columns=["id"],
                                ),
                            ],
                        ),
                    },
                    meta={},
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].name == "fk_orders_customer"
        assert refs[0].relationship_label is None

    def test_get_relationships_column_level_relationship_labels_dict_by_constraint_name(self):
        """Node meta relationship_labels dict keyed by constraint name is used as Ref.relationship_label for column-level FKs."""  # noqa: E501

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "customer_id": ManifestNodeColumnWithConstraints(
                            name="customer_id",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    name="fk_orders_customer",
                                    to="db.public.customers",
                                    to_columns=["id"],
                                ),
                            ],
                        ),
                    },
                    meta={"relationship_labels": {"fk_orders_customer": "order_placed_by_customer"}},
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].name == "fk_orders_customer"
        assert refs[0].relationship_label == "order_placed_by_customer"

    def test_get_relationships_model_level_constraint_name_as_ref_name(self):
        """Model-level FK uses constraint name as Ref.name when available."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            name="fk_orders_customer",
                            to="db.public.customers",
                            to_columns=["id"],
                            columns=["customer_id"],
                        ),
                    ],
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].name == "fk_orders_customer"

    def test_get_relationships_model_level_fallback_to_node_name_when_no_constraint_name(self):
        """Model-level FK without constraint name falls back to node_name as Ref.name."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            to="db.public.customers",
                            to_columns=["id"],
                            columns=["customer_id"],
                        ),
                    ],
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].name == "model.pkg.orders"

    def test_get_relationships_model_level_relationship_label_from_meta(self):
        """Node meta relationship_label is used as Ref.relationship_label."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={},
                    meta={"relationship_label": "placed_by"},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            name="fk_orders_customer",
                            to="db.public.customers",
                            to_columns=["id"],
                            columns=["customer_id"],
                        ),
                    ],
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].name == "fk_orders_customer"
        assert refs[0].relationship_label == "placed_by"

    def test_get_relationships_model_level_relationship_labels_dict_by_constraint_name(self):
        """Node meta relationship_labels dict keyed by constraint name is used as Ref.relationship_label."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={},
                    meta={"relationship_labels": {"fk_orders_customer": "order_to_customer_label"}},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            name="fk_orders_customer",
                            to="db.public.customers",
                            to_columns=["id"],
                            columns=["customer_id"],
                        ),
                    ],
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1
        assert refs[0].name == "fk_orders_customer"
        assert refs[0].relationship_label == "order_to_customer_label"

    def test_get_relationships_deduplication(self):
        """Duplicate FK constraints (same table_map + column_map) are deduplicated."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "customer_id": ManifestNodeColumnWithConstraints(
                            name="customer_id",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    to="db.public.customers",
                                    to_columns=["id"],
                                ),
                            ],
                        ),
                    },
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            to="db.public.customers",
                            to_columns=["id"],
                            columns=["customer_id"],
                        ),
                    ],
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        refs = algo.get_relationships(manifest=_Manifest())
        assert len(refs) == 1

    def test_get_relationships_column_with_empty_constraints(self):
        """Column with empty constraints list produces no refs."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.t1": ManifestNodeWithConstraints(
                    columns={
                        "col1": ManifestNodeColumnWithConstraints(name="col1", constraints=[]),
                    },
                ),
            }

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_parse_artifacts(self):
        with (
            mock.patch.object(ModelContractAlgo, "get_tables") as mock_get_tables,
            mock.patch.object(ModelContractAlgo, "get_relationships") as mock_get_relationships,
        ):
            mock_get_tables.return_value = []
            mock_get_relationships.return_value = []

            algo = ModelContractAlgo()
            algo.parse_artifacts(
                manifest="--manifest--",
                catalog="--catalog--",
                select=[],
                exclude=[],
                resource_type=["model"],
            )
            mock_get_tables.assert_called_once()
            mock_get_relationships.assert_called_once()

    def test_parse_artifacts_with_dependencies(self):
        """`with_dependencies` resolves through nodes the selection dropped."""
        with (
            mock.patch.object(ModelContractAlgo, "get_tables", return_value=dependency_chain_tables()),
            mock.patch.object(ModelContractAlgo, "get_relationships", return_value=[]),
        ):
            tables, _ = ModelContractAlgo().parse_artifacts(
                manifest="--manifest--",
                catalog="--catalog--",
                select=[],
                exclude=["model.p.stg"],
                resource_type=["model", "source"],
                with_dependencies=True,
            )
            assert {t.name: t.depends_on for t in tables} == {"src": [], "mart": ["src"]}

    def test_parse_metadata_not_supported(self):
        algo = ModelContractAlgo()
        result = algo.parse_metadata(data=[], select=[], exclude=[], resource_type=["model"])
        assert result == ([], [])

    def test_find_related_nodes_by_id_fk_source(self):
        algo = ModelContractAlgo()
        result = algo.find_related_nodes_by_id(
            manifest=DummyManifestWithColumnLevelConstraints(),
            node_unique_id="model.pkg.orders",
        )
        assert sorted(result) == sorted(["model.pkg.orders", "model.pkg.customers", "model.pkg.products"])

    def test_find_related_nodes_by_id_fk_target(self):
        algo = ModelContractAlgo()
        result = algo.find_related_nodes_by_id(
            manifest=DummyManifestWithColumnLevelConstraints(),
            node_unique_id="model.pkg.customers",
        )
        assert sorted(result) == sorted(["model.pkg.customers", "model.pkg.orders"])

    def test_find_related_nodes_by_id_no_match(self):
        algo = ModelContractAlgo()
        result = algo.find_related_nodes_by_id(
            manifest=DummyManifestWithColumnLevelConstraints(),
            node_unique_id="model.pkg.nonexistent",
        )
        assert result == ["model.pkg.nonexistent"]

    def test_find_related_nodes_by_id_metadata_type(self):
        algo = ModelContractAlgo()
        result = algo.find_related_nodes_by_id(
            manifest=DummyManifestWithColumnLevelConstraints(),
            node_unique_id="model.pkg.orders",
            type="metadata",
        )
        assert result == ["model.pkg.orders"]

    def test_find_related_nodes_by_id_no_nodes_attr(self):
        class _Manifest:
            pass

        algo = ModelContractAlgo()
        result = algo.find_related_nodes_by_id(manifest=_Manifest(), node_unique_id="model.pkg.orders")
        assert result == ["model.pkg.orders"]

    def test_find_related_nodes_by_id_model_level_constraints(self):
        algo = ModelContractAlgo()
        result = algo.find_related_nodes_by_id(
            manifest=DummyManifestWithModelLevelConstraints(),
            node_unique_id="model.pkg.orders",
        )
        assert "model.pkg.customers" in result
        assert "model.pkg.departments" in result

    def test_find_related_nodes_by_id_skips_non_model_nodes(self):
        class _Manifest:
            nodes: ClassVar[dict] = {
                "seed.pkg.raw": ManifestNodeWithConstraints(columns={}),
                "model.pkg.orders": ManifestNodeWithConstraints(
                    columns={
                        "customer_id": ManifestNodeColumnWithConstraints(
                            name="customer_id",
                            constraints=[
                                ManifestNodeConstraint(
                                    type=ConstraintType("foreign_key"),
                                    to="db.public.customers",
                                    to_columns=["id"],
                                ),
                            ],
                        ),
                    },
                ),
                "model.pkg.customers": ManifestNodeWithConstraints(columns={}, relation_name="db.public.customers"),
            }

        algo = ModelContractAlgo()
        result = algo.find_related_nodes_by_id(manifest=_Manifest(), node_unique_id="model.pkg.orders")
        assert sorted(result) == sorted(["model.pkg.orders", "model.pkg.customers"])

    def test_get_relationships_model_level_non_fk_ignored(self):
        """Model-level non-FK constraints are skipped."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.t1": ManifestNodeWithConstraints(
                    columns={},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("primary_key"),
                            columns=["id"],
                        ),
                        ManifestNodeConstraint(
                            type=ConstraintType("unique"),
                            columns=["email"],
                        ),
                    ],
                ),
            }

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_get_relationships_model_level_fk_without_to(self):
        """Model-level FK without `to` field is skipped."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.t1": ManifestNodeWithConstraints(
                    columns={},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            to=None,
                            columns=["fk_col"],
                        ),
                    ],
                ),
            }

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []

    def test_get_relationships_model_level_unresolvable_ref(self):
        """Model-level FK with unresolvable ref is skipped."""

        class _Manifest:
            nodes: ClassVar[dict] = {
                "model.pkg.t1": ManifestNodeWithConstraints(
                    columns={},
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            to="db.public.nonexistent",
                            to_columns=["id"],
                            columns=["fk_col"],
                        ),
                    ],
                ),
            }

        algo = ModelContractAlgo()
        assert algo.get_relationships(manifest=_Manifest()) == []
