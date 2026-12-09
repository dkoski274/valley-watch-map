// Valley Watch relay, a Cloudflare Worker.
// Some public data sources don't let web pages read them directly (CORS),
// so this relay fetches them for the map and adds the header browsers need.
// It only answers two fixed kinds of lookup; it is not an open proxy, and it stores nothing.
//
//   /point/LAT/LON/NM               aircraft near a point (adsb.lol, airplanes.live, adsb.fi)
//   /sor?adr=ADDRESS&cty=CITY&rad=1|3|5   Idaho State Police sex offender registry map search,
//                                     returned as JSON (location, offense, link to official record)
//   /gp/GROUP                       CelesTrak satellite orbit data (TLE) for one of a fixed list of groups,
//                                     cached 2 hours as CelesTrak asks; only used if the map can't reach CelesTrak itself
//   /classfd                        Mike McCants' hobbyist-estimated orbits for classified satellites (classfd.zip),
//                                     unzipped and returned as plain TLE text, cached 3 hours
//   /launches                       Launch Library 2 upcoming launches (JSON), cached 30 minutes; only used if the
//                                     map can't reach Launch Library directly
//   /swpc/FILE                      NOAA SWPC aurora forecast or Kp index JSON (two allowed files), cached 5 minutes
//   /reentries                      predicted reentries in the next 7 days (sat.trackr.live), cached 1 hour
//   /epic                           NASA EPIC latest whole-Earth photo list, cached 1 hour
//   /apod                           NASA Astronomy Picture of the Day (uses the NASA_KEY secret if set, else DEMO_KEY), cached 1 hour
//   /nasaimg?q=TEXT                 NASA Image Library search, images only, cached 6 hours
//   /marsraw/m20 or /marsraw/msl    newest raw photos from Perseverance or Curiosity, cached 1 hour

const SOURCES = (lat, lon, nm) => [
  `https://api.adsb.lol/v2/point/${lat}/${lon}/${nm}`,
  `https://api.airplanes.live/v2/point/${lat}/${lon}/${nm}`,
  `https://opendata.adsb.fi/api/v3/lat/${lat}/lon/${lon}/dist/${nm}`,
];

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, OPTIONS',
  'Content-Type': 'application/json',
};
const json = (obj, status = 200, maxAge = 5) => new Response(JSON.stringify(obj), { status, headers: { ...CORS, 'Cache-Control': `public, max-age=${maxAge}` } });

async function aircraft(m) {
  const nm = Math.min(250, Number(m[3]));
  for (const url of SOURCES(m[1], m[2], nm)) {
    try {
      const r = await fetch(url, { headers: { 'User-Agent': 'valley-watch-map-relay' }, cf: { cacheTtl: 5 } });
      if (!r.ok) continue;
      const j = await r.json();
      return json({ ac: j.ac || j.aircraft || [], source: new URL(url).host });
    } catch (e) { /* try the next source */ }
  }
  return json({ error: 'all sources failed' }, 502);
}

