from datetime import datetime, timedelta
from pytz import timezone
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract
from get_ticker import get_first_ticker


class HistoricalDataApp(EClient, EWrapper):
    def __init__(self):
        EClient.__init__(self, self)

        # Storage for output (rounded values for CSV/display)
        self.heikin_ashi_closes = []
        self.heikin_ashi_heights = []
        self.heikin_ashi_lows = []
        self.heikin_ashi_opens = []

        # Critical: Keep unrounded floats for calculations to avoid accumulating errors
        self.prev_ha_open = None  # Previous HA open (float, unrounded)
        self.prev_ha_close = None  # Previous HA close (float, unrounded)

        # Track trading days for debugging
        self.last_trading_day = None
        self.is_very_first_candle = True

        # Store all bars first, then process oldest→newest
        self.all_bars = []

    def nextValidId(self, orderId: int):
        ticker = get_first_ticker()
        contract = Contract()
        contract.symbol = ticker
        contract.secType = "STK"
        contract.exchange = "SMART"
        contract.currency = "USD"
        self.reqHistoricalData(orderId, contract, "", "9 D", "5 mins", "TRADES", 0, 1, False, [])

    def historicalData(self, reqId, bar):
        # Store all bars first - don't process yet
        self.all_bars.append(bar)

    def historicalDataEnd(self, reqId, start, end):
        """Process all bars in correct order: oldest → newest"""
        print(f"📊 Received {len(self.all_bars)} total bars")
        print("🔄 Processing bars in chronological order (oldest → newest)...")

        # Process bars in chronological order (IB should already return oldest→newest, but let's be sure)
        for bar in self.all_bars:
            self.process_historical_data(bar)

        print("✅ Finished processing all historical data")

    def process_historical_data(self, bar):
        # Get the current time in Israel Time (IST)
        current_time_utc = datetime.now(timezone('UTC'))
        current_time_local = current_time_utc.astimezone(timezone('Asia/Jerusalem'))

        # Get the start time of the current candle in Israel Time (IST)
        start_time_utc = datetime.strptime(bar.date, '%Y%m%d %H:%M:%S')
        start_time_local = start_time_utc.astimezone(timezone('Asia/Jerusalem'))

        # Calculate the end time of the candle by adding the duration (5 minutes)
        candle_duration = timedelta(minutes=5)
        end_time_local = start_time_local + candle_duration

        # Define the start and end times for regular trading hours in Israel Time (IST)
        start_trading_hours = datetime.strptime("16:30:00", "%H:%M:%S").time()
        end_trading_hours = datetime.strptime("22:55:00", "%H:%M:%S").time()

        # Check if the candle's end time is before the current time and within trading hours
        if start_trading_hours <= start_time_local.time() <= end_trading_hours and end_time_local <= current_time_local:

            # Track trading day changes for debugging
            current_trading_day = start_time_local.date()
            is_new_trading_day = (self.last_trading_day is not None and
                                  current_trading_day != self.last_trading_day)

            # Calculate Heikin Ashi values
            if self.is_very_first_candle:
                # Very first candle ever - initialize with raw OHLC
                print(f"🔧 First candle ever: {bar.date}")
                print("   Using raw OHLC for initialization")

                ha_open = float(bar.open)  # Use raw open for very first candle
                ha_close = (bar.open + bar.high + bar.low + bar.close) / 4.0

                self.is_very_first_candle = False

            else:
                # All subsequent candles: use ONLY previous HA values for HA_Open
                # NEVER mix raw opens into HA open formula
                ha_open = (self.prev_ha_open + self.prev_ha_close) / 2.0
                ha_close = (bar.open + bar.high + bar.low + bar.close) / 4.0

                if is_new_trading_day:
                    print(f"🆕 New trading day: {current_trading_day}")
                    print(f"   Using prev HA values: open={self.prev_ha_open:.4f}, close={self.prev_ha_close:.4f}")
                    print(f"   Calculated HA_Open: {ha_open:.4f}")

            # Calculate HA high and low
            ha_high = max(bar.high, ha_open, ha_close)
            ha_low = min(bar.low, ha_open, ha_close)

            # Display current candle
            print(f"Time: {bar.date}")
            print(f"Opening price: {round(ha_open, 2)}")
            print(f"Closing price: {round(ha_close, 2)}")
            print(f"High price: {round(ha_high, 2)}")
            print(f"Low price: {round(ha_low, 2)}")
            print("")

            # Store rounded values for output/CSV
            self.heikin_ashi_opens.append(ha_open)
            self.heikin_ashi_closes.append(ha_close)
            self.heikin_ashi_heights.append(ha_high)
            self.heikin_ashi_lows.append(ha_low)

            # Writing to CSV files for each type of data
            with open("heikin_ashi_closes.csv", "w") as csv_file:
                csv_file.write("\n".join(map(str, self.heikin_ashi_closes)))
                csv_file.write("\n0")
            with open("heikin_ashi_high.csv", "w") as csv_file:
                csv_file.write("\n".join(map(str, self.heikin_ashi_heights)))
                csv_file.write("\n0")
            with open("heikin_ashi_lows.csv", "w") as csv_file:
                csv_file.write("\n".join(map(str, self.heikin_ashi_lows)))
                csv_file.write("\n0")
            with open("heikin_ashi_opens.csv", "w") as csv_file:
                csv_file.write("\n".join(map(str, self.heikin_ashi_opens)))
                csv_file.write("\n0")

            # CRITICAL: Store unrounded floats for next iteration to avoid accumulating errors
            self.prev_ha_open = ha_open
            self.prev_ha_close = ha_close

            # Update last trading day
            self.last_trading_day = current_trading_day

    def error(self, reqId, errorCode, errorString):
        print(f"Error {errorCode}: {errorString}")

    def connectionClosed(self):
        print("Connection closed")


app = HistoricalDataApp()
app.connect("127.0.0.1", 7497, 0)
app.run()