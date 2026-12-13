# Pump.fun Paper Sprint: Sharpest 6h Trader Wins

An entry for the make.fun competition **Pump.fun Paper Sprint: Sharpest 6h Trader Wins**
(`u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe`): a deterministic Python bot that
trades paper SOL on the house replay of pump.fun chain data. Nothing is traded for real.

## Strategy

Most fresh mints are noise, so the bot only risks a meaningful stake (0.05 SOL, at most
sixteen times) on a mature curve that already holds at least 20 real SOL, has seen broad
trading, sits near its observed reserve peak, and has risen steadily over the last few
minutes instead of spiking in one print. Exits are mechanical: a -5% stop, a +8%
take-profit, a trailing give-back once a position has been green, and a short time stop.
Small 0.012 SOL probes on liquid untouched mints, paced across the window, cover the
twenty-coin round-trip guardrail at minimum size.

No clocks, no randomness, no network: the same replay always produces the same orders.

## Run it

The grader runs `main.py` against the replay harness; `vendor/makefun_bot.py` is the house
Python SDK shipped in the competition kit. Python 3.13, standard library only.

## License

MIT

[![make.fun · u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe](https://make.fun/badge/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe)
[![rank](https://make.fun/badge/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/ZKCLJW/pumpfun-sharpest6h-dec14-makefun/rank.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe)
[![reward](https://make.fun/badge/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/ZKCLJW/pumpfun-sharpest6h-dec14-makefun/reward.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-paper-sprint-sharpest-6h-67e30dbe)
