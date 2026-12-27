# prepare.py
"""
Script 1: Download the streets and open the map where they get edited by hand.

Steps:
  1. Find the main neighborhood boundary polygon
  2. Download street network (main + margin buffer)
  3. Save the full graph to disk (dead-end removal happens later in solve.py)
  4. Serve the interactive map, which saves the edits in edits/
"""

import warnings
import webbrowser

warnings.filterwarnings("ignore")

import config
from src import boundaries, interface, network


def main():
    slug = config.SLUG
    print(f"=== PREPARE: {config.LOCATION} ({slug}) ===")

    main_boundary = boundaries.get_main_boundary(config.LOCATION)
    graph = network.download_graph(
        main_boundary, config.CUSTOM_FILTER,
        margin_meters=config.MARGIN_METERS,
    )
    network.save_graph(graph, f"output/{slug}_graph.pickle")

    server = interface.make_server(graph, slug)
    address = f"http://localhost:{server.server_port}/"
    print(f"\n✅ Done! The map is at {address}")
    print("   Edit the streets, click Save, then press Ctrl+C here and run: python solve.py")
    webbrowser.open(address)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == "__main__":
    main()
