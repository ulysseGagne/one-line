# planner/build.py
"""
Put the planner's page together: planner/template.html, the streets, the search, and the run
as the watch recorded it. Writes planner/index.html, one file that asks nothing of any other site.

The page is online at https://ulyssegagne.com/cap-rouge/planifier/: its copy is in the
repository of ulyssegagne.com, in public/cap-rouge/planifier/.

Run from the repository's folder: python planner/build.py
"""

import json
import re
from math import cos, radians

from shapely.geometry import LineString


def main():
    with open("planner/streets.json", encoding="utf-8") as f:
        streets = json.load(f)
    streets.pop("about")
    with open("page/drawing.json", encoding="utf-8") as f:
        drawing = json.load(f)
    with open("planner/search.js", encoding="utf-8") as f:
        search = f.read()
    with open("planner/template.html", encoding="utf-8") as f:
        page = f.read()

    for name, value in {
        "MAP": json.dumps(streets, ensure_ascii=False, separators=(",", ":")),
        "WATER": drawing["river"],
        "RUN": json.dumps(the_run(drawing["origin"]), separators=(",", ":")),
        "SEARCH": search,
    }.items():
        page = page.replace(f"%%{name}%%", value)
    assert "%%" not in page
    with open("planner/index.html", "w", encoding="utf-8") as f:
        f.write(page)
    print(f"planner/index.html: {len(page.encode()) / 1024:.0f} KB")


def the_run(origin):
    """The watch's own line, wiggles and all, as page/build.py draws it: the first point, then
    how far each point is from the last, in the drawing's meters."""
    per_lat = 111195
    per_lon = per_lat * cos(radians(46.757))
    with open("past-runs/cap-rouge.gpx", encoding="utf-8") as f:
        track = [((float(lon) - origin[1]) * per_lon, (origin[0] - float(lat)) * per_lat)
                 for lat, lon in re.findall(r'<trkpt lat="(\S+)" lon="(\S+)"', f.read())]
    points = [(round(x), round(y)) for x, y in LineString(track).simplify(2.5).coords]
    steps = [points[0]] + [(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(points, points[1:])]
    return [n for step in steps for n in step]


if __name__ == "__main__":
    main()
