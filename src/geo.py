# src/geo.py
"""
Distances and nearest points, on (lat, lon) pairs.
"""

from math import atan2, cos, radians, sin, sqrt


def haversine(lat1, lon1, lat2, lon2):
    """Distance in meters between two lat/lon points."""
    R = 6371000
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return R * 2 * atan2(sqrt(a), sqrt(1 - a))


def polyline_length(coords):
    """Length in meters of a list of (lat, lon)."""
    return sum(haversine(*a, *b) for a, b in zip(coords, coords[1:]))


def nearest_on_polyline(lat, lon, coords):
    """
    The place on a polyline nearest to a point.
    Returns (distance in meters, index of the segment, (lat, lon)).
    """
    # A degree of longitude is shorter than a degree of latitude: compare in meters.
    k = cos(radians(lat))
    best = (float("inf"), 0, coords[0])
    for i, ((alat, alon), (blat, blon)) in enumerate(zip(coords, coords[1:])):
        dy, dx = blat - alat, (blon - alon) * k
        length_sq = dy * dy + dx * dx
        t = 0.0
        if length_sq:
            t = ((lat - alat) * dy + (lon - alon) * k * dx) / length_sq
            t = max(0.0, min(1.0, t))
        place = (alat + t * (blat - alat), alon + t * (blon - alon))
        best = min(best, (haversine(lat, lon, *place), i, place))
    return best


def midpoint(coords):
    """The (lat, lon) halfway along a polyline."""
    half = polyline_length(coords) / 2
    for a, b in zip(coords, coords[1:]):
        step = haversine(*a, *b)
        if step and half <= step:
            t = half / step
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        half -= step
    return tuple(coords[-1])


def edge_coords(graph, u, v, key):
    """The (lat, lon) points of a street, running from u to v."""
    data = graph.edges[u, v, key]
    start = (float(graph.nodes[u]["y"]), float(graph.nodes[u]["x"]))
    end = (float(graph.nodes[v]["y"]), float(graph.nodes[v]["x"]))
    if "geometry" not in data:
        return [start, end]
    coords = [(float(y), float(x)) for x, y in data["geometry"].coords]
    # A geometry can be stored either way round.
    if haversine(*coords[0], *end) < haversine(*coords[0], *start):
        coords.reverse()
    return coords
