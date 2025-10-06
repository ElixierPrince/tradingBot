from ibapi.wrapper import EWrapper
from ibapi.client import EClient
from ibapi.contract import Contract
from ibapi.utils import iswrapper
from collections import deque
from get_ticker import get_last_ticker
import datetime
import time
import csv


class TestApp(EWrapper, EClient):
    def __init__(self):
        EClient.__init__(self, self)
        self.heikin_ashi_closes = deque(maxlen=700)
        self.rsi_100 = None
        self.rsi_25 = None
        self.nextOrderId = None
        self.last_candle_time = None

        # Variables for live Heikin Ashi calculation
        self.previous_ha_open = None
        self.previous_ha_close = None
        self.current_ha_open = None
        self.current_high = None
        self.current_low = None
        self.candle_start_price = None

        # Load historical data
        with open("../TradingBot/heikin_ashi_closes.csv", "r") as csv_file:
            read = csv.reader(csv_file)
            historical_prices = []
            for row in read:
                try:
                    if row[0] != '0':  # Skip the trailing '0'
                        historical_prices.append(float(row[0]))
                except (ValueError, IndexError):
                    continue

        self.heikin_ashi_closes.extend(historical_prices)
        print(f"Loaded {len(self.heikin_ashi_closes)} historical prices")

        # Initialize previous HA values from last historical data
        if len(self.heikin_ashi_closes) >= 2:
            self.previous_ha_close = self.heikin_ashi_closes[-1]
            # We need to calculate previous HA_Open from historical data
            # For simplification, we'll use the last close as previous open
            # In a more complete implementation, you'd load HA_Opens from file
            self.previous_ha_open = self.heikin_ashi_closes[-2]

    def error(self, reqId, errorCode, errorString):
        print("Error: ", reqId, " ", errorCode, " ", errorString)

    def nextValidId(self, orderId: int):
        super().nextValidId(orderId)
        self.nextOrderId = orderId
        self.start()

    def start(self):
        self.tick_data_operations_req()
        print("Executing requests ...")

    def tick_data_operations_req(self):
        contract = Contract()
        ticker = get_last_ticker()
        contract.symbol = ticker
        contract.secType = "STK"
        contract.exchange = "SMART"
        contract.currency = "USD"

        # Request Last Price only
        self.reqMktData(1, contract, "", False, False, [])

    @iswrapper
    def tickPrice(self, reqId, tickType, price, attrib):
        if tickType == 4 and reqId == 1:  # Last price
            self.handle_price_update(price, "LAST")

    def handle_price_update(self, price, source):
        current_time = datetime.datetime.now()

        # Check if a new 5-minute candle has started
        if self.is_new_candle(current_time):
            if self.last_candle_time is not None:
                print(f"🕯️ NEW CANDLE! Started at {current_time.strftime('%H:%M:%S')} (Source: {source})")
                # Complete the previous candle and add it to the deque
                if self.current_ha_open is not None and self.current_high is not None and self.current_low is not None:
                    # Calculate final HA_Close for the completed candle
                    final_ha_close = (
                                                 self.current_ha_open + self.current_high + self.current_low + self.candle_start_price) / 4
                    self.heikin_ashi_closes.append(final_ha_close)

                    # Update previous values for next candle
                    self.previous_ha_open = self.current_ha_open
                    self.previous_ha_close = final_ha_close
            else:
                print(f"📊 Starting live tracking at {current_time.strftime('%H:%M:%S')} (Source: {source})")

            # Initialize new candle
            if self.previous_ha_open is not None and self.previous_ha_close is not None:
                self.current_ha_open = (self.previous_ha_open + self.previous_ha_close) / 2
            else:
                self.current_ha_open = price  # Fallback if no previous data

            self.current_high = price
            self.current_low = price
            self.candle_start_price = price
            self.last_candle_time = current_time

            print(f"🆕 New candle initialized - HA_Open: {self.current_ha_open:.2f}")
        else:
            # Update current candle's high and low
            if self.current_high is not None:
                self.current_high = max(self.current_high, price)
            else:
                self.current_high = price

            if self.current_low is not None:
                self.current_low = min(self.current_low, price)
            else:
                self.current_low = price

        # Calculate live Heikin Ashi Close
        if self.current_ha_open is not None and self.current_high is not None and self.current_low is not None:
            live_ha_close = (self.current_ha_open + self.current_high + self.current_low + price) / 4

            # Update the last element in deque with live HA close (not raw price)
            if len(self.heikin_ashi_closes) > 0:
                old_ha_close = self.heikin_ashi_closes[-1]
                self.heikin_ashi_closes[-1] = live_ha_close

                # Show live updates less frequently
                if abs(live_ha_close - old_ha_close) > 0.01:  # Only if HA price changed significantly
                    print(
                        f"💹 Live HA update ({source}): ${old_ha_close:.2f} → ${live_ha_close:.2f} (Raw: ${price:.2f})")
            else:
                # First live price - add it as current candle
                self.heikin_ashi_closes.append(live_ha_close)

        # Calculate RSI
        prev_rsi_100 = self.rsi_100
        prev_rsi_25 = self.rsi_25

        self.rsi_100 = self.calculate_rsi_corrected(100)
        self.rsi_25 = self.calculate_rsi_corrected(25)

        # Show RSI updates less frequently but still track changes
        show_update = (
                current_time.second % 30 == 0 or  # Every 30 seconds
                (prev_rsi_100 and abs(self.rsi_100 - prev_rsi_100) > 0.5) or  # Significant RSI change
                (prev_rsi_25 and abs(self.rsi_25 - prev_rsi_25) > 0.5) or
                current_time.minute % 5 == 0  # Every 5 minutes (new candle time)
        )

        if show_update:
            ha_price_str = f"${live_ha_close:.2f}" if 'live_ha_close' in locals() else "N/A"
            ha_open_str = f"{self.current_ha_open:.2f}" if self.current_ha_open else "N/A"
            ha_high_str = f"{self.current_high:.2f}" if self.current_high else "N/A"
            ha_low_str = f"{self.current_low:.2f}" if self.current_low else "N/A"

            print(
                f"\n⏰ Time: {current_time.strftime('%H:%M:%S')} | Raw Price: ${price:.2f} | HA Price: {ha_price_str} ({source})")
            print(f"📊 HA_Open: {ha_open_str} | High: {ha_high_str} | Low: {ha_low_str}")
            print(f"📈 RSI 100: {self.rsi_100:.2f}" if self.rsi_100 else "📈 RSI 100: Not enough data")
            print(f"📈 RSI 25: {self.rsi_25:.2f}" if self.rsi_25 else "📈 RSI 25: Not enough data")

            if prev_rsi_100 and self.rsi_100:
                change_100 = self.rsi_100 - prev_rsi_100
                if abs(change_100) > 0.1:
                    arrow_100 = "📈" if change_100 > 0 else "📉"
                    print(f"{arrow_100} RSI 100 Change: {change_100:+.2f}")

            if prev_rsi_25 and self.rsi_25:
                change_25 = self.rsi_25 - prev_rsi_25
                if abs(change_25) > 0.1:
                    arrow_25 = "📈" if change_25 > 0 else "📉"
                    print(f"{arrow_25} RSI 25 Change: {change_25:+.2f}")

            print(f"📊 Candles in queue: {len(self.heikin_ashi_closes)}")
            print("-" * 60)

        # Reduce sleep for more responsive updates
        time.sleep(1)

    def is_new_candle(self, current_time):
        """Check if we're at the start of a new 5-minute candle"""
        if self.last_candle_time is None:
            return True

        # More robust candle detection
        current_5min_interval = current_time.replace(second=0, microsecond=0)
        current_5min_interval = current_5min_interval.replace(
            minute=(current_time.minute // 5) * 5
        )

        last_5min_interval = self.last_candle_time.replace(second=0, microsecond=0)
        last_5min_interval = last_5min_interval.replace(
            minute=(self.last_candle_time.minute // 5) * 5
        )

        # Check if we've moved to a new 5-minute interval
        return current_5min_interval > last_5min_interval

    def calculate_rsi_corrected(self, period):
        """
        Calculate RSI using the correct Wilder's smoothing method (EMA)
        This matches TradingView's calculation
        """
        if len(self.heikin_ashi_closes) < period + 1:
            return None

        # Calculate price changes
        price_changes = []
        for i in range(1, len(self.heikin_ashi_closes)):
            change = self.heikin_ashi_closes[i] - self.heikin_ashi_closes[i - 1]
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

    def calculate_rsi_alternative(self, period):
        """
        Alternative RSI calculation method (closer to pandas_ta)
        """
        if len(self.heikin_ashi_closes) < period + 1:
            return None

        closes = list(self.heikin_ashi_closes)

        # Calculate deltas
        deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]

        # Separate gains and losses
        gains = [d if d > 0 else 0 for d in deltas]
        losses = [-d if d < 0 else 0 for d in deltas]

        if len(gains) < period:
            return None

        # Calculate using exponential moving average
        def ema(data, period):
            if len(data) < period:
                return None

            # Start with simple moving average
            sma = sum(data[:period]) / period
            multiplier = 2 / (period + 1)

            ema_value = sma
            for i in range(period, len(data)):
                ema_value = (data[i] * multiplier) + (ema_value * (1 - multiplier))

            return ema_value

        avg_gain = ema(gains, period)
        avg_loss = ema(losses, period)

        if avg_loss == 0:
            return 100.0
        if avg_gain == 0:
            return 0.0

        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

        return rsi


app = TestApp()
app.connect("127.0.0.1", 7497, 123)
app.run()
