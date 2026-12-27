# tests/test_one_line.py
"""
Run with: python -m unittest
"""

import contextlib
import io
import re
import unittest

import networkx as nx
from shapely.geometry import LineString

from src import edits, export, network, solver

BLOCK = 0.001  # degrees, about 100 m


def grid(rows=4, columns=4):
    """A small town of square blocks. Corner numbers read row, column: 203."""
    graph = nx.MultiGraph()
    for r in range(rows):
        for c in range(columns):
            graph.add_node(100 * (r + 1) + c, y=46.7 + r * BLOCK, x=-71.3 + c * BLOCK,
                           is_main=True, neighborhood="Town")
    for n in list(graph):
        for other in (n + 1, n + 100):
            if other in graph:
                add_street(graph, n, other)
    return graph


def add_street(graph, u, v, *between):
    ends = [(graph.nodes[n]["x"], graph.nodes[n]["y"]) for n in (u, v)]
    points = [ends[0], *between, ends[1]]
    length = edits.polyline_length([(y, x) for x, y in points])
    return graph.add_edge(u, v, length=length, geometry=LineString(points))


def made(graph, **changes):
    """An edits file that only names these corners and streets."""
    return {**edits.empty(),
            "corners": {str(n): [d["y"], d["x"]] for n, d in graph.nodes(data=True)}, **changes}


def street(graph, u, v):
    (ux, uy), (vx, vy) = ((graph.nodes[n]["x"], graph.nodes[n]["y"]) for n in (u, v))
    return {"u": u, "v": v, "at": [(uy + vy) / 2, (ux + vx) / 2]}


def split(graph, u, v, name="new_0"):
    """The edits left by cutting a street in two at its middle."""
    cut = street(graph, u, v)
    return {
        "split_edges": [{**cut, "pieces": [{"from": u, "to": name}, {"from": name, "to": v}]}],
        "created_nodes": [{"id": name, "lat": cut["at"][0], "lon": cut["at"][1]}],
    }


def quietly(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


class EditsFollowOpenStreetMap(unittest.TestCase):
    """OpenStreetMap changes between two downloads; the edits have to hold."""

    def setUp(self):
        self.before = grid()

    def test_nothing_changed(self):
        file = made(self.before, deleted_nodes=[101], deleted_edges=[street(self.before, 202, 203)])
        _, matched, lost = edits.match(self.before, file)
        self.assertEqual((matched["deleted_nodes"], matched["deleted_edges"], lost), ([101], ["202-203_0"], []))

    def test_a_corner_got_a_new_number(self):
        file = made(self.before, deleted_nodes=[202], deleted_edges=[street(self.before, 202, 203)])
        today = nx.relabel_nodes(self.before, {202: 999})
        _, matched, lost = edits.match(today, file)
        self.assertEqual((matched["deleted_nodes"], matched["deleted_edges"], lost), ([999], ["203-999_0"], []))

    def test_a_corner_lost_its_side_street(self):
        # 102 only sat between 101 and 103 once the street up to 202 is gone.
        file = made(self.before, **split(self.before, 102, 103))
        today = self.before.copy()
        today.remove_node(102)
        add_street(today, 101, 103)
        graph, matched, lost = edits.match(today, file)
        self.assertEqual(lost, [])
        self.assertIn(102, graph)
        self.assertNotIn(102, today)
        after, _, _ = quietly(edits.apply, graph, matched)
        self.assertTrue(after.has_edge(101, 102) and after.has_edge(102, "new_0") and after.has_edge("new_0", 103))
        self.assertFalse(after.has_edge(102, 103))

    def test_a_street_is_gone(self):
        file = made(self.before, **split(self.before, 202, 203))
        today = self.before.copy()
        today.remove_edge(202, 203)
        _, matched, lost = edits.match(today, file)
        self.assertEqual([edit["what"] for edit in lost], ["split street"])
        self.assertEqual(matched["created_edges"], [])

    def test_two_streets_between_the_same_corners(self):
        around = (-71.3 + 1.5 * BLOCK, 46.7 + 1.4 * BLOCK)
        add_street(self.before, 202, 203, around)
        file = made(self.before, deleted_edges=[{"u": 202, "v": 203, "at": around[::-1]}])
        graph, matched, _ = edits.match(self.before, file)
        after, _, _ = quietly(edits.apply, graph, matched)
        [left] = after[202][203].values()
        self.assertEqual(len(left["geometry"].coords), 2)

    def test_a_split_street_is_never_there_twice(self):
        # A new corner cut the street in two since the edits were made.
        file = made(self.before, **split(self.before, 202, 203))
        today = self.before.copy()
        today.remove_edge(202, 203)
        today.add_node(888, y=46.7 + BLOCK, x=-71.3 + 2.2 * BLOCK, is_main=True, neighborhood="Town")
        add_street(today, 202, 888)
        add_street(today, 888, 203)
        graph, matched, _ = edits.match(today, file)
        after, _, _ = quietly(edits.apply, graph, matched)
        self.assertFalse(after.has_edge(202, 888) or after.has_edge(888, 203))


class TheRoute(unittest.TestCase):
    """No corner twice, so no street twice either."""

    def search(self, graph, **ends):
        path_solver = solver.LongestPathSolver(graph, seed=1, verbose=False, **ends)
        return path_solver.solve(time_budget=1)

    def test_from_the_start_to_the_end_without_a_corner_twice(self):
        path, dist = self.search(grid(), start_nodes={101}, end_nodes={403})
        self.assertEqual((path[0], path[-1]), (101, 403))
        self.assertEqual(len(path), len(set(path)))
        line = export.route_coordinates(grid(), path)
        self.assertEqual(len(line), len(set(line)))
        self.assertAlmostEqual(edits.polyline_length(line), dist)

    def test_a_path_takes_you_across_but_does_not_count(self):
        graph = grid(1, 3)
        graph.remove_edge(101, 102)
        file = made(graph, created_edges=[{"from": 101, "to": 102, "type": "path"}])
        graph, matched, _ = edits.match(graph, file)
        after, _, _ = quietly(edits.apply, graph, matched)
        path, dist = self.search(after)
        self.assertEqual(len(path), 3)
        self.assertAlmostEqual(dist, after[100][101][0]["length"])

    def test_dead_ends_go_until_none_is_left(self):
        graph = grid()
        for n, column in ((501, 0), (502, 1), (503, 2)):
            graph.add_node(n, y=46.71, x=-71.3 + column * BLOCK, is_main=True, neighborhood="Town")
        add_street(graph, 400, 501), add_street(graph, 501, 502), add_street(graph, 502, 503)
        self.assertEqual(set(quietly(network.remove_dead_ends, graph)), set(grid()))


class TheRun(unittest.TestCase):
    def test_61_km_and_the_track_never_crosses_itself(self):
        with open("past-runs/cap-rouge.gpx", encoding="utf-8") as f:
            track = [(float(lat), float(lon)) for lat, lon in re.findall(r'<trkpt lat="(\S+)" lon="(\S+)"', f.read())]
        self.assertEqual(round(edits.polyline_length(track) / 1000), 61)
        self.assertTrue(LineString([(lon, lat) for lat, lon in track]).is_simple)


if __name__ == "__main__":
    unittest.main()
