# page/build.py
"""
Put the public page together: page/template.html, and the drawing of the
neighborhood with the run laid on its streets. The kilometers are the watch's.
Writes:

    page/index.html                 one file, that asks nothing of any other site
    images/cap-rouge-wide.svg       the same map, for a link's preview or a CV
    images/cap-rouge-square.svg     (the .png beside each is the same, rendered)

The page is online at the address below: its copy, with images/ beside it, is in
the repository of ulyssegagne.com, in public/cap-rouge/. The index.html at the root
of this one only sends people there, from the page's first address.

Run from the repository's folder: python page/build.py
"""

import json
import re
from math import cos, dist, radians

from shapely.geometry import LineString, Point

ADDRESS = "https://ulyssegagne.com/cap-rouge/"


def main():
    with open("page/drawing.json", encoding="utf-8") as f:
        drawing = json.load(f)
    with open("page/search.json", encoding="utf-8") as f:
        search = json.load(f)
    search.pop("about")

    # The run as the watch recorded it, in the drawing's meters
    lat0, lon0 = drawing["origin"]
    per_lat = 111195
    per_lon = per_lat * cos(radians(46.757))
    with open("past-runs/cap-rouge.gpx", encoding="utf-8") as f:
        track = [((float(lon) - lon0) * per_lon, (lat0 - float(lat)) * per_lat)
                 for lat, lon in re.findall(r'<trkpt lat="(\S+)" lon="(\S+)"', f.read())]
    so_far = [0]
    for a, b in zip(track, track[1:]):
        so_far.append(so_far[-1] + dist(a, b))
    total_km = so_far[-1] / 1000

    # The same run, laid on the streets it took: a watch wanders by a few meters, and the
    # street would show from under the line. True all the same: it never crosses itself,
    # and the watch is never far from it.
    line = points(drawing["run"])
    run = LineString(line)
    assert run.is_simple
    assert max(run.distance(Point(p)) for p in track[::10]) < 30

    def at(km):
        # Where the page's own counter shows this distance
        spot = run.interpolate(km / total_km, normalized=True)
        return f"translate({spot.x:.0f} {spot.y:.0f})"

    marks = "".join(
        f'<g transform="{at(km)}"><g><circle r="105"/><text>{km}</text></g></g>' for km in range(10, 61, 10)
    )
    # The stop is a real place: where the watch was, brought onto the line
    stop = drawing["stop"]
    there = track[min(range(len(track)), key=lambda i: abs(so_far[i] - stop["km"] * 1000))]
    spot = run.interpolate(run.project(Point(there)))
    marks += f'<g class="stop" transform="translate({spot.x:.0f} {spot.y:.0f})"><g><circle r="60"/><text x="-105">{stop["name"]}</text></g></g>'

    with open("page/template.html", encoding="utf-8") as f:
        page = f.read()
    for name, value in {
        "ADDRESS": ADDRESS,
        "FRAME": " ".join(map(str, drawing["frame"])),
        "WATER": drawing["river"],
        "STREETS": drawing["streets"],
        "THIRD": drawing["third_streets"],
        "DEAD": drawing["dead_ends"],
        "RUN": drawing["run"],
        "START_X": str(line[0][0]),
        "START_Y": str(line[0][1]),
        "MARKS": marks,
        "KM": f"{total_km:.1f}".replace(".", ","),
        "RUN_KM": f"{total_km:.2f}",
        "SEARCH": json.dumps(search, separators=(",", ":")),
    }.items():
        page = page.replace(f"%%{name}%%", value)
    with open("page/index.html", "w", encoding="utf-8") as f:
        f.write(page)
    print(f"page/index.html: {len(page.encode()) / 1024:.0f} KB, {total_km:.1f} km in {len(line)} points")

    for name, width, height in ("wide", 2400, 1260), ("square", 2000, 2000):
        with open(f"images/cap-rouge-{name}.svg", "w", encoding="utf-8") as f:
            f.write(image(drawing, line, width, height))


def image(drawing, line, width, height, margin=0.055):
    """The map alone, the run in the middle."""
    xs, ys = zip(*line)
    scale = height * (1 - 2 * margin) / (max(ys) - min(ys))
    left = (min(xs) + max(xs)) / 2 - width / scale / 2
    top = min(ys) - height * margin / scale
    frame = f"{left:.0f} {top:.0f} {width / scale:.0f} {height / scale:.0f}"
    stroke = 'fill="none" stroke-linecap="round" stroke-linejoin="round"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="{frame}">\n'
        f'<rect x="{left:.0f}" y="{top:.0f}" width="100%" height="100%" fill="#fff"/>\n'
        f'<path fill="#e9eff3" d="{drawing["river"]}"/>\n'
        f'<path {stroke} stroke="#d2d2d2" stroke-width="13" d="{drawing["streets"]}"/>\n'
        f'<path {stroke} stroke="#fc4c02" stroke-width="26" d="{drawing["run"]}"/>\n'
        f'<circle cx="{line[-1][0]}" cy="{line[-1][1]}" r="52" fill="#222" stroke="#fff" stroke-width="14"/>\n'
        "</svg>\n"
    )


def points(path):
    """The points of an SVG path that only writes how far each one is from the last."""
    steps = [int(n) for n in re.findall(r"-?\d+", path)]
    x, y = steps[:2]
    found = [(x, y)]
    for dx, dy in zip(steps[2::2], steps[3::2]):
        x, y = x + dx, y + dy
        found.append((x, y))
    return found


if __name__ == "__main__":
    main()
