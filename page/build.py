# page/build.py
"""
Put the public page together: page/template.html, the run as the watch
recorded it, and the drawing of the neighborhood. Writes:

    index.html                      one file, that asks nothing of any other site
    images/cap-rouge-wide.svg       the same map, for a link's preview or a CV
    images/cap-rouge-square.svg     (the .png beside each is the same, rendered)

Run from the repository's folder: python page/build.py
"""

import json
import re
from math import cos, dist, radians

from shapely.geometry import LineString

ADDRESS = "https://ulyssegagne.github.io/one-line/"


def main():
    with open("page/drawing.json", encoding="utf-8") as f:
        drawing = json.load(f)
    with open("page/search.json", encoding="utf-8") as f:
        search = json.load(f)
    search.pop("about")

    # The run, in the drawing's meters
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

    # Lighter by 2.5 m at most, and still true: the line never crosses itself
    line = [(round(x), round(y)) for x, y in LineString(track).simplify(2.5).coords]
    assert LineString(line).is_simple

    def at(km):
        x, y = track[min(range(len(track)), key=lambda i: abs(so_far[i] - km * 1000))]
        return f"translate({x:.0f} {y:.0f})"

    marks = "".join(
        f'<g transform="{at(km)}"><g><circle r="105"/><text>{km}</text></g></g>' for km in range(10, 61, 10)
    )
    stop = drawing["stop"]
    marks += f'<g class="stop" transform="{at(stop["km"])}"><g><circle r="60"/><text x="-105">{stop["name"]}</text></g></g>'

    with open("page/template.html", encoding="utf-8") as f:
        page = f.read()
    for name, value in {
        "ADDRESS": ADDRESS,
        "FRAME": " ".join(map(str, drawing["frame"])),
        "WATER": drawing["river"],
        "STREETS": drawing["streets"],
        "THIRD": drawing["third_streets"],
        "DEAD": drawing["dead_ends"],
        "RUN": relative(line),
        "END_X": str(line[-1][0]),
        "END_Y": str(line[-1][1]),
        "MARKS": marks,
        "KM": f"{total_km:.1f}".replace(".", ","),
        "RUN_KM": f"{total_km:.2f}",
        "SEARCH": json.dumps(search, separators=(",", ":")),
    }.items():
        page = page.replace(f"%%{name}%%", value)
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(page)
    print(f"index.html: {len(page.encode()) / 1024:.0f} KB, {total_km:.1f} km in {len(line)} points")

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
        f'<path {stroke} stroke="#111" stroke-width="26" d="{relative(line)}"/>\n'
        f'<circle cx="{line[-1][0]}" cy="{line[-1][1]}" r="52" fill="#fc4c02" stroke="#fff" stroke-width="14"/>\n'
        "</svg>\n"
    )


def relative(points):
    """An SVG path that only writes how far each point is from the last."""
    (x, y), rest = points[0], zip(points, points[1:])
    return f"M{x} {y}l" + " ".join(f"{bx - ax} {by - ay}" for (ax, ay), (bx, by) in rest).replace(" -", "-")


if __name__ == "__main__":
    main()
