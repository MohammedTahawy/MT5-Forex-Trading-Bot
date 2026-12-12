from new_bot import LiveTradingBot, SYMBOL, MAGIC_NUMBER
import MetaTrader5 as mt5

def test_bot():
    print("🧪 Starting Bot Diagnostic Mode...")
    print("=======================================")
    
    # 1. Initialize
    bot = LiveTradingBot()
    
    # 2. Test Connection
    print("[1/4] Testing Connection...")
    if not bot.connect():
        print("❌ Connection Failed. Is MT5 open?")
        return
    print(f"✅ Connection OK. Account: {mt5.account_info().login}")

    # 3. Test Data Fetching
    print("\n[2/4] Testing Data Fetch...")
    if not bot.get_data():
        print("❌ Data Fetch Failed. Check SYMBOL in live_bot.py")
        return
    last_time = bot.df.iloc[-1]['time']
    print(f"✅ Data Fetched: {len(bot.df)} candles.")
    print(f"   Last Candle Time: {last_time}")

    # 4. Test Strategy Logic
    print("\n[3/4] Testing Strategy Logic...")
    try:
        bot.update_swings()
        print(f"✅ Swing Detection Run. Found {len(bot.confirmed_highs)} Highs, {len(bot.confirmed_lows)} Lows in loaded history.")
        # Trigger pattern check (likely won't find signal, but ensures no crash)
        bot.check_pattern()
        print("✅ Pattern Scan Run (No crash).")
    except Exception as e:
        print(f"❌ Logic Error: {e}")
        return

    # 5. Test Order System (Dry Run)
    print("\n[4/4] Testing Order System (Dry Run)...")
    print("   (Using mt5.order_check to validate without placing a trade)")
    
    symbol_info = mt5.symbol_info(SYMBOL)
    if not symbol_info:
        print(f"❌ Symbol {SYMBOL} not found in Market Watch.")
        return

    if not symbol_info.visible:
        print(f"⚠️ Symbol {SYMBOL} is not visible. Attempting to select...")
        if not mt5.symbol_select(SYMBOL, True):
            print(f"❌ Failed to select {SYMBOL}")
            return

    # Construct a Dummy Buy Order
    tick = mt5.symbol_info_tick(SYMBOL)
    current_price = tick.ask
    
    # Determine Filling Mode
    filling_mode = mt5.ORDER_FILLING_FOK
    if symbol_info.filling_mode & 2: # SYMBOL_FILLING_IOC
        filling_mode = mt5.ORDER_FILLING_IOC
    elif symbol_info.filling_mode & 1: # SYMBOL_FILLING_FOK
         filling_mode = mt5.ORDER_FILLING_FOK
    else:
         filling_mode = mt5.ORDER_FILLING_RETURN

    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": SYMBOL,
        "volume": 0.01,
        "type": mt5.ORDER_TYPE_BUY,
        "price": current_price,
        "sl": current_price - 0.0050,
        "tp": current_price + 0.0050,
        "deviation": 10,
        "magic": MAGIC_NUMBER,
        "comment": "Bot Diagnostic",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": filling_mode,
    }
    
    # Check Logic
    result = mt5.order_check(request)
    # Check for success (10009) OR "Done" comment (sometimes code behaves oddly on check)
    if result.retcode == mt5.TRADE_RETCODE_DONE or result.comment == "Done" or result.retcode == 0:
        print("✅ Order Check PASSED. Broker accepts parameters.")
    else:
        print(f"❌ Order Check FAILED: {result.comment}")
        print("   Note: This might be due to Market Closed or 'Algo Trading' disabled in MT5.")

    print("\n=======================================")
    print("🎉 DIAGNOSTIC COMPLETE")

if __name__ == "__main__":
    test_bot()
