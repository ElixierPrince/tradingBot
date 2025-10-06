#!/usr/bin/env python3
"""
Live Chandelier Exit Monitor - FIXED VERSION
Now matches historical calculation EXACTLY
"""

from ibapi.wrapper import EWrapper
from ibapi.client import EClient
from ibapi.contract import Contract
from ibapi.utils import iswrapper
import datetime
import time
import threading
import os

# ========== CONFIG ==========
MAX_CANDLES = 700
TICKERS_FILE = "stockList.txt"
DATA_DIR = "data"
PORT = 7497
HOST = "127.0.0.1"

# Chandelier Exit parameters
ATR_PERIOD = 1
ATR_MULTIPLIER = 2.0
USE_CLOSE = True


# ========== HELPER FUNCTIONS ==========

def load_tickers():
    with open(TICKERS_FILE, 'r') as f:
        return [line.strip() for line in f if line.strip()]


def load_heikin_ashi_data(ticker):
    """Load complete Heikin Ashi data from multi_stock_processor.py output"""
    try:
        data_dir = os.path.join(DATA_DIR, ticker)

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
                print(f"✅ Loaded {len(ha_data['timestamps'])} historical candles for {ticker}")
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
    """Calculate True Range - matching historical logic"""
    if prev_close is None:
        return high - low

    tr1 = high - low
    tr2 = abs(high - prev_close)
    tr3 = abs(low - prev_close)

    return max(tr1, tr2, tr3)


def calculate_atr(true_ranges, period):
    """Calculate ATR using Simple Moving Average"""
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


def initialize_chandelier_exit(ha_data, atr_period=1, atr_multiplier=2.0, use_close=True):
    """
    Calculate initial Chandelier Exit state from historical data
    Returns the state needed to continue live tracking
    """
    opens = ha_data['opens']
    highs = ha_data['highs']
    lows = ha_data['lows']
    closes = ha_data['closes']

    # Storage arrays
    true_ranges = []
    atr_values = []
    longStop_values = []
    shortStop_values = []
    directions = []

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

    # Return state for live tracking
    return {
        'true_ranges': true_ranges,
        'atr_values': atr_values,
        'longStop_values': longStop_values,
        'shortStop_values': shortStop_values,
        'directions': directions,
        'last_direction': directions[-1] if directions else 1,
        'last_atr': atr_values[-1] if atr_values else 0,
        'last_long_stop': longStop_values[-1] if longStop_values else 0,
        'last_short_stop': shortStop_values[-1] if shortStop_values else 0
    }


# ========== MAIN APP ==========

