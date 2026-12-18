# Wrapped Stress Test

**Question:** if we pick a listener's leading artist at the end of each month,
how often does that artist finish the calendar year at #1?

The repo includes a runnable Python 3.12 baseline and a ListenBrainz import smoke test using one slice of real listening data. A full-year backtest, trained model, and dashboard are still to come.

## Reproduce the demo

```sh
python3.12 monthly_leader.py data/synthetic/synthetic_listens_2025.csv \
  --year 2025 --output results/monthly_2025.csv
```

Run the tests (they include the demo checks):

```sh
python3.12 -m unittest -v
```

`data/synthetic/synthetic_listens_2025.csv` is **synthetic**: two made-up
listeners and made-up artists. Listener 01's March leader (Aurora) wins the
year. Listener 02's March leader (Basalt) is overtaken by Cobalt in June.
Expected rows: January has 0 calls (no plays yet), February has a tie
abstention, March is 2 calls / 1 correct / 50.0, and December is
2 calls / 2 correct / 100.0.

## Input schema

A CSV file with a header row. Extra columns are ignored.

| column        | meaning                                   |
|---------------|-------------------------------------------|
| `listener_id` | any non-empty string                      |
| `played_at`   | timestamp of the play (formats below)     |
| `artist`      | artist name, non-empty, case-sensitive     |

Each row counts as one play. Duplicate rows count as separate plays.
Leading and trailing whitespace is stripped from every value.

**Timestamps** are ISO 8601 and need both a date and a time. They are converted
to UTC before any month or year boundary is applied.

- `2025-03-14T09:30:00Z`
- `2025-03-14T09:30:00+02:00`: the offset is applied, giving 07:30 UTC
- `2025-03-14 09:30:00`: no offset, so the time is taken as UTC
- Seconds and fractional seconds are optional: `2025-03-14T09:30Z`,
  `2025-03-14T09:30:00.25-05:00`

The script rejects date-only values, epoch numbers, `MM/DD/YYYY` and compact
ISO such as `20250314T0930Z`. Plays outside the selected UTC year are skipped
and counted in the summary.

**Errors:** a missing column, an empty value or a bad timestamp stops the run
with exit code 2. The message gives the file and line number, and no output
file is written.

## Scoring rules

For every listener with at least one play in `--year`:

1. **Year-end winner:** the artist with the most plays across the whole year.
   If two or more artists tie for first, the listener is **excluded** from
   scoring in every month. The summary reports how many were excluded.
2. **Monthly call:** at the end of each month, count the plays from January 1
   up to and including that month, then take the single artist with the most
   plays.
3. **Abstain** when the listener has no plays yet or two or more artists
   tie for the monthly lead.
4. A call is **correct** when the monthly leader is the year-end winner.

## Output

One row per month (`YYYY-MM`) with these columns:

| column               | meaning                                         |
|----------------------|-------------------------------------------------|
| `month`              | `2025-01` … `2025-12`                           |
| `eligible_listeners` | listeners with a unique year-end winner         |
| `calls_made`         | eligible listeners with a unique monthly leader |
| `correct_calls`      | calls that match the year-end winner            |
| `abstentions`        | `eligible_listeners − calls_made`               |
| `accuracy_pct`       | `100 × correct_calls / calls_made` to 1 decimal place; blank if no calls |

The terminal summary prints the same table and splits abstentions into
no plays yet and tie.
When December has scored calls, accuracy is 100% by construction. The December leader and the year-end winner use the same input plays.

---

## Real-data pilot: ListenBrainz (one Spark-dump member)

This pilot runs the unchanged `monthly_leader.py` on real listens from the
official public ListenBrainz dumps. The dumps are CC0 and served from
`data.metabrainz.org`. It validates the pipeline end to end. **It does not answer
the question yet** (see Limitations).

### Source and retrieval method

- Dump: `fullexport/listenbrainz-dump-2789-20261115-000003-full/`
  `listenbrainz-spark-dump-2789-20261115-000003-full.tar`
  (262,961,530,880 bytes ≈ 245 GiB, an **uncompressed** tar, published sha256
  `f89bf556…c4206b7`).
- The mirror supports HTTP Range requests (`Accept-Ranges: bytes`, `206`
  responses). Because the tar is uncompressed, every member can be reached with
  byte ranges alone. `scripts/listenbrainz_fetch.py list` walks the 512-byte
  tar headers, and `fetch` re-reads one member's header, checks its name and
  size, then downloads exactly that member and checks the `PAR1` magic bytes at
  both ends.
- The archive has about 1,500 Parquet members of up to about 200 MB each. They
  are ordered by time and **partitioned by UTC calendar month**: no member
  crosses a month boundary, and each month's last member is smaller. One member
  holds about 1–2 days of listens.
  Quirk: a listen at exactly `YYYY-MM-01 00:00:00` is stored in the previous
  month's partition. The importer still assigns it by UTC timestamp.
- Pilot member: `1227.parquet`, header at byte 204556627968, 40,869,847 bytes,
  sha256 `ee1396663b81f5999945ce4a92696e1e1c4906eec4c123226032e108b1e0fea8`.
  It is the last March 2025 partition. It was picked because the experiment
  calls out March, and it is small. It holds 465,432 listens from 13,500 users,
  spanning `2025-03-31 13:56:53` to `2025-04-01 00:00:00` UTC.
