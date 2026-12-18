# Wrapped Stress Test

**Question:** if we pick a listener's leading artist at the end of each month,
how often does that artist finish the calendar year at #1?

This repo currently holds the first runnable baseline: a standard-library
Python 3.12 script that answers the question for any play log. (Real data,
a trained model and a frontend come later.)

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
December always scores 100% by construction, because December's cumulative
count is the full year.
