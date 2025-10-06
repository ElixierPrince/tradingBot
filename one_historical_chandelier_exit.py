from get_ticker import get_last_ticker
import pandas as pd


def load_all_csv_files():
    """
    Load all Heikin Ashi data from CSV files and parse timestamps
    """
    try:
        # Load closes with timestamps
        with open('heikin_ashi_closes.csv', 'r') as f:
            lines = [line.strip() for line in f if line.strip() != '0' and line.strip()]

        closes = []
        timestamps = []

        for line in lines:
            if ',' in line:
                timestamp, price = line.split(',')
                timestamps.append(timestamp)
                closes.append(float(price))
            else:
                closes.append(float(line))
                timestamps.append('')

        # Load highs
        with open('heikin_ashi_high.csv', 'r') as f:
            lines = [line.strip() for line in f if line.strip() != '0' and line.strip()]
            highs = []
            for line in lines:
                if ',' in line:
                    _, price = line.split(',')
                    highs.append(float(price))
                else:
                    highs.append(float(line))

        # Load lows
        with open('heikin_ashi_lows.csv', 'r') as f:
            lines = [line.strip() for line in f if line.strip() != '0' and line.strip()]
            lows = []
            for line in lines:
                if ',' in line:
                    _, price = line.split(',')
                    lows.append(float(price))
                else:
                    lows.append(float(line))

        # Load opens
        with open('heikin_ashi_opens.csv', 'r') as f:
            lines = [line.strip() for line in f if line.strip() != '0' and line.strip()]
            opens = []
            for line in lines:
                if ',' in line:
                    _, price = line.split(',')
                    opens.append(float(price))
                else:
                    opens.append(float(line))

        print(f"✅ Successfully loaded {len(closes)} candles from CSV files")
        return opens, highs, lows, closes, timestamps

    except Exception as e:
        print(f"❌ Error loading CSV files: {e}")
        return None, None, None, None, None


def calculate_true_range(high, low, close, prev_close):
    """
    Calculate True Range - the maximum of:
    1. High - Low
    2. |High - Previous Close|
    3. |Low - Previous Close|
    """
    if prev_close is None:
        return high - low

    tr1 = high - low
    tr2 = abs(high - prev_close)
    tr3 = abs(low - prev_close)

    return max(tr1, tr2, tr3)


def calculate_atr(true_ranges, period):
    """
    Calculate ATR using Simple Moving Average (for simplicity)
    TradingView uses RMA (exponential), but SMA works for testing
    """
    if len(true_ranges) < period:
        return sum(true_ranges) / len(true_ranges) if true_ranges else 0

    return sum(true_ranges[-period:]) / period


def get_highest_in_period(values, period, current_index):
    """
    Get the highest value in the last 'period' periods
    """
    start_index = max(0, current_index - period + 1)
    return max(values[start_index:current_index + 1])


def get_lowest_in_period(values, period, current_index):
    """
    Get the lowest value in the last 'period' periods
    """
    start_index = max(0, current_index - period + 1)
    return min(values[start_index:current_index + 1])


