# Change Log
## [Unreleased]
Important:-

CryptoCompare has been deprecated due to removal of the API free tier. You can still retrieve historic prices which have been cached.

The price data cache format has been updated to correctly distinguish assets that share the same ticker symbol. Existing cached prices are automatically promoted to the new format during initialization on the next run. After upgrading, please check the Price Data appendix in your tax report to confirm that the correct token has been chosen for each of your assets.

The new `price_via_btc` config option may not exist in your config file. If it is missing, BittyTax keeps the legacy BTC-intermediate behaviour for backward compatibility. Add `price_via_btc: False` to your config if you want historic prices to use direct local currency lookups.

### Added
- Local web desk: the tax reports page is laid out as a tax year overview: a year title with a dropdown, status pill, date range, transaction count and filing deadline card; a checklist grouped by category with expandable rows; a figures grid for capital gains, income, costs and expenses, other gains, and gifts, donations and lost assets; a capital gains by month bar chart from April to March with gains in green and losses in red; report rows with PDF, CSV and XLS links to the existing exports; file-your-return cards; and Mark as done. The shared sidebar shows Dashboard, Tax reports, Wallets, Transactions and Settings first, with the other pages under More pages, a Desk settings button and a Feedback button in the top bar. A missing figure shows an em dash. Presentation only; the tax figures are unchanged. Tests use made-up data only.
- Local web desk: the complete tax report is a page and a PDF or CSV, in Koinly Complete-report order: SA108 boxes and TR3 income first, then capital gains disposals by asset, income by type, other gains kept separate, end-of-year holdings, and the valuation method. Figures come from the existing desk reports. The needs-your-tag queue also shows a linked out-and-back pair when withdrawals and deposits of the same asset and the same total amount pass between the same wallet and the same counterparty within about 45 days. The pair is for review only. Existing income tags stay as imported, and the tax treatment is not changed. Tests use made-up data only.
- Local web desk: Tilly's 1 Dec 2026 rules, approved by Mark the same day, are recorded for 2024/25, 2025/26 and 2026/27 (2026/27 stays an unconfirmed stub). Own-wallet withdrawals are auto-paired by asset, amount, fee tolerance, time window and transaction hash; unpaired untagged withdrawals go on a needs-your-tag queue linked from Ready to file, and the year's figures are shown as provisional. Only the network fee on a transfer is a disposal. Futures on an unrecognised exchange, including a Koinly other-gains futures or margin result settled in USDT, go in SA100 TR3 box 17 and are ring-fenced; a per-exchange recognised flag defaults to unrecognised with a warning. USD amounts use the Bank of England daily spot rate XUDLUSS on the transaction date, or the previous business day, recorded in the year bundle and on SA108 box 54. Same-day slices of one disposal are still netted before the result goes in box 13.4 or 13.5. The comparison reader no longer drops Koinly other-gains rows when building box 17. Tests use made-up data only.
- Local web desk: a Koinly income or other-gains row uses the fiat value (Value, Net value or Gain), not the token amount, so the token quantity no longer inflates TR3 box 17. The tax figures are unchanged.
- Local web desk: the Koinly comparison page can show all, unmatched or unexplained rows, with unmatched counts in each section heading. Totals and CSV or PDF exports stay complete. The tax figures are unchanged.
- Local web desk: a Koinly USD amount with no pound figure is labelled no FX rate, not missing price, when there is no USD to GBP rate for that day. An optional local CSV of daily rates can be set on the pricing form; the default is unchanged, no rate source is chosen for you, and the tax figures are unchanged.
- Local web desk: Koinly capital-gains lots are added together by asset and day before the comparison, so unmatched leftover lots no longer appear as Koinly-only rows. The tax figures are unchanged.
- Local web desk: a year with uploaded Koinly reports reuses one report bundle for the checklist and the comparison. Koinly rows are matched by asset and day, and the comparison is kept until the ledger or those reports change. Heavy years run one at a time, and the calculating page shows that year's step, the time so far, and a percentage when one is known. The comparison figures stay the same. The speed check uses made-up Koinly files only.
- Local web desk: a large ledger imports and calculates without freezing the other pages. Transfer matching uses an asset and time index, rule files are read once, and one pool is shared by the years that use the same records. The totals and the matched pairs stay the same. A large ledger shows a page that reloads while the year is calculated, and a closed browser is ignored. The speed check uses made-up Koinly files only.
- Local web desk: the home page has period tabs for 1M, 1Y, YTD, the current UK tax year and All. Tiles show the section 104 cost, unrealised gains, realised gains and income, with an allocation chart, top movers over 24h and 7d, and a holdings table (asset, balance, GBP value, cost basis, gain or loss, and 24h). An as-at date, search and sortable columns are on the table. Current prices are cached and refresh only when asked. Nothing fetches a price in the background. Loss harvesting is read-only and places no orders. It shows the balance, price, value, section 104 cost, potential gain or loss, and an amount to sell. It warns that same-day matching (section 105) and the 30-day bed and breakfast rule (section 106A) apply across all wallets and across 5 April, that a buy-back through a spouse is not matched but section 58 and section 16A may still deny the loss, that each token has its own pool, and that an unclear wrapped or bridged variant is treated as the same token for the warning. Brought-forward losses only reduce gains down to the annual exempt amount. The four-year claim deadline is shown. Futures losses do not offset capital gains. Losses on disposals to connected persons are ring-fenced. Acquisitions already inside the 30-day window are listed. NFTs are grouped by collection, with the count, floor price, value, cost and gain, and No price where the price is unknown. The accountant pack is one zip for a year: the reports, the ledgers, the Koinly comparison, the settings, the rule file with each rule marked confirmed or unconfirmed, and the audit log. The enquiry bundle is one dated zip per tax year, stored in the local data directory, with a manifest of SHA-256 digests for the transaction history, source imports, prices and their sources, FX rates, review decisions, overrides, the audit log, the reports and the comparison. A note says to keep it for 12 years. The offshore time limit is an ACCOUNTANT item. Verify re-checks the digests. Nothing writes to Koinly.
- Local web desk: a tax reports page for each year from 2019/20, with the current year marked Ongoing and a custom period. Mark as done stores the figures with a time, and a later change returns the year to In progress. The page reuses Ready to file, shows capital gains, other gains, income, costs and gifts, a capital-gains-by-month chart, previous snapshots and the 31 January filing deadline. Downloads cover capital gains (same-day, 30-day and section 104, with SA108 totals), income by tag and TR3 box, other gains kept out of capital gains, gifts with lost and stolen tokens listed as not disposed, and beginning and end of year holdings with the section 104 pool cost. Optional downloads cover an HMRC summary, a complete tax report, expenses, highest balance, buy and sell, a ledger, balances per wallet, and the transaction history kept as the enquiry record. PDFs use a pure-Python writer. A negligible-value claim covers the whole section 104 pool and is flagged for the accountant. The capital loss ledger uses this year's losses first and brought-forward losses only down to the annual exempt amount, warns about the four-year claim deadline, and keeps a connected-person loss with that person. Futures and miscellaneous losses stay in four buckets and never offset capital gains. The £1,000 allowance test uses gross receipts and is not elected. A Koinly report export is converted from USD to GBP on each row's date, with the rate shown. The comparison lists matched, desk-only and Koinly-only rows and value differences, with a reason where one is known, and year totals for each SA108 and TR3 box. The comparison exports as CSV and PDF. A year is Ready only when every difference is explained or accepted. Unconfirmed rules are labelled on every report. Nothing writes to Koinly.
- Local web desk: historical GBP prices for rows with no fiat value. The source order is configurable and falls back through the calculator's price sources. Each price is cached with its source, time, and net value source, shown on the row and filtered as net value source. A custom GBP price overrides every source. An untrusted or low-liquidity token with no reliable price is a warning, not a guess. A USD price is converted to GBP on the transaction date and labelled as such. Settings has General, Tax rules, Transactions, and Display. General holds the base currency (GBP; a USD Koinly file is converted in the comparison), the UK home country, the fixed 6 April tax-year start, the time zone, en-GB, a lock date, the dust threshold, the report-cover name and UTR, and reset behind the word RESET after a backup. Tax rules has Recalculate, income switches for airdrops, forks, mining, and rewards, cashback at nil or market value, and HMRC share pooling for individuals only. Treat other gains as capital gains is a Koinly comparison display and is not part of SA108. Each switch is shown per tax year as confirmed or unconfirmed. Transactions keeps the rules, spam list, custom prices, and the source order. Display holds the number format, the time format, and compact small amounts. Every settings change is logged with the old value, the new value, and the time. A tax-affecting change marks reports stale until Recalculate. Nothing writes to Koinly.
- Local web desk: a Wallets page lists each wallet with its value, transaction count and status, sorted by date added, with 10, 25, 50 or 100 rows per page. Sync all and Add start a read-only sync or a new wallet. An exchange can use a read-only API (Coinbase and KuCoin), a file import through the exchange check, or be left until later. A blockchain wallet takes a public address and can be added on several EVM chains at once: Ethereum, Arbitrum, Base, Optimism, Polygon, BNB Chain, Robinhood Chain (chain id 4663), Solana and Bitcoin. API keys stay in the data directory or the operating-system key store, mode 0600, and are not shown again. A key that can trade or withdraw is refused. Synced rows wait on Review, and rows the Koinly import does not already have wait on Missed by Koinly. Gas is a fee on the outgoing row. A movement between the owner's wallets is a transfer. Bridge, Morpho, liquidity-pool and vault calls stay in review with an unconfirmed suggested tag. Each wallet can be synced, reconnected, imported or hidden after confirmation. A balance that does not match the chain or the exchange is a Ready to file warning. Nothing is written to Koinly.
- Local web desk: a transactions workspace over every imported row. Filters cover wallet, asset, type, tag, manual rows, warnings and date, with a UTC or UK-time clock and UK tax-year picks from 6 April to 5 April. Further filters cover amount, value, fee, gain, description, wallets, hash, contract, method, value source, issues, deleted, spam and the import. Rows are grouped by date. A row editor sets the tag, marks the row reviewed, and records a GBP override in an audit log. Manual deposits, withdrawals, trades and transfers get an M badge. Bulk actions tag, mark spam, soft-delete, restore and aggregate, and a CSV or spreadsheet edit shows a diff before it is applied. Warnings are listed and counted on Ready to file. A dust threshold hides tiny rows. The tag set for each tax year ships unconfirmed, with a source for every rule, and does not change filed figures until that file says confirmed. Settings can rename an asset for one source, list spam tokens, and import a custom GBP price. Nothing writes to Koinly.
- Local web desk: Coinbase, KuCoin and Revolut X transaction history can be checked against the imported Koinly rows for one exchange and tax year. The Imports page takes the CSV. An unknown header is reported. The comparison lists rows the exchange has and Koinly lacks, rows Koinly has and the exchange lacks, and amount or fee mismatches. Each row links to an existing desk page, and the counts are an Exchange gaps item on Ready to file. A row whose type is not recognised waits on Review. Nothing writes to Koinly. An exchange row enters the tax report only after it is accepted on Review.
- Local web desk: a Ready to file page for one tax year. It lists missing cost, unmatched and low-confidence transfers, DeFi and allocation rows still with the accountant, unconfirmed rules by name, Koinly differences above a threshold (default one pound), unclaimed losses near or past the four-year deadline, negligible-value claims and refunds awaiting a decision, and known gaps as accepted gaps. The year is Ready, Ready with accepted gaps, or Not ready. The page has a print view and a CSV download, and the accountant-pack cover names the status. Nothing writes to Koinly.
- Local web desk: the 28 Nov 2026 rule review is applied for 2024-25 and 2025-26. Sixteen settled rules are confirmed. The twenty-four changes cover DeFi tags, SA108 disposal grouping, the split-year estimate, unclaimed losses past their deadline, the £1,000 allowance, futures as miscellaneous income on SA100 TR3 boxes 17 and 18, allocation refunds, and negligible-value claims. Rebasing stays with the accountant. The 2026-27 files stay an unconfirmed stub. Nothing writes to Koinly.
- Local web desk: sterling valuation per event (GBP at the time, with the price and FX source, CRYPTO23000), a per-year Koinly reconciliation with named causes, a missing-cost report that does not set worth equal to cost, and disposal lines that show same-day, 30-day and section 104 matching. The 30-day window crosses 5 April. Also separate asset pools, fee treatment, box 13.1 beside the Koinly count, the 30 October 2024 split in the pack, loss claim deadlines, an income schedule, futures kept apart from SA108, a look-alike filter with restore, transfer and known-gap queues, manual allocation links, versioned overrides, and the accountant-pack sections. Nothing writes to Koinly.
- Local web desk: transaction pages keep a row cache, and the health count is cached by a hash of the records so the calculator is not run on every request. A benchmark builds 20,000 sample rows. Update desk shows the current branch and commit, runs `git pull --ff-only` and `pip install -e .` for that branch, and asks for a restart. It refuses when there are local changes. It does not switch branch or merge.
- Local web desk: from 1 February to 5 April the home page shows a card that can be dismissed. It lists the annual exempt amount remaining, unrealised losses by asset, and losses available. It says it is not advice. It does not suggest a trade.
- Local web desk: an accountant pack is one zip for a tax year. It holds the HTML and PDF report, disposals, income, holdings, and transactions CSVs, the SA108 figures, the review lists, data health, an audit summary, and a README. The figures stay AWAITING TAX REVIEW.
- Local web desk: Audit lists every logged change with who and when, and can undo the latest label change on a row. Encrypted backups of the data directory run on the first start of the day and before a bulk change. The key is `backup.key` (mode 0600) or is derived from `BITTYTAX_DESK_PASSWORD`. The saved desk password is only a hash. Retention is configurable.
- Local web desk: losses for each tax year use this year's losses first. Brought-forward losses reduce gains only down to the annual exempt amount from the rule file. SA108 boxes 45 and 47 are filled from that. An opening figure from before the first year is stored in the data directory.
- Local web desk: a DeFi tag is sent to the calculator only when that tag's rule-file entry has `confirmed: true`. For 2024-25 and 2025-26 the reviewed tags are confirmed, except rebasing, which stays with the accountant. The 2026-27 stub is unconfirmed, so its tags are not applied. DeFi shows what would change for a tag that is not confirmed. That preview is AWAITING TAX REVIEW.
- Local web desk: read-only imports for Solana (public JSON-RPC), Base and other EVM chains (an Etherscan-family explorer, including a custom chain by URL and chain id), KuCoin deposits, Coinbase Advanced Trade fills, and a Revolut CSV. Network tests use stand-ins. Keys stay in the data directory.
- Local web desk: a Koinly full export is labelled from `config/koinly_labels.yaml`. Listed labels such as staking, airdrop, lending interest, cost, gift, lost, an internal transfer, and a swap set a BittyTax type and, where the table says so, a DeFi tag. A label that is not in the table stays for review.
- Local web desk: Cost basis shows a balance timeline for each asset and names a likely gap (a missing deposit, an unmatched transfer, or a wallet that was not imported). The page only links to Import or Matches. It does not change the calculator.
- Local web desk: the transaction list can relabel, tag, mark as spam, ignore, or undo several rows at once. A rules page stores "when wallet, asset, description or type matches, set type or tag". Rules show a preview, run again on demand, and run on import. Each change is logged.
- Local web desk: withdrawals and deposits on the user's own wallets can be paired by asset, amount and a time window. A high score is matched automatically as a withdrawal and a deposit, which the calculator already treats as a transfer. Other pairs wait on a suggestion list with Accept, Reject and Unmatch. Each choice is appended to the log.
- Local web desk: each import stores a per-file report (rows parsed, rows skipped and why, unknown columns, date and number formats, duplicates in other files). Uploading the same bytes again adds nothing. A rejected file opens a parser-problem page that shows the row pattern with the values removed.
- Local web desk: `bittytax_web` or `python -m bittytax.web` serves a loopback UI for import, reclassification, review queues and a tax-year report. Figures come from the existing calculator. Uploads are kept unchanged.
- Local web desk: a health page, an SA108 summary, a printable report pack (PDF via the optional `pdf` extra), a Koinly comparison, a local price fill, a holdings home page, read-only Ethereum and Kraken import, DeFi tags, and a what-if sale that is not saved. Tax rules are per-year files, all unconfirmed, including a 2026-27 stub. API keys stay in the data directory.
- Local web desk: the browser layout is a local page named UK Crypto Tax Desk, with a sidebar, a tax-year switcher, a dark mode switch stored in the browser, holdings and a tax-year report, a transaction list that opens in a side panel, and an add-data page that recognises an export from its header. Plain-language lines for tax terms live in `src/bittytax/web/glossary.py` and are not advice. The calculator, the rule files, and the sign-in rules are unchanged.
- Local web desk: an optional password (`bittytax_web --set-password`, stored in the data directory) is required when the browser is not on this computer. Tailscale Serve can proxy the tailnet name to `127.0.0.1`. The server still refuses `0.0.0.0`. An explicit `--host` may be a Tailscale address in `100.64.0.0/10`.
- Conversion tool: `match_overrides` holds listed hashes unmatched and can force a transfer or an exchange before the other matchers. Both are written to the transfer summary. `bridges.<name>.same_asset_only` refuses a token-change in-leg on that route, so a missing receive stays a missing destination.
- Conversion tool: `receipt_tokens` (default empty) books a venue deposit as an exchange when the same hash receives the receipt asset. A deposit with no receipt leg stays on review.
- Conversion tool: a bridge with several in-legs takes the closest unused one whose amount fits. The same asset is preferred when both in-legs fit. A token change is an exchange and the same asset is a transfer.
- Conversion tool: `allocations` holds a stablecoin payment to a listed payee as a pending lot. The payment is an `Allocation` disposal at pool cost, not a spend or a trade. A short pool does not set the local value equal to that cost. `allocation_links` is manual and splits the pending value across named claim rows by quantity. A named refund from the payee reduces that lot. Unlinked lots are listed in `pending_allocations` and are not a loss or a negligible-value claim.
- Conversion tool: `match.same_wallet_swap_wallets` and `match.same_wallet_swap_chains` limit same-wallet swaps to those wallets or chains when the switch is on.
- Conversion tool: `official_contracts` and `poison_addresses` mark address-poisoning rows as spam. A ticker that names an official asset but uses another contract, or a row whose source or destination is a configured poison address, is dropped. It is not a disposal, a transfer, or a wallet movement, and it is not merged into the official pool. The possible-spam file records the reason.
- Conversion tool: `contracts` category `stake` is a configurable escrow, with `tax_treatment.stake` defaulting to `review`. No stake tax treatment is hard-coded.
- Conversion tool: `match.same_wallet_swaps` (default off) pairs same-hash, different-asset legs on one wallet with a blank destination into one logged trade. LP and receipt tokens stay on the review queue.

