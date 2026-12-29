# planner/streets.py
"""
Write the map of the planner, planner/streets.json, from the program's own: the
streets downloaded by prepare.py, with the edits made by hand (edits/).

What changes from the map solve.py searches:
    - it stops at the foot of the Côte de Cap-Rouge, like the page's (page/drawing.json);
    - the dead ends come back: a line can't go through one, but it can start or end there;
    - two streets that cross do so at a corner, so a line that never passes a corner
      twice never crosses itself;
    - a place where only two streets meet isn't a corner: they become one street.

The file: corners [x, y] and streets [corner, corner, meters, name, line], in meters from
the origin of page/drawing.json. The meters are the program's count: a footpath, drawn by
hand to go from one street to another, counts for nothing. Each line goes from its first
corner to its second, as steps from the first corner.

Run from the repository's folder, after prepare.py: python planner/streets.py
"""

import json
import os
import sys
from collections import defaultdict
from math import cos, dist, radians

sys.path.insert(0, os.getcwd())

import networkx as nx
from shapely import STRtree
from shapely.geometry import LineString, Point
from shapely.ops import substring, unary_union

import config
from src import edits, network

# Up the hill, beyond its foot: whoever lives there calls it Sainte-Foy
UP_THE_HILL = {2079940800, 2823708841, 1699553145}

# A street missing from the edited map comes back only if it's this far (meters) from the
# streets already there: closer, it's the other side of the same road.
APART = 25


def main():
    with open("page/drawing.json", encoding="utf-8") as f:
        lat0, lon0 = json.load(f)["origin"]
    per_lat = 111195
    per_lon = per_lat * cos(radians(46.757))

    def place(lat, lon):
        return ((lon - lon0) * per_lon, (lat0 - lat) * per_lat)

    def shape(data):
        return LineString([place(lat, lon) for lon, lat in data["geometry"].coords])

    before = network.load_graph(f"output/{config.SLUG}_graph.pickle")
    matched, found = edits.match(before, edits.load(f"edits/{config.SLUG}.json"))[1::-1]
    after, _, _ = edits.apply(found, matched)
    after.remove_nodes_from(UP_THE_HILL)

    streets = nx.MultiGraph()
    where = {n: place(d["y"], d["x"]) for n, d in after.nodes(data=True)}
    for u, v, data in after.edges(data=True):
        add(streets, where, u, v, shape(data), data["length"], name(data))
    name_the_drawn(streets, before, shape)
    n_edited = streets.number_of_edges()

    bring_back_dead_ends(streets, where, before, place, shape)
    print(f"  {streets.number_of_edges() - n_edited} streets back: dead ends, and streets off the route")
    cross_at_corners(streets, where)
    keep_one_piece(streets)
    only_real_corners(streets, where)

    write(streets, where)


def name(data):
    found = data.get("name")
    return found[0] if isinstance(found, list) else found


def add(streets, where, u, v, line, meters, name):
    """Add a street, its line going from u to v."""
    if Point(line.coords[0]).distance(Point(where[u])) > Point(line.coords[-1]).distance(Point(where[u])):
        line = line.reverse()
    streets.add_edge(u, v, line=line, meters=meters, name=name, first=u)


def name_the_drawn(streets, before, shape):
    """A road drawn by hand often follows a street: it takes its name."""
    named = [(shape(d), name(d)) for *_, d in before.edges(data=True) if name(d)]
    tree = STRtree([line for line, _ in named])
    for *_, data in streets.edges(data=True):
        if data["name"] is None and data["meters"]:
            middle = data["line"].interpolate(0.5, normalized=True)
            nearest = named[tree.nearest(middle)]
            if nearest[0].distance(middle) < 12:
                data["name"] = nearest[1]


def split(streets, where, point, reach, corner_reach=1):
    """The corner there, or a new one on the nearest street, within reach."""
    near = min(streets, key=lambda n: point.distance(Point(where[n])))
    if point.distance(Point(where[near])) < corner_reach:
        return near
    edges = list(streets.edges(keys=True, data=True))
    u, v, key, data = min(edges, key=lambda e: e[3]["line"].distance(point))
    line = data["line"]
    if line.distance(point) > reach:
        return None
    at = line.project(point)
    corner = ("corner", len(where))
    where[corner] = line.interpolate(at).coords[0]
    first = data["first"]
    last = v if first == u else u
    streets.remove_edge(u, v, key)
    share = at / line.length
    add(streets, where, first, corner, substring(line, 0, at), data["meters"] * share, data["name"])
    add(streets, where, corner, last, substring(line, at, line.length), data["meters"] * (1 - share), data["name"])
    return corner


def bring_back_dead_ends(streets, where, before, place, shape):
    """The streets the edits took out that still touch the map: dead ends, above all."""
    here = unary_union([d["line"] for *_, d in streets.edges(data=True)])
    covered = here.buffer(7)
    hill = [Point(place(before.nodes[n]["y"], before.nodes[n]["x"])) for n in UP_THE_HILL if n in before]
    missing = []
    for u, v, data in before.edges(data=True):
        line = shape(data)
        if not (before.nodes[u]["is_main"] and before.nodes[v]["is_main"]) or min(line.distance(h) for h in hill) < 60:
            continue
        # only the part that isn't on the map already
        left = line.difference(covered)
        for part in getattr(left, "geoms", [left]):
            if part.length > 12:
                missing.append((part, data["length"] * part.length / line.length, name(data)))

    # From the streets already there, outward
    grown = True
    while grown:
        grown = False
        for street in list(missing):
            line, meters, title = street
            ends = [Point(line.coords[0]), Point(line.coords[-1])]
            corners = [split(streets, where, end, 9, 14) for end in ends]
            if corners == [None, None]:
                continue
            missing.remove(street)
            grown = True
            along = [line.interpolate(m) for m in range(0, int(line.length), 5)]
            if None not in corners and corners[0] != corners[1] and max(p.distance(here) for p in along) < APART:
                continue
            for i in (0, 1):
                if corners[i] is None:
                    corners[i] = ("end", len(where))
                    where[corners[i]] = ends[i].coords[0]
            line = LineString([where[corners[0]], *line.coords[1:-1], where[corners[1]]])
            add(streets, where, *corners, line, meters, title)