- Spark schema columns used: `listened_at` (naive timestamp holding UTC wall
  time, which matches the UTC-midnight partition edges), `user_id` (numeric; the
  Spark table has no usernames), `artist_credit_mbids`, `artist_name`.

### Reproduce

```sh
# 1. fetch one member (~41 MB, a few seconds) into git-ignored data/raw/
python3.12 scripts/listenbrainz_fetch.py fetch \
  --member listenbrainz-spark-dump-2789-20261115-000003-full/1227.parquet \
  --header-offset 204556627968 --out data/raw/listenbrainz

# 2. import a 100-listener sample to the baseline schema (needs pyarrow)
python3.12 -m pip install -r requirements-pilot.txt   # if pyarrow is missing
python3.12 scripts/import_listenbrainz.py data/raw/listenbrainz/1227.parquet \
  --year 2025 --sample-size 100 \
  --output data/private/listenbrainz_pilot_2025.csv \
  --summary results/listenbrainz_pilot_2025_import_summary.json

# 3. run the unchanged baseline
python3.12 monthly_leader.py data/private/listenbrainz_pilot_2025.csv \
  --year 2025 --output results/listenbrainz_pilot_2025_monthly.csv

# tests (importer tests skip if pyarrow is absent)
python3.12 -m unittest -v
```

To find other members, walk the headers from a known one, for example
`scripts/listenbrainz_fetch.py list --start 204556627968 --max 20`. Each step
is one small request, and a full walk takes about 45 minutes.

### Import rules

- **Year filter:** keep listens whose UTC `listened_at` falls in `--year`.
- **Sampling (by listener, not event):** the candidates are all `user_id`s with at
  least one listen in the year inside the member. They are ranked by
  `sha256("wrapped-stress-test-pilot-v1:<user_id>")` and the first 100 are kept,
  with **every** in-year listen they have in the member. The result is
  deterministic and does not depend on row order.
- **Pseudonyms:** `listener_id = "lb_" + first 12 hex chars` of that hash. Raw
  `user_id`s are never written.
- **Artist IDs:** when `artist_credit_mbids` is present and every entry is a
  valid UUID, the artist is `mb:<first MBID in the credit>`. These IDs come from
  ListenBrainz's MusicBrainz mapping.
- **Multiple artist credits:** each listen counts once, for the **first
  credited artist** only. Other credited artists get nothing, so each row stays
  one play.
- **Fallback:** an unmapped listen uses `name:<artist_name, casefolded,
  whitespace-collapsed>`. Multi-artist name strings such as "A feat. B" are not
  split. The same artist can appear under both an `mb:` key and a `name:` key,
  which splits its count.
- **Dropped rows:** listens with neither a usable MBID nor a non-blank name.
  Exact duplicate rows are kept, since each row is one logged play, and counted.

### Pilot results (member 1227, 100 listeners)

| measure | value |
|---|---|
| sampled listeners / candidates | 100 / 13,500 |
| plays imported | 3,662 (dropped: 0; exact duplicates kept: 76) |
| artist key | 83.0% MBID (2,499 single-credit + 542 multi-credit), 17.0% name fallback (621) |
| coverage | 1 UTC day: 2025-03-31 13:56:56 → 23:59:29 UTC (~10 h) |
| plays per listener | min 1, median 14, max 591 |
| year-end tie exclusions | 30 of 100 (6 of them had ≤3 plays) |
| eligible listeners | 70 |
| Jan, Feb | 0 calls (70 abstain, no plays yet), accuracy blank |
| Mar through Dec | 70 calls, 70 correct, 100.0% |

In March, the baseline made 70 calls, and all 70 matched the winner computed from the supplied file. Every sampled play occurred on March 31, so the March and December rankings used the same plays. The result verifies the pipeline on real input. Estimating year-end accuracy requires a full-year backtest.

### Limitations

- **One member covers about 10 hours.** Members are month partitions, so any
  single member gives a degenerate result: months before its month have zero
  calls, and its month and every later month score 100%. This pilot tests the
  pipeline and data handling, not the hypothesis.
- **Full-year cost:** all 2025 listens for a listener sample need the 2025
  members `1186.parquet`–`1366.parquet`, plus `1185.parquet` for its single
  `2025-01-01 00:00:00` boundary. That is 182 members, about 31.6 GB by range
  fetch. The full 245 GiB archive is not needed.
- ListenBrainz shows only what users chose to submit: some scrobble from one
  device or app, and history imports can be partial. Treat each log as a sample
  of someone's listening, not the full record. Sparse listeners inflate
  year-end ties.
- MBID mapping covers about 83% of rows here. Unmapped rows fall back to names,
  which can split one artist across keys. First-credited-artist attribution
  undercounts featured artists.
- The pilot uses one dump snapshot (2026-11-15). Later dumps can change the
  mapping and member layout, including offsets.
- `.gitignore` excludes `data/raw/`, `data/private/`, `results/`, `*.parquet`
  and `*.tar`, so usernames, raw files and listener-level outputs stay
  untracked.
