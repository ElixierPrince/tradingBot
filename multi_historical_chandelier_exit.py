#!/usr/bin/env python3
"""
Validation Script - Matches one_historical_chandelier_exit.py logic EXACTLY
"""

import os
from datetime import datetime


def load_heikin_ashi_data(ticker):
    """Load Heikin Ashi data from multi_stock_processor.py output"""
    try:
        data_dir = os.path.join("data", ticker)

        if not os.path.exists(data_dir):
            print(f"❌ Directory not found: {data_dir}")
            return None

        ha_data = {
            'timestamps': [],
            'opens': [],
            'highs': [],
            'lows': [],
            'closes': []
        }

        # Load closes
        closes_file = os.path.join(data_dir, "heikin_ashi_closes.csv")
        if os.path.exists(closes_file):
            with open(closes_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line and line != '0':
                        timestamp, value = line.split(',')
                        ha_data['timestamps'].append(timestamp)
                        ha_data['closes'].append(float(value))

        # Load highs
        highs_file = os.path.join(data_dir, "heikin_ashi_high.csv")
        if os.path.exists(highs_file):
            with open(highs_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line and line != '0':
                        _, value = line.split(',')
                        ha_data['highs'].append(float(value))

        # Load lows
        lows_file = os.path.join(data_dir, "heikin_ashi_lows.csv")
        if os.path.exists(lows_file):
            with open(lows_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line and line != '0':
                        _, value = line.split(',')
                        ha_data['lows'].append(float(value))

        # Load opens
        opens_file = os.path.join(data_dir, "heikin_ashi_opens.csv")
        if os.path.exists(opens_file):
            with open(opens_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line and line != '0':
                        _, value = line.split(',')
                        ha_data['opens'].append(float(value))

        if len(ha_data['timestamps']) > 0:
            lengths = [len(ha_data['timestamps']), len(ha_data['opens']),
                       len(ha_data['highs']), len(ha_data['lows']), len(ha_data['closes'])]
            if len(set(lengths)) == 1:
                print(f"✅ Loaded {len(ha_data['timestamps'])} candles for {ticker}")
                return ha_data
            else:
                print(f"❌ Data length mismatch for {ticker}: {lengths}")
                return None
        else:
            print(f"❌ No data found for {ticker}")
            return None

    except Exception as e:
        print(f"❌ Error loading data for {ticker}: {e}")
        return None


def calculate_true_range(high, low, close, prev_close):
    """
    Calculate True Range - matching one_historical_chandelier_exit.py exactly
    """
    if prev_close is None:
        return high - low

    tr1 = high - low
    tr2 = abs(high - prev_close)
    tr3 = abs(low - prev_close)

    return max(tr1, tr2, tr3)


def calculate_atr(true_ranges, period):
    """
    Calculate ATR using Simple Moving Average
    Matching one_historical_chandelier_exit.py exactly
    """
    if len(true_ranges) < period:
        return sum(true_ranges) / len(true_ranges) if true_ranges else 0

    return sum(true_ranges[-period:]) / period


def get_highest_in_period(values, period, current_index):
    """Get the highest value in the last 'period' periods"""
    start_index = max(0, current_index - period + 1)
    return max(values[start_index:current_index + 1])


def get_lowest_in_period(values, period, current_index):
    """Get the lowest value in the last 'period' periods"""
    start_index = max(0, current_index - period + 1)
    return min(values[start_index:current_index + 1])


def calculate_chandelier_exit(ha_data, atr_period=1, atr_multiplier=2.0, use_close=True):
    """
    Calculate Chandelier Exit matching one_historical_chandelier_exit.py EXACTLY
    """
    opens = ha_data['opens']
    highs = ha_data['highs']
    lows = ha_data['lows']
    closes = ha_data['closes']
    timestamps = ha_data['timestamps']

    # Storage arrays
    true_ranges = []
    atr_values = []
    longStop_values = []
    shortStop_values = []
    directions = []
    signals = []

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

        # Apply TradingView trailing stop logic
        if i == 0:
            longStop = basic_long_stop
            shortStop = basic_short_stop
        else:
            prev_long_stop = longStop_values[i - 1]
            prev_short_stop = shortStop_values[i - 1]

            # Long stop adjustment: can only move UP when in long position
            if prev_close > prev_long_stop:
                longStop = max(basic_long_stop, prev_long_stop)
            else:
                longStop = basic_long_stop

            # Short stop adjustment: can only move DOWN when in short position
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

    # Package results
    results = []
    for i in range(len(closes)):
        trend = "Bullish" if directions[i] == 1 else "Bearish"
        results.append({
            'timestamp': timestamps[i],
            'close': closes[i],
            'atr': atr_values[i],
            'long_stop': longStop_values[i],
            'short_stop': shortStop_values[i],
            'direction': trend,
            'signal': signals[i]
        })

    return results


def print_signals_table(ticker, results, last_n=10):
    """Print signals matching one_historical_chandelier_exit.py format"""

    print(f"\n{'=' * 110}")
    print(f"📊 CHANDELIER EXIT SIGNALS FOR {ticker} (Last {last_n} candles)")
    print(f"{'=' * 110}")
    print(
        f"{'Timestamp':<20} {'Close':<8} {'ATR':<8} {'LongStop':<10} {'ShortStop':<10} {'Direction':<10} {'Signal':<10}")
    print(f"{'-' * 110}")

    # Print only last N signals
    for result in results[-last_n:]:
        timestamp = result['timestamp']
        close = f"{result['close']:.2f}"
        atr = f"{result['atr']:.4f}"
        long_stop = f"{result['long_stop']:.2f}"
        short_stop = f"{result['short_stop']:.2f}"
        direction = result['direction']
        signal = result['signal']

        print(f"{timestamp:<20} {close:<8} {atr:<8} {long_stop:<10} {short_stop:<10} {direction:<10} {signal:<10}")

    print(f"{'=' * 110}\n")


def run_validation_suite():
    """Run validation suite for all stocks"""

    print("🚀 STARTING CHANDELIER EXIT VALIDATION SUITE")
    print("=" * 110)
    print("Parameters: ATR Period = 1, ATR Multiplier = 2.0, Use Close = True")
    print("=" * 110)

    # Load tickers
    try:
        with open('stockList.txt', 'r') as f:
            tickers = [line.strip() for line in f if line.strip()]
    except:
        print("❌ Could not load stockList.txt")
        return

    overall_results = []

    for ticker in tickers:
        try:
            # Load Heikin Ashi data
            ha_data = load_heikin_ashi_data(ticker)

            if ha_data:
                # Calculate Chandelier Exit signals using EXACT historical logic
                results = calculate_chandelier_exit(ha_data, atr_period=1, atr_multiplier=2.0, use_close=True)

                if results:
                    # Print last 10 candles
                    print_signals_table(ticker, results, last_n=10)

                    # Count signal changes in last 10
                    last_10 = results[-10:]
                    buy_signals = sum(1 for r in last_10 if r['signal'] == "Buy")
                    sell_signals = sum(1 for r in last_10 if r['signal'] == "Sell")
                    overall_results.append((ticker, len(results), buy_signals, sell_signals))
                else:
                    print(f"⚠️  Could not calculate signals for {ticker}")
            else:
                print(f"⚠️  No data available for {ticker}")

        except Exception as e:
            print(f"❌ Error processing {ticker}: {e}")
            import traceback
            traceback.print_exc()

    if overall_results:
        print(f"\n{'=' * 110}")
        print(f"🎯 SUMMARY (Last 10 candles per stock)")
        print(f"{'=' * 110}")
        print(f"{'Ticker':<10} {'Total Candles':<15} {'Buy Signals':<15} {'Sell Signals'}")
        print(f"{'-' * 110}")
        for ticker, total, buys, sells in overall_results:
            print(f"{ticker:<10} {total:<15} {buys:<15} {sells}")
        print(f"{'=' * 110}")
    else:
        print("\n❌ No validation data available")


if __name__ == "__main__":
    run_validation_suite()