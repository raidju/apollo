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

from apollo.letting_go import is_stuck
from apollo.paths import songs_root
from apollo.ui.api import Api
from apollo.ui.window import (
    free_room,
    icon_file,
    opening_size,
    use_own_taskbar_icon,
)

WEB_DIR = pathlib.Path(__file__).parent / "web"
BACKGROUND = "#0d0b1e"  # same as --ground in tokens.css, so there is no white flash


def main(self_check: str | None = None) -> None:
    """Open the window. With self_check, test it, write a report there, and close."""
    import webview  # imported here so tests can load this package without pywebview

    use_own_taskbar_icon()
    api = Api(songs_root())
    window = webview.create_window(
        "Apollo",
        url=str(WEB_DIR / "index.html"),
        js_api=api,
        background_color=BACKGROUND,
        **opening_size(free_room()),
    )
    api._window = window
    window.events.closed += api._shutdown
    api._continue_preps()
    debug = os.environ.get("APOLLO_DEBUG") == "1"
    if self_check:
        from apollo.ui import selfcheck

        webview.start(
            selfcheck.run, (window, self_check), debug=debug, icon=icon_file()
        )
    else:
        webview.start(debug=debug, icon=icon_file())
    api._shutdown()  # the event runs it on another thread, so wait until it is done
    if is_stuck():
        os._exit(0)  # a normal exit would wait for the audio device forever


if __name__ == "__main__":
    main()
