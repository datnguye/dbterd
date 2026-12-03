from dataclasses import dataclass, field
from typing import ClassVar

from dbterd.core.models import Table


@dataclass
class DummyManifestV6:
    compiled_sql: str = "compiled_sql"


@dataclass
class DummyManifestV7:
    compiled_code: str = "compiled_code"


@dataclass
class DummyManifestError:
    raw_sql: str = "raw_sql"


@dataclass
class DummyManifestHasColumns:
    columns: ClassVar[dict[str, None]] = {"col1": None, "col2": None}
    database = "database_dummy"
    schema_ = "schema_dummy"

    def schema(self):
        return "bound-method-not-a-value"


@dataclass
class ManifestNodeTestMetaData:
    kwargs: dict
    name: str = "relationships"
    namespace: "str | None" = None


@dataclass
class ManifestNodeDependsOn:
    nodes: list = field(default_factory=list)


@dataclass
class ManifestNode:
    test_metadata: ManifestNodeTestMetaData
    meta: dict
    columns: dict
    raw_sql: str = ""
    database: str = ""
    schema_: str = ""
    depends_on: ManifestNodeDependsOn = field(default_factory=ManifestNodeDependsOn)
    description: str = ""
    config: "NodeConfig | None" = None


@dataclass
class SemanticModelEntityType:
    value: str


@dataclass
class SemanticModelEntity:
    name: str
    type: SemanticModelEntityType
    expr: str


@dataclass
class NodeConfig:
    meta: dict = field(default_factory=dict)
    enabled: bool = True


@dataclass
class SemanticModel:
    entities: list = field(default_factory=list)
    depends_on: ManifestNodeDependsOn = field(default_factory=ManifestNodeDependsOn)
    primary_entity: str = None
    config: NodeConfig = field(default_factory=NodeConfig)


@dataclass
class ManifestExposureNode:
    depends_on: ManifestNodeDependsOn


@dataclass
class ManifestNodeColumn:
    name: str
    data_type: str = "unknown"
    description: str = ""


@dataclass
class DummyManifestRel:
    semantic_models: ClassVar[dict[str, "SemanticModel"]] = {
        "semantic_model.dbt_resto.sm1": SemanticModel(
            entities=[SemanticModelEntity(name="id1", type=SemanticModelEntityType(value="primary"), expr=None)],
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table1"]),
            primary_entity=None,
        ),
        "semantic_model.dbt_resto.sm2": SemanticModel(
            entities=[
                SemanticModelEntity(
                    name="id1",
                    type=SemanticModelEntityType(value="foreign"),
                    expr="id2",
                )
            ],
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table2"]),
            primary_entity="id2",
        ),
        "semantic_model.dbt_resto.smx": SemanticModel(
            entities=[
                SemanticModelEntity(name="pkx", type=SemanticModelEntityType(value="primary"), expr=None),
                SemanticModelEntity(name="id1", type=SemanticModelEntityType(value="foreign"), expr="x"),
            ],
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.tablex"]),
            primary_entity=None,
        ),
    }
    nodes: ClassVar[dict[str, "ManifestNode"]] = {
        "test.dbt_resto.relationships_table1": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "f1", "field": "f2", "to": "ref('table2')"}),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table2", "model.dbt_resto.table1"]),
        ),
        "test.dbt_resto.relationships_table2": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "f1", "field": "f2", "to": "ref('table2')"}),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table2", "model.dbt_resto.table1"]),
        ),
        "test.dbt_resto.relationships_table3": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "f1", "field": "f2", "to": "ref('tabley')"}),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.tabley", "model.dbt_resto.tablex"]),
        ),
        "test.dbt_resto.relationships_tablex": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "x", "field": "y", "to": "ref('y')"}),
            meta={"ignore_in_erd": 1},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.y", "model.dbt_resto.x"]),
        ),
        "test.dbt_resto.foreign_key_table1": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(
                kwargs={
                    "column_name": "f1",
                    "pk_column_name": "f2",
                    "pk_table_name": "ref('table2')",
                },
                name="foreign_key",
                namespace="dbt_constraints",
            ),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table2", "model.dbt_resto.table1"]),
        ),
        "test.dbt_resto.relationships_table4": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(
                kwargs={"column_name": "f1", "field": "f2", "to": "ref('table-m2')"}
            ),
            meta={"relationship_type": "one-to-one"},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table-m2", "model.dbt_resto.table-m1"]),
        ),
        "test.dbt_resto.relationships_table1_reverse": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(
                kwargs={"column_name": "f1", "field": "f2", "to": "ref('table-r2')"}
            ),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table-r1", "model.dbt_resto.table-r2"]),
        ),
        "test.dbt_resto.relationships_table1_recursive": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "f1", "field": "f2", "to": "ref('table1')"}),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table1"]),
        ),
    }


