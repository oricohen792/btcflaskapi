"""
BTC Data Collector and Flask API
Maintains last hour of 1-minute candle data from Binance and provides Flask API.
Shows last hour XX:00 price, current price, current time, and last hour std.
"""

import requests
import websocket
import json
import threading
import time
import os
from datetime import datetime, timedelta
from collections import deque
import numpy as np
import logging
from flask import Flask, jsonify

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class BTCDataCollector:
    """Collects and maintains BTC price data from Binance."""
    
    def __init__(self):
        self.last_60_minutes = deque(maxlen=60)  # Store last 60 minutes of prices
        self.current_price = None
        self.current_hour_top_price = None  # Price at XX:00 of current hour
        self.current_hour_top_price_time = None  # Timestamp when XX:00 price occurred
        self.last_update_time = None
        self.ws = None
        self.ws_thread = None
        self.polling_thread = None
        self.use_polling = False  # Flag to use REST API polling instead of WebSocket
        self.ws_failures = 0  # Count WebSocket failures
        self.running = False
        self.lock = threading.Lock()
        
    def get_initial_data(self):
        """Load initial historical 1-minute candle data from Binance API."""
        logger.info("Loading initial historical data from Binance...")
        
        try:
            # Get last 60 minutes of 1-minute klines
            url = "https://api.binance.com/api/v3/klines"
            params = {
                'symbol': 'BTCUSDT',
                'interval': '1m',
                'limit': 60
            }
            
            response = requests.get(url, params=params, timeout=5)
            response.raise_for_status()
            data = response.json()
            
            # Parse data first, then lock only to update
            parsed_data = []
            for kline in data:
                timestamp_ms = kline[0]
                close_price = float(kline[4])  # Close price of the candle
                timestamp = datetime.fromtimestamp(timestamp_ms / 1000)
                parsed_data.append({
                    'timestamp': timestamp,
                    'price': close_price
                })
            
            # Now lock and update quickly
            with self.lock:
                # Clear existing data
                self.last_60_minutes.clear()
                
                # Add parsed data
                for candle in parsed_data:
                    self.last_60_minutes.append(candle)
                
                if self.last_60_minutes:
                    # Set current price to last candle's close price
                    self.current_price = self.last_60_minutes[-1]['price']
                    self.last_update_time = self.last_60_minutes[-1]['timestamp']
                    
                    # Find price at the top of the current hour (XX:00)
                    current_time = datetime.now()
                    hour_start = current_time.replace(minute=0, second=0, microsecond=0)
                    
                    # Find the price at XX:00 (hour boundary)
                    for candle in self.last_60_minutes:
                        if candle['timestamp'] >= hour_start and candle['timestamp'].minute == 0:
                            self.current_hour_top_price = candle['price']
                            self.current_hour_top_price_time = candle['timestamp']
                            break
                    
                    # If not found, check previous hour
                    if self.current_hour_top_price is None:
                        last_hour_start = hour_start - timedelta(hours=1)
                        for candle in self.last_60_minutes:
                            if candle['timestamp'] >= last_hour_start and \
                               candle['timestamp'].minute == 0:
                                self.current_hour_top_price = candle['price']
                                self.current_hour_top_price_time = candle['timestamp']
                                break
                    
                    # If still not found, use the earliest price we have as fallback
                    if self.current_hour_top_price is None and self.last_60_minutes:
                        self.current_hour_top_price = self.last_60_minutes[0]['price']
                        self.current_hour_top_price_time = self.last_60_minutes[0]['timestamp']
            
            logger.info(f"Loaded {len(self.last_60_minutes)} minutes of historical data")
            logger.info(f"Current price: {self.current_price}")
            logger.info(f"Current hour top price (XX:00): {self.current_hour_top_price}")
            
        except Exception as e:
            logger.error(f"Error loading initial data: {e}")
            raise
    
    def on_message(self, ws, message):
        """Handle WebSocket messages."""
        try:
            data = json.loads(message)
            
            # Binance WebSocket stream format for kline
            if 'k' in data:
                kline = data['k']
                if kline['x']:  # x=True means candle is closed
                    timestamp_ms = kline['t']
                    close_price = float(kline['c'])
                    timestamp = datetime.fromtimestamp(timestamp_ms / 1000)
                    
                    with self.lock:
                        # Check if this is a new minute or update existing
                        # Since we get closed candles, we add them
                        self.last_60_minutes.append({
                            'timestamp': timestamp,
                            'price': close_price
                        })
                        self.current_price = close_price
                        self.last_update_time = timestamp
                        
                        # Update current hour top price if this candle is at XX:00
                        if timestamp.minute == 0:
                            self.current_hour_top_price = close_price
                            self.current_hour_top_price_time = timestamp
                    
                    logger.debug(f"Updated: {timestamp} - Price: {close_price}")
                    
        except Exception as e:
            logger.error(f"Error processing WebSocket message: {e}")
    
    def on_error(self, ws, error):
        """Handle WebSocket errors."""
        logger.error(f"WebSocket error: {error}")
        self.ws_failures += 1
        
        # After 3 failures, switch to polling mode
        if self.ws_failures >= 3 and not self.use_polling:
            logger.warning("Multiple WebSocket failures detected. Switching to REST API polling mode.")
            self.use_polling = True
            self.ws.close()
            self.start_polling()
    
    def on_close(self, ws, close_status_code, close_msg):
        """Handle WebSocket close."""
        logger.warning("WebSocket connection closed")
        if self.running and not self.use_polling:
            # Attempt to reconnect only if not using polling
            logger.info("Attempting to reconnect in 5 seconds...")
            time.sleep(5)
            if not self.use_polling:
                self.start_stream()
    
    def on_open(self, ws):
        """Handle WebSocket open."""
        logger.info("WebSocket connection opened")
    
    def start_stream(self):
        """Start WebSocket stream for 1-minute candles."""
        if not self.running:
            return
        
        try:
            # Binance WebSocket stream URL
            ws_url = "wss://stream.binance.com:9443/ws/btcusdt@kline_1m"
            
            self.ws = websocket.WebSocketApp(
                ws_url,
                on_message=self.on_message,
                on_error=self.on_error,
                on_close=self.on_close,
                on_open=self.on_open
            )
            
            # Run forever (will reconnect on close if running=True)
            self.ws.run_forever()
            
        except Exception as e:
            logger.error(f"Error starting WebSocket stream: {e}")
            self.ws_failures += 1
            if self.ws_failures >= 3 and not self.use_polling:
                logger.warning("Multiple WebSocket failures. Switching to REST API polling.")
                self.use_polling = True
                self.start_polling()
            elif self.running and not self.use_polling:
                logger.info("Attempting to reconnect in 5 seconds...")
                time.sleep(5)
                if not self.use_polling:
                    self.start_stream()
    
    def update_from_rest_api(self):
        """Update data from REST API (polling fallback)."""
        try:
            # Get the latest candle
            url = "https://api.binance.com/api/v3/klines"
            params = {
                'symbol': 'BTCUSDT',
                'interval': '1m',
                'limit': 2  # Get last 2 candles to check for new minute
            }
            
            response = requests.get(url, params=params, timeout=5)
            response.raise_for_status()
            data = response.json()
            
            with self.lock:
                for kline in data:
                    timestamp_ms = kline[0]
                    close_price = float(kline[4])
                    timestamp = datetime.fromtimestamp(timestamp_ms / 1000)
                    
                    # Only add if it's a new candle (not already in our data)
                    is_new = True
                    for existing in self.last_60_minutes:
                        if existing['timestamp'] == timestamp:
                            is_new = False
                            break
                    
                    if is_new:
                        self.last_60_minutes.append({
                            'timestamp': timestamp,
                            'price': close_price
                        })
                        self.current_price = close_price
                        self.last_update_time = timestamp
                        
                        # Update current hour top price if this candle is at XX:00
                        if timestamp.minute == 0:
                            self.current_hour_top_price = close_price
                            self.current_hour_top_price_time = timestamp
                        
                        logger.debug(f"Updated via REST API: {timestamp} - Price: {close_price}")
        
        except Exception as e:
            logger.error(f"Error updating from REST API: {e}")
    
    def polling_loop(self):
        """Poll REST API every minute."""
        logger.info("Starting REST API polling mode (fallback)")
        while self.running:
            try:
                self.update_from_rest_api()
                time.sleep(60)  # Poll every minute
            except Exception as e:
                logger.error(f"Error in polling loop: {e}")
                time.sleep(60)
    
    def start_polling(self):
        """Start REST API polling thread."""
        if self.polling_thread and self.polling_thread.is_alive():
            return
        
        self.polling_thread = threading.Thread(target=self.polling_loop, daemon=True)
        self.polling_thread.start()
        logger.info("REST API polling started")
    
    def start(self):
        """Start the data collector."""
        logger.info("Starting BTC Data Collector...")
        self.running = True
        
        # Load initial data in a separate thread to avoid blocking
        def load_init_data():
            try:
                self.get_initial_data()
            except Exception as e:
                logger.error(f"Error loading initial data: {e}", exc_info=True)
        
        init_thread = threading.Thread(target=load_init_data, daemon=True)
        init_thread.start()
        
        # Wait a moment for initial data to load
        time.sleep(2)
        
        # Check if we should use polling mode (environment variable or after failures)
        if os.environ.get('USE_REST_POLLING', '').lower() == 'true':
            self.use_polling = True
            logger.info("REST API polling mode enabled via environment variable")
        
        if self.use_polling:
            # Start REST API polling
            self.start_polling()
        else:
            # Start WebSocket stream in a separate thread
            self.ws_thread = threading.Thread(target=self.start_stream, daemon=True)
            self.ws_thread.start()
        
        logger.info("BTC Data Collector started")
    
    def stop(self):
        """Stop the data collector."""
        logger.info("Stopping BTC Data Collector...")
        self.running = False
        if self.ws:
            self.ws.close()
        logger.info("BTC Data Collector stopped")
    
    def get_last_hour_std(self):
        """Calculate standard deviation of prices from last hour."""
        with self.lock:
            if len(self.last_60_minutes) < 2:
                return None
            
            prices = [candle['price'] for candle in self.last_60_minutes]
            return float(np.std(prices, ddof=0))
    
    def get_data(self):
        """Get current data snapshot."""
        # Copy values quickly while holding lock, then release and process
        try:
            # Try to acquire lock (non-blocking first attempt)
            if not self.lock.acquire(blocking=False):
                # If lock is busy, return cached values immediately without waiting
                return {
                    'last_hour_top_price': self.current_hour_top_price,
                    'last_hour_top_price_time': self.current_hour_top_price_time,
                    'current_price': self.current_price,
                    'current_time': datetime.now(),
                    'last_hour_std': None,
                    'last_hour_std_bips': None
                }
            
            # We have the lock, copy data quickly
            current_price_copy = self.current_price
            last_update_time_copy = self.last_update_time
            current_hour_top_price_copy = self.current_hour_top_price
            current_hour_top_price_time_copy = self.current_hour_top_price_time
            candles_copy = list(self.last_60_minutes)  # Copy the deque
            
            # Release lock immediately
            self.lock.release()
            
            # Now process without lock (work on copies)
            current_time = datetime.now()
            hour_start = current_time.replace(minute=0, second=0, microsecond=0)
            
            hour_top_price = current_hour_top_price_copy
            hour_top_price_time = current_hour_top_price_time_copy
            
            # If we don't have a stored value, try to find it in our data
            if hour_top_price is None and candles_copy:
                # Check current hour first
                for candle in candles_copy:
                    if candle['timestamp'] >= hour_start and candle['timestamp'].minute == 0:
                        hour_top_price = candle['price']
                        hour_top_price_time = candle['timestamp']
                        break
                
                # If not found, check previous hour
                if hour_top_price is None:
                    last_hour_start = hour_start - timedelta(hours=1)
                    for candle in candles_copy:
                        if candle['timestamp'] >= last_hour_start and candle['timestamp'].minute == 0:
                            hour_top_price = candle['price']
                            hour_top_price_time = candle['timestamp']
                            break
            
            # Calculate std from copied data and normalize by average price
            last_hour_std = None
            last_hour_std_bips = None
            if len(candles_copy) >= 2:
                prices = [candle['price'] for candle in candles_copy]
                std_value = float(np.std(prices, ddof=0))
                avg_price = float(np.mean(prices))
                
                if avg_price > 0:
                    # Normalize std by average price (gives coefficient of variation)
                    normalized_std = std_value / avg_price
                    # Convert to basis points (1 bps = 0.01% = 0.0001)
                    last_hour_std_bips = normalized_std * 10000
                
                last_hour_std = std_value
            
            return {
                'last_hour_top_price': hour_top_price,
                'last_hour_top_price_time': hour_top_price_time,
                'current_price': current_price_copy,
                'current_time': last_update_time_copy if last_update_time_copy else current_time,
                'last_hour_std': last_hour_std,
                'last_hour_std_bips': last_hour_std_bips
            }
            
        except Exception as e:
            # If anything goes wrong, release lock if we have it and return defaults
            try:
                self.lock.release()
            except:
                pass
            logger.error(f"Error in get_data: {e}")
            return {
                'last_hour_top_price': None,
                'last_hour_top_price_time': None,
                'current_price': None,
                'current_time': datetime.now(),
                'last_hour_std': None,
                'last_hour_std_bips': None
            }


