# Private Kenya mapping service

Payroll's service renders a modest street basemap and approximate nearby labels from a locally imported OpenStreetMap extract. Employee coordinates stay on the host's private Docker network. The service makes no HTTP requests, records no request URLs, and never caches reverse lookups. The backend's separate attendance enrichment cache continues to follow its existing retention settings.

## Dataset and limits

Source: [Geofabrik Kenya extract dated 2026-11-26](https://download.geofabrik.de/africa/kenya-261126.osm.pbf), 352,782,883 bytes; downloaded checksum is in `mapping/data/kenya.osm.pbf.md5`. The PBF header independently reports replication timestamp `2026-11-26T21:21:01Z` (sequence 4419). Data is © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), licensed under ODbL. Show that attribution alongside the map. Data/PBF/indexes are excluded from Git and Docker build contexts. Preserve the extract's source and license when distributing data.

Coverage is the Kenya extract, approximately longitude 33.8–42.1, latitude −4.9–5.6. The bounding rectangle is not a guarantee of data coverage. Unknown areas and coordinates outside coverage return `{"error":"Unable to geocode"}`; no invented names or addresses. Named POIs must be within 500 metres; roads within 500 metres and named places within 3 km. Street labels are nearest mapped segments, not verified postal addresses. Anonymous building footprints are omitted; named buildings and buildings with amenities remain available. OSM completeness varies. Multipolygon relations, house address interpolation, turn routing, satellite imagery, and commercial cartographic detail are not implemented.

XYZ PNG tiles are 256×256, zoom 0–19. Low zoom views omit local roads/buildings and use capped feature queries; this lightweight renderer is best used for attendance-scale maps (zoom 14–18). Features and labels can be omitted in dense areas because rendering and lookup queries are capped. Blank land outside dataset coverage is expected. Generic basemap requests contain a tile coordinate, never employee identity or exact attendance coordinates; render cache is RAM only, capped at 32 MiB.

## Import and run

From the repository root, verify the downloaded checksum before importing:

```sh
(cd mapping/data && sed 's/kenya-261126.osm.pbf/kenya.osm.pbf/' kenya.osm.pbf.md5 | md5sum -c -)
docker compose -f docker-compose.yml -f docker-compose.maps.yml build map_service map_import
docker compose -f docker-compose.yml -f docker-compose.maps.yml --profile maps-import run --rm map_import
```

Importer uses a disk-backed node location index, a 32 MiB SQLite page cache, one libosmium pool thread, and an atomic database rename after indexing completes. Docker limits import/service to two CPUs and 2 GiB RAM. Allow several GB of free disk for the extract, temporary node index, database, and an old database during refresh. Temporary import files end in `.building` and `.nodes`; these can be removed only after confirming no importer is running. A failed import leaves the previous published database intact. Repeat checksum verification and import with a new dated extract to refresh; change `--source-date` in the overlay too. Tiles include database identity in cache keys; restart service on refresh for a completely cold cache.

Do not expose port 8080. `map_service` joins only `maps_private` (an internal Docker network); backend, operations worker, and nginx join that network in the overlay. Nginx exposes only the generic `/map-tiles/{z}/{x}/{y}.png` route. The private `/reverse` and `/health` routes have no public proxy.

Configure the backend and operations worker:

```dotenv
ATTENDANCE_GEOCODING_PROVIDER=private_osm
ATTENDANCE_GEOCODING_URL=http://map_service:8080
ATTENDANCE_GEOCODING_USER_AGENT=Agrieldo-Payroll/1.0 (private attendance geocoder)
```

The web and native basemap URL is `https://payroll.agrieldo.com/map-tiles/{z}/{x}/{y}.png`. Always start the stack with both Compose files; nginx's map upstream needs the overlay service. Starting or restarting production requires the normal release approval. This document does not establish production deployment.

## API and protection

`GET /health` returns 200 only after an atomic, completed import; absent/corrupt database returns 503. `GET /reverse?lat=0.514&lon=35.270&layer=address&format=jsonv2` returns `display_name`, `address`, source coordinate and `approximate: true`; `layer=poi` returns the nearest named mapped POI. It accepts the existing backend adapter's additional `zoom`, `addressdetails`, and `namedetails` parameters. Missing, repeated, non-finite or out-of-range coordinates and unsupported layers/formats return 400. Every private response has `Cache-Control: no-store`.

Requests are limited globally to 50/second, with two simultaneous expensive operations, a bounded five-second wait for a work slot, 16 accepted connections and a 15-second socket timeout. Saturation returns 429/503. No coordinates or private response bodies are written to service logs. Limits are deliberately process-wide to avoid maintaining per-employee/per-address state.

## Local verification

```sh
python3 -m venv /tmp/payroll-mapvenv
/tmp/payroll-mapvenv/bin/pip install -r mapping/requirements.txt
/tmp/payroll-mapvenv/bin/python -m unittest discover -s mapping -v
/tmp/payroll-mapvenv/bin/python mapping/smoke.py
```

The offline smoke check renders a 3×3 PNG of public Eldoret town-centre tiles, verifies real nearby labels, and saves `mapping/data/eldoret-smoke.png`. It needs the completed Kenya index.

Tests import a tiny OSM XML fixture through the real importer and exercise segment geometry, POI distance, out-of-region unknowns, HTTP validation/readiness, throttling, PNG pixels, and cache bounds. The fixture has explicit test names and never populates the real Kenya database.
