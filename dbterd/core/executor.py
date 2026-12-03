"""Base executor module for dbterd.

This module provides the main Executor class that orchestrates
ERD generation from dbt artifacts.
"""

from collections import Counter
import importlib
import importlib.metadata
import os
from pathlib import Path
import pkgutil
import shutil
import subprocess
import sysconfig
import tempfile
from typing import Optional

from artifact_parser.core import OptionalDependencyError
from artifact_parser.dbt_info_schema import parse_info_schema
import click

from dbterd import default
from dbterd.adapters import algos, targets
from dbterd.core.adapters.algo import BaseAlgoAdapter
from dbterd.core.adapters.target import BaseTargetAdapter
from dbterd.core.filter import has_unsupported_rule
from dbterd.core.models import Ref, Table
from dbterd.core.registry.plugin_registry import PluginRegistry
from dbterd.helpers import cli_messaging, file as file_handlers
from dbterd.helpers.log import logger
from dbterd.plugins.dbt_cloud.administrative import DbtCloudArtifact
from dbterd.plugins.dbt_cloud.discovery import DbtCloudMetadata
from dbterd.plugins.dbt_core.dbt_invocation import DbtInvocation


def _register_adapters() -> None:
    """Import adapter modules to trigger plugin registration via decorators.

    Discovers adapters from two sources:
    1. Built-in adapter modules under dbterd/adapters/algos/ and dbterd/adapters/targets/
    2. External packages that declare entry points in the "dbterd.adapters" group

    External packages register by adding an entry point in their pyproject.toml::

        [project.entry-points."dbterd.adapters"]
        my_algo = "my_package.module:MyAlgoClass"

    The entry point module just needs to be imported — the @register_algo or
    @register_target decorator handles the actual registration.
    """
    adapter_packages = [algos, targets]
    for package in adapter_packages:
        for _, module_name, _ in pkgutil.iter_modules(package.__path__):
            importlib.import_module(f"{package.__name__}.{module_name}")

    try:
        adapter_eps = importlib.metadata.entry_points(group="dbterd.adapters")
    except TypeError:
        # Python < 3.12: entry_points() doesn't accept keyword arguments
        adapter_eps = importlib.metadata.entry_points().get("dbterd.adapters", [])
    for ep in adapter_eps:
        try:
            ep.load()
        except (ImportError, AttributeError):
            logger.warning("Failed to load external adapter entry point '%s'", ep.name)


_register_adapters()


