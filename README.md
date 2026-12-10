# btc-ledger-trade-14-assets

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/peterskathleen800/btc-ledger-trade-14-assets/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/peterskathleen800/btc-ledger-trade-14-assets/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Entry for the make.fun bounty "BTC Ledger: Trade 14 Assets, Keep the Most BTC".

A conservative trend-following bot that starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles. It only buys on a confirmed uptrend (EMA(8) above EMA(32), close above EMA(32), last 8 closes up at least 1.2%), never risks more than 40% of holdings across at most two positions, and exits fast — below EMA(8), on a 4% cost stop, or on a 1.5% trailing stop — because the score is final BTC times one minus the worst drawdown, so a shallow drawdown matters as much as the gain. See [STRATEGY.md](STRATEGY.md) for the full rules.

On the kit's practice window (2026-12-01 to 2026-12-04) it scores 1.0122 (final 1.0190 BTC, worst drawdown 0.67%, 18 trades), against 1.0000 for holding and 0.6209 for the kit's momentum baseline.

## Run it

```sh
python3 main.py
```

The bot reads one JSON candle per line on stdin and writes one JSON decision per line on stdout (`{"action":"hold"}`, `{"action":"buy","pct":20}` or `{"action":"sell","pct":100}`). Standard library only, no network, fully deterministic.

---

<sub>Entered on [make.fun](https://make.fun/?ref=1qwprxvn&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
