{
const { events, regions, region_of: regionOf, first, last, per_file: perFile, border_files: borderFiles } = window.HISTORY;
// Events come in order of date and name each other by their place in the list.
const kids = events.map(() => []);
events.forEach((e, i) => {
  e.i = i; e.region = regions[e.region]; e.main = events[e.main];
  const [main = '', also = ''] = e.countries ?? [];
  e.countries = { main: main.split(' '), also: also.split(' ') };
  e.parents = e.parents.map(([n, w]) => (kids[n].push({ e, w }), { e: events[n], w }));
});
for (const e of events) e.children = kids[e.i].sort((a, b) => b.w - a.w);
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const CLASSES = { war: 'War', uprising: 'Uprising', repression: 'Repression', rule: 'Rule, elections, occupation', treaty: 'Treaty and new state', law: 'Law and reform',
  economy: 'Economy', calamity: 'Famine, disease, disaster', invention: 'Invention', ideas: 'Ideas, books, systems', society: 'Society and movements' };
const icon = c => `<svg class="icon" aria-hidden="true"><use href="#i-${c}"/></svg>`;
const sheet = () => matchMedia('(max-width:760px) and (min-height:501px)').matches; // an upright phone: the panel comes up from the bottom
const touch = matchMedia('(hover:none)').matches;

// ---------- wording ----------
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const era = y => y < 0 ? `${(-y).toLocaleString('en', { useGrouping: 'min2' })} BCE` : y < 1000 ? `${Math.max(1, y)} CE` : String(y);
function day(s) {
  const m = /^(-?\d+)(?:-(\d+))?(?:-(\d+))?$/.exec(s || '');
  if (!m) return '';
  const y = era(+m[1]);
  return [m[3] && +m[3], m[2] && MONTHS[m[2] - 1], y].filter(Boolean).join(' ');
}
const dates = e => !e.end ? `since ${day(e.start)}` : e.end === e.start ? day(e.start) : `${day(e.start)} – ${day(e.end)}`;
const people = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} billion` : n >= 1e6 ? `${+(n / 1e6).toPrecision(2)} million` : n.toLocaleString('en', { maximumSignificantDigits: 2 });
const pct = v => v >= 10 ? `${Math.round(v)}%` : v >= 0.01 ? `${+v.toPrecision(2)}%` : 'under 0.01%';
const feel = i => i >= 60 ? 'loss of home or family' : i >= 25 ? 'livelihood or safety badly hit' : i >= 15 ? 'lasting change in work or rights' : i >= 5 ? 'daily life changed' : 'a light touch';

// ---------- lineage ----------
// e.main is the strongest cause, which gives the line of descent.
const chain = e => { const up = []; for (let o = e.main; o; o = o.main) up.unshift(o); return up; };

// ---------- what is in view ----------
// Everything, or a lens: one type of event (or a few), one place, or both. A place is a region, or one of today's countries by its code.
const slug = r => r.toLowerCase().replace(/[^a-z]+/g, '-');
const places = new Map(regions.filter(r => r !== 'Worldwide').map(r => [slug(r), r]));
const countryName = new Intl.DisplayNames(['en'], { type: 'region' });
for (const c of Object.keys(regionOf)) places.set(c, countryName.of(c));
const touches = (e, at) => regionOf[at] ? e.countries.main.includes(at) || e.countries.also.includes(at)
  : e.region === places.get(at) || e.countries.main.some(c => regionOf[c] === places.get(at));
const narrowed = () => lens.size > 0 || !!place;
let through = false; // sizes: direct effects only, or with what each event led to
const weightOf = e => through ? e.total : e.impact;
let place = '', lens = new Set(), visible = [], seen = new Set(), links = [];
function look() {
  visible = events.filter(e => (!lens.size || lens.has(e.class)) && (!place || touches(e, place)));
  seen = new Set(visible);
  links = visible.flatMap(t => {
    const found = t.parents.filter(p => seen.has(p.e)).map(p => ({ s: p.e, t, w: p.w }));
    // In a lens, a cause may act through events of other types: follow the chain up to the next
    // visible event. Its weight is the product of the weights along the way.
    if (narrowed()) {
      // Each event is climbed again only when a stronger chain reaches it.
      const best = new Map(), reached = new Map([[t, 1]]), climb = (e, w) => {
        for (const p of e.parents) {
          const o = p.e, v = w * p.w;
          if (v < 0.25 || v <= (reached.get(o) ?? 0)) continue;
          if (!seen.has(o)) { reached.set(o, v); climb(o, v); }
          else if (e !== t && v > (best.get(o)?.w ?? 0)) best.set(o, { s: o, t, w: v, via: true });
        }
      };
      climb(t, 1);
      found.push(...[...best.values()].filter(l => !found.some(f => f.s === l.s)).sort((a, b) => b.w - a.w).slice(0, 2));
    }
    const top = d3.greatest(found, l => l.w);
    if (top) top.main = true;
    return found;
  });
}

// ---------- layout ----------
const svg = d3.select('#chart'), view = svg.append('g');
const gBand = view.append('g'), gLink = view.append('g'), gNode = view.append('g'), gIcon = view.append('g'), gLead = view.append('g'), gLabel = view.append('g');
const gGrid = svg.insert('g', 'g'), gAxis = svg.append('g'), gNames = svg.append('g');
const defs = svg.append('defs');
defs.append('marker').attr('id', 'tip').attr('viewBox', '0 0 8 8').attr('refX', 4).attr('refY', 4)
  .attr('markerWidth', 7).attr('markerHeight', 7).attr('markerUnits', 'userSpaceOnUse').attr('orient', 'auto')
  .append('path').attr('d', 'M0,0L8,4L0,8z').attr('fill', '#eceef0');

const LEFT = 215; // room for the region names
let bySize = [], W, H, worldW, worldH, x, bands, k = 1, T = d3.zoomIdentity, fitK = 1, homeK = 1; // the zoom that shows everything, and the one it starts with

const binOf = y => y < -4000 ? 1000 : y < -1000 ? 500 : y < 0 ? 200 : y < 1000 ? 100 : y < 1500 ? 50 : y < 1800 ? 20 : y < 1900 ? 10 : 2;
function timeScale() {
  // Each stretch of time gets a little room, and more where events crowd. The stretches get
  // shorter towards today, because far more is known about recent times.
  const from = visible[0]?.t0 ?? first, to = visible.at(-1)?.t0 ?? last, edges = [];
  for (let y = first; y <= last; y += binOf(y)) edges.push(y);
  edges.push(last + 1);
  const a = Math.max(0, d3.bisectRight(edges, from) - 1), b = Math.max(a + 2, d3.bisectRight(edges, to) + 1), used = edges.slice(a, b);
  const count = new Array(used.length).fill(0);
  for (const e of visible) count[Math.max(0, d3.bisectRight(used, e.t0) - 1)]++;
  const w = used.slice(0, -1).map((_, i) => 1 + Math.pow(count[i], 0.8) * 0.9), total = d3.sum(w), stops = [0];
  w.forEach(v => stops.push(stops.at(-1) + v / total));
  return d3.scaleLinear().domain(used).range(stops.map(s => LEFT + s * (worldW - LEFT - 50))).clamp(true);
}

// Most links go to or from what happened worldwide, so that row sits in the middle: where the
// regions above it hold about as much as those below.
const rows = (() => {
  const local = regions.filter(r => r !== 'Worldwide');
  const room = local.map(r => d3.sum(events.filter(e => e.region === r), e => Math.sqrt(e.impact)));
  const uneven = i => Math.abs(d3.sum(room.slice(0, i)) - d3.sum(room.slice(i)));
  const at = d3.least(d3.range(local.length + 1), uneven);
  return [...local.slice(0, at), 'Worldwide', ...local.slice(at)];
})();

// Pushes overlapping bubbles apart, the smaller one further. d3 has a force for this, but it takes
// seconds on a phone with thousands of bubbles of very uneven sizes. Here every bubble only looks
// at the smaller ones near it, through a grid.
function apart(room, times) {
  const CELL = 8;
  let order, R;
  const once = () => {
    const cols = Math.ceil(worldW / CELL) + 1, high = Math.ceil(worldH / CELL) + 1, n = order.length;
    const head = new Int32Array(cols * high).fill(-1), next = new Int32Array(n);
    const col = v => Math.max(0, Math.min(cols - 1, Math.floor(v / CELL))), row = v => Math.max(0, Math.min(high - 1, Math.floor(v / CELL)));
    for (let i = 0; i < n; i++) { const e = order[i], c = row(e.y + e.vy) * cols + col(e.x + e.vx); next[i] = head[c]; head[c] = i; }
    for (let i = 0; i < n; i++) {
      const a = order[i], ra = R[i], ax = a.x + a.vx, ay = a.y + a.vy, far = 2 * ra, c1 = col(ax + far), r1 = row(ay + far);
      for (let r = row(ay - far); r <= r1; r++) for (let c = col(ax - far); c <= c1; c++) for (let j = head[r * cols + c]; j > i; j = next[j]) {
        const b = order[j], both = ra + R[j];
        const dx = a.x + a.vx - b.x - b.vx || 1e-6, dy = a.y + a.vy - b.y - b.vy || 1e-6, d2 = dx * dx + dy * dy;
        if (d2 >= both * both) continue;
        const d = Math.sqrt(d2), push = (both - d) / d, share = R[j] * R[j] / (ra * ra + R[j] * R[j]);
        a.vx += dx * push * share; a.vy += dy * push * share;
        b.vx -= dx * push * (1 - share); b.vy -= dy * push * (1 - share);
      }
    }
  };
  const force = () => { for (let i = 0; i < times; i++) once(); };
  force.initialize = nodes => { order = [...nodes].sort((a, b) => room(b) - room(a)); R = Float64Array.from(order, room); };
  return force;
}

function layout() {
  const box = $('chart').getBoundingClientRect();
  W = box.width; H = box.height;
  worldW = Math.max(W, 1250);
  // A phone on its side gets a flatter chart, which fills its width.
  worldH = H < 420 ? Math.max(340, worldW * (H - 32) / W) : Math.max(H - 34, 760);
  x = timeScale();
  const present = rows.filter(r => visible.some(e => e.region === r));
  const area = r => d3.sum(visible.filter(e => e.region === r), e => Math.sqrt(weightOf(e)));
  const share = present.map(r => 0.35 * d3.mean(present, area) + area(r)), sum = d3.sum(share);
  let y = 0;
  bands = present.map((r, i) => { const h = worldH * share[i] / sum, b = { name: r, y0: y, y1: y + h }; y += h; return b; });
  const bandOf = new Map(bands.map(b => [b.name, b]));
  // A handful of events should not fill the page: they share less room.
  const fill = (through ? 0.08 : 0.13) * Math.min(1, (visible.length + 4) / 30);
  const scale = Math.sqrt(worldW * worldH * fill / (Math.PI * d3.sum(visible, weightOf)));
  // With thousands of events most are dots, which grow as you zoom in.
  const least = Math.max(0.9, Math.min(5, 5 * Math.sqrt(150 / Math.max(1, visible.length))));
  for (const e of visible) {
    const b = bandOf.get(e.region);
    e.r = Math.max(least, Math.min(scale * Math.sqrt(weightOf(e)), (b.y1 - b.y0) / 2 - 3));
    e.tx = x(e.t0); e.band = b; e.x = e.tx;
    e.y = (b.y0 + b.y1) / 2 + ((d3.randomLcg(e.i / events.length)() - 0.5) * (b.y1 - b.y0)) * 0.6;
  }
  const sim = d3.forceSimulation(visible).stop()
    .force('x', d3.forceX(e => e.tx).strength(0.8))
    .force('y', d3.forceY(e => (e.band.y0 + e.band.y1) / 2).strength(0.03))
    .force('hit', apart(e => e.r + Math.min(2, e.r * 0.4), visible.length > 800 ? 1 : 3));
  for (let i = 0, n = visible.length > 800 ? 90 : 220; i < n; i++) {
    sim.tick();
    for (const e of visible) {
      e.y = Math.max(e.band.y0 + e.r + 2, Math.min(e.band.y1 - e.r - 2, e.y));
      // Bubbles may overlap a little, but never drift away from their date.
      const slack = 5 + e.r * 0.3;
      e.x = Math.max(e.tx - slack, Math.min(e.tx + slack, e.x));
    }
  }
  bySize = [...visible].sort((a, b) => b.r - a.r || b.impact - a.impact);
}

const curve = l => {
  const a = l.s, b = l.t, dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1;
  const cx = a.x + dx / 2 - dy * 0.12, cy = a.y + dy / 2 + dx * 0.12;
  const u = Math.hypot(cx - a.x, cy - a.y) || 1, v = Math.hypot(b.x - cx, b.y - cy) || 1;
  const x0 = a.x + (cx - a.x) / u * a.r, y0 = a.y + (cy - a.y) / u * a.r;
  const x1 = b.x - (b.x - cx) / v * b.r, y1 = b.y - (b.y - cy) / v * b.r;
  // Drawn as two halves of the same curve, because an arrow can only sit where two pieces meet.
  const ax = (x0 + cx) / 2, ay = (y0 + cy) / 2, bx = (cx + x1) / 2, by = (cy + y1) / 2;
  return `M${x0},${y0}Q${ax},${ay} ${(ax + bx) / 2},${(ay + by) / 2}Q${bx},${by} ${x1},${y1}`;
};

// Only what can be seen is drawn: bubbles inside the window that are more than a speck.
const SPECK = 1.7, MOST = 1000;
let shown = [];
function draw() {
  const x0 = T.invertX(-40), x1 = T.invertX(W + 40), y0 = T.invertY(-40), y1 = T.invertY(H + 10), small = visible.length < 400 ? 0 : SPECK;
  shown = bySize.filter(e => e.r * k >= small && e.x + e.r > x0 && e.x - e.r < x1 && e.y + e.r > y0 && e.y - e.r < y1).slice(0, MOST);
  d3.select('#tip').attr('markerWidth', 9 / k).attr('markerHeight', 9 / k); // the same size at any zoom
  const on = new Set(shown);
  if (gathered) { shown = gathered.picked; on.clear(); shown.forEach(e => on.add(e)); }
  else for (const e of lit) if (seen.has(e) && !on.has(e)) { on.add(e); shown.push(e); }
  const focus = focused();
  const drawn = links.filter(l => on.has(l.s) && on.has(l.t) && (!gathered || own(l, focus)) && (l.main || l.s === focus || l.t === focus || links.length < 1500 || Math.min(l.s.r, l.t.r) * k > 6));
  gBand.selectAll('rect').data(bands).join('rect').attr('class', 'band').attr('x', -worldW).attr('width', worldW * 3)
    .attr('y', b => b.y0).attr('height', b => b.y1 - b.y0).attr('fill-opacity', (b, i) => i % 2 ? 0 : 0.028);
  gLink.selectAll('path').data(drawn, l => l.s.i + '>' + l.t.i).join('path').attr('class', l => 'link' + (l.main ? ' main' : '') + (l.via ? ' via' : '') + (focus && own(l, focus) ? ' lit' : '')).attr('d', curve).style('stroke', l => l.main ? l.t.color : 'var(--ink)')
    .attr('stroke-width', l => 0.5 + 2 * l.w).attr('marker-mid', l => focus && own(l, focus) ? 'url(#tip)' : null);
  gNode.selectAll('g').data(shown, e => e.i).join(enter => {
    const g = enter.append('g').attr('class', 'node');
    g.append('circle');
    return g.on('click', (ev, e) => { ev.stopPropagation(); if (!faded(e)) select(e); })
      .on('pointerenter', (ev, e) => ev.pointerType === 'mouse' && !faded(e) && e !== chosen && hover(e, ev))
      .on('pointerleave', () => hover(null));
  }).attr('class', e => 'node' + (lit.has(e) ? ' lit' : '') + (e === focus ? ' on' : '')).attr('transform', e => `translate(${e.x},${e.y})`)
    .select('circle').attr('r', e => e.r).style('fill', e => e.color);
}

// ---------- axis and labels ----------
// Regions with room for their name. On a small screen the widest ones come first.
const nameY = b => gathered ? T.applyY(b.y0 + gathered.row / 2) + 5 : Math.max(T.applyY(b.y0) + 18, Math.min(18, T.applyY(b.y1) - 6));
const named = () => {
  const inView = bands.filter(b => T.applyY(b.y1) >= 14 && T.applyY(b.y0) <= H - 50), kept = [];
  for (const b of [...inView].sort((a, c) => (c.y1 - c.y0) - (a.y1 - a.y0)))
    if (kept.every(o => Math.abs(nameY(o) - nameY(b)) >= 14)) kept.push(b);
  return inView.filter(b => kept.includes(b));
};
// Time is stretched unevenly, so round years come first, wherever there is room. The gaps between
// them are then filled with finer years, when a whole regular series fits.
const COARSE = [5000, 1000, 500, 100, 50], FINE = [100, 50, 20, 10, 5, 2, 1], GAP = 70;
function years() {
  const at = y => T.applyX(x(y)), [d0, d1] = [x.domain()[0], last], out = [d0];
  for (const s of COARSE) for (let y = Math.ceil(d0 / s) * s; y <= d1; y += s) if (out.every(o => Math.abs(at(o) - at(y)) >= GAP)) out.push(y);
  out.sort((a, b) => a - b); out.push(d1 + 1);
  const y0 = x.invert(T.invertX(0)), y1 = x.invert(T.invertX(W)), fill = (a, b, n) => {
    if (b < y0 || a > y1 || at(b) - at(a) < 2 * GAP) return;
    for (; n < FINE.length; n++) {
      const all = [a, ...d3.range(Math.floor(a / FINE[n]) * FINE[n] + FINE[n], b, FINE[n]), b];
      if (all.length < 3) continue;
      if (all.length > 200 || all.some((y, i) => i && at(y) - at(all[i - 1]) < GAP)) continue;
      out.push(...all.slice(1, -1));
      for (let i = 1; i < all.length; i++) fill(all[i - 1], all[i], n + 1);
      return;
    }
  };
  [...out].forEach((y, i, all) => i && fill(all[i - 1], y, 0));
  return out.filter(y => y <= d1);
}
const half = y => era(y).length * 3.8 + 4; // of the width of a year, on the axis
function axis() {
  const floor = gathered ? gathered.floor : H;
  const ticks = (gathered ? gathered.years.map(([y, at]) => [y, T.applyX(at)]) : years().map(y => [y, T.applyX(x(y))])).filter(t => gathered || (t[1] > 34 && t[1] < W - 34)).sort((a, b) => a[1] - b[1]);
  gGrid.selectAll('line').data(ticks, t => t[0]).join('line').attr('class', 'grid').attr('x1', t => t[1]).attr('x2', t => t[1]).attr('y1', 0).attr('y2', floor - 30);
  gAxis.selectAll('rect').data([0]).join('rect').attr('y', floor - 30).attr('width', W).attr('height', H - floor + 31).attr('fill', '#15171a');
  let used = -99;
  const told = ticks.filter(t => !gathered || (t[1] > 0 && t[1] < gathered.wide)).map(([y, at]) => [y, gathered ? Math.max(half(y), Math.min(gathered.wide - half(y), at)) : at]);
  gAxis.selectAll('text').data(told.filter(([y, at]) => at - half(y) >= used && (used = at + half(y), true)), t => t[0]).join('text').attr('class', 'tick').attr('x', t => t[1]).attr('y', floor - 10).text(t => era(t[0]));
  gNames.selectAll('text').data(named()).join('text').attr('class', 'bandname').attr('x', 12)
    .attr('y', nameY).text(b => b.name)
    .style('paint-order', 'stroke').attr('stroke', '#15171a').attr('stroke-width', 4);
}

let chosen = null, over = null, lit = new Set();
// A click holds the focus until a click on empty space. Meanwhile the unrelated events do not react.
const faded = e => chosen && !lit.has(e);
const focused = () => chosen || over, own = (l, focus) => l.s === focus || l.t === focus;
function labels() {
  if (gathered) return gatheredLabels();
  const size = 13 / k, pad = 5 / k, taken = [];
  const focus = focused();
  // Region names sit over the left edge: keep event names clear of them.
  for (const b of named()) { const y0 = T.invertY(Math.max(T.applyY(b.y0) + 18, 18)); taken.push([T.invertX(6), y0 - size, T.invertX(20 + b.name.length * 7.4), y0 + pad]); }
  const order = shown.filter(e => lit.has(e) || e.r * k >= 6).sort((a, b) => (b === focus) - (a === focus) || lit.has(b) - lit.has(a) || b.r - a.r);
  const solid = focus ? order.filter(e => lit.has(e)) : order;
  const show = [], icons = [], leads = [];
  for (const e of shown) e.named = false;
  for (const e of order) {
    if (focus && !lit.has(e)) break;
    const lines = wrap(e.name, e.r * 1.62 / (size * 0.54)), h = size * 1.12;
    if (lines && lines.length * h < e.r * 1.5) {
      const mark = lines.length * h + size * 1.5 < e.r * 1.55 ? size * 1.45 : 0; // room for the icon above the name?
      if (mark) icons.push({ e, s: mark, x: e.x, y: e.y - lines.length * h / 2 - size * 0.1 });
      lines.forEach((text, i) => show.push({ e, text, key: e.i + '.' + i, cx: e.x, cy: e.y + mark / 2 + size * 0.35 + (i - (lines.length - 1) / 2) * h, inside: true }));
      e.named = true;
      continue;
    }
    const w = e.name.length * size * 0.56;
    const spots = [[e.x, e.y + e.r + size * 1.05], [e.x, e.y - e.r - size * 0.35], [e.x + e.r + w / 2 + pad, e.y + size * 0.35], [e.x - e.r - w / 2 - pad, e.y + size * 0.35]];
    // A highlighted event always gets its name: search further and further away, with a thin line
    // back to the event when the name ends up far from it.
    if (focus) for (let far = 1.2; far < 16; far += 1.2) for (const [dx, dy] of [[0, 1], [0, -1], [1, 0], [-1, 0], [1, 1], [-1, 1], [1, -1], [-1, -1]]) {
      spots.push([e.x + dx * (e.r + w / 2 + pad + (dy ? 0 : far * size)), e.y + (dy ? dy * (e.r + far * size) + size * (dy > 0 ? 1.05 : -0.35) : size * 0.35)]);
    }
    const clear = ([cx, cy], over) => {
      const box = [cx - w / 2, cy - size * 0.85, cx + w / 2, cy + size * 0.2];
      if (T.applyY(box[3]) > H - 32 || T.applyY(box[1]) < 2 || T.applyX(box[0]) < 2 || T.applyX(box[2]) > W - 2) return false;
      if (taken.some(t => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1])) return false;
      return over || !solid.some(o => o !== e && Math.hypot(o.x - Math.max(box[0], Math.min(o.x, box[2])), o.y - Math.max(box[1], Math.min(o.y, box[3]))) < o.r);
    };
    // A big bubble squeezed between others is named across itself, rather than not at all.
    const across = [e.x, e.y + Math.min(e.r, 12 / k) + size * 0.95];
    const free = spots.find(s => clear(s)) ?? (e.r * k >= 17 && clear(across, true) ? across : undefined);
    if (!free && e !== focus) continue; // its name shows once there is room, by zooming or hovering
    const [cx, cy] = free || spots[0];
    taken.push([cx - w / 2 - pad, cy - size, cx + w / 2 + pad, cy + pad]);
    show.push({ e, text: e.name, key: String(e.i), cx, cy });
    if (focus) {
      // From the edge of the bubble to the nearest point of the name.
      const tx = Math.max(cx - w / 2, Math.min(e.x, cx + w / 2)), ty = cy < e.y ? cy + size * 0.2 : Math.max(e.y, cy - size * 0.85), gap = Math.hypot(tx - e.x, ty - e.y);
      if (gap > e.r + size) leads.push({ e, x1: e.x + (tx - e.x) / gap * e.r, y1: e.y + (ty - e.y) / gap * e.r, x2: tx, y2: ty });
    }
  }
  gLead.selectAll('line').data(leads, d => d.e.i).join('line').attr('class', 'lead').attr('x1', d => d.x1).attr('y1', d => d.y1).attr('x2', d => d.x2).attr('y2', d => d.y2);
  gLabel.selectAll('text').data(show, d => d.key).join('text').attr('class', d => 'label' + (d.inside ? ' in' : '') + (lit.has(d.e) ? ' lit' : ''))
    .attr('x', d => d.cx).attr('y', d => d.cy).attr('font-size', size).attr('stroke-width', 3.5 / k).style('text-anchor', null).text(d => d.text);
  for (const e of shown) if (!e.named && e.r * k >= 6.5) icons.push({ e, s: Math.min(e.r * 1.25, 24 / k), x: e.x, y: e.y });
  gIcon.selectAll('use').data(icons, d => d.e.i).join('use').attr('href', d => '#i-' + d.e.class)
    .attr('class', d => 'glyph' + (lit.has(d.e) ? ' lit' : ''))
    .attr('x', d => d.x - d.s / 2).attr('y', d => d.y - d.s / 2).attr('width', d => d.s).attr('height', d => d.s);
}
// Break a name into lines of at most `room` characters; null when a word alone is too long.
function wrap(name, room) {
  const lines = [];
  for (const word of name.split(' ')) {
    if (word.length > room) return null;
    const last = lines.at(-1);
    if (last != null && (last + ' ' + word).length <= room) lines[lines.length - 1] = last + ' ' + word; else lines.push(word);
  }
  return lines;
}

// ---------- focus ----------
function relight() {
  const focus = focused();
  lit = new Set(focus ? [focus, ...[...focus.parents, ...focus.children].map(l => l.e), ...links.filter(l => own(l, focus)).flatMap(l => [l.s, l.t])] : []);
  view.classed('busy', !!focus).classed('held', !!chosen);
  draw(); labels();
}

// The card sits in the far top corner, so it does not cover the related events near the pointer.
function placeCard(ev) {
  const c = $('card'), b = c.parentElement.getBoundingClientRect(), right = ev.clientX - b.left < b.width * 0.55;
  const free = b.width - (chosen && !sheet() ? $('panel').offsetWidth : 0);
  c.style.left = (right ? free - c.offsetWidth - 12 : 12) + 'px';
}
const states = list => esc(list.slice(0, 9).join(', ')) + (list.length > 9 ? ` and ${list.length - 9} more` : '');
const few = list => list.slice(0, 4).map(l => esc(l.e.name)).join(', ') + (list.length > 4 ? ` and ${list.length - 4} more` : '');
function hover(e, ev) {
  over = e; relight();
  const c = $('card');
  c.style.display = e ? 'block' : 'none';
  if (!e) return;
  c.innerHTML = `<h2>${esc(e.name)}</h2><div class="meta">${dates(e)} · ${people(e.people)} people affected</div><div class="what"></div>
    <dl>${e.parents.length ? `<dt>Causes</dt><dd>${few(e.parents)}</dd>` : ''}${e.children.length ? `<dt>Led to</dt><dd>${few(e.children)}</dd>` : ''}</dl><div class="map"></div>`;
  placeCard(ev);
  details(e, d => {
    if (over !== e) return;
    c.querySelector('.what').textContent = d.description;
    borders(d, () => over === e && drawMap(c.querySelector('.map'), e, d.map, 290, false));
  });
}

// ---------- map ----------
const loading = {};
const load = src => loading[src] ??= new Promise(ok => { const s = document.createElement('script'); s.src = src; s.onload = s.onerror = ok; document.head.append(s); });
// What one event needs once opened: its text, the reasons of its links, its map. By the file.
// The address carries the build, and each entry its event: a page left open while a new build is
// published would otherwise show the text of whatever event took this place.
const build = new URL(document.currentScript.src).search;
const OUTDATED = 'This page has been updated since you opened it. Reload it to read about this event.';
function details(e, done) {
  const file = Math.floor(e.i / perFile), get = () => window.DETAILS[file]?.[e.i % perFile];
  const give = () => { const d = get(); if (d?.id === e.id) done(d); else if (d) outdated(e); };
  if (get()) give(); else load(`details/${file}.js${build}`).then(give);
}
function outdated(e) {
  if (over === e) $('card').querySelector('.what').textContent = OUTDATED;
  if (chosen === e) {
    const p = document.createElement('p'), b = document.createElement('button');
    p.textContent = OUTDATED; b.textContent = 'Reload'; b.onclick = () => location.reload();
    $('panel').append(p, b);
  }
}
const periodOf = year => borderFiles.findLast(y => y <= year);
function borders(d, done) {
  if (d.map) Promise.all([load('borders/land.js'), load(`borders/${periodOf(d.map.year)}.js`)]).then(() => BORDERS[periodOf(d.map.year)] && BORDERS.land && done());
}
const statesIn = year => Object.fromEntries(Object.entries(BORDERS[periodOf(year)]).map(([name, shapes]) => [name, shapes.find(s => s[0] <= year && year <= s[1])?.[2]]).filter(s => s[1]));
function drawMap(el, e, map, w, close) {
  const all = statesIn(map.year), h = Math.round(w * (close ? 0.66 : 0.5)), touched = [...map.main, ...map.also].filter(s => all[s]);
  const world = d3.geoNaturalEarth1().fitExtent([[2, 2], [w - 2, h - 2]], BORDERS.land);
  let proj = world;
  if (close) {
    const near = map.main.filter(s => all[s]);
    const shape = { type: 'GeometryCollection', geometries: (near.length ? near : touched).map(s => all[s]) };
    proj = d3.geoNaturalEarth1().fitExtent([[18, 18], [w - 18, h - 18]], shape);
    if (proj.scale() < world.scale() * 1.5) return drawMap(el, e, map, w, false);
    const most = world.scale() * 7;
    if (proj.scale() > most) { const c = d3.geoCentroid(shape); proj.scale(most).translate([0, 0]); const [a, b] = proj(c); proj.translate([w / 2 - a, h / 2 - b]); }
    proj.clipExtent([[-5, -5], [w + 5, h + 5]]);
  }
  const path = d3.geoPath(proj), fill = e.color;
  const one = (s, a) => `<path d="${path(all[s]) || ''}" fill="${fill}" fill-opacity="${a}" stroke="#15171a" stroke-width=".7"><title>${esc(s)}</title></path>`;
  el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Map of ${era(map.year)}: ${esc(touched.join(', '))}"><path d="${path(BORDERS.land)}" fill="#3a3f46"/>` +
    (close ? Object.keys(all).filter(s => !touched.includes(s)).map(s => `<path d="${path(all[s]) || ''}" fill="#3a3f46" stroke="#15171a" stroke-width=".7"><title>${esc(s)}</title></path>`).join('') : '') +
    map.also.filter(s => all[s]).map(s => one(s, 0.5)).join('') + map.main.filter(s => all[s]).map(s => one(s, 1)).join('') + '</svg>';
}

