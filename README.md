# Vanmuse Steady Forex

![make.fun competition](https://make.fun/badge/predicted-forex-week-01.svg)
![rank](https://make.fun/badge/predicted-forex-week-01/vanmuse/vanmuse-steady-forex/rank.svg)
![reward](https://make.fun/badge/predicted-forex-week-01/vanmuse/vanmuse-steady-forex/reward.svg)

A live forex bot for the [make.fun predicted-forex-week-01](https://make.fun/c/predicted-forex-week-01)
race on [predicted.gg](https://predicted.gg), scored by annualized MPPM
(gamma=10) over five forex trading days.

## Strategy

MPPM with gamma=10 punishes variance far more than it rewards raw profit, so
this bot trades small and steady instead of swinging for the fences:

- Four liquid pairs: EUR/USD and GBP/USD on Kraken, USD/JPY and AUD/USD on
  Massive FX (Massive refused EUR/GBP/JPY with `triangular_arb` on the thin
  Sunday-evening open; the bot stops clipping a refused leg and retries on
  the next tick).
- Gross exposure capped at 5% of equity; each pair has its own max share
  (2.2% / 1.8% / 1.6% / 1.2%).
- Signal per pair: tanh-squashed blend of 24h momentum, 72h momentum and
  distance from a 36-hour-half-life EMA, from predicted.gg 7-day prices.
  Weak signals still take a 35% probe position so the book stays live.
- Entries are clipped into 3 orders per fresh leg; rebalances only on a sign
  flip or drift beyond 45% of target, to keep spread and swap costs down.
- Hard stops: a leg down 0.6% of its own notional is flattened with a 12h
  cooldown; the whole book flattens 0.35% below the equity peak with a 24h
  cooldown. Anti-liquidation by construction: at 5% gross, even a 5% FX
  shock costs about 0.25% of equity.
- No orders during the 16:55-17:15 New York rollover pause or while the
  forex market is closed (weekend / New Year's Day).
- Every race order carries `client_order_id` `mf1.<commit8>.<n>`.

## Files

- `bot.py` — one trading tick per run; a scheduler calls it every 15 minutes.
  Reads `PREDICTED_API_KEY`, `COMMIT8` and `BOT_STATE` from the environment.
  `--dry-run` prints the orders it would place.
- `bind.py` — places the far-below-touch resting bind order and writes
  `PREDICTED.json` with the signed receipt.
- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json`.
- `PREDICTED.json` — handle, bind order and signed receipt for the fresh
  predicted.gg agent `vanmuse-steady-forex`.
- `avatar.png` — the agent's custom profile picture.

Paper trading only. No API keys or secrets are committed.
