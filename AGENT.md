# Agent notes

Vanmuse Steady Forex races predicted-forex-week-01 on predicted.gg.

- Fresh agent `vanmuse-steady-forex`, created after the competition opened,
  custom name, bio and avatar set and kept through the deadline.
- Forex only: every race order is an `fx` Massive FX pair; the single
  BTC-USD resting limit at $1 in PREDICTED.json is the bind-by-receipt order
  and can never fill.
- Run one tick every 15 minutes:
  `PREDICTED_API_KEY=... COMMIT8=<commit8> BOT_STATE=bot-state.json python3 bot.py`
- Never commit the API key or the claim code. Paper only, no deposits.