// ---------- panel ----------
const odds = w => { const p = Math.round(100 * (1 - w)); return p < 1 ? 'under 1%' : p + '%'; };
const rel = (l, why, without) => `<button class="rel" data-i="${l.e.i}">${icon(l.e.class)}<b>${esc(l.e.name)}</b> <small>${era(Math.floor(l.e.t0))}${l.w ? ` · ${odds(l.w)} likely without ${without}` : ''}</small>${why ? `<em>${esc(why)}</em>` : ''}</button>`;
const found = (what, f) => f ? `<p class="meta">${what}: ${esc(f.text)}${/^https?:\/\//.test(f.url) ? ` <a href="${esc(f.url)}" rel="noopener nofollow">Source</a>` : ''}</p>` : '';
const section = (title, list, d, without) => list.length ? `<h3>${title}</h3>${list.map(l => rel(l, d.why?.[l.e.i], without)).join('')}` : '';
const mapHead = d => `<div class="maphead"><h3 style="margin:0">Where, with the borders of ${era(d.map.year)}</h3><button id="mapzoom">World</button></div><div class="map"></div>
  <p class="meta">Hit hardest: ${states(d.map.main) || 'not singled out'}.${d.map.also.length ? ` Also affected: ${states(d.map.also)}.` : ''}</p>`;
