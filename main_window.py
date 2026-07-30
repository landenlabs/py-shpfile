#!/usr/bin/env python3
# ----------------------------------------------------------------------
# Copyright (c) 2026 LanDen Labs - Dennis Lang
# https://landenlabs.com
# ----------------------------------------------------------------------
"""Main application window: toolbar/menu, MapView, and an attribute table
for the currently-loaded shapefile's .dbf fields."""

import os
import sys
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QAction, QFont, QIcon, QImageReader, QKeySequence, QMovie
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
    QMainWindow, QMessageBox, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QToolBar, QVBoxLayout, QWidget,
)

import geo_loader
import shp_loader
from map_view import MapView
from version import __version__

APP_NAME = "Shapefile Viewer"
WINDOW_TITLE = f"{APP_NAME} - v{__version__} - LanDen Labs 2026"
CURSOR_LABEL_PLACEHOLDER = "Lat: —  Lng: —"
FEATURE_ROLE = Qt.ItemDataRole.UserRole


def resource_path(*parts):
    """Locate a bundled resource (data/, screens/, icon.png) both when run
    from source and when frozen by PyInstaller, which unpacks --add-data
    into _MEIPASS."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base.joinpath(*parts)


BORDERS_PATH = resource_path("data", "world_borders_110m.geojson")


def app_icon():
    path = resource_path("icon.png")
    return QIcon(str(path)) if path.is_file() else QIcon()


class MainWindow(QMainWindow):
    def __init__(self, shp_path=None):
        super().__init__()
        self.setWindowTitle(WINDOW_TITLE)
        self.setWindowIcon(app_icon())
        self.resize(1300, 800)

        self.map_view = MapView()
        self.map_view.cursor_moved.connect(self._on_cursor_moved)
        self.map_view.cursor_left.connect(self._on_cursor_left)
        self.map_view.feature_selected.connect(self._on_feature_selected)

        self._fields = []
        self._features = []
        self._syncing_selection = False

        self._build_menu()
        self._build_toolbar()
        self._build_layout()

        self._load_borders()
        if shp_path:
            self._load_shapefile(shp_path)

    # -- UI construction ---------------------------------------------------

    def _build_menu(self):
        file_menu = self.menuBar().addMenu("&File")

        open_action = QAction("Open Shapefile...", self)
        open_action.setShortcut(QKeySequence("Ctrl+O"))
        open_action.triggered.connect(self._on_open_shapefile)
        file_menu.addAction(open_action)

        close_action = QAction("Close Shapefile", self)
        close_action.triggered.connect(self._on_close_shapefile)
        file_menu.addAction(close_action)

        file_menu.addSeparator()
        exit_action = QAction("Exit", self)
        exit_action.setShortcut(QKeySequence("Ctrl+Q"))
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        view_menu = self.menuBar().addMenu("&View")
        reset_action = QAction("Reset View", self)
        reset_action.triggered.connect(self.map_view.fit_world)
        view_menu.addAction(reset_action)

        fit_action = QAction("Fit to Shapefile", self)
        fit_action.triggered.connect(self.map_view.fit_to_features)
        view_menu.addAction(fit_action)

        view_menu.addSeparator()
        zoom_in_action = QAction("Zoom In", self)
        zoom_in_action.setShortcut(QKeySequence("Ctrl+="))
        zoom_in_action.triggered.connect(lambda: self.map_view.zoom_by(1.25))
        view_menu.addAction(zoom_in_action)

        zoom_out_action = QAction("Zoom Out", self)
        zoom_out_action.setShortcut(QKeySequence("Ctrl+-"))
        zoom_out_action.triggered.connect(lambda: self.map_view.zoom_by(1 / 1.25))
        view_menu.addAction(zoom_out_action)

        help_menu = self.menuBar().addMenu("&Help")
        about_action = QAction("About", self)
        about_action.triggered.connect(self._on_about)
        help_menu.addAction(about_action)

    def _build_toolbar(self):
        toolbar = QToolBar("Map")
        self.addToolBar(toolbar)

        open_action = toolbar.addAction("Open Shapefile...")
        open_action.triggered.connect(self._on_open_shapefile)
        toolbar.addSeparator()

        toolbar.addAction("+", lambda: self.map_view.zoom_by(1.25))
        toolbar.addAction("-", lambda: self.map_view.zoom_by(1 / 1.25))
        toolbar.addAction("Reset View", self.map_view.fit_world)
        toolbar.addAction("Fit to Shapefile", self.map_view.fit_to_features)

    def _build_layout(self):
        attr_panel = QWidget()
        attr_layout = QVBoxLayout(attr_panel)
        attr_layout.addWidget(QLabel("Attributes (click a row to highlight on the map)"))

        self.attr_table = QTableWidget(0, 0)
        self.attr_table.verticalHeader().setVisible(False)
        self.attr_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.attr_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.attr_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.attr_table.itemSelectionChanged.connect(self._on_table_selection_changed)
        attr_layout.addWidget(self.attr_table)

        self.shapefile_status_label = QLabel("No shapefile loaded.")
        self.shapefile_status_label.setWordWrap(True)
        attr_layout.addWidget(self.shapefile_status_label)

        map_panel = QWidget()
        map_layout = QVBoxLayout(map_panel)
        map_layout.setContentsMargins(0, 0, 0, 0)
        map_layout.setSpacing(2)

        self.cursor_label = QLabel(CURSOR_LABEL_PLACEHOLDER)
        self.cursor_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        map_layout.addWidget(self.cursor_label)
        map_layout.addWidget(self.map_view)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(attr_panel)
        splitter.addWidget(map_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([380, 920])
        self.setCentralWidget(splitter)

    # -- Data loading --------------------------------------------------------

    def _load_borders(self):
        borders = geo_loader.load_borders(str(BORDERS_PATH), geo_loader.project_lonlat)
        self.map_view.load_borders(borders)

    def _on_open_shapefile(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open ESRI Shapefile", "", "ESRI Shapefile (*.shp)")
        if path:
            self._load_shapefile(path)

    def _on_close_shapefile(self):
        self._fields = []
        self._features = []
        self.map_view.clear_features()
        self.attr_table.setRowCount(0)
        self.attr_table.setColumnCount(0)
        self.shapefile_status_label.setText("No shapefile loaded.")

    def _load_shapefile(self, path):
        try:
            result = shp_loader.load_shapefile(path)
        except shp_loader.ShapefileLoadError as exc:
            QMessageBox.warning(self, "Open Shapefile failed", f"Could not read shapefile:\n{path}\n\n{exc}")
            return

        self._fields = result["fields"]
        self._features = result["features"]
        self.map_view.load_features(self._features)
        self.map_view.fit_to_features()
        self._populate_table()

        msg = (f"Loaded {len(self._features)} {result['shape_type_name'].lower()} feature(s) "
               f"from {os.path.basename(path)}")
        if result["skipped"]:
            msg += f"  ({result['skipped']} unsupported shape(s) skipped)"
        if not result["has_dbf"]:
            msg += "  -- no matching .dbf found, attributes unavailable"
        self.shapefile_status_label.setText(msg)

        if result["prj_warning"]:
            QMessageBox.warning(self, "Coordinate system warning", result["prj_warning"])

    def _populate_table(self):
        self._syncing_selection = True
        columns = self._fields or ["Feature"]
        self.attr_table.setColumnCount(len(columns))
        self.attr_table.setHorizontalHeaderLabels(columns)
        self.attr_table.setRowCount(len(self._features))
        for row, feature in enumerate(self._features):
            if self._fields:
                values = [feature["attributes"].get(name, "") for name in self._fields]
            else:
                values = [f"{feature['shape_type_name']} #{row + 1}"]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col == 0:
                    # Store the row index, not the feature dict itself --
                    # QTableWidgetItem round-trips values through QVariant,
                    # which copies plain Python dicts instead of preserving
                    # their identity, breaking the `is` check in select_feature.
                    item.setData(FEATURE_ROLE, row)
                self.attr_table.setItem(row, col, item)
        self.attr_table.resizeColumnsToContents()
        self._syncing_selection = False

    # -- Selection sync: attribute table <-> map --------------------------

    def _on_table_selection_changed(self):
        if self._syncing_selection:
            return
        rows = self.attr_table.selectionModel().selectedRows()
        feature = None
        if rows:
            item = self.attr_table.item(rows[0].row(), 0)
            index = item.data(FEATURE_ROLE) if item else None
            feature = self._features[index] if index is not None else None
        self._syncing_selection = True
        self.map_view.select_feature(feature)
        self._syncing_selection = False

    def _on_feature_selected(self, feature):
        if self._syncing_selection:
            return
        self._syncing_selection = True
        if feature is None:
            self.attr_table.clearSelection()
        else:
            row = next((i for i, f in enumerate(self._features) if f is feature), None)
            if row is not None:
                self.attr_table.selectRow(row)
                self.attr_table.scrollToItem(self.attr_table.item(row, 0))
        self._syncing_selection = False

    # -- Cursor position readout -------------------------------------------

    def _on_cursor_moved(self, scene_pos):
        lon, lat = geo_loader.unproject_lonlat(scene_pos.x(), scene_pos.y())
        self.cursor_label.setText(f"Lat: {lat:.3f}  Lng: {lon:.3f}")

    def _on_cursor_left(self):
        self.cursor_label.setText(CURSOR_LABEL_PLACEHOLDER)

    # -- About ---------------------------------------------------------------

    def _on_about(self):
        AboutDialog(self).exec()


def _build_date():
    """Release/build date, derived from version.py's mtime -- set-version.bash
    rewrites version.py on every release, so this tracks the last publish."""
    target = Path(__file__).parent / "version.py"
    try:
        return datetime.fromtimestamp(target.stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        return "unknown"


def _bold_label(text):
    lbl = QLabel(text)
    f = lbl.font()
    f.setBold(True)
    lbl.setFont(f)
    return lbl


_DIALOG_WIDTH = 420
_ANIM_MAX_W = _DIALOG_WIDTH - 32


def _animation_path():
    return resource_path("screens", "landenlabs_400.webp")


def _animation_display_size(path):
    """Return display size that preserves the animation's native aspect ratio."""
    native = QImageReader(str(path)).size()
    if not native.isValid() or native.width() == 0:
        return QSize(_ANIM_MAX_W, _ANIM_MAX_W)
    scale = min(1.0, _ANIM_MAX_W / native.width())
    return QSize(int(native.width() * scale), int(native.height() * scale))


