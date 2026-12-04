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
- **Effect of rulings, live desk to ruled desk**: each loaded effect, the sum per tile, and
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