### Fixed
- Local web desk: a Koinly report whose gain column is named "Gain / loss" (with or without a currency, and with or without spaces around the slash) is read as the gain. The comparison no longer shows the token amount as money, and complete tax report rows are no longer skipped. The tax figures are unchanged.
- Local web desk: a Koinly report that starts with a title line is read from the real header. Capital gains, income, other gains and expenses rows keep their dates and amounts, and the Ready to file counts use those rows. The tax figures are unchanged.
- Conversion tool: Koinly tags `Futures fee` and `Funding fee` are margin fees (a received fee is a margin-fee rebate). `Realized loss` on a withdrawal is a margin loss, as `Realized gain` already is.
- Conversion tool: `force_pair` accepts optional `out_asset` and `in_asset`, so a hash that also has a fee leg pairs only the named asset. A same-asset bridge route also matches the destination and the contract.
- Conversion tool: a bridge from USDT to USDC is an exchange when both local values are known and within tolerance. The same asset is still preferred when that in-leg also fits. A token change no longer matches on quantity alone, so a receive with no value stays off the pair and the send remains a missing destination.
- Conversion tool: a same-wallet swap no longer treats a dust receive, such as 0.0004 SUI against 3,424 USDT, as the acquired token. A tiny native-coin send is not a swap unless both local values are principal. A token name with a hash id stays on review.
- Conversion tool: `receipt_tokens` is applied before collateral classification, so a same-hash receipt leg is an exchange. A deposit with no receipt leg still follows the collateral review.
- Conversion tool: a bridge with no chain column uses the wallet entry's chain or any own wallet, and matches local value within tolerance. USDT and USDC stay separate, and an in-leg is not reused.
- Conversion tool: `match.same_wallet_swaps` pairs a hash only when one wallet sends exactly one principal token and receives a different one. A hash on two of your own wallets is left for transfers. An out-only hash stays unmatched. The fee leg's local value is added to the acquired token's cost.
- Conversion tool: a same-wallet swap no longer fails after the pair is merged. The fee check skips a consumed leg, including one whose record was cleared, so a 0.004 fee beside a 1,000 USDT to 458 sSUI swap still writes the output.
- Conversion tool: `match.same_wallet_swaps` no longer picks a dust or fee leg, such as 0.004 of a gas token, just because the token-count gap is smaller. The large withdrawal stays the swap.
- Reconciliation: a holdings summary row named Total, Totals, Grand Total or Subtotal is not compared as an asset.
- Reconciliation: pool cost compares the union of the Koinly costs and the engine pool, so an engine-only leftover pool fails P2.
- Reconciliation: yearly income, other gains and net gains are compared only for years present in the Koinly report. A snapshot year with no report is listed in `skipped_years` and is not treated as zero.
- Reconciliation: the built-in asset names no longer alias `Tether USD` to USDT, so `USDT (Tether USD)` stays separate unless a local `asset_names` entry lists that name.
- Reconciliation: a paired transfer written as one engine row counts as both a withdrawal and a deposit in T2. Two rows that share the match keep their own types.
- Accounting tool: the 5 April Section 104 snapshot is taken in time order and includes the final open tax year, so a later-named asset bought only in an earlier year is not dropped.
- Reconciliation: an ISO holdings title such as `2025-04-05 23:59` stays 5 April 2025 (tax year 2024/25) instead of being read as 4 May.
- Reconciliation: `asset_names` maps an official Koinly label such as `BTC (Bitcoin)` onto `BTC`. A different name in the brackets is not merged.
- Reconciliation: yearly income uses the value column before the token amount.
- Reconciliation: net capital gains are compared with spot gains plus the margin net, because the Koinly capital-gains file includes futures.
- Reconciliation: missing cost is taken from a numeric column, a Missing cost basis mark, or a zero or blank cost on a disposal.
- Reconciliation: wallet and type counts follow the converter. A bulk-edit transfer is one trade on the To wallet. Income and margin tags are counted as income and margin.
- Conversion tool: transfer pairing looks up candidates by asset and time window, and by transaction hash.
- Accounting tool: a failed integrity check exits with status 1.
- Accounting tool: every unknown-type row is imported or counted, and the warning reconciles those counts.
- Koinly parser: amounts with thousands separators (for example 1,234.56) are parsed, and a local-currency amount keeps its quantity as the value after FX conversion.
- Price tool: CoinGecko latest price returns no price when `current_price` is null, instead of failing the report.
- Accounting tool: a disposal larger than the Section 104 pool no longer drives pool cost negative. Each short disposal is listed with both the missing cost (the pool average times the short quantity, or the market value when the pool was empty) and the proceeds of that quantity.
- Accounting tool: an unmapped transaction type is skipped with a warning instead of aborting the import. Possible-spam rows are counted once, not warned on every row.
- Conversion tool: a symbol can belong to one wrap group and one liquid-staking group, or a group can list `members` and `liquid_members`. Spam patterns are not stripped, so a quoted whitespace lookalike still matches.
- Conversion tool: unmatched withdrawals are no longer treated as silent transfers under the default. `--review-as conservative` leaves them on a review queue, and the integrity check fails until that queue is empty or every leftover is excepted.
- Price tool: live price requests use a connect and read timeout, and retry waits are capped. The tax report is written before holdings are valued. `--skip-holdings` skips that valuation.
- Coinbase parser: fixed negative values for Advanced Trade Sells.
- MEXC parser: fees for spot trades should always be the quote asset.
- Coinbase parser: fixed regex to ignore extra descriptions at end of trades.
- Gemini parser: delete blank rows.
- Uphold parser: skip failed transactions.
- Coinbase parser: fixed spurious fee asset appearing in Send/Withdrawal when no fee is present.
- Price tool: CoinPaprika historical prices were incorrectly using the requested date as the key for all returned entries, causing only the most recent price to be stored; each entry is now keyed by its own date from the API response.
- Price tool: removed use of deprecated `datetime.utcfromtimestamp`.
- KuCoin parser: allow the new "Account Mode" column in Spot Orders exports.
- Kraken parser: sum multi-wallet (spot + earn) legs of a trade instead of overwriting them, which previously under-reported the disposal quantity.
- Kraken parser: value fees paid in Kraken fee credits (KFEE) at their fixed 0.01 USD value.
- Price tool: Rate-limit was not sleeping unless running in debug.
- Accounting tool: fixed `audit_hide_empty` filtering of empty wallet balances after staking support was added, preserving non-zero staked balances. ([#507](https://github.com/BittyTax/BittyTax/issues/507))
### Added
- Conversion tool: transfer classification beyond the 24 hour amount match. Transaction hashes are paired after `0x` and case normalisation. An exchange id can pair with a chain hash when the destination, amount and time agree. A fuzzy own-wallet match needs two of hash, address, and amount-plus-time, inside a configurable window (48 hours by default, tighter for a configured exchange account, wider for a bridge). A bridge of the same token is a transfer; a bridge of a different token is an exchange; a bridge with no receive is flagged `missing destination-chain deposit`. Venues, routers, LP and lending contracts, futures tickers, fiat movements, spam lookalikes and exchange utilities are classified from the wallet file. LP and collateral tax treatment is a config flag and defaults to review. Every decision is written to the transfer summary.
- Accounting tool: `--year-end-snapshot` writes the Section 104 pool at each 5 April (Europe/London), with quantity and pooled cost in the configured local currency, and flags a timestamp whose UTC date and London date fall in different tax years.
- Accounting tool: `bittytax reconcile` compares a private Koinly export folder with the converted records and that snapshot, and writes a JSON pass/fail report (T1, T2, P1, P2, Y1, Y2, Y3, Y4).
- Conversion tool: optional wallet registry and transfer matching (`--wallets`, `--match-transfers`). Sends to your own addresses become transfers, withdrawals can be paired with deposits (including configured token groups such as WETH/ETH), and unmatched untagged withdrawals and deposits are reported for review instead of being treated as gifts. `--legacy-gift-withdrawals` keeps the previous gift treatment. `--review-as` and `bittytax --review-rows` can still produce a report, with a warning and a count. `match.share_pools` optionally pools wrapped tokens and treats a one-to-one wrap as a transfer.
- Koinly parser: `Liquidity in`, `Liquidity out`, `Multi trade` and `Other fee` tags are mapped to known transaction types.
- Coinbase parser: added "Cash to Savings", "Savings to Cash", "Interest payout" and "Retail Simple Dust" transaction types.
- Exodus parser: added new export format. ([#467](https://github.com/BittyTax/BittyTax/issues/467))
- MEXC parser: added new export formats.
- Cash App parser: added new export format.
- Accounting tool: new transaction types added. Stake, Unstake and Staking-Reward (Staking has been deprecated).
- Conversion tool: added new parser for DefiTaxes.us.
- Conversion tool: allow parsers to specify a different worksheet
- Conversion tool: added parser for BloFin exchange.
- Coinbase parser: added "Subscription", "Prime Deposit", "Transfer", "Retail Staking Transfer" and "Retail Unstaking Transfer" transaction types.
- Conversion tool: added parser for Coinbase Prime exchange.
- Conversion tool: added parser for Jupiter exchange.
- Conversion tool: added parser for sFOX exchange.
- Kraken parser: added new export format. ([#469](https://github.com/BittyTax/BittyTax/issues/469))
- Binance parser: added "Launchpool Airdrop", "HODLer Airdrops Distribution", "Megadrop Rewards", "Asset - Transfer", "Binance Card Spending", "Binance Card Cashback", "Crypto Box", "BNB Fee Deduction", "Transfer Between Main and Funding Wallet", "Transfer Between Main Account And Mining Account", "Transfer Between Main And Mining Account", "Fiat OCBS - Add Fiat and Fees", "Fiat Withdrawal", "Buy Crypto With Card", "Insurance Fund Refund" and "Cross Margin Liquidation - Repayment"  Operations.
- Bittrex parser: added new trades export format.
- Crypto.com parser: added "trading.limit_order.cash_account.purchase_lock", "trading.limit_order.cash_account.purchase_unlock", "trading.limit_order.fiat_wallet.sell_unlock", "trading.limit_order.cash_account.sell_unlock", "trading.limit_order.cash_account.sell_lock", "trading.limit_order.crypto_wallet.fund_lock", "trading.limit_order.crypto_wallet.fund_unlock", "viban_deposit_precredit", "viban_deposit_precredit_repayment", "trading.crypto_purchase.google_pay", "trading.limit_order.cash_account.purchase_commit", "trading.limit_order.crypto_wallet.exchange" transaction kinds.
- MEXC parser: added new export formats.
- Ledger Live parser: added "DELEGATE" and "UNDELEGATE" Operation Types.
- Kraken parser: added "earn" subtypes "airdrop" and "autoallocation".
- SwissBorg parser: added "Fee Adjustment" Type.
- Bitfinex parser: added new deposits/withdrawals export format.
- Coinbase parser: added "Card Spend", "Credit", "Asset Migration", "Retail Eth2 Deprecation" transaction types.
- sFOX parser: added transaction history parser.
- Coinbase parser: added "Retail MGX DEX Buy" and "Retail MGX DEX Send" transaction types.
- Binance parser: added "Launchpool Airdrop - User Claim Distribution" and "Launchpool Airdrop - System Distribution" operations
- Crypto.com parser: added "finance.crypto_earn.loyalty_program_extra_interest_paid.crypto_wallet" transaction kind.
- Nexo parser: added new export format with `normalizedDisplayDetails` column. ([#482](https://github.com/BittyTax/BittyTax/issues/482))
- Env: added BITTYTAX_DATA_DIR variable which specifies the location for storing the .bittytax folder.
- Accounting tool: tax rates and allowance for 2026/27.
- Conversion tool: added newest_first to DataParser to control the parsing order.
- KuCoin parser: handle empty reports with "No matching records found".
- Price tool: ids and assets lists are now cached locally with a 24-hour TTL, avoiding redundant API calls on each run.
- Accounting tool and price tool: added progress bar when initialising data sources.
- Price tool: added progress bar when a data source fetch requires a back-off.
- Tools: added `bittytax_cache.py` a standalone price cache management tool.
- Price tool: added `-ccy` argument to `latest` and `historic` subcommands to allow an ad-hoc override of the local currency for a single query. ([#201](https://github.com/BittyTax/BittyTax/issues/201))
- Config: added CHF (Swiss franc), DKK (Danish krone), NOK (Norwegian krone) and SEK (Swedish krona) to `FIAT_LIST`, with correct currency symbols.
- Revolut parser: added "Stake", "Unstake" and "Staking reward" transaction types.
- KuCoin parser: added "Convert Orders_Filled Orders" from bundle files.
- Conversion tool: added parser for Blockchair explorer. ([#490](https://github.com/BittyTax/BittyTax/issues/490))
- Kraken parser: added "delistingconversion" and "airdrop" subtypes.
- Koinly parser: added "Bulk edit in Excel" transactions export.
- Price tool: added new data source CoinStats.
- Config: added `coinstats_api_key` optional parameter, used to specify the API key for CoinStats data source.
- Price tool: BittyTaxAPI supports optional API key authentication and adapts to rate-limit headers.
### Changed
- Config: fiat_income to True.
- Price tool: CoinDesk API deprecated.
- Conversion tool: parsers use Staking-Reward instead of Staking (deprecated).
- StakeTax parser: output different worksheet for each wallet
- Qt Wallet parser: added symbol to worksheet name instead of wallet name.
- Electrum parser: added symbol to worksheet name instead of wallet name.
- Blockscout parser: set the worksheet name the same as the wallet name.
- Price tool: added rate-limiter, retries and backoff handling for each API to prevent failures.
- Conversion tool: OutputExcel determines if macOS via parameter instead of direct from platform.
- Uphold parser: transaction type "in" can be a Trade, i.e. credit-card purchase of crypto.
- Accounting tool: Buy/Sell transactions now track the origin of their price valuations.
- Price tool: price cache format updated to store prices per asset_id bucket, correctly distinguishing assets that share the same symbol.
- Price tool: CoinGecko coin list sorted by market cap so the highest market cap coin wins when symbols conflict.
- Price tool: CoinPaprika coin list sorted by rank for consistent symbol conflict resolution.
- Accounting tool: API errors during current holdings valuation are now shown as ("Skipped"), distinguishing them from assets with no price data available ("Not available").
- Accounting tool and price tool: API failures that previously produced a raw traceback now exit cleanly with an error message and a retry hint.
- Price tool: price cache is only written to disk when changes have been detected, avoiding unnecessary writes on each run.
- Price tool: price cache is automatically rewritten when legacy format is detected on load, migrating it to the current format; the original file is preserved as a `.bak` backup.
- Price tool: price cache is automatically reset when a corrupt or unloadable cache file is encountered, replacing it with a clean empty file.
- Price tool: `list` command no longer shows the priority marker (`<-`) when using the `-s` search option, as priority is not meaningful across search results.
- Price tool: when `-ds` is specified (not `ALL`), only the requested data source and any data sources required for the BTC/currency conversion are initialised, eliminating unnecessary initialisations.
- Price tool: `list` command search option (`-s`) now also searches asset IDs in addition to symbol and name.
- Config: updated fiat_list.
- Config: moved default config file to resources/bittytax.conf.template.
- Price tool: latest prices are always fetched directly in the configured local currency (e.g. GBP), with no BTC-intermediate conversion.
- Price tool: historical prices use direct local-currency quotes where supported; otherwise they can use BTC as an intermediate path.
- Price tool: each datasource now declares supported historical and latest quote currencies.
- Config: added `price_via_btc` setting for historic prices (legacy BTC-intermediate method), defaulting to `False` for new config files.
- Price tool: Frankfurter now fetches supported currencies via API instead of using a hardcoded list.
- Price tool: price cache loading performance improved.
- Price tool: CryptoCompare API deprecated.
- Config: removed CryptoCompare from `data_source_crypto`.
- Accounting tool: embedded logo in template instead of referencing a file to prevent issues with latest xhtml2pdf version.

## Version [0.6.0] (2025-11-05)
Important:-

CoinDesk have deprecated their price API. You will need to remove it from your `bittytax.conf` config file, see ([#318](https://github.com/BittyTax/BittyTax/issues/318)).

### Fixed
- Coinbase parser: fixed regex to handle whole numbers, and a single digit after the decimal point.
- Conversion tool: handle .xlsx files with incorrect dimensions. ([#342](https://github.com/BittyTax/BittyTax/issues/342))
- Accounting tool: handle .xlsx files with incorrect dimensions. ([#342](https://github.com/BittyTax/BittyTax/issues/342))
- Coinbase parser: fixed missing "Fee Quantity" when zero.
- KuCoin parser: use UTC offset from Time header for timestamp.
- Accounting/Conversion tool: catch exception when importing a Google Sheet.
- Binance parser: use UTC offset from Date(UTC) header if present. ([#302](https://github.com/BittyTax/BittyTax/issues/302))
- Accounting tool: fix overlapping table data in PDF report.
- Trezor Suite parser: fee can be optional.
- Accounting tool: correct table formatting for Income in PDF report.
- Coinbase parser: strip currency symbols, brackets and commas from fiat values.
- Conversion tool: Interest should be mapped to Income not LoanInterest for RECAP output format.
- Price tool: CryptoCompare API rate limit reached returns 200 OK. ([#381](https://github.com/BittyTax/BittyTax/issues/381))
- Accounting tool: fix AttributeError exception when decoding cell color.
- Accounting/Price tool: Fix CoinGecko API error "Your request exceeds the allowed time range".
- Coinbase parser: fix missing warning for advanced trades which are crypto-to-crypto.
- Coinbase parser: fixed currency conversion when data file is not in local currency.
- Price tool: fix epoch_time.
- Accounting tool: skipping blank rows should also include the Note field being empty.
- Kraken parser: added missing fee for "staking".
- Kraken parser: "earn" with a fee must be a "reward" if the subtype is empty.
- Accounting tool: in PDF reports only word-wrap for asset-table and total-table.
- KuCoin parser: Fee can be empty for deposits and withdrawals.
- KuCoin parser: UTC can be without an offset.
- Coinbase parser: fixed advanced trades without the "at" exchange rate specified. ([#458](https://github.com/BittyTax/BittyTax/issues/458))
- Accounting tool: integrity check difference should match transfers mismatch.
### Added
- Accounting tool: new PDF report format.
- Config: added classic_report parameter to switch to legacy PDF report format.
- Conversion tool: added parser for SwissBorg exchange.
- Coinbase parser: added new transaction types for transfers.
- Exodus parser: added fees for deposits.
- Ledger Live parser: added additional operation types.
- Coinbase Pro parser: added "conversion" and "rebate" types.
- Coinbase parser: added "Reward Income" and "Inflation Reward" transaction types.
- Coinbase parser: recognise "Coinbase Earn" transactions from the Notes.
- Conversion tool: added parser for Subscan explorer. ([#305](https://github.com/BittyTax/BittyTax/issues/305))
- KuCoin parser: added BillingHistory bundle files. ([#307](https://github.com/BittyTax/BittyTax/issues/307))
- CEX.IO parser: added additional staking types. ([#297](https://github.com/BittyTax/BittyTax/issues/297))
- Conversion tool: added parser for AdaLite wallet. ([#221](https://github.com/BittyTax/BittyTax/issues/221))
- Conversion tool: added parser for Gemini exchange. ([#220](https://github.com/BittyTax/BittyTax/issues/220))
- Conversion tool: DataParser dynamic field matching.
- Yoroi parser: added new export format.
- Coinbase parser: added "Staking Income" and "Advance Trade Buy/Sell" transaction types.
- Binance parser: added additional operation types for Statements. ([#319](https://github.com/BittyTax/BittyTax/issues/319))
- Conversion tool: added parser for FTMScan explorer. ([#262](https://github.com/BittyTax/BittyTax/issues/262))
- Conversion tool: added merge parser for FTMScan. ([#262](https://github.com/BittyTax/BittyTax/issues/262))
- Nexo parser: added new export format. ([#335](https://github.com/BittyTax/BittyTax/issues/335))
- Binance parser: new config "binance_statements_only".
- Binance parser: the Statements parser can now optionally include ALL transactions, i.e. deposits/withdrawals and trades.
- Conversion tool: new (--binance_statements_only) command option.
- Conversion tool: new (--binance_multi_bnb_split_even) command option.
- BlockFi parser: added new export format.
- BlockFi parser: added "Crypto Transfer" and "BIA Withdraw" transaction types.
- Conversion tool: added parser for Binance.US exchange.
- Celsius parser: added "Swap in" and "Swap out" transaction types.
- Config: added more fiat currencies to FIAT_LIST.
- BscScan parser: added new export formats. ([#343](https://github.com/BittyTax/BittyTax/issues/343))
- Binance parser: added "Airdrop Assets" operation. ([#347](https://github.com/BittyTax/BittyTax/issues/347))
- Config: added local_timezone and date_is_day_first parameters.
- Accounting tool: new transaction types added. Fork, Referral, Cashback and Fee-Rebate.
- Kraken parser: added "dividend" and "earn" types.
- Bitpanda parser: added new export format. ([#352](https://github.com/BittyTax/BittyTax/issues/352))
- Koinly parser: added support for non-GBP exports. ([#353](https://github.com/BittyTax/BittyTax/issues/353))
- Kraken parser: added removal of staking suffixes.
- Kraken parser: negative "staking" transactions result in a Spend.
- Kraken parser: handle trades with no counter asset.
- Conversion tool: added DataFormatNotSupported exception.
- KuCoin parser: added "Spot Orders" and "Account History_Funding" files.
- Kraken parser: added new export format. ([#355](https://github.com/BittyTax/BittyTax/issues/355))
- CoinTracking parser: added support for non-GBP exports.
- Generic parser: added support for non-GBP exports.
- Trezor Suite parser: added support for non-GBP exports.
- Uphold parser: added support for non-GBP exports.
- Kraken parser: added "adjustment" type.
- Conversion tool: added parser for Gate.io exchange. ([#152](https://github.com/BittyTax/BittyTax/issues/152))
- Crypto.com parser: added "finance.lockup.dpos_compound_interest.crypto_wallet" and "finance.lockup.dpos_lock.crypto_wallet" transaction kinds. ([#356](https://github.com/BittyTax/BittyTax/issues/356))
- Kraken parser: handle "/" in trading pair.
- Binance parser: added "Token Swap - Redenomination/Rebranding" and "Token Swap - Distribution" operation.
- Bitstamp parser: added new export format.
- Accounting/Conversion/Price tool: output command line arguments in debug log.
- Coinbase parser: added new export format.
- Etherscan parser: added new export formats.
- BscScan parser: added new export formats.
- FTMScan parser: added new export formats.
- HecoInfo parser: added new export formats.
- PolygonScan parser: added new export formats.
- SnowTrace parser: added new export formats.
- Etherscan merger: handle new export formats.
- Conversion tool: added ConsolidateType to DataParser to control data file consolidation.
- Conversion tool: added parser and merge parser for CoinCorner.
- Blockchain.com parser: added new export format.
- Conversion tool: added parser for BitcoinTaxes accounting data.
- Conversion tool: added parser for Kinesis exchange.
- Snowtrace parser: added new Snowtrace export format.
- Config: added transaction_fee_allowable_cost parameter.
- Ledger Live parser: new data file format added.
- Exodus parser: added "deposit (failed)" type.
- Conversion tool: added new parser for Eternl wallet.
- Conversion tool: added new parser for MyMonero wallet.
- Accounting/Conversion tool: audit spreadsheet output to help with troubleshooting negative balances, and integrity check issues.
- Accounting tool: calculate transfer mismatches and warn during audit instead of waiting for the integrity check to fail.
- Accounting tool: audit report now shows asset balances (split by crypto and fiat) as well as any transfer mismatches.
- Accounting tool: added source filename of transaction records to cover page of PDF report.
- Conversion tool: added new parser for Easy Crypto NZ exchange.
- KuCoin parser: added new export formats for deposits and withdrawals.
- BlockFi parser: added handling of "Cc Rewards Redemption" and "Trade" transaction types.
- Conversion tool: added new parser for PayPal.
- Conversion tool: added new parser for WhiteBIT exchange.
- Scripts: added batch scripts to make BittyTax easier to use on Windows.
- Binance.US parser: added handling of "Sell" category.
- Scripts: added AppleScripts to make BittyTax easier to use on macOS.
- Coinbase parser: added "Subscription Rebates (24 Hours)" transaction type.
- Conversion tool: added new parser for Neon Wallet.
- Config: added optional API key config for data sources.
- Bittrex parser: new data file formats added.
- Accounting tool: new transaction types added. Margin-Gain, Margin-Loss, Margin-Fee, Loan, Loan-Repayment and Loan-Interest.
- Accounting tool: added Margin Trading section to tax report.
- Conversion tool: added Margin-Gain, Margin-Loss, Margin-Fee, Loan, Loan-Repayment and Loan-Interest mappings for RECAP output format.
- Conversion tool: added parser for Blockpit accounting data.
- Conversion tool: added parser for Deribit.
- Binance parser: added Futures and Margin trading.
- Kraken parser: added Margin trading.
- KuCoin parser: added Futures trading.
- Accointing parser: added mapping for "margin_gain", "margin_loss" and "margin_fee".
- CoinTracking parser: added mapping for "Margin Profit", "Margin Loss" and "Margin Fee".
- Koinly parser: added mapping for "Realized gain", "Loan", "Margin loan", "Margin fee", "Loan repayment" "Margin replayment", "Loan fee", "Other income", "Lending interest", "Cashback", "Salary" and "Fee refund".
- Nexo parser: improved loan handling and added new loan transaction types.
- Conversion tool: added parser for MEXC exchange.
- Binance.US parser: added new export format.
- Conversion tool: added parser for TradeOgre exchange.
- Conversion tool: added parser for Voyager exchange.
- Conversion tool: added parser for LBank exchange.
- Conversion tool: added parser for Bybit exchange.
- Conversion tool: added parser for Robinhood exchange.
- Conversion tool: added parser for Aptoscan explorer.
- Conversion tool: added parser for FatStx explorer.
- Conversion tool: added parser for Cash App wallet.
- Crypto.com parser: added "finance.dpos.non_compound_interest.crypto_wallet" and "finance.dpos.staking.crypto_wallet" transaction kinds. ([#383](https://github.com/BittyTax/BittyTax/issues/383))
- HitBTC parser: added new trade history export.
- Voyager parser: added new export format.
- Deribit parser: added new export format.
- Coinbase parser: added "Pro Deposit" and "Pro Withdrawal" transaction types.
- Binance parser: added "Cross Margin" and "Transaction Fee" for margin statements. ([#395](https://github.com/BittyTax/BittyTax/issues/395))
- Accounting/Price tool: added CryptoCompare asset IDs to allow custom mapping of asset symbols.
- BlockFi parser: added "BIA Deposit" transaction type.
- Config: added USDC to crypto_list.
- CoinTracker parser: added new export format. ([#401](https://github.com/BittyTax/BittyTax/issues/401))
- Conversion tool: added (--cryptoasset) option.
- Nexo parser: added "Administrative Deduction", "Nexo Card Purchase" and "Transfer To Pro Wallet" types.
- Kraken parser: added "earn" subtypes "reward", "migration", "autoallocate" and "deallocation".
- Crypto.com parser: added "finance.dpos.compound_interest.crypto_wallet" and "recurring_buy_order" transaction kinds.
- Scripts: added PowerShell scripts to make BittyTax easier to use on Windows.
- Exodus parser: added "withdrawal (failed)" type.
- CoinCorner parser: added new export format.
- Coinbase parser: calculate amount/fee for advanced trades.
- Conversion tool: added parser for Revolut app.
- Binance parser: added new deposits/withdrawals export formats.
- Binance parser: added "Swap Farming Rewards", "Swap Farming Transaction", "Liquid Swap Sell", "Liquid Swap Add", "Liquid Swap Add/Sell", "Liquidity Farming Remove" operations.
- Conversion tool: added merge parser for Binance to handle stake/unstake of "Liquid Swap" and "Simple Earn Flexible", where you can gain/lose tokens.
- Conversion tool: show duplicate rows detected when debug is on.
- AdaLite parser: added new export format. ([#418](https://github.com/BittyTax/BittyTax/issues/418))
- Crypto.com parser: added "finance.dpos.unstaking.crypto_wallet" transaction kind. ([#419](https://github.com/BittyTax/BittyTax/issues/419))
- Conversion tool: added stream output as option for OutputExcel.
- Nexo parser: added new export format which includes fees.
- Conversion tool: added parser for Blockchain.com Exchange.
- Binance parser: added "Savings" Account. ([#422](https://github.com/BittyTax/BittyTax/issues/422))
- Conversion tool: added parser for Changelly Exchange.
- Kraken parser: added "allocation" subtype. ([#424](https://github.com/BittyTax/BittyTax/issues/424))
- Ledger Live parser: added "UNBOND" and "WITHDRAW_UNBONDED" Operation Types. ([#426](https://github.com/BittyTax/BittyTax/issues/426))
- Binance parser: added "Referral Commission" operation. ([#430](https://github.com/BittyTax/BittyTax/issues/430))
- Nexo parser: added handling for "Transfer to Nexo User" and "Earn Interest Adjustment" in Details.
- KuCoin parser: added "Fiat Deposits", "Third-Party Payment", "Fast Trade Orders" files.
- Binance parser: added "Funding" Account, and "Send" and "Campaign Related Reward" Operations.
- Coinbase parser: added "Donation" and "Admin Debit" transaction types.
- Accounting tool: split tax rates for 2024/25. ([#429](https://github.com/BittyTax/BittyTax/issues/429))
- Accounting tool: tax rates and allowance for 2025/26.
- Accounting tool: new transaction type Margin-Fee-Rebate added. ([#415](https://github.com/BittyTax/BittyTax/issues/415))
- CoinTracker parser: added "STAKING_REWARD", "INTEREST_PAYMENT" and "INCOME" types.
- Nexo parser: added "Transfer From Pro Wallet" type. ([#442](https://github.com/BittyTax/BittyTax/issues/442))
- Accounting tool/Conversion tool: added BITTYTAX_TERMINAL environment variable.
- KuCoin parser: added "Convert Dust to KCS" type in Account History.
- Added support for Python 3.14.
- Blockpit parser: added new export format.
### Changed
- Conversion tool: openpyxl use read-only mode. ([#337](https://github.com/BittyTax/BittyTax/issues/337))
- Accounting tool: openpyxl use read-only mode. ([#337](https://github.com/BittyTax/BittyTax/issues/337))
- Kraken parser: trading pair splitting improvements.
- Binance parser: trading pair splitting improvements.
- Binance parser: improved "Small Assets Exchange BNB" handling.
- Bitfinex parser: use date_is_day_first from config.
- CoinTracking parser: use date_is_day_first from config.
- Electrum parser: use local_timezone from config.
- Qt Wallet parser: use local_timezone from config.
- Trezor Suite parser: use local_timezone and date_is_day_first from config.
- Volt parser: use local_timezone and date_is_day_first from config.
- Zerion parser: use local_timezone from config.
- Accointing parser: use Fork instead of Gift-Received.
- Binance parser: use Referral/Airdrop instead of Gift-Received.
- Bitfinex parser: use Referral instead of Gift-Received.
- BlockFi parser: use Referral/Airdrop instead of Gift-Received.
- BnkToTheFuture parser: use Airdrop instead of Gift-Received.
- Celsius parser: use Referral/Airdrop instead of Gift-Received.
- CEX.IO parser: use Referral/Fee-Rebate instead of Gift-Received.
- Circle parser: use Fork instead of Airdrop.
- Coinbase parser: use Referral instead of Gift-Received.
- Coinbase Pro parser: use Fee-Rebate instead of Gift-Received.
- CoinTracking parser: use Airdrop instead of Gift-Received.
- Crypto.com parser: use Referral/Cashback/Airdrop instead of Gift-Received, use Spend instead of Gift-Sent.
- FTX parser: use Fee-Rebate instead of Gift-Received.
- Gravity parser: use Referral instead of Gift-Received.
- HitBTC parser: use Fee-Rebate instead of Gift-Received.
- Hotbit parser: use Fee-Rebate instead of Gift-Received.
- Koinly parser: use Fork/Airdrop instead of Gift-Received.
- Kraken parser: use Referral/Fee-Rebate instead of Gift-Received.
- Nexo parser: use Referral/Cashback/Airdrop instead of Gift-Received.
- OKX parser: use Fee-Rebate instead of Gift-Received.
- Paxful parser: use Referral instead of Gift-Received.
- SwissBorg parser: use Airdrop instead of Gift-Received.
- Coinbase parser: reworked legacy multi-currency support.
- CoinTracking parser: Lost/Stolen transactions now include sell value if available.
- Conversion tool: specifying a directory as the filename will recursively parse all files in all subdirectories.
- Accounting/Conversion tool: display output filenames with absolute paths.
- Accounting tool: use stdout not stderr.
- Coinbase parser: advanced trade buy/sell in different currency, use local currency instead of requiring manual entry.
- Qt Wallet parser: get symbol via input if cryptoasset cannot be identified.
- Qt Wallet parser: ask if unconfirmed transactions should be included.
- Electrum parser: get symbol via input if cryptoasset cannot be identified.
- Blockscout parser: get symbol via input if cryptoasset cannot be identified.
- Bitfinex parser: used ConsolidateType to prevent data file consolidation unless header matches.
- Coinbase Pro parser: used ConsolidateType to prevent data file consolidation unless header matches.
- Electrum parser: used ConsolidateType to prevent data file consolidation unless header matches.
- Generic parser: used ConsolidateType to prevent data file consolidation.
- Qt Wallet parser: used ConsolidateType to prevent data file consolidation unless header matches.
- TradeSatoshi parser: used ConsolidateType to prevent data file consolidation unless header matches.
- Trezor parser: used ConsolidateType to prevent data file consolidation unless header matches.
- Conversion tool: changed DataMerge to merge with only a single data parser, required for CoinCorner merge parser.
- Accounting tool: skip valuation of asset in holdings report if API fails.
- Accounting tool: removed nowrapfilter from PDF report templates.
- Etherscan parser/merger: made generic so will support any Etherscan clone.
- Accounting tool: Lost transactions can now include an optional fee.
- Accounting tool: use different default filenames for each type of PDF report.
- Conversion tool: use comma thousand separator for high precision numbers when strings.
- Accounting tool: disposal types changed to be an Enum.
- BlockFi parser: "Withdrawal Fee" now joined to the "Withdrawal".
- Koinly parser: changed "Reward" to map to Staking.
- Accounting tool: for NFTs, a space between the symbol name and ID is now optional, i.e. CryptoPunk#369.
- FTX parser: handle optional fee.
- Coinbase parser: updated regex for Advanced Trades.
- Conversional tool: use cell range for conditional formatting.
- Accounting tool: use cell range for conditional formatting in audit log spreadsheet.
- Conversional tool: use datetime.MAXYEAR for default timestamp.
- Exodus parser: skip empty rows.
- Binance parser: updated regex for quantities without decimal places.
- Accounting tool: audit excel report now uses built-in autofit for column width.
- Conversion tool: use stdout for EXCEL file creation message.
- Conversion tool: changed DataParser defaults and made args optional.
- Conversion tool: moved sheet_name and table_name functions to OutputExcel.
- Conversion tool: header in OutputBase now uses place holders for the currency.
- Nexo parser: "Deposit To Exchange" and "Exchange To Withdraw" made trades.
- Binance parser: use Margin-Fee-Rebate instead of Fee-Rebate for futures.
- ByBit parser: use Margin-Fee-Rebate instead of Fee-Rebate for futures.
- Deribit parser: use Margin-Fee-Rebate instead of Fee-Rebate for futures.
- KuCoin parser: use Margin-Fee-Rebate instead of Fee-Rebate for futures.
- Accounting tool: increased precision for Decimals from 28 to 30 digits.
- Accounting/Conversion tool: openpyxl.load_workbook set all parameters.
- Accounting/Conversion/Price tool: changed --version to include compiled state.
- Accounting tool: PDF reports use landscape format for each tax year.
- Config: renamed classic_report to legacy_report.
### Removed
- Conversion tool: removed merge parser for Coinbase/Coinbase Pro.
- Conversion tool: removed filename "is a directory" message.
- BscScan parser/merger: removed, replaced by generic Etherscan parser/merger.
- FTMScan parser/merger: removed, replaced by generic Etherscan parser/merger.
- HecoInfo parser/merger: removed, replaced by generic Etherscan parser/merger.
- PolygonScan parser/merger: removed, replaced by generic Etherscan parser/merger.
- SnowTrace parser/merger: removed, replaced by generic Etherscan parser/merger.
- Koinly parser: removed "Staking" and "Loan interest".

## Version [0.5.2] (2023-12-22)
Important:-

The tax calculations for NFTs have been corrected, they are no longer "same day" pooled, or "same day"/"bed & breakfast" matched. NFT disposals will appear as "Unpooled" in the report. If you have made any NFT disposals, we recommend you re-generate your tax reports to ensure your capital gains tax is correct.

### Fixed
- Conversion tool: prevent xlrd from outputting logging in some situations.
- Accounting tool: NFTs should be not be pooled, and no matching rules applied. ([#316](https://github.com/BittyTax/BittyTax/issues/316))
### Added
- Conversion tool: identify data file types (.xls, .zip/.xlsx) using magic numbers.
- Conversion tool: identify duplicate data files using hashes.
- Binance parser: warning if BNB amount is not available.
- Added static typing. ([#230](https://github.com/BittyTax/BittyTax/issues/230))
- Added support for Python 3.12.
- Binance parser: added "Transaction Fee" operation for statements. ([#314](https://github.com/BittyTax/BittyTax/issues/314))
- Etherscan parser: added new export formats. ([#313](https://github.com/BittyTax/BittyTax/issues/313))
- Kraken parser: updated the assets list used for splitting the trading pair.
- Kraken parser: added "spotfromfutures" subtype. ([#310](https://github.com/BittyTax/BittyTax/issues/310))
- Conversion tool: added merge parser for Coinbase/Coinbase Pro.
- Conversion tool: added parser for CoinTracker accounting data.
- Conversion tool: new config "large_data" added.
- Conversion tool: added parser for FTX exchange. ([#80](https://github.com/BittyTax/BittyTax/issues/80))
- Accounting tool: added audit only (--audit) option. ([#97](https://github.com/BittyTax/BittyTax/issues/97))
- Volt parser: new data file format added.
- Conversion tool: added parser for Blockscout explorer.
- Conversion tool: added parser for Paxful exchange.
- Koinly parser: added renamed types.
### Changed
- Accounting tool: use openpyxl instead of xlrd for reading .xlsx files. ([#260](https://github.com/BittyTax/BittyTax/issues/260))
- Conversion tool: use openpyxl instead of xlrd for reading .xlsx files. ([#260](https://github.com/BittyTax/BittyTax/issues/260))
- Conversion tool: error with non-zero exit status if no data files are processed. ([#253](https://github.com/BittyTax/BittyTax/issues/253))
- Conversion tool: report and continue any unexpected parser/merger exceptions.
- Binance parser: add renamed Operation/Account. ([#300](https://github.com/BittyTax/BittyTax/issues/300))
- Make code Python 3 compliant.
- Conversion tool: check if file is a directory before opening.
- Coinbase parser: check for Advanced Trades that trading pair matches the currency. ([#304](https://github.com/BittyTax/BittyTax/issues/304))
- Conversion tool: sort data parsers case insensitive.
- Config: added missing defaults.
- Conversion tool: binance_multi_bnb_split_even flag now supports multiple bnb converts happening at the same time.
### Removed
- Removed support for Python 2.7 as it is end of life.
- Removed support for Python 3.6 as it is end of life.
- Conversion tool: removed 15-digit precision warning for CSV output. ([#308](https://github.com/BittyTax/BittyTax/issues/308))
- Config: removed CoinDesk as BTC price data source. ([#318](https://github.com/BittyTax/BittyTax/issues/318))
- Energy Web parser: removed, replaced by generic Blockscout parser.

## Version [0.5.1] (2023-04-04)
Important:-

The `Lost` transaction type was incorrectly performing the buy-back before the sell, resulting in a loss for only half of the purchase cost. If you have used this transaction type previously we recommend you re-generate your tax reports to ensure the capital gains disposal is for the full cost of the lost asset.

### Fixed
- Binance parser: handle symbols with leading digit.
- Bitfinex parser: handle '-' in FEE PERC column. ([#197](https://github.com/BittyTax/BittyTax/issues/197))
- Binance parser: handle a Distribution which is negative. ([#179](https://github.com/BittyTax/BittyTax/issues/179))
- Etherscan parser: failed transactions should not result in Deposits. ([#226](https://github.com/BittyTax/BittyTax/issues/226))
- BscScan parser: failed transactions should not result in Deposits.
- HecoInfo parser: failed transactions should not result in Deposits.
- PolygonScan parser: failed transactions should not result in Deposits.
- SnowTrace parser: failed transactions should not result in Deposits.
- Etherscan parser: treat NFTs as unique assets. ([#234](https://github.com/BittyTax/BittyTax/issues/234))
- Trezor Suite parser: support "SELF" and "FAILED" transaction types.
- Etherscan merger: merge transactions sent via third-party. ([#233](https://github.com/BittyTax/BittyTax/issues/233))
- Etherscan merger: multiple transfers of the same asset within one transaction should be summed. ([#235](https://github.com/BittyTax/BittyTax/issues/235))
- Etherscan parser: exclude failed internal transactions.
- HecoInfo parser: exclude failed internal transactions.
- BscScan parser: exclude failed internal transactions.
- PolygonScan parser: exclude failed internal transactions.
- SnowTrace parser: exclude failed internal transactions.
- Etherscan merger: only merge transactions for the same wallet address.
- Electrum parser: handle optional fees.
- Accounting tool: Lost transactions create wrong cost basis. ([#247](https://github.com/BittyTax/BittyTax/issues/247))
- Accounting tool: long notes overwrite financial data.
- Accounting tool: GMT, BST are not the same as Europe/London. ([#251](https://github.com/BittyTax/BittyTax/issues/251))
- Binance parser: cash deposits should be gross amount. ([#257](https://github.com/BittyTax/BittyTax/issues/257))
- Coinbase parser: handle commas in Buy Quantity matched from Note.
- Hotbit parser: trade export (from support) timestamps are Hong Kong timezone.
- Accounting tool: footer/page no. missing from PDF report.
- Electrum parser: handle commas in values.
- Accounting tool: update 4x annual allowance warning. ([#211](https://github.com/BittyTax/BittyTax/issues/211))
- Binance parser: added missing operations for Statements. ([#283](https://github.com/BittyTax/BittyTax/issues/283))
- Crypto.com parser: fix handling of fiat deposits/withdrawals.
- Kraken parser: fix spend/receive transactions types. ([#296](https://github.com/BittyTax/BittyTax/issues/296))
- Qt Wallet parser: check parser.args exists.
### Added
- Conversion tool: generic parser added to support import from CryptoCredible tool.
- Conversion tool: added parser for SnowTrace explorer.
- Conversion tool: added parser for PolygonScan explorer.
- Conversion tool: added merge parser for SnowTrace.
- Conversion tool: added merge parser for PolygonScan.
- HandCash parser: added new export format.
- Conversion tool: added parser for Volt wallet.
- Conversion tool: added parser for qTrade exchange.
- Bitfinex parser: added ledger support.
- Hotbit parser: added new orders export(s).
- Hotbit parser: added trades format.
- Binance parser: added Convert History format. ([#208](https://github.com/BittyTax/BittyTax/issues/208))
- Conversion tool: added parser for Nault wallet.
- Accounting tool: hide empty balances/wallets from the audit report. ([#229](https://github.com/BittyTax/BittyTax/issues/229))
- Accounting tool: include fiat transactions in the income report. ([#144](https://github.com/BittyTax/BittyTax/issues/144))
- Bittrex parser: new data file formats added.
- Conversion tool: added parser for Bittylicious.
- Conversion tool: added parser for Mercatox exchange.
- Conversion tool: added parser for Bitpanda exchange.
- Conversion tool: added parser for CoinList exchange.
- Conversion tool: added parser for Koinly accounting data.
- Accounting tool: tax rates and allowance for 2022/23.
- Crypto.com parser: added new export format. ([#248](https://github.com/BittyTax/BittyTax/issues/248))
- Nexo parser: added new export format. ([#246](https://github.com/BittyTax/BittyTax/issues/246))
- Binance parser: added new deposits/withdrawals format. ([#258](https://github.com/BittyTax/BittyTax/issues/258))
- Coinbase parser: new "Transaction history" data file format added.
- Hotbit parser: new "Orders" data file format added.
- Conversion tool: added parser for Coinmetro exchange.
- Conversion tool: added parser for Zelcore wallet.
- Conversion tool: added parser for the BnkToTheFuture platform.
- Binance parser: added new/re-named operations for Statements. ([#274](https://github.com/BittyTax/BittyTax/issues/274))
- Binance parser: added config to split BNB quantity across multiple tokens.
- Conversion tool: added parser for StakeTax.
- Nexo parser: added new export format. ([#286](https://github.com/BittyTax/BittyTax/issues/286))
- Etherscan parser: added new export formats. ([#290](https://github.com/BittyTax/BittyTax/issues/290))
- Trezor Suite parser: added new export format. ([#282](https://github.com/BittyTax/BittyTax/issues/282))
- Accounting tool: tax rates and allowance for 2023/24 and 2024/25.
- Exodus parser: added new export format. ([#200](https://github.com/BittyTax/BittyTax/issues/200))
- Accointing parser: added new export format. ([#219](https://github.com/BittyTax/BittyTax/issues/219))
- Conversion tool: added parser for Yoroi wallet.
- Celsius parser: added new export format.
- Conversion tool: added parser for CEX.IO exchange.
- Setup.py fixed for Python 3.11.
- Binance parser: added re-named operations for Statements. ([#292](https://github.com/BittyTax/BittyTax/issues/292))
- OKX parser: added new export formats. ([#293](https://github.com/BittyTax/BittyTax/issues/293))
- Exodus parser: added staking export.
- Conversion tool: added warning if duplicate rows found.
### Changed
- Binance parser: performance improvements for large data sets.
- Coinbase Pro parser: performance improvements for large data sets.
- GateHub parser: performance improvements for large data sets.
- Gravity parser: performance improvements for large data sets.
- Etherscan merger: performance improvements for large data sets.
- Etherscan merger: support merging of NFT and Internal txns exports.
- Etherscan parser: append contract address for LP tokens.
- Gravity parser: referral fee payouts.
- Binance parser: added "Large OTC trading" operation. ([#191](https://github.com/BittyTax/BittyTax/issues/191))
- Binance parser: added additional operations.
- Crypto.com parser: added "lockup_unlock" transaction type. ([#227](https://github.com/BittyTax/BittyTax/issues/227))
- Binance parser: removed "Large OTC trading".
- Etherscan parser: include address in wallet name.
- HecoInfo parser: include address in wallet name.
- BscScan parser: include address in wallet name.
- PolygonScan parser: include address in wallet name.
- SnowTrace parser: include address in wallet name.
- Coinbase parser: added "Learning Reward" transaction type.
- Coinbase parser: added "Advanced Trade Buy/Sell" transaction types. ([#269](https://github.com/BittyTax/BittyTax/issues/269))
- Binance parser: added "ETH 2.0 Staking" operation. ([#273](https://github.com/BittyTax/BittyTax/issues/273))
- Binance parser: error unrecognised operations.
- Conversion tool: updated mappings for RECAP output format.
- Bitstamp parser: added "Staking reward" transaction type.
- Crypto.com parser: added additional transaction kinds. ([#285](https://github.com/BittyTax/BittyTax/issues/285))
- KuCoin parser: make direction field case-insensitive. ([#189](https://github.com/BittyTax/BittyTax/issues/189))
- BlockFi parser: added "Referral Bonus" transaction type. ([#159](https://github.com/BittyTax/BittyTax/issues/159))
- Kraken parser: use Ledgers export for trades.
- Coinbase Pro parser: deprecated Fills parser.
- Koinly parser: allow unsupported types.
- Config: error and exit if config load fails.
- KuCoin parser: add note for withdrawals from Remark field.

## Version [0.5.0] Beta (2021-11-11)
Important:-

1. A new Note field has been added to the end of the transaction record format (column M), this is used to add a description to a transaction. It is recommended that you add the additional Note column to all your existing transaction records.

2. The `Charity-Sent` transaction type has been changed from a normal disposal (same as a `Gift-Sent`) to being a "*No Gain/No Loss*" disposal, the same as a `Gift-Spouse`. If you have used this transaction type previously we recommend you re-generate your tax reports as you may have overpaid capital gains tax.

3. The ExchangeRatesAPI and RatesAPI data sources are no longer available. Please update your `bittytax.conf` file to use the new BittyTaxAPI as shown below, this file resides in your .bittytax folder within your home directory.

```
data_source_fiat:
    ['BittyTaxAPI']
```

### Fixed
- Accounting tool: "xlrd.biffh.XLRDError: Excel xlsx file; not supported" Exception. ([#36](https://github.com/BittyTax/BittyTax/issues/36))
- Coinbase parser: added support for Convert transactions. ([#46](https://github.com/BittyTax/BittyTax/issues/46))
- Coinbase parser: mis-classifying trade as gift-received. ([#47](https://github.com/BittyTax/BittyTax/issues/47))
- Accounting tool: unexpected treatment of withdrawal fees (transfers_include=False). ([#56](https://github.com/BittyTax/BittyTax/issues/56))
- Accounting tool: assets which only have matched disposals are not shown in holdings report. ([#60](https://github.com/BittyTax/BittyTax/issues/60))
- Coinbase Pro parser: fills export, buy quantity missing fee.
- Price tool: list command returns error. ([#86](https://github.com/BittyTax/BittyTax/issues/86))
- Price tool: -ds option returns "KeyError: 'price'" exception.
- Conversion tool: strip whitespace from header.
- Accounting tool: Charity-Sent should be a "No Gain/No Loss" disposal. ([#77](https://github.com/BittyTax/BittyTax/issues/77))
- Accounting tool: The "ten day" rule for companies, should match the buy to sell, not sell to buy-back. ([#131](https://github.com/BittyTax/BittyTax/issues/131))
- Kraken parser: Trading pair split broken for XTZ/GBP. ([#124](https://github.com/BittyTax/BittyTax/issues/124))
- Binance parser: Removed "Unexpected Coin content" error. ([#132](https://github.com/BittyTax/BittyTax/issues/132)) 
- Trezor parser: Timestamp is GMT+1.
- Etherscan parser: "Sell Quantity" should be zero for failed withdrawals.
- BscScan parser: "Sell Quantity" should be zero for failed withdrawals.
- HecoInfo parser: "Sell Quantity" should be zero for failed withdrawals.
- Nexo parser: Timestamp is CET. ([#188](https://github.com/BittyTax/BittyTax/issues/188))
### Added
- Etherscan parser: added internal transactions export.
- Binance parser: added cash deposit and withdrawal exports.
- Binance parser: added statements export.
- Bitfinex parser: new "Trades" data file format added. ([#41](https://github.com/BittyTax/BittyTax/issues/41))
- Bittrex parser: new deposits data file format added.
- Coinbase parser: new config "coinbase_zero_fees_are_gifts" added.
- Accounting/Conversion tool: support for milli/microsecond timestamps.
- Accounting tool: export option for transaction records with prices.
- Price/Accounting tool: support for duplicate symbol names. ([#34](https://github.com/BittyTax/BittyTax/issues/34))
- Price tool: search option (-s) added to list command.
- Price tool: data source (-ds) option added to list command.
- Accounting tool: config for allowable cost attribution.
- Accounting tool: integrity check (disposals between transfers).
- Accounting tool: warning given if disposal detected between transfers.
- Accounting tool: integrity check (audit balances against section 104 pools).
- Accounting tool: skip integrity check (--skipint) option added.
- Accounting tool: new Note field added to transaction record format.
- Accounting tool: note field added to income report.
- Conversion tool: note field added to the Excel and CSV output.
- Accounting tool: new config "transfer_fee_disposal" added (transfers_include=False). ([#56](https://github.com/BittyTax/BittyTax/issues/56))
- Accounting tool: Excel files with worksheet names prefixed with '--' are ignored by the import.
- Accounting tool: tax rates and allowance for 2021/22.
- Accounting tool: tax rules for UK companies.
- Accounting tool: tax rules option (--taxrules) added.
- Local currency support.
- Accounting tool: new config "transfer_fee_allowable_cost" added.
- Conversion tool: allow wildcards in filenames.
- Conversion tool: added dictionary to DataRow.
- Conversion tool: "Savings & Loans" parser category added.
- Conversion tool: convert_currency method added to DataParser.
- Conversion tool: added parser for BlockFi.
- Conversion tool: added parser for Celsius.
- Conversion tool: added parser for Coinomi wallet.
- Conversion tool: added parser for Blockchain.com wallet.
- Conversion tool: convert multiple Excel worksheets.
- KuCoin parser: added new trade history exports.
- KuCoin parser: added deposit/withdrawal exports.
- HitBTC parser: added new trade history export.
- Electrum parser: new data file format added.
- Accounting tool: added dictionary to TransactionRow.
- New data source "Frankfurter" added for fiat exchange rates.
- Ledger Live parser: new data file format added.
- New data source "BittyTaxAPI" added for fiat exchange rates.
- Coinfloor parser: new "trades" data file format added.
- Gravity parser: new data file format added.
- Etherscan parser: new "Transactions" data file format added.
- Conversion tool: added parser for BscScan explorer.
- Conversion tool: specify the local currency of the "Value" headers.
- Conversion tool: added parser for Exodus wallet.
- Conversion tool: added parser for Zerion explorer.
- Conversion tool: added parser for Helium wallet and explorer.
- Conversion tool: added parser for Accointing accounting data.
- Bitfinex parser: new "movements" data file format added.
- Accounting tool: new transaction types Lost and Airdrop added.
- Binance parser: added trades statement export format.
- Conversion tool: added parser for HecoInfo explorer.
- Conversion tool: added parser for Trezor Suite.
- Binance parser: added new statement export format.
- Nexo parser: added new export format.
- Conversion tool: added merge parser for Etherscan.
- Conversion tool: added merge parser for BscScan.
- Conversion tool: added merge parser for HecoInfo.
- BscScan parser: new "Transactions" data file format added.
- HecoInfo parser: new "Transactions" data file format added.
- KuCoin parser: added new trade history export.
- Coinbase parser: new "Transaction history" data file format added.
### Changed
- Conversion tool: UnknownAddressError exception changed to generic DataFilenameError.
- Binance parser: use filename to determine if deposits or withdrawals.
- Binance parser: updated quote assets via new script.
- Crypto.com parser: added new "Supercharger" transaction types. ([#38](https://github.com/BittyTax/BittyTax/issues/38))
- Coinbase parser: added Coinbase Earn/Rewards Income transactions.
- Coinbase parser: get value (from spot price) where possible.
- Bittrex parser: added market buy/sell transactions.
- Ledger Live parser: fees now optional, as missing from ERC-20 wallets.
- Bitstamp parser: fees now optional.
- Accounting tool: same day pooling debug now only shows the pooled transactions.
- Accounting tool: section 104 debug also shows matched transactions.
- Crypto.com parser: added "campaign_reward" transaction type. ([#64](https://github.com/BittyTax/BittyTax/issues/64))
- Elecrum parser: Note field is mapped from 'label'.
- HandCash parser: Note field is mapped from 'note'.
- Qt Wallet parser: Note field is mapped from 'Label'.
- Trezor parser: Note field is mapped from 'Address Label'.
- Accounting tool: get value for fee if matching buy/sell asset has zero quantity or no price.
- Accounting tool: don't drop zero quantity buy/sell if fee value present.
- Accounting tool: ordering of all transactions when transfers_include=False.
- Ledger Live parser: added "FEES" and "REVEAL" operation types. ([#79](https://github.com/BittyTax/BittyTax/issues/79))
- Binance parser: added "Referrer rebates" operation type.
- Command line arguments now used locally instead of stored globally.
- Price tool: PriceData requires data source list to initialise.
- Conversion tool: all parsers updated to use DataRow dictionary.
- Crypto.com parser: added "crypto_to_van_sell_order" transaction type.
- Nexo parser: check for unconfirmed transactions.
- Qt Wallet parser: added "Masternode Reward" type.
- Qt Wallet parser: added support for VeriCoin-Qt wallet.
- Bittrex parser: filter unauthorised/cancelled withdrawals. ([#108](https://github.com/BittyTax/BittyTax/issues/108))
- Coinbase parser: added EUR and USD accounts.
- Conversion tool: refactored parsers to use kwargs.
- Conversion tool: better error handling for IOError.
- Increase data source API timeout to 30 seconds.
- Accounting tool: use fixed value (when specified) for counter asset prices.
- Accounting tool: don't store fixed value for transfers.
- Accounting tool: refactored import_records.py to use dictionary.
- Binance parser: added "POS savings interest" and "Savings Interest" operations. ([#137](https://github.com/BittyTax/BittyTax/issues/137))
- Binance parser: added "Super BNB Mining" operation.
- Crypto.com parser: added "supercharger_reward_to_app_credited" transaction type.
- Crypto.com parser: improved 'Native Amount' handling.
- Crypto.com parser: added "council_node_deposit_created" transaction type.
- Etherscan parser: add "Method" as a note.
- BscScan parser: add "Method" as a note.
- HecoInfo parser: add "Method" as a note.
- Config: transfers_include to False.
- Config: transfer_fee_allowable_cost to True.
### Removed
- Accounting tool: skip audit (-s or --skipaudit) option removed.
- Accounting tool: updated transactions debug removed.
- Config: ExchangeRatesAPI removed. ([#102](https://github.com/BittyTax/BittyTax/issues/102))

## Version [0.4.3] Beta (2020-12-04)
Important:- if upgrading, please remove your price data cache file for CryptoCompare: `~/.bittytax/cache/CryptoCompare.json` (see Issue [#29](https://github.com/BittyTax/BittyTax/issues/29))
### Fixed
- UserWarning: Must have at least one data row in in add_table().
- AttributeError: 'module' object has no attribute 'UTC'. ([#27](https://github.com/BittyTax/BittyTax/issues/27))
- Crypto.com parser: fix date parser.
- Incorrect price data for stablecoins via CryptoCompare. ([#29](https://github.com/BittyTax/BittyTax/issues/29))
### Added
- Conversion tool: added parser for CGTCalculator.
- Conversion tool: added parser for Nexo.
- Conversion tool: added parser for Kraken.
- HitBTC parser: new data file format added.
### Changed
- Hotbit parser: Negative fees are now set to zero.
- Accounting tool: Drop buy/sell/fee transactions of zero quantity.
- Crypto.com parser: Add support for referral_gift transaction type.

## Version [0.4.2] Beta (2020-10-30)
### Fixed
- Cell conversion of imported Excel data safer for python 2.
- Circle parser: filter out other currency symbols '£€$'.
- Cryptsy parser: sell/buy quantities already had fee included.
- Cryptopia parser: calculations rounded to 8 decimal places.
- Tqdm workaround (https://github.com/tqdm/tqdm/issues/777).
- Ledger Live parser: unrecognised operation type 'IN'.
- TradeSatoshi parser: calculations rounded to 8 decimal places.
- Trezor parser: "self" payment exception.
- Electrum parser: timestamp is in local time.
- KeyError: 'bpi' exception. ([#21](https://github.com/BittyTax/BittyTax/issues/21))
- Python 3.x compatibility. ([#20](https://github.com/BittyTax/BittyTax/issues/20))
- Conversion tool: Python 2, UnicodeDecodeError exception.
### Added
- Conversion tool: added parser for CoinTracking.info accounting data.
- Conversion tool: added parser for Gravity (Bitstocks) exchange.
- Etherscan parser: added ERC-20 tokens and ERC-721 NFTs exports.
- Bittrex parser: new data file format added.
- Coinbase Pro parser: new "Account Statement" data file format added.
- Coinbase parser: new "Transaction history" data file format added.
- Coinfloor parser: new "Deposit and Withdrawal" data file format added.
- Ledger Live parser: new data file format added.
- GateHub parser: new data file format added.
- Trezor parser: try and get symbol name from filename.
- Electrum parser: new data file format added (ElectrumSV).
- Conversion tool: added parser for Hotbit exchange.
- Conversion tool: added parser for Liquid exchange.
- Conversion tool: added parser for Energy Web explorer.
- Qt Wallet parser: recognise Namecoin operations.
- Qt Wallet parser: warning when skipping unconfirmed transactions.
- Conversion tool: added extra debug.
- Uphold parser: new data file format added.
- Poloniex parser: new "trades" data file format added.
- Poloniex parser: new "distributions" data file format added.
- Conversion tool: added colour bands to Excel output file.
- Binance parser: new "deposit" and "withdrawal" data file formats added.
- Accounting tool: new transaction types added (Staking, Interest, Dividend).
- Conversion tool: added parser for Crypto.com app.
- Accounting tool: added disclaimer to footer of PDF.
- Accounting tool: validate tax year argument.
- Price tool: added data source (-ds) argument.
- Accounting tool: new transaction type Gift-Spouse added.
- Coinbase Pro parser: new "Fills Statement" data file format added.
- Price tool: added list asset command.
### Changed
- Sort wallet names in audit debug as case-insensitive.
- Data source names in config are now case-insensitive.
- Accounting/Price tool: display error message if data source name unrecognised.
- Price tool: display error message if date is invalid.
- Conversion tool: set default font size in Excel workbook.
- Accounting/Price tool: don't display warning if the price data cache file does not exist.
- Qt Wallet parser: "payment to yourself" becomes withdrawal with just fee.
- HandCash parser: identify transactions to other users as gifts.
- Qt Wallet parser: get symbol name from "Amount" if available.
- Qt Wallet parser: -ca option takes precedence over any symbol name found in the data file.
- Conversion tool: Excel currency format changed to improve compatibility.
- Price tool: added commands for latest and historic prices.
- Price tool: quantity is now an optional argument, -q or --quantity is not required.

## Version [0.4.1] Beta (2020-07-25)
### Fixed
- Prevent a division by zero when calculating the fee proceeds.
- Exception UnboundLocalError: local variable 'url' referenced before assignment.
- Tax year end was excluding 5th April.
### Added
- Conversion tool: added parser for Interactive Investor stocks and shares.
### Changed
- Conversion tool: colour highlight element in row for parser failures.
- Accounting tool: colour highlight element in row for import failures.

## Version [0.4.0] Beta (2020-07-18)
### Added
- Accounting tool: colour output and progress bars/spinner.
- Conversion tool: colour output.
- Price tool: colour output.
### Changed
- Accounting tool: use latest price when a historic price is not available.

## Version [0.3.3] Beta (2020-06-29)
### Fixed
- Exception if transaction records input file contains less than the expected 12 columns. ([#5](https://github.com/BittyTax/BittyTax/issues/5))
- Historic or fixed fee indicator is incorrect when transaction is pooled. ([#7](https://github.com/BittyTax/BittyTax/issues/7))
- Tax-free allowance for 2021 missing. ([#13](https://github.com/BittyTax/BittyTax/issues/13))
- Circle Parser: added "fork" transaction type. ([#11](https://github.com/BittyTax/BittyTax/issues/11))
- Trezor Parser: wallets without labelling. ([#10](https://github.com/BittyTax/BittyTax/issues/10))
- Bitfinex Parser: calculations rounded to 8 decimal places. ([#14](https://github.com/BittyTax/BittyTax/issues/14))
- Conversion tool: python 2 raised exception if file format was unrecognised or file missing. ([#9](https://github.com/BittyTax/BittyTax/issues/9))
- Accounting tool: handle exception if input file is missing. ([#15](https://github.com/BittyTax/BittyTax/issues/15))
- Accounting tool: python 2 handle utf-8 characters in Excel file.
### Added
- Conversion tool: added parser for HandCash wallet.
### Changed
- Trezor Parser: fees are now included separately.

## Version [0.3.2] Beta (2020-04-11)
### Fixed
- Missing packages in setup.py.

## Version [0.3.0] Beta (2020-04-11)
### Fixed
- Proceeds 4x warning was missing from PDF.
### Added
- Conversion tool: Improved exception handling.
- Accounting tool: Identify if asset values are fixed or from historic price data.
- Accounting tool: PDF report output.
### Changed
- Accounting tool: Timestamps normalised to local time only for Buy/Sell transactions.
- Accounting tool: Made fees optional for Buy/Sell transactions.

## Version [0.2.1] Beta (2020-03-07)
### Fixed
- Tax summary: Gains in the year should exclude losses.
- Bittrex parser: Adjust quantity for partially filled orders.
### Added
- HitBTC exchange data files.
- KuCoin trades data file.
- Improved fee handling, including 3rd asset fees.
### Changed
- Conversion tool: Changed Excel spreadsheet style and added file properties.

## Version [0.2.0] Beta (2019-10-30)
### Fixed
- Bitfinex parser: wallet name typo.
- Conversion tool: use repr when parsing numbers in excel files to ensure no precision is lost.
- Coinbase: updated with new TransactionsReport header.
- Gatehub parser: exchange transactions with missing component incorrectly handled when --append option used.
### Added
- Audit: output transaction record in debug.
- Bittrex: new data file format for deposits and withdrawals added.
- Conversion tool: Support for Excel as output file format.
- Conversion tool: New --duplicates argument added to remove duplicate input rows across data files.
- Conversion tool: New -o argument added to specify an output filename for Excel or CSV files
- Accounting tool: Importing transaction records from an Excel file.
### Changed
- Remove trailing zeros from CSV output and other places in logging.
- TID's (Transaction ID) are now allocated in time order sequence.

## Version [0.1.4] Beta (2019-08-28)
### Fixed
- Audit function failure due to missing sort methods.
- More robust error handling for data source historic prices.
- Poloniex Withdrawals parser failure.
- Setup.py failing for Windows.
- Set encoding of stdout/sdterr to be utf-8.
- Re-raising exception failure in Python 3.
### Changed
- Conversion tool: The append option now appends the original data as extra columns in the CSV output.

## Version [0.1.3] Beta (2019-08-14)
### Fixed
- Bitstamp parser: added missing type 'Ripple deposit'.
- Coinbase Pro parser: filter "fee" transactions.
- Validate symbol is not missing for latest price response from data source.
- Poloniex parser: workaround to fix rounding issues found in recent trading history exports.
- Data parser: only match headers which are of the same number of fields.
### Added
- Bittrex: new data file format for trades added.
- TradeSatoshi: new data file format for deposits and withdrawals added.
- Conversion tool can now support data files with different CSV delimiters.
- Conversion tool has debug option.
- Conversion tool raises warning if 15-digit precision exceeded (Excel limit).
- Conversion tool: added option to output in Recap import CSV format.
### Removed
- Negative balance warning in a Section 104 holding.
- Logging removed from within config module.
### Changed
- Logging is now initialised by each tool, instead of within the `config.py` module.
- Conversion tool now outputs logging to `stderr` so it will be filtered when piping into `bittytax`.
- The `pricedata.py` module has been renamed `valueasset.py`, and main function moved to new `price.py` module.
- Package layout restructured, added subfolders for price and conv tools.
- Refactored code for "all_handler" data parsers.

## Version [0.1.2] Beta (2019-06-30)
### Fixed
- Fix for 'get_average_cost' exception when debug enabled.
- Same-day buy pools should the use the timestamp of earliest transaction, not the latest, this prevents the possibility of a negative balance.
- Circle parser: added missing transaction types, 'internal_switch_currency' and 'switch_currency'.
### Added
- Exchange data files: Wirex, Binance.
- Poloniex parser: added new withdrawalHistory.csv data format.
- Bitfinex exchange data files.

## Version [0.1.1] Beta (2019-05-29)
### Fixed
- Default bittytax.conf file was not being created when BittyTax was installed from a package, config file is now created at runtime if one does not already exist.

## Version [0.1.0] Beta (2019-05-23)
This is the initial beta release. Although it has been throughly tested, it's possible that your specific wallet/exchange data file contains data which was not programmed for. Please raise an issue if you find any problems.
### Added
- Command line tools for cryptoasset accounting, auditing and UK tax calculations (Capital Gains/Income Tax).
- Wallet data files supported: Electrum, Ledger Live, Qt Wallet, Trezor.
- Exchange data files supported: Bitstamp, Bittrex, ChangeTip, Circle, Coinbase, Coinbase Pro, Coinfloor, Cryptopia, Cryptsy, Gatehub, OKEx, Poloniex, TradeSatoshi, Uphold.
- Explorer data files supported: Etherscan.

[Unreleased]: https://github.com/BittyTax/BittyTax/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/BittyTax/BittyTax/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/BittyTax/BittyTax/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/BittyTax/BittyTax/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/BittyTax/BittyTax/compare/v0.4.3...v0.5.0
[0.4.3]: https://github.com/BittyTax/BittyTax/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/BittyTax/BittyTax/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/BittyTax/BittyTax/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/BittyTax/BittyTax/compare/v0.3.3...v0.4.0
[0.3.3]: https://github.com/BittyTax/BittyTax/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/BittyTax/BittyTax/compare/v0.3.0...v0.3.2
[0.3.0]: https://github.com/BittyTax/BittyTax/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/BittyTax/BittyTax/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/BittyTax/BittyTax/compare/v0.1.4...v0.2.0
[0.1.4]: https://github.com/BittyTax/BittyTax/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/BittyTax/BittyTax/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/BittyTax/BittyTax/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/BittyTax/BittyTax/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/BittyTax/BittyTax/releases/tag/v0.1.0
