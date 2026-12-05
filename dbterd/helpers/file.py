from collections.abc import Iterable
import json
import os
import re
import sys
from typing import Optional, Union

from artifact_parser.core.exceptions import UnknownArtifactError
from artifact_parser.dbt import LazyArtifact, parse_file
from artifact_parser.dbt.generated import parser

# Importing relax_policies registers the built-in policies in the relax-policy registry.
from dbterd.core import relax_policies  # noqa: F401
from dbterd.core.validation_policy import get_relax_policy, known_relax_policies
from dbterd.helpers.log import logger
from dbterd.types import Catalog, Manifest


def _read_lazily(file_path: str, artifact: str, version: Optional[int]) -> LazyArtifact:
    """Open an artifact lazily, insisting on its family and, when given, its version.

    Raises:
        UnknownArtifactError: if the file is another artifact or another version.
    """
    lazy = parse_file(file_path)
    expected = f"https://schemas.getdbt.com/dbt/{artifact}/" + (f"v{version}.json" if version else "")
    schema_version = lazy.metadata.dbt_schema_version
    if not schema_version.startswith(expected):
        raise UnknownArtifactError(f"Expected {expected}, got {schema_version}.")
    return lazy


def extract_artifact_version_from_file(schema_version: str) -> Optional[str]:
    """Extract version number from dbt_schema_version URL.

    Args:
        schema_version: Schema version URL like "https://schemas.getdbt.com/dbt/manifest/v12.json"

    Returns:
        Version string like "12", or None if extraction fails
    """
    # Match pattern like /v12.json or /v12/ with optional leading slash
    match = re.search(r"/?v(\d+)(?:\.json)?(?:/|$)", schema_version)
    if match:
        return match.group(1)
    return None


def get_sys_platform():  # pragma: no cover
    return sys.platform


if get_sys_platform() == "win32":  # pragma: no cover
    from ctypes import WinDLL, c_bool
else:
    WinDLL = None  # pragma: no cover
    c_bool = None  # pragma: no cover


def load_file_contents(path: str, strip: bool = True) -> str:
    path = convert_path(path)
    with open(path, "rb") as handle:
        to_return = handle.read().decode("utf-8")

    if strip:
        to_return = to_return.strip()

    return to_return


def open_json(fp: str) -> dict:
    """Json loading utility, leveraging long path fixes.

    Args:
        fp: File path to JSON file

    Returns:
        Parsed JSON as dictionary
    """
    return json.loads(load_file_contents(fp))


def patch_parser_compatibility(
    artifact: str = "catalog",
    artifact_version: Optional[int] = None,
    policies: Optional[Iterable[str]] = None,
) -> None:
    """
    Conditionally monkey patch artifact-parser Pydantic models for compatibility.

    Relaxes models in the versioned parser module so that newer dbt releases sharing
    the same schema version (e.g. dbt 1.11 still reporting manifest v12) can still be
    parsed. ``policies`` is the list of relaxation policy names to apply, each resolved
    via the relax-policy registry:

    - ``relax_extra_fields``: ``extra=forbid`` becomes ``extra=ignore`` to tolerate
      newly added fields (such as the ``config`` property dbt 1.11 added to macros).
    - ``relax_enum_values``: non-consumed enum fields widen to plain strings to
      tolerate newly added enum values (such as ``javascript`` in ``supported_languages``).

    Args:
        artifact: Artifact type ('manifest' or 'catalog'). Defaults to 'catalog'.
        artifact_version: Artifact schema version (e.g., 12 for v12). Required for patching.
        policies: Policy names to apply. ``None`` applies all registered policies
            (built-in plus any discovered from the ``dbterd.relax_policies`` entry-point
            group); an empty list applies none (strict validation).
    """
    policy_names = known_relax_policies() if policies is None else tuple(policies)
    if not policy_names:
        logger.info(f"Strict validation for {artifact} v{artifact_version} (no relaxation policies)")
        return

    relax_funcs = [get_relax_policy(name) for name in policy_names]
    logger.info(f"Patching {artifact} v{artifact_version} with policies: {', '.join(policy_names)}")

    try:
        artifact_module = __import__(
            f"artifact_parser.dbt.generated.models.{artifact}.{artifact}_v{artifact_version}",
            fromlist=["Metadata"],
        )
        for relax in relax_funcs:
            relax(artifact_module)

        artifact_class_name = f"{artifact.capitalize()}V{artifact_version}"
        artifact_class = getattr(artifact_module, artifact_class_name, None)
        if artifact_class and hasattr(artifact_class, "model_rebuild"):
            artifact_class.model_rebuild(force=True)

    except (ImportError, AttributeError) as e:
        logger.debug(f"Could not patch {artifact} v{artifact_version} metadata: {e}")


MAX_PATH_LENGTH_WITHOUT_PREFIX = 250


def convert_path(path: str) -> str:
    """
    Convert a path which might be >260 characters long, to one that will be writable/readable on Windows.
    On other platforms, this is a no-op.

    Args:
        path (str): Path string

    Returns:
        str: Converted path string

    """
    # some parts of python seem to append '\*.*' to strings, better safe than
    # sorry.
    if len(path) < MAX_PATH_LENGTH_WITHOUT_PREFIX:
        return path
    if supports_long_paths():
        return path

    prefix = "\\\\?\\"
    # Nothing to do
    if path.startswith(prefix):
        return path

    path = win_prepare_path(path)

    # add the prefix. The check is just in case os.getcwd() does something
    # unexpected - I believe this if-state should always be True though!
    if not path.startswith(prefix):
        path = prefix + path
    return path


