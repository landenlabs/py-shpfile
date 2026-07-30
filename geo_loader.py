#!/usr/bin/env python3
# ----------------------------------------------------------------------
# Copyright (c) 2026 LanDen Labs - Dennis Lang
# https://landenlabs.com
# ----------------------------------------------------------------------
"""World-border GeoJSON loading and lon/lat -> scene-coordinate projection.

Shared by the background world-map layer and the shapefile overlay layer so
both line up on the same projection.
"""

import json
import math

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainterPath


def project_lonlat(lon, lat, scale=100.0):
    """Web-Mercator-style projection.

    WGS84 lon/lat is converted to radians before scaling so the world comes
    out square (matching standard Web Mercator/EPSG:3857 proportions)
    instead of stretched. Latitude is clamped to the usual Mercator-safe
    range.
    """
    lat = max(min(lat, 85.05112878), -85.05112878)
    x = scale * math.radians(lon)
    y = -scale * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return x, y


def unproject_lonlat(x, y, scale=100.0):
    """Inverse of project_lonlat -- scene coordinates back to lon/lat."""
    lon = math.degrees(x / scale)
    lat = math.degrees(2 * math.atan(math.exp(-y / scale)) - math.pi / 2)
    return lon, lat


def _ring_to_path(path, ring, project_fn):
    if not ring:
        return
    x, y = project_fn(ring[0][0], ring[0][1])
    path.moveTo(x, y)
    for lon, lat in ring[1:]:
        x, y = project_fn(lon, lat)
        path.lineTo(x, y)
    path.closeSubpath()


def geometry_to_path(geometry, project_fn):
    """Build a QPainterPath from a GeoJSON Polygon/MultiPolygon.

    Only the exterior ring of each polygon part is used; interior rings
    (holes) are skipped -- this is the background border layer, not a
    precise cartographic renderer, so donut-shaped regions render solid.
    """
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    gtype = geometry.get("type")
    coords = geometry.get("coordinates", [])
    if gtype == "Polygon":
        if coords:
            _ring_to_path(path, coords[0], project_fn)
    elif gtype == "MultiPolygon":
        for polygon in coords:
            if polygon:
                _ring_to_path(path, polygon[0], project_fn)
    return path


def load_borders(path, project_fn):
    """Load country borders GeoJSON -> list of {iso2, name, path}."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    borders = []
    for feature in data.get("features", []):
        props = feature.get("properties", {})
        geometry = feature.get("geometry")
        if not geometry:
            continue
        borders.append({
            "iso2": props.get("ISO_A2", ""),
            "name": props.get("NAME", "Unknown"),
            "path": geometry_to_path(geometry, project_fn),
        })
    return borders
