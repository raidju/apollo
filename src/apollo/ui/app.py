"""
app.py: opens Apollo's window.

    uv run python -m apollo ui            open the new GUI
    APOLLO_DEBUG=1 ...                    also open the browser dev tools

The window shows web/index.html. Python and the page talk through the
Api object in api.py.
"""

from __future__ import annotations

import os
import pathlib

from apollo.paths import songs_root
from apollo.ui.api import Api

WEB_DIR = pathlib.Path(__file__).parent / "web"
BACKGROUND = "#0d0b1e"  # same as --ground in tokens.css, so there is no white flash


def main(self_check: str | None = None) -> None:
    """Open the window. With self_check, test it, write a report there, and close."""
    import webview  # imported here so tests can load this package without pywebview

    api = Api(songs_root())
    window = webview.create_window(
        "Apollo",
        url=str(WEB_DIR / "index.html"),
        js_api=api,
        width=1280,
        height=800,
        min_size=(1100, 700),
        background_color=BACKGROUND,
    )
    api._window = window
    window.events.closed += api._shutdown
    api._continue_preps()
    debug = os.environ.get("APOLLO_DEBUG") == "1"
    if self_check:
        from apollo.ui import selfcheck

        webview.start(selfcheck.run, (window, self_check), debug=debug)
    else:
        webview.start(debug=debug)


if __name__ == "__main__":
    main()