def supports_long_paths(windll_name="ntdll") -> bool:  # pragma: no cover
    if get_sys_platform() != "win32":
        return True
    # Eryk Sun says to use `WinDLL('ntdll')` instead of `windll.ntdll` because
    # of pointer caching in a comment here:
    # https://stackoverflow.com/a/35097999/11262881
    # I don't know exactly what he means, but I am inclined to believe him as
    # he's pretty active on Python windows bugs!
    else:
        try:
            dll = WinDLL(windll_name)
        except OSError:  # I don't think this happens? you need ntdll to run python
            return False
        # not all windows versions have it at all
        if not hasattr(dll, "RtlAreLongPathsEnabled"):
            return False  # pragma: no cover
        # tell windows we want to get back a single unsigned byte (a bool).
        dll.RtlAreLongPathsEnabled.restype = c_bool
        return dll.RtlAreLongPathsEnabled()


def win_prepare_path(path: str) -> str:  # pragma: no cover
    """Given a windows path, prepare it for use by making sure it is absolute and normalized."""
    path = os.path.normpath(path)

    # if a path starts with '\', splitdrive() on it will return '' for the
    # drive, but the prefix requires a drive letter. So let's add the drive
    # letter back in.
    # Unless it starts with '\\'. In that case, the path is a UNC mount point
    # and splitdrive will be fine.
    if not path.startswith("\\\\") and path.startswith("\\"):
        curdrive = os.path.splitdrive(os.getcwd())[0]
        path = curdrive + path

    # now our path is either an absolute UNC path or relative to the current
    # directory. If it's relative, we need to make it absolute or the prefix
    # won't work. `ntpath.abspath` allegedly doesn't always play nice with long
    # paths, so do this instead.
    if not os.path.splitdrive(path)[0]:
        path = os.path.join(os.getcwd(), path)

    return path


def read_manifest(
    path: str,
    version: Optional[int] = None,
    policies: Optional[Iterable[str]] = None,
    lazy: bool = False,
) -> Union[Manifest, LazyArtifact]:
    """
    Reads in the manifest.json file, with optional version specification.

    Args:
        path (str): manifest.json file path
        version (int, optional): Manifest version. Defaults to None (auto-detect).
        policies (Iterable[str], optional): Validation relaxation policy names. ``None``
            applies all registered policies; an empty list enforces strict validation.
        lazy (bool): Return a ``LazyArtifact`` that parses each field when read, to save
            memory on big files. Defaults to False (the whole model).

    Returns:
        dict: Manifest dict

    """
    if version:
        patch_parser_compatibility(artifact="manifest", artifact_version=version, policies=policies)

    default_parser = "parse_manifest"
    parser_version = f"parse_manifest_v{version}" if version else default_parser
    if not hasattr(parser, parser_version):
        logger.warning(
            "Manifest version is NOT SUPPORTED in current `artifact-parser` package. \n"
            "Please help to try `-mv {version}` option with other value, OR upgrade the package:\n"
            '\tpip install "artifact-parser[dbt]" --upgrade\n'
            "Try falling back to the latest one..."
        )
        parser_version = default_parser
    if lazy:
        pinned = version if parser_version != default_parser else None
        return _read_lazily(f"{path}/manifest.json", "manifest", pinned)
    parse_func = getattr(parser, parser_version)
    return parse_func(manifest=open_json(f"{path}/manifest.json"))


def read_catalog(
    path: str,
    version: Optional[int] = None,
    policies: Optional[Iterable[str]] = None,
    lazy: bool = False,
) -> Union[Catalog, LazyArtifact]:
    """
    Reads in the catalog.json file, with optional version specification.

    Args:
        path (str): catalog.json file path
        version (int, optional): Catalog version. Defaults to None.
        policies (Iterable[str], optional): Validation relaxation policy names. ``None``
            applies all registered policies; an empty list enforces strict validation.
        lazy (bool): Return a ``LazyArtifact`` that parses each field when read, to save
            memory on big files. Defaults to False (the whole model).

    Returns:
        dict: Catalog dict

    """
    if version:
        patch_parser_compatibility(artifact="catalog", artifact_version=version, policies=policies)

    default_parser = "parse_catalog"
    parser_version = f"parse_catalog_v{version}" if version else default_parser
    if not hasattr(parser, parser_version):
        logger.warning(
            "Catalog version is NOT SUPPORTED in current `artifact-parser` package. \n"
            "Please help to try `-mv {version}` option with other value, OR upgrade the package:\n"
            '\tpip install "artifact-parser[dbt]" --upgrade\n'
            "Try falling back to the latest one..."
        )
        parser_version = default_parser
    if lazy:
        pinned = version if parser_version != default_parser else None
        return _read_lazily(f"{path}/catalog.json", "catalog", pinned)
    parse_func = getattr(parser, parser_version)
    return parse_func(catalog=open_json(f"{path}/catalog.json"))


def write_json(data: str, path: str) -> None:
    """Persist json data to file.

    Args:
        data: Json string data
        path: File path
    """
    with open(path, "w", encoding="utf-8") as file:
        file.write(data)
