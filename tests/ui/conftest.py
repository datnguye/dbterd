from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import threading

import pytest


PAGES = Path(__file__).parent / "pages"


@pytest.fixture(scope="session")
def site(tmp_path_factory) -> tuple[Path, str]:
    """Serve the renderer pages, and the files the tests render, from one local folder."""
    root = tmp_path_factory.mktemp("site")
    for page in PAGES.iterdir():
        shutil.copy(page, root / page.name)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield root, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
