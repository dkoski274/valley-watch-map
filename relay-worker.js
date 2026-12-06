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

export default {
  async fetch(request) {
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
    return json({ error: 'use /point/LAT/LON/NM, /sor?adr=&cty=&rad= or /gp/GROUP' }, 404);
  },
};
