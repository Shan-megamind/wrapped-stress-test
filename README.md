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

---

## First full-year backtest: Last.fm 1K, 2008

### Data

- **Source:** the *Last.fm 1K* listening dataset (Ò. Celma, 2010), collected
  from the [Last.fm](https://www.last.fm) API (`user.getRecentTracks`).
  It is archived on Zenodo as part of the "lastfm Music Recommendation Dataset":
  <https://zenodo.org/records/6090214> (`lastfm-dataset-1K.tar.gz`).
- **License:** non-commercial use only, distributed with Last.fm's permission
  (see the dataset's `README.txt` and the [Last.fm API terms](https://www.last.fm/api/tos)).
  The raw files must not be redistributed from this repo.
- **Placement:** extract to `data/raw/lastfm-dataset-1K/`. The event file is
  `userid-timestamp-artid-artname-traid-traname.tsv`: 2.5 GB, 19,150,868 lines,
  MD5 `64747b21563e3d2aa95751e0ddc46b68` (checked against the dataset README).
- **Format:** headerless TSV with
  `userid, timestamp (ISO 8601 UTC, "Z"), artist MBID, artist name, track MBID, track name`.

### Reproduce

```sh
# 1. convert 2008 plays to the baseline schema (stdlib only, ~30 s)
python3.12 scripts/import_lastfm1k.py \
  data/raw/lastfm-dataset-1K/userid-timestamp-artid-artname-traid-traname.tsv \
  --year 2008 --output data/private/lastfm1k_2008.csv \
  --summary results/lastfm1k_2008_import_summary.json

# 2. monthly backtest with the unchanged baseline (~25 s, ~1.5 GB RAM)
python3.12 monthly_leader.py data/private/lastfm1k_2008.csv \
  --year 2008 --output results/lastfm1k_2008_monthly.csv

# 3. March broken down by plays logged Jan 1 - Mar 31
python3.12 scripts/month_breakdown.py data/private/lastfm1k_2008.csv \
  --year 2008 --month 3 --output results/lastfm1k_2008_march_by_plays.csv

python3.12 -m unittest -v
```

### Import rules (`scripts/import_lastfm1k.py`)

- **Parsing:** lines are split on tabs only, with no CSV quoting, because track
  names contain quotes. A line needs exactly 6 fields, a non-empty user ID and
  a `YYYY-MM-DDTHH:MM:SSZ` timestamp. Otherwise it is skipped and counted.
- **Year:** only plays whose UTC timestamp falls in `--year` are written.
- **listener_id:** the dataset's own pseudonymous user ID (`user_000001` …).
- **artist:** `mb:<artist MBID>` when the MBID field is a valid UUID. Otherwise
  the fallback is `name:<artist name, casefolded, whitespace collapsed>`. Rows
  with neither are skipped. Names are not matched to MBIDs, so an artist logged
  sometimes with and sometimes without an MBID is split into two keys.
- **Track fields:** ignored.

### Data checks (2008)

| check | value |
|---|---|
| lines read / skipped | 19,150,868 / **0** (all 6 fields, all timestamps valid, none without an artist) |
| 2008 plays written | 5,929,147 (other years: 13,221,721, including one 2010 and one 2013 timestamp, both past the documented May 2009 cutoff) |
| months with plays | **12 of 12** (429,809 in Feb to 530,230 in Oct) |
| artist key | 96.68% MBID (5,732,538), 3.32% name fallback (196,609) |
| fallback names that also appear with an MBID | 5 names, 150 rows (possible splits) |
| listeners with 2008 plays | **834** |
| …with plays in Q1 / Q4 / **both Q1 and Q4** | 640 / 721 / **563** |
| listeners active in all 12 months | 361 (62 were active in only one month) |

Sparse listeners stay in. Activity in both Q1 and Q4 is reported as a coverage
check only and does not affect eligibility.

### Results

Year-end ties: **32** of the 834 listeners were tied for #1 and are excluded.
Their 2008 play counts range from 2 to 5,684 (median 246). That leaves **802
eligible listeners** in every month.

| month | eligible | calls | correct | abstain (no plays / tie) | accuracy |
|---|---|---|---|---|---|
| 2008-01 | 802 | 514 | 142 | 288 (249 / 39) | 27.6% |
| 2008-02 | 802 | 555 | 189 | 247 (214 / 33) | 34.1% |
| 2008-03 | 802 | 601 | 265 | 201 (185 / 16) | 44.1% |
| 2008-04 | 802 | 626 | 320 | 176 (158 / 18) | 51.1% |
| 2008-05 | 802 | 651 | 375 | 151 (130 / 21) | 57.6% |
| 2008-06 | 802 | 671 | 444 | 131 (111 / 20) | 66.2% |
| 2008-07 | 802 | 697 | 486 | 105 (94 / 11) | 69.7% |
| 2008-08 | 802 | 710 | 524 | 92 (75 / 17) | 73.8% |
| 2008-09 | 802 | 735 | 576 | 67 (53 / 14) | 78.4% |
| 2008-10 | 802 | 763 | 630 | 39 (33 / 6) | 82.6% |
| 2008-11 | 802 | 776 | 701 | 26 (20 / 6) | 90.3% |
| 2008-12 | 802 | 802 | 802 | 0 | 100.0% (by construction) |

**March 2008:** 802 eligible listeners, 601 calls, 265 correct.
Accuracy is 265/601 = **44.1%** and coverage (calls ÷ eligible) is
601/802 = **74.9%**.

March by plays logged January 1 through March 31. The bucket edges were fixed
in advance at powers of ten:

| plays through March | eligible | calls | correct | no plays | tie | accuracy | coverage |
|---|---|---|---|---|---|---|---|
| 0 | 185 | 0 | 0 | 185 | 0 | — (0/0) | 0.0% (0/185) |
| 1–9 | 8 | 7 | 3 | 0 | 1 | 42.9% (3/7) | 87.5% (7/8) |
| 10–99 | 39 | 34 | 14 | 0 | 5 | 41.2% (14/34) | 87.2% (34/39) |
| 100–999 | 199 | 194 | 89 | 0 | 5 | 45.9% (89/194) | 97.5% (194/199) |
| 1,000–9,999 | 357 | 352 | 153 | 0 | 5 | 43.5% (153/352) | 98.6% (352/357) |
| 10,000+ | 14 | 14 | 6 | 0 | 0 | 42.9% (6/14) | 100.0% (14/14) |
| **all eligible** | **802** | **601** | **265** | **185** | **16** | **44.1%** | **74.9%** |

Accuracy stays at roughly 41–46% in every group that has calls, so listening
volume through March barely changes how often the leader holds. Volume does
change coverage: listeners with no plays yet are the main source of
abstentions. Small groups (1–9 plays: 8 listeners; 10,000+: 14) are noisy.

### Limitations

- **One cohort of ~1,000 self-selected Last.fm users,** collected in 2009 and
  skewed toward heavy, tech-savvy listeners. It is not representative of a
  modern streaming audience.
- **Scrobbles are not all listening.** Plays only appear when a player
  submitted them. Gaps such as a listener with no plays before April can mean
  they joined Last.fm later, stopped scrobbling, or switched devices, not that
  they stopped listening. Nothing here can tell those apart.
- **The 2008 calendar year is complete** in the file (the collection ran until
  May 5, 2009), but each user's history covers only their own scrobbling
  period.
- **Artist identity:** 3.3% of rows lack an MBID and fall back to a normalized
  name. Names are not reconciled with MBIDs. Each scrobble counts once, for the
  single artist Last.fm recorded, so featured artists are not credited.
- **December is 100% by construction,** because December's cumulative count is
  the full year.
- **Timestamps:** taken as given. The file has a few out-of-range ones (2010,
  2013), but none affect 2008.
- **Not tracked by Git:** the raw dataset (`data/raw/`), the converted
  listener-level CSV (`data/private/`) and all outputs (`results/`).