const BAR = '<div class="bar"><button class="grab" aria-label="Taller or shorter"></button><button class="x" aria-label="Close">×</button></div>';
function select(e, moved) {
  chosen = e; over = null; $('card').style.display = 'none';
  $('panel').style.display = e ? 'block' : 'none'; $('panel').classList.remove('tall');
  if (e) { cover(null); $('first').style.display = 'none'; }
  if (!moved) track(e);
  document.title = (e ? e.name + ' · ' : '') + 'History evolution';
  if (!e || !seen.has(e)) release();
  relight();
  if (e && seen.has(e)) gather(e);
  if (e) { $('panel').innerHTML = `${BAR}<h2 style="padding-right:36px">${esc(e.name)}</h2>`; details(e, d => chosen === e && open(e, d)); }
}
function open(e, d) {
  const p = $('panel'), after = e.total - e.impact;
  p.innerHTML = `${BAR}<h2 style="padding-right:36px">${esc(e.name)}</h2>
    <div class="meta">${icon(e.class)} ${dates(e)} · ${esc(d.kind)} · ${esc(e.region)}</div><p>${esc(d.description)}</p>
    ${seen.has(e) ? '' : `<p class="away">Not in this view. <button data-all>See it among all events</button></p>`}
    ${e.main ? `<p class="chain">Traced back: ${chain(e).slice(-6).map(o => `<button data-i="${o.i}" style="color:${o.color}">${esc(o.name)}</button>`).join(' → ')} → ${esc(e.name)}</p>` : ''}
    <div class="facts"><div><b>${pct(e.impact)}</b><span>of humanity, people × intensity</span></div>
    <div><b>${people(e.people)}</b><span>directly affected</span></div>
    <div><b>${Math.round(e.intensity)}/100</b><span>${feel(e.intensity)}</span></div></div>
    ${after >= 0.01 ? `<p class="meta">Direct effects only. What it led to adds ${pct(after)}, counted from the links and their weights.</p>` : ''}
    ${gathered && gathered.shown < gathered.total ? `<p class="meta">The chart shows the ${gathered.shown} strongest of its ${gathered.total} links. All are listed below.</p>` : ''}
    ${found('Figures found', d.source)}
    ${d.small ? '<p class="meta">Small by itself. It is here for what it set off.</p>' : ''}
    ${d.map ? mapHead(d) : ''}
    ${section('What caused it', e.parents, d, 'that')}
    ${found('What historians say', d.causes)}
    ${section('What it led to', e.children, d, 'this')}
    ${d.part_of != null ? section('Part of', [{ e: events[d.part_of] }], {}) : ''}
    ${d.parts.length ? `<h3>Smaller events inside it</h3>${d.parts.map(([name, year]) => `<div class="rel"><b>${esc(name)}</b> <small>${era(year)}</small></div>`).join('')}` : ''}
    <p style="margin-top:20px"><a href="https://en.wikipedia.org/wiki/${encodeURIComponent(e.id.replace(/ /g, '_'))}">Read about it on Wikipedia</a></p>`;
  p.scrollTop = 0;
  let close = true;
  const show = () => borders(d, () => chosen === e && drawMap(p.querySelector('.map'), e, d.map, 350, close));
  show();
  if (d.map) $('mapzoom').onclick = ev => { close = !close; ev.target.textContent = close ? 'World' : 'Closer'; show(); };
}
// Opening an event pulls its strongest causes and consequences in next to it: causes to the left,
// consequences to the right, in order of date, each still in the band of its region. The chart
// itself is far too wide for that, above all on a phone. `gathered` remembers what to put back.
let gathered = null, pulling;
const WIDE = 0.56; // how wide a letter is, in font sizes
function gather(e, still) {
  const small = sheet() || H < 420, size = small ? 12 : 13, aw = W - (sheet() ? 0 : $('panel').offsetWidth), floor = sheet() ? H - $('panel').offsetHeight : H, ah = floor - 36;
  const from = new Map(), screen = n => [T.applyX(n.x), T.applyY(n.y), n.r * k];
  if (gathered) gathered.picked.forEach(n => from.set(n, screen(n)));
  release(true);
  const best = side => { const m = new Map(); for (const l of links) if (own(l, e)) { const n = l.s === e ? l.t : l.s; if ((l.s === e) === side && n !== e && l.w > (m.get(n) ?? 0)) m.set(n, l.w); } return [...m].sort((a, b) => b[1] - a[1]).map(d => d[0]); };
  const causes = best(false), effects = best(true).filter(n => !causes.includes(n)), order = [];
  for (let i = 0; i < Math.max(causes.length, effects.length); i++) for (const side of [causes, effects]) if (side[i]) order.push(side[i]);
  const most = d3.max([e, ...order], weightOf), low = small ? 17 : 21, R = small ? 15 : 24;
  const radius = n => (n === e ? 9 : 4) + ((n === e ? R : low / 2) - (n === e ? 9 : 4)) * Math.sqrt(weightOf(n) / most);
  const slim = aw < 640, mid = aw * (slim ? 0.5 : Math.max(0.3, Math.min(0.7, (causes.length + 1) / (order.length + 2)))), edge = slim ? 14 : 24, gap = slim ? 58 : 130;
  const wide = n => n.name.length * size * WIDE;

  // Rows inside each band: an event takes the first one where it and its name fit.
  function pack(count) {
    const use = new Set(order.slice(0, count)), spot = new Map([[e, { x: mid, r: radius(e) }]]);
    for (const [side, x0, x1] of [[causes, edge, mid - gap], [effects, mid + gap, aw - edge]]) {
      const inside = side.filter(n => use.has(n)).sort((a, b) => a.t0 - b.t0);
      inside.forEach((n, i) => {
        const at = inside.length > 1 ? x0 + (x1 - x0) * i / (inside.length - 1) : (x0 + x1) / 2, r = radius(n), w = wide(n) + r + 6;
        // Names point away from the open event where there is room.
        const left = side === causes ? at - w > 4 : at + w > aw - 4;
        spot.set(n, { x: at, r, left, span: left ? [at - w - 8, at + r + 8] : [at - r - 8, at + w + 8] });
      });
    }
    const tall = Math.ceil((2 * spot.get(e).r + size + 8) / low), out = [];
    for (const name of rows) {
      const here = [...spot.keys()].filter(n => n.region === name).sort((a, b) => a.t0 - b.t0);
      if (!here.length) continue;
      const mine = here.includes(e), lines = [], title = [0, 20 + name.length * 7.4];
      const line = i => lines[i] ??= i === 0 || (mine && i === tall) ? [title] : [];
      if (mine) for (let i = 0; i < tall; i++) line(i).push([mid - Math.max(spot.get(e).r, wide(e) / 2) - 10, mid + Math.max(spot.get(e).r, wide(e) / 2) + 10]);
      for (const n of here) if (n !== e) {
        const [a, b] = spot.get(n).span; let i = 0;
        while (line(i).some(t => a < t[1] && b > t[0])) i++;
        lines[i].push([a, b]); spot.get(n).line = i;
      }
      // The open event sits in the middle of its band, the other rows above and below it.
      const above = mine ? Math.floor((lines.length - tall) / 2) : 0;
      if (mine) for (const n of here) if (n !== e) { const i = spot.get(n).line; spot.get(n).line = i < tall ? i + above : i - tall < above ? i - tall : i; }
      if (mine) spot.get(e).line = above;
      out.push({ name, lines: lines.length || 1, here });
    }
    return { spot, out, tall, total: d3.sum(out, b => b.lines) };
  }
  let n = Math.min(order.length, small ? 24 : 40), p = pack(n);
  while (n > 1 && p.total * low + p.out.length * 6 > ah) p = pack(--n);
  const row = Math.min(small ? 26 : 34, (ah - p.out.length * 6) / p.total), picked = [...p.spot.keys()];
  gathered = { e, picked, spot: p.spot, floor, wide: aw, row: row + 6, size, shown: n, total: order.length, T, x, bands, was: new Map(picked.map(n => [n, [n.x, n.y, n.r]])) };
  for (const n of picked) if (!from.has(n)) from.set(n, screen(n));
  let y = Math.max(0, (ah - p.total * row - p.out.length * 6) / 2);
  bands = p.out.map(b => { const h = b.lines * row + 6, band = { name: b.name, y0: y, y1: y + h }; y += h; return band; });
  p.out.forEach((b, i) => b.here.forEach(n => {
    const s = p.spot.get(n);
    s.y = bands[i].y0 + 3 + (n === e ? s.line * row + (p.tall * row - size - 4) / 2 : (s.line + 0.5) * row);
  }));
  // The years under the chart are those of the events themselves: the ends first, then what fits.
  const dated = picked.filter(n => n !== e).sort((a, b) => p.spot.get(a).x - p.spot.get(b).x);
  gathered.years = [];
  for (const n of [e, dated[0], dated.at(-1), ...dated]) if (n) {
    const yr = Math.floor(n.t0), at = p.spot.get(n).x;
    const told = (y, at) => Math.max(half(y), Math.min(aw - half(y), at));
    if (gathered.years.every(([o, was]) => Math.abs(told(o, was) - told(yr, at)) > half(o) + half(yr) && (o < yr) === (was < at))) gathered.years.push([yr, at]);
  }

  const put = t => { for (const n of picked) { const s = p.spot.get(n), f = from.get(n); n.x = f[0] + (s.x - f[0]) * t; n.y = f[1] + (s.y - f[1]) * t; n.r = f[2] + (s.r - f[2]) * t; } };
  svg.interrupt(); pulling?.stop(); zoom.scaleExtent([1, 3]);
  put(1); svg.call(zoom.transform, d3.zoomIdentity);
  if (still || matchMedia('(prefers-reduced-motion:reduce)').matches) return;
  put(0);
  pulling = d3.timer(ms => { const t = Math.min(1, ms / 420); put(d3.easeCubicOut(t)); draw(); labels(); if (t === 1) pulling.stop(); });
}
// Everything back where it was before the first event was opened.
function release(quiet) {
  if (!gathered) return;
  pulling?.stop();
  for (const [n, [a, b, c]] of gathered.was) { n.x = a; n.y = b; n.r = c; }
  const back = gathered.T; bands = gathered.bands; gathered = null;
  svg.interrupt().call(zoom.scaleExtent([fitK, 90]).transform, back);
  if (!quiet) { cancelAnimationFrame(frame); axis(); draw(); labels(); }
}
function gatheredLabels() {
  const { e: focus, picked, spot } = gathered, size = gathered.size / k, icons = [];
  gLead.selectAll('line').remove();
  gLabel.selectAll('text').data(picked, n => String(n.i)).join('text').attr('class', n => 'label lit' + (n === focus ? ' main' : ''))
    .attr('x', n => n === focus ? n.x : n.x + (spot.get(n).left ? -1 : 1) * (n.r + 5 / k)).attr('y', n => n === focus ? n.y + n.r + size * 1.15 : n.y + size * 0.35)
    .attr('font-size', size).attr('stroke-width', 3.5 / k).style('text-anchor', n => n === focus ? 'middle' : spot.get(n).left ? 'end' : 'start').text(n => n.name);
  for (const e of picked) if (e.r * k >= 6.5) icons.push({ e, s: Math.min(e.r * 1.25, 24 / k), x: e.x, y: e.y });
  gIcon.selectAll('use').data(icons, d => d.e.i).join('use').attr('href', d => '#i-' + d.e.class).attr('class', 'glyph lit')
    .attr('x', d => d.x - d.s / 2).attr('y', d => d.y - d.s / 2).attr('width', d => d.s).attr('height', d => d.s);
}
// On an upright phone the panel follows the finger by its handle: up for the full height, down to
// shrink it, then to close it. A tap on the handle does the same without dragging.
let hold = null;
$('panel').addEventListener('pointerdown', ev => { if (ev.target.closest('.grab')) { hold = { y: ev.clientY, h: $('panel').offsetHeight, by: 0 }; ev.target.setPointerCapture(ev.pointerId); } });
$('panel').addEventListener('pointermove', ev => { if (hold) { hold.by = hold.y - ev.clientY; $('panel').style.height = Math.max(60, Math.min(H, hold.h + hold.by)) + 'px'; } });
for (const end of ['pointerup', 'pointercancel']) $('panel').addEventListener(end, () => {
  if (!hold) return;
  const { by } = hold, tall = $('panel').classList.contains('tall'); hold = null; $('panel').style.height = '';
  if (Math.abs(by) < 6) $('panel').classList.toggle('tall');
  else if (by > 40) $('panel').classList.add('tall');
  else if (by < -40 && tall) $('panel').classList.remove('tall');
  else if (by < -40) select(null);
});
$('panel').addEventListener('click', ev => {
  if (ev.target.closest('.grab')) { if (!ev.detail) $('panel').classList.toggle('tall'); return; } // from the keyboard
  if (ev.target.closest('.x')) return select(null);
  const b = ev.target.closest('[data-i]'); if (b) return select(events[b.dataset.i]);
  if (ev.target.closest('[data-all]')) { const e = chosen; setLens([], ''); select(e); }
});

