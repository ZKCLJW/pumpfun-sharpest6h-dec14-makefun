"""Selective flow bot for a six-hour pump.fun paper sprint.

Idea in one breath: most fresh mints are noise, so this bot only risks a
meaningful stake on a curve that has already attracted real SOL, is still
printing a fresh high, and has kept rising over the last few minutes
rather than spiking in a single print.  Everything else is either a tiny
guardrail probe or nothing at all.

Exits are mechanical.  A main position is sold on a hard stop, on a
trailing give-back once it has been nicely green, on a take-profit cap,
or when it has sat long enough that the original flow story is stale.
Probes exist solely to satisfy the twenty-coin round-trip guardrail at
the smallest qualifying size; they are closed quickly.

The bot is deterministic: no clocks, no randomness, no network, and all
iteration that can affect order choice runs over sorted mint names.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- sizing -------------------------------------------------------------
MAIN_STAKE = 50_000_000 # 0.05 SOL for a conviction entry
PROBE_STAKE = 12_000_000         # 0.012 SOL, just over the 0.01 guardrail
SLIPPAGE_BPS = 10_000            # replay fills are simulated; stay fillable

# --- what a main entry must look like -----------------------------------
MIN_REAL_SOL = 20 * SOL # curve must already hold real demand
MAX_REAL_SOL = 70 * SOL          # beyond this the easy repricing is done
MIN_TRADES_SEEN = 200 # broad participation, not one wallet
LOOKBACK_SLOTS = 350 # roughly two to three minutes of flow
MIN_RISE = 1.02                  # price up at least 2% over lookback
NEAR_HIGH = 0.98 # real reserves near their observed peak
MAX_MAIN_POSITIONS = 3           # keep one slot free for probes/exits
MAX_MAIN_ENTRIES = 16 # conviction bets are scarce by design

# --- exits ---------------------------------------------------------------
STOP_RATIO = 0.95                # cut a main position at -5%
TAKE_RATIO = 1.08                # bank a main position at +8%
TRAIL_ARM = 1.04                 # trailing stop arms once +4% seen
TRAIL_GIVEBACK = 0.94            # then sell on a 6% fall from the peak
MAX_HOLD_SLOTS = 2_000           # roughly a quarter hour, then move on
PROBE_HOLD_SLOTS = 300 # probes close after a few minutes

# --- guardrail pacing -----------------------------------------------------
TARGET_ROUND_TRIPS = 24          # a little headroom over the required 20
PROBE_EVERY_SLOTS = 2_000 # spread probes across the window
PROBE_MIN_REAL_SOL = 3 * SOL     # probes still need a fillable curve

# Per-mint memory.  samples[mint] is a short list of
# (slot, price, real_quote_reserves) kept only for mints we may trade.
samples = {}
peak_real = {}
entered_at = {}                  # mint -> slot we sent the buy
entry_price = {}                 # mint -> curve price when we bought
peak_price = {}                  # mint -> best price seen while holding
probe_mints = set()
traded_mints = set()             # every mint we have ever bought
last_probe_slot = -10**9
first_slot = None


def curve_price(curve):
    """Spot price in SOL per token from virtual reserves, or None."""
    if curve.virtual_token_reserves <= 0 or curve.virtual_quote_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def remember(state, mint):
    """Record one observation of a mint and prune its old samples."""
    curve = state.curves.get(mint)
    if curve is None:
        return
    price = curve_price(curve)
    if price is None:
        return
    peak_real[mint] = max(peak_real.get(mint, 0), curve.real_quote_reserves)
    history = samples.setdefault(mint, [])
    if history and history[-1][0] == state.slot:
        history[-1] = (state.slot, price, curve.real_quote_reserves)
    else:
        history.append((state.slot, price, curve.real_quote_reserves))
    cutoff = state.slot - LOOKBACK_SLOTS - 200
    while len(history) > 2 and history[0][0] < cutoff:
        history.pop(0)


def rise_over_lookback(mint, slot):
    """Price ratio versus the oldest sample inside the lookback window."""
    history = samples.get(mint) or []
    if len(history) < 3:
        return None
    target = slot - LOOKBACK_SLOTS
    base = None
    for sample_slot, price, _real in history:
        if sample_slot <= target:
            base = price
        else:
            break
    if base is None or base <= 0:
        return None
    return history[-1][1] / base


def pending_mints(state, side):
    return {
        pending.order["mint"]
        for pending in state.pending.values()
        if pending.order["side"] == side
    }


def exit_orders(state):
    """Sell orders for held positions whose mechanical exit has fired."""
    orders = []
    selling = pending_mints(state, "sell")
    for mint in sorted(state.positions):
        if mint in selling:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        price = curve_price(curve)
        if price is None:
            continue
        peak_price[mint] = max(peak_price.get(mint, price), price)
        bought_at = entered_at.get(mint, state.slot)
        held_for = state.slot - bought_at
        if mint in probe_mints:
            start = entry_price.get(mint)
            ratio = price / start if start else 1.0
            should_sell = (
                held_for >= PROBE_HOLD_SLOTS
                or ratio <= STOP_RATIO
                or ratio >= TAKE_RATIO
            )
        else:
            start = entry_price.get(mint)
            ratio = price / start if start else 1.0
            peak_ratio = peak_price[mint] / start if start else 1.0
            should_sell = (
                ratio <= STOP_RATIO
                or ratio >= TAKE_RATIO
                or (peak_ratio >= TRAIL_ARM and price <= peak_price[mint] * TRAIL_GIVEBACK)
                or held_for >= MAX_HOLD_SLOTS
            )
        if should_sell:
            orders.append(
                {
                    "side": "sell",
                    "mint": mint,
                    "token_amount": state.positions[mint].token_amount,
                    "max_slippage_bps": SLIPPAGE_BPS,
                }
            )
    return orders


def main_entry_candidates(state):
    """Mints passing every flow filter, strongest rise first."""
    found = []
    buying = pending_mints(state, "buy")
    for mint in sorted(samples):
        if mint in traded_mints or mint in state.positions or mint in buying:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        if not (MIN_REAL_SOL <= curve.real_quote_reserves <= MAX_REAL_SOL):
            continue
        if curve.trades < MIN_TRADES_SEEN:
            continue
        if curve.real_quote_reserves < peak_real.get(mint, 0) * NEAR_HIGH:
            continue
        rise = rise_over_lookback(mint, state.slot)
        if rise is None or rise < MIN_RISE:
            continue
        if state.max_buy_lamports(mint) < MAIN_STAKE:
            continue
        found.append((rise, mint))
    found.sort(key=lambda item: (-item[0], item[1]))
    return [mint for _rise, mint in found]


def probe_candidate(state):
    """The most liquid untouched mint available for a guardrail probe."""
    buying = pending_mints(state, "buy")
    best = None
    best_real = -1
    for mint in sorted(samples):
        if mint in traded_mints or mint in state.positions or mint in buying:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        if curve.real_quote_reserves < PROBE_MIN_REAL_SOL:
            continue
        if state.max_buy_lamports(mint) < PROBE_STAKE:
            continue
        if curve.real_quote_reserves > best_real:
            best = mint
            best_real = curve.real_quote_reserves
    return best


def record_buy(state, mint, is_probe):
    curve = state.curves[mint]
    entered_at[mint] = state.slot
    entry_price[mint] = curve_price(curve)
    peak_price[mint] = entry_price[mint]
    traded_mints.add(mint)
    if is_probe:
        probe_mints.add(mint)


def on_batch(state, batch):
    global first_slot, last_probe_slot
    if first_slot is None:
        first_slot = state.slot
    touched = {event["mint"] for event in batch["events"]}
    touched.update(state.positions)
    for mint in sorted(touched):
        remember(state, mint)
    # Bound memory on a busy window: forget untouched, untraded mints
    # whose last sample is far outside the lookback horizon.
    if state.seq % 200 == 199:
        stale = [
            mint
            for mint, history in samples.items()
            if mint not in traded_mints
            and mint not in state.positions
            and history
            and history[-1][0] < state.slot - 3_000
        ]
        for mint in stale:
            del samples[mint]
            peak_real.pop(mint, None)

    orders = exit_orders(state)
    caps = state.hello["caps"]
    room = caps["max_orders_per_batch"] - len(orders)
    if room <= 0:
        return orders
    free = state.free_cash_lamports()
    tx = state.tx_fee_lamports()
    committed = state.committed_position_count()

    # Conviction entries first: they are the whole point of the bot.
    main_held = sum(1 for mint in state.positions if mint not in probe_mints)
    main_done = len(traded_mints - probe_mints)
    for mint in main_entry_candidates(state):
        if room <= 0 or main_held >= MAX_MAIN_POSITIONS:
            break
        if main_done >= MAX_MAIN_ENTRIES:
            break
        if committed >= caps["max_open_positions"]:
            break
        if free < MAIN_STAKE + tx:
            break
        orders.append(
            {
                "side": "buy",
                "mint": mint,
                "quote_lamports": MAIN_STAKE,
                "max_slippage_bps": SLIPPAGE_BPS,
            }
        )
        record_buy(state, mint, is_probe=False)
        free -= MAIN_STAKE + tx
        committed += 1
        main_held += 1
        main_done += 1
        room -= 1

    # Then, at a paced cadence, one small probe until the guardrail
    # round-trip target is comfortably covered.  Late in the window the
    # pacing tightens so a quiet start cannot strand the guardrail.
    elapsed = state.slot - first_slot
    urgent = elapsed > 36_000 and len(traded_mints) < TARGET_ROUND_TRIPS
    due = state.slot - last_probe_slot >= (350 if urgent else PROBE_EVERY_SLOTS)
    if (
        due
        and room > 0
        and len(traded_mints) < TARGET_ROUND_TRIPS
        and committed < caps["max_open_positions"]
        and free >= PROBE_STAKE + tx
    ):
        mint = probe_candidate(state)
        if mint is not None:
            orders.append(
                {
                    "side": "buy",
                    "mint": mint,
                    "quote_lamports": PROBE_STAKE,
                    "max_slippage_bps": SLIPPAGE_BPS,
                }
            )
            record_buy(state, mint, is_probe=True)
            last_probe_slot = state.slot
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
