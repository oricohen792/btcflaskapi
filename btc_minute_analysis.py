import pandas as pd
import numpy as np
from datetime import timedelta

# Configuration
INPUT_FILE = 'btc_1s_binance.csv'
OUTPUT_FILE = 'btc_minute_analysis.csv'
# x will go from 1 to 60

print("Loading data from btc_1s_binance.csv...")
print("Note: This is a large file, loading may take a moment...")

# Load data efficiently - read in chunks or use dtype optimization
df = pd.read_csv(INPUT_FILE, parse_dates=['timestamp'])

print(f"Loaded {len(df):,} rows")
print(f"Date range: {df['timestamp'].min()} to {df['timestamp'].max()}")

# Sort by timestamp to ensure proper ordering
df = df.sort_values('timestamp').reset_index(drop=True)

# Aggregate 1-second bars into 1-minute bars
# Group by minute and take the first open price of each minute
df['minute'] = df['timestamp'].dt.floor('min')
df_minute = df.groupby('minute').agg({
    'open': 'first'  # Use first open price of the minute
}).reset_index()
df_minute = df_minute.rename(columns={'minute': 'timestamp'})
df_minute = df_minute.sort_values('timestamp').reset_index(drop=True)

print(f"Aggregated to {len(df_minute):,} minutes")

# Prepare output list
results = []

print("Processing minute-by-minute...")

# Process each minute
for i in range(len(df_minute)):
    if (i + 1) % 1000 == 0:
        print(f"Processed {i + 1:,} minutes...")
    
    current_timestamp = df_minute.iloc[i]['timestamp']
    current_price = df_minute.iloc[i]['open']
    
    # 1. Calculate previous hour std / avg_price and convert to basis points
    if i < 60:
        # Not enough history
        prev_hour_std_bips = np.nan
    else:
        # Get previous 60 minutes of data
        prev_hour_prices = df_minute.iloc[i-60:i]['open'].values
        prev_hour_avg = np.mean(prev_hour_prices)
        prev_hour_std_val = np.std(prev_hour_prices, ddof=0)
        if prev_hour_avg > 0:
            # Normalize std by average price and convert to basis points (1 bps = 0.01% = 0.0001)
            normalized_std = prev_hour_std_val / prev_hour_avg
            prev_hour_std_bips = normalized_std * 10000
        else:
            prev_hour_std_bips = np.nan
    
    # 2. Look ahead 60 minutes and iterate through x values from 1 to 60
    # Forward window includes current minute (0) + next 60 minutes (1-60) = 61 total
    if i + 60 >= len(df_minute):
        # Not enough future data - create 60 rows with NaN values
        for x_val in range(1, 61):
            results.append({
                'timestamp': current_timestamp,
                'prev_hour_std_bips': prev_hour_std_bips,
                'x': x_val,
                'change_1': np.nan,
                'change_2': np.nan
            })
    else:
        # Get current minute + next 60 minutes of data (61 samples total)
        forward_window_prices = df_minute.iloc[i:i+61]['open'].values
        price_at_0 = forward_window_prices[0]
        price_at_60 = forward_window_prices[-1]  # Last price in 60-minute window
        
        # Iterate through x values from 1 to 60
        for x_val in range(1, 61):
            if x_val < len(forward_window_prices):
                price_at_x = forward_window_prices[x_val]
                
                # Calculate change 1: from 0 to x
                if price_at_0 > 0:
                    change_1 = ((price_at_x - price_at_0) / price_at_0) * 100
                else:
                    change_1 = np.nan
                
                # Calculate change 2: from x to end (minute 60)
                if price_at_x > 0:
                    change_2 = ((price_at_60 - price_at_x) / price_at_x) * 100
                else:
                    change_2 = np.nan
            else:
                change_1 = np.nan
                change_2 = np.nan
            
            # Store results for this x value
            results.append({
                'timestamp': current_timestamp,
                'prev_hour_std_bips': prev_hour_std_bips,
                'x': x_val,
                'change_1': change_1,
                'change_2': change_2
            })

# Create output DataFrame
output_df = pd.DataFrame(results)

# Save to CSV
print(f"\nSaving results to {OUTPUT_FILE}...")
output_df.to_csv(OUTPUT_FILE, index=False)

print(f"Complete! Processed {len(df_minute):,} minutes")
print(f"Generated {len(results):,} rows ({len(df_minute):,} minutes × 60 x values)")
print(f"Output saved to {OUTPUT_FILE}")
print(f"\nFirst few rows:")
print(output_df.head(15))
print(f"\nSummary statistics:")
print(output_df.describe())