def cross_at_corners(streets, where):
    """Where two streets cross with no corner, make one."""
    while True:
        edges = list(streets.edges(keys=True, data=True))
        tree = STRtree([e[3]["line"] for e in edges])
        for i, (u, v, _, data) in enumerate(edges):
            for j in tree.query(data["line"], predicate="intersects"):
                a, b, _, other = edges[j]
                if j <= i:
                    continue
                shared = [Point(where[n]) for n in {u, v} & {a, b}]
                met = data["line"].intersection(other["line"])
                met = [p.centroid for p in getattr(met, "geoms", [met])]
                met = [p for p in met if all(p.distance(s) > 3 for s in shared)]
                if met:
                    first = split(streets, where, met[0], 1)
                    # the other street, whichever the first split was
                    rest = [e for e in streets.edges(keys=True, data=True)
                            if first not in e[:2] and e[3]["line"].distance(met[0]) < 1]
                    for x, y, key, d in rest:
                        at = d["line"].project(met[0])
                        head, tail = (x, y) if d["first"] == x else (y, x)
                        streets.remove_edge(x, y, key)
                        share = at / d["line"].length
                        add(streets, where, head, first, substring(d["line"], 0, at), d["meters"] * share, d["name"])
                        add(streets, where, first, tail, substring(d["line"], at, d["line"].length),
                            d["meters"] * (1 - share), d["name"])
                    print(f"  a corner where {data['name']} and {other['name']} cross")
                    break
            else:
                continue
            break
        else:
            return


def keep_one_piece(streets):
    pieces = sorted(nx.connected_components(streets), key=len)
    for piece in pieces[:-1]:
        print(f"  {len(piece)} corners apart from the rest, left out")
        streets.remove_nodes_from(piece)


def only_real_corners(streets, where):
    """Two streets that meet alone become one. A loop keeps a corner halfway, where a line can end."""
    for n in list(streets):
        around = list(streets.edges(n, keys=True, data=True))
        if len(around) != 2 or streets.number_of_edges(n, n):
            continue
        (_, a, ka, one), (_, b, kb, two) = around
        into = one["line"] if one["first"] != n else one["line"].reverse()
        out = two["line"] if two["first"] == n else two["line"].reverse()
        title = max(one, two, key=lambda d: d["meters"])["name"]
        if a == b:
            # a loop from a: its halfway corner is n already
            continue
        streets.remove_node(n)
        streets.add_edge(a, b, line=LineString([*into.coords, *out.coords[1:]]),
                         meters=one["meters"] + two["meters"], name=title, first=a)
    for u, v, key, data in list(streets.edges(keys=True, data=True)):
        if u == v:
            split(streets, where, data["line"].interpolate(0.5, normalized=True), 1)


def write(streets, where):
    corners = sorted(streets, key=lambda n: (round(where[n][1]), round(where[n][0])))
    number = {n: i for i, n in enumerate(corners)}
    names, rows, ways = [], [], defaultdict(int)
    for u, v, data in streets.edges(data=True):
        first, last = data["first"], v if data["first"] == u else u
        line = data["line"].simplify(0.8)
        points = [(round(x), round(y)) for x, y in line.coords]
        points[0], points[-1] = (tuple(round(c) for c in where[n]) for n in (first, last))
        if data["name"] not in names:
            names.append(data["name"])
        steps = [c for (ax, ay), (bx, by) in zip(points, points[1:]) for c in (bx - ax, by - ay)]
        rows.append([number[first], number[last], round(data["meters"]), names.index(data["name"]), steps])
        ways[number[first]] += 1
        ways[number[last]] += 1
    rows.sort(key=lambda r: r[:2])
    with open("planner/streets.json", "w", encoding="utf-8") as f:
        f.write('{"about": ' + json.dumps(
            "Cap-Rouge from OpenStreetMap (ODbL), with the edits of edits/cap-rouge.json: made by planner/streets.py, "
            "which says what each number is.", ensure_ascii=False) + ",\n")
        f.write('"names": ' + json.dumps(names, ensure_ascii=False, separators=(",", ":")) + ",\n")
        f.write('"corners": ' + json.dumps([[round(c) for c in where[n]] for n in corners], separators=(",", ":")) + ",\n")
        f.write('"streets": [\n' + ",\n".join(json.dumps(r, separators=(",", ":")) for r in rows) + "\n]}\n")
    dead = sum(1 for n in ways.values() if n == 1)
    print(f"planner/streets.json: {len(corners)} corners ({dead} at the end of a dead end), {len(rows)} streets, "
          f"{sum(r[2] for r in rows) / 1000:.1f} km")


if __name__ == "__main__":
    main()
