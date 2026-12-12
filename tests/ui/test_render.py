"""Render real dbterd output in the real draw.io viewer and Excalidraw, and check what they drew.

Needs a browser and network access to the renderers' CDNs:
    uv run playwright install chromium
    uv run poe test-ui
Screenshots of every run land in test-results/ for a look by eye.
"""

import pytest

from tests.ui.diagram import check_layout, generate, normalize, render


pytestmark = pytest.mark.ui

TARGETS = ["drawio", "excalidraw"]
SAMPLES = ["jaffle-shop", "dbtresto"]


@pytest.mark.parametrize("sample", SAMPLES)
@pytest.mark.parametrize("target", TARGETS)
def test_diagram_is_aligned(page, site, tmp_path, target, sample):
    path = generate(target, sample, tmp_path / sample)

    rendered = render(page, site[1], site[0], target, path)
    tables, rows, edges = normalize(target, rendered)
    page.screenshot(path=f"test-results/{target}-{sample}.png")

    assert tables and edges
    assert check_layout(tables, rows, edges) == []


CARD_A, CARD_B = (0, 0, 100, 100), (200, 0, 100, 100)


@pytest.mark.parametrize(
    "tables, edges, problem",
    [
        ({"a": CARD_A, "b": (50, 50, 100, 100)}, [], "a overlaps b"),
        ({"a": CARD_A, "b": CARD_B}, [("a", "b", [(100, 33), (200, 50)])], "is not on a row side of a"),
        ({"a": CARD_A, "b": CARD_B}, [("a", "b", [(100, 50), (150, 50), (200, 50)][:1])], "has no path"),
        ({"a": CARD_A, "b": CARD_B}, [("a", "b", [(100, 50), (200, 70)])], "slants"),
    ],
    ids=["overlap", "loose end", "no path", "slanted"],
)
def test_check_layout_catches_misalignment(tables, edges, problem):
    rows = {"a": [50.0, 70.0], "b": [50.0, 70.0]}
    assert any(problem in found for found in check_layout(tables, rows, edges))
