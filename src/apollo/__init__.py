"""Apollo: tune a guitar, turn a song into a tab, and practice along with it."""


def main():
    """Open the old preview window. The "apollo" command runs this."""
    from apollo.dev_gui import main as _gui_main

    _gui_main()