@dataclass
class DummyManifestRelDisabled:
    """Relationship tests of disabled models: dbt keeps them with `config.enabled: false`
    and drops the disabled models from `depends_on.nodes`."""

    nodes: ClassVar[dict[str, "ManifestNode"]] = {
        "test.dbt_resto.relationships_enabled": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "f1", "field": "f2", "to": "ref('table2')"}),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table2", "model.dbt_resto.table1"]),
            config=NodeConfig(enabled=True),
        ),
        "test.dbt_resto.relationships_recursive": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "f1", "field": "f2", "to": "ref('table1')"}),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table1"]),
            config=NodeConfig(enabled=True),
        ),
        # the model owning the test is disabled: only the `to` model is left in `depends_on`
        "test.dbt_resto.relationships_disabled_one_parent": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "f1", "field": "f2", "to": "ref('table1')"}),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table1"]),
            config=NodeConfig(enabled=False),
        ),
        # both models are disabled: nothing is left in `depends_on`
        "test.dbt_resto.relationships_disabled_no_parent": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "f1", "field": "f2", "to": "ref('table9')"}),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=[]),
            config=NodeConfig(enabled=False),
        ),
        # no `config` and no parent (e.g. an older manifest): still must not raise
        "test.dbt_resto.relationships_no_config_no_parent": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={"column_name": "f1", "field": "f2", "to": "ref('table9')"}),
            meta={},
            columns={},
            depends_on=ManifestNodeDependsOn(nodes=[]),
        ),
    }


@dataclass
class DummyManifestTable:
    nodes: ClassVar[dict[str, "ManifestNode"]] = {
        "model.dbt_resto.table1": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={}),
            meta={},
            raw_sql="--raw_sql--",
            database="--database--",
            schema_="--schema--",
            columns={},
        ),
        "model.dbt_resto.table_dummy_columns": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={}),
            meta={},
            raw_sql="--raw_sql--",
            database="--database--",
            schema_="--schema--",
            columns={},
        ),
        "model.dbt_resto.table2": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={}),
            meta={},
            raw_sql="--raw_sql2--",
            database="--database2--",
            schema_="--schema2--",
            columns={
                "name2": ManifestNodeColumn(name="name2"),
                "name3": ManifestNodeColumn(name="name3"),
            },
        ),
    }
    sources: ClassVar[dict[str, "ManifestNode"]] = {
        "source.dummy.source_table": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={}),
            meta={},
            database="--database--",
            schema_="--schema--",
            columns={
                "name1": ManifestNodeColumn(name="name1"),
                "name2": ManifestNodeColumn(name="name2"),
            },
        ),
    }


@dataclass
class DummyManifestWithExposure:
    exposures: ClassVar[dict[str, "ManifestExposureNode"]] = {
        "exposure.dbt_resto.dummy": ManifestExposureNode(
            depends_on=ManifestNodeDependsOn(nodes=["model.dbt_resto.table1", "model.dbt_resto.table2"]),
        )
    }


@dataclass
class CatalogNode:
    columns: dict


@dataclass
class CatalogNodeColumn:
    type: str
    comment: str = ""


@dataclass
class ConstraintType:
    value: str


@dataclass
class ManifestNodeConstraint:
    type: ConstraintType
    name: str = None
    expression: str = None
    to: str = None
    to_columns: list = None
    columns: list = None  # model-level only


@dataclass
class ManifestNodeColumnWithConstraints:
    name: str
    data_type: str = "unknown"
    description: str = ""
    constraints: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)


@dataclass
class ManifestNodeWithConstraints:
    columns: dict
    constraints: list = field(default_factory=list)
    database: str = ""
    schema_: str = ""
    meta: dict = field(default_factory=dict)
    description: str = ""
    raw_sql: str = ""
    relation_name: str = ""


