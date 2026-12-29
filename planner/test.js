// planner/test.js
//
// The promise of the page: a route never passes a corner twice. Checked after every move of
// thousands of searches, from every corner, with streets closed and opened along the way.
//
//   node planner/test.js        every corner 5 times (about 4 minutes)
//   node planner/test.js 1      every corner once (about 45 seconds)

const assert = require("assert");
const makeSearch = require("./search.js");
const map = JSON.parse(require("fs").readFileSync(__dirname + "/streets.json", "utf8"));
const search = makeSearch(map);
const { from, to, meters, across, ways } = search;
const n = map.corners.length, m = map.streets.length;

assert.equal(search.blocks.length, m - n + 1, "a map without crossing streets has this many blocks (Euler)");

// What the page keeps: the streets of the route, changed only by the steps
let start, shown;
const closed = new Set();
const count = { searches: 0, steps: 0, moves: 0, closings: 0, openings: 0, nowhere: 0 };

// The streets of a piece follow each other from its corner; returns the corner where they end
function follow(at, streets) {
  for (const s of streets) {
    assert(from[s] === at || to[s] === at, "the streets of a piece follow each other");
    at = across(s, at);
  }
  return at;
}

function show({ moves, length, end }) {
  count.steps++;
  let line;
  for (const pieces of moves) {
    count.moves++;
    assert(pieces.length);
    for (const { at, goes, comes } of pieces) {
      assert(goes.length || comes.length);
      if (goes.length && comes.length) assert.equal(follow(at, goes), follow(at, comes), "both sides of a piece end at the same corner");
      else follow(at, goes.length ? goes : comes);
      for (const s of goes) { assert(shown.has(s), "a street that goes was on the route"); shown.delete(s); }
    }
    for (const { comes } of pieces) for (const s of comes) { assert(!shown.has(s), "a street that comes wasn't"); shown.add(s); }
    line = walk();
  }
  assert.equal(line.end, end, "the route ends where it says");
  assert.equal(line.length, length, "it's as long as it says");
  for (const s of shown) assert(!closed.has(s), "a closed street on the route");
}

// The route as the page shows it, from its start: one line that never passes a corner twice
function walk() {
  const passed = new Set([start]);
  let end = start, last = -1, length = 0, streets = 0;
  for (;;) {
    const next = Array.from(ways[end]).filter((s) => shown.has(s) && s !== last);
    assert(next.length <= 1, "one street in, one street out");
    if (!next.length) break;
    last = next[0];
    end = across(last, end);
    assert(!passed.has(end), "a corner passed twice");
    passed.add(end);
    length += meters[last];
    streets++;
  }
  assert.equal(streets, shown.size, "the route is one line");
  return { end, length };
}

const times = Number(process.argv[2] || 5), longest = [];
const anyOf = (list) => list[Math.floor(Math.random() * list.length)];
for (let round = 0; round < times; round++) {
  for (let corner = 0; corner < n; corner++) {
    count.searches++;
    start = corner; shown = new Set(); closed.clear();
    search.begin(corner, count.searches).forEach(show);
    search.work(20).forEach(show);
    longest.push(search.route.length);
    for (let i = 0; i < 4 && shown.size; i++) {
      const s = anyOf([...shown]);
      closed.add(s); count.closings++;
      const steps = search.close(s);
      assert(steps.length, "a street closed on the route changes it");
      steps.forEach(show);
      search.work(4).forEach(show);
    }
    // One of them opens again; then a street that isn't on the route closes, and nothing breaks
    if (closed.size) { const s = anyOf([...closed]); closed.delete(s); count.openings++; search.open(s).forEach(show); search.work(4).forEach(show); }
    const other = Math.floor(Math.random() * m);
    if (!shown.has(other)) { closed.add(other); search.close(other).forEach(show); search.work(4).forEach(show); }
    const route = search.route;
    assert.equal(route.on.reduce((a, b) => a + b, 0), shown.size, "the page shows the route the search has");
    for (const s of shown) assert(route.on[s]);
  }
}

// The only street out of a dead end closes: there's no route left. It opens again: there is one
for (let corner = 0; corner < n; corner++) {
  if (ways[corner].length !== 1) continue;
  start = corner; shown = new Set(); closed.clear();
  search.begin(corner, corner + 1).forEach(show);
  const s = ways[corner][0];
  closed.add(s);
  search.close(s).forEach(show);
  search.work(1).forEach(show);
  assert(!shown.size);
  count.nowhere++;
  closed.delete(s);
  search.open(s).forEach(show);
  search.work(5).forEach(show);
  assert(search.route.length > 10000, "a street opened again leads somewhere");
}

longest.sort((a, b) => a - b);
console.log(count);
console.log(`after 20 ms: ${longest[0] / 1000} to ${longest.at(-1) / 1000} km, ${longest[longest.length >> 1] / 1000} in the middle`);
console.log("no corner passed twice");
