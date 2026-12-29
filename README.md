# one-line

Finds a very long run through a neighborhood that never passes twice at the same place.

[![One line runs through nearly every part of Cap-Rouge, by the St. Lawrence, without ever crossing itself](images/cap-rouge-wide.png)](https://ulyssegagne.com/cap-rouge/)

**61 km in Cap-Rouge, Québec City, run on March 8, 2026:** https://ulyssegagne.com/cap-rouge/

The route never uses a street corner twice, so it never takes the same stretch of street twice either. Finding the longest one possible is an [NP-hard problem](https://en.wikipedia.org/wiki/Longest_path_problem), so the program doesn't try every route: it starts from thousands of random ones and keeps replacing pieces of the best with longer detours.

## Run it on your neighborhood

It needs Python 3.12 or newer.

    git clone https://github.com/ulysseGagne/one-line.git
    cd one-line
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

1. **Choose the neighborhood.** In `config.py`, write its full name as [openstreetmap.org](https://www.openstreetmap.org) gives it. It's set to Cap-Rouge, with the edits behind the 61 km, so you can also try it as it is.
2. **Edit its streets.** `python prepare.py` downloads them and opens a map in your browser. Cut a street you'd rather avoid, draw a path through a park, choose where to start and end. Click Save, then press Ctrl+C in the terminal. You can skip the editing, but in Cap-Rouge it's worth 10 km: a cul-de-sac with a footpath at the end becomes a way through.
3. **Search.** `python solve.py` runs several searches at once until you press Ctrl+C. The routes it keeps are in `output/<neighborhood>_routes/`, as GPX files for a watch or a phone.

On a 2019 laptop, Cap-Rouge gives a route of 58 km in about four minutes.

## On the map

- **Blue:** a street or a corner the search can use.
- **Orange:** a dead end. The search will leave it out, unless you connect it to something.
- **Red:** deleted. Click again to bring it back.
- **Cyan:** a road you drew, a street you split, or a corner taken from next door (the grey ones).
- **Green:** a path, to go from one street to another. It doesn't count toward the distance.
- **Yellow:** two corners so close that the route may seem to cross itself there.

## What's where

- `edits/`: the edits made by hand, one file per neighborhood. Corners go by their OpenStreetMap number and their position, so the edits hold when the map changes.
- `past-runs/`: the runs, as recorded by the watch.
- `src/`: the program. `src/solver.py` is the search.
- `page/`: what the public page is made of. `python page/build.py` puts it together in `page/index.html`. The line on it is the run as the watch recorded it (`past-runs/`), and the gray streets are the ones it hasn't taken.
- `play/`: a small game on seven real crossings, to try what the program does. `python play/build.py` puts it together in `play/index.html`.
- `planner/`: a page where the search runs in the browser. Touch a corner of Cap-Rouge: it looks for the longest run from there, and closing a street sends it another way. It has its own search, `planner/search.js`, which goes around one block after another; `node planner/test.js` checks thousands of its routes, and `planner/rounds.html` plays the page by itself, hundreds of times. `python planner/build.py` puts the page together in `planner/index.html`.
- `tests/`: `python -m unittest` runs them.

The streets come from [OpenStreetMap](https://www.openstreetmap.org/copyright), © its contributors, under the ODbL.