# Initialize Flask app and data collector
app = Flask(__name__)
collector = BTCDataCollector()


@app.route('/api/btc/status', methods=['GET'])
def get_btc_status():
    """Get BTC status: last hour XX:00 price, current price, current time, last hour std."""
    try:
        data = collector.get_data()
        
        # Format response
        response = {
            'last_hour_xx00_price': data['last_hour_top_price'],
            'last_hour_xx00_price_time': data['last_hour_top_price_time'].isoformat() if data['last_hour_top_price_time'] else None,
            'current_price': data['current_price'],
            'current_time': data['current_time'].isoformat() if data['current_time'] else None,
            'last_hour_std': data['last_hour_std'],
            'last_hour_std_bips': round(data['last_hour_std_bips'], 2) if data['last_hour_std_bips'] is not None else None
        }
        
        logger.debug(f"API request - Price: {response['current_price']}, Std: {response['last_hour_std']}")
        
        return jsonify(response), 200
        
    except Exception as e:
        logger.error(f"Error getting BTC status: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    return jsonify({'status': 'healthy'}), 200


# Start data collector when module loads (for Heroku/gunicorn)
collector.start()

if __name__ == '__main__':
    # Start Flask app
    port = int(os.environ.get('PORT', 5000))
    logger.info(f"Starting Flask API on port {port}")
    logger.info(f"API endpoint: http://0.0.0.0:{port}/api/btc/status")
    
    try:
        app.run(host='0.0.0.0', port=port, debug=False, use_reloader=False)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        collector.stop()

