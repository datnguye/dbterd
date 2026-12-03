import json
from pathlib import Path
import shutil
from unittest import mock

from click.testing import CliRunner
import pytest

from dbterd.cli.main import dbterd
from dbterd.core.executor import Executor


SAMPLE = Path("samples/jaffle-shop")


def run_diff(artifacts_dir, *options, tool="dbterd-diff", returncode=0, output="out"):
    """Run the command with a fake tool, returning its result and the ERDs the tool was given."""
    erds = []

    def fake_run(command, check):
        erds.extend(json.loads(path.read_text(encoding="utf-8")) for path in command[1:3])
        for suffix in (".html", ".md"):
            Path(command[3], f"erd-diff{suffix}").touch()
        return mock.Mock(returncode=returncode)

    args = ["diff", "-ad", str(artifacts_dir), "--state", str(SAMPLE), "-o", str(output), *options]
    with (
        mock.patch("dbterd.core.executor.shutil.which", return_value=tool),
        mock.patch("dbterd.core.executor.subprocess.run", side_effect=fake_run),
    ):
        return CliRunner().invoke(dbterd, args), erds


@pytest.mark.parametrize("has_catalog", [True, False])
def test_diff_uses_catalogs_on_both_sides_or_neither(tmp_path, has_catalog):
    shutil.copy(SAMPLE / "manifest.json", tmp_path)
    if has_catalog:
        shutil.copy(SAMPLE / "catalog.json", tmp_path)
    result, (base, head) = run_diff(tmp_path, output=tmp_path / "new" / "folder")

    assert result.exit_code == 0, result.output
    assert base["nodes"] == head["nodes"]
    assert any(col["data_type"] != "unknown" for col in base["nodes"][0]["columns"]) == has_catalog


def test_diff_returns_the_exit_code_of_the_tool(tmp_path):
    assert run_diff(SAMPLE, returncode=1, output=tmp_path)[0].exit_code == 1


def test_diff_rejects_an_output_that_is_a_file(tmp_path):
    output = tmp_path / "file"
    output.touch()
    result, _ = run_diff(SAMPLE, output=output)
    assert result.exit_code == 1
    assert "Could not open file" in result.output


@pytest.mark.parametrize(
    ("options", "name"), [((), "erd-diff"), (("-ofn", "shop"), "shop-diff"), (("-ofn", "shop.dbml"), "shop-diff")]
)
def test_diff_names_its_files_after_the_output_file_name(tmp_path, options, name):
    run_diff(SAMPLE, *options, output=tmp_path)
    assert {path.name for path in tmp_path.iterdir()} == {f"{name}.html", f"{name}.md"}


def test_diff_explains_how_to_install_the_tool():
    result, _ = run_diff(SAMPLE, tool=None)
    assert result.exit_code == 2
    assert "pip install dbterd-diff" in result.output


def test_diff_compares_a_table_missing_from_one_catalog_by_its_yaml_columns(tmp_path):
    shutil.copy(SAMPLE / "manifest.json", tmp_path)
    catalog = json.loads((SAMPLE / "catalog.json").read_text(encoding="utf-8"))
    del catalog["nodes"]["model.jaffle_shop.customers"]
    (tmp_path / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    _, (base, head) = run_diff(tmp_path, output=tmp_path)
    assert base["nodes"] == head["nodes"]


def test_diff_rejects_tables_with_the_same_name(tmp_path):
    result, _ = run_diff(SAMPLE, "-enf", "schema", output=tmp_path)
    assert result.exit_code == 2
    assert "tables are named" in result.output


def test_diff_finds_the_target_folder_of_both_projects(tmp_path):
    (tmp_path / "target").mkdir()
    shutil.copy(SAMPLE / "manifest.json", tmp_path / "target")
    result, erds = run_diff(tmp_path, "-dpd", str(tmp_path), "--state", str(tmp_path), output=tmp_path)
    assert result.exit_code == 0, result.output
    assert len(erds) == 2


def test_unique_names_without_tables():
    assert Executor._check_unique_names([]) is None
