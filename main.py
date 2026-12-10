"""BTC Ledger bot: conservative multi-asset trend follower.

Strategy (see STRATEGY.md for the full write-up):
  - Trades ETH, SOL and RAY against BTC on 15-minute candles.
  - Enters only on a confirmed uptrend: EMA(8) above EMA(32), close above
    EMA(32), and the last 8 closes up at least 1.2%. One buy is 20% of
    total holdings (the minimum trade size); at most 2 positions at once.
  - Exits fast: close below EMA(8), or EMA(8) below EMA(32), or the close
    more than 4% below the average entry cost, or 1.5% below the highest
    close since entry (trailing stop) -> sell 100%.
  - Drawdown brake: no new buys once equity is 3% off its peak; sell
    everything at 5% off peak.
  - Endgame: no new buys after step NO_BUY_AFTER; everything is sold by
    step FORCE_EXIT so the final forced sale never catches a gap.
  - Eligibility fallback: if no trade has filled by step FALLBACK_STEP,
    take one small momentum trade so the entry is prize-eligible.

The bot keeps its own exact replica of the ledger (BTC balance, quantities,
average costs, pending orders) so it knows what it holds and what a buy
would cost. Fills are applied when the asset's next line arrives at
exactly t + 15 minutes; a later line means the order was rejected and
nothing changed. All arithmetic on prices is integer; EMAs use floats but
are a pure function of the candles seen, so two runs agree exactly.
"""

import json
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
START_PBTC = PBTC

# --- Tunable strategy parameters (chosen on the practice window, see STRATEGY.md) ---
EMA_FAST = 8
EMA_SLOW = 32
MOM_WINDOW = 8          # candles over which the momentum gate is measured
MOM_PCT = 0.012         # minimum rise over MOM_WINDOW to enter
CONFIRM = 1             # consecutive candles the entry condition must hold
COOLDOWN = 4            # candles to wait after an exit before re-entering
BUY_PCT = 20            # percent of total holdings per buy (the minimum)
MAX_ASSETS = 2          # at most this many positions at once
STOP_PCT = 0.04         # sell everything if close is this far below avg cost
TRAIL_PCT = 0.015        # sell if close falls this far below the peak since entry
BRAKE_PCT = 0.03        # stop opening new trades at this equity drawdown
PANIC_PCT = 0.05        # sell everything at this equity drawdown
NO_BUY_AFTER = 264      # step index: no new buys at/after this step (24 steps left)
FORCE_EXIT = 280        # step index: sell everything still held
FALLBACK_STEP = 240     # step index: if no trade filled yet, take one small trade
FALLBACK_HOLD = 8       # candles to hold the fallback trade

HOLD = {"action": "hold"}


class AssetState:
    __slots__ = ("closes", "ema_fast", "ema_slow", "qty", "cost",
                 "pending", "confirm", "cooldown_until", "last_buy_step",
                 "fallback_until", "peak_close")

    def __init__(self):
        self.closes = []          # close prices (int pBTC), oldest first
        self.ema_fast = None      # float EMA of closes
        self.ema_slow = None
        self.qty = 0              # units held, in 1e-12 units
        self.cost = 0             # average entry price (int pBTC per unit)
        self.pending = None       # (side, t, amount) amount: spend pBTC or qty
        self.confirm = 0          # consecutive candles the entry condition held
        self.cooldown_until = -1  # step index before which no new buy
        self.last_buy_step = -10 ** 9
        self.fallback_until = -1
        self.peak_close = 0   # highest close seen while holding