class AboutDialog(QDialog):
    """About box: animated LanDen Labs logo, plays once then freezes."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        self.setModal(True)
        self.setFixedWidth(_DIALOG_WIDTH)

        self._movie = None
        self._final_pixmap = None
        self._last_frame_num = -1

        root = QVBoxLayout(self)
        root.setSpacing(10)
        root.setContentsMargins(16, 16, 16, 16)

        self._anim_label = QLabel()
        self._anim_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        anim_path = _animation_path()
        if anim_path.exists():
            display_size = _animation_display_size(anim_path)
            self._anim_label.setFixedSize(display_size)
            self._movie = QMovie(str(anim_path))
            self._movie.setScaledSize(display_size)
            self._anim_label.setMovie(self._movie)
            self._movie.frameChanged.connect(self._on_frame_changed)
            root.addWidget(self._anim_label, alignment=Qt.AlignmentFlag.AlignCenter)

        header = QHBoxLayout()
        icon_lbl = QLabel()
        icon_lbl.setPixmap(app_icon().pixmap(48, 48))
        header.addWidget(icon_lbl)

        name_font = QFont()
        name_font.setPointSize(15)
        name_font.setBold(True)
        name_lbl = QLabel(APP_NAME)
        name_lbl.setFont(name_font)
        header.addWidget(name_lbl)
        header.addStretch(1)
        root.addLayout(header)

        desc = QLabel(
            f"v{__version__}  —  Draws ESRI shapefile (.shp/.dbf) geometry "
            "over a world map background, with an attribute table for "
            "each feature's .dbf fields."
        )
        desc.setWordWrap(True)
        root.addWidget(desc)

        root.addSpacing(4)

        form = QFormLayout()
        form.setSpacing(5)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.addRow(_bold_label("Author:"), QLabel("Dennis Lang"))
        form.addRow(_bold_label("Built:"), QLabel(_build_date()))
        form.addRow(QLabel(""), QLabel("Created by LanDen Labs (2026)"))

        link = QLabel('<a href="https://landenlabs.com">https://landenlabs.com</a>')
        link.setOpenExternalLinks(True)
        link.setTextFormat(Qt.TextFormat.RichText)
        form.addRow(_bold_label("Web:"), link)

        root.addLayout(form)
        root.addSpacing(6)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)

    def showEvent(self, event):
        super().showEvent(event)
        if self._movie is not None:
            self._last_frame_num = -1
            self._final_pixmap = None
            self._movie.start()

    def _on_frame_changed(self, frame_num):
        # QMovie doesn't expose a reliable "play once" flag for animated WebP.
        # Detect the wrap from the last frame back to frame 0 and freeze on
        # the previously cached final frame.
        if self._movie is None:
            return
        if frame_num == 0 and self._last_frame_num > 0:
            self._movie.stop()
            if self._final_pixmap is not None:
                self._anim_label.setMovie(None)
                self._anim_label.setPixmap(self._final_pixmap)
            return
        self._final_pixmap = self._movie.currentPixmap()
        self._last_frame_num = frame_num
