"""Starts the packaged new GUI. See apollo-gui.spec."""

import multiprocessing
import sys

if __name__ == "__main__":
    # Song prep starts a second copy of this program; this line sends that
    # copy to its own work instead of opening another window.
    multiprocessing.freeze_support()

    from apollo.ui.app import main

    if len(sys.argv) == 3 and sys.argv[1] == "--self-check":
        main(self_check=sys.argv[2])
    else:
        main()
