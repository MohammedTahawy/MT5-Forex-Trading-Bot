# MT5 Quantitative Forex Execution & Backtesting Engine

![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)
![MetaTrader5](https://img.shields.io/badge/Broker_API-MetaTrader_5-0055A4.svg)
![Pandas](https://img.shields.io/badge/Analytics-Pandas_%7C_NumPy-150458.svg)
![Matplotlib](https://img.shields.io/badge/Telemetry-Headless_VPS_Plotting-orange.svg)

An automated **quantitative trading and historical backtesting engine** built for **MetaTrader 5 (MT5)**. The system analyzes streaming M5/M30 OHLC candlestick data using swing-structure detection, linearity/trend filters, and strict position-sizing risk controls, with headless visual trade telemetry for Windows/Linux VPS deployments.

---

## Key Capabilities
- **Historical Backtesting Framework (`forextesting.py`):** Event-driven paper-trading simulator over 1-year historical M5/M30 CSV datasets with duplicate-pattern memory prevention, configurable capital, risk-per-trade (`2%`), and reward-to-risk ratio (`1.5R`).
- **Live MT5 Execution Engine (`new_bot.py`):** Connects directly to the MetaTrader 5 terminal via `MetaTrader5` Python API, computes rolling swing highs/lows (`SWING_WINDOW = 15`), applies linearity and trend-lookback validation, enforces slippage limits, and dispatches automated market orders with stop-loss and take-profit levels.
- **Headless VPS Diagnostic Plotting:** Uses `matplotlib` (`Agg` backend) to automatically capture candlestick trade-entry and trade-exit audit plots on remote VPS instances.
- **Pre-Flight Diagnostics (`verify_bot.py`):** Verifies MT5 terminal connectivity, live candle feed ingestion, and swing-detection logic before enabling live execution.

## Tech Stack
- **Language & Data:** Python, Pandas, NumPy
- **Execution API:** MetaTrader 5 (`MetaTrader5`)
- **Visualization & Logging:** Matplotlib (`Agg` headless rendering)

## Quick Start

```bash
git clone https://github.com/MohammedTahawy/MT5-Forex-Trading-Bot.git
cd MT5-Forex-Trading-Bot
pip install MetaTrader5 pandas numpy matplotlib

# Run pre-flight diagnostics against a running MT5 terminal
python verify_bot.py

# Run historical backtest (requires OHLC CSV dataset)
python forextesting.py

# Launch live execution engine
python new_bot.py
```

> **Disclaimer:** Provided for research, educational, and quantitative engineering demonstration purposes only. Not financial advice.

---
*Built by [Mohamed Abdulhamid Tahawy](https://mohammedtahawy.github.io) during AI Engineering at Abs.ai.*
