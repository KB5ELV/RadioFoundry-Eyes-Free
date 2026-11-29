# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
# PyInstaller's entry point and `python -m flasher_gui`. PyInstaller runs this file as the top level script, with no
# package around it, so the import is absolute: the package is on the path through --paths, and a relative import here
# fails with "attempted relative import with no known parent package".
import sys

from flasher_gui.main import main

if __name__ == "__main__":
    sys.exit(main())
