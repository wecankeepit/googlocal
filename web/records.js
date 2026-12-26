/**
 * Answers the timeline's two requests from records.json, the way googlocal/timeline_server.py answers them from the database.
 * It runs before the timeline's own script, which stays as it is.
 */
const GAP = 0xffffffff, DAY = 86_400_000, MOST = 200;
const real = window.fetch.bind(window);
const held = real('records.json').then((r) => { if (!r.ok) throw new Error(`status ${r.status}`); return r.json(); });

/** Every time, in the format that `encode` in googlocal/timeline.py describes. */
function times({ zone, streams, records }) {
  const bodies = [], head = streams.map((stream, k) => {
    const ts = records.filter((r) => r[0] === k).map((r) => r[1]), gaps = [];
    let before = ts[0];
    for (const t of ts) {
      let gap = t - before;
      for (; gap >= GAP; gap -= GAP) gaps.push(GAP);
      gaps.push(gap);
      before = t;
    }
    bodies.push(...gaps);
    return { ...stream, count: ts.length, first: ts[0], words: gaps.length };
  });
  let meta = JSON.stringify({ built: new Date().toISOString(), zone, streams: head });
  meta = new TextEncoder().encode(meta.padEnd(meta.length + 3));
  meta = meta.subarray(0, meta.length - (meta.length % 4));
  const out = new Uint8Array(4 + meta.length + 4 * bodies.length);
  new DataView(out.buffer).setUint32(0, meta.length, true);
  out.set(meta, 4);
  new Uint32Array(out.buffer, 4 + meta.length).set(bodies);
  return out;
}

/** The records in a span of time, as `records` in googlocal/timeline.py finds them. */
function within({ streams, records }, query) {
  const from = Number(query.get('from')), to = Number(query.get('to')), ids = new Set(query.get('kinds').split(','));
  return records.filter(([k, t]) => ids.has(streams[k].id) && t < to && t >= from - (streams[k].allDay ? DAY - 1 : 0))
    .sort((a, b) => a[1] - b[1]).slice(0, MOST)
    .map(([k, t, title, text, link]) => ({ t, one: streams[k].one, allDay: streams[k].allDay, title, text, link: link ?? null }));
}

window.fetch = async (what, how) => {
  const url = new URL(what instanceof Request ? what.url : what, location.href);
  if (url.origin !== location.origin || !url.pathname.startsWith('/timeline/')) return real(what, how);
  const all = await held;
  return url.pathname === '/timeline/data' ? new Response(times(all)) : Response.json(within(all, url.searchParams));
};
