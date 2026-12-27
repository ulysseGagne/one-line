# src/network.py
"""
Download the street network for the main neighborhood (plus a margin buffer),
tag nodes as main or secondary, and prune dead-ends.
"""

import os
import pickle
import time

import osmnx as ox
import requests
from shapely.geometry import Point

from src.geo import haversine

# overpass-api.de round-robins across backends; when one is down a fresh
# connection gets [Errno 61] Connection refused. osmnx retries 429/504 on its
# own but not connection errors, so wrap the download and retry (each attempt
# is a new connection = new chance at a healthy backend).
OVERPASS_MAX_RETRIES = 5
OVERPASS_RETRY_DELAY = 5


def _graph_from_point_resilient(center, dist, custom_filter):
    for attempt in range(1, OVERPASS_MAX_RETRIES + 1):
        try:
            return ox.graph_from_point(center, dist=dist, custom_filter=custom_filter)
        except requests.exceptions.RequestException as e:
            if attempt == OVERPASS_MAX_RETRIES:
                raise
            delay = OVERPASS_RETRY_DELAY * attempt
            print(f"  Overpass connection failed ({e.__class__.__name__}); "
                  f"retrying in {delay}s (attempt {attempt}/{OVERPASS_MAX_RETRIES})...")
            time.sleep(delay)


def download_graph(main_boundary, custom_filter, margin_meters=500):
    """
    Download ONE street network covering the main neighborhood + margin.
    Uses graph_from_point with a radius, which is fast and reliable.
    Tags nodes as main or secondary by polygon containment.
    """
    print("\n--- Loading street network ---")

    main_name = main_boundary["name"]
    main_polygon = main_boundary["polygon"]
    center = (main_polygon.centroid.y, main_polygon.centroid.x)

    # Radius = distance from center to the farthest corner of the area + margin
    minx, miny, maxx, maxy = main_polygon.bounds
    corners = [(miny, minx), (miny, maxx), (maxy, minx), (maxy, maxx)]
    radius = max(haversine(*center, *corner) for corner in corners) + margin_meters

    print(f"  Center: ({center[0]:.4f}, {center[1]:.4f}), radius: {radius:.0f}m")

    # Download (or load from cache)
    ox.settings.use_cache = True
    ox.settings.log_console = False
    t0 = time.time()
    graph = ox.convert.to_undirected(_graph_from_point_resilient(center, radius, custom_filter))
    elapsed = time.time() - t0
    cached = "(from cache)" if elapsed < 2 else f"(downloaded in {elapsed:.1f}s)"
    print(f"  {graph.number_of_nodes()} nodes, {graph.number_of_edges()} edges {cached}")

    # Tag nodes: inside main polygon = main, outside = secondary
    for _, data in graph.nodes(data=True):
        data["is_main"] = main_polygon.contains(Point(data["x"], data["y"]))
        data["neighborhood"] = main_name if data["is_main"] else "secondary"

    main_count = sum(1 for _, main in graph.nodes(data="is_main") if main)
    print(f"    Main: {main_count}, Secondary: {graph.number_of_nodes() - main_count}")

    return graph


def remove_dead_ends(graph, protected=None):
    """
    Iteratively remove nodes with effective degree <= 1 (self-loops excluded).
    Called in solve.py after user edits are applied, before pathfinding.

    Nodes that were dead-ends originally but were manually connected by the
    user will have degree >= 2 and survive. protected is an optional set of
    node IDs (e.g. start/end) that must never be removed.
    """
    protected = protected or set()
    print("\n--- Removing dead-ends ---")
    total_removed = 0

    while True:
        to_remove = [
            n for n in graph
            if n not in protected and sum(1 for _, v in graph.edges(n) if v != n) <= 1
        ]
        if not to_remove:
            break
        graph.remove_nodes_from(to_remove)
        total_removed += len(to_remove)

    print(f"  Removed {total_removed} dead-end nodes, {graph.number_of_nodes()} remaining")
    return graph


def save_graph(graph, filepath):
    """Save the street network to disk."""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "wb") as f:
        pickle.dump(graph, f)
    print(f"  Graph saved to: {filepath}")


def load_graph(filepath):
    """Load the street network saved by prepare.py."""
    if not os.path.exists(filepath):
        raise SystemExit(f"  {filepath} is missing: run prepare.py first.")
    with open(filepath, "rb") as f:
        graph = pickle.load(f)
    print(f"  Graph loaded from: {filepath}")
    return graph
