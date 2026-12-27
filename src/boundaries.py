# src/boundaries.py
"""
Fetch the neighborhood's boundary polygon from OpenStreetMap.
"""

import osmnx as ox

# OpenStreetMap's servers ask every program to say what it is.
ox.settings.http_user_agent = "one-line (https://github.com/ulysseGagne/one-line)"


def get_main_boundary(location):
    """
    Find the place called `location` and return its boundary.

    The whole name counts, not just its first word: there is a Montcalm in
    Québec City and another in Winnipeg.

    Returns: dict with keys: name, polygon
    """
    print(f"\n--- Finding the boundary of: {location} ---")
    try:
        place = ox.geocode_to_gdf(location).iloc[0]
    except (ox._errors.InsufficientResponseError, TypeError) as e:
        raise SystemExit(
            f"  No boundary found for '{location}'.\n"
            f"  Look the neighborhood up on openstreetmap.org and copy its full name\n"
            f"  into LOCATION, in config.py. It has to be an area, not a point."
        ) from e

    print(f"  Found: {place['display_name']} ({place['osm_type']} {place['osm_id']})")
    return {"name": place["name"], "polygon": place["geometry"]}
