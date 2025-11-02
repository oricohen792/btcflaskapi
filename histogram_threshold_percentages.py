import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

# Load the cleaned data
print("Loading btc_minute_analysis.csv...")
df = pd.read_csv('btc_minute_analysis.csv', parse_dates=['timestamp'])

print(f"Loaded {len(df):,} rows")
print(f"Date range: {df['timestamp'].min()} to {df['timestamp'].max()}")

# Remove rows where change_2 or prev_hour_std_bips is NaN
df = df[df['change_2'].notna()]
df = df[df['prev_hour_std_bips'].notna()]
print(f"Rows with valid change_2 and prev_hour_std_bips: {len(df):,}")

# Create 10 bins for prev_hour_std_bips with equal sample counts (quantiles)
df['std_bin'] = pd.qcut(df['prev_hour_std_bips'], q=10, labels=False, duplicates='drop')
std_bin_edges = pd.qcut(df['prev_hour_std_bips'], q=10, duplicates='drop').cat.categories

# Create a mapping of bin index to bin start and end values (already in bips)
bin_ranges = {}
for i, interval in enumerate(std_bin_edges):
    bin_ranges[i] = {
        'std_start': interval.left,
        'std_end': interval.right
    }

print("\nStandard deviation bins (prev_hour_std_bips) - equal sample counts:")
for i, edge in enumerate(std_bin_edges):
    bin_data = df[df['std_bin'] == i]
    print(f"  Bin {i}: {edge.left:.2f} to {edge.right:.2f} bips (count: {len(bin_data):,})")

# Define thresholds
positive_thresholds = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.5, 2.0, 2.5, 3.0]
negative_thresholds = [-0.1, -0.2, -0.3, -0.4, -0.5, -0.6, -0.7, -0.8, -0.9, -1.0, -1.5, -2.0, -2.5, -3.0]

# Group by std_bin and x
print("\nCalculating percentages for thresholds...")
grouped_base = df.groupby(['std_bin', 'x']).agg({
    'change_2': 'count'
}).reset_index()
grouped_base.columns = ['std_bin', 'x', 'total_count']

# Calculate percentages for each threshold
results = []

for idx, row in grouped_base.iterrows():
    std_bin = row['std_bin']
    x_val = row['x']
    total_count = row['total_count']
    
    # Get the subset of data for this std_bin and x
    subset = df[(df['std_bin'] == std_bin) & (df['x'] == x_val)]['change_2'].values
    
    # Get bin range for this std_bin (already in bips)
    bin_range = bin_ranges.get(std_bin, {'std_start': None, 'std_end': None})
    
    result_row = {
        'std_bin': std_bin,
        'std_start_bips': bin_range['std_start'],
        'std_end_bips': bin_range['std_end'],
        'x': x_val,
        'total_count': total_count
    }
    
    # Calculate percentage greater than each positive threshold
    for threshold in positive_thresholds:
        count_above = np.sum(subset > threshold)
        percentage = (count_above / total_count) * 100 if total_count > 0 else 0
        result_row[f'pct_above_{threshold}'] = percentage
    
    # Calculate percentage less than each negative threshold
    for threshold in negative_thresholds:
        count_below = np.sum(subset < threshold)
        percentage = (count_below / total_count) * 100 if total_count > 0 else 0
        result_row[f'pct_below_{threshold}'] = percentage
    
    results.append(result_row)

# Create DataFrame
results_df = pd.DataFrame(results)

# Save to CSV
output_file = 'histogram_threshold_percentages.csv'
results_df.to_csv(output_file, index=False)
print(f"\nDetailed statistics saved to {output_file}")

# Display summary table
print("\n" + "="*150)
print("PERCENTAGE OF TIMES change_2 IS ABOVE/BELOW THRESHOLDS BY std_bin (in BIPS) AND x")
print("="*150)

# Create a formatted table showing key thresholds
print(f"\n{'std_bin':<8} {'x':<4} {'count':<8} ", end='')
for t in [0.1, 0.5, 1.0, 2.0, 3.0]:
    print(f"{'above '+str(t)+'%':<12} ", end='')
for t in [-0.1, -0.5, -1.0, -2.0, -3.0]:
    print(f"{'below '+str(t)+'%':<12} ", end='')
print()

print("-"*150)

for idx, row in results_df.iterrows():
    std_bin = int(row['std_bin'])
    x_val = int(row['x'])
    count = int(row['total_count'])
    
    print(f"{std_bin:<8} {x_val:<4} {count:<8} ", end='')
    
    for t in [0.1, 0.5, 1.0, 2.0, 3.0]:
        col = f'pct_above_{t}'
        val = row[col]
        print(f"{val:<12.2f} ", end='')
    
    for t in [-0.1, -0.5, -1.0, -2.0, -3.0]:
        col = f'pct_below_{t}'
        val = row[col]
        print(f"{val:<12.2f} ", end='')
    
    print()

# Create visualizations
print("\nCreating histogram visualizations...")

