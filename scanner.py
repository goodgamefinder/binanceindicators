"""
Binance Futures Scanner
Scans all active Binance USDT-margined futures pairs and generates
signals based on a set of technical indicators and candlestick patterns.
"""

import ccxt
import numpy as np
import time
from datetime import datetime

# ─────────────────────────── SETTINGS ────────────────────────────
MIN_VOLUME_USD   = 1.0        # minimum 24h quote volume in USD
CANDLES_LIMIT    = 1500       # max candles per request
TIMEFRAME        = "15m"
DELAY_BETWEEN    = 0.2        # delay between API requests (seconds)

# Indicator thresholds
RSI_OVERBOUGHT   = 70
RSI_OVERSOLD     = 30
BB_PERIOD        = 20
BB_STD           = 2.0
EMA_FAST         = 9
EMA_SLOW         = 21
EMA_200          = 200
MACD_FAST        = 12
MACD_SLOW        = 26
MACD_SIGNAL      = 9
VMA_PERIOD       = 20         # Volume Moving Average period
# ──────────────────────────────────────────────────────────────────


def init_exchange():
    exchange = ccxt.binance({
        "options": {"defaultType": "future"},
        "enableRateLimit": True,
    })
    return exchange


# ──────────────────── INDICATOR CALCULATIONS ─────────────────────

def calc_rsi(closes, period=14):
    """Wilder-smoothed RSI. Returns an array aligned to the input (shorter by period+1)."""
    deltas = np.diff(closes)
    gains  = np.where(deltas > 0, deltas, 0.0)
    losses = np.where(deltas < 0, -deltas, 0.0)
    avg_gain = np.mean(gains[:period])
    avg_loss = np.mean(losses[:period])
    rsi_values = []
    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        rs  = avg_gain / avg_loss if avg_loss != 0 else 100
        rsi = 100 - 100 / (1 + rs)
        rsi_values.append(rsi)
    return np.array(rsi_values)


def calc_ema(closes, period):
    """Exponential Moving Average using a standard multiplier k = 2 / (period + 1)."""
    ema = np.zeros(len(closes))
    k   = 2 / (period + 1)
    ema[period - 1] = np.mean(closes[:period])
    for i in range(period, len(closes)):
        ema[i] = closes[i] * k + ema[i - 1] * (1 - k)
    return ema


def calc_macd(closes, fast=12, slow=26, signal=9):
    """
    MACD = EMA(fast) - EMA(slow)
    Returns (macd_line, signal_line, histogram), all aligned to the full closes length.
    """
    ema_fast   = calc_ema(closes, fast)
    ema_slow   = calc_ema(closes, slow)
    macd_line  = ema_fast - ema_slow
    signal_line = calc_ema(macd_line[slow - 1:], signal)
    # Pad signal to match the full length of macd_line
    pad         = len(macd_line) - len(signal_line)
    signal_full = np.concatenate([np.zeros(pad), signal_line])
    histogram   = macd_line - signal_full
    return macd_line, signal_full, histogram


def calc_bollinger(closes, period=20, std_mult=2.0):
    """Bollinger Bands. Returns (upper, middle, lower) arrays of length len(closes) - period + 1."""
    upper, middle, lower = [], [], []
    for i in range(period - 1, len(closes)):
        window = closes[i - period + 1: i + 1]
        m = np.mean(window)
        s = np.std(window)
        middle.append(m)
        upper.append(m + std_mult * s)
        lower.append(m - std_mult * s)
    return np.array(upper), np.array(middle), np.array(lower)


def calc_vma(volumes, period=20):
    """Simple moving average over volume."""
    vma = []
    for i in range(period - 1, len(volumes)):
        vma.append(np.mean(volumes[i - period + 1: i + 1]))
    return np.array(vma)


# ──────────────────────── SIGNAL ANALYSIS ────────────────────────

