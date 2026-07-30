#!/usr/bin/env python3
# ----------------------------------------------------------------------
# Copyright (c) 2026 LanDen Labs - Dennis Lang
# https://landenlabs.com
# ----------------------------------------------------------------------
"""QGraphicsView-based map widget: static world-border background layer
plus a toggleable shapefile-feature overlay layer.

Each feature is its own QGraphicsPathItem (needed for per-feature
click/right-click selection), cached in device coordinates so panning
re-blits the cached pixmap instead of re-rasterizing every antialiased
path on every frame. An earlier version merged all same-kind features
into one QGraphicsPathItem per layer to cut per-item overhead; for a
layer with a very large total vertex count (e.g. ~14M across ~1800
features in a real-world test file) that made things far worse, since
Qt then has to rasterize one enormous path into a single cache surface
instead of many independently-sized ones. Real per-feature vertex counts
are trimmed in shp_loader (Douglas-Peucker simplification) instead --
see shp_loader.SIMPLIFY_TOLERANCE_DEG.
"""

from PyQt6.QtCore import Qt, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QGraphicsItem, QGraphicsPathItem, QGraphicsScene, QGraphicsView, QMenu,
)

import geo_loader

BORDER_PEN = QPen(QColor(90, 90, 90))

POINT_PEN = QPen(QColor(150, 20, 20))
POINT_BRUSH = QBrush(QColor(230, 60, 40, 220))
LINE_PEN = QPen(QColor(20, 90, 200))
POLYGON_PEN = QPen(QColor(210, 120, 20))
POLYGON_BRUSH = QBrush(QColor(255, 170, 50, 90))

SELECT_PEN = QPen(QColor(0, 150, 255))
SELECT_BRUSH = QBrush(QColor(100, 180, 255, 140))

POINT_RADIUS = 5.0
MIN_SCALE = 0.5
MAX_SCALE = 4000.0


