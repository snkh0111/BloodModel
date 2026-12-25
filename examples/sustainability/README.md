# Urban Sustainability Evaluation Example (Synthetic Data)

> **Data notice:** All figures in `data.csv` are **synthetic illustrative values** created solely to demonstrate `mcdm`. They do not represent real cities or official statistics.

## Problem Background

Six hypothetical cities are evaluated across 6 indicators covering economic output, air quality, clean energy, water efficiency, urban green space, and public transit access. The example compares equal weights against Shannon entropy weights.

## Criteria and Directions

| Column | Meaning | Unit | Direction |
|---|---|---|---|
| `gdp_per_capita_kusd` | GDP per capita | thousand USD/person | Benefit (`+`, higher is better) |
| `pm25_ug_m3` | Annual mean PM2.5 | µg/m³ | Cost (`-`, lower is better) |
| `renewable_share_pct` | Renewable electricity share | % | Benefit (`+`, higher is better) |
| `water_use_m3_per_capita` | Municipal water use per capita | m³/person/year | Cost (`-`, lower is better) |
| `green_space_pct` | Urban green-space coverage | % | Benefit (`+`, higher is better) |
| `transit_access_pct` | Population near rapid transit | % | Benefit (`+`, higher is better) |

## Files

- `data.csv`: synthetic input table (6 cities × 6 criteria)
- `package.blood`, `sustainability.blood`, `sustainability_tests.blood`: Blood package and unit tests
- `verify.py`: independent 50-digit Python `Decimal` reference and CLI checker

## Run and Verify

```sh
blood run sustainability.main
blood run sustainability.main -- examples/sustainability/data.csv
python3 examples/sustainability/verify.py --check-blood
```

## Results and Interpretation

- **Entropy per criterion:** `[0.847426, 0.861880, 0.801583, 0.852991, 0.816731, 0.827629]`
- **Entropy weights:** `[0.153842, 0.139268, 0.200065, 0.148231, 0.184792, 0.173803]`
- **Equal weights:** `Greenfield` (0.778037, #1), `Harbortown` (0.754666, #2), `Highridge` (0.576189, #3), `Northport` (0.533683, #4), `Sunvale` (0.331834, #5), `Riverbend` (0.201194, #6)
- **Entropy weights:** `Greenfield` (0.792913, #1), `Harbortown` (0.748152, #2), `Highridge` (0.586849, #3), `Northport` (0.519069, #4), `Sunvale` (0.312306, #5), `Riverbend` (0.181910, #6)

Under entropy weighting, `renewable_share_pct` (0.200065) and `green_space_pct` (0.184792) receive the largest weights because they exhibit the widest relative dispersion across the six cities (lowest entropies: 0.801583 and 0.816731). As a result, `Greenfield` widens its lead over `Harbortown` from `0.023371` to `0.044761`. Rankings remain unchanged here, though adding or removing a city changes both min-max bounds and entropy weights.
