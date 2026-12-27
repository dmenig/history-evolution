{
const { events, regions, region_of: regionOf, first, last } = window.HISTORY;
const byId = new Map(events.map(e => [e.id, e]));
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const CLASSES = { war: 'War', uprising: 'Uprising', repression: 'Repression', rule: 'Rule and occupation', treaty: 'Treaty and new state', law: 'Law and reform',
  economy: 'Economy', calamity: 'Famine, disease, disaster', invention: 'Invention', ideas: 'Ideas and movements' };
const icon = c => `<svg class="icon" aria-hidden="true"><use href="#i-${c}"/></svg>`;
const narrow = () => matchMedia('(max-width:760px)').matches;
const touch = matchMedia('(hover:none)').matches;

// ---------- wording ----------
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function day(s) {
  const m = /^(-?\d+)(?:-(\d+))?(?:-(\d+))?$/.exec(s || '');
  if (!m) return '';
  const y = +m[1] < 0 ? `${-m[1]} BCE` : String(+m[1]);
  return [m[3] && +m[3], m[2] && MONTHS[m[2] - 1], y].filter(Boolean).join(' ');
}
const dates = e => !e.end ? `since ${day(e.start)}` : e.end === e.start ? day(e.start) : `${day(e.start)} – ${day(e.end)}`;
const people = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} billion` : n >= 1e6 ? `${+(n / 1e6).toPrecision(2)} million` : n.toLocaleString('en', { maximumSignificantDigits: 2 });
const pct = v => v >= 10 ? `${Math.round(v)}%` : v >= 0.01 ? `${+v.toPrecision(2)}%` : 'under 0.01%';
const feel = i => i >= 60 ? 'loss of home or family' : i >= 35 ? 'livelihood or safety badly hit' : i >= 15 ? 'lasting change in work or rights' : i >= 5 ? 'daily life changed' : 'a light touch';

$('names').innerHTML = [...events].sort((a, b) => b.impact - a.impact).map(e => `<option value="${esc(e.name)}">`).join('');

// ---------- lineage ----------
for (const e of events) e.main = byId.get(e.main); // the strongest cause, which gives the line of descent
const chain = e => { const up = []; for (let o = e.main; o; o = o.main) up.unshift(o); return up; };

// ---------- what is in view ----------
// Everything, or a lens: one type of event (or a few), one place, or both, with smaller events the
// full view has no room for. A place is a region, or one of today's countries by its code.
const slug = r => r.toLowerCase().replace(/[^a-z]+/g, '-');
const places = new Map(regions.filter(r => r !== 'Worldwide').map(r => [slug(r), r]));
const countryName = new Intl.DisplayNames(['en'], { type: 'region' });
for (const c of Object.keys(regionOf)) places.set(c, countryName.of(c));
const touches = (e, at) => regionOf[at] ? [...e.countries?.main ?? [], ...e.countries?.also ?? []].includes(at)
  : e.region === places.get(at) || (e.countries?.main ?? []).some(c => regionOf[c] === places.get(at));
const narrowed = () => lens.size > 0 || !!place;
let place = '', lens = new Set(), visible = [], seen = new Set(), links = [];
function look() {
  visible = events.filter(e => !narrowed() ? !e.extra : (!lens.size || lens.has(e.class)) && (!place || touches(e, place)));
  seen = new Set(visible);
  links = visible.flatMap(t => {
    const found = t.parents.filter(p => seen.has(byId.get(p.id))).map(p => ({ s: byId.get(p.id), t, w: p.weight }));
    // In a lens, a cause may act through events of other types: follow the chain up to the next
    // visible event. Its weight is the product of the weights along the way.
    if (narrowed()) {
      const best = new Map(), climb = (e, w, path) => {
        for (const p of e.parents) {
          const o = byId.get(p.id), v = w * p.weight;
          if (v < 0.25 || o === t || path.includes(o)) continue;
          if (!seen.has(o)) climb(o, v, [...path, o]);
          else if (path.length && v > (best.get(o)?.w ?? 0)) best.set(o, { s: o, t, w: v, via: path });
        }
      };
      climb(t, 1, []);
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
defs.append('marker').attr('id', 'tip').attr('viewBox', '0 0 8 8').attr('refX', 7).attr('refY', 4)
  .attr('markerWidth', 7).attr('markerHeight', 7).attr('markerUnits', 'userSpaceOnUse').attr('orient', 'auto')
  .append('path').attr('d', 'M0,0L8,4L0,8z').attr('fill', '#eceef0');

const LEFT = 215; // room for the region names
let W, H, worldW, worldH, x, bands, k = 1, T = d3.zoomIdentity, fitK = 1;

function timeScale() {
  // Half even, half by crowding, so busy years get room and quiet ones stay readable.
  const years = d3.range(first, last + 2), count = d3.rollup(visible, v => v.length, e => Math.floor(e.t0));
  const w = years.slice(0, -1).map(y => 1 + Math.pow(count.get(y) || 0, 0.8) * 0.9), total = d3.sum(w);
  const stops = [0]; w.forEach(v => stops.push(stops.at(-1) + v / total));
  return d3.scaleLinear().domain(years).range(stops.map(s => LEFT + s * (worldW - LEFT - 50))).clamp(true);
}

function layout() {
  const box = $('chart').getBoundingClientRect();
  W = box.width; H = box.height;
  worldW = Math.max(W, 1250); worldH = Math.max(H - 34, 760);
  x = timeScale();
  const present = regions.filter(r => visible.some(e => e.region === r));
  const area = r => d3.sum(visible.filter(e => e.region === r), e => Math.sqrt(e.impact));
  const share = present.map(r => 0.35 * d3.mean(present, area) + area(r)), sum = d3.sum(share);
  let y = 0;
  bands = present.map((r, i) => { const h = worldH * share[i] / sum, b = { name: r, y0: y, y1: y + h }; y += h; return b; });
  const bandOf = new Map(bands.map(b => [b.name, b]));
  // A handful of events should not fill the page: they share less room.
  const fill = 0.13 * Math.min(1, (visible.length + 4) / 30);
  const scale = Math.sqrt(worldW * worldH * fill / (Math.PI * d3.sum(visible, e => e.impact)));
  for (const e of visible) {
    const b = bandOf.get(e.region);
    e.r = Math.max(narrowed() ? 6 : 4, Math.min(scale * Math.sqrt(e.impact), (b.y1 - b.y0) / 2 - 3));
    e.tx = x(e.t0); e.band = b; e.x = e.tx;
    e.y = (b.y0 + b.y1) / 2 + ((d3.randomLcg(e.t0 + e.id.length)() - 0.5) * (b.y1 - b.y0)) * 0.6;
  }
  const sim = d3.forceSimulation(visible).stop()
    .force('x', d3.forceX(e => e.tx).strength(0.8))
    .force('y', d3.forceY(e => (e.band.y0 + e.band.y1) / 2).strength(0.03))
    .force('hit', d3.forceCollide(e => e.r + 2).iterations(3));
  for (let i = 0; i < 220; i++) {
    sim.tick();
    for (const e of visible) {
      e.y = Math.max(e.band.y0 + e.r + 2, Math.min(e.band.y1 - e.r - 2, e.y));
      // Bubbles may overlap a little, but never drift away from their date.
      const slack = 5 + e.r * 0.3;
      e.x = Math.max(e.tx - slack, Math.min(e.tx + slack, e.x));
    }
  }
}

const curve = l => {
  const a = l.s, b = l.t, dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1;
  const cx = a.x + dx / 2 - dy * 0.12, cy = a.y + dy / 2 + dx * 0.12;
  const u = Math.hypot(cx - a.x, cy - a.y) || 1, v = Math.hypot(b.x - cx, b.y - cy) || 1;
  return `M${a.x + (cx - a.x) / u * a.r},${a.y + (cy - a.y) / u * a.r}Q${cx},${cy} ${b.x - (b.x - cx) / v * (b.r + 2)},${b.y - (b.y - cy) / v * (b.r + 2)}`;
};

function draw() {
  gBand.selectAll('rect').data(bands).join('rect').attr('class', 'band').attr('x', -worldW).attr('width', worldW * 3)
    .attr('y', b => b.y0).attr('height', b => b.y1 - b.y0).attr('fill-opacity', (b, i) => i % 2 ? 0 : 0.028);
  gLink.selectAll('path').data(links).join('path').attr('class', l => 'link' + (l.main ? ' main' : '') + (l.via ? ' via' : '')).attr('d', curve).style('stroke', l => l.main ? l.t.color : 'var(--ink)')
    .attr('stroke-width', l => 0.5 + 2 * l.w);
  gNode.selectAll('g').data([...visible].sort((a, b) => b.r - a.r), e => e.id).join(enter => {
    const g = enter.append('g').attr('class', 'node');
    g.append('circle');
    return g.on('click', (ev, e) => { ev.stopPropagation(); select(e.id); })
      .on('pointerenter', (ev, e) => ev.pointerType === 'mouse' && hover(e, ev))
      .on('pointerleave', () => hover(null));
  }).attr('transform', e => `translate(${e.x},${e.y})`)
    .select('circle').attr('r', e => e.r).style('fill', e => e.color);
}

// ---------- axis and labels ----------
function axis() {
  const left = T.invertX(0), right = T.invertX(W), step = [1, 2, 5, 10].find(s => (W / ((x.invert(right) - x.invert(left)) / s)) > 62) || 20;
  const ticks = d3.range(Math.ceil(first / step) * step, last + 1, step).map(y => [y, T.applyX(x(y))]).filter(t => t[1] > 20 && t[1] < W - 20);
  gGrid.selectAll('line').data(ticks, t => t[0]).join('line').attr('class', 'grid').attr('x1', t => t[1]).attr('x2', t => t[1]).attr('y1', 0).attr('y2', H - 30);
  gAxis.selectAll('rect').data([0]).join('rect').attr('y', H - 30).attr('width', W).attr('height', 30).attr('fill', '#15171a');
  let lastX = -99;
  gAxis.selectAll('text').data(ticks.filter(t => t[1] - lastX > 40 && (lastX = t[1], true)), t => t[0]).join('text').attr('class', 'tick').attr('x', t => t[1]).attr('y', H - 10).text(t => t[0]);
  gNames.selectAll('text').data(bands).join('text').attr('class', 'bandname').attr('x', 12)
    .attr('y', b => Math.max(T.applyY(b.y0) + 18, Math.min(18, T.applyY(b.y1) - 6))).text(b => b.name)
    .attr('display', b => T.applyY(b.y1) < 14 || T.applyY(b.y0) > H - 50 ? 'none' : null)
    .style('paint-order', 'stroke').attr('stroke', '#15171a').attr('stroke-width', 4);
}

let chosen = null, over = null, lit = new Set();
function labels() {
  const size = 13 / k, pad = 5 / k, taken = [];
  const focus = byId.get(over || chosen);
  // Region names sit over the left edge: keep event names clear of them.
  for (const b of bands) { const y0 = T.invertY(Math.max(T.applyY(b.y0) + 18, 18)); taken.push([T.invertX(6), y0 - size, T.invertX(20 + b.name.length * 7.4), y0 + pad]); }
  const order = [...visible].sort((a, b) => (b === focus) - (a === focus) || lit.has(b.id) - lit.has(a.id) || b.r - a.r);
  const solid = focus ? order.filter(e => lit.has(e.id)) : order;
  const show = [], icons = [], leads = [];
  for (const e of visible) e.named = false;
  for (const e of order) {
    if (focus && !lit.has(e.id)) break;
    if (!focus && e.r * k < 6) continue;
    const lines = wrap(e.name, e.r * 1.62 / (size * 0.54)), h = size * 1.12;
    if (lines && lines.length * h < e.r * 1.5) {
      const mark = lines.length * h + size * 1.5 < e.r * 1.55 ? size * 1.45 : 0; // room for the icon above the name?
      if (mark) icons.push({ e, s: mark, x: e.x, y: e.y - lines.length * h / 2 - size * 0.1 });
      lines.forEach((text, i) => show.push({ e, text, key: e.id + i, cx: e.x, cy: e.y + mark / 2 + size * 0.35 + (i - (lines.length - 1) / 2) * h, inside: true }));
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
    const clear = ([cx, cy]) => {
      const box = [cx - w / 2, cy - size * 0.85, cx + w / 2, cy + size * 0.2];
      if (T.applyY(box[3]) > H - 32 || T.applyY(box[1]) < 2 || T.applyX(box[0]) < 2 || T.applyX(box[2]) > W - 2) return false;
      if (taken.some(t => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1])) return false;
      return !solid.some(o => o !== e && Math.hypot(o.x - Math.max(box[0], Math.min(o.x, box[2])), o.y - Math.max(box[1], Math.min(o.y, box[3]))) < o.r);
    };
    const free = spots.find(clear);
    if (!free && e !== focus) continue; // its name shows once there is room, by zooming or hovering
    const [cx, cy] = free || spots[0];
    taken.push([cx - w / 2 - pad, cy - size, cx + w / 2 + pad, cy + pad]);
    show.push({ e, text: e.name, key: e.id, cx, cy });
    if (focus) {
      // From the edge of the bubble to the nearest point of the name.
      const tx = Math.max(cx - w / 2, Math.min(e.x, cx + w / 2)), ty = cy < e.y ? cy + size * 0.2 : Math.max(e.y, cy - size * 0.85), gap = Math.hypot(tx - e.x, ty - e.y);
      if (gap > e.r + size) leads.push({ e, x1: e.x + (tx - e.x) / gap * e.r, y1: e.y + (ty - e.y) / gap * e.r, x2: tx, y2: ty });
    }
  }
  gLead.selectAll('line').data(leads, d => d.e.id).join('line').attr('class', 'lead').attr('x1', d => d.x1).attr('y1', d => d.y1).attr('x2', d => d.x2).attr('y2', d => d.y2);
  gLabel.selectAll('text').data(show, d => d.key).join('text').attr('class', d => 'label' + (d.inside ? ' in' : '') + (lit.has(d.e.id) ? ' lit' : ''))
    .attr('x', d => d.cx).attr('y', d => d.cy).attr('font-size', size).attr('stroke-width', 3.5 / k).text(d => d.text);
  for (const e of visible) if (!e.named && e.r * k >= 6.5) icons.push({ e, s: Math.min(e.r * 1.25, 24 / k), x: e.x, y: e.y });
  gIcon.selectAll('use').data(icons, d => d.e.id).join('use').attr('href', d => '#i-' + d.e.class)
    .attr('class', d => 'glyph' + (lit.has(d.e.id) ? ' lit' : ''))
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
  const focus = byId.get(over || chosen);
  const own = l => l.s === focus || l.t === focus;
  lit = new Set(focus ? [focus.id, ...[...focus.parents, ...focus.children].map(l => l.id), ...links.filter(own).flatMap(l => [l.s.id, l.t.id])] : []);
  view.classed('busy', !!focus);
  gNode.selectAll('g').classed('lit', e => lit.has(e.id)).classed('on', e => focus === e);
  gLink.selectAll('path').classed('lit', l => focus && own(l)).attr('marker-end', l => focus && own(l) ? 'url(#tip)' : null);
  labels();
}

// The card sits in the far top corner, so it does not cover the related events near the pointer.
function placeCard(ev) {
  const c = $('card'), b = c.parentElement.getBoundingClientRect(), right = ev.clientX - b.left < b.width * 0.55;
  const free = chosen && !narrow() ? b.width - 390 : b.width;
  c.style.left = (right ? free - c.offsetWidth - 12 : 12) + 'px';
}
const states = list => esc(list.slice(0, 9).join(', ')) + (list.length > 9 ? ` and ${list.length - 9} more` : '');
const few = list => list.slice(0, 4).map(l => esc(byId.get(l.id)?.name ?? l.name)).join(', ') + (list.length > 4 ? ` and ${list.length - 4} more` : '');
function hover(e, ev) {
  over = e && e.id; relight();
  const c = $('card');
  c.style.display = e ? 'block' : 'none';
  if (!e) return;
  const causes = [...e.parents, ...e.before], effects = [...e.children, ...e.after];
  c.innerHTML = `<h2>${esc(e.name)}</h2><div class="meta">${dates(e)} · ${people(e.people)} people affected</div>${esc(e.description)}
    <dl>${causes.length ? `<dt>Causes</dt><dd>${few(causes)}</dd>` : ''}${effects.length ? `<dt>Led to</dt><dd>${few(effects)}</dd>` : ''}</dl><div class="map"></div>`;
  placeCard(ev);
  borders(e, () => { if (over === e.id) { drawMap(c.querySelector('.map'), e, 290, false); } });
}

// ---------- map ----------
const loading = {};
const load = name => loading[name] ??= new Promise(ok => { const s = document.createElement('script'); s.src = `borders/${name}.js`; s.onload = s.onerror = ok; document.head.append(s); });
function borders(e, done) { if (e.map) Promise.all([load('land'), load(e.map.year)]).then(() => BORDERS[e.map.year] && BORDERS.land && done()); }
function drawMap(el, e, w, close) {
  const all = BORDERS[e.map.year], h = Math.round(w * (close ? 0.66 : 0.5)), touched = [...e.map.main, ...e.map.also].filter(s => all[s]);
  const world = d3.geoNaturalEarth1().fitExtent([[2, 2], [w - 2, h - 2]], BORDERS.land);
  let proj = world;
  if (close) {
    const near = e.map.main.filter(s => all[s]);
    const shape = { type: 'GeometryCollection', geometries: (near.length ? near : touched).map(s => all[s]) };
    proj = d3.geoNaturalEarth1().fitExtent([[18, 18], [w - 18, h - 18]], shape);
    if (proj.scale() < world.scale() * 1.5) return drawMap(el, e, w, false);
    const most = world.scale() * 7;
    if (proj.scale() > most) { const c = d3.geoCentroid(shape); proj.scale(most).translate([0, 0]); const [a, b] = proj(c); proj.translate([w / 2 - a, h / 2 - b]); }
    proj.clipExtent([[-5, -5], [w + 5, h + 5]]);
  }
  const path = d3.geoPath(proj), fill = e.color;
  const one = (s, a) => `<path d="${path(all[s]) || ''}" fill="${fill}" fill-opacity="${a}" stroke="#15171a" stroke-width=".7"><title>${esc(s)}</title></path>`;
  el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Map of ${e.map.year}: ${esc(touched.join(', '))}"><path d="${path(BORDERS.land)}" fill="#3a3f46"/>` +
    (close ? Object.keys(all).filter(s => !touched.includes(s)).map(s => `<path d="${path(all[s]) || ''}" fill="#3a3f46" stroke="#15171a" stroke-width=".7"><title>${esc(s)}</title></path>`).join('') : '') +
    e.map.also.filter(s => all[s]).map(s => one(s, 0.5)).join('') + e.map.main.filter(s => all[s]).map(s => one(s, 1)).join('') + '</svg>';
}

