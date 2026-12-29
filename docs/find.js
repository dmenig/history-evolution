// Finds events from what people type: digits or words for numbers, other names, a year, small typos.
window.finder = events => {
  const NUMBERS = { one: 1, first: 1, two: 2, second: 2, three: 3, third: 3, four: 4, fourth: 4, five: 5, fifth: 5, six: 6, sixth: 6, seven: 7, seventh: 7, eight: 8, eighth: 8, nine: 9, ninth: 9,
    ten: 10, tenth: 10, eleven: 11, twelve: 12, twelfth: 12, twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90, hundred: 100, thousand: 1000,
    i: 1, ii: 2, iii: 3, iv: 4, vi: 6, vii: 7, viii: 8, ix: 9 };
  const SHORT = { ww1: 'world war 1', wwi: 'world war 1', ww2: 'world war 2', wwii: 'world war 2', usa: 'us', ussr: 'soviet union', prc: 'china', uk: 'britain' };
  const SKIP = new Set(['the', 'of', 'in', 'a', 'an', 'and', 'to', 'on', 'for', 'by', 'la', 'le']);
  const plain = s => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f'’ʼ‘`]/g, '')
    .replace(/\b(united states( of america)?|u\.s\.(a\.)?)/g, 'us').replace(/\b9\s*\/\s*11\b/g, 'september 11').replace(/(\d),(?=\d{3})/g, '$1').replace(/\b(one|a) (?=hundred|thousand)/g, '');
  const word = w => String(NUMBERS[w] ?? (/^\d+(st|nd|rd|th)$/.test(w) ? parseInt(w) : w.length > 3 && /[^s]s$/.test(w) ? w.slice(0, -1) : w));
  const words = s => plain(s).split(/[^\p{L}\p{N}]+/u).filter(Boolean).flatMap(w => (SHORT[w] ?? w).split(' ')).map(word);
  const useful = list => { const kept = list.filter(w => !SKIP.has(w)); return kept.length ? kept : list; };

  const book = events.map(e => ({
    e, year: String(Math.abs(Math.floor(e.t0))),
    names: [...new Set([e.name, e.id, ...(e.also ?? [])])].map((name, i) => ({ name, other: i > 0 && name !== e.id, words: useful(words(name)) })),
  }));

  // Letters to change, add, drop or swap to turn a into the beginning of b; more than `most` is all the same.
  const typos = (a, b, most) => {
    let before = null, row = Array.from({ length: b.length + 1 }, (_, j) => j);
    for (let i = 1; i <= a.length; i++) {
      const next = [i];
      for (let j = 1; j <= b.length; j++) {
        next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] !== b[j - 1]));
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) next[j] = Math.min(next[j], before[j - 2] + 1);
      }
      if (Math.min(...next) > most) return most + 1;
      before = row; row = next;
    }
    return Math.min(...row.slice(Math.max(0, a.length - most)));
  };
  const near = (q, w) => {
    if (q === w) return 1;
    if (/^\d+$/.test(q)) return q.length > 1 && w.startsWith(q) ? 0.6 : 0;
    if (w.startsWith(q)) return 0.7 + 0.2 * q.length / w.length;
    if (q.length > 2 && w.includes(q)) return 0.55;
    if (q.length < 3 || w.length < 3 || /^\d/.test(w)) return 0;
    const most = q.length > 7 ? 3 : q.length > 4 ? 2 : 1, n = typos(q, w, most);
    return n > most ? 0 : (0.75 - 0.35 * n / most) * (q[0] === w[0] ? 1 : 0.85);
  };
  // Each word of the names is compared once with each word typed, however many names it is in.
  const known = [...new Set(book.flatMap(b => b.names.flatMap(n => n.words)))], place = new Map(known.map((w, i) => [w, i])), compared = new Map();
  const compare = q => { if (!compared.has(q)) compared.set(q, Float32Array.from(known, w => near(q, w))); return compared.get(q); };
  // Pairs of letters in common, for words run together or cut in two.
  const pairs = s => { const t = s.replace(/\s/g, ''), out = new Set(); for (let i = 1; i < t.length; i++) out.add(t.slice(i - 1, i + 1)); return out; };
  for (const b of book) for (const n of b.names) { n.at = n.words.map(w => place.get(w)); n.pairs = pairs(n.words.join('')); }

  return (text, most = 8) => {
    const asked = [...new Set(useful(words(text)))];
    if (!asked.length) return [];
    const likeness = asked.map(compare), all = pairs(asked.join('')), found = [];
    for (const { e, year, names } of book) {
      let best = 0, by = null;
      for (const n of names) {
        let sum = 0, gone = 0;
        likeness.forEach((like, i) => {
          let top = asked[i] === year ? 0.6 : 0;
          for (const w of n.at) if (like[w] > top) top = like[w];
          if (!top) gone++;
          sum += top;
        });
        let score = 0;
        // Up to half of the words may be missing, at a price.
        if (gone <= asked.length / 2) score = sum / asked.length - 0.25 * gone / asked.length + (asked.length > 1 ? 0.35 : 0.15) * Math.min(1, (asked.length - gone) / n.words.length);
        if (all.size > 3) {
          let same = 0; for (const t of all) if (n.pairs.has(t)) same++;
          score = Math.max(score, 1.15 * 2 * same / (all.size + n.pairs.size));
        }
        if (n.other) score -= 0.05;
        if (score > best) { best = score; by = n; }
      }
      if (best >= 0.5) found.push({ e, by: by.other ? by.name : null, score: best + 0.09 * Math.log10(1 + 1000 * e.impact) });
    }
    found.sort((a, b) => b.score - a.score);
    // Far weaker finds than the best one are noise.
    return found.filter(f => f.score > found[0].score - 0.6).slice(0, most);
  };
};
