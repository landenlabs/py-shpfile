<table border="0">
  <tr>
    <td>
      <!-- VERSION -->v1.0.0<br>
      <!-- DATE -->29-Jul-2026<br>
      macOS &nbsp;|&nbsp; Windows &nbsp;|&nbsp; Linux<br>
      <a href="https://landenlabs.com">Home</a>
    </td>
    <td>
      <a href="https://landenlabs.com">
        <img src="screens/landenlabs_400.webp" width="300" alt="LanDen Labs">
      </a>
    </td>
  </tr>
</table>

<img src="icon.png" width="72" align="left" alt="Shapefile Viewer icon">

# Shapefile Viewer

A Qt viewer for ESRI shapefiles (`.shp`/`.dbf`) that draws point, polyline, and
polygon geometry over a world-map background, with an attribute table for
each feature's `.dbf` fields.

**By [LanDen Labs](https://github.com/landenlabs) (2026)**

---

## Screenshot

<img src="screens/shpviewer-1.png" alt="Shapefile Viewer showing a loaded polygon shapefile with attribute table">

---

## Features

- **World-map background.** Country borders (Natural Earth 1:110m) drawn as
  the base layer, in the same Web-Mercator-style lon/lat projection used for
  the shapefile overlay, so both line up.
- **Open any ESRI shapefile** via **File → Open Shapefile...** (`Ctrl+O`) or
  the toolbar button. Supports Point, PolyLine, and Polygon shapes (and their
  Z/M variants); polygon holes are rendered correctly via winding-fill.
- **Attribute table.** Every `.dbf` field is shown as a column, one row per
  feature. Shapefiles with no matching `.dbf` still load (geometry only).
- **Two-way selection.** Click a table row to highlight that feature on the
  map; right-click a feature on the map and choose **Show Attributes** to
  select its row in the table.
- **Pan / zoom.** Left-drag to pan, scroll wheel to zoom, or use **Reset
  View** (whole world) / **Fit to Shapefile** (zoom to the loaded layer's
  extent).
- **Coordinate-system check.** If a shapefile ships a `.prj` file that isn't
  plain geographic lon/lat, a warning explains the overlay may not align
  with the background map. Shapefiles with no `.prj` are assumed WGS84.
- **Cursor lat/lng readout** above the map, updated as the mouse moves.

---

## Requirements

- Python 3.9 or later
- PyQt6
- [pyshp](https://github.com/GeospatialPython/pyshp) (`shapefile` module) --
  pure-Python `.shp`/`.dbf`/`.shx` reader, no GDAL/C dependency

```bash
pip install -r requirements.txt
```

---

## Installation

### Run from source

```bash
git clone https://github.com/landenlabs/qt-shpfile.git
cd qt-shpfile
python shp-viewer.py
```

Optionally pass a `.shp` path to load on startup:

```bash
python shp-viewer.py path/to/data.shp
```

### Build a standalone binary

**macOS / Linux**

```bash
pyinstaller --onefile --windowed --name shp-viewer --icon icon.png \
  --add-data "data:data" --add-data "screens:screens" shp-viewer.py
```

**Windows**

```powershell
pyinstaller --onefile --windowed --name shp-viewer --icon icon.ico ^
  --add-data "data;data" --add-data "screens;screens" shp-viewer.py
```

Both commands use [PyInstaller](https://pyinstaller.org) to produce a
self-contained executable.

Pushing a `v*` tag (e.g. `v1.0.0`) triggers `.github/workflows/build.yml`,
which builds macOS and Windows binaries and publishes them to a GitHub
Release automatically.

---

## Usage

1. Launch the app -- the world map background appears immediately.
2. **File → Open Shapefile...** and pick a `.shp` file. Its matching `.dbf`
   (attributes) and `.shx` (index) are read automatically if present
   alongside it.
3. The shapefile's geometry is drawn over the world map and the view zooms
   to its extent. The attribute panel on the left lists one row per feature.
4. Click a row to highlight that feature on the map; right-click a feature
   on the map and choose **Show Attributes** to select its row.
5. **File → Close Shapefile** clears the overlay and table without closing
   the app.

### Coordinate systems

The background map and overlay both assume WGS84 longitude/latitude. Most
shapefiles intended for web/desktop mapping are already in this system. If
a shapefile's `.prj` indicates a projected coordinate system (state plane,
UTM, etc.), a warning is shown -- the shapes will still be drawn using their
raw X/Y values, but won't align with the background map.

---

## Project structure

```
qt-shpfile/
├── shp-viewer.py                # Entry point (argparse: optional .shp path)
├── main_window.py                # MainWindow: menu/toolbar, attribute table, About dialog
├── map_view.py                    # QGraphicsView map: world borders + shapefile overlay
├── geo_loader.py                  # lon/lat <-> scene-coordinate projection, border loading
├── shp_loader.py                  # .shp/.dbf reading (pyshp), .prj coordinate-system check
├── data/world_borders_110m.geojson  # World-map background (Natural Earth 1:110m)
├── version.py                    # Version string (__version__)
├── VERSION                        # Bare X.Y.Z, mirrors version.py
├── set-version.bash              # Bump version, commit, tag, push (macOS/Linux)
├── set-version.ps1               # Bump version, commit, tag, push (Windows)
├── icon.png                      # App icon: title bar, Dock/taskbar, About dialog, README
├── icon.icns                      # App icon baked into the macOS release build
├── icon.ico                       # App icon baked into the Windows release build
├── make-icons.py                  # Regenerate icon.icns/icon.ico from icon.png (Pillow)
├── requirements.txt
├── README.md
├── LICENSE
├── screens/                       # Images used in this README (incl. landenlabs_400.webp)
└── .github/workflows/build.yml    # Tag-triggered build + GitHub Release
```

---

## Releasing

Versions are bumped with `set-version.bash` (or `set-version.ps1` on
Windows), run from the repo root:

```bash
./set-version.bash -version 1.0.1 -message "Fix polygon hole winding for MultiPolygon Z"
```

This updates `VERSION`, `version.py` (`__version__`), and the `<!-- VERSION
-->`/`<!-- DATE -->` markers above, then commits, tags, and pushes -- the
pushed `vX.Y.Z` tag triggers the release build above. The in-app "Built"
date (About dialog) is derived from `version.py`'s file timestamp, so it
tracks the last version bump.

---

## License

Apache 2.0 © [LanDen Labs](https://github.com/landenlabs) 2026