// ---------- panel ----------
const odds = w => { const p = Math.round(100 * (1 - w)); return p < 1 ? 'under 1%' : p + '%'; };
const rel = without => l => {
  const e = byId.get(l.id);
  const inner = `${e ? icon(e.class) : ''}<b>${esc(e ? e.name : l.name)}</b> <small>${e ? Math.floor(e.t0) : l.year}${l.weight ? ` · ${odds(l.weight)} likely without ${without}` : ''}</small>${l.why ? `<em>${esc(l.why)}</em>` : ''}`;
  return e ? `<button class="rel" data-id="${esc(l.id)}">${inner}</button>` : `<div class="rel">${inner}</div>`;
};
const found = (what, f) => f ? `<p class="meta">${what}: ${esc(f.text)}${/^https?:\/\//.test(f.url) ? ` <a href="${esc(f.url)}" rel="noopener nofollow">Source</a>` : ''}</p>` : '';
const section = (title, list, without) => list.length ? `<h3>${title}</h3>${list.map(rel(without)).join('')}` : '';
function select(id) {
  chosen = id; over = null; $('card').style.display = 'none';
  const p = $('panel'), e = byId.get(id);
  p.style.display = e ? 'block' : 'none';
  if (e) {
    p.innerHTML = `<button class="x" aria-label="Close">×</button><h2 style="padding-right:36px">${esc(e.name)}</h2>
      <div class="meta">${icon(e.class)} ${dates(e)} · ${esc(e.kind)} · ${esc(e.region)}</div><p>${esc(e.description)}</p>
      ${seen.has(e) ? '' : `<p class="away">${narrowed() ? 'Not in this view.' : 'Too small for this view.'} <button data-lens="${e.extra ? e.class : ''}">See it in ${e.extra ? CLASSES[e.class].toLowerCase() : 'all events'}</button></p>`}
      ${e.main ? `<p class="chain">Traced back: ${chain(e).map(o => `<button data-id="${esc(o.id)}" style="color:${o.color}">${esc(o.name)}</button>`).join(' → ')} → ${esc(e.name)}</p>` : ''}
      <div class="facts"><div><b>${pct(e.impact)}</b><span>of humanity, people × intensity</span></div>
      <div><b>${people(e.people)}</b><span>directly affected</span></div>
      <div><b>${Math.round(e.intensity)}/100</b><span>${feel(e.intensity)}</span></div></div>
      ${found('Figures found', e.source)}
      ${e.small ? '<p class="meta">Small by itself. It is here for what it set off.</p>' : ''}
      ${e.map ? `<div class="maphead"><h3 style="margin:0">Where, with the borders of ${e.map.year}</h3><button id="mapzoom">World</button></div><div class="map"></div>
      <p class="meta">Hit hardest: ${states(e.map.main) || 'not singled out'}.${e.map.also.length ? ` Also affected: ${states(e.map.also)}.` : ''}</p>` : ''}
      ${section('What caused it', e.parents, 'that')}${section(`Causes before ${first}`, e.before, 'that')}
      ${found('What historians say', e.causes)}
      ${section('What it led to', e.children, 'this')}${section(`Consequences after ${last}`, e.after, 'this')}
      ${e.part_of ? section('Part of', [{ id: e.part_of }]) : ''}${section('Smaller events inside it', e.parts)}
      <p style="margin-top:20px"><a href="https://en.wikipedia.org/wiki/${encodeURIComponent(e.id.replace(/ /g, '_'))}">Read about it on Wikipedia</a></p>`;
    p.scrollTop = 0;
    let close = true;
    const show = () => borders(e, () => chosen === id && drawMap(p.querySelector('.map'), e, 350, close));
    show();
    if (e.map) $('mapzoom').onclick = ev => { close = !close; ev.target.textContent = close ? 'World' : 'Closer'; show(); };
  }
  relight();
  if (e) center(e);
}
function center(e) {
  // Bring the event and its relatives into the part of the chart the panel leaves free.
  const set = [...lit].map(i => byId.get(i)).filter(n => seen.has(n)), pw = narrow() ? 0 : 390, ph = narrow() ? H * 0.58 : 0;
  if (!set.length) return;
  const x0 = d3.min(set, n => n.x - n.r), x1 = d3.max(set, n => n.x + n.r), y0 = d3.min(set, n => n.y - n.r), y1 = d3.max(set, n => n.y + n.r);
  const aw = W - pw, ah = H - 30 - ph, z = Math.max(fitK * 0.8, Math.min(2.6, (aw - 150) / (x1 - x0 + 1), (ah - 70) / (y1 - y0 + 1)));
  svg.transition().duration(matchMedia('(prefers-reduced-motion:reduce)').matches ? 0 : 450)
    .call(zoom.transform, d3.zoomIdentity.translate(aw / 2 - z * (x0 + x1) / 2, ah / 2 - z * (y0 + y1) / 2).scale(z));
}
$('panel').addEventListener('click', ev => {
  if (ev.target.closest('.x')) return select(null);
  const b = ev.target.closest('[data-id]'); if (b) return select(b.dataset.id);
  const to = ev.target.closest('[data-lens]'); if (to) { const id = chosen; setLens(to.dataset.lens ? [to.dataset.lens] : [], ''); select(id); }
});