// Parse the ISP map search result page. The page lists addresses with several registrants as
// html[k] blocks of registrants[i] entries, and single-registrant addresses as contentStringArray[k].
// Returns one entry per location with its registrants (deduplicated by registry id).
// Names and street addresses are not passed on: the map links to the official record instead.
function parseSor(html) {
  const byPlace = {};
  const add = (lat, lng, stmt) => {
    const idm = stmt.match(/SOR\?id=["'\s+]*(\d+)/);
    if (!idm || !isFinite(lat) || !isFinite(lng)) return;
    const text = stmt.replace(/"\s*\+\s*"/g, '').replace(/"\s*\+\s*[^+"]*\+\s*"/g, '').replace(/^[^"]*"/, '')
      .replace(/<img[^>]*>/gi, '').replace(/<a[\s\S]*$/i, '');
    const parts = text.split(/<br\s*\/?>/i).map(x => x.replace(/<[^>]+>/g, '').replace(/\\"/g, '"').trim()).filter(Boolean);
    const field = re => { const l = parts.find(x => re.test(x)); return l ? l.split(':').slice(1).join(':').trim() : ''; };
    const key = lat.toFixed(5) + ',' + lng.toFixed(5);
    const place = (byPlace[key] ||= { lat, lng, people: {} });
    const p = (place.people[idm[1]] ||= { id: idm[1], offenses: [] });
    const off = field(/OFFENSE LITERAL/i), code = field(/OFFENSE CODE/i);
    const label = [off, code && `(${code})`].filter(Boolean).join(' ');
    if (label && !p.offenses.includes(label)) p.offenses.push(label);
  };
  // addresses with several registrants
  const locs = {};
  for (const m of html.matchAll(/content:\s*html\[(\d+)\][\s\S]*?LatLng\(\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)\s*,\s*true\s*\)/g)) {
    locs[m[1]] = { lat: +m[2], lng: +m[3] };
  }
  const toks = [...html.matchAll(/html\[(\d+)\]\s*\+?=|registrants\[(\d+)\]\s*=/g)];
  let cur = null;
  for (let t = 0; t < toks.length; t++) {
    const m = toks[t];
    if (m[1] !== undefined) { cur = m[1]; continue; }
    if (cur === null || !locs[cur]) continue;
    const end = t + 1 < toks.length ? toks[t + 1].index : m.index + 3000;
    add(locs[cur].lat, locs[cur].lng, html.slice(m.index, Math.min(end, m.index + 3000)));
  }
  // addresses with one registrant
  for (const m of html.matchAll(/contentStringArray\[(\d+)\]\s*=([\s\S]*?)infowindows\[\1\][\s\S]*?LatLng\(\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)/g)) {
    add(+m[3], +m[4], m[2]);
  }
  return Object.values(byPlace)
    .map(l => ({ lat: l.lat, lng: l.lng, people: Object.values(l.people) }))
    .filter(l => l.people.length);
}

async function sor(url) {
  const adr = (url.searchParams.get('adr') || '').toUpperCase().replace(/[^A-Z0-9 #.\-]/g, '').slice(0, 50).trim();
  const cty = (url.searchParams.get('cty') || '').toUpperCase().replace(/[^A-Z .'\-]/g, '').slice(0, 40).trim();
  const rad = ['1', '3', '5'].includes(url.searchParams.get('rad')) ? url.searchParams.get('rad') : '3';
  if (!adr || !cty) return json({ error: 'need adr and cty' }, 400);
  const body = new URLSearchParams({ adr, cty, sta: 'IDAHO', rad, sz: '1200' });
  const r = await fetch('https://apps.isp.idaho.gov/sor_id/jsp/map_search_result.jsp', {
    method: 'POST', body, headers: { 'User-Agent': 'valley-watch-map-relay', 'Content-Type': 'application/x-www-form-urlencoded' },
  });
  if (!r.ok) return json({ error: 'registry returned ' + r.status }, 502);
  const html = await r.text();
  const center = html.match(/center:\s*new google\.maps\.LatLng\(\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)\s*\)/);
  return json({
    source: 'Idaho State Police Sex Offender Registry',
    searched: { adr, cty, rad: +rad, center: center ? [+center[1], +center[2]] : null },
    locations: parseSor(html),
  }, 200, 600);
}

const GP_GROUPS = ['stations', 'weather', 'resource', 'science', 'gps-ops', 'starlink', 'active'];
async function gp(group) {
  const r = await fetch(`https://celestrak.org/NORAD/elements/gp.php?GROUP=${group}&FORMAT=tle`, {
    headers: { 'User-Agent': 'valley-watch-map-relay' }, cf: { cacheTtl: 7200, cacheEverything: true },
  });
  if (!r.ok) return json({ error: 'CelesTrak returned ' + r.status }, 502);
  return new Response(await r.text(), { headers: { ...CORS, 'Content-Type': 'text/plain', 'Cache-Control': 'public, max-age=7200' } });
}

// classfd.zip holds one deflated file. Read the zip's central directory, then inflate the .tle entry.
async function unzipFirst(buf, want = /\.tle$/i) {
  const v = new DataView(buf);
  let eocd = -1;
  for (let i = buf.byteLength - 22; i >= Math.max(0, buf.byteLength - 66000); i--) if (v.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
  if (eocd < 0) throw new Error('not a zip');
  let p = v.getUint32(eocd + 16, true);
  const n = v.getUint16(eocd + 10, true);
  for (let k = 0; k < n; k++) {
    if (v.getUint32(p, true) !== 0x02014b50) break;
    const method = v.getUint16(p + 10, true), size = v.getUint32(p + 20, true);
    const nl = v.getUint16(p + 28, true), el = v.getUint16(p + 30, true), cl = v.getUint16(p + 32, true), off = v.getUint32(p + 42, true);
    const name = new TextDecoder().decode(new Uint8Array(buf, p + 46, nl));
    p += 46 + nl + el + cl;
    if (!want.test(name)) continue;
    const start = off + 30 + v.getUint16(off + 26, true) + v.getUint16(off + 28, true);
    const data = new Uint8Array(buf, start, size);
    if (method === 0) return new TextDecoder().decode(data);
    if (method !== 8) throw new Error('unsupported zip compression');
    const out = new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
    return await new Response(out).text();
  }
  throw new Error('no .tle file in zip');
}
async function classfd() {
  const r = await fetch('https://mmccants.org/tles/classfd.zip', { headers: { 'User-Agent': 'valley-watch-map-relay' }, cf: { cacheTtl: 10800, cacheEverything: true } });
  if (!r.ok) return json({ error: 'mmccants.org returned ' + r.status }, 502);
  const text = await unzipFirst(await r.arrayBuffer());
  return new Response(text, { headers: { ...CORS, 'Content-Type': 'text/plain', 'Cache-Control': 'public, max-age=10800' } });
}

export default {
  async fetch(request, env) {
    if (request.method === 'OPTIONS') return new Response(null, { headers: CORS });
    const url = new URL(request.url);
    const m = url.pathname.match(/^\/point\/(-?\d{1,3}(?:\.\d+)?)\/(-?\d{1,3}(?:\.\d+)?)\/(\d{1,3})$/);
    if (m) return aircraft(m);
    if (url.pathname === '/sor') {
      try { return await sor(url); } catch (e) { return json({ error: 'registry lookup failed' }, 502); }
    }
    const g = url.pathname.match(/^\/gp\/([a-z-]+)$/);
    if (g && GP_GROUPS.includes(g[1])) {
      try { return await gp(g[1]); } catch (e) { return json({ error: 'orbit data lookup failed' }, 502); }
    }
    if (url.pathname === '/classfd') {
      try { return await classfd(); } catch (e) { return json({ error: 'classified orbit lookup failed: ' + e.message }, 502); }
    }
    if (url.pathname === '/launches') {
      try {
        const r = await fetch('https://ll.thespacedevs.com/2.3.0/launches/upcoming/?limit=40&mode=normal&ordering=net', { headers: { 'User-Agent': 'valley-watch-map-relay' }, cf: { cacheTtl: 1800, cacheEverything: true } });
        if (!r.ok) return json({ error: 'Launch Library returned ' + r.status }, 502);
        return new Response(await r.text(), { headers: { ...CORS, 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=1800' } });
      } catch (e) { return json({ error: 'launch schedule lookup failed' }, 502); }
    }
    const sw = url.pathname.match(/^\/swpc\/(ovation_aurora_latest|planetary_k_index_1m)\.json$/);
    if (sw || url.pathname === '/reentries') {
      const src = sw ? `https://services.swpc.noaa.gov/json/${sw[1]}.json` : 'https://sat.trackr.live/api/v1/reentries/upcoming?within_hours=168';
      const ttl = sw ? 300 : 3600;
      try {
        const r = await fetch(src, { headers: { 'User-Agent': 'valley-watch-map-relay' }, cf: { cacheTtl: ttl, cacheEverything: true } });
        if (!r.ok) return json({ error: 'source returned ' + r.status }, 502);
        return new Response(await r.text(), { headers: { ...CORS, 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=' + ttl } });
      } catch (e) { return json({ error: 'lookup failed' }, 502); }
    }
    const SPACE = {
      '/epic': ['https://epic.gsfc.nasa.gov/api/natural', 3600],
      '/apod': [`https://api.nasa.gov/planetary/apod?api_key=${(env && env.NASA_KEY) || 'DEMO_KEY'}&thumbs=true`, 3600],
      '/marsraw/m20': ['https://mars.nasa.gov/rss/api/?feed=raw_images&category=mars2020&feedtype=json&num=24&page=0&order=sol+desc', 3600],
      '/marsraw/msl': ['https://mars.nasa.gov/api/v1/raw_image_items/?order=sol%20desc,instrument_sort%20asc&per_page=24&page=0&condition_1=msl:mission', 3600],
    };
    if (url.pathname === '/nasaimg') {
      const q = (url.searchParams.get('q') || '').slice(0, 80);
      SPACE['/nasaimg'] = [`https://images-api.nasa.gov/search?media_type=image&year_start=${new Date().getFullYear() - 1}&q=${encodeURIComponent(q)}`, 21600];
    }
    if (SPACE[url.pathname]) {
      const [src, ttl] = SPACE[url.pathname];
      try {
        const r = await fetch(src, { headers: { 'User-Agent': 'valley-watch-map-relay', Accept: 'application/json' }, cf: { cacheTtl: ttl, cacheEverything: true } });
        if (!r.ok) return json({ error: 'source returned ' + r.status }, 502);
        return new Response(await r.text(), { headers: { ...CORS, 'Content-Type': 'application/json', 'Cache-Control': 'public, max-age=' + ttl } });
      } catch (e) { return json({ error: 'lookup failed' }, 502); }
    }
    return json({ error: 'use /point/LAT/LON/NM, /sor?adr=&cty=&rad=, /gp/GROUP, /classfd, /launches, /swpc/FILE, /reentries, /epic, /apod, /nasaimg?q= or /marsraw/m20|msl' }, 404);
  },
};
