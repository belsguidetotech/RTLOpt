---
name: Data Analysis Pipeline
description: Perform exploratory data analysis, on CSV datasets
version: 1.0.0
author: Data Science Team
tags: [data-analysis, pandas, visualization]
requires: [python-3.9+, pandas, matplotlib]
---

# Data Analysis Skill

This skill provides capabilities for exploring and analyzing tabular data in CSV format.

## Capabilities

- Load and validate CSV files
- Generate summary statistics
- Create visualizations
- Identify data quality issues
- Export analysis reports

## Usage

When working with CSV data analysis tasks, load this skill and use the following patterns:

1. Load data: `load_csv(path, options)`
2. Explore: `get_summary(df)`, `get_correlations(df)`
3. Visualize: `create_histogram(df, column)`, `create_scatter(df, x, y)`
4. Report: `generate_report(df, output_path)`

## Examples

See the `examples/` directory for complete analysis workflows.

## Limitations

- Optimized for datasets under 1GB
- Supports CSV with standard delimiters
- Requires pandas-compatible column types

/data-analysis-skill/
|-- SKILLS.md 
|-- instructions/
|  |-- loading-data.md
|  |-- exploration.md
|  |-- visualization.md
|-- examples/
|  |-- sales-analysis/
|  |  |-- data.csv
|  |  |-- analysis.py
|  |-- customer-churn/
|  |  |-- dataset.csv
|  |  |-- investigation.py
|-- scripts/
|  |-- validate_csv.py
|  |-- generate_report.py
|-- resources/
|  |-- pandas-cheatsheet.md
|  |-- visualization-guide.md