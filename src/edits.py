# src/edits.py
"""
The edits made by hand on the map: read them, match them to the streets
as OpenStreetMap has them today, apply them.

A corner is named by its OpenStreetMap number, and the file also keeps where
each one is. OpenStreetMap changes all the time: when a corner's number is
gone, its position finds it again. A street is named by its two corners and
by the point halfway along it.

The file, edits/<neighborhood>.json:
    corners         {number: [lat, lon]} for every corner named below
    deleted_nodes   [number]
    deleted_edges   [{u, v, at: [lat, lon]}]
    split_edges     [{u, v, at, pieces: [{from, to, coords}]}], the streets
                    replaced by pieces of themselves
    included_nodes  [number], corners taken from next door
    created_nodes   [{id: "new_0", lat, lon}]
    created_edges   [{from, to, type}], type "road", or "path" for a shortcut
                    that doesn't count toward the distance
    start_nodes, end_nodes   [number or "new_0"]
"""

import json
import os
from collections import defaultdict
from math import cos, radians

import networkx as nx
from shapely import STRtree
from shapely.geometry import LineString, Point

from src.geo import edge_coords, haversine, nearest_on_polyline, polyline_length

# How far from its old place (meters) a corner or a street is looked for when
# its number is gone, and how close two lines must run to be the same street.
CORNER_REACH = 25
STREET_REACH = 10
SAME_STREET = 5


LISTS = ("deleted_nodes", "deleted_edges", "split_edges", "included_nodes",
         "created_nodes", "created_edges", "start_nodes", "end_nodes")


def empty():
    """Edits that change nothing."""
    return {"corners": {}, **{name: [] for name in LISTS}}


def check(edits):
    """Raise a ValueError unless `edits` has the shape described above."""
    if not isinstance(edits, dict) or any(name not in edits for name in ("corners", *LISTS)):
        raise ValueError("not an edits file made by this program")


def load(filepath):
    """Read an edits file."""
    with open(filepath, encoding="utf-8") as f:
        edits = json.load(f)
    check(edits)
    return edits


def save(filepath, edits):
    """Write an edits file, always in the same order so its changes read well in git."""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    by_name = lambda item: json.dumps(item, sort_keys=True)
    ordered = {"corners": dict(sorted(edits["corners"].items(), key=lambda c: int(c[0])))}
    for name in LISTS:
        ordered[name] = edits[name] if name.startswith("created") else sorted(edits[name], key=by_name)
    # Written aside, then swapped in: a crash can't leave half a file.
    with open(filepath + ".tmp", "w", encoding="utf-8") as f:
        f.write("{\n")
        f.write(",\n".join(
            f' "{name}": ' + _one_per_line(value) for name, value in ordered.items()
        ))
        f.write("\n}\n")
    os.replace(filepath + ".tmp", filepath)


def _one_per_line(value):
    """JSON with one corner or street per line."""
    if not value:
        return json.dumps(value)
    if isinstance(value, dict):
        lines = [f"{json.dumps(k)}: {json.dumps(v)}" for k, v in value.items()]
        return "{\n  " + ",\n  ".join(lines) + "\n }"
    return "[\n  " + ",\n  ".join(json.dumps(v) for v in value) + "\n ]"


def edge_keys(graph):
    """Name every street "u-v_i" (i tells apart streets that share both corners)."""
    seen = defaultdict(int)
    keys = {}
    for u, v, k in graph.edges(keys=True):
        pair = (min(u, v), max(u, v))
        keys[f"{pair[0]}-{pair[1]}_{seen[pair]}"] = (u, v, k)
        seen[pair] += 1
    return keys


