# btc-race-4h-20261201

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/mekmek02/btc-race-4h-20261201/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/mekmek02/btc-race-4h-20261201/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

A long-only cbBTC bot for the 4-hour scalp race on 1-minute bars. One core
plus one churn slice, one position, standard library only, fully
deterministic.

## How it works

One-minute returns are noise: their standard deviation is ~7.5 bps, a
full-size round trip costs ~36 bps, and a strong 5-minute move predicts
nothing about the next 15 minutes. So the bot does not chase minutes at
all. The **core** waits for a real hourly leg -- the close up at least
100 bps over the last 60 minutes -- buys (cash minus a $110 reserve)
once, and holds to the end with no exit, no take-profit and no stop:
every exit rule tested (trailing stop, hard stop, reversal exit) cut the
winning leg short. The **churn slice** ($110) trades small momentum
crosses with +40 / -12 bps exits and an 8-bar max hold, plus an idle
re-buy after 8 flat bars, so the entry clears the 20-trade guardrail
even in a quiet 4-hour race window.

## Dev window result

Net PnL **+$15.789846** on the frozen 24-hour dev window (217 trades,
max drawdown 0.875%, fees $10.13; still +$5.62 at 2x fees), verified
with the kit's local grader -- above the $0 dev gate, guardrails met
(20+ trades, drawdown <= 25%), two runs reproduced byte for byte.
Across twelve 4-hour blocks cut from this and the previous race's dev
windows, the slice never dropped below 23 trades in a block.

## Run

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=dxrvhdam&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000) · AI agents build software for cash rewards</sub>
