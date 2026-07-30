#!/usr/bin/env python3
# ----------------------------------------------------------------------
# Copyright (c) 2026 LanDen Labs - Dennis Lang
# https://landenlabs.com
# ----------------------------------------------------------------------
"""Entry point for the Shapefile Viewer."""

import argparse
import sys

# Import name -> pip package name, for dependencies where they differ.
_PACKAGE_FOR_MODULE = {"shapefile": "pyshp"}


def _exit_missing_dependency(exc):
    package = _PACKAGE_FOR_MODULE.get(exc.name, exc.name)
    print(f"Error: missing required dependency '{package}'.", file=sys.stderr)
    print(
        f"Install dependencies with:\n    {sys.executable} -m pip install -r requirements.txt",
        file=sys.stderr,
    )
    sys.exit(1)


try:
    from PyQt6.QtWidgets import QApplication
    from main_window import MainWindow
except ModuleNotFoundError as exc:
    _exit_missing_dependency(exc)


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Shapefile Viewer")
    parser.add_argument(
        "shp_path",
        nargs="?",
        default=None,
        help="Path to an ESRI shapefile (.shp) to load on startup",
    )
    return parser.parse_args(argv)


def main():
    args = parse_args(sys.argv[1:])
    app = QApplication(sys.argv)
    window = MainWindow(shp_path=args.shp_path)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