@dataclass
class DummyManifestWithColumnLevelConstraints:
    nodes: ClassVar[dict] = {
        "model.pkg.orders": ManifestNodeWithConstraints(
            database="db",
            schema_="public",
            relation_name="db.public.orders",
            columns={
                "id": ManifestNodeColumnWithConstraints(
                    name="id",
                    constraints=[
                        ManifestNodeConstraint(type=ConstraintType("primary_key")),
                        ManifestNodeConstraint(type=ConstraintType("not_null")),
                    ],
                ),
                "customer_id": ManifestNodeColumnWithConstraints(
                    name="customer_id",
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            name="fk_orders_customer_id",
                            to="db.public.customers",
                            to_columns=["id"],
                        ),
                    ],
                ),
                "product_id": ManifestNodeColumnWithConstraints(
                    name="product_id",
                    constraints=[
                        ManifestNodeConstraint(
                            type=ConstraintType("foreign_key"),
                            name="fk_orders_product_id",
                            to="db.public.products",
                            to_columns=["id"],
                        ),
                    ],
                ),
            },
        ),
        "model.pkg.customers": ManifestNodeWithConstraints(
            database="db",
            schema_="public",
            relation_name="db.public.customers",
            columns={
                "id": ManifestNodeColumnWithConstraints(
                    name="id",
                    constraints=[
                        ManifestNodeConstraint(type=ConstraintType("primary_key")),
                    ],
                ),
            },
        ),
        "model.pkg.products": ManifestNodeWithConstraints(
            database="db",
            schema_="public",
            relation_name="db.public.products",
            columns={
                "id": ManifestNodeColumnWithConstraints(
                    name="id",
                    constraints=[
                        ManifestNodeConstraint(type=ConstraintType("primary_key")),
                    ],
                ),
            },
        ),
    }
    sources: ClassVar[dict] = {}


@dataclass
class DummyManifestWithModelLevelConstraints:
    nodes: ClassVar[dict] = {
        "model.pkg.orders": ManifestNodeWithConstraints(
            database="db",
            schema_="public",
            relation_name="db.public.orders",
            columns={
                "customer_id": ManifestNodeColumnWithConstraints(name="customer_id"),
                "org_id": ManifestNodeColumnWithConstraints(name="org_id"),
                "dept_id": ManifestNodeColumnWithConstraints(name="dept_id"),
            },
            constraints=[
                ManifestNodeConstraint(
                    type=ConstraintType("foreign_key"),
                    name="fk_orders_customer_id",
                    to="db.public.customers",
                    to_columns=["id"],
                    columns=["customer_id"],
                ),
                ManifestNodeConstraint(
                    type=ConstraintType("foreign_key"),
                    name="fk_orders_department",
                    to="db.public.departments",
                    to_columns=["org_id", "dept_id"],
                    columns=["org_id", "dept_id"],
                ),
            ],
        ),
        "model.pkg.customers": ManifestNodeWithConstraints(
            database="db",
            schema_="public",
            relation_name="db.public.customers",
            columns={"id": ManifestNodeColumnWithConstraints(name="id")},
        ),
        "model.pkg.departments": ManifestNodeWithConstraints(
            database="db",
            schema_="public",
            relation_name="db.public.departments",
            columns={
                "org_id": ManifestNodeColumnWithConstraints(name="org_id"),
                "dept_id": ManifestNodeColumnWithConstraints(name="dept_id"),
            },
        ),
    }
    sources: ClassVar[dict] = {}


@dataclass
class DummyManifestNoConstraintsAttr:
    """Simulates older manifest versions where nodes lack constraints attributes."""

    nodes: ClassVar[dict] = {
        "model.pkg.orders": ManifestNode(
            test_metadata=ManifestNodeTestMetaData(kwargs={}),
            meta={},
            columns={},
        ),
    }
    sources: ClassVar[dict] = {}


@dataclass
class DummyCatalogTable:
    nodes: ClassVar[dict[str, "ManifestNode"]] = {
        "model.dbt_resto.table1": CatalogNode(columns={"name1": CatalogNodeColumn(type="--name1-type--")}),
        "model.dbt_resto.table2": CatalogNode(columns={"name3": CatalogNodeColumn(type="--name3-type--")}),
    }
    sources: ClassVar[dict[str, "ManifestNode"]] = {
        "source.dummy.source_table": CatalogNode(columns={"name1": CatalogNodeColumn(type="--name1-type--")}),
    }


def dependency_chain_tables() -> list[Table]:
    """`src -> stg -> mart` chain for `with_dependencies` tests.

    Excluding `stg` from the selection lets a test prove that the walk collapses
    through the dropped node, i.e. that the algo handed the pre-selection set to
    `resolve_dependencies`.
    """
    return [
        Table(name="src", database="db", schema="sc", node_name="source.p.src", resource_type="source"),
        Table(name="stg", database="db", schema="sc", node_name="model.p.stg", raw_depends_on=["source.p.src"]),
        Table(name="mart", database="db", schema="sc", node_name="model.p.mart", raw_depends_on=["model.p.stg"]),
    ]