def match(graph, edits):
    """
    Find every corner and street named in `edits` in the graph of today.

    Returns (graph, matched, lost):
        graph    the same graph, with the corners put back that OpenStreetMap
                 dropped but that the edits need
        matched  the same edits, naming only corners and streets the graph has
        lost     what couldn't be found, as [{what, at: [lat, lon]}]
    """
    lost = []
    positions = {int(n): tuple(at) for n, at in edits["corners"].items()}
    created = {n["id"]: (n["lat"], n["lon"]) for n in edits["created_nodes"]}
    graph, moved = _put_back_corners(graph, positions)

    def corner(name):
        """Today's name for a corner, or None."""
        return name if name in created or name in graph else moved.get(name)

    def position(name):
        return created[name] if name in created else (graph.nodes[name]["y"], graph.nodes[name]["x"])

    def corners(names, what):
        result = {}
        for name in names:
            if corner(name) is None:
                lost.append({"what": what, "at": positions.get(name)})
            else:
                result[corner(name)] = True
        return list(result)

    keys = edge_keys(graph)
    coords = {key: edge_coords(graph, *edge) for key, edge in keys.items()}
    between = defaultdict(list)
    for key, (u, v, _) in keys.items():
        between[frozenset((u, v))].append(key)

    def street(edge, what):
        """Today's key for a street, or None."""
        away = lambda key: nearest_on_polyline(*edge["at"], coords[key])[0]
        candidates = between.get(frozenset((corner(edge["u"]), corner(edge["v"]))))
        nearest = min(candidates or coords, key=away)
        if candidates or away(nearest) <= STREET_REACH:
            return nearest
        lost.append({"what": what, "at": edge["at"]})
        return None

    def drawn(edge, what):
        """An edge made by hand, between today's corners, or None."""
        a, b = corner(edge["from"]), corner(edge["to"])
        if a is None or b is None:
            lost.append({"what": what, "at": positions.get(edge["from"] if a is None else edge["to"])})
            return None
        # The ends follow their corners, should OpenStreetMap have moved them.
        line = [position(a), *map(tuple, edge.get("coords", [])[1:-1]), position(b)]
        return {**edge, "from": a, "to": b, "coords": line}

    deleted = dict.fromkeys(filter(None, (street(e, "deleted street") for e in edits["deleted_edges"])))
    split = {}
    created_edges = []
    for edge in edits["split_edges"]:
        key = street(edge, "split street")
        if key is None:
            continue  # its pieces go with it: that street isn't there anymore
        split[key] = None
        for piece in edge["pieces"]:
            created_edges.append(drawn({**piece, "type": "road", "parent": key}, "split street"))
    for edge in edits["created_edges"]:
        created_edges.append(drawn(edge, f"drawn {edge['type']}"))
    created_edges = [e for e in created_edges if e and (e["from"] != e["to"] or len(e["coords"]) > 2)]

    # A road made by hand along an existing street replaces it. Both together
    # would let the route take the same street twice.
    covered = _streets_under(coords)
    for edge in created_edges:
        if edge["type"] == "road":
            for key in covered(edge["coords"]):
                split[key] = None
                edge.setdefault("parent", key)

    return graph, {
        "deleted_nodes": corners(edits["deleted_nodes"], "deleted corner"),
        "deleted_edges": [key for key in deleted if key not in split],
        "split_edges": list(split),
        "included_nodes": corners(edits["included_nodes"], "included corner"),
        "created_nodes": edits["created_nodes"],
        "created_edges": created_edges,
        "start_nodes": corners(edits["start_nodes"], "start"),
        "end_nodes": corners(edits["end_nodes"], "end"),
    }, lost


