# solve.py
"""
Script 2: Search for the longest route.

Starts over from many random seeds, several at once, until Ctrl+C (or
--minutes), and keeps a portfolio of long, distinct routes as GPX files in
output/{slug}_routes/.
"""

import argparse
import csv
import json
import os
import queue
import signal
import time
import warnings
from itertools import count
from multiprocessing import Pool

warnings.filterwarnings("ignore")

import config
from src import edits, export, network, solver
from src.portfolio import PathPortfolio

# Set in each worker by _start_worker: the streets to search, and for how long.
_search = {}


def _start_worker(search):
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C is for the main process
    _search.update(search)


def _run_seed(seed):
    """One search from one seed."""
    t0 = time.time()
    path_solver = solver.LongestPathSolver(
        _search["graph"], seed=seed,
        start_nodes=_search["start_nodes"], end_nodes=_search["end_nodes"],
        verbose=False,
    )
    path, dist = path_solver.solve(time_budget=_search["time_budget"])
    return seed, path, dist, path_solver.improvements, time.time() - t0


def main():
    parser = argparse.ArgumentParser(description="Search for the longest route.")
    parser.add_argument("--minutes", type=float, help="stop after this long (default: Ctrl+C)")
    args = parser.parse_args()

    slug = config.SLUG
    print(f"=== SOLVE: {config.LOCATION} ({slug}) ===\n")
    os.makedirs("output", exist_ok=True)

    # 1. Load the streets, and the edits made by hand
    print("--- Loading graph ---")
    graph = network.load_graph(f"output/{slug}_graph.pickle")
    edits_path = f"edits/{slug}.json"
    if os.path.exists(edits_path):
        graph, matched, lost = edits.match(graph, edits.load(edits_path))
        print(f"  Edits loaded from: {edits_path}")
        if lost:
            print(f"  {len(lost)} edits no longer fit the streets: prepare.py shows where.")
    else:
        graph, matched, _ = edits.match(graph, edits.empty())
        print(f"  No edits in {edits_path}: taking the streets as they are.")

    # 2. Apply the edits, then remove what no route can use
    graph, start_nodes, end_nodes = edits.apply(graph, matched)
    protected = (start_nodes or set()) | (end_nodes or set())
    graph = network.remove_dead_ends(graph, protected=protected)
    n_nodes, n_edges = graph.number_of_nodes(), graph.number_of_edges()
    export.export_streets_gpx(graph, config.LOCATION, slug)

    # 3. The routes kept, and a log of every search
    routes_dir = os.path.join("output", f"{slug}_routes")
    os.makedirs(routes_dir, exist_ok=True)
    portfolio = PathPortfolio(slug, routes_dir, graph, config.LOCATION)

    log_path = os.path.join("output", f"{slug}_solver_log.csv")
    log_is_new = not os.path.exists(log_path)
    log_file = open(log_path, "a", newline="", encoding="utf-8")
    log_writer = csv.writer(log_file)
    if log_is_new:
        log_writer.writerow([
            "iteration", "seed", "n_nodes_graph", "n_edges_graph", "time_budget",
            "n_improvements", "best_dist", "best_n_nodes", "coverage_pct",
            "last_improvement_time", "total_iter_time", "improvements_json",
        ])
        log_file.flush()

    # 4. Search from one seed after another, several at once
    time_budget = max(45, int(0.23 * n_nodes))
    jobs = config.JOBS or max(1, (os.cpu_count() or 2) // 2)
    print(f"\n--- Searching (Ctrl+C to stop) ---")
    print(f"    {jobs} searches at once, {time_budget}s each | Starting seed: {config.SEED}\n")

    session_start = time.time()
    deadline = session_start + args.minutes * 60 if args.minutes else float("inf")
    iteration = 0
    seeds = count(config.SEED)
    done = queue.Queue()
    search = dict(graph=graph, start_nodes=start_nodes, end_nodes=end_nodes, time_budget=time_budget)

    try:
        with Pool(jobs, _start_worker, (search,)) as pool:
            def launch():
                pool.apply_async(_run_seed, (next(seeds),), callback=done.put, error_callback=done.put)

            for _ in range(jobs):
                launch()

            while time.time() < deadline:
                try:
                    result = done.get(timeout=min(1, max(0.01, deadline - time.time())))
                except queue.Empty:
                    continue
                if isinstance(result, BaseException):
                    raise result
                launch()

                iteration += 1
                seed, path, dist, improvements, iter_time = result
                coverage = len(path) / n_nodes * 100
                log_writer.writerow([
                    iteration, seed, n_nodes, n_edges, time_budget,
                    len(improvements), f"{dist:.2f}", len(path), f"{coverage:.2f}",
                    f"{improvements[-1][0] if improvements else 0:.2f}", f"{iter_time:.2f}",
                    json.dumps([(round(t, 2), round(d, 2), n, p) for t, d, n, p in improvements]),
                ])
                log_file.flush()

                minutes = (time.time() - session_start) / 60
                if path:
                    status = portfolio.submit(path, dist, seed)
                    print(f"  seed {seed}: {dist/1000:.2f} km, {len(path)}/{n_nodes} corners ({coverage:.1f}%) | {status}")
                else:
                    print(f"  seed {seed}: no route found")
                print(f"    {len(portfolio.entries)} routes kept | best: {portfolio.global_best_dist/1000:.2f} km"
                      f" | {minutes:.1f} min")
    except KeyboardInterrupt:
        pass
    finally:
        log_file.close()

    print(f"\n\nStopped after {iteration} searches ({(time.time() - session_start)/60:.1f} minutes)")
    portfolio.summary()


if __name__ == "__main__":
    main()
