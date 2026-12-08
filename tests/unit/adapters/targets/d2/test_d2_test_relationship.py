import pytest

from dbterd.adapters.algos.test_relationship import TestRelationshipAlgo
from dbterd.adapters.targets.d2 import D2Adapter
from dbterd.core.models import Column, Ref, Table


class TestD2TestRelationship:
    @pytest.mark.parametrize(
        "tables, relationships, select, exclude, resource_type, expected",
        [
            (
                [
                    Table(
                        name="model.dbt_resto.table1",
                        node_name="model.dbt_resto.table1",
                        database="--database--",
                        schema="--schema--",
                        columns=[Column(name="name1", data_type="name1-type")],
                        raw_sql="--irrelevant--",
                    )
                ],
                [],
                [],
                [],
                ["model"],
                """
                    "model.dbt_resto.table1": {
                        shape: sql_table
                        "name1": name1-type
                    }
                """,
            ),
            (
                [
                    Table(
                        name="model.dbt_resto.table1",
                        node_name="model.dbt_resto.table1",
                        database="--database--",
                        schema="--schema--",
                        columns=[Column(name="name1", data_type="name1-type")],
                        raw_sql="--irrelevant--",
                    ),
                    Table(
                        name="model.dbt_resto.table2",
                        node_name="model.dbt_resto.table2",
                        database="--database2--",
                        schema="--schema2--",
                        columns=[Column(name="name2", data_type="name2-type2")],
                        raw_sql="--irrelevant--",
                    ),
                    Table(
                        name="source.dbt_resto.table3",
                        node_name="source.dbt_resto.table3",
                        database="--database3--",
                        schema="--schema3--",
                        columns=[Column(name="name3", data_type="name3-type3")],
                        raw_sql="--irrelevant--",
                    ),
                ],
                [
                    Ref(
                        name="test.dbt_resto.relationships_table1",
                        table_map=["model.dbt_resto.table2", "model.dbt_resto.table1"],
                        column_map=(["name2"], ["name1"]),
                    ),
                    Ref(
                        name="test.dbt_resto.relationships_table1",
                        table_map=["model.dbt_resto.table2", "model.dbt_resto.table1"],
                        column_map=(["name-notexist2"], ["name-notexist1"]),
                    ),
                ],
                [],
                [],
                ["model", "source"],
                """
                    "model.dbt_resto.table1": {
                        shape: sql_table
                        "name1": name1-type
                        "name-notexist1": unknown
                    }
                    "model.dbt_resto.table2": {
                        shape: sql_table
                        "name2": name2-type2
                        "name-notexist2": unknown
                    }
                    "source.dbt_resto.table3": {
                        shape: sql_table
                        "name3": name3-type3
                    }
                    "model.dbt_resto.table1" -> "model.dbt_resto.table2": "name1 = name2"
                    "model.dbt_resto.table1" -> "model.dbt_resto.table2": "name-notexist1 = name-notexist2"
                """,
            ),
            (
                [
                    Table(
                        name="model.dbt_resto.table1",
                        node_name="model.dbt_resto.table1",
                        database="--database--",
                        schema="--schema--",
                        columns=[Column(name="name1", data_type="name1-type")],
                        raw_sql="--irrelevant--",
                    ),
                    Table(
                        name="model.dbt_resto.table2",
                        node_name="model.dbt_resto.table2",
                        database="--database2--",
                        schema="--schema2--",
                        columns=[Column(name="name2", data_type="name2-type2")],
                        raw_sql="--irrelevant--",
                    ),
                ],
                [
                    Ref(
                        name="test.dbt_resto.relationships_table1",
                        table_map=["model.dbt_resto.table2", "model.dbt_resto.table1"],
                        column_map=(["name2"], ["name1"]),
                    )
                ],
                ["schema:--schema--"],
                [],
                ["model", "source"],
                """
                    "model.dbt_resto.table1": {
                        shape: sql_table
                        "name1": name1-type
                    }
                """,
            ),
            (
                [
                    Table(
                        name="model.dbt_resto.table1",
                        node_name="model.dbt_resto.table1",
                        database="--database--",
                        schema="--schema--",
                        columns=[Column(name="name1", data_type="name1-type")],
                        raw_sql="--irrelevant--",
                    )
                ],
                [],
                [],
                ["model.dbt_resto.table1"],
                ["model"],
                """
                """,
            ),
            (
                [
                    Table(
                        name="model.dbt_resto.table1",
                        node_name="model.dbt_resto.table1",
                        database="--database--",
                        schema="--schema--",
                        columns=[Column(name="name1", data_type="name1-type")],
                        raw_sql="--irrelevant--",
                    ),
                    Table(
                        name="model.dbt_resto.table2",
                        node_name="model.dbt_resto.table2",
                        database="--database--",
                        schema="--schema--",
                        columns=[Column(name="name2", data_type="name2-type")],
                        raw_sql="--irrelevant--",
                    ),
                ],
                [],
                ["model.dbt_resto"],
                ["model.dbt_resto.table2"],
                ["model"],
                """
                    "model.dbt_resto.table1": {
                        shape: sql_table
                        "name1": name1-type
                    }
                """,
            ),
            (
                [
                    Table(
                        name="model.dbt_resto.table1",
                        node_name="model.dbt_resto.table1",
                        database="--database--",
                        schema="--schema--",
                        columns=[Column(name="name1", data_type="name1-type")],
                        raw_sql="--irrelevant--",
                    ),
                ],
                [],
                ["schema:", "wildcard:", ""],
                [],
                ["model"],
                """
                    "model.dbt_resto.table1": {
                        shape: sql_table
                        "name1": name1-type
                    }
                """,
            ),
            (
                [
                    Table(
                        name="model.dbt_resto.table1",
                        node_name="model.dbt_resto.table1",
                        database="--database--",
                        schema="--schema--",
                        columns=[Column(name="name1", data_type="name1-type")],
                        raw_sql="--irrelevant--",
                    ),
                    Table(
                        name="model.dbt_resto.table2",
                        node_name="model.dbt_resto.table2",
                        database="--database--",
                        schema="--schema--",
                        columns=[Column(name="name2", data_type="name2-type")],
                        raw_sql="--irrelevant--",
                    ),
                ],
                [],
                ["schema:--schema--,wildcard:*dbt_resto.table*"],
                ["wildcard:*table2"],
                ["model"],
                """
                    "model.dbt_resto.table1": {
                        shape: sql_table
                        "name1": name1-type
                    }
                """,
            ),
            # Test with composite primary key columns
            (
                [
                    Table(
                        name="model.dbt_resto.table1",
                        node_name="model.dbt_resto.table1",
                        database="--database--",
                        schema="--schema--",
                        columns=[
                            Column(name="id1", data_type="int", is_primary_key=True),
                            Column(name="id2", data_type="int", is_primary_key=True),
                            Column(name="value", data_type="text"),
                        ],
                        raw_sql="--irrelevant--",
                    ),
                ],
                [],
                [],
                [],
                ["model"],
                """
                    "model.dbt_resto.table1": {
                        shape: sql_table
                        "id1": int {constraint: primary_key}
                        "id2": int {constraint: primary_key}
                        "value": text
                    }
                """,
            ),
        ],
    )
    def test_parse(self, tables, relationships, select, exclude, resource_type, expected):
        algo = TestRelationshipAlgo()
        # Apply filtering and enrichment as the algorithm does
        filtered_tables = algo.filter_tables_based_on_selection(
            tables=tables,
            select=select,
            exclude=exclude,
            resource_type=resource_type,
        )
        enriched_tables = algo.enrich_tables_from_relationships(
            tables=filtered_tables,
            relationships=relationships,
        )

        # Filter relationships to only include those between filtered tables
        filtered_table_names = {table.name for table in enriched_tables}
        filtered_relationships = [
            rel for rel in relationships if all(table_name in filtered_table_names for table_name in rel.table_map)
        ]

        adapter = D2Adapter()
        d2_output = adapter.build_erd(tables=enriched_tables, relationships=filtered_relationships)
        print("d2_output ", d2_output.replace(" ", "").replace("\n", ""))
        print("expected", expected.replace(" ", "").replace("\n", ""))
        assert d2_output.replace(" ", "").replace("\n", "") == str(expected).replace(" ", "").replace("\n", "")

    @pytest.mark.parametrize(
        "columns, expected",
        [
            (
                [
                    Column(name="id", data_type="int"),
                    Column(name="height", data_type="int"),
                    Column(name="label", data_type="varchar"),
                ],
                '"model.shop.orders": {\n  shape: sql_table\n  "id": int\n  "height": int\n  "label": varchar\n}',
            ),
            (
                [
                    Column(name='a"b', data_type="int"),
                    Column(name="a\\b", data_type="int"),
                ],
                '"model.shop.orders": {\n  shape: sql_table\n  "a\\"b": int\n  "a\\\\b": int\n}',
            ),
        ],
    )
    def test_format_table_quotes_column_names(self, columns, expected):
        table = Table(
            name="model.shop.orders",
            node_name="model.shop.orders",
            database="--database--",
            schema="--schema--",
            columns=columns,
            raw_sql="--irrelevant--",
        )

        assert D2Adapter().format_table(table) == expected

    def test_format_table_escapes_quotes_in_table_name(self):
        table = Table(
            name='model.shop.or"ders',
            node_name="model.shop.orders",
            database="--database--",
            schema="--schema--",
            columns=[Column(name="id", data_type="int")],
            raw_sql="--irrelevant--",
        )

        assert D2Adapter().format_table(table) == ('"model.shop.or\\"ders": {\n  shape: sql_table\n  "id": int\n}')

    def test_format_relationship_escapes_quotes_in_table_names(self):
        relationship = Ref(
            name="fk_orders_customer",
            table_map=("model.shop.customers", 'model.shop.or"ders'),
            column_map=(["customer_id"], ["id"]),
            type="one-to-many",
        )

        assert D2Adapter().format_relationship(relationship) == (
            '"model.shop.or\\"ders" -> "model.shop.customers": "id = customer_id"'
        )