class Executor:
    """Main Executor for ERD generation."""

    ctx: click.Context

    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self.filename_manifest = "manifest.json"
        self.filename_catalog = "catalog.json"
        self.dirname_info_schema = "info_schema/v1"
        self.dbt: DbtInvocation = None

    def run(self, node_unique_id: Optional[str] = None, **kwargs) -> tuple[list[Table], list[Ref]]:
        """Generate ERD from files."""
        logger.info(f"Using algorithm [{kwargs.get('algo')}]")
        kwargs = self.evaluate_kwargs(**kwargs)
        return self._run_by_strategy(node_unique_id=node_unique_id, **kwargs)

    def run_metadata(self, **kwargs) -> tuple[list[Table], list[Ref]]:
        """Generate ERD from API metadata."""
        logger.info(f"Using algorithm [{kwargs.get('algo')}]")
        kwargs = self.evaluate_kwargs(**kwargs)
        return self._run_metadata_by_strategy(**kwargs)

    def diff(self, state: str, **kwargs) -> None:
        """Save what changed since the artifacts in the state directory, using the dbterd-diff tool.

        Raises:
            click.UsageError: dbterd-diff is not installed, or several tables have the same name
            click.FileError: Cannot save the output

        """
        search_path = os.pathsep.join([sysconfig.get_path("scripts"), os.environ.get("PATH", "")])
        tool = shutil.which("dbterd-diff", path=search_path)
        if not tool:
            raise click.UsageError("This command is optional, install it with: pip install 'dbterd[diff]'")

        kwargs = self.evaluate_kwargs(**kwargs)
        policies = self._resolve_validation_policies(kwargs.get("relax_policies"))
        artifact_dirs = (self._get_dir(artifacts_dir=state)[0], kwargs["artifacts_dir"])
        manifests = [self._read_manifest(mp=path, policies=policies) for path in artifact_dirs]
        catalogs = [self._read_catalog(cp=path, policies=policies) for path in artifact_dirs]
        catalogs = self._align_catalogs(manifests, catalogs)

        algo_adapter = self.load_algo(name=kwargs["algo"])
        target_adapter = self.load_target(name="json")
        output = Path(kwargs["output"])
        file_name = f"{Path(kwargs['output_file_name'] or 'erd').with_suffix('')}-diff"
        with tempfile.TemporaryDirectory() as directory:
            erd_paths = [Path(directory, name) for name in ("base.json", "head.json")]
            for path, manifest, catalog in zip(erd_paths, manifests, catalogs):
                tables, relationships = algo_adapter.parse(manifest=manifest, catalog=catalog, **kwargs)
                self._check_unique_names(tables)
                path.write_text(target_adapter.build_erd(tables, relationships, manifest=manifest), encoding="utf-8")
            result = subprocess.run([tool, *erd_paths, directory], check=False)
            if result.returncode:
                self.ctx.exit(result.returncode)
            try:
                output.mkdir(parents=True, exist_ok=True)
                for suffix in (".html", ".md"):
                    shutil.copy(Path(directory, f"erd-diff{suffix}"), output / f"{file_name}{suffix}")
            except OSError as e:
                raise click.FileError(str(output), e.strerror) from e
        logger.info(f"Output saved to {output / file_name}.html and {file_name}.md")

    @staticmethod
    def _align_catalogs(manifests: list, catalogs: list) -> list:
        """Use the warehouse columns of a table on both sides or neither.

        Otherwise every column missing from the YAML files would be reported as a change.
        """
        if any(catalog is None for catalog in catalogs):
            return [None, None]
        for kind in ("nodes", "sources"):
            base, head = (getattr(catalog, kind) for catalog in catalogs)
            in_both_manifests = getattr(manifests[0], kind).keys() & getattr(manifests[1], kind).keys()
            for node_id in in_both_manifests & (base.keys() ^ head.keys()):
                base.pop(node_id, None)
                head.pop(node_id, None)
        return catalogs

    @staticmethod
    def _check_unique_names(tables: list[Table]) -> None:
        """Relationships find their tables by name, so a shared name would mix them up."""
        name, count = Counter(table.name for table in tables).most_common(1)[0] if tables else ("", 0)
        if count > 1:
            raise click.UsageError(f"{count} tables are named '{name}', try: --entity-name-format schema.table")

    def evaluate_kwargs(self, **kwargs) -> dict:
        """Re-calculate the options.

        Raises:
            click.UsageError: Not Supported exception

        Returns:
            Evaluated kwargs dict

        """
        artifacts_dir, dbt_project_dir = self._get_dir(**kwargs)
        command = self.ctx.command.name

        select = list(kwargs.get("select")) or []
        exclude = list(kwargs.get("exclude")) or []

        if not kwargs.get("dbt"):
            self._check_if_any_unsupported_selection(select, exclude)

        if command == "run":
            if kwargs.get("dbt"):
                logger.info(f"Using dbt project dir at: {dbt_project_dir}")
                self.dbt = DbtInvocation(
                    dbt_project_dir=kwargs.get("dbt_project_dir"),
                    dbt_target=kwargs.get("dbt_target"),
                )
                select = self._get_selection(**kwargs)
                exclude = []
                if not select:
                    select = ["exact:none"]  # 'cause [] is all, so let's select nothing here

                if kwargs.get("dbt_auto_artifacts"):
                    self.dbt.get_artifacts_for_erd()
                    artifacts_dir = str(Path(dbt_project_dir) / "target")
            elif kwargs.get("dbt_cloud"):
                artifacts_dir = str(Path(dbt_project_dir) / "target")
            logger.info(f"Using dbt artifact dir at: {artifacts_dir}")

        if kwargs.get("info_schema"):
            kwargs["info_schema"] = str(
                Path(artifacts_dir, self.dirname_info_schema)
                if kwargs["info_schema"] is True
                else Path(kwargs["info_schema"]).absolute()
            )

        kwargs["artifacts_dir"] = artifacts_dir
        kwargs["dbt_project_dir"] = dbt_project_dir
        kwargs["select"] = select
        kwargs["exclude"] = exclude

        return kwargs

    def load_target(self, name: str) -> BaseTargetAdapter:
        """Load and instantiate a target adapter."""
        adapter_class = PluginRegistry.get_target(name)
        return adapter_class()

    def load_algo(self, name: str) -> BaseAlgoAdapter:
        """Load and instantiate an algo adapter."""
        module_name = name.split(":", maxsplit=1)[0]
        adapter_class = PluginRegistry.get_algo(module_name)
        return adapter_class()

    def _check_if_any_unsupported_selection(self, select: Optional[list] = None, exclude: Optional[list] = None):
        """Throw an error if detected any unsupported selections.

        Args:
            select: Select rules
            exclude: Exclude rules

        Raises:
            click.UsageError: Unsupported selection

        """
        if exclude is None:
            exclude = []
        if select is None:
            select = []
        rules = list(select)
        rules.extend(exclude)
        unsupported, rule = has_unsupported_rule(rules=rules)
        if unsupported:
            message = f"Unsupported Selection found: {rule}"
            logger.error(message)
            raise click.UsageError(message)

    def _get_dir(self, **kwargs) -> str:
        """Calculate the dbt artifact directory and dbt project directory.

        Returns:
            Tuple of (artifact_dir, project_dir)

        """
        artifact_dir = f"{kwargs.get('artifacts_dir') or kwargs.get('dbt_project_dir')}"
        project_dir = f"{kwargs.get('dbt_project_dir') or kwargs.get('artifacts_dir')}"

        if not artifact_dir:
            return (
                default.default_artifact_path(),
                str(Path(default.default_artifact_path()).parent.absolute()),
            )

        artifact_dir = Path(artifact_dir).absolute()
        project_dir = Path(project_dir).absolute()

        if kwargs.get("info_schema"):
            has_artifacts = (artifact_dir / self.dirname_info_schema).is_dir()
        else:
            has_artifacts = (artifact_dir / self.filename_manifest).is_file()
        if not has_artifacts:
            artifact_dir = project_dir / "target"  # try child target

        return (str(artifact_dir), str(project_dir))

    def _get_selection(self, **kwargs) -> list[str]:
        """Override the Selection using dbt's one with `--dbt`."""
        if not self.dbt:
            raise click.UsageError("Flag `--dbt` need to be enabled")

        return self.dbt.get_selection(
            select_rules=kwargs.get("select"),
            exclude_rules=kwargs.get("exclude"),
        )

    def _read_manifest(
        self,
        mp: str,
        mv: Optional[int] = None,
        policies: Optional[list[str]] = None,
    ):
        """Read the Manifest content.

        Args:
            mp: manifest.json file path
            mv: Manifest version (None for auto-detect)
            policies: Validation relaxation policy names (None = all registered)

        Returns:
            Manifest object

        """
        if mv is None:
            detected_version = default.default_manifest_version(artifacts_dir=mp)
            if detected_version:
                mv = int(detected_version)
                logger.info(f"Auto-detected manifest version: {mv}")

        cli_messaging.check_existence(mp, self.filename_manifest)
        conditional = f" or provided version {mv} is incorrect" if mv else ""
        with cli_messaging.handle_read_errors(self.filename_manifest, conditional):
            return file_handlers.read_manifest(path=mp, version=mv, policies=policies)

    def _read_catalog(
        self,
        cp: str,
        cv: Optional[int] = None,
        policies: Optional[list[str]] = None,
    ):
        """Read the Catalog content.

        Args:
            cp: catalog.json file path
            cv: Catalog version (None for auto-detect)
            policies: Validation relaxation policy names (None = all registered)

        Returns:
            Catalog object, or None when catalog.json is absent (columns then come
            from the manifest only, so warehouse data types are unknown)

        """
        if not (Path(cp) / self.filename_catalog).is_file():
            logger.warning(
                f"{self.filename_catalog} not found in {cp}: columns fall back to the manifest "
                "(no warehouse data types)"
            )
            return None

        if cv is None:
            detected_version = default.default_catalog_version(artifacts_dir=cp)
            if detected_version:
                cv = int(detected_version)
                logger.info(f"Auto-detected catalog version: {cv}")

        with cli_messaging.handle_read_errors(self.filename_catalog):
            return file_handlers.read_catalog(path=cp, version=cv, policies=policies)

    def _read_info_schema(self, path: str):
        """Read the dbt 2.0 parquet info schema.

        Args:
            path: info_schema/v1 directory path

        Raises:
            click.FileError: The directory does not exist or its content is unreadable
            click.UsageError: pyarrow is not installed

        Returns:
            InfoSchema object

        """
        if not Path(path).is_dir():
            raise click.FileError(
                path, "Info schema directory does not exist, run dbt with `--generate-info-schema` to produce it"
            )
        with cli_messaging.handle_read_errors(path):
            try:
                return parse_info_schema(path)
            except OptionalDependencyError as e:
                raise click.UsageError(
                    "Reading the dbt info schema needs pyarrow: pip install 'dbterd[info-schema]'"
                ) from e

    def _save_result(self, path, data):
        """Save ERD data to file.

        Args:
            path: Output directory path
            data: Tuple of (filename, content)

        Raises:
            click.FileError: Cannot save the file

        """
        try:
            file_path = f"{path}/{data[0]}"
            with open(file_path, "w", encoding="utf-8") as f:
                logger.info(f"Output saved to {file_path}")
                f.write(data[1])
        except OSError as e:
            logger.error(str(e))
            raise click.FileError(f"Could not save the output: {e!s}") from e

    def _set_single_node_selection(self, manifest, node_unique_id: str, type: Optional[str] = None, **kwargs) -> dict:
        """Override the Selection for the specific manifest node.

        Args:
            manifest: Manifest data
            node_unique_id: Manifest node unique ID
            type: Manifest type (None for file, "metadata" or "info_schema")

        Returns:
            Edited kwargs dict

        """
        if not node_unique_id:
            return kwargs

        algo_adapter = self.load_algo(name=kwargs["algo"])
        kwargs["select"] = algo_adapter.find_related_nodes_by_id(
            manifest=manifest, node_unique_id=node_unique_id, type=type, **kwargs
        )
        kwargs["exclude"] = []

        return kwargs

    @staticmethod
    def _resolve_validation_policies(relax_policies: object) -> Optional[list[str]]:
        """Resolve the configured ``relax-policies`` value to a policy-name list.

        Accepts either a list (from ``.dbterd.yml`` / ``pyproject.toml``) or a
        comma-separated string (from the ``--relax-policies`` CLI option).

        Args:
            relax_policies: The raw ``relax-policies`` value. ``None`` (absent) means use
                all registered policies; any provided value (even empty) fully overrides
                that — an empty list/string yields strict validation.

        Returns:
            ``None`` to apply all registered policies, otherwise the explicit list.

        Raises:
            click.UsageError: If ``relax_policies`` is neither a string nor a list.

        """
        if relax_policies is None:
            return None
        if isinstance(relax_policies, str):
            return [name.strip() for name in relax_policies.split(",") if name.strip()]
        if isinstance(relax_policies, (list, tuple)):
            return [str(name).strip() for name in relax_policies]
        raise click.UsageError(
            f"`relax-policies` must be a list or comma-separated string, got: {type(relax_policies).__name__}"
        )

    def _run_by_strategy(self, node_unique_id: Optional[str] = None, **kwargs) -> tuple[list[Table], list[Ref]]:
        """Local File - Read artifacts and export the diagram file following the target."""
        if kwargs.get("dbt_cloud"):
            DbtCloudArtifact(**kwargs).get(artifacts_dir=kwargs.get("artifacts_dir"))

        if kwargs.get("info_schema"):
            manifest = self._read_info_schema(kwargs["info_schema"])
            catalog = "info_schema"
        else:
            policies = self._resolve_validation_policies(kwargs.get("relax_policies"))
            manifest = self._read_manifest(
                mp=kwargs.get("artifacts_dir"),
                mv=kwargs.get("manifest_version"),
                policies=policies,
            )
            catalog = self._read_catalog(
                cp=kwargs.get("artifacts_dir"),
                cv=kwargs.get("catalog_version"),
                policies=policies,
            )

        if node_unique_id:
            kwargs = self._set_single_node_selection(
                manifest=manifest,
                node_unique_id=node_unique_id,
                type="info_schema" if catalog == "info_schema" else None,
                **kwargs,
            )

        # Load adapters
        algo_adapter = self.load_algo(name=kwargs["algo"])
        target_adapter = self.load_target(name=kwargs["target"])

        # Parse artifacts to get tables and relationships
        tables, relationships = algo_adapter.parse(manifest=manifest, catalog=catalog, **kwargs)

        # Generate ERD content
        result = target_adapter.run(tables=tables, relationships=relationships, manifest=manifest, **kwargs)

        if not kwargs.get("api"):
            self._save_result(path=kwargs.get("output"), data=result)

        return result[1]

    def _run_metadata_by_strategy(self, **kwargs) -> tuple[list[Table], list[Ref]]:
        """Metadata - Read artifacts and export the diagram file following the target."""
        data = DbtCloudMetadata(**kwargs).query_erd_data()

        # Load adapters
        algo_adapter = self.load_algo(name=kwargs["algo"])
        target_adapter = self.load_target(name=kwargs["target"])

        # Parse metadata to get tables and relationships
        tables, relationships = algo_adapter.parse(manifest=data, catalog="metadata", **kwargs)

        # Generate ERD content
        result = target_adapter.run(tables=tables, relationships=relationships, **kwargs)

        if not kwargs.get("api"):
            self._save_result(path=kwargs.get("output"), data=result)

        return result[1]
