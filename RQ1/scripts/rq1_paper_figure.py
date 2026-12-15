"""Regenerate the RQ1 monthly trends figure from the analysis results."""

import csv
import os
from pathlib import Path

# The script is in scripts/, so parents[1] is the submission folder
ROOT = Path(__file__).resolve().parents[1]
# Keep Matplotlib's cache in the project when no cache path is set
os.environ.setdefault('MPLCONFIGDIR', str(ROOT / 'cache/.mplconfig'))

import matplotlib

# Set the PNG rendering backend before importing pyplot
matplotlib.use('Agg')
import matplotlib.pyplot as plt

RESULTS = ROOT / 'outputs'
# Each panel specifies a CSV metric name, a title, and a y-axis label
PANELS = (('raw_chars', 'A  File length', 'Characters'),
          ('heading_count', 'B  Heading count', 'Headings'),
          ('fenced_share_pct', 'C  Literal-block share', '% of body lines'))


def main():
    """Read the ten monthly estimates and save the paper-width figure."""
    panel_metrics = {metric for metric, _, _ in PANELS}
    # Store each estimate by (metric, month) for easy lookup when plotting
    rows = {}
    with (RESULTS / 'monthly.csv').open(encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream):
            metric = row['metric']
            if metric in panel_metrics:
                month = row['month']
                rows[(metric, month)] = float(row['estimate'])

    # YYYY-MM sorts chronologically. Each panel needs one value per month
    months = sorted({month for _, month in rows})
    assert len(months) == 10 and len(rows) == len(PANELS) * len(months)

    plt.rcParams.update({'font.size': 8, 'font.family': 'DejaVu Sans', 'axes.spines.top': False,
                         'axes.spines.right': False, 'axes.edgecolor': '#727981'})
    # Fit all three panels and their labels across the paper width
    fig, axes = plt.subplots(1, 3, figsize=(6.5, 2.1), layout='constrained')
    for ax, (metric, title, unit) in zip(axes, PANELS):
        ax.set_title(title, loc='left', fontsize=9, fontweight='bold')
        ax.plot(range(len(months)), [rows[metric, month] for month in months],
                color='#134f73', marker='o', markersize=3, linewidth=1.6)
        # Label selected months to keep the x-axis readable
        ax.set_xticks([0, 2, 4, 6, 8, 9], ['Oct', 'Dec', 'Feb', 'Apr', 'Jun', 'Jul'])
        ax.set_ylabel(unit)
        ax.set_ylim(bottom=0)
        ax.grid(axis='y', color='#dce2e8', linewidth=0.65)
        ax.set_axisbelow(True)
        ax.tick_params(axis='both', length=2.5, pad=2, labelsize=7)
    fig.savefig(RESULTS / 'rq1_monthly_trends.png', dpi=360, facecolor='white')
    plt.close(fig)


if __name__ == '__main__':
    main()
