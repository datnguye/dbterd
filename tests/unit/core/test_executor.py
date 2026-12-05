import contextlib
import json
from pathlib import Path
import shutil
from unittest import mock

from artifact_parser.core import OptionalDependencyError
import click
import pytest

from dbterd import default
from dbterd.api import DbtErd
from dbterd.core.executor import Executor
from dbterd.plugins.dbt_core.dbt_invocation import DbtInvocation
from tests.unit.fixtures.test_data import JAFFLE_V2, SAMPLES


class TestBase:
    @pytest.mark.parametrize(
        "validation, expected",
        [
            (None, None),  # absent -> all policies
            ([], []),  # explicit empty -> strict
            ("", []),  # empty string -> strict
            (["relax_extra_fields"], ["relax_extra_fields"]),
            ("relax_extra_fields, relax_enum_values", ["relax_extra_fields", "relax_enum_values"]),
            (("relax_enum_values",), ["relax_enum_values"]),
        ],
    )
    def test__resolve_validation_policies(self, validation, expected):
        assert Executor._resolve_validation_policies(validation) == expected

    def test__resolve_validation_policies_invalid_type(self):
        with pytest.raises(click.UsageError, match="`relax-policies` must be a list or comma-separated string"):
            Executor._resolve_validation_policies(123)

    @mock.patch("dbterd.core.executor.Executor.evaluate_kwargs")
    @mock.patch("dbterd.core.executor.Executor._run_metadata_by_strategy")
    def test_run_metadata(self, mock_run_metadata_by_strategy, mock_evaluate_kwargs, dummy_executor):
        dummy_executor.run_metadata()
        mock_evaluate_kwargs.assert_called_once()
        mock_run_metadata_by_strategy.assert_called_once()

    @mock.patch("dbterd.core.executor.DbtCloudMetadata.query_erd_data")
    @mock.patch("dbterd.core.executor.Executor._save_result")
    def test___run_metadata_by_strategy(self, mock_query_erd_data, mock_save_result, dummy_executor):
        dummy_executor._run_metadata_by_strategy(target="dbml", algo="test_relationship")
        mock_query_erd_data.assert_called_once()
        mock_save_result.assert_called_once()

    @mock.patch("dbterd.core.executor.DbtCloudMetadata.query_erd_data")
    @mock.patch("dbterd.core.executor.Executor._save_result")
    def test___run_metadata_by_strategy_with_not_implemented_algo(
        self, mock_save_result, mock_query_erd_data, dummy_executor
    ):
        with pytest.raises(KeyError) as excinfo:
            dummy_executor._run_metadata_by_strategy(target="dbml", algo="notfound")
        assert "Algo 'notfound' not registered" in str(excinfo.value)
        mock_query_erd_data.assert_called_once()
        assert mock_save_result.call_count == 0

    @mock.patch("builtins.open")
    def test___save_result(self, mock_open, dummy_executor):
        dummy_executor._save_result(path="irrelevant", data=("file_name", {}))
        mock_open.assert_called_once_with("irrelevant/file_name", "w", encoding="utf-8")

    @mock.patch("dbterd.core.executor.DbtCloudArtifact.get")
    @mock.patch("dbterd.core.executor.Executor._read_manifest")
    @mock.patch("dbterd.core.executor.Executor._read_catalog")
    @mock.patch("dbterd.core.executor.Executor._save_result")
    def test___run_by_strategy_w_dbt_cloud(
        self,
        mock_cloud_artifact_get,
        mock_read_manifest,
        mock_read_catalog,
        mock_save_result,
        dummy_executor,
    ):
        dummy_executor._run_by_strategy(target="dbml", algo="test_relationship", dbt_cloud=True)
        mock_cloud_artifact_get.assert_called_once()
        mock_read_manifest.assert_called_once()
        mock_read_catalog.assert_called_once()
        mock_save_result.assert_called_once()

    def test_worker(self, dummy_executor):
        assert dummy_executor.filename_manifest == "manifest.json"
        assert dummy_executor.filename_catalog == "catalog.json"

    @pytest.mark.parametrize(
        "mv, default_version_return, expected_version, should_call_default",
        [
            (None, None, None, True),
            (None, "12", 12, True),
            (10, "12", 10, False),
        ],
    )
    def test___read_manifest(self, mv, default_version_return, expected_version, should_call_default, dummy_executor):
        with contextlib.ExitStack() as stack:
            mock_read_manifest = stack.enter_context(mock.patch("dbterd.helpers.file.read_manifest", return_value={}))
            mock_check_existence = stack.enter_context(mock.patch("dbterd.helpers.cli_messaging.check_existence"))
            mock_default_manifest_version = stack.enter_context(
                mock.patch("dbterd.default.default_manifest_version", return_value=default_version_return)
            )
            assert dummy_executor._read_manifest(mp=Path.cwd(), mv=mv) == {}
        mock_check_existence.assert_called_once_with(Path.cwd(), "manifest.json")
        if should_call_default:
            mock_default_manifest_version.assert_called_once_with(artifacts_dir=Path.cwd())
        else:
            assert mock_default_manifest_version.call_count == 0
        mock_read_manifest.assert_called_once_with(path=Path.cwd(), version=expected_version, policies=None, lazy=True)

    @pytest.mark.parametrize(
        "cv, default_version_return, expected_version, should_call_default",
        [
            (None, None, None, True),
            (None, "12", 12, True),
            (10, "12", 10, False),
        ],
    )
    def test___read_catalog(
        self, cv, default_version_return, expected_version, should_call_default, dummy_executor, tmp_path
    ):
        (tmp_path / "catalog.json").touch()
        with contextlib.ExitStack() as stack:
            mock_read_catalog = stack.enter_context(mock.patch("dbterd.helpers.file.read_catalog", return_value={}))
            mock_default_catalog_version = stack.enter_context(
                mock.patch("dbterd.default.default_catalog_version", return_value=default_version_return)
            )
            assert dummy_executor._read_catalog(cp=tmp_path, cv=cv) == {}
        if should_call_default:
            mock_default_catalog_version.assert_called_once_with(artifacts_dir=tmp_path)
        else:
            assert mock_default_catalog_version.call_count == 0
        mock_read_catalog.assert_called_once_with(path=tmp_path, version=expected_version, policies=None, lazy=True)

    @pytest.mark.parametrize("cv", [None, 1])
    def test___read_catalog_missing(self, cv, dummy_executor, tmp_path):
        with (
            mock.patch("dbterd.helpers.file.read_catalog") as mock_read_catalog,
            mock.patch("dbterd.core.executor.logger.warning") as mock_warning,
        ):
            assert dummy_executor._read_catalog(cp=tmp_path, cv=cv) is None
        mock_read_catalog.assert_not_called()
        mock_warning.assert_called_once()
        assert "fall back to the manifest" in mock_warning.call_args.args[0]

    @pytest.mark.parametrize("algo, relationships", [("test_relationship", 3), ("semantic", 4), ("model_contract", 0)])
    def test_get_erd_without_catalog(self, algo, relationships, tmp_path):
        shutil.copy(JAFFLE_V2 / "manifest.json", tmp_path)
        erd = json.loads(DbtErd(artifacts_dir=str(tmp_path), target="json", algo=algo).get_erd())
        assert erd["nodes"]
        assert len(erd["edges"]) == relationships

    @mock.patch("dbterd.core.executor.DbtInvocation.get_selection", return_value="dummy")
    def test__get_selection(self, mock_dbt_invocation, dummy_executor):
        dummy_executor.dbt = DbtInvocation()
        assert dummy_executor._get_selection(select_rules=[], exclude_rules=[]) == "dummy"
        mock_dbt_invocation.assert_called_once()

    @mock.patch("dbterd.core.executor.DbtInvocation.get_selection", return_value="dummy")
    def test__get_selection__error(self, mock_dbt_invocation, dummy_executor):
        with pytest.raises(click.UsageError):
            dummy_executor._get_selection()

    @pytest.mark.parametrize(
        "command, kwargs, select_result, expected",
        [
            (
                "run",
                {
                    "select": [],
                    "exclude": [],
                },
                ["yolo"],
                {
                    "artifacts_dir": "/path/ad",
                    "dbt_project_dir": "/path/dpd",
                    "select": [],
                    "exclude": [],
                },
            ),
            (
                "run",
                {"select": ["dummy"], "exclude": [], "dbt": True},
                [],
                {
                    "dbt": True,
                    "artifacts_dir": "/path/ad",
                    "dbt_project_dir": "/path/dpd",
                    "select": ["exact:none"],
                    "exclude": [],
                },
            ),
            (
                "run",
                {"select": [], "exclude": [], "dbt": True},
                ["yolo"],
                {
                    "dbt": True,
                    "artifacts_dir": "/path/ad",
                    "dbt_project_dir": "/path/dpd",
                    "select": ["yolo"],
                    "exclude": [],
                },
            ),
            (
                "run",
                {"select": [], "exclude": [], "dbt": True, "dbt_auto_artifacts": True},
                ["yolo"],
                {
                    "dbt": True,
                    "dbt_auto_artifacts": True,
                    "artifacts_dir": str(Path("/path/dpd") / "target"),
                    "dbt_project_dir": "/path/dpd",
                    "select": ["yolo"],
                    "exclude": [],
                },
            ),
            (
                "run",
                {"select": [], "exclude": [], "dbt_cloud": True},
                ["yolo"],
                {
                    "dbt_cloud": True,
                    "artifacts_dir": str(Path("/path/dpd") / "target"),
                    "dbt_project_dir": "/path/dpd",
                    "select": [],
                    "exclude": [],
                },
            ),
        ],
    )
    @mock.patch("dbterd.core.executor.Executor._check_if_any_unsupported_selection")
    @mock.patch("dbterd.core.executor.Executor._get_dir")
    @mock.patch("dbterd.core.executor.Executor._get_selection")
    @mock.patch("dbterd.core.executor.DbtInvocation.get_artifacts_for_erd")
    def test_evaluate_kwargs(
        self,
        mock_get_artifacts_for_erd,
        mock_get_selection,
        mock_get_dir,
        mock_check_if_any_unsupported_selection,
        command,
        kwargs,
        select_result,
        expected,
    ):
        # This test needs a specific command, so we create executor directly
        worker = Executor(ctx=click.Context(command=click.Command(command)))
        mock_get_dir.return_value = ("/path/ad", "/path/dpd")
        mock_get_selection.return_value = select_result
        assert expected == worker.evaluate_kwargs(**kwargs)
        mock_get_dir.assert_called_once()
        if not kwargs.get("dbt"):
            mock_check_if_any_unsupported_selection.assert_called_once()
        if command == "run":
            if kwargs.get("dbt") and kwargs.get("dbt_auto_artifacts"):
                mock_get_artifacts_for_erd.assert_called_once()
        else:
            assert mock_get_artifacts_for_erd.called_count == 0

    @pytest.mark.parametrize(
        "kwargs, mock_isfile_se, expected",
        [
            (
                {"artifacts_dir": Path.cwd(), "dbt_project_dir": Path.cwd()},
                [False],
                (str(Path.cwd() / "target"), str(Path.cwd())),
            ),
            (
                {"artifacts_dir": Path.cwd(), "dbt_project_dir": Path.cwd()},
                [True],
                (str(Path.cwd()), str(Path.cwd())),
            ),
            (
                {"artifacts_dir": None, "dbt_project_dir": Path.cwd()},
                [True],
                (str(Path.cwd()), str(Path.cwd())),
            ),
            (
                {"artifacts_dir": Path.cwd(), "dbt_project_dir": None},
                [True],
                (str(Path.cwd()), str(Path.cwd())),
            ),
            (
                {"artifacts_dir": "", "dbt_project_dir": ""},
                [True],
                (
                    str(default.default_artifact_path()),
                    str(Path(default.default_artifact_path()).parent.absolute()),
                ),
            ),
        ],
    )
    @mock.patch("pathlib.Path.is_file")
    def test__get_dir(self, mock_isfile, kwargs, mock_isfile_se, expected, dummy_executor):
        mock_isfile.side_effect = mock_isfile_se
        assert dummy_executor._get_dir(**kwargs) == expected

    def test__set_single_node_selection__none_id(self, dummy_executor):
        result = dummy_executor._set_single_node_selection(manifest="irrelevant", node_unique_id=None, **{"i": "irr"})
        assert result == {"i": "irr"}

    @mock.patch("dbterd.adapters.algos.test_relationship.TestRelationshipAlgo.find_related_nodes_by_id")
    def test__set_single_node_selection(self, mock_find_related_nodes_by_id, dummy_executor):
        mock_find_related_nodes_by_id.return_value = ["irr"]
        assert dummy_executor._set_single_node_selection(
            manifest="irrelevant",
            node_unique_id="irrelevant",
            **{"algo": "test_relationship"},
        ) == {"algo": "test_relationship", "select": ["irr"], "exclude": []}
        assert mock_find_related_nodes_by_id.call_count == 1

    @mock.patch("dbterd.core.executor.Executor.load_algo")
    @mock.patch("dbterd.core.executor.Executor.load_target")
    @mock.patch("dbterd.core.executor.Executor._read_manifest")
    @mock.patch("dbterd.core.executor.Executor._read_catalog")
    @mock.patch("dbterd.core.executor.Executor._set_single_node_selection")
    def test__run_by_strategy__for_api_simple(
        self,
        mock_set_single_node_selection,
        mock_read_catalog,
        mock_read_manifest,
        mock_load_target,
        mock_load_algo,
        dummy_executor,
    ):
        mock_parent = mock.Mock()

        # Mock the algo adapter
        mock_algo_adapter = mock.Mock()
        mock_algo_adapter.parse.return_value = ([], [])
        mock_load_algo.return_value = mock_algo_adapter
        mock_parent.attach_mock(mock_load_algo, "mock_load_algo")

        # Mock the target adapter
        mock_target_adapter = mock.Mock()
        mock_target_adapter.run.return_value = ("irr", {"i": "irr"})
        mock_load_target.return_value = mock_target_adapter
        mock_parent.attach_mock(mock_load_target, "mock_load_target")

        mock_read_catalog.return_value = {}
        mock_parent.attach_mock(mock_read_catalog, "mock_read_catalog")
        mock_read_manifest.return_value = {}
        mock_parent.attach_mock(mock_read_manifest, "mock_read_manifest")
        mock_set_single_node_selection.return_value = {"api": True, "algo": "test_relationship", "target": "dbml"}
        mock_parent.attach_mock(mock_set_single_node_selection, "mock_set_single_node_selection")

        assert dummy_executor._run_by_strategy(node_unique_id="irr", algo="test_relationship", target="dbml") == {
            "i": "irr"
        }
        assert mock_parent.mock_calls == [
            mock.call.mock_read_manifest(mp=None, mv=None, policies=None),
            mock.call.mock_read_catalog(cp=None, cv=None, policies=None),
            mock.call.mock_set_single_node_selection(
                manifest={}, node_unique_id="irr", type=None, algo="test_relationship", target="dbml"
            ),
            mock.call.mock_load_algo(name="test_relationship"),
            mock.call.mock_load_target(name="dbml"),
            mock.call.mock_load_algo().parse(
                manifest={}, catalog={}, api=True, algo="test_relationship", target="dbml"
            ),
            mock.call.mock_load_target().run(
                tables=[], relationships=[], manifest={}, api=True, algo="test_relationship", target="dbml"
            ),
        ]


