"""Render dbterd output in the real draw.io and Excalidraw renderers, and check its geometry.

Both renderers are reduced to one shape so every check runs on both:
- tables: card id -> (x, y, width, height)
- rows: card id -> centre heights of its column rows
- edges: (source card, target card, points), points as drawn by the renderer
"""

from pathlib import Path

from playwright.sync_api import Page

from dbterd.api import DbtErd
from dbterd.core.layout.ids import ID_PREFIX


SAMPLES = Path(__file__).parents[2] / "samples"
TOLERANCE = 2
TARGETS = ("drawio", "excalidraw")
NON_ROW_SUFFIXES = ("-t", "-tag", "-name", "-h", "-label")


def generate(target: str, sample: str | Path, out_dir: Path, **params) -> Path:
    """Generate a sample's (or any artifacts folder's) ERD into out_dir, as the CLI would name it."""
    out_dir.mkdir(parents=True, exist_ok=True)
    content = DbtErd(
        target=target, artifacts_dir=str(SAMPLES / sample), entity_name_format="table", output=str(out_dir), **params
    ).get_erd()
    path = out_dir / f"output.{target}"
    path.write_text(content, encoding="utf-8")
    return path


def render(page: Page, site: tuple[Path, str], target: str, path: Path) -> list[dict]:
    """Open a generated file in its renderer (served from the `site` fixture) and return what it laid out."""
    root, base_url = site
    served = root / f"{path.parent.name}-{path.name}"
    served.write_bytes(path.read_bytes())
    page.goto(f"{base_url}/{target}.html?file={served.name}")
    page.wait_for_function("document.title === 'ready'", timeout=60_000)
    return page.evaluate("window.cells" if target == "drawio" else "window.elements")


def normalize(target: str, rendered: list[dict]) -> tuple[dict, dict, list]:
    """Reduce a renderer's output to (tables, rows, edges)."""
    return normalize_drawio(rendered) if target == "drawio" else normalize_excalidraw(rendered)


def normalize_drawio(cells: list[dict]) -> tuple[dict, dict, list]:
    """Read cards, rows and edge paths from the draw.io viewer's cell states."""
    by_id = {cell["id"]: cell for cell in cells}
    tables = {
        cell["id"]: tuple(cell["box"])
        for cell in cells
        if cell["parent"] == "1" and not cell["edge"] and is_dbterd(cell)
    }
    rows: dict[str, list[float]] = {table: [] for table in tables}
    for cell in cells:
        if cell["parent"] in tables and not cell["id"].endswith(NON_ROW_SUFFIXES):
            rows[cell["parent"]].append(cell["box"][1] + cell["box"][3] / 2)
    edges = [
        (card_of(by_id, cell["source"]), card_of(by_id, cell["target"]), cell["points"])
        for cell in cells
        if cell["edge"] and is_dbterd(cell)
    ]
    return tables, rows, edges


def card_of(by_id: dict[str, dict], cell_id: str) -> str:
    """Return the table card a row (or the card itself) belongs to."""
    cell = by_id[cell_id]
    return cell["parent"] if cell["parent"] != "1" else cell_id


def normalize_excalidraw(elements: list[dict]) -> tuple[dict, dict, list]:
    """Read cards, rows and arrow paths from the scene Excalidraw restored."""
    cards = {
        element["id"]: element
        for element in elements
        if element["type"] == "rectangle" and f"{element['id']}-g" in element["groupIds"]
    }
    tables = {card_id: (e["x"], e["y"], e["width"], e["height"]) for card_id, e in cards.items()}
    rows: dict[str, list[float]] = {card_id: [] for card_id in cards}
    for element in elements:
        group = next((g[:-2] for g in element["groupIds"] if g[:-2] in cards), None)
        if element["type"] == "text" and group and not element["id"].endswith(NON_ROW_SUFFIXES):
            rows[group].append(element["y"] + element["height"] / 2)
    edges = [
        (
            element["startBinding"]["elementId"],
            element["endBinding"]["elementId"],
            [(element["x"] + x, element["y"] + y) for x, y in element["points"]],
        )
        for element in elements
        if element["type"] == "arrow" and is_dbterd(element)
    ]
    return tables, rows, edges


def is_dbterd(item: dict) -> bool:
    """Whether dbterd generated this cell or element (rather than a person editing the diagram)."""
    return item["id"].startswith(ID_PREFIX)


def overlaps(a: tuple, b: tuple) -> bool:
    """Whether two (x, y, width, height) boxes overlap by more than the tolerance."""
    return (
        a[0] + a[2] - TOLERANCE > b[0]
        and b[0] + b[2] - TOLERANCE > a[0]
        and a[1] + a[3] - TOLERANCE > b[1]
        and b[1] + b[3] - TOLERANCE > a[1]
    )


def check_layout(tables: dict, rows: dict, edges: list) -> list[str]:
    """Return every alignment problem: overlapping cards, rows outside their card, loose or slanted edges."""
    problems = []
    names = sorted(tables)
    problems += [
        f"{a} overlaps {b}" for i, a in enumerate(names) for b in names[i + 1 :] if overlaps(tables[a], tables[b])
    ]
    for card, heights in rows.items():
        _, y, _, height = tables[card]
        problems += [f"row at {h} outside {card}" for h in heights if not y < h < y + height]
    for source, target, points in edges:
        if len(points) < 2:
            problems.append(f"{source}->{target} has no path")
            continue
        problems += check_end(source, points[0], tables[source], rows[source])
        problems += check_end(target, points[-1], tables[target], rows[target])
        problems += [
            f"{source}->{target} slants at {p}->{q}"
            for p, q in zip(points, points[1:])
            if abs(p[0] - q[0]) > TOLERANCE and abs(p[1] - q[1]) > TOLERANCE
        ]
    return problems


def check_end(card: str, point: tuple, box: tuple, heights: list[float]) -> list[str]:
    """An edge end must touch the card's left or right side, level with one of its rows."""
    x, _, width, _ = box
    on_side = min(abs(point[0] - x), abs(point[0] - x - width)) <= TOLERANCE
    on_row = any(abs(point[1] - h) <= TOLERANCE for h in heights)
    return [] if on_side and on_row else [f"edge end {point} is not on a row side of {card} {box}"]
