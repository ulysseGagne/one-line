# src/export.py
"""
Turn a route into a line of coordinates, and write GPX files.
"""

import os
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from src.geo import edge_coords


def route_coordinates(graph, path):
    """
    The (lat, lon) points of a route given as a list of corners.

    Between two corners joined by several streets, the route takes the longest,
    as the solver does.
    """
    coords = []
    for u, v in zip(path, path[1:]):
        key = max(graph[u][v], key=lambda k: graph[u][v][k].get("length", 0))
        for point in edge_coords(graph, u, v, key):
            if not coords or point != coords[-1]:
                coords.append(point)
    return coords


def _write_gpx(filepath, name, segments):
    """Write lists of (lat, lon) as one GPX track, one segment each."""
    body = "\n".join(
        "    <trkseg>\n"
        + "\n".join(f'      <trkpt lat="{lat}" lon="{lon}"></trkpt>' for lat, lon in points)
        + "\n    </trkseg>"
        for points in segments
    )
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(f'''<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="one-line" xmlns="http://www.topografix.com/GPX/1/1">
  <metadata>
    <name>{escape(name)}</name>
    <time>{datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}</time>
  </metadata>
  <trk>
    <name>{escape(name)}</name>
{body}
  </trk>
</gpx>
''')


def export_route_gpx(graph, path, location, filepath):
    """Save a route as a GPX file, ready for a watch or a phone."""
    _write_gpx(filepath, f"{location}, in one line", [route_coordinates(graph, path)])


def export_streets_gpx(graph, location, slug):
    """
    Save every street the solver may use, to check the edits before a long run.
    """
    filepath = os.path.join("output", f"{slug}_streets.gpx")
    _write_gpx(filepath, f"{location}, the streets left to choose from",
               [edge_coords(graph, u, v, k) for u, v, k in graph.edges(keys=True)])
    print(f"  Streets saved, to check them on a map: {filepath}")
