# Wi-Fi Incident Desk

A live web application for shared Wi-Fi support. Residents report connectivity issues by room. The desk compares timestamped observations from registered network devices, groups complaints that share an active outage, and records the evidence. Technicians own incidents and track recovery with the people who reported them.

## Start the application

Python 3.10 or newer is sufficient. Extract the folder, open a terminal inside it, and run:

    python3 app.py

Windows users can run `py -3 app.py`. Open **http://127.0.0.1:8080/technician** and sign in as **admin**. On first launch, the server creates the password in **data/initial-password.txt** beside the source files. The resident portal is **http://127.0.0.1:8080/**. All records start empty. Each installation receives its own credentials. Run the server continuously while residents use it.

## Commission your building

1. Under **Network**, register a room, its access point, and its upstream switch. Use the device identifiers emitted by your monitoring system. Repeat for the building. A room can be reassigned by saving its updated path. Device IDs represent fixed network elements.
2. Under **Accounts**, add a named technician. Administrators manage inventory and create accounts. Technicians can read observations, claim tickets, write work notes, separate room reports, and supervise recovery.
3. Connect your monitoring system using either integration below. Equipment stays **unknown** until observations arrive. The room map uses its registered AP assignment. Roaming client associations are outside this release.
4. Open the technician page at the hostname residents can reach. **Network → Room reporting link** generates a QR code for that room. Residents can scan the code using cellular data during a Wi-Fi outage.
5. Each submitted report has a private bookmarkable status URL. Residents use it to answer a clarification or recovery question. The link updates when a room moves to a follow-up. Protect it like an access credential.

## Telemetry API

POST one observation to `/api/telemetry` with Content-Type application/json and Authorization: Bearer followed by your feed key. Find the generated key in **data/telemetry-key.txt**. Supply these fields:

| Field | Meaning |
| --- | --- |
| device | Registered switch or access point ID |
| status | online or offline, as observed by your monitoring system |
| observed_at | Unix timestamp in seconds from the observation source |

Resending a reading is safe. Older readings cannot overwrite newer ones. Observations expire after 300 seconds by default. Configure DESK_FRESH_SECONDS to suit the feed interval. Equipment observations describe reachability. Staff investigate the physical cause. A switch reporting offline takes precedence over downstream AP faults when triaging new reports. An online transition opens recovery verification for affected incidents.

### Prometheus collector

Copy collector.example.json and enter the monitoring URL, the desk URL and a Prometheus instant-vector selector for each registered device. Each selector must return one series with 1 meaning reachable and 0 meaning unreachable. Use the original gauge directly to preserve sample time. Export DESK_FEED_KEY in the collector environment. PROMETHEUS_TOKEN is optional. Run:

    python3 collector.py collector.json --once
    python3 collector.py collector.json

The second command runs continuously. Missing measurements remain unknown once previous observations expire.

## AI triage and languages

The resident UI supports English, Arabic and Urdu. Set OPENAI_API_KEY on the server to enable the tool-calling agent. OPENAI_MODEL defaults to gpt-4o-mini. The agent can retrieve the room path, device health and matching incident, summarize the complaint in English, and recommend the next technician check. Complaint text and requested tool results are sent to the configured model provider. The ticket timeline records tool usage. Rule-based correlation continues if the model is unavailable. Configure the key before starting the app if presenting live AI triage.

## Public HTTPS hosting

The package includes a Gunicorn application container and Caddy reverse proxy. Use a host with Docker Compose and a DNS hostname pointing to it. Allow inbound TCP 80 and 443. From the extracted directory:

    DOMAIN=desk.your-domain.example docker compose up -d --build
    docker compose exec desk cat /app/data/initial-password.txt

Replace the hostname with yours. Open https://YOUR-HOSTNAME/technician. For persistent Compose settings put DOMAIN and optional OPENAI_API_KEY and OPENAI_MODEL in a private .env file. The records and certificates use named volumes. The service is designed for one application instance backed by SQLite. The local development launcher binds to loopback. DESK_HOST and PORT override that address for private deployments.

## Operations

- Run `python3 manage.py password USERNAME` to reset a staff password and invalidate that user's sessions.
- Run `python3 manage.py rotate-feed` and update the collector credential to rotate the ingestion key.
- Run `python3 manage.py backup /private/path/desk-backup.sqlite3` for a consistent database backup. The destination must be new. Store it privately. To restore, stop the service and use the backup as desk.sqlite3 in a fresh data directory. Preserve operator credentials separately.
- For a container installation, prefix management commands with `docker compose exec desk`. Place backups in the persistent data volume and copy them out.
- DESK_DATA overrides the local data directory. DESK_INITIAL_PASSWORD and DESK_FEED_KEY can supply first-install credentials. Later rotations use the management commands.
- Login and submission limits use the immediate HTTP peer. On a reverse-proxied installation these application limits apply across the proxy's users. Tune deployment traffic controls for a larger residential network.

## Verification

    python3 -m unittest -v

The HTTP tests create temporary installations. They exercise first-run account provisioning, role restrictions, live observations, duplicate and simultaneous reports, incident assignment, notes, partial recovery, closure, restart persistence and logout. A tool-call contract test uses a controlled model response. The package contains no resident records or telemetry credentials.

## Components

app.py serves authenticated HTTP workflows. store.py handles persistence, password hashing, device observations and outage episodes. agent.py integrates the model. collector.py bridges Prometheus. The root HTML, CSS and browser scripts contain the resident portal, technician console, multilingual forms, QR encoder and styles. Third-party QR notices appear in THIRD_PARTY.txt.

## Hackathon evaluation
See CHALLENGE.md for the need, challenge areas, reproducible comparison and adoption plan. AI processing requires the resident's affirmative per-report choice. Leaving the checkbox clear keeps triage local.

## Netlify deployment

Connect this repository to Netlify and use the included netlify.toml. The web directory serves the resident and technician views. The desk function handles /api/* using the hosted.mjs implementation. This deployment stores its own records in a site-scoped Netlify Blobs store with conditional writes. The Python SQLite installation runs independently. Existing records do not migrate automatically.

Before the first sign-in, configure DESK_INITIAL_PASSWORD as a private Functions environment variable of at least 12 characters. Use admin at /technician and register rooms in Network. The initial password seeds the first administrator only. Set DESK_FEED_KEY for the collector, and OPENAI_API_KEY to enable optional consent-based AI triage. Redeploy after environment changes. Keep these credentials outside Git. Run node --test test-hosted.mjs to check the workflow with an in-memory store. Use a dedicated database for larger deployments because the hosted version rewrites a single shared state document.
