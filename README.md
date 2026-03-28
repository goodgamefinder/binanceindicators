# scanner.py

> Scan every active Binance USDT-margined futures pair for technical signals in a single command — no API keys, no paid data feeds.

> 💬 **I build trading tools and automation scripts.** If you need a custom solution, reach out on Telegram: [@smmgotop](https://t.me/smmgotop)

---

## Why this exists

Manually checking hundreds of futures pairs across multiple indicators is slow and error-prone. This scanner fetches real-time candle data from Binance, runs 25 indicator and pattern checks on every active pair, and prints only the pairs where something actionable is happening — letting you focus on setups, not data collection.

---

## Architecture

```
Binance API  (public, no auth)
    │
    ├── load_markets()      → filter active USDT-margined futures
    │
    └── fetch_tickers()     → 24h volume filter
              │
              └── fetch_ohlcv()  →  per-symbol candle data (up to 1500 candles)
                        │
                        └── analyze()  ─── signal detection engine
                                  │
                                  ├── RSI              (overbought / oversold)
                                  ├── MACD             (bullish / bearish crossover)
                                  ├── RSI Divergence   (bullish / bearish)
                                  ├── EMA Crosses      (9/21 and 50/200)
                                  ├── Bollinger Bands  (bounce + breakout)
                                  ├── VMA              (volume spike ×2)
                                  ├── Candlestick Patterns
                                  │     Hammer · Shooting Star · Doji
                                  │     Bullish/Bearish Engulfing
                                  └── Key Levels (50-bar high/low)
                                        Breakout · Bounce · Retest
                                                  │
                                                  └── Terminal output
                                                        + signal count summary
```

---

## Example output

```
📡 Loading Binance Futures markets...
   Pairs found (before volume filter): 412
📊 Fetching tickers for volume filter...
   After volume filter (≥$1.0): 389 pairs

##################################################
  [47/389] DOGEUSDT  →  2 signal(s)
##################################################
========================================
📌 DOGE/USDT  |  🟢 LONG
🔔 Signal: RSI Oversold (30-)
⏰ Timeframe: 15m
📅 2025-06-01 10:34 UTC

  RSI: 27.84
  Price: 0.1423

#DOGE #DOGEUSDT #long
========================================
📌 DOGE/USDT  |  🟢 LONG
🔔 Signal: Bollinger — Bounce off Lower Band
⏰ Timeframe: 15m
📅 2025-06-01 10:34 UTC

  Price: 0.1423
  BB Lower: 0.1418
  BB Middle: 0.1461
  BB Upper: 0.1504

#DOGE #DOGEUSDT #long

====================================================
  ✅  SCAN COMPLETE
====================================================
  Pairs scanned : 389
  Total signals : 74
────────────────────────────────────────────────────
  SIGNAL TYPE                                   COUNT
────────────────────────────────────────────────────
  ✦ RSI Oversold                                   12
    RSI Overbought                                  0
  ✦ MACD Bullish Crossover                          9
  ✦ Bollinger — Bounce off Lower Band               8
  ✦ Pattern: Hammer                                 6
  ...
====================================================
```

---

## Signals detected

| Category | Signal | Direction |
|---|---|---|
| **RSI** | Overbought (≥70) | Short |
| **RSI** | Oversold (≤30) | Long |
| **MACD** | Bullish Crossover (histogram crosses above 0) | Long |
| **MACD** | Bearish Crossover (histogram crosses below 0) | Short |
| **RSI Divergence** | Bullish (price lower low, RSI higher) | Long |
| **RSI Divergence** | Bearish (price higher high, RSI lower) | Short |
| **EMA** | Golden Cross EMA9/EMA21 | Long |
| **EMA** | Dead Cross EMA9/EMA21 | Short |
| **EMA** | Golden Cross EMA50/EMA200 | Long |
| **EMA** | Dead Cross EMA50/EMA200 | Short |
| **Bollinger** | Bounce off Lower Band | Long |
| **Bollinger** | Bounce off Upper Band | Short |
| **Bollinger** | Breakout + Consolidation Above Upper Band | Long |
| **Bollinger** | Breakout + Consolidation Below Lower Band | Short |
| **Volume** | Abnormal Spike ×2 above VMA20 | Direction of candle |
| **Pattern** | Hammer | Long |
| **Pattern** | Shooting Star | Short |
| **Pattern** | Doji | Direction of prev candle |
| **Pattern** | Bullish Engulfing | Long |
| **Pattern** | Bearish Engulfing | Short |
| **Key Levels** | Breakout above 50-bar resistance | Long |
| **Key Levels** | Breakout below 50-bar support | Short |
| **Key Levels** | Bounce off 50-bar support | Long |
| **Key Levels** | Bounce off 50-bar resistance | Short |
| **Key Levels** | Retest of former resistance as support | Long |

---

## Requirements

| Dependency | Notes |
|---|---|
| Python ≥ 3.8 | |
| ccxt | Exchange connectivity |
| numpy | All indicator calculations |

---

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/goodgamefinder/binanceindicators.git
cd binanceindicators
```

### 2. Create and activate a virtual environment (recommended)

```bash
python3 -m venv venv
source venv/bin/activate        # Linux / macOS
venv\Scripts\activate.bat       # Windows
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

---

## Usage

```bash
python scanner.py
```

The scanner runs once through all pairs and prints a summary. No arguments are required.

To adjust behaviour, edit the constants at the top of `scanner.py`:

| Constant | Default | Description |
|---|---|---|
| `TIMEFRAME` | `15m` | Candle timeframe |
| `CANDLES_LIMIT` | `1500` | Candles fetched per symbol |
| `MIN_VOLUME_USD` | `1.0` | Minimum 24h volume in USD to include a pair |
| `DELAY_BETWEEN` | `0.2` | Seconds between requests |
| `RSI_OVERBOUGHT` | `70` | RSI threshold for short signal |
| `RSI_OVERSOLD` | `30` | RSI threshold for long signal |
| `BB_PERIOD` | `20` | Bollinger Bands period |
| `BB_STD` | `2.0` | Bollinger Bands standard deviation multiplier |
| `EMA_FAST` | `9` | Fast EMA period |
| `EMA_SLOW` | `21` | Slow EMA period |
| `EMA_200` | `200` | Trend EMA period |
| `MACD_FAST` | `12` | MACD fast EMA |
| `MACD_SLOW` | `26` | MACD slow EMA |
| `MACD_SIGNAL` | `9` | MACD signal line EMA |
| `VMA_PERIOD` | `20` | Volume MA period |

---

## How it works

1. **Market load** — `load_markets()` fetches all available Binance instruments. Only active USDT-margined futures and perpetual swaps are kept.
2. **Volume filter** — `fetch_tickers()` retrieves 24h stats. Pairs below `MIN_VOLUME_USD` are dropped to avoid illiquid noise.
3. **Candle fetch** — up to `CANDLES_LIMIT` candles are fetched per symbol on the configured timeframe.
4. **Signal detection (`analyze`)** — each indicator and pattern check is applied independently to the OHLCV arrays. All functions are pure NumPy — no TA-Lib dependency.
5. **Output** — pairs with at least one signal print a formatted block with signal name, direction, key values, and hashtags. Pairs with no signals print a single progress line that is overwritten.
6. **Summary** — after all pairs are processed, a full count per signal type is printed regardless of whether any fired.

---

## Notes

- No API key is required — only public Binance endpoints are used.
- All indicator functions are implemented from scratch in NumPy, so the script has no native library dependencies beyond `ccxt` and `numpy`.
- The scanner is a single-pass tool. To run it continuously, wrap it in a shell loop or a cron job.

---

## License

MIT
