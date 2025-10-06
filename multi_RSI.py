from ibapi.wrapper import EWrapper
from ibapi.client import EClient
from ibapi.contract import Contract
from ibapi.utils import iswrapper
from collections import deque
import datetime
import time
import csv
import threading
import os

# ========== CONFIG ==========
MAX_CANDLES = 700
TICKERS_FILE = "stockList.txt"
DATA_DIR = "data"
PORT = 7497
HOST = "127.0.0.1"


# ========== HELPER FUNCTIONS ==========

def load_tickers():
    with open(TICKERS_FILE, 'r') as f:
        return [line.strip() for line in f if line.strip()]


def load_heikin_ashi_closes(ticker):
    path = os.path.join(DATA_DIR, ticker, "heikin_ashi_closes.csv")
    try:
        with open(path, "r") as f:
            reader = csv.reader(f)
            historical_prices = []
            for row in reader:
                try:
                    if row and len(row) >= 2 and row[1] != '0':  # timestamp,price format - skip trailing '0'
                        historical_prices.append(float(row[1]))
                    elif row and len(row) == 1 and row[0] != '0':  # price only format - skip trailing '0'
                        historical_prices.append(float(row[0]))
                except (ValueError, IndexError):
                    continue
            return deque(historical_prices, maxlen=MAX_CANDLES)
    except Exception as e:
        print(f"Error loading data for {ticker}: {e}")
        return deque(maxlen=MAX_CANDLES)


# ========== MAIN APP ==========

