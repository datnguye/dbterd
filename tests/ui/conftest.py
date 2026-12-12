from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import threading

import pytest


PAGES = Path(__file__).parent / "pages"
BIG_PROJECT_REPO = "https://github.com/datnguye/ol-data-platform.git"
BIG_PROJECT_BRANCH = "dbt-v2-duckdb"
DBT_V2 = ["uvx", "--quiet", "--prerelease", "allow", "--from", "dbt-core==2.0.0rc15", "dbt"]


@pytest.fixture(scope="session")
def site(tmp_path_factory) -> Iterator[tuple[Path, str]]:
    """Serve the renderer pages, and the files the tests render, from one local folder."""
    root = tmp_path_factory.mktemp("site")
    for page in PAGES.iterdir():
        shutil.copy(page, root / page.name)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield root, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="session")
def big_project(tmp_path_factory) -> Path:
    """Clone a real ~900-model dbt project and build its dbt v2 artifacts on DuckDB: manifest and info schema."""
    if not shutil.which("git") or not shutil.which("uvx"):
        pytest.skip("needs git and uv")
    clone = tmp_path_factory.mktemp("big") / "ol-data-platform"
    subprocess.run(
        ["git", "clone", "--quiet", "--depth", "1", "--branch", BIG_PROJECT_BRANCH, BIG_PROJECT_REPO, str(clone)],
        check=True,
    )
    project = clone / "src" / "ol_dbt"
    env = {**os.environ, "DBT_PROFILES_DIR": str(project)}
    for command in (["deps"], ["parse", "--generate-info-schema"]):
        subprocess.run([*DBT_V2, *command, "--target", "duckdb"], cwd=project, env=env, check=True)
    return project / "target"
