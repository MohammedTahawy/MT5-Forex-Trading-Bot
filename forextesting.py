import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as patches

# ==========================================
# CONFIGURATION (STRICT + NO DUPLICATES)
# ==========================================
DATA_FILENAME = 'M5oneyear.csv'
STARTING_CAPITAL = 1_000
RISK_PER_TRADE_PERCENT = 0.02
REWARD_RATIO = 1.5
SWING_WINDOW = 5               
LINEARITY_THRESHOLD = 0.0007   
TREND_LOOKBACK = 20             
MAX_PLOTS = 1

class PaperTradingBot:
    def __init__(self, data_path):
        self.data_path = data_path
        self.capital = STARTING_CAPITAL
        self.open_trades = []
        self.closed_trades = []
        self.df = None
        self.plot_count = 0
        
        # === FIX: MEMORY OF TRADED PATTERNS ===
        self.traded_patterns = set() 

    def load_data(self):
        try:
            self.df = pd.read_csv(self.data_path)
            self.df.columns = [c.replace('<', '').replace('>', '') for c in self.df.columns]
            self.df['datetime'] = pd.to_datetime(self.df['DATE'] + ' ' + self.df['TIME'])
            self.df = self.df.reset_index(drop=True)
            print(f"✅ Data Loaded: {len(self.df)} candles.")
            return True
        except Exception as e:
            print(f"❌ Error: {e}")
            return False

    def find_swings(self):
        df = self.df
        df['swing_high'] = df['HIGH'].rolling(window=SWING_WINDOW*2+1, center=True).max() == df['HIGH']
        df['swing_low'] = df['LOW'].rolling(window=SWING_WINDOW*2+1, center=True).min() == df['LOW']
        self.high_indices = df.index[df['swing_high']].tolist()
        self.low_indices = df.index[df['swing_low']].tolist()

    def run_simulation(self):
        print(f"🚀 Running Simulation (No Duplicates)...")
        start_idx = max(200, TREND_LOOKBACK + SWING_WINDOW)

        for i in range(start_idx, len(self.df)):
            current_candle = self.df.iloc[i]
            
            # 1. Manage Open Trades
            for trade in self.open_trades[:]:
                self.manage_trade(trade, current_candle, i)

            # 2. Check for New Pattern
            # Only if we don't have an open trade (Optional: Remove this check for parallel trading)
            if len(self.open_trades) == 0:
                trade = self.check_pattern(i, 'SELL')
                if not trade:
                    trade = self.check_pattern(i, 'BUY')

                if trade:
                    self.execute_trade(trade)
        
        print(f"DEBUG: Simulation finished. Closed trades: {len(self.closed_trades)}")
        self.generate_reports()
        self.generate_weekly_report()

    def check_pattern(self, current_idx, direction):
        # Look for swings strictly in the past
        swings = self.high_indices if direction == 'SELL' else self.low_indices
        past_swings = [s for s in swings if s < current_idx]
        
        if len(past_swings) < 3: return None
        
        p1, p2, p3 = past_swings[-3], past_swings[-2], past_swings[-1]
        
        # === FIX: CHECK IF PATTERN WAS ALREADY TRADED ===
        if p3 in self.traded_patterns: return None

        # Stale Check
        if (current_idx - p3) > 30: return None 

        col = 'HIGH' if direction == 'SELL' else 'LOW'
        y1, y2, y3 = self.df.loc[p1, col], self.df.loc[p2, col], self.df.loc[p3, col]

        # 1. Pre-Trend Context
        past_idx = max(0, p1 - TREND_LOOKBACK)
        past_price = self.df.loc[past_idx, 'CLOSE']
        if direction == 'SELL' and y1 <= past_price + 0.0010: return None 
        if direction == 'BUY' and y1 >= past_price - 0.0010: return None

        # 2. Strict Series Order
        if direction == 'BUY' and not (y1 > y2 and y2 > y3): return None
        if direction == 'SELL' and not (y1 < y2 and y2 < y3): return None

        # 3. Linearity
        slope = (y3 - y1) / (p3 - p1)
        expected_y2 = y1 + slope * (p2 - p1)
        if abs(y2 - expected_y2) > LINEARITY_THRESHOLD: return None

        # 4. Trigger
        row = self.df.iloc[current_idx]
        line_val = y1 + slope * (current_idx - p1)
        
        triggered = False
        if direction == 'BUY' and row['CLOSE'] > line_val + 0.0001: triggered = True
        if direction == 'SELL' and row['CLOSE'] < line_val - 0.0001: triggered = True
        
        if triggered:
            sl = y3
            sl = sl + 0.0002 if direction == 'SELL' else sl - 0.0002
            risk = abs(row['CLOSE'] - sl)
            if risk < 0.00005: return None
            
            tp = row['CLOSE'] - (risk * REWARD_RATIO) if direction == 'SELL' else row['CLOSE'] + (risk * REWARD_RATIO)
            
            return {
                'direction': direction,
                'entry_idx': current_idx, 'entry_time': row['datetime'], 'entry_price': row['CLOSE'],
                'sl': sl, 'tp': tp, 'initial_risk': risk,
                'p1': p1, 'p2': p2, 'p3': p3, 'slope': slope, 'y1': y1, 'past_idx': past_idx
            }
        return None

    def execute_trade(self, trade):
        # === FIX: MARK PATTERN AS USED ===
        self.traded_patterns.add(trade['p3'])
        
        risk_amt = self.capital * RISK_PER_TRADE_PERCENT
        trade['units'] = risk_amt / trade['initial_risk']
        self.open_trades.append(trade)

    def manage_trade(self, trade, candle, current_idx):
        direction = trade['direction']
        sl = trade['sl']
        tp = trade['tp']
        
        if (direction == 'SELL' and candle['HIGH'] >= sl) or \
           (direction == 'BUY' and candle['LOW'] <= sl):
            self.close_trade(trade, sl, candle['datetime'], "Stop Loss")
            return

        if (direction == 'SELL' and candle['LOW'] <= tp) or \
           (direction == 'BUY' and candle['HIGH'] >= tp):
            self.close_trade(trade, tp, candle['datetime'], "Take Profit")
            return

        if current_idx == len(self.df) - 1:
            self.close_trade(trade, candle['CLOSE'], candle['datetime'], "End of Data")

    def close_trade(self, trade, exit_price, exit_time, reason):
        units = trade['units']
        if trade['direction'] == 'SELL':
            pnl = (trade['entry_price'] - exit_price) * units
        else:
            pnl = (exit_price - trade['entry_price']) * units
            
        self.capital += pnl
        
        trade['outcome'] = 'WIN' if pnl > 0 else 'LOSS'
        trade['total_pnl'] = pnl
        trade['exit_time'] = exit_time
        trade['exit_price'] = exit_price
        trade['exit_reason'] = reason
        trade['exit_index'] = self.df.index[self.df['datetime'] == exit_time][0]
        
        self.closed_trades.append(trade)
        self.open_trades.remove(trade)
        
        if self.plot_count < MAX_PLOTS:
            self.plot_trade(trade)
            self.plot_count += 1

    def plot_trade(self, trade):
        try:
            start_idx = max(0, trade['past_idx']) 
            end_idx = min(len(self.df), trade['exit_index'] + 10)
            subset = self.df.iloc[start_idx:end_idx]
            
            fig, ax = plt.subplots(figsize=(14, 7))
            
            for idx, row in subset.iterrows():
                color = 'green' if row['CLOSE'] >= row['OPEN'] else 'red'
                ax.plot([idx, idx], [row['LOW'], row['HIGH']], color='black', linewidth=1)
                rect = patches.Rectangle((idx - 0.3, min(row['OPEN'], row['CLOSE'])), 0.6, abs(row['CLOSE'] - row['OPEN']), facecolor=color, edgecolor=color)
                ax.add_patch(rect)

            x_vals = np.arange(trade['p1'], trade['entry_idx'] + 5)
            y_vals = trade['y1'] + trade['slope'] * (x_vals - trade['p1'])
            ax.plot(x_vals, y_vals, '--', color='orange', linewidth=2, label='Pattern Line')

            p_idx = [trade['p1'], trade['p2'], trade['p3']]
            col = 'HIGH' if trade['direction'] == 'SELL' else 'LOW'
            ax.scatter(p_idx, [self.df.loc[p, col] for p in p_idx], color='blue', s=80, zorder=5)

            ax.scatter(trade['entry_idx'], trade['entry_price'], color='gold', s=200, marker='*')
            ax.axhline(trade['sl'], color='red', linestyle=':', label='Stop Loss')
            ax.axhline(trade['tp'], color='green', linestyle='--', label='Take Profit')

            ax.set_title(f"Trade {len(self.closed_trades)} | {trade['direction']} | {trade['outcome']} | PnL: ${trade['total_pnl']:,.2f}", fontsize=14)
            ax.legend()
            # plt.show()
        except: pass

    def generate_reports(self):
        if not self.closed_trades: print("No trades."); return

        sorted_trades = sorted(self.closed_trades, key=lambda x: x['entry_time'])
        df = pd.DataFrame(sorted_trades)
        wins = len(df[df['total_pnl'] > 0])
        
        print("\n" + "="*60)
        print(f" FINAL REPORT (Fixed Duplicates)")
        print("="*60)
        print(f"Final Capital:      ${self.capital:,.2f}")
        print(f"Total Trades:       {len(df)}")
        print(f"Win Rate:           {(wins/len(df))*100:.1f}%")
        
        print("\n" + "="*60)
        print(" TRADE LOG")
        print("="*60)
        print(f"{'Entry Time':<20} {'Type':<5} {'Price':<10} {'PnL':<10} {'Reason'}")
        for t in sorted_trades:
            print(f"{t['entry_time'].strftime('%Y-%m-%d %H:%M'):<20} {t['direction']:<5} {t['entry_price']:<10.5f} {t['total_pnl']:<10.2f} {t['exit_reason']}")

    def generate_weekly_report(self):
        if not self.closed_trades:
            print("No trades for weekly report.")
            return

        df = pd.DataFrame(self.closed_trades)
        # Ensure entry_time is datetime
        df['entry_time'] = pd.to_datetime(df['entry_time'])
        
        # Set index to entry_time for resampling
        df.set_index('entry_time', inplace=True)
        
        # Resample by week (ending Friday)
        weekly = df.resample('W-FRI').agg({
            'total_pnl': 'sum',
            'outcome': lambda x: (x == 'WIN').sum(), # Count wins
            'direction': 'count' # Total trades
        })
        
        weekly.rename(columns={'outcome': 'wins', 'direction': 'total_trades'}, inplace=True)
        # Avoid division by zero
        weekly['win_rate'] = weekly.apply(lambda row: (row['wins'] / row['total_trades'] * 100) if row['total_trades'] > 0 else 0, axis=1)
        weekly['cum_pnl'] = weekly['total_pnl'].cumsum()
        
        print("\n" + "="*60)
        print(" WEEKLY PERFORMANCE REPORT")
        print("="*60)
        print(f"{'Week Ending':<15} {'Trades':<10} {'Win Rate':<10} {'PnL':<15} {'Cum PnL'}")
        print("-" * 60)
        
        for date, row in weekly.iterrows():
            date_str = date.strftime('%Y-%m-%d')
            print(f"{date_str:<15} {int(row['total_trades']):<10} {row['win_rate']:<10.1f}% ${row['total_pnl']:<15,.2f} ${row['cum_pnl']:,.2f}")
        print("="*60 + "\n")

if __name__ == "__main__":
    bot = PaperTradingBot(DATA_FILENAME)
    if bot.load_data():
        bot.find_swings()
        bot.run_simulation()