def _put_back_corners(graph, positions):
    """
    Deal with the corners whose number is gone from OpenStreetMap.

    Most were replaced: another corner stands in the same place. Some lost the
    side street that made them a corner, and are now a point like any other
    along a street: put those back, under their number.

    Returns (graph, {old number: number of the corner in its place}).
    """
    moved = {}
    gone = {n: at for n, at in positions.items() if n not in graph}
    if gone:
        graph = graph.copy()
    for name, at in gone.items():
        nearest = min(graph, key=lambda n: haversine(*at, graph.nodes[n]["y"], graph.nodes[n]["x"]))
        if haversine(*at, graph.nodes[nearest]["y"], graph.nodes[nearest]["x"]) <= CORNER_REACH:
            moved[name] = nearest
            continue
        (distance, i, place), edge = min(
            ((nearest_on_polyline(*at, edge_coords(graph, *edge)), edge) for edge in graph.edges(keys=True)),
            key=lambda found: found[0],
        )
        if distance > STREET_REACH:
            continue
        u, v, k = edge
        coords, data = edge_coords(graph, u, v, k), dict(graph.edges[u, v, k])
        main = graph.nodes[u]["is_main"] or graph.nodes[v]["is_main"]
        graph.remove_edge(u, v, k)
        graph.add_node(name, y=place[0], x=place[1], is_main=main,
                       neighborhood=graph.nodes[u if graph.nodes[u]["is_main"] else v]["neighborhood"])
        for a, b, piece in ((u, name, [*coords[:i + 1], place]), (name, v, [place, *coords[i + 1:]])):
            geometry = LineString([(lon, lat) for lat, lon in piece])
            graph.add_edge(a, b, **{**data, "length": polyline_length(piece), "geometry": geometry})
    return graph, moved


def _streets_under(coords):
    """
    Returns a function that lists the streets a drawn line runs along: those it
    covers end to end, and the one it is a piece of.
    """
    lat0 = next(iter(coords.values()))[0][0]
    k = cos(radians(lat0))
    meters = lambda pts: LineString([(lon * 111195 * k, lat * 111195) for lat, lon in pts])
    names = list(coords)
    lines = [meters(coords[key]) for key in names]
    index = STRtree(lines)

    def runs_along(short, long):
        """True when `short` stays on `long` and moves along it, not across."""
        if not short.length or not long.buffer(SAME_STREET).contains(short):
            return False
        a, b = (long.project(Point(short.coords[i])) for i in (0, -1))
        return abs(b - a) > 0.7 * short.length

    def covered(line):
        drawn = meters(line)
        return [
            names[i] for i in index.query(drawn.buffer(SAME_STREET))
            if runs_along(lines[i], drawn) or runs_along(drawn, lines[i])
        ]

    return covered


def apply(graph, edits):
    """
    Apply matched edits to a copy of the graph.

    Returns (graph, start_nodes, end_nodes); start and end are None when the
    route may begin or finish anywhere.
    """
    print("\n--- Applying edits ---")
    graph = graph.copy()
    keys = edge_keys(graph)

    gone = set(edits["deleted_edges"]) | set(edits["split_edges"])
    graph.remove_edges_from([keys[key] for key in gone])
    graph.remove_nodes_from(edits["deleted_nodes"])

    # Streets from next door only count once included by hand.
    included = set(edits["included_nodes"])
    graph.remove_nodes_from([
        n for n, main in graph.nodes(data="is_main") if not main and n not in included
    ])

    for node in edits["created_nodes"]:
        graph.add_node(node["id"], y=node["lat"], x=node["lon"], is_main=True, neighborhood="created")

    for edge in edits["created_edges"]:
        if edge.get("deleted") or edge["from"] not in graph or edge["to"] not in graph:
            continue
        length = 0 if edge["type"] == "path" else polyline_length(edge["coords"])
        geometry = LineString([(lon, lat) for lat, lon in edge["coords"]])
        graph.add_edge(edge["from"], edge["to"], length=length, geometry=geometry, created=True)

    start_nodes = {n for n in edits["start_nodes"] if n in graph}
    end_nodes = {n for n in edits["end_nodes"] if n in graph}

    # One route needs one piece: the one with the start and the end, or the largest.
    pieces = list(nx.connected_components(graph))
    if len(pieces) > 1:
        kept = [p for p in pieces if p & (start_nodes | end_nodes)] or [max(pieces, key=len)]
        graph = graph.subgraph(set().union(*kept)).copy()

    print(f"  {len(edits['deleted_nodes'])} corners and {len(edits['deleted_edges'])} streets deleted, "
          f"{len(edits['split_edges'])} streets split")
    print(f"  {len(edits['created_nodes'])} corners and {len(edits['created_edges'])} streets added, "
          f"{len(included)} corners included from next door")
    print(f"  {graph.number_of_nodes()} corners, {graph.number_of_edges()} streets left")
    return graph, start_nodes or None, end_nodes or None
