from datetime import datetime, timedelta
from pytz import timezone
import os
import time
import threading
from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract


class MultiStockProcessor(EClient, EWrapper):
    def __init__(self, stocks_list=None):
        EClient.__init__(self, self)

        self.stocks_data = {}
        self.stocks_list = stocks_list if stocks_list else self.load_stock_list()
        self.data_dir = "data"
        os.makedirs(self.data_dir, exist_ok=True)

        for stock in self.stocks_list:
            stock_dir = os.path.join(self.data_dir, stock)
            os.makedirs(stock_dir, exist_ok=True)
            self.stocks_data[stock] = {
                'previous_candle_close': None,
                'current_candle_open': None,
                'heikin_ashi_closes': [],
                'heikin_ashi_highs': [],
                'heikin_ashi_lows': [],
                'heikin_ashi_opens': [],
                'heikin_ashi_timestamps': []
            }

        self.request_id_to_stock = {}
        self.all_requests_complete = threading.Event()
        self.pending_requests = set()

    def load_stock_list(self, filename="stockList.txt"):
        try:
            with open(filename, 'r') as f:
                return [line.strip() for line in f if line.strip()]
        except Exception as e:
            print(f"Error loading stock list: {str(e)}")
            return []

    def nextValidId(self, orderId: int):
        self.request_historical_data(orderId)

    def request_historical_data(self, first_order_id):
        duration = "10 D"

        for i, stock in enumerate(self.stocks_list):
            request_id = first_order_id + i
            self.request_id_to_stock[request_id] = stock
            self.pending_requests.add(request_id)

            contract = Contract()
            contract.symbol = stock
            contract.secType = "STK"
            contract.exchange = "SMART"
            contract.currency = "USD"

            self.reqHistoricalData(
                request_id,
                contract,
                "",
                duration,
                "5 mins",
                "TRADES",
                0,
                1,
                False,
                []
            )
            time.sleep(0.3)

    def historicalData(self, reqId, bar):
        stock = self.request_id_to_stock.get(reqId)
        if stock:
            self.process_historical_data(stock, bar)

    def historicalDataEnd(self, reqId, start, end):
        stock = self.request_id_to_stock.get(reqId)
        if stock:
            print(f"Finished collecting data for {stock}")
            self.save_stock_data(stock)
            if reqId in self.pending_requests:
                self.pending_requests.remove(reqId)
                if not self.pending_requests:
                    self.all_requests_complete.set()

    def process_historical_data(self, stock, bar):
        try:
            current_time_utc = datetime.now(timezone('UTC'))
            current_time_local = current_time_utc.astimezone(timezone('Asia/Jerusalem'))

            start_time_utc = datetime.strptime(bar.date, '%Y%m%d %H:%M:%S')
            start_time_local = start_time_utc.astimezone(timezone('Asia/Jerusalem'))

            end_time_local = start_time_local + timedelta(minutes=5)
            start_trading_hours = datetime.strptime("16:30:00", "%H:%M:%S").time()
            end_trading_hours = datetime.strptime("22:55:00", "%H:%M:%S").time()

            if start_trading_hours <= start_time_local.time() <= end_trading_hours and end_time_local <= current_time_local:
                stock_data = self.stocks_data[stock]

                if stock_data['current_candle_open'] is None:
                    stock_data['current_candle_open'] = bar.open
                    stock_data['previous_candle_close'] = bar.close

                ha_open = (stock_data['current_candle_open'] + stock_data['previous_candle_close']) / 2
                ha_close = (bar.open + bar.high + bar.low + bar.close) / 4
                ha_low = min(bar.low, ha_open, ha_close)
                ha_high = max(bar.high, ha_open, ha_close)

                stock_data['heikin_ashi_timestamps'].append(start_time_local.strftime('%Y-%m-%d %H:%M:%S'))
                stock_data['heikin_ashi_closes'].append(round(ha_close, 4))
                stock_data['heikin_ashi_highs'].append(round(ha_high, 4))
                stock_data['heikin_ashi_lows'].append(round(ha_low, 4))
                stock_data['heikin_ashi_opens'].append(round(ha_open, 4))

                stock_data['current_candle_open'] = ha_open
                stock_data['previous_candle_close'] = ha_close

        except Exception as e:
            print(f"Error processing bar for {stock}: {str(e)}")

    def save_stock_data(self, stock):
        stock_data = self.stocks_data[stock]
        stock_dir = os.path.join(self.data_dir, stock)

        with open(os.path.join(stock_dir, "heikin_ashi_closes.csv"), "w") as f:
            for i in range(len(stock_data['heikin_ashi_closes'])):
                f.write(f"{stock_data['heikin_ashi_timestamps'][i]},{stock_data['heikin_ashi_closes'][i]}\n")
            f.write("0\n")

        with open(os.path.join(stock_dir, "heikin_ashi_high.csv"), "w") as f:
            for i in range(len(stock_data['heikin_ashi_highs'])):
                f.write(f"{stock_data['heikin_ashi_timestamps'][i]},{stock_data['heikin_ashi_highs'][i]}\n")
            f.write("0\n")

        with open(os.path.join(stock_dir, "heikin_ashi_lows.csv"), "w") as f:
            for i in range(len(stock_data['heikin_ashi_lows'])):
                f.write(f"{stock_data['heikin_ashi_timestamps'][i]},{stock_data['heikin_ashi_lows'][i]}\n")
            f.write("0\n")

        with open(os.path.join(stock_dir, "heikin_ashi_opens.csv"), "w") as f:
            for i in range(len(stock_data['heikin_ashi_opens'])):
                f.write(f"{stock_data['heikin_ashi_timestamps'][i]},{stock_data['heikin_ashi_opens'][i]}\n")
            f.write("0\n")

    def error(self, reqId, errorCode, errorString, *args):
        stock = self.request_id_to_stock.get(reqId, 'Unknown')
        print(f"Error for {stock} (Request ID: {reqId}): {errorCode} - {errorString}")
        if reqId in self.pending_requests:
            self.pending_requests.remove(reqId)
            if not self.pending_requests:
                self.all_requests_complete.set()

    def connectionClosed(self):
        print("Connection closed")


def main():
    processor = MultiStockProcessor()
    processor.connect("127.0.0.1", 7497, 0)
    api_thread = threading.Thread(target=processor.run, daemon=True)
    api_thread.start()

    processor.all_requests_complete.wait(timeout=300)
    processor.disconnect()
    time.sleep(1)


if __name__ == "__main__":
    main()