class MultiLiveChandelierExit(EWrapper, EClient):
    def __init__(self, tickers):
        EClient.__init__(self, self)
        self.tickers = tickers
        self.req_id_to_ticker = {}
        self.ticker_data = {}
        self.nextOrderId = None

        # Thread safety lock for accessing ticker_data
        self.data_lock = threading.Lock()

        # Load historical data and initialize Chandelier Exit for each ticker
        for i, ticker in enumerate(tickers):
            ha_data = load_heikin_ashi_data(ticker)

            if ha_data is None:
                print(f"⚠️ Skipping {ticker} - no historical data")
                continue

            # Initialize Chandelier Exit state from historical data
            ce_state = initialize_chandelier_exit(ha_data, ATR_PERIOD, ATR_MULTIPLIER, USE_CLOSE)

            # Initialize previous HA values from last historical candle
            previous_ha_open = ha_data['opens'][-1] if ha_data['opens'] else None
            previous_ha_close = ha_data['closes'][-1] if ha_data['closes'] else None

            self.ticker_data[ticker] = {
                'req_id': i + 1,

                # Historical Heikin Ashi data (for reference and calculations)
                'ha_opens': ha_data['opens'],
                'ha_highs': ha_data['highs'],
                'ha_lows': ha_data['lows'],
                'ha_closes': ha_data['closes'],

                # Chandelier Exit state
                'true_ranges': ce_state['true_ranges'],
                'atr_values': ce_state['atr_values'],
                'longStop_values': ce_state['longStop_values'],
                'shortStop_values': ce_state['shortStop_values'],
                'directions': ce_state['directions'],

                # Current live candle tracking
                'previous_ha_open': previous_ha_open,
                'previous_ha_close': previous_ha_close,
                'current_ha_open': None,

                # FIXED: Track REGULAR candle OHLC
                'regular_candle_open': None,
                'regular_candle_high': None,
                'regular_candle_low': None,
                'regular_candle_close': None,

                'last_candle_time': None,

                # For live price tracking
                'last_price': None
            }

            self.req_id_to_ticker[i + 1] = ticker

            # Print initial state
            trend = "Bullish" if ce_state['last_direction'] == 1 else "Bearish"
            print(f"🎯 {ticker} initialized - Direction: {trend}, ATR: {ce_state['last_atr']:.4f}")

    def nextValidId(self, orderId):
        self.nextOrderId = orderId
        self.start_streams()

    def start_streams(self):
        for ticker, data in self.ticker_data.items():
            contract = Contract()
            contract.symbol = ticker
            contract.secType = "STK"
            contract.exchange = "SMART"
            contract.currency = "USD"
            # Request Last Price only
            self.reqMktData(data['req_id'], contract, '', False, False, [])
            print(f"📡 Requested market data for {ticker}")

    @iswrapper
    def tickPrice(self, reqId, tickType, price, attrib):
        if tickType == 4 and reqId in self.req_id_to_ticker:  # Last price
            ticker = self.req_id_to_ticker[reqId]
            self.handle_price_update(ticker, price)

    def handle_price_update(self, ticker, price):
        # Use thread lock to prevent race conditions
        with self.data_lock:
            data = self.ticker_data[ticker]
            current_time = datetime.datetime.now()

            # Check if a new 5-minute candle has started
            if self.is_new_candle(data, current_time):
                if data['last_candle_time'] is not None:
                    # FIXED: Set the close price BEFORE finalizing
                    data['regular_candle_close'] = data['last_price']
                    # Complete the previous candle
                    self.finalize_candle(ticker, data)

                # Initialize new candle
                if data['previous_ha_open'] is not None and data['previous_ha_close'] is not None:
                    data['current_ha_open'] = (data['previous_ha_open'] + data['previous_ha_close']) / 2
                else:
                    data['current_ha_open'] = price  # Fallback

                # FIXED: Initialize regular candle OHLC
                data['regular_candle_open'] = price
                data['regular_candle_high'] = price
                data['regular_candle_low'] = price
                data['regular_candle_close'] = None  # Will be set when candle closes
                data['last_candle_time'] = current_time

                print(f"🕯️ {ticker} - New candle started at {current_time.strftime('%H:%M:%S')}")
            else:
                # Update current candle's high and low
                if data['regular_candle_high'] is not None:
                    data['regular_candle_high'] = max(data['regular_candle_high'], price)
                else:
                    data['regular_candle_high'] = price

                if data['regular_candle_low'] is not None:
                    data['regular_candle_low'] = min(data['regular_candle_low'], price)
                else:
                    data['regular_candle_low'] = price

            # Always update last price
            data['last_price'] = price

    def finalize_candle(self, ticker, data):
        """
        Finalize the completed candle and update Chandelier Exit
        FIXED: Now uses correct REGULAR candle OHLC for HA calculation
        """
        if (data['current_ha_open'] is None or
                data['regular_candle_open'] is None or
                data['regular_candle_high'] is None or
                data['regular_candle_low'] is None or
                data['regular_candle_close'] is None):
            return

        # FIXED: Calculate HA values using REGULAR candle's OHLC
        regular_open = data['regular_candle_open']
        regular_high = data['regular_candle_high']
        regular_low = data['regular_candle_low']
        regular_close = data['regular_candle_close']

        ha_open = data['current_ha_open']
        # FIXED: Now matches historical formula exactly
        ha_close = (regular_open + regular_high + regular_low + regular_close) / 4
        ha_high = max(regular_high, ha_open, ha_close)
        ha_low = min(regular_low, ha_open, ha_close)

        # Add to historical data
        data['ha_opens'].append(ha_open)
        data['ha_highs'].append(ha_high)
        data['ha_lows'].append(ha_low)
        data['ha_closes'].append(ha_close)

        # Get previous values
        prev_close = data['ha_closes'][-2] if len(data['ha_closes']) > 1 else None

        # Calculate True Range for this candle
        tr = calculate_true_range(ha_high, ha_low, ha_close, prev_close)
        data['true_ranges'].append(tr)

        # Calculate ATR
        atr = calculate_atr(data['true_ranges'], ATR_PERIOD)
        data['atr_values'].append(atr)

        # Calculate extremums over the period
        current_index = len(data['ha_closes']) - 1
        if USE_CLOSE:
            highest = get_highest_in_period(data['ha_closes'], ATR_PERIOD, current_index)
            lowest = get_lowest_in_period(data['ha_closes'], ATR_PERIOD, current_index)
        else:
            highest = get_highest_in_period(data['ha_highs'], ATR_PERIOD, current_index)
            lowest = get_lowest_in_period(data['ha_lows'], ATR_PERIOD, current_index)

        # Calculate basic stops
        basic_long_stop = highest - (atr * ATR_MULTIPLIER)
        basic_short_stop = lowest + (atr * ATR_MULTIPLIER)

        # Get previous stops
        prev_long_stop = data['longStop_values'][-1] if data['longStop_values'] else basic_long_stop
        prev_short_stop = data['shortStop_values'][-1] if data['shortStop_values'] else basic_short_stop

        # Apply TradingView trailing stop logic
        if prev_close is not None and prev_close > prev_long_stop:
            longStop = max(basic_long_stop, prev_long_stop)
        else:
            longStop = basic_long_stop

        if prev_close is not None and prev_close < prev_short_stop:
            shortStop = min(basic_short_stop, prev_short_stop)
        else:
            shortStop = basic_short_stop

        data['longStop_values'].append(round(longStop, 2))
        data['shortStop_values'].append(round(shortStop, 2))

        # Direction calculation (TradingView logic)
        prev_direction = data['directions'][-1] if data['directions'] else 1

        if ha_close > prev_short_stop:
            direction = 1  # Bullish
        elif ha_close < prev_long_stop:
            direction = -1  # Bearish
        else:
            direction = prev_direction  # Keep previous direction

        data['directions'].append(direction)

        # Signal generation - CHECK FOR DIRECTION CHANGE
        signal = "No Signal"
        if prev_direction == -1 and direction == 1:
            signal = "Buy"
        elif prev_direction == 1 and direction == -1:
            signal = "Sell"

        # Update previous values for next candle
        data['previous_ha_open'] = ha_open
        data['previous_ha_close'] = ha_close

        # Print update
        trend = "Bullish" if direction == 1 else "Bearish"
        timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        print(f"\n{'=' * 80}")
        print(f"📊 {ticker} - Candle Completed at {timestamp}")
        print(f"{'=' * 80}")
        print(f"Regular OHLC: O=${regular_open:.2f} H=${regular_high:.2f} L=${regular_low:.2f} C=${regular_close:.2f}")
        print(f"HA OHLC: O=${ha_open:.2f} H=${ha_high:.2f} L=${ha_low:.2f} C=${ha_close:.2f}")
        print(f"ATR: {atr:.4f}")
        print(f"Long Stop: ${longStop:.2f} | Short Stop: ${shortStop:.2f}")
        print(f"Direction: {trend}")

        if signal != "No Signal":
            emoji = "🟢" if signal == "Buy" else "🔴"
            print(f"\n{emoji} *** {signal.upper()} SIGNAL *** {emoji}")
            print(f"{ticker} changed from {'Bearish' if prev_direction == -1 else 'Bullish'} to {trend}")
        else:
            print(f"Signal: {signal}")

        print(f"{'=' * 80}\n")

    def is_new_candle(self, data, current_time):
        """Check if we're at the start of a new 5-minute candle"""
        if data['last_candle_time'] is None:
            return True

        # More robust candle detection
        current_5min_interval = current_time.replace(second=0, microsecond=0)
        current_5min_interval = current_5min_interval.replace(
            minute=(current_time.minute // 5) * 5
        )

        last_5min_interval = data['last_candle_time'].replace(second=0, microsecond=0)
        last_5min_interval = last_5min_interval.replace(
            minute=(data['last_candle_time'].minute // 5) * 5
        )

        # Check if we've moved to a new 5-minute interval
        return current_5min_interval > last_5min_interval

    def error(self, reqId, errorCode, errorString, *args):
        ticker = self.req_id_to_ticker.get(reqId, 'Unknown')
        print(f"Error for {ticker} (Request ID: {reqId}): {errorCode} - {errorString}")

    def connectionClosed(self):
        print("Connection closed")


# ========== MAIN ==========

if __name__ == '__main__':
    tickers = load_tickers()[:15]  # First 15 tickers
    print(f"🚀 Starting Live Chandelier Exit Monitor (FIXED VERSION)")
    print(f"Tracking tickers: {tickers}")
    print(f"Parameters: ATR Period={ATR_PERIOD}, Multiplier={ATR_MULTIPLIER}, Use Close={USE_CLOSE}")
    print("=" * 80)

    app = MultiLiveChandelierExit(tickers)
    app.connect(HOST, PORT, 1)

    # Run the API event loop in a separate thread
    # This allows ALL tickers to be processed concurrently
    api_thread = threading.Thread(target=app.run, daemon=True)
    api_thread.start()

    print("✅ API thread started - monitoring all tickers simultaneously")
    print("Press Ctrl+C to stop...\n")

    # Keep main thread alive
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n🛑 Shutting down...")
        app.disconnect()