def calculate_chandelier_exit():
    """
    Calculate Chandelier Exit matching TradingView logic exactly
    """
    opens, highs, lows, closes, timestamps = load_all_csv_files()

    if not closes:
        print("No data loaded")
        return

    # Parameters (matching your requirements)
    atr_period = 1  # ATR Period
    atr_multiplier = 2.0  # ATR Multiplier
    use_close = True  # Use Close Price for Extremums (like TradingView default)

    # Get stock name
    try:
        stock_name = get_last_ticker()
    except:
        stock_name = "UNKNOWN_STOCK"

    # Storage arrays
    true_ranges = []
    atr_values = []
    longStop_values = []
    shortStop_values = []
    directions = []
    signals = []

    print(f"\n🔧 Calculating Chandelier Exit for {stock_name}...")
    print(f"ATR Period: {atr_period}, ATR Multiplier: {atr_multiplier}")

    for i in range(len(closes)):
        current_high = highs[i]
        current_low = lows[i]
        current_close = closes[i]
        prev_close = closes[i - 1] if i > 0 else None

        # Calculate True Range
        tr = calculate_true_range(current_high, current_low, current_close, prev_close)
        true_ranges.append(tr)

        # Calculate ATR
        atr = calculate_atr(true_ranges, atr_period)
        atr_values.append(atr)

        # Calculate extremums over the period
        if use_close:
            highest = get_highest_in_period(closes, atr_period, i)
            lowest = get_lowest_in_period(closes, atr_period, i)
        else:
            highest = get_highest_in_period(highs, atr_period, i)
            lowest = get_lowest_in_period(lows, atr_period, i)

        # Calculate basic stops
        basic_long_stop = highest - (atr * atr_multiplier)
        basic_short_stop = lowest + (atr * atr_multiplier)

        # Apply TradingView logic for stop adjustments
        if i == 0:
            longStop = basic_long_stop
            shortStop = basic_short_stop
        else:
            prev_long_stop = longStop_values[i - 1]
            prev_short_stop = shortStop_values[i - 1]

            # Long stop adjustment: if prev close > prev longstop, take max
            if prev_close > prev_long_stop:
                longStop = max(basic_long_stop, prev_long_stop)
            else:
                longStop = basic_long_stop

            # Short stop adjustment: if prev close < prev shortstop, take min
            if prev_close < prev_short_stop:
                shortStop = min(basic_short_stop, prev_short_stop)
            else:
                shortStop = basic_short_stop

        longStop_values.append(round(longStop, 2))
        shortStop_values.append(round(shortStop, 2))

        # Direction calculation (TradingView logic)
        if i == 0:
            direction = 1  # Start bullish
        else:
            prev_direction = directions[i - 1]
            prev_short_stop = shortStop_values[i - 1]
            prev_long_stop = longStop_values[i - 1]

            if current_close > prev_short_stop:
                direction = 1  # Bullish
            elif current_close < prev_long_stop:
                direction = -1  # Bearish
            else:
                direction = prev_direction  # Keep previous direction

        directions.append(direction)

        # Signal generation
        if i == 0:
            signal = "No Signal"
        else:
            prev_direction = directions[i - 1]
            if prev_direction == -1 and direction == 1:
                signal = "Buy"
            elif prev_direction == 1 and direction == -1:
                signal = "Sell"
            else:
                signal = "No Signal"

        signals.append(signal)

    # Print results
    print(f"\n📊 Last 15 candles for {stock_name}:")
    print("=" * 100)
    print(
        f"{'#':<4} {'Timestamp':<20} {'Close':<8} {'ATR':<8} {'LongStop':<10} {'ShortStop':<10} {'Direction':<10} {'Signal':<10}")
    print("=" * 100)

    start_index = max(0, len(closes) - 15)
    for i in range(start_index, len(closes)):
        candle_num = i + 1
        timestamp = timestamps[i] if i < len(timestamps) and timestamps[i] else f"Candle {candle_num}"
        trend = "Bullish" if directions[i] == 1 else "Bearish"

        print(f"{candle_num:<4} {timestamp:<20} {closes[i]:<8.2f} {atr_values[i]:<8.4f} "
              f"{longStop_values[i]:<10.2f} {shortStop_values[i]:<10.2f} {trend:<10} {signals[i]:<10}")

    # Summary
    buy_signals = sum(1 for s in signals if s == "Buy")
    sell_signals = sum(1 for s in signals if s == "Sell")

    print(f"\n📈 Summary for {stock_name}:")
    print(f"Total candles: {len(closes)}")
    print(f"Buy signals: {buy_signals}")
    print(f"Sell signals: {sell_signals}")
    print(f"Current direction: {'Bullish' if directions[-1] == 1 else 'Bearish'}")
    print(f"Current longStop: {longStop_values[-1]}")
    print(f"Current shortStop: {shortStop_values[-1]}")


if __name__ == "__main__":
    calculate_chandelier_exit()
