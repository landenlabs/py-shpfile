#!/usr/bin/env python3
# ----------------------------------------------------------------------
# Copyright (c) 2026 LanDen Labs - Dennis Lang
# https://landenlabs.com
# ----------------------------------------------------------------------
"""ESRI shapefile (.shp/.dbf/.shx) reading, via the pyshp library.

Geometry is kept as raw (lon, lat) rings/points -- projection to scene
coordinates happens in geo_loader.project_lonlat so both the shapefile
overlay and the world-border background stay aligned.
"""

import math
import os

import shapefile

# Some real-world shapefiles ship geometry at absurd resolution for a
# world-map-scale viewer -- one test file (Japan warning-area boundaries)
# had 1821 features but 14 million vertices total, some single rings with
# 100,000+ points. Rendering that raw made panning/zooming unusable. Rings
# above SIMPLIFY_MIN_POINTS get a cheap O(n) radial-distance thinning pass
# (drop points closer than SIMPLIFY_TOLERANCE_DEG to the last kept point),
# then a hard per-ring cap as a worst-case backstop so a single pathological
# ring can never blow up rendering cost regardless of how dense the source
# data is. Both are no-ops for the vast majority of ordinary shapefiles.
SIMPLIFY_MIN_POINTS = 300
SIMPLIFY_TOLERANCE_DEG = 0.002  # ~220m at the equator
SIMPLIFY_MAX_POINTS = 300

_POINT_TYPES = {
    shapefile.POINT, shapefile.POINTZ, shapefile.POINTM,
    shapefile.MULTIPOINT, shapefile.MULTIPOINTZ, shapefile.MULTIPOINTM,
}
_LINE_TYPES = {shapefile.POLYLINE, shapefile.POLYLINEZ, shapefile.POLYLINEM}
_POLYGON_TYPES = {shapefile.POLYGON, shapefile.POLYGONZ, shapefile.POLYGONM}


def _shape_kind(shape_type):
    if shape_type in _POINT_TYPES:
        return "point"
    if shape_type in _LINE_TYPES:
        return "line"
    if shape_type in _POLYGON_TYPES:
        return "polygon"
    return None  # NULL, MULTIPATCH, or an unrecognized type -- not drawn


def _shape_to_rings(shape):
    """Split shape.points into rings using the part-start indices in shape.parts."""
    if not shape.points:
        return []
    starts = list(shape.parts) + [len(shape.points)]
    rings = [shape.points[starts[i]:starts[i + 1]] for i in range(len(starts) - 1)]
    return [_simplify_ring(ring) for ring in rings]


def _simplify_ring(ring):
    if len(ring) <= SIMPLIFY_MIN_POINTS:
        return ring
    return _cap_ring(_thin_ring(ring), SIMPLIFY_MAX_POINTS)


def _thin_ring(ring, tolerance=SIMPLIFY_TOLERANCE_DEG):
    """Drop interior points closer than `tolerance` to the last kept point.
    Always keeps the first and last point (so closed rings stay closed)."""
    thinned = [ring[0]]
    last_x, last_y = ring[0]
    for x, y in ring[1:-1]:
        if math.hypot(x - last_x, y - last_y) >= tolerance:
            thinned.append((x, y))
            last_x, last_y = x, y
    thinned.append(ring[-1])
    return thinned if len(thinned) >= 3 else ring


def _cap_ring(ring, max_points):
    """Hard backstop: uniform-stride decimation to at most `max_points`,
    for the rare ring so dense that thinning alone isn't enough."""
    if len(ring) <= max_points:
        return ring
    stride = math.ceil(len(ring) / max_points)
    capped = ring[::stride]
    if capped[-1] != ring[-1]:
        capped.append(ring[-1])
    return capped


def _prj_warning(shp_path):
    """None if the sibling .prj looks like plain geographic lon/lat (or is
    absent, which is assumed WGS84), else a short warning string."""
    prj_path = os.path.splitext(shp_path)[0] + ".prj"
    if not os.path.isfile(prj_path):
        return None
    try:
        with open(prj_path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read().strip()
    except OSError:
        return None
    if text.upper().startswith("GEOGCS"):
        return None
    if text.upper().startswith("PROJCS"):
        return "This shapefile uses a projected coordinate system, not plain lon/lat -- it will not align with the world map background."
    return "Could not confirm this shapefile's coordinate system is lon/lat -- it may not align with the world map background."


class ShapefileLoadError(Exception):
    pass


def load_shapefile(shp_path):
    """Read shp_path (a .shp file) -> dict with fields/features/bbox/warnings.

    features: list of {shape_type, shape_type_name, kind, rings, points, attributes}
      - kind == "point": `points` is a list of (lon, lat); `rings` is None.
      - kind in ("line", "polygon"): `rings` is a list of [(lon, lat), ...]
        parts; `points` is None.
    attributes is {} when the shapefile has no matching .dbf.
    """
    try:
        sf = shapefile.Reader(shp_path)
    except shapefile.ShapefileException as exc:
        raise ShapefileLoadError(str(exc)) from exc

    try:
        fields = [f[0] for f in sf.fields[1:]]  # skip the DeletionFlag field
        has_dbf = True
    except shapefile.ShapefileException:
        fields = []
        has_dbf = False

    features = []
    skipped = 0
    source = sf.iterShapeRecords() if has_dbf else sf.iterShapes()
    for item in source:
        shape = item.shape if has_dbf else item
        kind = _shape_kind(shape.shapeType)
        if kind is None:
            skipped += 1
            continue
        features.append({
            "shape_type": shape.shapeType,
            "shape_type_name": shapefile.SHAPETYPE_LOOKUP.get(shape.shapeType, "Unknown"),
            "kind": kind,
            "points": list(shape.points) if kind == "point" else None,
            "rings": _shape_to_rings(shape) if kind in ("line", "polygon") else None,
            "attributes": item.record.as_dict() if has_dbf else {},
        })

    try:
        bbox = tuple(sf.bbox) if len(sf) else None
    except shapefile.ShapefileException:
        bbox = None

    return {
        "fields": fields,
        "features": features,
        "bbox": bbox,
        "skipped": skipped,
        "has_dbf": has_dbf,
        "shape_type_name": shapefile.SHAPETYPE_LOOKUP.get(sf.shapeType, "Unknown"),
        "prj_warning": _prj_warning(shp_path),
    }
