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
are in `src/bittytax/web/bridge_config.py`, for example `d-lp`). A line without an entry shows
"£ effect: not yet run".

```json
{
  "<tax year label>": {
    "<line id>": {
      "effect_gbp": "<decimal string>",
      "tile": "<optional: capital_gains | income | costs | other_gains | gifts>",
      "row_count": "<integer>",
      "status": "<text: \"confirmed\" only once Tilly and Mark confirm>",
      "who": "<text: who ruled it>",
      "source": "<text: how the effect was computed>"
    }
  }
}
```

The unexplained remainder (section F) is Koinly in indicative pounds minus the desk, per tile,
less the effects whose `tile` is set. It shows "cannot be calculated yet" until both files are
loaded.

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