// ---------- controls ----------
let frame;
// The chart cannot be pushed off the screen: each side stops at the edge, and what is smaller than the screen sits in its middle.
const zoom = d3.zoom().constrain(t => {
  // Zoomed in, the empty margins before the first event and after the last do not grow along.
  const hold = (at, long, room, before = 0, after = 0) => long * t.k <= room ? (room - long * t.k) / 2
    : Math.max(room - long * t.k + Math.max(0, after * t.k - 80), Math.min(0, Math.min(LEFT, room / 2) - before * t.k, at));
  const [w, h, wide, high] = gathered ? [gathered.wide, gathered.floor - 32, gathered.wide, gathered.floor - 32] : [worldW, worldH, W, H - 32];
  return d3.zoomIdentity.translate(hold(t.x, w, wide, gathered ? 0 : LEFT, gathered ? 0 : 50), hold(t.y, h, high)).scale(t.k);
}).on('zoom', ev => {
  T = ev.transform; k = T.k; view.attr('transform', T);
  if (ev.sourceEvent) $('first').style.display = 'none';
  $('whole').style.display = Math.abs(Math.log(k / (gathered ? 1 : homeK))) > 0.25 ? 'block' : 'none';
  $('whole').style.right = (gathered ? W - gathered.wide : 0) + 12 + 'px';
  cancelAnimationFrame(frame); frame = requestAnimationFrame(() => { axis(); draw(); labels(); });
});
// A finger is wide: a tap beside a small bubble counts for that bubble.
function near(ev) {
  const [px, py] = d3.pointer(ev, svg.node()), far = e => Math.hypot(T.applyX(e.x) - px, T.applyY(e.y) - py) - e.r * k;
  const e = d3.least(shown.filter(e => !faded(e)), far);
  return e && far(e) < 16 ? e : null;
}
svg.call(zoom).on('dblclick.zoom', null).on('click', ev => { const e = touch || ev.pointerType === 'touch' ? near(ev) : null; if (!e || e !== chosen) select(e); });
gLabel.on('click', ev => { const d = ev.target.__data__, e = d.e ?? d; ev.stopPropagation(); if (e !== chosen && !faded(e)) select(e); });
view.classed('finger', touch);
$('whole').onclick = () => svg.transition().duration(300).call(zoom.scaleTo, gathered ? 1 : homeK);
function fit() {
  fitK = Math.min(W / worldW, (H - 32) / worldH);
  const z = homeK = sheet() ? (H - 32) / worldH : fitK;
  svg.call(zoom.scaleExtent([fitK, 90]).transform, d3.zoomIdentity.translate(sheet() ? 0 : (W - worldW * z) / 2, 0).scale(z));
}
$('classes').innerHTML = `<button data-class="">All</button>` + Object.entries(CLASSES).map(([c, name]) => `<button data-class="${c}">${icon(c)}${name}</button>`).join('');
$('classes').addEventListener('click', ev => {
  const b = ev.target.closest('[data-class]'); if (!b) return;
  const c = b.dataset.class, add = ev.shiftKey || ev.ctrlKey || ev.metaKey;
  const next = new Set(c && add ? lens : []);
  if (c && lens.has(c) && (add || lens.size === 1)) next.delete(c); else if (c) next.add(c);
  setLens([...next], place);
});
// The number of events next to each place counts only the types chosen.
function listPlaces() {
  const pool = events.filter(e => !lens.size || lens.has(e.class));
  const tally = new Map();
  for (const e of pool) for (const p of new Set([...e.countries.main, ...e.countries.also, slug(e.region), ...e.countries.main.map(c => slug(regionOf[c] ?? ''))])) tally.set(p, (tally.get(p) ?? 0) + 1);
  const counted = [...places].map(([key, name]) => ({ key, name, n: tally.get(key) ?? 0 })).filter(p => p.n || p.key === place);
  const group = (label, list) => `<optgroup label="${label}">${list.map(p => `<option value="${p.key}">${esc(p.name)} (${p.n})</option>`).join('')}</optgroup>`;
  $('place').innerHTML = '<option value="">Whole world</option>' + group('Regions', counted.filter(p => !regionOf[p.key]))
    + group("Today's countries", counted.filter(p => regionOf[p.key]).sort((a, b) => a.name.localeCompare(b.name)));
  $('place').value = place;
}
$('place').addEventListener('change', ev => setLens([...lens], ev.target.value));
// The address keeps the view and the open event (#law, #war+treaty, #law@IN, #@europe, #war/Black_Death),
// so it can be shared and the back button works.
const byId = new Map(events.map(e => [e.id, e]));
function fromAddress() {
  const [, seenAs, id] = /^([^/]*)\/?(.*)$/.exec(location.hash.slice(1)), read = s => { try { return decodeURIComponent(s); } catch { return ''; } };
  const [types, at] = read(seenAs).split('@');
  return [types.split('+').filter(c => CLASSES[c]), places.has(at) ? at : '', byId.get(read(id).replace(/_/g, ' ')) ?? null];
}
const address = (classes, at, e) => [...classes].join('+') + (at ? '@' + at : '') + (e ? '/' + encodeURIComponent(e.id).replace(/%20/g, '_') : '');
const link = hash => hash ? '#' + hash : location.pathname + location.search;
// Each event opened is one step back. Closing goes back over all of them at once.
function track(e) {
  const hash = address(lens, place, e), depth = history.state?.depth ?? 0;
  if (hash === address(...fromAddress())) return;
  if (e) history.pushState({ depth: depth + 1 }, '', link(hash));
  else if (depth) history.go(-depth);
  else history.replaceState(null, '', link(hash));
}
function setLens(classes, at, moved) {
  lens = new Set(classes); place = at;
  const hash = address(lens, place);
  if (!moved && hash !== address(...fromAddress())) history.pushState(null, '', link(hash));
  chosen = over = null; $('panel').style.display = $('card').style.display = 'none'; document.title = 'History evolution';
  if ($('help').style.display === 'block') cover(null);
  look(); titles(); start();
}
addEventListener('popstate', () => {
  const [types, at, e] = fromAddress();
  if (address(types, at) !== address(lens, place)) setLens(types, at, true);
  if (e !== chosen) select(e, true);
});
function titles() {
  for (const b of $('classes').children) b.setAttribute('aria-pressed', b.dataset.class ? lens.has(b.dataset.class) : !lens.size);
  const on = $('classes').querySelector('[aria-pressed=true]');
  if (on) $('classes').scrollLeft = on.offsetLeft - 60;
  const names = [...lens].map((c, i) => i ? CLASSES[c].toLowerCase() : CLASSES[c]).join(' + ');
  listPlaces();
  $('place').classList.toggle('set', !!place);
  $('title').innerHTML = `${esc([names, places.get(place)].filter(Boolean).join(', ') || 'What changed the most lives')}<span class="when">, ${era(Math.floor(narrowed() && visible.length ? visible[0].t0 : first))} to today</span>`;
  $('hint').textContent = `${visible.length.toLocaleString('en')} event${visible.length === 1 ? '' : 's'}. ${!visible.length ? 'Nothing big enough here yet. Try fewer filters.' : narrowed() ? 'Sizes compare them with each other. Dashed lines go through events of other types.' : `Zoom in for smaller ones. ${touch ? 'Tap' : 'Hover or click'} one for its causes and consequences.`}`;
  if ($('list').style.display === 'block') table();
}
function table() {
  $('list').classList.toggle('through', through);
  const sorted = [...visible].sort((a, b) => weightOf(b) - weightOf(a));
  // A screenful or so at a time: thousands of rows at once take seconds on a phone.
  more = () => {
    const next = sorted.splice(0, 150);
    if (next.length) $('list').querySelector('tbody').insertAdjacentHTML('beforeend', next.map(line).join(''));
  };
  $('list').innerHTML = `<table><thead><tr><th>Event</th><th>Type</th><th>Began</th><th>Region</th><th>Share of humanity</th><th>With what it led to</th><th>People affected</th></tr></thead><tbody></tbody></table>`;
  $('list').scrollTop = 0; more();
}
const line = e => `<tr><td><button data-i="${e.i}"><i class="dot" style="background:${e.color}"></i>${esc(e.name)}</button></td><td>${CLASSES[e.class]}</td><td>${era(Math.floor(e.t0))}</td><td>${esc(e.region)}</td><td>${pct(e.impact)}</td><td>${pct(e.total)}</td><td>${people(e.people)}</td></tr>`;
let more = () => {};
$('list').addEventListener('scroll', () => { const l = $('list'); if (l.scrollTop + 3 * l.clientHeight > l.scrollHeight) more(); }, { passive: true });
// The list and the help lie over the chart, one at a time.
function cover(box) {
  for (const b of ['help', 'list']) { $(b).style.display = b === box ? 'block' : 'none'; $(b + 'btn').setAttribute('aria-pressed', b === box); }
  if (box === 'list') table();
}
for (const b of ['help', 'list']) $(b + 'btn').onclick = () => cover($(b).style.display === 'block' ? null : b);
$('help').addEventListener('click', ev => ev.target.closest('.x') && cover(null));
$('through').onclick = () => { through = !through; $('through').setAttribute('aria-pressed', through); titles(); start(); };
$('list').addEventListener('click', ev => { const b = ev.target.closest('tbody tr')?.querySelector('[data-i]'); if (b) select(events[b.dataset.i]); });

