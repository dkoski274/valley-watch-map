// Valley Watch aircraft relay — a Cloudflare Worker.
// Flight-data services don't let web pages read them directly (CORS),
// so this tiny relay fetches them for the map and adds the header browsers need.
// It only forwards "aircraft near a point" lookups; it is not an open proxy.

const SOURCES = (lat, lon, nm) => [
  `https://api.adsb.lol/v2/point/${lat}/${lon}/${nm}`,
  `https://api.airplanes.live/v2/point/${lat}/${lon}/${nm}`,
  `https://opendata.adsb.fi/api/v3/lat/${lat}/lon/${lon}/dist/${nm}`,
];

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, OPTIONS',
  'Content-Type': 'application/json',
  'Cache-Control': 'public, max-age=5',
};

export default {
  async fetch(request) {
    if (request.method === 'OPTIONS') return new Response(null, { headers: CORS });
    const m = new URL(request.url).pathname.match(/^\/point\/(-?\d{1,3}(?:\.\d+)?)\/(-?\d{1,3}(?:\.\d+)?)\/(\d{1,3})$/);
    if (!m) return new Response(JSON.stringify({ error: 'use /point/LAT/LON/NM' }), { status: 404, headers: CORS });
    const nm = Math.min(250, Number(m[3]));
    for (const url of SOURCES(m[1], m[2], nm)) {
      try {
        const r = await fetch(url, { headers: { 'User-Agent': 'valley-watch-map-relay' }, cf: { cacheTtl: 5 } });
        if (!r.ok) continue;
        const j = await r.json();
        return new Response(JSON.stringify({ ac: j.ac || j.aircraft || [], source: new URL(url).host }), { headers: CORS });
      } catch (e) { /* try the next source */ }
    }
    return new Response(JSON.stringify({ error: 'all sources failed' }), { status: 502, headers: CORS });
  },
};
