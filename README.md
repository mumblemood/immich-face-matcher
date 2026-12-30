# Immich Face Matcher

A small companion tool for [Immich](https://immich.app) that lets you work
through unassigned faces quickly. The page shows one face (or a group that
Immich formed but nobody named yet) and suggests the most similar named people.
One tap assigns it and the next face appears straight away.

- Unnamed groups come first, largest first, followed by single faces.
- Suggestions are built from Immich's own face data. No second face
  recognition runs.
- The tool only **reads** from Immich's database. Every change goes through
  Immich's official API.
- The interface is available in English and German.

> **Do not expose it to the internet.** The page has no login of its own. It is
> meant for your home network or access through Tailscale. Anyone who can reach
> the page can assign faces.

## Setup

You need a running Immich installation that uses Docker Compose.

### 1. Create an API key in Immich

In Immich: profile picture (top right) → **Account Settings** → **API Keys** →
**New API Key**. The simplest choice is a key with all permissions. Copy the
key; it is shown only once.

The tool works with the faces of the account the key belongs to.

### 2. Database access

The tool needs read access to Immich's Postgres database. There are two ways:

**Simple:** use Immich's own database user (`DB_USERNAME` / `DB_PASSWORD` from
Immich's `.env` or Compose file). The tool always opens the connection
read-only.

**Stricter:** create a dedicated read-only user, so the tool cannot change
anything in the database even in theory. On the server:

```bash
docker exec -it immich_postgres psql -U postgres -d immich
```

Then paste these lines (choose your own password; avoiding special characters
keeps things simple) and leave with `\q`:

```sql
CREATE USER facematcher WITH PASSWORD 'YOUR_PASSWORD';
GRANT CONNECT ON DATABASE immich TO facematcher;
GRANT USAGE ON SCHEMA public TO facematcher;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO facematcher;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO facematcher;
```

If your database container has a different name, `docker ps` shows it.

### 3. Add the service to your Compose file

The easiest way is to copy the block from
[`docker-compose.example.yml`](docker-compose.example.yml) into the `services:`
section of Immich's existing Compose file. The names `immich-server` and
`database` then work without further settings.

Adjust:

| Variable | Meaning |
|---|---|
| `IMMICH_URL` | Address of Immich as seen from the container, usually `http://immich-server:2283` |
| `IMMICH_API_KEY` | The key from step 1 |
| `DB_HOST` | Name of the database service, usually `database` |
| `DB_PORT` | Usually `5432` |
| `DB_NAME` | Usually `immich` |
| `DB_USER`, `DB_PASSWORD` | The database user from step 2 |

The left part of `8087:8080` is the port on your server and can be changed.

### 4. Start

```bash
docker compose up -d immich-face-matcher
```

Then open `http://<address-of-your-server>:8087` in a browser.

If `docker compose` is not allowed to pull the image ("denied" or
"unauthorized"): on GitHub, go to **Packages** → `immich-face-matcher` →
**Package settings** and set the visibility to **Public** once.

## Using it

On a phone the page fills exactly one screen: the counter at the top, the faces
in a single row (swipe sideways), the three best suggestions and the input
field at the bottom.

| Action | Phone | Keyboard |
|---|---|---|
| Pick a suggestion | Tap the row | `1` to `3` |
| Skip | Button | Space |
| Undo the last assignment | "↶ Undo" | `Z` |
| See the whole photo | Tap a face | Click |

- **Search or add new:** type a name at the bottom. Matches replace the
  suggestions; the last row "＋ Add 'name' as a new person" creates a new person
  (a group gets the name, a single face gets a new person). Enter picks the
  first row.
- **Skip:** the entry does not come back until you turn on "Show skipped
  entries" in the settings (gear icon).
- **Relevance filter (gear icon):** only shows entries with at least N photos,
  on at least N different days, and with at least X months between the oldest
  and the newest photo. All conditions must be met; `0` turns one off. Entries
  that are not relevant are only hidden, and the counter shows how many. The
  setting applies to all devices.
- **Language (gear icon):** follows the browser by default and can be set per
  device.
- The coloured bar behind each suggestion shows the similarity. The percentage
  is a guide, not an exact value.

### Good to know

- **After a restart** the tool reads everything it needs from Immich once and
  shows what it is doing. Depending on the size of your library this takes from
  a few seconds to a few minutes; after that there is no waiting.
- **Changes made in Immich itself** (new uploads, people named there) show up in
  the tool within about 20 minutes, or right after restarting the container.

- **Undo for single faces:** Immich cannot set a face back to "no person". A
  single face you undo therefore ends up in a new unnamed group and reappears
  in the queue that way.
- **Large groups** take a moment to assign because each face is moved
  individually. The page does not wait for that; "Undo" waits until everything
  is saved.
- Undo works for the last 50 steps, also after a restart.
- If saving fails, a red message appears and the entry comes back.

## First-run checklist

1. Open the page. If a red message appears, it says what is missing (for
   example API key or database access). The page retries on its own once the
   setting is fixed and the container restarted.
2. Is the "open" counter plausible?
3. Assign a group and check in Immich that the photos arrived at the person.
4. Press "↶ Undo" and check that the group reappears.

## Updating

```bash
docker compose pull immich-face-matcher && docker compose up -d immich-face-matcher
```

## Troubleshooting

- `docker logs immich-face-matcher` shows the tool's messages.
- Message about an "unknown layout" of the database: Immich changed its tables
  in a newer version. Please open an issue in this repository and mention your
  Immich version.

## Development

```bash
pip install -r requirements-dev.txt
pytest -q                      # database tests need TEST_DATABASE_URL (Postgres with pgvector)
python -m tests.dev_server     # interface with sample data on http://localhost:8080
python tests/ui_check.py       # browser checks against a freshly started dev server (needs Playwright and Chrome)
```

To add a language, add a block with the same keys to
[`app/static/i18n.js`](app/static/i18n.js) and list it in `LANGUAGE_NAMES`.

The design document and the original build plan are in
[`docs/superpowers`](docs/superpowers).
