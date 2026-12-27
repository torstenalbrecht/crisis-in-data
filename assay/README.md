# Assay

Assay helps journalists and researchers check a picture or video step by step, and keep a record of how they did it. It is a companion to [Crisis in Data](https://crisisindata.org) and [Custody](https://gitlab.com/privacy-and-activism/custody).

Assay shows findings and says what they do not prove. It never rates a picture as genuine or fake, and it has no AI detection, face recognition or search for people.

| Step | What it does |
|---|---|
| File | SHA-256, all embedded metadata, coordinates, capture time, embedded thumbnail |
| Frames | Stills from a video at regular intervals or at scene cuts, plus any frame picked in the player |
| Search | Opens Google Lens, Yandex, Bing and TinEye, and logs when each was used and what it found |
| Shadows | Sun direction and shadow length for a place and time, or the times that fit a measured shadow |
| Record | Five questions with status and reasons, exported as a self-contained HTML page and as JSON |

Formats: JPEG, PNG, WebP, GIF, TIFF, HEIC, AVIF, MP4, MOV, WebM, MKV, AVI.

## Data protection

- The server analyses a file within one request, in RAM, and deletes it before sending the answer. There is no database.
- The browser does not send the file name, notes, coordinates or image addresses to the server.
- The case lives in the browser tab. Users continue later by loading the JSON file they saved.
- No cookies, no external scripts or fonts, no access log. The rate limit keeps a salted hash of the IP address in memory for up to an hour.
- The app container has no route to the internet, because it processes untrusted files.

The privacy policy of crisisindata.org covers Assay in its section `#assay`; `docs/privacy-note.md` has the draft it came from.

## Run it

Assay is part of the Crisis in Data repository and runs as two extra services in its `docker-compose.yml`: `assay` (no network route out) and `assay-gateway` (Caddy, the only way in: `assay-gateway:8080` for the app, `127.0.0.1:3018` on the host). `deploy.sh` builds and starts both. The path and the footer links are set in `docker-compose.yml`; `assay/assay.env` can override them.

```bash
docker compose up -d --build assay assay-gateway
curl -s http://127.0.0.1:3018/healthz
```

The page is then at `http://127.0.0.1:3018/assay/`.

On crisisindata.org the page /assay/ belongs to the website: the app fetches the tool without its page frame from `/assay/embed` and places it in the site layout, so the menu and footer of Crisis in Data stay. The tool's markup is `app/templates/_tool.html`, its styles are in `static/tool.css` and only apply inside `.as`; the colours come from the page. The app forwards `/assay/static/...` and `/assay/api/...` to the gateway (`ASSAY_UPSTREAM=http://assay-gateway:8080`, see `app/assay_proxy.py`), streaming uploads and keeping Assay's own headers. The Cloudflare Tunnel needs no extra rule. The path is passed on unchanged, so `ASSAY_BASE_PATH` must stay `/assay`.

To serve Assay from its own hostname instead, point the tunnel at `http://127.0.0.1:3018` and leave `ASSAY_BASE_PATH` empty.

Keep Cloudflare features that insert scripts (Web Analytics, Rocket Loader, e-mail obfuscation) switched off for this path. The content security policy blocks them.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `ASSAY_BASE_PATH` | empty | Path under the main site |
| `ASSAY_MAX_UPLOAD_MB` | 95 | Cloudflare's Free and Pro plans refuse uploads above 100 MB |
| `ASSAY_MAX_UPLOADS` | 6 | Files held in RAM at once; keep this × upload size below the tmpfs in `docker-compose.yml` |
| `ASSAY_MAX_ANALYSES` | 2 | Analyses running at once |
| `ASSAY_ANALYSIS_TIMEOUT` | 80 | Seconds; Cloudflare gives up after about 100 |
| `ASSAY_RATE_LIMIT` / `ASSAY_RATE_WINDOW` | 60 / 3600 | Files per client and seconds, 0 switches it off |
| `ASSAY_IMPRINT_URL`, `ASSAY_PRIVACY_URL`, `ASSAY_SOURCE_URL` | empty | Footer links |

## Develop

Run these from the `assay/` folder. Needs Python 3.12 or newer, FFmpeg, ExifTool and, for the JavaScript tests, Node 22.

```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
python -m pytest -q
node --test tests/*.test.mjs
```

There is one endpoint: `POST /api/analyze?mode=even|scene&frames=12` with the raw file as body.

```
app/analyze.py        file type, ExifTool, FFmpeg, Pillow
app/observations.py   the wording of findings
app/static/sun.js     sun position and shadows
app/static/case.js    the case, saved files, the HTML record
app/static/app.js     the page
```

## Limits

- Metadata can be forged, and most platforms remove it.
- Content Credentials (C2PA) are displayed, but their signature is not checked.
- Shadow results assume upright objects on level ground and depend on how well you measure.
- The search engines can change their addresses at any time. The links are at the top of `case.js`.

## Licence

AGPL-3.0. The fonts Archivo and Literata are under the SIL Open Font License, see `app/static/fonts`.
