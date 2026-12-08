// Visa requirements for every passport -> data/passports.json
//
// Source: English Wikipedia's "Visa requirements for <X> citizens" articles (one per passport, CC BY-SA 4.0),
// which editors keep current from Timatic and government notices. Each article's main table lists every
// country with its requirement and allowed stay; this job reads that table and sorts each requirement into
// tiers. Country names, demonyms and ISO codes come from the world-countries package.
//
// Runs weekly in GitHub Actions with Node 20 (no dependencies).
import fs from 'node:fs';

const UA = 'valley-watch-map/1.0 (https://github.com/dkoski274/valley-watch-map; data job)';
const API = 'https://en.wikipedia.org/w/api.php';
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function get(url, tries = 4) {
  for (let i = 0; ; i++) {
    try {
      const r = await fetch(url, {headers: {'User-Agent': UA, 'Api-User-Agent': UA}});
      if (r.ok) return r;
      if (i >= tries - 1) throw new Error('HTTP ' + r.status);
    } catch (e) { if (i >= tries - 1) throw e; }
    await sleep(2000 * (i + 1));
  }
}

// ---------- names -> ISO3 ----------
const norm = s => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
  .replace(/^the /, '').replace(/[’'`]/g, '').replace(/&/g, 'and').replace(/[^a-z0-9]+/g, ' ').trim();
const EXTRA = {   // Wikipedia's names that world-countries doesn't list
  'ivory coast': 'CIV', 'east timor': 'TLS', 'republic of the congo': 'COG', 'congo': 'COG', 'democratic republic of the congo': 'COD',
  'dr congo': 'COD', 'gambia': 'GMB', 'federated states of micronesia': 'FSM', 'micronesia': 'FSM', 'vatican city': 'VAT', 'holy see': 'VAT',
  'north korea': 'PRK', 'south korea': 'KOR', 'cape verde': 'CPV', 'czech republic': 'CZE', 'czechia': 'CZE', 'sao tome and principe': 'STP',
  'state of palestine': 'PSE', 'palestine': 'PSE', 'taiwan': 'TWN', 'kosovo': 'UNK', 'eswatini': 'SWZ', 'swaziland': 'SWZ', 'myanmar': 'MMR',
  'burma': 'MMR', 'north macedonia': 'MKD', 'macedonia': 'MKD', 'turkey': 'TUR', 'turkiye': 'TUR', 'russia': 'RUS', 'laos': 'LAO',
  'brunei': 'BRN', 'bahamas': 'BHS', 'netherlands': 'NLD', 'united states': 'USA', 'united kingdom': 'GBR', 'hong kong': 'HKG', 'macau': 'MAC',
  'macao': 'MAC', 'western sahara': 'ESH', 'sahrawi arab democratic republic': 'ESH', 'curacao': 'CUW', 'sint maarten': 'SXM',
  'saint helena ascension and tristan da cunha': 'SHN', 'saint helena': 'SHN', 'pitcairn islands': 'PCN', 'falkland islands': 'FLK',
  'united states virgin islands': 'VIR', 'british virgin islands': 'VGB', 'northern cyprus': null, 'transnistria': null, 'abkhazia': null,
  'south ossetia': null, 'somaliland': 'SOM', 'artsakh': null, 'nagorno karabakh': null,
};
const DEMONYM_EXTRA = {   // article titles whose demonym world-countries spells differently
  'Afghan': 'AFG', 'Argentine': 'ARG', 'Bahraini': 'BHR', 'Bangladeshi': 'BGD', 'Belarusian': 'BLR', 'Bosnia and Herzegovina': 'BIH',
  'Burkinabé': 'BFA', 'Burundian': 'BDI', 'Cape Verdean': 'CPV', 'Comorian': 'COM', 'Republic of the Congo': 'COG',
  'Democratic Republic of the Congo': 'COD', 'Dutch': 'NLD', 'Emirati': 'ARE', 'Equatorial Guinean': 'GNQ', 'Filipino': 'PHL',
  'Guinea-Bissau': 'GNB', 'Hong Kong': 'HKG', 'Chinese citizens of Hong Kong': 'HKG', 'Chinese citizens of Macau': 'MAC', 'Ivorian': 'CIV',
  'Kittitian and Nevisian': 'KNA', 'Kosovan': 'UNK', 'Kosovar': 'UNK', 'Lao': 'LAO', 'Luxembourgish': 'LUX', 'Macanese': 'MAC',
  'Malagasy': 'MDG', 'Marshallese': 'MHL', 'Micronesian': 'FSM', 'Monégasque': 'MCO', 'Monegasque': 'MCO', 'Mosotho': 'LSO', 'Basotho': 'LSO',
  'Motswana': 'BWA', 'Batswana': 'BWA', 'New Zealand': 'NZL', 'Nigerien': 'NER', 'North Korean': 'PRK', 'South Korean': 'KOR',
  'North Macedonia': 'MKD', 'citizens of North Macedonia': 'MKD', 'Palestinian': 'PSE', 'Saint Lucian': 'LCA', 'Sammarinese': 'SMR',
  'São Toméan': 'STP', 'Sao Tomean': 'STP', 'Saudi': 'SAU', 'Saudi Arabian': 'SAU', 'Slovak': 'SVK', 'Solomon Islands': 'SLB',
  'Sri Lankan': 'LKA', 'Swazi': 'SWZ', 'Taiwanese': 'TWN', 'East Timorese': 'TLS', 'Timorese': 'TLS', 'Tongan': 'TON', 'Trinidad and Tobago': 'TTO',
  'Tuvaluan': 'TUV', 'Vatican': 'VAT', 'Vincentian': 'VCT', 'Antigua and Barbuda': 'ATG', 'Central African Republic': 'CAF',
  'Djiboutian': 'DJI', 'Dominican Republic': 'DOM', 'Dominica': 'DMA', 'Gambian': 'GMB', 'Guinean': 'GIN', 'Papua New Guinean': 'PNG',
  'Emirian': 'ARE', 'Indian': 'IND', 'Norwegian': 'NOR', 'Czech': 'CZE', 'Ecuadorian': 'ECU', 'Icelandic': 'ISL', 'Kyrgyzstani': 'KGZ', 'Kyrgyz': 'KGZ', 'Maldivian': 'MDV',
  'Philippine': 'PHL', 'Santomean': 'STP', 'Slovenian': 'SVN', 'Surinamese': 'SUR', 'Tajikistani': 'TJK', 'Tajik': 'TJK',
  'Turkmenistani': 'TKM', 'Turkmen': 'TKM', 'Marshall Islands': 'MHL', 'Palauan': 'PLW', 'Faroese': 'FRO', 'Greenlandic': 'GRL', 'British': 'GBR', 'American': 'USA', 'United States': 'USA', 'Irish': 'IRL', 'Turkish': 'TUR', 'Russian': 'RUS',
};

async function countries() {
  for (const v of ['5.1.0', '5.0.0']) {
    try { return await (await get(`https://cdn.jsdelivr.net/npm/world-countries@${v}/countries.json`)).json(); } catch (e) { console.error('world-countries', v, e.message); }
  }
  throw new Error('could not load world-countries');
}

// ---------- wikitext helpers ----------
function stripRefs(s) {
  return s.replace(/<ref[^>]*\/>/gi, '').replace(/<ref[^>]*>[\s\S]*?<\/ref>/gi, '').replace(/<!--[\s\S]*?-->/g, '');
}
// text of a wikitext fragment: templates collapse to their last positional argument, links to their label
function plain(s) {
  // links first: their "target|label" pipe would otherwise split the template around them
  let t = stripRefs(s).replace(/\[\[(?:[^|\]]*\|)?([^\]|]*)\]\]/g, '$1');
  for (let i = 0; i < 6 && /\{\{/.test(t); i++) {
    t = t.replace(/\{\{([^{}]*)\}\}/g, (m, body) => {
      const parts = body.split('|').map(x => x.trim());
      const name = parts[0].toLowerCase();
      if (/^(efn|refn|ref|sfn|citation needed|cn|clarify|when|update|dubious|better source|failed verification|nbsp|anchor|sort|dts)/.test(name)) {
        if (name === 'nbsp') return ' ';
        if (name.startsWith('sort')) return parts[parts.length - 1];
        return '';
      }
      const pos = parts.slice(1).filter(p => !/^[a-z_ -]+=/i.test(p));
      return pos.length ? pos[pos.length - 1] : '';
    });
  }
  t = t.replace(/\[\[(?:[^|\]]*\|)?([^\]]*)\]\]/g, '$1').replace(/\[https?:\/\/\S+\s([^\]]*)\]/g, '$1').replace(/<br\s*\/?>/gi, ' ')
    .replace(/<[^>]+>/g, '').replace(/'''?/g, '').replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ').trim();
  return t;
}
// a table cell may start with attributes: style="..." | content
const cellBody = c => { const m = c.match(/^\s*(?:(?:style|class|rowspan|colspan|data-sort-value|align|scope)\s*=\s*("[^"]*"|\S+)\s*)+\|(?!\|)([\s\S]*)$/i); return m ? m[2] : c; };

function tierOf(text) {
  const t = text.toLowerCase();
  if (!t) return null;
  if (/freedom of movement|free movement/.test(t)) return 0;
  if (/admission (refused|restricted|not)|entry (refused|ban|prohibited|not (allowed|permitted))|not (allowed|permitted) to enter|banned|travel ban|no admission/.test(t)) return 5;
  const free = /visa not required|visa[- ]free|visa exempt|visa waiver(?! program)|no visa required|not required/.test(t);
  const eta = /electronic travel authori(?:ty|[sz]ation)|\beta\b|etias|esta|k-eta|nzeta|evisitor|e-?arrival|pre-?registration|online registration|travel authori(?:ty|[sz]ation)|e-?travel/.test(t);
  if (free && !eta) return 0;
  if (eta) return 1;
  if (/visa on arrival|on-arrival|voa/.test(t)) return 2;
  if (/e-?visa|electronic visa|online visa/.test(t)) return 3;
  if (/visa required|visa is required|required/.test(t)) return 4;
  if (/permit|tourist card|entry permit/.test(t)) return 2;
  return null;
}

function parseTable(wikitext, nameToIso) {
  const w = wikitext;
  // the main table follows the "Visa requirements" heading; fall back to the first sortable wikitable
  let start = w.search(/==\s*Visa requirements\s*==/i);
  if (start < 0) start = 0;
  const tStart = w.indexOf('{|', start);
  if (tStart < 0) return {};
  // find the matching table end: tables open with "{|" and close with "|}" at the start of a line (they can nest;
  // "|}}" inside templates is not a table end)
  const lines = w.slice(tStart).split('\n');
  let depth = 0, len = 0, tEnd = w.length;
  for (const line of lines) {
    const t = line.trimStart();
    if (t.startsWith('{|')) depth++;
    else if (t.startsWith('|}') && !t.startsWith('|}}')) { depth--; if (!depth) { tEnd = tStart + len + line.length; break; } }
    len += line.length + 1;
  }
  const table = w.slice(tStart, tEnd);
  const rows = table.split(/\n\|-[^\n]*/).slice(1);
  const out = {};
  for (const row of rows) {
    const cells = [];
    for (const line of row.split('\n')) {
      if (!line.startsWith('|') || line.startsWith('|}') || line.startsWith('|+')) {
        if (cells.length && !line.startsWith('!') && !line.startsWith('|}')) cells[cells.length - 1] += '\n' + line;
        continue;
      }
      for (const c of line.slice(1).split('||')) cells.push(c);
    }
    if (cells.length < 2) continue;
    const c0 = stripRefs(cells[0]);
    const fm = c0.match(/\{\{\s*(?:flag|flagu|flagcountry|flagdeco\|[^}]*\}\}\s*\[\[)[^|}]*\|([^|}]+)/i) || c0.match(/\[\[([^|\]]+)(?:\|[^\]]*)?\]\]/);
    const name = fm ? fm[1].trim() : plain(c0);
    const iso = nameToIso(name);
    if (!iso) continue;
    const req = plain(cellBody(cells[1])).replace(/^(?:(?:data-sort-value|style|class)\s*=\s*("[^"]*"|\S+)\s*\|?\s*)+/i, '').trim();
    const tier = tierOf(req);
    if (tier == null) continue;
    const stay = cells[2] ? plain(cellBody(cells[2])).replace(/\s*\(.*$/, '').slice(0, 40) : '';
    if (out[iso] && out[iso][0] <= tier) continue;   // a country listed twice (e.g. by region): keep the easier entry
    out[iso] = [tier, /^\d|month|day|year|week|unlimited|indefinite/i.test(stay) ? stay : '', req.slice(0, 80)];
  }
  return out;
}

async function main() {
  const wc = await countries();
  const byName = new Map(), byDemonym = new Map();
  for (const c of wc) {
    const iso = c.cca3 === 'XKX' ? 'UNK' : c.cca3;
    for (const n of [c.name.common, c.name.official, ...(c.altSpellings || [])]) if (n && n.length > 3) byName.set(norm(n), iso);
    const d = c.demonyms && c.demonyms.eng;
    // a territory can share a demonym with its country (British Indian Ocean Territory: "Indian"); countries win
    if (d) for (const k of [norm(d.m), norm(d.f)]) if (!byDemonym.has(k) || c.independent) byDemonym.set(k, iso);
  }
  for (const [k, v] of Object.entries(EXTRA)) byName.set(norm(k), v);
  const nameToIso = n => { const k = norm(n); return byName.has(k) ? byName.get(k) : null; };

  // every passport article
  let titles = [], cont = '';
  do {
    const j = await (await get(`${API}?action=query&list=categorymembers&cmtitle=Category:Visa_requirements_by_nationality&cmlimit=500&cmnamespace=0&format=json${cont}`)).json();
    titles.push(...j.query.categorymembers.map(m => m.title));
    cont = j.continue ? '&cmcontinue=' + encodeURIComponent(j.continue.cmcontinue) : '';
  } while (cont);

  const passports = {}, skipped = [];
  for (const title of titles) {
    const m = title.match(/^Visa requirements for (?:(.+?) citizens(?: of (.+))?|citizens of (.+))$/);
    if (!m) { skipped.push(title); continue; }
    const key = m[3] || (m[2] ? `Chinese citizens of ${m[2]}` : m[1]);
    const iso = DEMONYM_EXTRA[key] || DEMONYM_EXTRA[m[1]] || byDemonym.get(norm(key)) || nameToIso(key);
    if (!iso) { skipped.push(title); continue; }
    let j;
    try { j = await (await get(`${API}?action=query&prop=revisions&rvprop=content|timestamp&rvslots=main&titles=${encodeURIComponent(title)}&format=json&formatversion=2`)).json(); }
    catch (e) { console.error(title, e.message); continue; }
    const rev = j.query.pages[0].revisions && j.query.pages[0].revisions[0];
    if (!rev) continue;
    const dest = parseTable(rev.slots.main.content, nameToIso);
    delete dest[iso];
    const n = Object.keys(dest).length;
    if (n < 60) { console.error(`${title}: only ${n} countries parsed, skipped`); skipped.push(title); continue; }
    if (passports[iso] && Object.keys(passports[iso].dest).length >= n) continue;
    passports[iso] = {page: title, edited: rev.timestamp.slice(0, 10), dest};
    await sleep(250);
  }
  // keep last week's entry for any passport that failed this time
  try {
    const old = JSON.parse(fs.readFileSync('data/passports.json', 'utf8')).passports || {};
    const pages = new Set(Object.values(passports).map(v => v.page));
    for (const [k, v] of Object.entries(old)) if (!passports[k] && !pages.has(v.page)) passports[k] = v;
  } catch {}
  const n = Object.keys(passports).length;
  if (n < 150) throw new Error(`only ${n} passports parsed`);
  fs.mkdirSync('data', {recursive: true});
  fs.writeFileSync('data/passports.json', JSON.stringify({
    generated: new Date().toISOString(),
    source: 'Wikipedia, "Visa requirements for … citizens" articles (CC BY-SA 4.0)',
    tiers: ['Visa free', 'Electronic travel authorization', 'Visa on arrival', 'eVisa', 'Visa required', 'Admission refused'],
    passports,
  }));
  console.log(`${n} passports, ${fs.statSync('data/passports.json').size} bytes; skipped: ${skipped.join('; ')}`);
}

export {parseTable, tierOf, plain};
if (import.meta.url === `file://${process.argv[1]}`) main().catch(e => { console.error(e); process.exit(1); });
