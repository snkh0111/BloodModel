# Supplier Evaluation Example (Synthetic Data)

> **Data notice:** All figures in `data.csv` are **synthetic illustrative values** created solely to demonstrate `mcdm`. They do not represent real companies or procurement records.

## Problem Background

A procurement team wants to shortlist 6 candidate suppliers using 5 operational and commercial criteria. The example compares three weighting schemes on the same normalized matrix without re-normalizing:

1. Equal weights (`[0.20, 0.20, 0.20, 0.20, 0.20]`)
2. Procurement preference weights (`[0.30, 0.20, 0.20, 0.20, 0.10]`, emphasizing unit price)
3. Automatic Shannon entropy weights (computed from sample dispersion)

## Criteria and Directions

| Column | Meaning | Unit | Direction |
|---|---|---|---|
| `unit_price` | Quoted unit price | USD/unit | Cost (`-`, lower is better) |
| `lead_time_days` | Average delivery lead time | days | Cost (`-`, lower is better) |
| `on_time_rate_pct` | On-time delivery rate | % | Benefit (`+`, higher is better) |
| `quality_score` | Incoming inspection score | 0–100 index | Benefit (`+`, higher is better) |
| `after_sales_score` | Post-delivery service score | 0–100 index | Benefit (`+`, higher is better) |

## Files

- `data.csv`: synthetic input table (6 suppliers × 5 criteria)
- `package.blood`, `supplier.blood`, `supplier_tests.blood`: Blood package and unit tests
- `verify.py`: independent 50-digit Python `Decimal` reference and CLI checker

## Run and Verify

```sh
blood run supplier.main
blood run supplier.main -- examples/supplier/data.csv
python3 examples/supplier/verify.py --check-blood
```

## Results and Interpretation

- **Entropy per criterion:** `[0.836663, 0.867862, 0.869510, 0.852858, 0.853785]`
- **Entropy weights:** `[0.227071, 0.183698, 0.181407, 0.204556, 0.203268]`
- **Equal weights:** `ApexCore` (0.696616, #1), `Vanguard` (0.645700, #2), `CrestTech` (0.609863, #3), `NorthStar` (0.490442, #4), `HarborLine` (0.441522, #5), `Meridian` (0.333333, #6)
- **Entropy weights:** `ApexCore` (0.661834, #1), `Vanguard` (0.612065, #2), `CrestTech` (0.595022, #3), `NorthStar` (0.489746, #4), `HarborLine` (0.459332, #5), `Meridian` (0.369744, #6)
- **Procurement preference weights:** `ApexCore` (0.593024, #1), **`CrestTech` (0.556878, #2)**, **`NorthStar` (0.534313, #3)**, **`Vanguard` (0.521196, #4)**, `HarborLine` (0.500638, #5), `Meridian` (0.454163, #6)

When decision-makers prioritize unit price (0.30) and reduce the weight on after-sales service (0.10), the higher-priced `Vanguard` drops from #2 to #4 while `CrestTech` and `NorthStar` move ahead. This illustrates that entropy weights capture **sample dispersion**, not organizational preference.