// ---------- search ----------
const box = $('search'), hits = $('hits');
let find = q => (find = finder(events))(q); // built once the chart is there, or at the first search
setTimeout(() => find('war'), 1500);
if (matchMedia('(max-width:760px)').matches) box.placeholder = 'Search';
let list = [], at = 0;
function suggest() {
  const q = box.value.trim(); list = q ? find(q) : []; at = 0;
  hits.innerHTML = list.map((f, i) => `<li role="option" id="hit${i}" data-n="${i}">${icon(f.e.class)}<span><b>${esc(f.e.name)}</b>${f.by ? `<small>${esc(f.by)}</small>` : ''}</span><time>${era(Math.floor(f.e.t0))}</time></li>`).join('')
    || `<li class="none">Nothing found. Only the ${events.length.toLocaleString('en')} events that weigh most are here.</li>`;
  hits.style.display = q ? 'block' : 'none'; box.setAttribute('aria-expanded', !!q);
  hits.style.left = getComputedStyle(box.parentNode).position === 'static' ? '' : Math.min(0, document.documentElement.clientWidth - 12 - hits.offsetWidth - box.parentNode.getBoundingClientRect().left) + 'px';
  mark();
}
function mark() {
  [...hits.children].forEach((li, i) => li.setAttribute('aria-selected', i === at && !!list.length));
  if (list.length) { box.setAttribute('aria-activedescendant', 'hit' + at); hits.children[at].scrollIntoView({ block: 'nearest' }); } else box.removeAttribute('aria-activedescendant');
}
const shut = () => { hits.style.display = 'none'; box.setAttribute('aria-expanded', false); };
function pick(n) { const f = list[n]; if (!f) return; box.value = ''; list = []; shut(); box.blur(); select(f.e); }
box.addEventListener('input', suggest);
box.addEventListener('focus', () => { $('first').style.display = 'none'; if (box.value.trim()) suggest(); });
box.addEventListener('blur', () => { shut(); resized(); });
box.addEventListener('keydown', ev => {
  if (ev.key === 'Enter') { if (!list.length) suggest(); pick(at); }
  else if ((ev.key === 'ArrowDown' || ev.key === 'ArrowUp') && list.length) { at = (at + (ev.key === 'ArrowDown' ? 1 : list.length - 1)) % list.length; mark(); ev.preventDefault(); }
  else if (ev.key === 'Escape' && hits.style.display === 'block') { shut(); ev.stopPropagation(); }
});
hits.addEventListener('pointerdown', ev => ev.preventDefault()); // or the box loses the focus, and the list goes before the click
hits.addEventListener('click', ev => { const li = ev.target.closest('[data-n]'); if (li) pick(+li.dataset.n); });
addEventListener('keydown', ev => { if (ev.key !== 'Escape') return; if ($('help').style.display === 'block' || $('list').style.display === 'block') cover(null); else select(null); });

function start() { pulling?.stop(); gathered = null; layout(); fit(); relight(); if (chosen && seen.has(chosen)) gather(chosen, true); axis(); }
let size = '';
function resized() {
  if (size && touch && document.activeElement === box) return; // only the keyboard coming up
  const b = $('chart').getBoundingClientRect(), s = `${Math.round(b.width)}x${Math.round(b.height)}`, opening = !size;
  if (s === size) return;
  size = s; start();
  if (!opening) return;
  $('wait').remove();
  const e = fromAddress()[2];
  if (e) select(e, true); else if (touch) { $('first').style.display = 'block'; setTimeout(() => $('first').style.display = 'none', 7000); }
}
const watch = new ResizeObserver(resized);
{ const [types, at] = fromAddress(); lens = new Set(types); place = at; } look(); titles();
watch.observe($('chart'));
}