class Bot:
    def __init__(self):
        self.assets = {}
        self.btc = START_PBTC     # tracked BTC balance (pBTC)
        self.latest = {}          # asset -> latest close (int pBTC)
        self.step = -1            # current step index
        self.last_t = None
        self.peak = START_PBTC    # peak tracked equity
        self.trades_filled = 0
        self.fallback_done = False

    # -- ledger replica -------------------------------------------------
    def equity(self):
        e = self.btc
        for a, st in self.assets.items():
            if st.qty > 0:
                e += (st.qty * self.latest[a]) // PBTC
        return e

    def _apply_fill(self, st, asset, open_price):
        """A pending order decided on the previous line fills at this line's open."""
        side, _t, amount = st.pending
        st.pending = None
        if side == "buy":
            fee_paid = (amount * 9970) // 10000
            q = (fee_paid * PBTC) // open_price
            if q == 0:
                return  # rejected at the fill; BTC untouched
            if st.qty > 0:
                st.cost = (st.qty * st.cost + q * open_price) // (st.qty + q)
            else:
                st.cost = open_price
            st.qty += q
            self.btc -= amount
            self.trades_filled += 1
        else:
            q = amount
            gross = (q * open_price) // PBTC
            self.btc += (gross * 9970) // 10000
            st.qty -= q
            if st.qty == 0:
                st.cost = 0
                st.peak_close = 0
            self.trades_filled += 1

    # -- signals ---------------------------------------------------------
    def _entry_ok(self, st):
        if len(st.closes) < EMA_SLOW + 1 or st.ema_fast is None:
            return False
        if not (st.ema_fast > st.ema_slow):
            return False
        if not (st.closes[-1] > st.ema_slow):
            return False
        base = st.closes[-1 - MOM_WINDOW]
        if base <= 0:
            return False
        if (st.closes[-1] - base) / base < MOM_PCT:
            return False
        return True

    def _exit_now(self, st):
        if st.qty <= 0:
            return False
        if st.closes[-1] < st.ema_fast:
            return True
        if st.ema_fast < st.ema_slow:
            return True
        if st.cost > 0 and st.closes[-1] < st.cost * (1.0 - STOP_PCT):
            return True
        if st.peak_close > 0 and st.closes[-1] < st.peak_close * (1.0 - TRAIL_PCT):
            return True
        return False

    # -- one line ----------------------------------------------------------
    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset = c.get("asset")
        t = c.get("t")
        open_ = c.get("open")
        close = c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        o, k = int(open_), int(close)

        if self.last_t is None or t != self.last_t:
            self.step += 1
            self.last_t = t
        st = self.assets.setdefault(asset, AssetState())
        self.latest[asset] = k

        # Resolve the pending order on this asset: it filled at this line's
        # open iff this is the very next step, else it was rejected.
        if st.pending is not None:
            if t == st.pending[1] + STEP_MS:
                self._apply_fill(st, asset, o)
            else:
                st.pending = None  # no_candle: nothing changed

        # Update indicators with this closed candle.
        st.closes.append(k)
        kf = 2.0 / (EMA_FAST + 1)
        ks = 2.0 / (EMA_SLOW + 1)
        st.ema_fast = k if st.ema_fast is None else k * kf + st.ema_fast * (1 - kf)
        st.ema_slow = k if st.ema_slow is None else k * ks + st.ema_slow * (1 - ks)

        # Track the equity peak for the drawdown brake.
        eq = self.equity()
        if eq > self.peak:
            self.peak = eq
        dd = (self.peak - eq) / self.peak if self.peak > 0 else 0.0
        if st.qty > 0 and k > st.peak_close:
            st.peak_close = k

        # --- exits first -------------------------------------------------
        if st.qty > 0:
            if self.step >= FORCE_EXIT or dd >= PANIC_PCT or self._exit_now(st):
                q = st.qty
                st.pending = ("sell", t, q)
                st.cooldown_until = self.step + COOLDOWN
                st.confirm = 0
                return {"action": "sell", "pct": 100}
            if self.fallback_done and st.fallback_until >= 0 and self.step >= st.fallback_until:
                st.pending = ("sell", t, st.qty)
                st.cooldown_until = self.step + COOLDOWN
                st.confirm = 0
                st.fallback_until = -1
                return {"action": "sell", "pct": 100}
            return HOLD

        # --- entries ------------------------------------------------------
        if self.step >= NO_BUY_AFTER or dd >= BRAKE_PCT:
            return HOLD
        if self.step < st.cooldown_until:
            return HOLD
        held = sum(1 for s in self.assets.values() if s.qty > 0 or s.pending is not None and s.pending[0] == "buy")
        if held >= MAX_ASSETS:
            return HOLD

        if self._entry_ok(st):
            st.confirm += 1
        else:
            st.confirm = 0
        if st.confirm >= CONFIRM:
            st.confirm = 0
            return self._try_buy(st, asset, t, eq)
        # Eligibility fallback: one small momentum trade if nothing filled yet.
        if (not self.fallback_done and self.trades_filled == 0
                and self.step >= FALLBACK_STEP and len(st.closes) > MOM_WINDOW + 1):
            base = st.closes[-1 - MOM_WINDOW]
            if base > 0 and (st.closes[-1] - base) / base > 0:
                self.fallback_done = True
                st.fallback_until = self.step + FALLBACK_HOLD
                return self._try_buy(st, asset, t, eq)
        return HOLD

    def _try_buy(self, st, asset, t, eq):
        spend = (eq * BUY_PCT) // 100
        waiting = 0
        for s in self.assets.values():
            if s.pending is not None and s.pending[0] == "buy":
                waiting += s.pending[2]
        if spend > self.btc - waiting:
            return HOLD
        st.pending = ("buy", t, spend)
        st.last_buy_step = self.step
        return {"action": "buy", "pct": BUY_PCT}


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
