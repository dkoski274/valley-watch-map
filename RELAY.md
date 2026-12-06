# Relay setup (about 5 minutes, free)

The relay powers **Aircraft**, **Registered sex offenders** (Idaho), and the **Military and classified** set in the Satellites layer.

**Already set up the relay before December 2026?** Update it once so the registry layer and military satellites work: open your Worker in Cloudflare, click **Edit code**, replace everything with the current [`relay-worker.js`](relay-worker.js), and click **Deploy**. The address stays the same, so nothing changes in the map.

## First-time setup

Flight-data services (adsb.lol, airplanes.live, adsb.fi) and the Idaho State Police registry block web pages from reading their data directly. A tiny Cloudflare Worker fetches it for the map instead. Cloudflare's free plan allows 100,000 requests a day; the map uses about 240 an hour while it's open.

1. Sign up or log in at **dash.cloudflare.com** (free plan is fine).
2. In the left menu open **Compute (Workers) → Workers & Pages**, then **Create → Start with Hello World**.
3. Name it `valley-watch-relay` and click **Deploy**.
4. Click **Edit code**, delete everything in the editor, and paste the contents of [`relay-worker.js`](relay-worker.js).
5. Click **Deploy**. Copy the address at the top, something like `https://valley-watch-relay.yourname.workers.dev`.
6. Open the map, find **Aircraft** in the panel, paste that address into **Relay URL** and tap **Save**.

Aircraft should appear within a few seconds. The relay address is saved on each device, so paste it once on your phone and once on any computer you use.

**Check it's working:** open `https://valley-watch-relay.yourname.workers.dev/point/43.62/-116.40/40` in a browser. You should see text starting with `{"ac":[`.
