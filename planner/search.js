// planner/search.js
//
// The search of src/solver.py, in the browser: a rough route from one corner, then piece
// after piece replaced by a longer detour. A route never passes a corner twice.
//
// It runs in a worker of the page, and in Node for its tests (planner/test.js).

function makeSearch(map, seed) {
  "use strict";
  const n = map.corners.length, m = map.streets.length;

  // The streets around each corner, one after the other: ways[first[c]] to ways[first[c + 1] - 1]
  const from = new Int32Array(m), to = new Int32Array(m), meters = new Int32Array(m);
  const first = new Int32Array(n + 1), ways = new Int32Array(2 * m);
  map.streets.forEach((s, i) => { from[i] = s[0]; to[i] = s[1]; meters[i] = s[2]; first[s[0] + 1]++; first[s[1] + 1]++; });
  for (let c = 0; c < n; c++) first[c + 1] += first[c];
  const fill = first.slice();
  for (let i = 0; i < m; i++) { ways[fill[from[i]]++] = i; ways[fill[to[i]]++] = i; }

  const closed = new Uint8Array(m);   // streets someone closed
  const taken = new Uint8Array(n);    // corners the route passes
  let corners = [], streets = [];     // the route: streets[i] goes from corners[i] to corners[i + 1]
  let length = 0, tried = 0, kept = 0;

  // The same seed gives the same search
  let state = seed >>> 0 || 1;
  function random() {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }
  const upTo = (k) => Math.floor(random() * k);
  const across = (street, corner) => from[street] === corner ? to[street] : from[street];

  // ---- A rough route: a random walk that goes first where few streets are left ----

  function free(corner) {
    let count = 0;
    for (let k = first[corner]; k < first[corner + 1]; k++) {
      const s = ways[k];
      if (!closed[s] && !taken[across(s, corner)]) count++;
    }
    return count;
  }

  // Goes on from the end of the route until no street is left
  function walk() {
    let here = corners[corners.length - 1];
    for (;;) {
      let most = 0, longest = 1;
      const open = [];
      for (let k = first[here]; k < first[here + 1]; k++) {
        const s = ways[k], next = across(s, here);
        if (closed[s] || taken[next]) continue;
        const left = free(next);
        open.push([s, next, left]);
        most = Math.max(most, left);
        longest = Math.max(longest, meters[s]);
      }
      if (!open.length) return;
      let total = 0;
      for (const o of open) total += o[3] = (most + 1 - o[2] + 0.3) * (1 + 0.3 * meters[o[0]] / longest);
      let pick = random() * total, i = 0;
      while (i < open.length - 1 && (pick -= open[i][3]) > 0) i++;
      const [s, next] = open[i];
      streets.push(s);
      corners.push(next);
      taken[next] = 1;
      length += meters[s];
      here = next;
    }
  }

  function put(route) {
    for (const c of corners) taken[c] = 0;
    corners = route.corners.slice();
    streets = route.streets.slice();
    length = 0;
    for (const c of corners) taken[c] = 1;
    for (const s of streets) length += meters[s];
  }

  // The longest of many
  function rough(corner, walks) {
    let best = null;
    for (let i = 0; i < walks; i++) {
      put({ corners: [corner], streets: [] });
      walk();
      if (!best || length > best.length) best = { corners, streets, length };
      corners = corners.slice(); streets = streets.slice();
    }
    put(best);
    return best;
  }

  // ---- A longer detour ----

  // The longest way from one corner to another (or to anywhere, if goal is -1) through corners
  // that aren't taken, in `most` streets at most. It has to beat `floor` meters.
  const tryStreets = new Int32Array(64), tryNext = new Int32Array(64), tryMeters = new Int32Array(65), tryCorners = new Int32Array(65);
  function detour(start, goal, most, floor, steps) {
    let best = null, bestMeters = floor, depth = 0;
    tryCorners[0] = start; tryNext[0] = first[start]; tryMeters[0] = 0;
    while (depth >= 0 && steps > 0) {
      const here = tryCorners[depth];
      if (tryNext[depth] === first[here + 1]) {
        if (depth) taken[here] = 0;
        depth--;
        continue;
      }
      const s = ways[tryNext[depth]++];
      if (closed[s]) continue;
      const next = across(s, here);
      steps--;
      if (next === goal) {
        const total = tryMeters[depth] + meters[s];
        tried++;
        if (total > bestMeters && !(depth === 0 && start === goal)) {
          bestMeters = total;
          tryStreets[depth] = s;
          best = tryStreets.slice(0, depth + 1);
        }
        continue;
      }
      if (taken[next] || depth + 1 >= most) continue;
      tryStreets[depth] = s;
      depth++;
      tryCorners[depth] = next;
      tryNext[depth] = first[next];
      tryMeters[depth] = tryMeters[depth - 1] + meters[s];
      taken[next] = 1;
      if (goal < 0) {
        tried++;
        if (tryMeters[depth] > bestMeters) { bestMeters = tryMeters[depth]; best = tryStreets.slice(0, depth); }
      }
    }
    while (depth > 0) taken[tryCorners[depth--]] = 0;
    return best && { streets: best, meters: bestMeters };
  }

  // Replace the streets between the i-th and the j-th corner of the route by a longer way
  function replace(i, j, extra, steps, floorLess) {
    const last = corners.length - 1, tail = j > last;
    if (tail) j = last;
    let old = 0;
    for (let k = i; k < j; k++) old += meters[streets[k]];
    for (let k = i + 1; k < (tail ? j + 1 : j); k++) taken[corners[k]] = 0;
    const found = detour(corners[i], tail ? -1 : corners[j], Math.min(60, j - i + extra), old - (floorLess || 0), steps);
    if (!found) {
      for (let k = i + 1; k < (tail ? j + 1 : j); k++) taken[corners[k]] = 1;
      return null;
    }
    let here = corners[i];
    const added = [];
    for (const s of found.streets) { here = across(s, here); added.push(here); taken[here] = 1; }
    if (!tail) added.pop();
    const goes = streets.slice(i, j);
    streets.splice(i, j - i, ...found.streets);
    corners.splice(i + 1, tail ? j - i : j - i - 1, ...added);
    length += found.meters - old;
    kept++;
    return { at: i, goes, comes: Array.from(found.streets), length, tried };
  }

  return {
    rough, replace, random, upTo, put,
    get route() { return { corners: corners.slice(), streets: streets.slice(), length }; },
    get size() { return corners.length; },
    get length() { return length; },
    get tried() { return tried; },
    get kept() { return kept; },
    closed, from, to, meters,
  };
}

if (typeof module !== "undefined") module.exports = makeSearch;