# Heatmap for percentage above 1% threshold
fig, axes = plt.subplots(2, 3, figsize=(20, 12))

# 1. Percentage above 0.5%
pivot_05 = results_df.pivot(index='x', columns='std_bin', values='pct_above_0.5')
im1 = axes[0, 0].imshow(pivot_05.values, aspect='auto', cmap='YlOrRd', interpolation='nearest')
axes[0, 0].set_xlabel('std_bin (prev_hour_std_bips)')
axes[0, 0].set_ylabel('x (minutes ahead)')
axes[0, 0].set_title('Percentage above 0.5%')
axes[0, 0].set_yticks(range(0, 60, 5))
axes[0, 0].set_yticklabels(range(1, 61, 5))
axes[0, 0].set_xticks(range(10))
axes[0, 0].set_xticklabels(range(10))
plt.colorbar(im1, ax=axes[0, 0], label='%')

# 2. Percentage above 1%
pivot_1 = results_df.pivot(index='x', columns='std_bin', values='pct_above_1.0')
im2 = axes[0, 1].imshow(pivot_1.values, aspect='auto', cmap='YlOrRd', interpolation='nearest')
axes[0, 1].set_xlabel('std_bin (prev_hour_std_bips)')
axes[0, 1].set_ylabel('x (minutes ahead)')
axes[0, 1].set_title('Percentage above 1%')
axes[0, 1].set_yticks(range(0, 60, 5))
axes[0, 1].set_yticklabels(range(1, 61, 5))
axes[0, 1].set_xticks(range(10))
axes[0, 1].set_xticklabels(range(10))
plt.colorbar(im2, ax=axes[0, 1], label='%')

# 3. Percentage above 2%
pivot_2 = results_df.pivot(index='x', columns='std_bin', values='pct_above_2.0')
im3 = axes[0, 2].imshow(pivot_2.values, aspect='auto', cmap='YlOrRd', interpolation='nearest')
axes[0, 2].set_xlabel('std_bin (prev_hour_std_bips)')
axes[0, 2].set_ylabel('x (minutes ahead)')
axes[0, 2].set_title('Percentage above 2%')
axes[0, 2].set_yticks(range(0, 60, 5))
axes[0, 2].set_yticklabels(range(1, 61, 5))
axes[0, 2].set_xticks(range(10))
axes[0, 2].set_xticklabels(range(10))
plt.colorbar(im3, ax=axes[0, 2], label='%')

# 4. Percentage below -0.5%
pivot_m05 = results_df.pivot(index='x', columns='std_bin', values='pct_below_-0.5')
im4 = axes[1, 0].imshow(pivot_m05.values, aspect='auto', cmap='Blues', interpolation='nearest')
axes[1, 0].set_xlabel('std_bin (prev_hour_std_bips)')
axes[1, 0].set_ylabel('x (minutes ahead)')
axes[1, 0].set_title('Percentage below -0.5%')
axes[1, 0].set_yticks(range(0, 60, 5))
axes[1, 0].set_yticklabels(range(1, 61, 5))
axes[1, 0].set_xticks(range(10))
axes[1, 0].set_xticklabels(range(10))
plt.colorbar(im4, ax=axes[1, 0], label='%')

# 5. Percentage below -1%
pivot_m1 = results_df.pivot(index='x', columns='std_bin', values='pct_below_-1.0')
im5 = axes[1, 1].imshow(pivot_m1.values, aspect='auto', cmap='Blues', interpolation='nearest')
axes[1, 1].set_xlabel('std_bin (prev_hour_std_bips)')
axes[1, 1].set_ylabel('x (minutes ahead)')
axes[1, 1].set_title('Percentage below -1%')
axes[1, 1].set_yticks(range(0, 60, 5))
axes[1, 1].set_yticklabels(range(1, 61, 5))
axes[1, 1].set_xticks(range(10))
axes[1, 1].set_xticklabels(range(10))
plt.colorbar(im5, ax=axes[1, 1], label='%')

# 6. Percentage below -2%
pivot_m2 = results_df.pivot(index='x', columns='std_bin', values='pct_below_-2.0')
im6 = axes[1, 2].imshow(pivot_m2.values, aspect='auto', cmap='Blues', interpolation='nearest')
axes[1, 2].set_xlabel('std_bin (prev_hour_std_bips)')
axes[1, 2].set_ylabel('x (minutes ahead)')
axes[1, 2].set_title('Percentage below -2%')
axes[1, 2].set_yticks(range(0, 60, 5))
axes[1, 2].set_yticklabels(range(1, 61, 5))
axes[1, 2].set_xticks(range(10))
axes[1, 2].set_xticklabels(range(10))
plt.colorbar(im6, ax=axes[1, 2], label='%')

plt.tight_layout()
plt.savefig('histogram_threshold_percentages.png', dpi=300, bbox_inches='tight')
print("Histogram saved to histogram_threshold_percentages.png")

print("\nComplete!")