// ---------- controls ----------
let frame;
const zoom = d3.zoom().scaleExtent([0.3, 14]).on('zoom', ev => {
  T = ev.transform; k = T.k; view.attr('transform', T);
  cancelAnimationFrame(frame); frame = requestAnimationFrame(() => { axis(); labels(); });
});
svg.call(zoom).on('dblclick.zoom', null).on('click', () => select(null));
function fit() {
  fitK = Math.min(W / worldW, (H - 32) / worldH);
  const z = narrow() ? (H - 32) / worldH : fitK;
  svg.call(zoom.transform, d3.zoomIdentity.translate(narrow() ? 0 : (W - worldW * z) / 2, 0).scale(z));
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
  const counted = [...places].map(([key, name]) => ({ key, name, n: pool.filter(e => touches(e, key)).length })).filter(p => p.n || p.key === place);
  const group = (label, list) => `<optgroup label="${label}">${list.map(p => `<option value="${p.key}">${esc(p.name)} (${p.n})</option>`).join('')}</optgroup>`;
  $('place').innerHTML = '<option value="">Whole world</option>' + group('Regions', counted.filter(p => !regionOf[p.key]))
    + group("Today's countries", counted.filter(p => regionOf[p.key]).sort((a, b) => a.name.localeCompare(b.name)));
  $('place').value = place;
}
$('place').addEventListener('change', ev => setLens([...lens], ev.target.value));
// The address keeps the view (#law, #war+treaty, #law@IN, #@europe), so it can be shared and the
// back button works.
function fromAddress() {
  const [types, at] = decodeURIComponent(location.hash.slice(1)).split('@');
  return [types.split('+').filter(c => CLASSES[c]), places.has(at) ? at : ''];
}
const address = (classes, at) => [...classes].join('+') + (at ? '@' + at : '');
function setLens(classes, at, moved) {
  lens = new Set(classes); place = at;
  const hash = address(lens, place);
  if (!moved && hash !== address(...fromAddress())) history.pushState(null, '', hash ? '#' + hash : location.pathname + location.search);
  chosen = over = null; $('panel').style.display = $('card').style.display = 'none';
  look(); titles(); start();
}
addEventListener('popstate', () => setLens(...fromAddress(), true));
function titles() {
  for (const b of $('classes').children) b.setAttribute('aria-pressed', b.dataset.class ? lens.has(b.dataset.class) : !lens.size);
  const on = $('classes').querySelector('[aria-pressed=true]');
  if (on) $('classes').scrollLeft = on.offsetLeft - 60;
  const names = [...lens].map((c, i) => i ? CLASSES[c].toLowerCase() : CLASSES[c]).join(' + ');
  listPlaces();
  $('place').classList.toggle('set', !!place);
  $('title').textContent = `${[names, places.get(place)].filter(Boolean).join(', ') || 'What changed the most lives'}, ${first}–${last}`;
  $('hint').textContent = `${visible.length} event${visible.length === 1 ? '' : 's'}. ${!visible.length ? 'Nothing big enough here yet. Try fewer filters.' : narrowed() ? 'Sizes compare them with each other. Dashed lines go through events of other types.' : `${touch ? 'Tap' : 'Hover or click'} one for its causes and consequences.`}`;
  $('list').innerHTML = `<table><thead><tr><th>Event</th><th>Type</th><th>Began</th><th>Region</th><th>Share of humanity</th><th>People affected</th></tr></thead><tbody>${[...visible].sort((a, b) => b.impact - a.impact)
    .map(e => `<tr><td><button data-id="${esc(e.id)}"><i class="dot" style="background:${e.color}"></i>${esc(e.name)}</button></td><td>${CLASSES[e.class]}</td><td>${Math.floor(e.t0)}</td><td>${esc(e.region)}</td><td>${pct(e.impact)}</td><td>${people(e.people)}</td></tr>`).join('')}</tbody></table>`;
}
function toggle(button, box) { $(button).onclick = () => { const on = $(box).style.display !== 'block'; $(box).style.display = on ? 'block' : 'none'; $(button).setAttribute('aria-pressed', on); }; }
toggle('helpbtn', 'help'); toggle('listbtn', 'list');
$('list').addEventListener('click', ev => { const b = ev.target.closest('[data-id]'); if (b) { $('listbtn').click(); select(b.dataset.id); } });
$('search').addEventListener('change', ev => {
  const q = ev.target.value.trim().toLowerCase(); if (!q) return;
  const hit = events.find(e => e.name.toLowerCase() === q) || [...events].sort((a, b) => b.impact - a.impact).find(e => (e.name + ' ' + e.id).toLowerCase().includes(q));
  if (hit) { select(hit.id); ev.target.value = ''; } else ev.target.select();
});
addEventListener('keydown', ev => { if (ev.key === 'Escape') select(null); });

function start() { layout(); draw(); relight(); fit(); axis(); }
let size = '';
const watch = new ResizeObserver(() => { const b = $('chart').getBoundingClientRect(), s = `${Math.round(b.width)}x${Math.round(b.height)}`; if (s !== size) { size = s; start(); } });
{ const [types, at] = fromAddress(); lens = new Set(types); place = at; } look(); titles();
watch.observe($('chart'));
}