class TestInfoSchema:
    @pytest.mark.parametrize(
        "info_schema, expected",
        [
            (True, str(JAFFLE_V2 / "info_schema" / "v1")),
            ("some/dir", str(Path("some/dir").absolute())),
            (None, None),
        ],
    )
    def test_evaluate_kwargs(self, dummy_executor, info_schema, expected):
        kwargs = dummy_executor.evaluate_kwargs(
            artifacts_dir=str(JAFFLE_V2), select=[], exclude=[], info_schema=info_schema
        )
        assert kwargs["artifacts_dir"] == str(JAFFLE_V2)
        assert kwargs["info_schema"] == expected

    def test_get_dir_falls_back_to_target(self, dummy_executor):
        artifacts_dir, _ = dummy_executor._get_dir(artifacts_dir=str(SAMPLES), info_schema=True)
        assert artifacts_dir == str(SAMPLES / "target")

    def test_missing_info_schema_dir(self, dummy_executor, tmp_path):
        with pytest.raises(click.FileError, match="Info schema directory does not exist"):
            dummy_executor._read_info_schema(str(tmp_path / "info_schema" / "v1"))

    def test_missing_pyarrow(self, dummy_executor):
        with (
            mock.patch("dbterd.core.executor.parse_info_schema", side_effect=OptionalDependencyError("no pyarrow")),
            pytest.raises(click.UsageError, match=r"dbterd\[info-schema\]"),
        ):
            dummy_executor._read_info_schema(str(JAFFLE_V2))