class MapView(QGraphicsView):
    feature_selected = pyqtSignal(object)  # feature dict, or None when cleared
    cursor_moved = pyqtSignal(QPointF)
    cursor_left = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QBrush(QColor(210, 228, 240)))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        for pen in (BORDER_PEN, POINT_PEN, LINE_PEN, POLYGON_PEN, SELECT_PEN):
            pen.setCosmetic(True)
        BORDER_PEN.setWidthF(1.0)
        POINT_PEN.setWidthF(1.5)
        LINE_PEN.setWidthF(2.0)
        POLYGON_PEN.setWidthF(1.5)
        SELECT_PEN.setWidthF(2.5)

        self._world_rect = QRectF()
        self._feature_items = []  # list of (QGraphicsItem, feature_dict)
        self._selected_item = None

    # -- Background world-border layer -----------------------------------

    def load_borders(self, borders):
        self._scene.clear()
        self._feature_items = []
        self._selected_item = None
        for border in borders:
            item = QGraphicsPathItem(border["path"])
            item.setPen(BORDER_PEN)
            item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            item.setZValue(0)
            item.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
            self._scene.addItem(item)

        self._world_rect = self._scene.itemsBoundingRect()
        if self._world_rect.isEmpty():
            self._world_rect = QRectF(-720, -720, 1440, 1440)
        # Generous padding so panning past the map edge still shows something.
        self._scene.setSceneRect(self._world_rect.adjusted(-200, -200, 200, 200))
        self.fit_world()

    # -- Shapefile overlay layer -------------------------------------------

    def load_features(self, features):
        """Replace the shapefile overlay with `features` (see shp_loader),
        each projected lon/lat -> scene coordinates and drawn as a marker
        (point), a stroked path (line), or a filled path (polygon)."""
        self.clear_features()
        for feature in features:
            item = self._build_item(feature)
            if item is None:
                continue
            item.setZValue(10)
            self._scene.addItem(item)
            self._feature_items.append((item, feature))

        if self._feature_items:
            bounds = self._scene.itemsBoundingRect()
            self._scene.setSceneRect(bounds.adjusted(-200, -200, 200, 200))

    def clear_features(self):
        self.clear_selection()
        for item, _feature in self._feature_items:
            self._scene.removeItem(item)
        self._feature_items = []

    def _build_item(self, feature):
        kind = feature["kind"]
        if kind == "point":
            path = QPathBuilder.points_path(feature["points"])
            item = QGraphicsPathItem(path)
            item.setPen(POINT_PEN)
            item.setBrush(POINT_BRUSH)
        elif kind == "line":
            path = QPathBuilder.rings_path(feature["rings"], closed=False)
            item = QGraphicsPathItem(path)
            item.setPen(LINE_PEN)
            item.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        elif kind == "polygon":
            path = QPathBuilder.rings_path(feature["rings"], closed=True)
            item = QGraphicsPathItem(path)
            item.setPen(POLYGON_PEN)
            item.setBrush(POLYGON_BRUSH)
        else:
            return None
        # Cache each item's rendered pixmap in device coordinates: panning
        # (which doesn't change the view's scale) then just re-blits the
        # cache instead of re-rasterizing every antialiased path on every
        # frame.
        item.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
        return item

    # -- Selection -----------------------------------------------------------

    def _items_at(self, scene_pos):
        # Tolerance in scene units for a ~4-screen-pixel click radius,
        # independent of the current zoom level.
        tolerance = 4.0 / max(self.transform().m11(), 1e-6)
        matches = []
        for item, feature in self._feature_items:
            path = item.path()
            rect = path.boundingRect().adjusted(-tolerance, -tolerance, tolerance, tolerance)
            if rect.contains(scene_pos) and \
                    (path.contains(scene_pos) or _near_stroke(path, scene_pos, tolerance)):
                matches.append((item, feature))
        return matches

    def select_feature(self, feature):
        """Select the graphics item matching `feature` by identity (called
        from the attribute table's row-click). None clears the selection."""
        if feature is None:
            self.clear_selection()
            return
        for item, f in self._feature_items:
            if f is feature:
                self._apply_selection(item, f)
                return

    def _apply_selection(self, item, feature):
        self.clear_selection()
        item.setPen(SELECT_PEN)
        item.setBrush(SELECT_BRUSH)
        item.setZValue(11)
        self._selected_item = item
        self.feature_selected.emit(feature)

    def clear_selection(self):
        if self._selected_item is not None:
            for item, feature in self._feature_items:
                if item is self._selected_item:
                    self._restyle(item, feature["kind"])
                    break
            self._selected_item = None
            self.feature_selected.emit(None)

    @staticmethod
    def _restyle(item, kind):
        pen, brush = {
            "point": (POINT_PEN, POINT_BRUSH),
            "line": (LINE_PEN, QBrush(Qt.BrushStyle.NoBrush)),
            "polygon": (POLYGON_PEN, POLYGON_BRUSH),
        }[kind]
        item.setPen(pen)
        item.setBrush(brush)
        item.setZValue(10)

    def contextMenuEvent(self, event):
        scene_pos = self.mapToScene(event.pos())
        matches = self._items_at(scene_pos)
        if not matches:
            return
        menu = QMenu(self)
        action = menu.addAction("Show Attributes")
        if menu.exec(event.globalPos()) is action:
            item, feature = matches[0]
            self._apply_selection(item, feature)

    # -- Cursor tracking / view navigation -----------------------------------

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.clear_selection()
        else:
            super().keyPressEvent(event)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self.cursor_moved.emit(self.mapToScene(event.pos()))

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.cursor_left.emit()

    def fit_world(self):
        if self._world_rect.isEmpty():
            return
        self.fitInView(self._world_rect, Qt.AspectRatioMode.KeepAspectRatio)

    def fit_to_features(self):
        if not self._feature_items:
            self.fit_world()
            return
        bounds = QRectF()
        for item, _feature in self._feature_items:
            bounds = bounds.united(item.sceneBoundingRect())
        self.fitInView(bounds.adjusted(-20, -20, 20, 20), Qt.AspectRatioMode.KeepAspectRatio)

    def zoom_by(self, factor):
        new_scale = self.transform().m11() * factor
        if new_scale < MIN_SCALE or new_scale > MAX_SCALE:
            return
        self.scale(factor, factor)

    def wheelEvent(self, event):
        factor = 1.25 if event.angleDelta().y() > 0 else 1 / 1.25
        self.zoom_by(factor)


def _near_stroke(path, pos, tolerance=3.0):
    """True if `pos` is within `tolerance` scene units of an unfilled path
    (e.g. a polyline), which QPainterPath.contains() never reports for an
    open subpath since there's no enclosed area to test."""
    return path.length() > 0 and QPathBuilder.distance_to_path(path, pos) <= tolerance


class QPathBuilder:
    """Builds QPainterPath objects from projected lon/lat rings/points."""

    @staticmethod
    def rings_path(rings, closed):
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        for ring in rings or []:
            if not ring:
                continue
            x, y = geo_loader.project_lonlat(*ring[0])
            path.moveTo(x, y)
            for lon, lat in ring[1:]:
                x, y = geo_loader.project_lonlat(lon, lat)
                path.lineTo(x, y)
            if closed:
                path.closeSubpath()
        return path

    @staticmethod
    def points_path(points, radius=POINT_RADIUS):
        path = QPainterPath()
        for lon, lat in points or []:
            x, y = geo_loader.project_lonlat(lon, lat)
            path.addEllipse(x - radius, y - radius, radius * 2, radius * 2)
        return path

    @staticmethod
    def distance_to_path(path, pos):
        """Approximate min distance from `pos` to `path` by sampling percent
        positions along it -- good enough for a few-pixel stroke hit test."""
        best = float("inf")
        length = path.length()
        if length <= 0:
            return best
        steps = max(8, min(400, int(length / 2)))
        for i in range(steps + 1):
            pt = path.pointAtPercent(i / steps)
            d = (pt - pos).manhattanLength()
            if d < best:
                best = d
        return best
