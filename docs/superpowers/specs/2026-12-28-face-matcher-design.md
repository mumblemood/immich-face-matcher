# Immich Face Matcher – Design

First version: 28 Dec 2026 · Addenda: 30 Dec 2026 · Status: approved and built

## Why

After a large Google Photos import, Immich holds a great many faces that are not
assigned to a named person. Assigning them inside Immich is tedious (open the
photo, pick the face, search for the person). This tool turns that into an
assembly line: see a face, tap the matching person, next face.

## Goals

- Work through open faces as quickly as possible, on a phone and on a laptop.
- Offer the most likely named people for every open entry.
- One tap assigns; the next face appears without waiting.
- Runs as one additional container on the NAS next to Immich.

## What "open" means (variant B, chosen by Will)

1. **Unnamed groups**: people that Immich formed automatically and that have no
   name. One tap handles the whole group.
2. **Single faces**: faces with no person at all.

Order: groups first, largest first, then single faces. Hidden groups are never
offered.

## Non-goals (version 1)

- Not a replacement for Immich's people management (merging named people, birth
  dates and cover photos stay there).
- No face recognition of its own; only Immich's existing data is used.
- No login of its own. The page is reachable only in the home network or through
  Tailscale and must not be exposed publicly.
- No multi-user support: the account of the API key applies.
- No correcting of faces that are already assigned wrongly.

## What must never happen

- The tool never writes directly to Immich's database.
- No assignment without an explicit tap (no automation in the background).
- Credentials never end up in the repository or in the image.

## Interface

The original sketch showed five suggestions, a search field and separate "New
person" and "Skip" buttons. The addendum of 30 Dec 2026 below replaced that
layout; the behaviour described here still applies.

- The face is shown large at the top; for groups, up to 6 sample faces and the
  count.
- Tapping a face shows the whole photo with the face marked.
- Below that, the best matching named people with picture, name and similarity.
- Tapping a person (laptop: number keys) assigns and immediately shows the next
  entry.
- **Search**: typing filters all named people by name.
- **New person**: a group gets the name; for a single face a new person is
  created.
- **Skip** (Space): the entry does not come back in this round. Skipped entries
  can be shown again with a switch.
- **Undo** (key Z): reverts the last assignment, several times in a row (at
  least the last 20 steps; 50 are stored).
- The "open" counter counts groups and single faces together.
- Suggestions take every fresh assignment into account immediately.

## Speed

- The next entries, including suggestions and images, are loaded ahead so that
  switching happens without a visible wait.
- The assignment is saved in the background; the page does not wait for it. If
  saving fails, a clear message appears and the entry comes back.

## How suggestions are produced

Immich stores a numeric vector (a "fingerprint", table `face_search`) for every
face. For an open face the tool looks for the most similar faces that already
belong to a **named** person and combines them per person. The person with the
most similar matches is listed first. For a group, several of its faces are
used and the results are merged. The percentage is a guide derived from the
distance, not an exact value.

## Approaches

1. **Own container with read access to the database, writing through the Immich
   API (chosen).** This is the only way to reach the fingerprints that good
   suggestions need. Writing through the official API keeps Immich consistent
   (cover photos, counters, sync).
2. **Immich API only, no database access.** Easier to set up, but the API
   provides neither the fingerprints nor a list of open faces. Suggestions would
   not be possible. Rejected.
3. **Everything directly in the database, including writes.** Fastest, but
   risky: Immich updates change tables, and direct changes bypass Immich's own
   follow-up work. Rejected.

## Technology (decisions by Claude, not specified by Will)

- **Server**: Python with FastAPI; database access with psycopg.
- **Interface**: a lean web page without a build step (HTML, CSS, JavaScript),
  designed phone-first.
- **Face crops**: the tool fetches the photo's preview image through the Immich
  API and crops the face using the stored position (Pillow), with some margin;
  crops are cached.
- **Own storage**: a small SQLite file in a volume for skipped entries, the undo
  list and the relevance settings.
- **Writing** exclusively through Immich:
  - face → person: `PUT /api/faces/{personId}` with the face ID in the body
  - group → person: every face of the group is moved individually, so the
    previous state can be restored exactly
  - new person: `POST /api/people`; naming a group: `PUT /api/people/{id}`
- **Undo**: before each assignment the tool remembers which faces belonged
  where and restores that state through the API. Immich cannot set a face back
  to "no person", so an undone single face ends up in a fresh unnamed group.
- **Immich versions**: table and column names have changed between versions
  (`asset_faces` → `asset_face`; `personId` → `personGroupId` with people
  attached to a `person_group`). The tool detects the layout at start-up and
  reports clearly when it does not recognise it, instead of showing wrong data.
