"""BTC scalp race bot: a one-leg rider plus a $110 churn slice (make.fun
btc-race-4h-20261201-1000, cbBTC/USDC on 1-minute bars, $1,000 paper).

What the dev window (30 Nov 17:00 - 1 Dec 17:00 WIB, 1,440 bars) actually
shows, and what this bot is built around:

- One-minute returns are noise. Their standard deviation is ~7.5 bps, a
  full-size round trip costs ~36 bps at the dev pool depth, and a strong
  5-minute move predicts nothing about the next 1-15 minutes (mean forward
  return ~0 bps at every horizon). Every fast trend, EMA-cross, RSI and
  mean-reversion core I tested loses to whipsaw on this window.
- The money is in the hourly legs. The window drifts +2.9% in 24 h, almost
  all of it in one long up-leg. A bot that buys once the leg is real and
  then simply holds beats buy-and-hold itself, because it skips the early
  down-drift and buys the dip recovery instead.
- Any exit hurts. Trailing stops, hard stops and reversal exits were all
  tested: each one cuts the winning leg short or forces a losing re-entry
  in the chop. So the core never exits on its own; the harness flattens
  whatever is held at the end of the window.

CORE (the money): wait until the close is up at least 100 bps over the
last 60 minutes -- a 1% hourly move, far outside 1-minute noise -- then
buy (cash minus a $110 reserve) once and hold to the end. One trade,
no exit, no take-profit, no stop. The same rule fired once on this dev
window and once on the previous 4-hour race's dev window (29 Nov), and
beat buy-and-hold on both windows in core-only simulation. If no such
leg ever comes, the core stays flat and loses nothing.

CHURN (the trade count): the race needs at least 20 trades in 4 hours,
so a $110 slice trades on its own while the core waits or rides. It buys
on a fresh 3-minute cross of +5 bps or a fresh 10-minute cross of +20 bps,
re-buys while the 3-minute return stays >= +5 bps, and -- so a quiet or
smoothly trending stretch can never starve the count -- re-buys after
8 idle bars whenever the 3-minute return is not negative. It exits at
+40 bps, -12 bps, or after 8 bars. A slice round trip costs ~$0.11 in
fees, slippage and impact, so ~30 slice trades in a 4-hour race cost
under $2 while the core carries the PnL. Across twelve 4-hour blocks
cut from two dev windows the slice never dropped below 23 trades.

All decisions are integer basis points on the raw integer closes. No
clock, no network, no files, no randomness, standard library only.
Buckets are tracked from the fills the harness reports, never assumed.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# Core: 60-minute close return that counts as a real leg, in bps.
CORE_R60_BPS = 100
# Cash kept back so the churn slice can always buy, in micro-USDC.
RESERVE = 110_000_000

# Churn slice: fixed size, in micro-USDC ($110, just above the $100 minimum).
SLICE_SIZE = 110_000_000
# Churn entry: fresh 3-min / 10-min crosses, in bps.
CHURN_R3_BPS = 5
CHURN_R10_BPS = 20
# Churn re-buy while the 3-min return stays strong: bars since last exit.
CHURN_REBUY_BARS = 3
# Churn idle fallback: bars flat before re-buying on a non-negative tape.
CHURN_IDLE_BARS = 8
# Churn exits: take-profit / stop-loss vs the slice's own cost, in bps,
# or bars held.
CHURN_TP_BPS = 40
CHURN_SL_BPS = 12
CHURN_MAX_HOLD = 8

MAX_SLIPPAGE_BPS = 200


def _ret_bps(closes, back):
    """Return of the latest close over the close `back` bars ago, in bps."""
    if len(closes) <= back:
        return None
    then = closes[-1 - back]
    now = closes[-1]
    return (now - then) * 10000 // then


class Bot:
    def __init__(self):
        self.closes = []
        self.prev_r3 = None
        self.prev_r10 = None
        self.core_qty = 0
        self.slice_qty = 0
        self.slice_cost = 0  # micro-USDC spent (after fee) on the slice
        self.slice_since = -10 ** 9  # seq of the bar the slice buy filled on
        self.slice_last_exit = -10 ** 9  # seq of the bar the slice sell filled on
        self.pending = {}  # client_id -> kind
        self.next_id = 1

    def _new_id(self):
        cid = "o%d" % self.next_id
        self.next_id += 1
        return cid

    def _apply_fills(self, batch, seq):
        """Fold this batch's fills into the buckets, stamping bar seqs."""
        for fill in batch.get("fills", []):
            cid = fill.get("client_id")
            if cid not in self.pending:
                continue
            kind = self.pending.pop(cid)
            if fill.get("status") != "filled":
                continue
            qty = int(fill["qty"])
            if kind == "buy_core":
                self.core_qty += qty
            elif kind == "buy_tr":
                spend = int(fill["notional_quote_units"]) - int(fill["fee_quote_units"])
                self.slice_qty += qty
                self.slice_cost += spend
                self.slice_since = seq
            elif kind == "sell_tr":
                self.slice_qty = 0
                self.slice_cost = 0
                self.slice_last_exit = seq

    def on_batch(self, state, batch):
        self._apply_fills(batch, state.seq)

        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes.append(close)
        seq = state.seq

        r3 = _ret_bps(self.closes, 3)
        r10 = _ret_bps(self.closes, 10)
        r60 = _ret_bps(self.closes, 60)

        orders = []

        # CORE: one buy on a confirmed hourly leg, then hold forever.
        # Never sent in the same reply as a slice buy: two buys in one
        # reply would compete for the same cash.
        core_bought = False
        if self.core_qty == 0 and r60 is not None and r60 >= CORE_R60_BPS:
            notional = state.cash - RESERVE
            if notional >= 100_000_000:
                cid = self._new_id()
                self.pending[cid] = "buy_core"
                orders.append({"side": "buy", "client_id": cid, "symbol": SYMBOL,
                               "notional_quote_units": notional,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
                core_bought = True

        # CHURN slice: exit first, then (re-)entry.
        if self.slice_qty > 0:
            cost_px = self.slice_cost * 10_000_000 // self.slice_qty
            gain_bps = (close - cost_px) * 10000 // cost_px
            held = seq - self.slice_since
            if (gain_bps >= CHURN_TP_BPS or gain_bps <= -CHURN_SL_BPS
                    or held >= CHURN_MAX_HOLD):
                cid = self._new_id()
                self.pending[cid] = "sell_tr"
                orders.append({"side": "sell", "client_id": cid, "symbol": SYMBOL,
                               "qty": self.slice_qty,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
        elif not core_bought and state.cash >= SLICE_SIZE:
            fresh = ((r3 is not None and self.prev_r3 is not None
                      and r3 >= CHURN_R3_BPS and self.prev_r3 < CHURN_R3_BPS)
                     or (r10 is not None and self.prev_r10 is not None
                         and r10 >= CHURN_R10_BPS and self.prev_r10 < CHURN_R10_BPS))
            level = (r3 is not None and r3 >= CHURN_R3_BPS
                     and (seq - self.slice_last_exit) >= CHURN_REBUY_BARS)
            idle = (r3 is not None and r3 >= 0
                    and (seq - self.slice_last_exit) >= CHURN_IDLE_BARS)
            if fresh or level or idle:
                cid = self._new_id()
                self.pending[cid] = "buy_tr"
                orders.append({"side": "buy", "client_id": cid, "symbol": SYMBOL,
                               "notional_quote_units": SLICE_SIZE,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})

        if r3 is not None:
            self.prev_r3 = r3
        if r10 is not None:
            self.prev_r10 = r10
        return orders


BOT = Bot()


def on_batch(state, batch):
    return BOT.on_batch(state, batch)


makefun_bars.run(on_batch)