class MultiRSIApp(EWrapper, EClient):
    def __init__(self, tickers):
        EClient.__init__(self, self)
        self.tickers = tickers
        self.req_id_to_ticker = {}
        self.ticker_data = {}
        self.nextOrderId = None

        # Thread safety lock for accessing ticker_data
        self.data_lock = threading.Lock()

        for i, ticker in enumerate(tickers):
            heikin_ashi_closes = load_heikin_ashi_closes(ticker)

            # Initialize previous HA values from last historical data
            previous_ha_open = None
            previous_ha_close = None
            if len(heikin_ashi_closes) >= 2:
                previous_ha_close = heikin_ashi_closes[-1]
                previous_ha_open = heikin_ashi_closes[-2]  # Simplified

            self.ticker_data[ticker] = {
                'heikin_ashi_closes': heikin_ashi_closes,
                'rsi_25': None,
                'rsi_100': None,
                'last_candle_time': None,
                'req_id': i + 1,

                # Variables for live Heikin Ashi calculation
                'previous_ha_open': previous_ha_open,
                'previous_ha_close': previous_ha_close,
                'current_ha_open': None,
                'current_high': None,
                'current_low': None,
                'candle_start_price': None
            }
            self.req_id_to_ticker[i + 1] = ticker
            print(f"Loaded {len(heikin_ashi_closes)} historical prices for {ticker}")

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
            print(f"Requested market data for {ticker}")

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

            # Filter out data outside trading hours (16:30 - 22:55 Israel time)
            current_time_only = current_time.time()
            start_trading = datetime.time(16, 30, 0)
            end_trading = datetime.time(22, 55, 0)

            if not (start_trading <= current_time_only <= end_trading):
                return  # Ignore data outside trading hours

            # Check if a new 5-minute candle has started
            if self.is_new_candle(data, current_time):
                if data['last_candle_time'] is not None:
                    print(f"🕯️ NEW CANDLE! {ticker} at {current_time.strftime('%H:%M:%S')}")
                    # Complete the previous candle and add it to the deque
                    if (data['current_ha_open'] is not None and
                            data['current_high'] is not None and
                            data['current_low'] is not None):
                        # Calculate final HA_Close for the completed candle
                        final_ha_close = (data['current_ha_open'] + data['current_high'] +
                                          data['current_low'] + data['candle_start_price']) / 4
                        data['heikin_ashi_closes'].append(final_ha_close)

                        # Update previous values for next candle
                        data['previous_ha_open'] = data['current_ha_open']
                        data['previous_ha_close'] = final_ha_close
                else:
                    print(f"📊 Starting live tracking for {ticker} at {current_time.strftime('%H:%M:%S')}")

                # Initialize new candle
                if data['previous_ha_open'] is not None and data['previous_ha_close'] is not None:
                    data['current_ha_open'] = (data['previous_ha_open'] + data['previous_ha_close']) / 2
                else:
                    data['current_ha_open'] = price  # Fallback if no previous data

                data['current_high'] = price
                data['current_low'] = price
                data['candle_start_price'] = price
                data['last_candle_time'] = current_time

                print(f"🆕 {ticker} new candle - HA_Open: {data['current_ha_open']:.2f}")
            else:
                # Update current candle's high and low
                if data['current_high'] is not None:
                    data['current_high'] = max(data['current_high'], price)
                else:
                    data['current_high'] = price

                if data['current_low'] is not None:
                    data['current_low'] = min(data['current_low'], price)
                else:
                    data['current_low'] = price

            # Calculate live Heikin Ashi Close
            if (data['current_ha_open'] is not None and
                    data['current_high'] is not None and
                    data['current_low'] is not None):

                live_ha_close = (data['current_ha_open'] + data['current_high'] +
                                 data['current_low'] + price) / 4

                # Update the last element in deque with live HA close (not raw price)
                if len(data['heikin_ashi_closes']) > 0:
                    old_ha_close = data['heikin_ashi_closes'][-1]
                    data['heikin_ashi_closes'][-1] = live_ha_close

                    # Show live updates less frequently
                    if abs(live_ha_close - old_ha_close) > 0.01:  # Only if HA price changed significantly
                        print(f"💹 {ticker} Live HA: ${old_ha_close:.2f} → ${live_ha_close:.2f} (Raw: ${price:.2f})")
                else:
                    # First live price - add it as current candle
                    data['heikin_ashi_closes'].append(live_ha_close)

            # Calculate RSI
            prev_rsi_100 = data['rsi_100']
            prev_rsi_25 = data['rsi_25']

            data['rsi_100'] = self.calculate_rsi_corrected(data['heikin_ashi_closes'], 100)
            data['rsi_25'] = self.calculate_rsi_corrected(data['heikin_ashi_closes'], 25)

            # Show RSI updates less frequently but still track changes
            show_update = (
                    current_time.second % 30 == 0 or  # Every 30 seconds
                    (prev_rsi_100 and data['rsi_100'] and abs(
                        data['rsi_100'] - prev_rsi_100) > 0.5) or  # Significant RSI change
                    (prev_rsi_25 and data['rsi_25'] and abs(data['rsi_25'] - prev_rsi_25) > 0.5) or
                    current_time.minute % 5 == 0  # Every 5 minutes (new candle time)
            )

            if show_update:
                ha_price_str = f"${live_ha_close:.2f}" if 'live_ha_close' in locals() else "N/A"
                ha_open_str = f"{data['current_ha_open']:.2f}" if data['current_ha_open'] else "N/A"
                ha_high_str = f"{data['current_high']:.2f}" if data['current_high'] else "N/A"
                ha_low_str = f"{data['current_low']:.2f}" if data['current_low'] else "N/A"

                print(
                    f"\n⏰ {ticker} | Time: {current_time.strftime('%H:%M:%S')} | Raw: ${price:.2f} | HA: {ha_price_str}")
                print(f"📊 {ticker} | HA_Open: {ha_open_str} | High: {ha_high_str} | Low: {ha_low_str}")
                print(f"📈 {ticker} | RSI 100: {data['rsi_100']:.2f}" if data[
                    'rsi_100'] else f"📈 {ticker} | RSI 100: Not enough data")
                print(f"📈 {ticker} | RSI 25: {data['rsi_25']:.2f}" if data[
                    'rsi_25'] else f"📈 {ticker} | RSI 25: Not enough data")

                # Show RSI changes
                if prev_rsi_100 and data['rsi_100']:
                    change_100 = data['rsi_100'] - prev_rsi_100
                    if abs(change_100) > 0.1:
                        arrow_100 = "📈" if change_100 > 0 else "📉"
                        print(f"{arrow_100} {ticker} RSI 100 Change: {change_100:+.2f}")

                if prev_rsi_25 and data['rsi_25']:
                    change_25 = data['rsi_25'] - prev_rsi_25
                    if abs(change_25) > 0.1:
                        arrow_25 = "📈" if change_25 > 0 else "📉"
                        print(f"{arrow_25} {ticker} RSI 25 Change: {change_25:+.2f}")

                print(f"📊 {ticker} | Candles: {len(data['heikin_ashi_closes'])}")
                print("-" * 40)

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

    def calculate_rsi_corrected(self, heikin_ashi_closes, period):
        """
        Calculate RSI using the correct Wilder's smoothing method (EMA)
        This matches TradingView's calculation
        """
        if len(heikin_ashi_closes) < period + 1:
            return None

        # Calculate price changes
        price_changes = []
        for i in range(1, len(heikin_ashi_closes)):
            change = heikin_ashi_closes[i] - heikin_ashi_closes[i - 1]
            price_changes.append(change)

        # Separate gains and losses
        gains = [max(change, 0) for change in price_changes]
        losses = [max(-change, 0) for change in price_changes]

        if len(gains) < period:
            return None

        # Calculate initial averages (simple average for first period)
        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period

        # Use Wilder's smoothing (similar to EMA) for subsequent periods
        alpha = 1.0 / period

        for i in range(period, len(gains)):
            # Wilder's smoothing: new_avg = alpha * current + (1 - alpha) * old_avg
            avg_gain = alpha * gains[i] + (1 - alpha) * avg_gain
            avg_loss = alpha * losses[i] + (1 - alpha) * avg_loss

        # Handle division by zero
        if avg_loss == 0:
            return 100.0
        if avg_gain == 0:
            return 0.0

        # Calculate RSI
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

        return rsi

    def error(self, reqId, errorCode, errorString, *args):
        ticker = self.req_id_to_ticker.get(reqId, 'Unknown')
        print(f"Error for {ticker} (Request ID: {reqId}): {errorCode} - {errorString}")

    def connectionClosed(self):
        print("Connection closed")


# ========== MAIN ==========

if __name__ == '__main__':
    tickers = load_tickers()[:15]  # First 15 tickers
    print(f"Starting Multi-RSI for tickers: {tickers}")

    app = MultiRSIApp(tickers)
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
