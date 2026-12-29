// planner/search.js
//
// The longest route from a corner that never passes a corner twice, searched for in the browser.
//
//   1. A rough route, as in src/solver.py: a random walk that goes first where few streets are
//      left, until it's stuck.
//   2. The route leaves its side of a block for the other side, wherever that's longer: a few
//      kilometers become fifty.
//   3. When no block helps anymore, a few neighboring blocks at a time are shaken: shorter sides
//      are allowed for a while, less and less (simulated annealing). If the route comes out
//      longer, it stays; if not, the blocks are put back as they were.
//   4. When a street of the route is closed, the route is cut in two there: the smallest change
//      that makes one line again is kept, then the search goes on.
//
// Every step says which streets the route leaves and which it takes, one move after another, so
// that a page can show it: after each move, the route is still one line.
// It runs in a worker of the page (planner/template.html), and in Node for its tests
// (planner/test.js).

function makeSearch(map) {
  "use strict";
  const n = map.corners.length, m = map.streets.length;
  const CLOSED = -1e6;   // meters: what a closed street costs; a route that takes one is below zero

  // ---- The map: corners, streets, blocks ----

  const from = new Int16Array(m), to = new Int16Array(m), meters = new Int32Array(m);
  const around = map.corners.map(() => []);
  map.streets.forEach(([a, b, length, , line], s) => {
    from[s] = a; to[s] = b; meters[s] = length;
    const k = line.length;
    around[a].push([Math.atan2(line[1], line[0]), s]);
    around[b].push([Math.atan2(-line[k - 1], -line[k - 2]), s]);
  });
  // The streets around each corner, in the order of their directions
  const ways = around.map((list) => Int16Array.from(list.sort((p, q) => p[0] - q[0]), (p) => p[1]));
  const across = (s, corner) => from[s] === corner ? to[s] : from[s];

  // The points of a street, leaving from one of its two corners
  function points(s, corner) {
    let [x, y] = map.corners[from[s]];
    const list = [[x, y]], line = map.streets[s][4];
    for (let i = 0; i < line.length; i += 2) list.push([x += line[i], y += line[i + 1]]);
    return corner === from[s] ? list : list.reverse();
  }

  function area(loop) {
    let sum = 0;
    for (const [corner, s] of loop) {
      const p = points(s, corner);
      for (let i = 1; i < p.length; i++) sum += p[i - 1][0] * p[i][1] - p[i][0] * p[i - 1][1];
    }
    return sum / 2;
  }

  // Walk around every block: at each corner, take the next street over. A dead end is walked both
  // ways and falls out; a walk that passes a corner twice is cut there.
  const blocks = [], walked = new Set();
  for (let h = 0; h < 2 * m; h++) {
    let s = h >> 1, corner = h & 1 ? to[s] : from[s], loop = [];
    const loops = [];
    while (!walked.has(s * n + corner)) {
      walked.add(s * n + corner);
      const again = loop.findIndex((side) => side[0] === corner);
      if (again >= 0) loops.push(loop.splice(again));
      loop.push([corner, s]);
      corner = across(s, corner);
      s = ways[corner][(ways[corner].indexOf(s) + 1) % ways[corner].length];
    }
    loops.push(loop);
    for (const l of loops) if (area(l) < 0) blocks.push(l);   // the outside of the map turns the other way
  }

  // The sides of block b: streets sideStreet[firstSide[b]] to sideStreet[firstSide[b + 1] - 1],
  // each leaving from sideCorner
  const firstSide = new Int32Array(blocks.length + 1);
  blocks.forEach((loop, b) => { firstSide[b + 1] = firstSide[b] + loop.length; });
  const sideCorner = Int16Array.from(blocks.flat(), (side) => side[0]);
  const sideStreet = Int16Array.from(blocks.flat(), (side) => side[1]);
  const blocksOf = map.streets.map(() => []);
  blocks.forEach((loop, b) => { for (const [, s] of loop) blocksOf[s].push(b); });
  const middles = blocks.map((loop) => [0, 1].map((i) => loop.reduce((sum, side) => sum + map.corners[side[0]][i], 0) / loop.length));
  const apart = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]);

  // The blocks, the closest to a corner first
  const closest = new Map();
  function blocksNear(corner) {
    if (!closest.has(corner)) {
      const far = middles.map((p) => apart(p, map.corners[corner]));
      closest.set(corner, Int16Array.from(blocks.keys()).sort((a, b) => far[a] - far[b]));
    }
    return closest.get(corner);
  }

  // ---- The route: the streets it takes, the corners it passes, its two ends ----

  const weight = Int32Array.from(meters);   // meters, or CLOSED
  const on = new Uint8Array(m), taken = new Uint8Array(n);
  let start = -1, end = -1, length = 0, tries = 0;

  const copy = () => ({ on: on.slice(), taken: taken.slice(), end, length });
  function put(route) { on.set(route.on); taken.set(route.taken); end = route.end; length = route.length; }

  // The same seed gives the same search
  let state = 1;
  function random() {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }
  const upTo = (k) => Math.floor(random() * k);

  // ---- 1. A rough route ----

  // Goes on from the end of the route until no street is left; first where few streets are left
  function walk() {
    const left = (corner) => ways[corner].reduce((sum, s) => sum + (weight[s] !== CLOSED && !taken[across(s, corner)]), 0);
    for (;;) {
      const open = Array.from(ways[end]).filter((s) => weight[s] !== CLOSED && !taken[across(s, end)]);
      if (!open.length) return;
      const lefts = open.map((s) => left(across(s, end)));
      const most = Math.max(...lefts), longest = Math.max(1, ...open.map((s) => meters[s]));
      const odds = open.map((s, i) => (most + 1 - lefts[i] + 0.3) * (1 + 0.3 * meters[s] / longest));
      let pick = random() * odds.reduce((a, b) => a + b), i = 0;
      while (i < open.length - 1 && (pick -= odds[i]) > 0) i++;
      take(open[i]);
    }
  }

  // The end goes one street further, or one street back
  function take(s) { on[s] = 1; end = across(s, end); taken[end] = 1; length += weight[s]; }
  function giveBack(s) { on[s] = 0; taken[end] = 0; end = across(s, end); length -= weight[s]; }

  // The street before a corner, coming from the other end than `after`
  function streetOn(corner, after) {
    for (const s of ways[corner]) if (on[s] && s !== after) return s;
    return -1;
  }

  // The longest of many walks, from the end of the route as it is
  function walks(count) {
    const before = copy();
    let best = null;
    for (let i = 0; i < count; i++) {
      put(before);
      walk();
      if (!best || length > best.length) best = copy();
    }
    put(best);
  }

  // ---- 2. The other side of a block ----

  // What the route gains by leaving its side of a block for the other side. It can only if it
  // runs along the block in one stretch, and if the corners of the other side are free.
  const NO = -Infinity;
  function gain(b) {
    const first = firstSide[b], after = firstSide[b + 1];
    let was = on[sideStreet[after - 1]], changes = 0, sum = 0;
    tries++;
    for (let i = first; i < after; i++) {
      const s = sideStreet[i], is = on[s];
      if (is !== was) { if (++changes > 2) return NO; }
      else if (!is && taken[sideCorner[i]]) return NO;
      sum += is ? -weight[s] : weight[s];
      was = is;
    }
    return changes === 2 ? sum : NO;
  }

  function goAround(b, meters) {
    const first = firstSide[b], after = firstSide[b + 1];
    let was = on[sideStreet[after - 1]];
    for (let i = first; i < after; i++) {
      const is = on[sideStreet[i]];
      if (is === was) taken[sideCorner[i]] = is ? 0 : 1;
      was = is;
    }
    for (let i = first; i < after; i++) on[sideStreet[i]] ^= 1;
    length += meters;
  }

  // ---- 3. Shaking a few blocks ----

  // The free end tries one of its streets: further, back, or, if that street joins the route
  // further up, it turns back there and the route lets go of the street that followed
  function moveEnd(heat) {
    const s = ways[end][upTo(ways[end].length)];
    tries++;
    const accept = (meters) => meters >= 0 || random() < Math.exp(meters / heat);
    if (on[s]) { if (accept(-weight[s])) giveBack(s); return; }
    const other = across(s, end);
    if (!taken[other]) { if (accept(weight[s])) take(s); return; }
    let corner = end, dropped = -1;
    while (corner !== other) { dropped = streetOn(corner, dropped); corner = across(dropped, corner); }
    const meters = weight[s] - weight[dropped];
    if (accept(meters)) { on[s] = 1; on[dropped] = 0; end = across(dropped, other); length += meters; }
  }

  // Around a corner, `count` blocks: hot at first, when shorter sides pass easily, then colder
  const HOT = 300, COLD = 15, ROUNDS = 300, END_NEAR = 800;   // meters, meters, tries a block, meters
  function shake(corner, count) {
    const near = blocksNear(corner), total = count * ROUNDS, cooling = Math.pow(COLD / HOT, 1 / total);
    const withEnd = apart(map.corners[corner], map.corners[end]) < END_NEAR;
    let heat = HOT;
    for (let i = 0; i < total; i++) {
      heat *= cooling;
      if (withEnd && random() < 0.15) { moveEnd(heat); continue; }
      const b = near[upTo(count)], meters = gain(b);
      if (meters !== NO && (meters >= 0 || random() < Math.exp(meters / heat))) goAround(b, meters);
    }
  }

  // ---- What a step changed, piece by piece ----

  // The streets of a set, as stretches that go from corner to corner. A stretch stops at its two
  // ends, and where `cut` says so.
  function stretches(set, cut) {
    const left = new Set(set), list = [];
    const degree = new Map();
    for (const s of set) for (const c of [from[s], to[s]]) degree.set(c, (degree.get(c) || 0) + 1);
    const stops = (c) => degree.get(c) !== 2 || cut.has(c);
    const follow = (corner, s) => {
      const piece = { at: corner, streets: [], end: corner };
      for (;;) {
        left.delete(s);
        piece.streets.push(s);
        piece.end = across(s, piece.end);
        if (stops(piece.end)) break;
        s = ways[piece.end].find((next) => left.has(next));
        if (s === undefined) break;
      }
      list.push(piece);
    };
    for (const s of set) for (const c of [from[s], to[s]]) if (left.has(s) && stops(c)) follow(c, s);
    for (const s of set) if (left.has(s)) follow(from[s], s);
    return list;
  }

  // From one route to another: pieces, each with the streets that go and the streets that come,
  // from the same corner. Both, when the piece goes from one side of something to the other;
  // only one of them for the rest, the free end's streets among them.
  function pieces(before, after, oldEnd, newEnd) {
    const go = [], come = [];
    for (let s = 0; s < m; s++) if (before[s] !== after[s]) (before[s] ? go : come).push(s);
    const corners = (set) => new Set(set.flatMap((s) => [from[s], to[s]]));
    const a = corners(go), b = corners(come);
    const both = new Set([...a].filter((c) => b.has(c)));
    const comes = stretches(come, both), list = [];
    for (const old of stretches(go, both)) {
      const i = comes.findIndex((p) => (p.at === old.at && p.end === old.end) || (p.at === old.end && p.end === old.at));
      if (i < 0) { list.push(away(old, oldEnd, "goes")); continue; }
      const [now] = comes.splice(i, 1);
      if (now.at !== old.at) now.streets.reverse();
      list.push({ at: old.at, goes: old.streets, comes: now.streets });
    }
    for (const now of comes) list.push(away(now, newEnd, "comes"));
    return list;
  }

  // A piece alone, told from the corner where it holds to the rest of the route
  function away(piece, tip, kind) {
    const turned = piece.at === tip;
    const streets = turned ? piece.streets.slice().reverse() : piece.streets;
    return { at: turned ? piece.end : piece.at, goes: [], comes: [], [kind]: streets };
  }

  // The moves from the route before to the route now: one block at a time when there's such a
  // way, and what's left at once
  function unfold(before) {
    const now = copy(), list = [];
    if (end === before.end) {
      // The blocks between the two routes: crossing a street that changed means going in or out
      const inside = new Int8Array(blocks.length).fill(-1), next = [];
      const changed = (s) => before.on[s] ^ now.on[s];
      blocksOf.forEach((two, s) => { if (two.length === 1 && inside[two[0]] < 0) { inside[two[0]] = changed(s); next.push(two[0]); } });
      while (next.length) {
        const b = next.pop();
        for (const [, s] of blocks[b]) for (const c of blocksOf[s]) if (inside[c] < 0) { inside[c] = inside[b] ^ changed(s); next.push(c); }
      }
      const left = Array.from(blocks.keys()).filter((b) => inside[b] === 1);
      put(before);
      let last = null;
      while (left.length) {
        // The closest to the last one, among those the route can go around now
        let best = -1, meters = NO, near = Infinity;
        left.forEach((b, i) => {
          const g = gain(b), far = last === null ? -g : apart(middles[b], middles[last]);
          if (g !== NO && far < near) { best = i; meters = g; near = far; }
        });
        if (best < 0) break;
        [last] = left.splice(best, 1);
        const was = on.slice();
        goAround(last, meters);
        list.push(pieces(was, on, end, end));
      }
    } else put(before);
    const rest = pieces(on, now.on, end, now.end);
    if (rest.length) list.push(rest);
    put(now);
    return list;
  }

  const step = (moves, more) => ({ moves, length, tries, end, ...more });

  // ---- What the page asks for ----

  // A new search: the rough route, then the longest detours, one block at a time
  function begin(corner, seed) {
    state = seed | 0;
    weight.set(meters); on.fill(0); taken.fill(0);
    start = end = corner; taken[corner] = 1; length = tries = 0; change = null;
    walks(200);
    return [step([pieces(new Uint8Array(m), on, start, end)], { rough: true }), ...grow()];
  }

  function grow() {
    const steps = [];
    for (;;) {
      let best = -1, most = 0;
      for (let b = 0; b < blocks.length; b++) { const g = gain(b); if (g > most) { best = b; most = g; } }
      const was = on.slice(), oldEnd = end;
      const further = Array.from(ways[end]).find((s) => weight[s] !== CLOSED && !taken[across(s, end)]);
      if (further !== undefined) take(further);
      else if (best >= 0) goAround(best, most);
      else return steps;
      steps.push(step([pieces(was, on, oldEnd, end)]));
    }
  }

  // Searches for so many milliseconds. After a street closes or opens, near it first: the closest
  // of a few corners taken at random
  let change = null;
  const toChange = (corner) => apart(map.corners[corner], map.corners[change.corner]);
  function somewhere() {
    if (!change || change.left-- <= 0) return upTo(n);
    return Array.from({ length: 4 }, () => upTo(n)).reduce((a, b) => toChange(a) < toChange(b) ? a : b);
  }

  function work(ms) {
    const until = performance.now() + ms, steps = [];
    if (on.indexOf(1) < 0) return steps;
    while (performance.now() < until) {
      const before = copy();
      shake(somewhere(), 10 + upTo(90));
      if (length > before.length) steps.push(step(unfold(before)));
      else put(before);
    }
    return steps;
  }

  // Closes a street. If the route takes it, the route goes another way, with as little change as
  // possible: the search does the rest.
  function close(s) {
    weight[s] = CLOSED;
    change = { corner: from[s], left: 300 };
    if (!on[s]) return [];
    const before = copy();
    wayAround(s);
    return [step([pieces(before.on, on, before.end, end)], { closing: s }), ...grow()];
  }

  // The closed street cuts the route in two. From some corner of the first part, the route goes
  // through free corners to some corner of the second, and follows it, one way or the other; or
  // it just stops at the cut. Of all these, the smallest change.
  function wayAround(s) {
    const line = [], stops = [start], far = [0];   // the route's streets, its corners, how far each is
    while (stops.at(-1) !== end) {
      const t = streetOn(stops.at(-1), line.at(-1) ?? -1);
      line.push(t); stops.push(across(t, stops.at(-1))); far.push(far.at(-1) + meters[t]);
    }
    const cut = line.indexOf(s), last = line.length, place = new Map(stops.map((corner, i) => [corner, i]));
    let best = { changed: far[last] - far[cut], leaves: cut, by: [], rest: [] };
    for (let i = cut; i >= 0; i--) {
      const paths = new Map([[stops[i], []]]);
      for (const [corner, path] of paths) for (const t of ways[corner]) {
        const other = across(t, corner), j = place.get(other), by = [...path, t];
        if (weight[t] === CLOSED || paths.has(other) || j <= cut) continue;
        if (j === undefined) { paths.set(other, by); continue; }
        const changed = far[cut + 1] - far[i] + by.reduce((sum, w) => sum + meters[w], 0);
        const onward = changed + far[j] - far[cut + 1], back = changed + far[last] - far[j];
        if (onward < best.changed) best = { changed: onward, leaves: i, by, rest: line.slice(j) };
        if (back < best.changed) best = { changed: back, leaves: i, by, rest: line.slice(cut + 1, j).reverse() };
      }
    }
    on.fill(0); taken.fill(0);
    end = start; taken[start] = 1; length = 0;
    for (const t of [...line.slice(0, best.leaves), ...best.by, ...best.rest]) take(t);
  }

  function open(s) {
    weight[s] = meters[s];
    change = { corner: from[s], left: 300 };
    return grow();
  }

  return {
    begin, work, close, open, points, across, ways, from, to, meters, blocks,
    get route() { return { start, end, length, on: on.slice() }; },
    get tries() { return tries; },
  };
}

if (typeof module !== "undefined") module.exports = makeSearch;