def analyze(symbol, ohlcv):
    """
    Run all indicator and pattern checks against the OHLCV data.
    Returns a list of formatted signal strings for the given symbol.
    """
    opens   = np.array([c[1] for c in ohlcv], dtype=float)
    highs   = np.array([c[2] for c in ohlcv], dtype=float)
    lows    = np.array([c[3] for c in ohlcv], dtype=float)
    closes  = np.array([c[4] for c in ohlcv], dtype=float)
    volumes = np.array([c[5] for c in ohlcv], dtype=float)

    msgs = []

    coin = symbol.replace("/USDT:USDT", "").replace("/USDT", "").replace(":USDT", "")
    tag_coin     = f"#{coin}"
    tag_pair     = f"#{coin}USDT"

    def make_msg(signal_name, direction, params: dict):
        """Format a signal block with header, metadata, params, and hashtags."""
        tag_dir = "#long" if direction == "long" else "#short"
        arrow   = "🟢 LONG" if direction == "long" else "🔴 SHORT"
        lines   = [
            f"{'='*40}",
            f"📌 {symbol}  |  {arrow}",
            f"🔔 Signal: {signal_name}",
            f"⏰ Timeframe: {TIMEFRAME}",
            f"📅 {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC",
            "",
        ]
        for k, v in params.items():
            lines.append(f"  {k}: {v}")
        lines.append("")
        lines.append(f"{tag_coin} {tag_pair} {tag_dir}")
        return "\n".join(lines)

    # ── RSI ──────────────────────────────────────────────────────
    if len(closes) > 20:
        rsi = calc_rsi(closes)
        if len(rsi) >= 2:
            cur_rsi = rsi[-1]
            if cur_rsi >= RSI_OVERBOUGHT:
                msgs.append(make_msg(
                    f"RSI Overbought ({RSI_OVERBOUGHT}+)", "short",
                    {"RSI": f"{cur_rsi:.2f}", "Price": f"{closes[-1]:.4f}"}
                ))
            elif cur_rsi <= RSI_OVERSOLD:
                msgs.append(make_msg(
                    f"RSI Oversold ({RSI_OVERSOLD}-)", "long",
                    {"RSI": f"{cur_rsi:.2f}", "Price": f"{closes[-1]:.4f}"}
                ))

    # ── MACD ─────────────────────────────────────────────────────
    if len(closes) > MACD_SLOW + MACD_SIGNAL + 2:
        macd_line, sig_line, hist = calc_macd(closes, MACD_FAST, MACD_SLOW, MACD_SIGNAL)
        # MACD / signal line crossover
        if hist[-2] < 0 and hist[-1] > 0:
            msgs.append(make_msg(
                "MACD Bullish Crossover", "long",
                {
                    "MACD": f"{macd_line[-1]:.6f}",
                    "Signal": f"{sig_line[-1]:.6f}",
                    "Histogram": f"{hist[-1]:.6f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))
        elif hist[-2] > 0 and hist[-1] < 0:
            msgs.append(make_msg(
                "MACD Bearish Crossover", "short",
                {
                    "MACD": f"{macd_line[-1]:.6f}",
                    "Signal": f"{sig_line[-1]:.6f}",
                    "Histogram": f"{hist[-1]:.6f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

        # RSI / MACD divergence
        if len(closes) > 30:
            rsi_vals = calc_rsi(closes)
            if len(rsi_vals) >= 20:
                # Bullish divergence: price makes a lower low, RSI does not
                price_lower  = closes[-1] < closes[-10]
                rsi_higher   = rsi_vals[-1] > rsi_vals[-10]
                if price_lower and rsi_higher:
                    msgs.append(make_msg(
                        "Bullish RSI Divergence", "long",
                        {
                            "RSI current": f"{rsi_vals[-1]:.2f}",
                            "RSI 10 bars ago": f"{rsi_vals[-10]:.2f}",
                            "Price": f"{closes[-1]:.4f}",
                        }
                    ))
                # Bearish divergence: price makes a higher high, RSI does not
                price_higher = closes[-1] > closes[-10]
                rsi_lower    = rsi_vals[-1] < rsi_vals[-10]
                if price_higher and rsi_lower:
                    msgs.append(make_msg(
                        "Bearish RSI Divergence", "short",
                        {
                            "RSI current": f"{rsi_vals[-1]:.2f}",
                            "RSI 10 bars ago": f"{rsi_vals[-10]:.2f}",
                            "Price": f"{closes[-1]:.4f}",
                        }
                    ))

    # ── EMA ──────────────────────────────────────────────────────
    if len(closes) > EMA_SLOW + 2:
        ema_fast_arr = calc_ema(closes, EMA_FAST)
        ema_slow_arr = calc_ema(closes, EMA_SLOW)

        # Golden Cross EMA9/EMA21
        if (ema_fast_arr[-2] <= ema_slow_arr[-2] and
                ema_fast_arr[-1] > ema_slow_arr[-1]):
            msgs.append(make_msg(
                f"Golden Cross EMA{EMA_FAST}/EMA{EMA_SLOW}", "long",
                {
                    f"EMA{EMA_FAST}": f"{ema_fast_arr[-1]:.4f}",
                    f"EMA{EMA_SLOW}": f"{ema_slow_arr[-1]:.4f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

        # Dead Cross EMA9/EMA21
        if (ema_fast_arr[-2] >= ema_slow_arr[-2] and
                ema_fast_arr[-1] < ema_slow_arr[-1]):
            msgs.append(make_msg(
                f"Dead Cross EMA{EMA_FAST}/EMA{EMA_SLOW}", "short",
                {
                    f"EMA{EMA_FAST}": f"{ema_fast_arr[-1]:.4f}",
                    f"EMA{EMA_SLOW}": f"{ema_slow_arr[-1]:.4f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

    if len(closes) > EMA_200 + 2:
        ema200 = calc_ema(closes, EMA_200)
        ema50  = calc_ema(closes, 50)

        # Golden Cross EMA50/EMA200
        if ema50[-2] <= ema200[-2] and ema50[-1] > ema200[-1]:
            msgs.append(make_msg(
                "Golden Cross EMA50/EMA200", "long",
                {
                    "EMA50": f"{ema50[-1]:.4f}",
                    "EMA200": f"{ema200[-1]:.4f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

        # Dead Cross EMA50/EMA200
        if ema50[-2] >= ema200[-2] and ema50[-1] < ema200[-1]:
            msgs.append(make_msg(
                "Dead Cross EMA50/EMA200", "short",
                {
                    "EMA50": f"{ema50[-1]:.4f}",
                    "EMA200": f"{ema200[-1]:.4f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

    # ── Bollinger Bands ───────────────────────────────────────────
    if len(closes) > BB_PERIOD + 2:
        bb_upper, bb_mid, bb_lower = calc_bollinger(closes, BB_PERIOD, BB_STD)
        c = closes[-1]

        # Bounce off lower band → long
        if closes[-2] <= bb_lower[-2] and closes[-1] > bb_lower[-1]:
            msgs.append(make_msg(
                "Bollinger — Bounce off Lower Band", "long",
                {
                    "Price": f"{c:.4f}",
                    "BB Lower": f"{bb_lower[-1]:.4f}",
                    "BB Middle": f"{bb_mid[-1]:.4f}",
                    "BB Upper": f"{bb_upper[-1]:.4f}",
                }
            ))

        # Bounce off upper band → short
        if closes[-2] >= bb_upper[-2] and closes[-1] < bb_upper[-1]:
            msgs.append(make_msg(
                "Bollinger — Bounce off Upper Band", "short",
                {
                    "Price": f"{c:.4f}",
                    "BB Lower": f"{bb_lower[-1]:.4f}",
                    "BB Middle": f"{bb_mid[-1]:.4f}",
                    "BB Upper": f"{bb_upper[-1]:.4f}",
                }
            ))

        # Breakout + consolidation above upper BB → long
        if closes[-3] < bb_upper[-3] and closes[-2] > bb_upper[-2] and closes[-1] > bb_upper[-1]:
            msgs.append(make_msg(
                "Bollinger — Breakout + Consolidation Above Upper Band", "long",
                {
                    "Price": f"{c:.4f}",
                    "BB Upper": f"{bb_upper[-1]:.4f}",
                }
            ))

        # Breakout + consolidation below lower BB → short
        if closes[-3] > bb_lower[-3] and closes[-2] < bb_lower[-2] and closes[-1] < bb_lower[-1]:
            msgs.append(make_msg(
                "Bollinger — Breakout + Consolidation Below Lower Band", "short",
                {
                    "Price": f"{c:.4f}",
                    "BB Lower": f"{bb_lower[-1]:.4f}",
                }
            ))

    # ── VMA (Volume Moving Average) ───────────────────────────────
    if len(volumes) > VMA_PERIOD + 2:
        vma_arr = calc_vma(volumes, VMA_PERIOD)
        vol_ratio = volumes[-1] / vma_arr[-1] if vma_arr[-1] > 0 else 0
        # Volume spike + candle direction
        if vol_ratio >= 2.0:
            direction = "long" if closes[-1] > opens[-1] else "short"
            msgs.append(make_msg(
                "VMA — Abnormal Volume Spike (×2 above average)", direction,
                {
                    "Volume": f"{volumes[-1]:.2f}",
                    "VMA": f"{vma_arr[-1]:.2f}",
                    "Ratio": f"{vol_ratio:.2f}x",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

    # ── Candlestick Patterns ──────────────────────────────────────
    o, h, l, c_p = opens[-1], highs[-1], lows[-1], closes[-1]
    body   = abs(c_p - o)
    candle_range = h - l
    prev_o, prev_h, prev_l, prev_c = opens[-2], highs[-2], lows[-2], closes[-2]

    # Hammer
    if candle_range > 0:
        lower_shadow = (min(o, c_p) - l)
        upper_shadow = (h - max(o, c_p))
        if lower_shadow >= 2 * body and upper_shadow <= 0.1 * candle_range and body > 0:
            msgs.append(make_msg(
                "Pattern: Hammer", "long",
                {
                    "Open": f"{o:.4f}",
                    "Close": f"{c_p:.4f}",
                    "Lower Shadow": f"{lower_shadow:.4f}",
                    "Body": f"{body:.4f}",
                }
            ))

    # Shooting Star
    if candle_range > 0:
        upper_shadow = (h - max(o, c_p))
        lower_shadow = (min(o, c_p) - l)
        if upper_shadow >= 2 * body and lower_shadow <= 0.1 * candle_range and body > 0:
            msgs.append(make_msg(
                "Pattern: Shooting Star", "short",
                {
                    "Open": f"{o:.4f}",
                    "Close": f"{c_p:.4f}",
                    "Upper Shadow": f"{upper_shadow:.4f}",
                    "Body": f"{body:.4f}",
                }
            ))

    # Doji
    if candle_range > 0 and body / candle_range < 0.1:
        msgs.append(make_msg(
            "Pattern: Doji", "long" if c_p > prev_c else "short",
            {
                "Open": f"{o:.4f}",
                "Close": f"{c_p:.4f}",
                "Candle Range": f"{candle_range:.4f}",
                "Body/Range": f"{body/candle_range*100:.1f}%",
            }
        ))

    # Engulfing
    prev_body = abs(prev_c - prev_o)
    # Bullish Engulfing
    if prev_c < prev_o and c_p > o and o < prev_c and c_p > prev_o and body > prev_body:
        msgs.append(make_msg(
            "Pattern: Bullish Engulfing", "long",
            {
                "Prev candle": f"O:{prev_o:.4f} C:{prev_c:.4f}",
                "Curr candle": f"O:{o:.4f} C:{c_p:.4f}",
            }
        ))
    # Bearish Engulfing
    if prev_c > prev_o and c_p < o and o > prev_c and c_p < prev_o and body > prev_body:
        msgs.append(make_msg(
            "Pattern: Bearish Engulfing", "short",
            {
                "Prev candle": f"O:{prev_o:.4f} C:{prev_c:.4f}",
                "Curr candle": f"O:{o:.4f} C:{c_p:.4f}",
            }
        ))

    # ── Key Levels (50-candle high / low) ────────────────────────
    if len(closes) >= 50:
        recent_high = np.max(highs[-50:-1])
        recent_low  = np.min(lows[-50:-1])

        # Breakout + consolidation above resistance
        if highs[-2] < recent_high and closes[-1] > recent_high:
            msgs.append(make_msg(
                "Breakout + Consolidation above Resistance Level (50 bars)", "long",
                {
                    "Level": f"{recent_high:.4f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

        # Breakout + consolidation below support
        if lows[-2] > recent_low and closes[-1] < recent_low:
            msgs.append(make_msg(
                "Breakout + Consolidation below Support Level (50 bars)", "short",
                {
                    "Level": f"{recent_low:.4f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

        # Bounce off support
        if lows[-1] <= recent_low * 1.001 and closes[-1] > opens[-1]:
            msgs.append(make_msg(
                "Bounce off Support Level (50 bars)", "long",
                {
                    "Level": f"{recent_low:.4f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

        # Bounce off resistance
        if highs[-1] >= recent_high * 0.999 and closes[-1] < opens[-1]:
            msgs.append(make_msg(
                "Bounce off Resistance Level (50 bars)", "short",
                {
                    "Level": f"{recent_high:.4f}",
                    "Price": f"{closes[-1]:.4f}",
                }
            ))

        # Retest of former resistance as support
        if len(closes) >= 100:
            prev_high_100 = np.max(highs[-100:-51])
            if closes[-51] > prev_high_100 and abs(closes[-1] - prev_high_100) / prev_high_100 < 0.005:
                msgs.append(make_msg(
                    "Retest of Support Level (former resistance)", "long",
                    {
                        "Level": f"{prev_high_100:.4f}",
                        "Price": f"{closes[-1]:.4f}",
                    }
                ))

    return msgs


# ─────────────────────────── MAIN LOOP ───────────────────────────

def run_scanner():
    exchange = init_exchange()

    print("📡 Loading Binance Futures markets...")
    markets = exchange.load_markets()

    # Filter: USDT-margined futures/swaps only
    futures = [
        s for s, m in markets.items()
        if m.get("future") or m.get("swap")
        if "USDT" in s
        if m.get("active", True)
    ]
    print(f"   Pairs found (before volume filter): {len(futures)}")

    # Fetch tickers for volume filter
    print("📊 Fetching tickers for volume filter...")
    tickers = exchange.fetch_tickers()

    filtered = []
    for sym in futures:
        t = tickers.get(sym)
        if t is None:
            continue
        vol = t.get("quoteVolume") or 0
        if vol >= MIN_VOLUME_USD:
            filtered.append(sym)

    print(f"   After volume filter (≥${MIN_VOLUME_USD}): {len(filtered)} pairs\n")

    total_signals = 0

    # All known signal types — always shown even if count is 0
    SIGNAL_TYPES = [
        "RSI Overbought",
        "RSI Oversold",
        "MACD Bullish Crossover",
        "MACD Bearish Crossover",
        "Bullish RSI Divergence",
        "Bearish RSI Divergence",
        f"Golden Cross EMA{EMA_FAST}/EMA{EMA_SLOW}",
        f"Dead Cross EMA{EMA_FAST}/EMA{EMA_SLOW}",
        "Golden Cross EMA50/EMA200",
        "Dead Cross EMA50/EMA200",
        "Bollinger — Bounce off Lower Band",
        "Bollinger — Bounce off Upper Band",
        "Bollinger — Breakout + Consolidation Above Upper Band",
        "Bollinger — Breakout + Consolidation Below Lower Band",
        "VMA — Abnormal Volume Spike",
        "Pattern: Hammer",
        "Pattern: Shooting Star",
        "Pattern: Doji",
        "Pattern: Bullish Engulfing",
        "Pattern: Bearish Engulfing",
        "Breakout + Consolidation above Resistance Level",
        "Breakout + Consolidation below Support Level",
        "Bounce off Support Level",
        "Bounce off Resistance Level",
        "Retest of Support Level",
    ]
    signal_counts = {k: 0 for k in SIGNAL_TYPES}

    for i, symbol in enumerate(filtered, 1):
        try:
            ohlcv = exchange.fetch_ohlcv(symbol, TIMEFRAME, limit=CANDLES_LIMIT)
            if len(ohlcv) < 50:
                continue

            messages = analyze(symbol, ohlcv)
            total_signals += len(messages)

            # Count by signal type (match Signal: line against known types)
            for msg in messages:
                for line in msg.splitlines():
                    if line.startswith("🔔 Signal:"):
                        sig_text = line.replace("🔔 Signal:", "").strip()
                        for key in signal_counts:
                            if sig_text.startswith(key):
                                signal_counts[key] += 1
                                break

            if messages:
                print(f"\n{'#'*50}")
                print(f"  [{i}/{len(filtered)}] {symbol}  →  {len(messages)} signal(s)")
                print(f"{'#'*50}")
                for msg in messages:
                    print(msg)
                    print()

            else:
                print(f"[{i}/{len(filtered)}] {symbol} — no signals", end="\r")

            time.sleep(DELAY_BETWEEN)

        except Exception as e:
            print(f"\n⚠️  Error for {symbol}: {e}")
            time.sleep(1)

    # ── Final summary ─────────────────────────────────────────────
    print(f"\n\n{'='*52}")
    print(f"  ✅  SCAN COMPLETE")
    print(f"{'='*52}")
    print(f"  Pairs scanned : {len(filtered)}")
    print(f"  Total signals : {total_signals}")
    print(f"{'─'*52}")
    print(f"  {'SIGNAL TYPE':<45} COUNT")
    print(f"{'─'*52}")
    for name, count in signal_counts.items():
        marker = "✦" if count > 0 else " "
        print(f"  {marker} {name:<43} {count:>5}")
    print(f"{'='*52}\n")


if __name__ == "__main__":
    run_scanner()
