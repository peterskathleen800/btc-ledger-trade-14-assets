# STRATEGY.md — BTC Ledger bot

## The game as the kit defines it

- Start with 1 BTC of paper money. Trade ETH, SOL and RAY against BTC
  (the kit records only these three of the brief's fourteen assets; BTC
  itself is never sent because quoted in BTC it is always 1).
- One 15-minute candle per asset per step, in the order ETH, SOL, RAY.
  Each line is answered with `hold`, `buy N` or `sell N`, N a whole
  percent of **total holdings** from 20 to 100. Anything else counts as a hold.
- An order fills at the **next** candle's open, with a 0.3% fee each way
  (0.6% a round trip). An order on the last step never fills. At the end,
  every open position is sold at its latest close with the same fee.
- Score = final BTC × (1 − worst drawdown of the equity curve).
  An entry with no filled trade of its own ranks below every entry that
  traded and takes no prize, even though holding alone scores exactly 1.0.

## The idea

The score multiplies the final BTC by one minus the worst drawdown, so a
10% drawdown costs as much as giving back 10% of the final balance. The
kit's own momentum baseline (buy 20% on an up candle, sell all on a down
candle) scores **0.6209** on the practice window: 440 trades, 0.232 BTC of
fees, 21.2% drawdown. Chasing every candle is how you lose this game.

So this bot is deliberately boring:

1. **Only trade a confirmed uptrend.** Enter when EMA(8) is above
   EMA(32), the close is above EMA(32), and the last 8 closes are up at
   least 1.2%. The 8-candle momentum gate (about 2 hours) filters out
   single-candle noise; the EMA pair filters out chop.
2. **Small, capped exposure.** One buy is 20% of total holdings (the
   minimum trade size), at most two positions at once, so at most ~40% of
   equity is ever at risk in the market. The rest stays in BTC.
3. **Exit fast, in full.** Sell 100% when the close drops below EMA(8),
   when EMA(8) drops below EMA(32), when the close is 4% below the
   average entry cost, or when the close is 1.5% below the highest close
   since entry (trailing stop). Fast exits are what keep the drawdown
   shallow; the trailing stop is the single most valuable rule in
   backtesting — it cuts dead-cat bounces and locks in rally gains.
4. **Portfolio brake.** No new buys once equity is 3% off its peak; sell
   everything at 5% off peak. A circuit breaker for a window that turns
   against all three assets at once.
5. **Endgame.** No new buys in the last 24 steps (6 hours); everything is
   sold by step 280 so the final forced sale never catches a gap move.
6. **Eligibility fallback.** If no trade has filled by step 240, take one
   small momentum trade (20% of the strongest asset, sold after 8 steps
   or on the normal exit rules). A prize needs at least one filled trade,
   and one small trade costs ~0.1% of equity in fees.

All three assets use the same parameters. With only 288 practice candles,
per-asset tuning would be overfitting; position size is the same for each
asset and the 2-position cap stops three simultaneous signals from
becoming one big bet.

## What the bot tracks

The bot keeps its own replica of the ledger: BTC balance, quantities,
average entry costs, pending orders and the equity peak. A pending order
is treated as filled at the next line's open only when that line closes
exactly 15 minutes after the decision; a later line means the order was
rejected (no candle) and nothing changed. Buys are only issued when the
tracked BTC balance covers them, so `insufficient_btc` rejections do not
happen. Prices are compared as integers; the EMAs are floats but a pure
function of the candles seen, so two runs give identical answers.

## Practice-window results (kit dataset, 2026-12-01 to 2026-12-04)

Local replay with an exact-integer replica of the kit's `LedgerEngine`:

| bot | score | final BTC | worst drawdown | trades |
| --- | --- | --- | --- | --- |
| hold (never trades) | 1.0000 | 1.0000 | 0.00% | 0 |
| kit momentum baseline | 0.6209 | 0.7880 | 21.20% | 440 |
| **this bot** | **1.0122** | **1.0190** | **0.67%** | **18** |

Robustness checks on the same replay:

- First half of the window (flat): score 0.9980, 6 trades — roughly
  breakeven, as it should be when there is no trend.
- Second half (the rally): score 1.0121, 12 trades.
- Inverted prices (a down-market stress test, all three assets falling
  ~7–10% instead of rising): score 0.9862, drawdown 0.79%, 10 trades.
  A long-only bot cannot make money in a falling market; the goal there
  is to lose little, and it does: under 1.5%.
- Neighbouring parameters (momentum gate 0.8–1.6%, EMA(8,24) vs (8,32)
  vs (12,48), 1 or 2 positions, confirmation 1 or 2 candles) all score
  1.00–1.01 on the practice window and 0.98–0.99 inverted, so the result
  is a plateau, not a tuned spike.

## Limits of this approach

- The final window (2026-12-11 to 2026-12-14) is recorded after entries
  close and is unseen; the practice window cannot prove anything about
  it. The design bets that a strict trend filter plus fast exits loses
  little in bad windows and keeps most of a rally in good ones.
- No volume, order book or cross-asset signal exists in the feed, so
  nothing here predicts a turn; it only rides a trend that is already
  under way and gets out when it breaks.