- **Delivery**: GitHub Actions builds the image and publishes it to the GitHub
  Container Registry (`ghcr.io/mumblemood/immich-face-matcher`). On the NAS a
  Compose entry is all that is needed.

## Setup on the NAS

One service in a Compose file, in the same Docker network as Immich's database.
Settings as environment variables:

| Variable | Meaning |
|---|---|
| `IMMICH_URL` | e.g. `http://immich-server:2283` |
| `IMMICH_API_KEY` | API key from Immich |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | access to Immich's Postgres |

A dedicated read-only database user is recommended; the README contains the SQL
lines. The README walks through the setup step by step, because Will is not yet
routine with Docker.

## Tests

- Automated tests for the suggestion logic, the order of the queue, skipping and
  undo, against a test database with sample data (in both table layouts) and a
  simulated Immich API.
- Browser checks (Playwright) against a dev server with simulated data.
- The real run against Will's Immich can only be checked on the NAS; the README
  has a short checklist for it.

## Left to the build

- Exact formula for ranking and percentage display.
- How many entries are loaded ahead.
- Colours and design details within the described frame.

---

## Addendum 30 Dec 2026: phone layout and relevance filter

Requested by Will after the tool was running on the NAS (17,898 open entries).

### Phone layout

- The page fills exactly one screen and does not scroll as a whole. When the
  keyboard opens, the input field and the list of matches stay visible; nothing
  jumps.
- Sample faces are shown in **one row** (up to 6, swipe sideways).
- **3 suggestions** are shown (previously 5), keys `1`–`3`.
- **New person without an extra button:** a single input field at the bottom
  ("Search or add new"). While typing, matches replace the suggestions; the last
  row reads "＋ Add 'name' as a new person" unless a person with exactly that
  name exists. Enter picks the first row.
- Fixed at the bottom: the input field and "Skip".
- If a phone loads the page in desktop mode by mistake, the page enlarges itself
  to fit (decision by Claude).

### Relevance filter

- A gear icon opens the settings: at least **N photos**, on at least **N
  different days**, **at least X months** between the oldest and the newest
  photo of the group.
- All criteria must be met; `0` turns a criterion off. Default: all `0` (nothing
  hidden).
- Entries that are not relevant are only hidden, never changed. The counter
  shows how many are hidden; a switch in the settings shows them.
- The setting is stored on the NAS and applies to all devices.
- A single face counts as 1 photo on 1 day over 0 months.
- The date of a photo is Immich's capture time (`localDateTime`).
- "Show skipped entries" also moves into the settings.

Approaches: the filter is applied in the database query (chosen), not in the
browser, because the browser only ever knows a few entries and neither the
order nor the counter would be right otherwise.

## Addendum 30 Dec 2026: languages and English documentation

Requested by Will.

- The interface is available in **English and German**. Further languages are
  added as one more block of texts in `app/static/i18n.js`.
- By default the language follows the browser; an unknown browser language
  falls back to English. The settings offer "Automatic", "Deutsch" and
  "English". The choice is stored per device in the browser (decision by
  Claude: language is a matter of who is looking, unlike the relevance filter).
- Error messages from the server carry a code, and the page translates them.
  The German text remains in the response as a fallback and for the logs.
- README, Compose example and this design document are in English.

## Addendum 30 Dec 2026: start-up speed and loading display

Reported by Will: after a restart the page stayed empty for minutes.

- Cause: every page of the queue was computed directly in the database. For each
  suggestion the database read the vectors of all faces of all named people.
  Measured on a test library (57,000 faces, 15,000 of them named): 2.3 s for the
  suggestions of five entries on a fast machine with a warm cache; on a NAS after
  a restart this turns into minutes.
- Fix: a **catalog in memory** (`app/catalog.py`). At start-up the tool reads once
  all open groups with their key figures, all open single faces, and up to 40
  comparison faces per named person. Order, counters, relevance filter and
  suggestions then come from memory (same test library: 0.4 s to load once,
  0.01 s for the suggestions of five entries).
- The catalog is updated on every assignment, new person and undo, and re-read
  from Immich in the background every 20 minutes, so changes made in Immich
  itself show up with that delay.
- Suggestions now compare against up to 40 faces per named person instead of all
  of them (decision by Claude; keeps memory and loading time bounded).
- **Loading display:** while the catalog is being read, the page says what is
  happening ("Counting open groups …", "Reading known people: 1,200 of 3,000
  faces" with a progress bar). While further entries are being fetched it shows
  "Loading the next faces …" instead of an empty page.
- Database queries that take longer than 2 seconds are written to the log.
