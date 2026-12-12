"""Render a real ~900-model dbt project (MIT Open Learning, dbt v2 on DuckDB) both ways dbterd reads it.

Opt-in: clones the project and runs dbt v2, so it needs network and a few minutes.
    uv run poe test-ui-big
"""

import pytest

from tests.ui.diagram import check_layout, generate, normalize, render


pytestmark = [pytest.mark.ui, pytest.mark.big]

SCOPES = {"full": {}, "dimensional": {"select": ["wildcard:*.dim_*", "wildcard:*.tfact_*"]}}


@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("info_schema", [False, True], ids=["manifest", "info-schema"])
@pytest.mark.parametrize("target", ["drawio", "excalidraw"])
def test_big_project_is_aligned(page, site, big_project, tmp_path, target, info_schema, scope):
    path = generate(target, big_project, tmp_path / scope, info_schema=info_schema, **SCOPES[scope])

    tables, rows, edges = normalize(target, render(page, site[1], site[0], target, path))
    page.screenshot(path=f"test-results/big-{target}-{'info-schema' if info_schema else 'manifest'}-{scope}.png")

    assert len(tables) > (800 if scope == "full" else 50)
    assert len(edges) > 50
    assert check_layout(tables, rows, edges) == []
