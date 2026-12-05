# Bridge page: optional data files

The "Reconcile with Koinly" page (`/reports/bridge?year=2025-26`) reads two optional JSON files from
the desk data folder (the folder that holds the desk's own records). Both hold real figures, so
they are never committed to this repository. Both are keyed by tax year label (`"2025-26"`).
The page only reads them; it never writes or edits them, and it never edits a desk figure.

## `bridge-reference.json`

Koinly's figures as signed off, in US dollars, and the one rate used for the indicative pound
conversion. If the file or the year is missing, the page says "Koinly reference not loaded" and
shows the desk side alone.

```json
{
  "<tax year label>": {
    "koinly_usd": {
      "capital_gains": "<decimal string>",
      "income": "<decimal string>",
      "costs": "<decimal string>",
      "other_gains": "<decimal string>",
      "gifts": "<decimal string>"
    },
    "net_usd": "<decimal string, optional>",
    "gbp_per_usd": "<decimal string: pounds per one US dollar>",
    "rate_label": "<text: the rate's source and date>",
    "signed_off": "<text, optional: who signed off and when>"
  }
}
```

## `bridge-whatif.json`

Pound effects computed elsewhere from isolated what-if copies, keyed by bridge line id (the ids
are in `src/bittytax/web/bridge_config.py`, for example `d-lp` or `d-cookie-lockups`). Each effect is the ruled desk
minus the live desk, measured on its own against the live desk. A line without an entry shows
"£ effect: not yet run".

```json
{
  "<tax year label>": {
    "<line id>": {
      "effects": {"<tile>": "<decimal string>", "<another tile>": "<decimal string>"},
      "row_count": "<integer>",
      "status": "<text: \"confirmed\" only once Tilly and Mark confirm>",
      "who": "<text: who ruled it>",
      "source": "<text: how the effect was computed>"
    }
  }
}
```

Tiles are `capital_gains`, `income`, `costs`, `other_gains` and `gifts`. A line can carry one
tile or several, for example income and capital gains. The older form, a single `effect_gbp`
with an optional `tile`, still works; an effect with no tile is listed but left out of the
sums. An optional `parts` list, `[{"label": "<text>", "effect_gbp": "<decimal string>"}]`,
shows a breakdown under the line (for example one amount per venue); it is display only and
the sums use `effects`.

Section F shows, per tile:

- **Unexplained remainder**: Koinly in indicative pounds minus the live desk. Nothing is taken
  off. It needs `bridge-reference.json`; until then it reads "cannot be calculated yet".
- **Effect of rulings, live desk to ruled desk** (headed "Improvements on Koinly, for Mark to decide" for 2024-25 and 2025-26): each loaded effect, the sum per tile, and
  "Koinly minus ruled desk (indicative) = remainder minus sum of effects".
- Under Costs, the three desk fee sub-lines (fees on disposals, network fees on transfers,
  income and futures expenses), each with the remainder as it would read without that sub-line.
  Display only.

## `bridge-notes.json`

Optional local wording for any bridge line, keyed by line id. Use it for wording that quotes
real figures, which must stay out of the repository; the repository keeps a neutral
placeholder. Entries under a tax year label apply to that year only; line ids at the top level
apply to every year, and a year entry wins. Each field is optional and replaces the line's own
value when present. The verdict always stays blank; this file cannot set it.

```json
{
  "<tax year label>": {
    "<line id>": {
      "text": "<text: replaces the line's note>",
      "hmrc_ref": "<text: replaces the HMRC ref cell>",
      "status": "<text, for example \"confirmed: false\">",
      "who": "<text: who ruled it>"
    }
  },
  "<line id>": {"text": "<text>"}
}
```

## Section C sets

Section C shows two sets side by side, count and value only, with no pound effect:

- **Rows with no confirmed tag and a value** (primary): rows still typed `_Needs-Review` with a
  sell asset and a sell value above £0, in the tax year by Europe/London date. This is the rule
  the what-if runs use. Rows with no value are left out and counted separately.
- **Needs-your-tag queue** (secondary): the desk's Review queue, that is untagged Withdrawals
  and outgoing `_Needs-Review` rows with no tag, less own-wallet pairs, by UTC date.

When the counts differ, a one-line reason is shown. They are never forced to match.
## Koinly-mirror basis

For the two years Mark signed off in Koinly — 2024-25 and 2025-26 — the desk shows a mirror of
Koinly's own row results beside the Koinly tiles as signed off. It is off for 2026-27 and every
later year. The mirror changes no desk record, figure or export: it only reads Koinly's exports
and displays what they say.

Put the Koinly export pack in `koinly-mirror/<year label>` inside the desk data folder, for
example `koinly-mirror/2025-26`. Three files are matched by the end of their name, and the
newest match in the folder is used:

- `transaction_history.csv` — the transaction history export.
- `capital_gains_report.csv` — the capital gains report.
- `income_report.csv` — the income report (optional).

The five tiles are built in US dollars as follows:

- **Capital gains** — the sum of every `Gain / loss` in the capital gains report, including
  Koinly's "External gain" rows when its "treat other gains as capital gains" setting is on.
- **Other gains** — only the "External gain" rows from that report.
- **Income** — the sum of `Value (USD)` in the income report. Without an income report, rows in
  the history tagged Reward, Lending interest, Airdrop, Other income, Mining or Salary are used.
- **Costs** — rows tagged Cost or Other fee (their `Net Value (USD)`), plus `Fee Value (USD)` on
  rows of type Transfer only.
- **Gifts** — rows tagged Gift, Donation, Lost or Stolen.

Changes made in Koinly after the export can be listed in `adjustments.json` in the same folder.
Each item has four fields: `label` (what changed), `usd` (the amount in US dollars), `tiles` (the
tile keys it applies to) and `source` (where it came from). Two optional fields give the date to
convert at: `date` (one day) or `rows` (a list of `{"date": ..., "usd": ...}` parts that add up to
`usd`). For example:

```json
[{"label": "Fee re-tagged in Koinly", "usd": "-12.50", "tiles": ["costs"], "source": "Koinly 2025-06", "date": "2025-06-14"}]
```

Each row in `rows` uses its own date. A row that only has a period-end date (for example one
aggregated line for a period) keeps that date and adds `"approximate": true`; its pounds are
listed as approximate on the bridge page, the tile banner and the notes. A row with no date is
left out of the pounds and reported, never guessed. If the rows do not add up to `usd` (to the
cent), the bridge page says so.

```json
{"label": "Fees imported", "usd": "-30", "tiles": ["other_gains"], "source": "Koinly import",
 "rows": [{"date": "2025-10-09", "usd": "-10"}, {"date": "2026-03-15", "usd": "-20", "approximate": true}]}
```

An item with no date at all cannot be converted at a daily rate. It falls back to the one-rate figure for
the year and is flagged as undated on the tile banner, the bridge page and the notes.

The rulings list is shown as "Improvements on Koinly, for Mark to decide". Those items are
applied to no figure; Mark decides each one. For 2024-25 and 2025-26 the list includes one decided
line: Mark decided on 5 December 2026 to follow Koinly and keep the futures and other gains in
the SA108 crypto capital gains boxes, so the 1 December rule (SA100 box 17) is not applied to
those two years. The decision, his words and the date are recorded under
`desk_review.futures.koinly_basis_decision` in the 2024-25 and 2025-26 rule files. The 2026-27
rule is unchanged. Line statuses that used to read "accountant to
confirm" now read "Mark to decide".

### Pounds: Bank of England daily rate

Every pound figure that matches Koinly (tiles, downloads, SA108 and TR3 boxes, PDFs, the complete
report, the accountant pack and the bridge mirror table) converts each row at the Bank of England
daily spot rate, US dollar into sterling (series XUDLUSS), for the row's own date, then sums the
pounds. A weekend or bank holiday takes the previous business day's rate (up to 7 days back). A
row with no rate in that window is left out of the pounds and reported (days, row count and US
dollars); it is never guessed. Dates used: Date Sold for capital gains rows (proceeds, cost and
gain), Date for income and history rows and transfer fees.

The rates are a file of `date,rate` lines (GBP per US$1, which is 1 divided by XUDLUSS). The desk
setting `usd_gbp_rates_csv` in `desk-settings.json` names the file; with no setting, the bundled
`config/rates/boe-xudluss-usd-gbp.csv` is used (BoE series XUDLUSS, 2024-04-02 to 2026-04-02,
checked against a fresh BoE download on 2026-12-05). The source is cited in the file's header and
on each output. The one-rate-per-year figure in `bridge-reference.json` stays only as a
cross-check line. The "Koinly as signed off" comparison in the bridge page remains US dollars at
that one indicative rate.

### 30-day matches: cost at the buy-back date's rate

Improvement on Koinly decided by Mark, 5 Dec 2026 (09:00 UK): "Use the buy-back date rate for the
cost on 30-day matches, even though it raises my gains a little." For 2024-25 and 2025-26, capital
gains rows whose Koinly Notes start "Bnb rule pool" convert their cost at the Bank of England rate
for Date Acquired (same seven-day look-back). Proceeds, and same-day and section 104 rows, keep the
sale-date rate. The row's gain is Koinly's gain at the sale-date rate less the change in cost.
Every output that changes (tiles, downloads, SA108 boxes 13.3 to 13.5, the report pack) carries
that label, the count of rows and the change in pounds. A buy-back date with no rate keeps the
sale-date rate and is listed. The decision is recorded as `desk_review.buyback_cost_rate` in the
2024-25 and 2025-26 rule files; 2026-27 is unchanged.

### Tax-year tiles for mirror years

For 2024-25 and 2025-26, when the mirror pack is loaded, the five tiles on the tax year page
show the Koinly-matching figures, labelled "Koinly-matching". They are the mirror figures in
US dollars, shown in pounds at the Bank of England daily rate per row, with the dollar figure
and the one-rate cross-check beneath. With no rates file the tiles show dollars. Without a pack the tiles show the desk
engine as before, as they do for 2026-27 and every other period. Only the five tiles change:
the chart, report downloads, "Mark as done" snapshots and exports still use the desk engine, and
the tiles link to the bridge page.

### Downloads and the accountant pack for mirror years

For a whole 2024-25 or 2025-26 tax year with the mirror pack and the rates loaded, these outputs
use the Koinly-matching figures and say "Koinly-matching (from Koinly exports), not the desk
engine": the capital gains, income, other gains, gifts and expenses reports (CSV and XLSX), the
HMRC summary PDF, the complete report (page, PDF and CSV), and in the accountant pack
`report.html`, `report.pdf`, `disposals.csv`, `income.csv`, `sa108.csv`, `cover.txt`,
`awaiting-tax-review.txt` and those reports under `reports/`.

- SA108 boxes 13.1 to 13.5 come from the Koinly capital gains rows. A disposal is one sale
  time, asset and wallet, and its rows are netted before box 13.4 or 13.5. A capital-gains
  adjustment adds to box 13.4 if positive or 13.5 if negative; it does not change the count,
  proceeds or costs. Box 54 records the daily-rate method.
- Left blank, with the reason shown: boxes 13.7 and 13.8 (no Real Time Transaction data), 45
  and 47 (losses brought and carried forward are not in the exports), 53 (the exports do not
  say whether a value was estimated) and TR3 box 18 (the exports do not separate income
  expenses). Box 13.6 keeps the desk's claim code. TR3 box 17 is the Koinly income report.
- As in Koinly, capital gains include its external (other) gains.
- Still the desk engine, and marked so: holdings, highest balance, buy and sell, ledger
  balance, transactions and balances per wallet, plus the pack's method statement, disposal
  schedule, pool snapshots, income schedule, reconciliation, missing-cost, known-gaps, ledgers
  and health files, the chart, the Koinly comparison and the enquiry bundle.

### Tax report, Ready to file and Mark as done for mirror years

Mark decided on 5 Dec 2026 (09:01 UK): "Yes, switch the on-screen report, ready-to-file
checklist and Mark as done to the Koinly-matching figures too." For 2024-25 and 2025-26 with the
mirror pack and rates loaded:

- The tax report page (`/report`) and the printable pack (`/report/pack`, PDF) show the
  Koinly-matching summary, SA108 boxes, disposals and income, with the same label and notes as
  the downloads. The tax estimate and rate split are not shown on this basis (the Koinly exports
  have none); the section 104 pools stay on the desk engine and are marked so.
- Ready to file compares the Koinly-matching SA108 boxes with any uploaded Koinly report and
  shows the label, boxes 13.1 to 13.5 and TR3 box 17. Row checks (missing cost, transfers,
  tags) still read the desk records.
- Mark as done saves the five Koinly-matching tile totals in the snapshot.

2026-27 and later stay on the desk engine.
