import MetaTrader5 as mt5
import pandas as pd
import numpy as np
import time
from datetime import datetime
import sys
import os
import matplotlib
matplotlib.use('Agg') # Essential for VPS (Headless)
import matplotlib.pyplot as plt
import matplotlib.patches as patches

# ==========================================
# CONFIGURATION
# ==========================================
SYMBOL = "EURUSD"               # Set your symbol here
TIMEFRAME = mt5.TIMEFRAME_M5    # 5 Minute Candles
MAGIC_NUMBER = 123456           # Unique ID for this bot
RISK_PER_TRADE = 0.02           # 2% Risk
REWARD_RATIO_TP1 = 1.5
SWING_WINDOW = 15               # OPTIMIZED
LINEARITY_THRESHOLD = 0.0003
TREND_LOOKBACK = 30
MAX_SLIPPAGE = 10

class LiveTradingBot:
    def __init__(self):
        self.confirmed_highs = []
        self.confirmed_lows = []
        self.df = pd.DataFrame()
        self.last_candle_time = None
        if not os.path.exists('bot_plots'): os.makedirs('bot_plots')

    def connect(self):
        if not mt5.initialize():
            print("❌ MT5 Initialization Failed")
            return False
        print(f"✅ Connected to MT5: {mt5.terminal_info().name}")
        return True

    def get_data(self):
        # Fetch enough candles to cover lookbacks
        rates = mt5.copy_rates_from_pos(SYMBOL, TIMEFRAME, 0, 500)
        if rates is None or len(rates) == 0:
            print("⚠️ Failed to fetch rates")
            return False
        
        df = pd.DataFrame(rates)
        df['time'] = pd.to_datetime(df['time'], unit='s')
        df.rename(columns={'open': 'OPEN', 'high': 'HIGH', 'low': 'LOW', 'close': 'CLOSE'}, inplace=True)
        self.df = df
        return True

    def update_swings(self):
        # We recalculate swings on the latest dataframe
        # This mirrors the 'update_swings' logic but applied to the whole DF history we just fetched
        # To be efficient, we can just check the relevant recent path
        # In a live loop, we just need to ensure our lists are up to date.
        # Simple approach: Recalculate all (fast enough for 500 rows) or last N.
        
        self.confirmed_highs = []
        self.confirmed_lows = []
        
        # Determine Swings (Window 15)
        # Note: We can ignore the very last candle (current partial) for swing confirmation
        # as per backtest logic (needs 15 candles AFTER).
        
        for i in range(SWING_WINDOW * 2, len(self.df) - 1): # -1 to ignore current live candle
            self._check_swing_at_index(i)

    def _check_swing_at_index(self, i):
        # Logic from backtest: check_idx is 'i' passed here? 
        # Actually backtest loop was: i is 'now'. check_idx = i - SWING_WINDOW.
        # So if we iterate 'i' as "the time we are checking", we look strictly at window around it.
        
        # Let's map strict backtest logic:
        # A point 'i' is a swing HIGH if it is highest in [i-Window, i+Window]
        start = i - SWING_WINDOW
        end = i + SWING_WINDOW
        
        if start < 0 or end >= len(self.df) - 1: return # Don't peek future or go out of bounds

        window_slice = self.df.iloc[start : end + 1]
        
        if self.df.loc[i, 'HIGH'] == window_slice['HIGH'].max():
             if i not in self.confirmed_highs: self.confirmed_highs.append(i)
        
        if self.df.loc[i, 'LOW'] == window_slice['LOW'].min():
             if i not in self.confirmed_lows: self.confirmed_lows.append(i)

    def check_pattern(self):
        # We look for setups formed by COMPLETED candles (index -2, -3, -4...)
        # But we use the CURRENT LIVE PRICE (index -1) to trigger the entry.
        
        current_idx = len(self.df) - 2 # The last completed candle defining the structure
        
        # Only trade if we have enough history
        if current_idx < 100: return

        # Get Live Price from the last row (which is the current forming candle)
        live_row = self.df.iloc[-1]
        current_price = live_row['CLOSE'] # In MT5 'copy_rates', close of last element is current bid/ask roughly
        
        # Check SELL
        sell_signal = self._scan_pattern(current_idx, 'SELL', current_price)
        if sell_signal:
            print(f"🚨 SELL SIGNAL FOUND at {live_row['time']} | Price: {current_price}")
            self.execute_trade(sell_signal)
            return

        # Check BUY
        buy_signal = self._scan_pattern(current_idx, 'BUY', current_price)
        if buy_signal:
            print(f"🚨 BUY SIGNAL FOUND at {live_row['time']} | Price: {current_price}")
            self.execute_trade(buy_signal)

    def _scan_pattern(self, current_idx, direction, current_price):
        swings = self.confirmed_highs if direction == 'SELL' else self.confirmed_lows
        if len(swings) < 3: return None
        
        # Get last 3 valid swings
        p1, p2, p3 = swings[-3], swings[-2], swings[-1]
        
        # Optimization: Early exit if p3 is too old?
        if (current_idx - p3) > 20: return None 
        
        col = 'HIGH' if direction == 'SELL' else 'LOW'
        y1 = self.df.loc[p1, col]
        y2 = self.df.loc[p2, col]
        y3 = self.df.loc[p3, col]

        # 1. Structure Checks (Trend)
        if direction == 'SELL':
            # Rising Highs
            if not (y1 < y2 and y2 < y3): return None
        elif direction == 'BUY':
             # Falling Lows
             if not (y1 > y2 and y2 > y3): return None

        # 2. Linearity Check
        slope = (y3 - y1) / (p3 - p1)
        expected_y2 = y1 + slope * (p2 - p1)
        if abs(expected_y2 - y2) > LINEARITY_THRESHOLD: return None

        # 3. TRIGGER Check (Real-Time)
        # We breakout when price crosses the Level (y3)
        horizontal_level = y3
        triggered = False
        
        if direction == 'BUY':
            # Falling Lows (Downtrend), Price breaks ABOVE the last Low (P3)
            # We want current_price > y3
            if current_price > horizontal_level: triggered = True
            
        elif direction == 'SELL':
            # Rising Highs (Uptrend), Price breaks BELOW the last High (P3)
            # We want current_price < y3
            if current_price < horizontal_level: triggered = True

        if triggered:
            # Calc Risks
            sl = y3
            buffer = 0.0002
            sl = sl + buffer if direction == 'SELL' else sl - buffer
            risk_pips = abs(current_price - sl)
            
            # Too small risk = noise?
            if risk_pips < 0.00005: return None
            
            tp1 = current_price - (risk_pips * REWARD_RATIO_TP1) if direction == 'SELL' else current_price + (risk_pips * REWARD_RATIO_TP1)
            
            return {
                'direction': direction,
                'sl': sl,
                'tp': tp1,
                'price': current_price, 
                'risk': risk_pips
            }
        
        return None

    def execute_trade(self, signal):
        # 1. Check if we already have a position?
        positions = mt5.positions_get(symbol=SYMBOL)
        # Filter for magic number
        my_positions = [p for p in positions if p.magic == MAGIC_NUMBER] if positions else []
        if len(my_positions) > 0:
            print("⚠️ Position already open. Skipping.")
            return

        # 2. Calculate Lot Size
        account_info = mt5.account_info()
        if not account_info: return
        balance = account_info.balance
        
        risk_money = balance * RISK_PER_TRADE
        # Tick value estimation (simplified for Forex major)
        # Standard Lot = 100,000 units. 1 pip (0.0001) = $10.
        # Risk / (StopLossDist / 0.0001 * 10)
        # More accurate:
        symbol_info = mt5.symbol_info(SYMBOL)
        if not symbol_info: return
        
        # delta price for SL
        sl_dist = signal['risk']
        
        # Formula: Lot = RiskMoney / (SL_Distance * TickValue / TickSize)
        # Usually for EURUSD: TickVal=1, TickSize=0.00001 (5 digits) -> 1 pip = 10 currency
        # Let's use mt5.order_calc_profit to inverse? No, hard to inverse.
        # Approx for EURUSD:
        # volume = risk_money / (sl_dist * 100000) # For standard lot?
        # Let's use a standard approximation for now
        contract_size = symbol_info.trade_contract_size
        lot_size = risk_money / (sl_dist * contract_size)
        
        # Round to 2 decimals
        lot_size = round(max(lot_size, 0.01), 2)

        # 3. Send Order
        order_type = mt5.ORDER_TYPE_BUY if signal['direction'] == 'BUY' else mt5.ORDER_TYPE_SELL
        price = mt5.symbol_info_tick(SYMBOL).ask if signal['direction'] == 'BUY' else mt5.symbol_info_tick(SYMBOL).bid
        
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": SYMBOL,
            "volume": lot_size,
            "type": order_type,
            "price": price,
            "sl": signal['sl'],
            "tp": signal['tp'],
            "deviation": MAX_SLIPPAGE,
            "magic": MAGIC_NUMBER,
            "comment": "Antigravity Bot",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": self.get_filling_mode(),
        }
        
        result = mt5.order_send(request)
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            print(f"❌ Order Failed: {result.comment}")
        else:
            print(f"✅ Order Sent! Ticket: {result.order}")
            # Save Plot
            self.plot_trade(signal, result.order)

    def get_filling_mode(self):
        """
        Dynamically determine the correct filling mode for the broker.
        """
        symbol_info = mt5.symbol_info(SYMBOL)
        if not symbol_info:
            return mt5.ORDER_FILLING_FOK # Default fallback
            
        filling_mode = symbol_info.filling_mode
        
        # Check what the broker supports
        # Note: flags are bitmasks
        # SYMBOL_FILLING_FOK = 1
        # SYMBOL_FILLING_IOC = 2
        
        # Priority: FOK > IOC > RETURN (just a heuristic, logic depends on bits)
        if filling_mode & 1: # SYMBOL_FILLING_FOK
            return mt5.ORDER_FILLING_FOK
        if filling_mode & 2: # SYMBOL_FILLING_IOC
            return mt5.ORDER_FILLING_IOC
            
        return mt5.ORDER_FILLING_RETURN # Fallback logic

    def plot_trade(self, signal, ticket):
        try:
            # We need the points p1,p2,p3. They are not in 'signal'. 
            # We need to re-find them or pass them. 
            # Since 'signal' comes from _scan_pattern, let's just grab the last 3 swings 
            # that matched the direction.
            direction = signal['direction']
            swings = self.confirmed_highs if direction == 'SELL' else self.confirmed_lows
            if len(swings) < 3: return

            p1, p2, p3 = swings[-3], swings[-2], swings[-1]
            
            # Plot Range
            start_idx = max(0, p1 - 30)
            end_idx = len(self.df) + 5 # Extend a bit forward for TP/SL lines visibility
            # subset = self.df.iloc[start_idx:end_idx].reset_index(drop=True) 
            # Slicing with end_idx > len works safely in pandas
            
            subset = self.df.iloc[start_idx:].reset_index(drop=True)
            
            # Re-map P indices to the new subset
            offset = start_idx
            sp1, sp2, sp3 = p1 - offset, p2 - offset, p3 - offset
            
            fig, ax = plt.subplots(figsize=(12, 6))
            
            # Plot Candles
            for i, row in subset.iterrows():
                color = 'green' if row['CLOSE'] >= row['OPEN'] else 'red'
                ax.plot([i, i], [row['LOW'], row['HIGH']], color='black', linewidth=1)
                rect = patches.Rectangle((i - 0.3, min(row['OPEN'], row['CLOSE'])), 0.6, abs(row['CLOSE'] - row['OPEN']), facecolor=color, edgecolor=color)
                ax.add_patch(rect)
                
            # Plot Trendline
            # y = y1 + slope * (x - x1)
            col = 'HIGH' if direction == 'SELL' else 'LOW'
            y1 = self.df.loc[p1, col]
            y3 = self.df.loc[p3, col]
            slope = (y3 - y1) / (sp3 - sp1)
            
            # Draw line extension
            x_vals = np.arange(sp1, len(subset) + 5)
            y_vals = y1 + slope * (x_vals - sp1)
            ax.plot(x_vals, y_vals, '--', color='orange', label='Trendline')
            
            # Plot Swings
            p_y = [self.df.loc[p1, col], self.df.loc[p2, col], self.df.loc[p3, col]]
            ax.scatter([sp1, sp2, sp3], p_y, color='blue', s=100, zorder=5)
            
            # Plot Entry
            entry_idx = len(self.df) - 1 - offset # Plot at current live candle index
            if entry_idx >= len(subset): entry_idx = len(subset) - 1
            
            ax.scatter(entry_idx, signal['price'], color='gold', s=200, marker='*', zorder=6, label='Entry')
            
            # --- NEW ENHANCEMENTS ---
            
            # TP / SL Lines
            ax.axhline(y=signal['sl'], color='red', linestyle='--', linewidth=1.5, label='SL')
            ax.axhline(y=signal['tp'], color='green', linestyle='--', linewidth=1.5, label='TP')
            
            # Text Annotations
            ax.text(entry_idx + 2, signal['sl'], 'SL', color='red', fontsize=10, verticalalignment='center')
            ax.text(entry_idx + 2, signal['tp'], 'TP', color='green', fontsize=10, verticalalignment='center')
            
            # Enhanced Title
            entry_time = self.df.iloc[-1]['time'].strftime('%H:%M:%S')
            title_text = (f"{direction} ENTRY | Ticket: {ticket} | Time: {entry_time}\n"
                          f"Price: {signal['price']:.5f} | SL: {signal['sl']:.5f} | TP: {signal['tp']:.5f}")
            
            ax.set_title(title_text)
            ax.legend(loc='upper left')
            ax.grid(True, alpha=0.3)
            
            # Save
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"bot_plots/{direction}_{ticket}_{timestamp}.png"
            plt.savefig(filename)
            plt.close()
            print(f"🖼️ Plot saved: {filename}")
            
        except Exception as e:
            print(f"⚠️ Plotting Error: {e}")

    def manage_trades(self):
        # 1. Get Open Positions
        positions = mt5.positions_get(symbol=SYMBOL)
        if not positions: return

        for pos in positions:
            if pos.magic != MAGIC_NUMBER: continue
            
            # Check for Partial Close / BE Logic
            # We need to know:
            # - Entry Price (pos.price_open)
            # - Current Price (pos.price_current)
            # - Initial Risk? (We don't store this easily unless we encode it in comment or magic, or estimate)
            
            # Simplified Logic matching backtest behavior:
            # TP1 reached? -> Close 50%, Move SL to Entry.
            # Trailing? -> If price moves X, move SL.
            
            # Since we don't have "Initial Risk" stored on the server trade easily,
            # We can calculate it based on current SL distance if it hasn't moved, 
            # Or use a fixed R:R assumption.
            
            # Let's assume standard trailing:
            # If profit > 1.5 * Risk (approx), close half.
            # But "Risk" is dynamic. 
            
            # Alternative: Standard Trailing Stop of X Pips.
            pass
            
            # NOTE: Implementing full state management (Partial Close state) requires a database or file.
            # For this V1 script, we will focus on ENTRY. 
            # Users often manage exits manually or use an EA for trailing.
            # BUT, to be helpful, let's add a simple Breakeven trigger.
            
            entry = pos.price_open
            current = pos.price_current
            sl = pos.sl
            
            if pos.type == mt5.POSITION_TYPE_BUY:
                roi = current - entry
                # If we are up, say, 20 pips, move SL to BE
                if roi > 0.0020 and sl < entry:
                    request = {
                        "action": mt5.TRADE_ACTION_SLTP,
                        "position": pos.ticket,
                        "sl": entry + 0.0001, # BE + little profit
                        "tp": pos.tp
                    }
                    mt5.order_send(request)
                    print(f"🔒 Moved Buy {pos.ticket} to Breakeven")

            elif pos.type == mt5.POSITION_TYPE_SELL:
                roi = entry - current
                if roi > 0.0020 and (sl > entry or sl == 0):
                    request = {
                        "action": mt5.TRADE_ACTION_SLTP,
                        "position": pos.ticket,
                        "sl": entry - 0.0001,
                        "tp": pos.tp
                    }
                    mt5.order_send(request)
                    print(f"🔒 Moved Sell {pos.ticket} to Breakeven")

    def run(self):
        print(f"🤖 Starting Bot on {SYMBOL} (Window={SWING_WINDOW})...")
        if not self.connect(): return

        while True:
            try:
                # 1. Get Data
                if not self.get_data():
                    time.sleep(10)
                    continue

                # 2. Check for New Candle (for Swings Update)
                current_candle_time = self.df.iloc[-1]['time']
                
                if self.last_candle_time != current_candle_time:
                    # New Candle Started!
                    # print(f"🕒 New Candle: {current_candle_time}")
                    self.last_candle_time = current_candle_time
                    self.update_swings() # Only update structure on close
                    
                # 3. REAL-TIME PATTERN CHECK (Every loop)
                # We check the PREVIOUS completed candle for setup, but CURRENT price for trigger.
                self.check_pattern()
                    
                # 4. Manage Open Trades
                self.manage_trades()
                
                time.sleep(1) # Check every 1 second for faster reaction
                
            except KeyboardInterrupt:
                print("🛑 Bot Stopped.")
                mt5.shutdown()
                break
            except Exception as e:
                print(f"❌ Error: {e}")
                time.sleep(10)

if __name__ == "__main__":
    bot = LiveTradingBot()
    bot.run()
