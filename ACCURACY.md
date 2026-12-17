# Clear-sky profile accuracy

[Deutsch](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ACCURACY_de.md) · [Back to the README](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/README.md)

## Wattmorgen 1.1.0 (V11) and 1.2.0 (V12)

Both versions trained from scratch on the same recorded PV and weather data. The V11 run used the published Docker Hub image. V12 used the Wattmorgen 1.2.0 source. The test covered **1,237 quarter-hours across 48 days**, with four days per calendar month and the same timestamps for every layout. The single- and two-string layouts use subsets of the same installation. [Published 1.1.0 image](https://hub.docker.com/r/debaschdi/wattmorgen/tags?name=amd64-1.1.0)

Each cell shows curve agreement for **V11 → V12**.

| Installation | 6 months | 12 months | 24 months | Full history |
| --- | ---: | ---: | ---: | ---: |
| Full installation (five strings) | — | 90.62% → 91.42% | 90.39% → 90.22% | 90.35% → 89.45% |
| Barn roof | 83.36% → 86.21% | 83.51% → 87.83% | 83.43% → 86.59% | — |
| Garage | 86.87% → 88.05% | 87.07% → 90.22% | 85.88% → 89.68% | — |
| Garage and street-facing roof | 88.81% → 89.90% | 88.91% → 90.38% | 88.59% → 89.38% | — |
| Pool- and terrace-facing roofs | 86.57% → 88.80% | 87.47% → 91.12% | 86.79% → 90.22% | — |
| Street- and terrace-facing roofs | 89.06% → 89.88% | 89.59% → 90.49% | 89.60% → 89.77% | — |

All training runs end on 2026-12-09. The 6-, 12- and 24-month runs start on 2026-06-10, 2025-12-10 and 2024-12-10 respectively. The full history starts on 2023-07-01. The 6-month profile is also evaluated in months outside its training period.

### Individual roofs with the full installation in training

| Roof | V11 | V12 |
| --- | ---: | ---: |
| Street-facing roof | 89.24% | 87.77% |
| Terrace-facing roof | 88.09% | 90.19% |
| Pool-facing roof | 87.34% | 89.25% |
| Garage | 89.56% | 88.80% |
| Barn roof | 87.99% | 87.15% |

### Full installation by month, using the full history

| Month | Quarter-hours | V11 | V12 |
| --- | ---: | ---: | ---: |
| January | 79 | 89.43% | 85.85% |
| February | 77 | 91.29% | 86.73% |
| March | 102 | 85.43% | 86.06% |
| April | 138 | 88.68% | 92.49% |
| May | 155 | 91.11% | 87.74% |
| June | 139 | 93.15% | 89.25% |
| July | 143 | 93.48% | 89.03% |
| August | 123 | 93.55% | 89.44% |
| September | 74 | 88.53% | 91.23% |
| October | 78 | 88.74% | 94.64% |
| November | 54 | 89.71% | 96.15% |
| December | 75 | 83.24% | 83.57% |

## Test method

Both versions received automatic training inputs from PV measurements, ERA5 and satellite irradiance. The complete test dates were removed from the PV and weather inputs for both versions. Scored intervals had complete inverter measurements, stable direct sunlight in the satellite data and negligible snow cover in ERA5. The sample includes intervals when one or more roofs were shaded. Training can use measurements from the remaining days on either side of a test day, as the test evaluates a recurring annual profile.

For each interval, we took the absolute difference between the calculated clear-sky power and the inverter reading. For layouts with more than one string, we first added the simultaneous power across the included strings. We divided the sum of absolute differences by the sum of measured power and subtracted it from 100%. Identical curves score 100%. This score gives higher-output intervals more weight. String-level results also show discrepancies that can cancel when powers are added across roofs.

Each version uses the clear-sky conditions it ships with. Temperature, wind and local clouds on a test day can differ from these conditions. The results describe one installation and the chosen sample. The 15-minute grid is suitable for comparing curve shapes and yield profiles. Investigating the timing of an individual shade transition requires minute-level curves.

<details>
<summary>Test dates</summary>

2025-12-15, 2025-12-16, 2025-12-17, 2025-12-26, 2026-01-15, 2026-01-16, 2026-01-20, 2026-01-24, 2026-02-18, 2026-02-25, 2026-02-26, 2026-02-27, 2026-03-04, 2026-03-10, 2026-03-18, 2026-03-27, 2026-04-02, 2026-04-11, 2026-04-15, 2026-04-26, 2026-05-02, 2026-05-09, 2026-05-22, 2026-05-26, 2026-06-05, 2026-06-13, 2026-06-18, 2026-06-26, 2026-07-04, 2026-07-11, 2026-07-18, 2026-07-25, 2026-08-04, 2026-08-11, 2026-08-16, 2026-08-23, 2026-09-04, 2026-09-11, 2026-09-15, 2026-09-26, 2026-10-05, 2026-10-06, 2026-10-15, 2026-10-27, 2026-11-05, 2026-11-13, 2026-11-21, 2026-11-24

</details>

## Report a sunny day

Under **Shade corrections → Report a sunny day**, you can confirm a day with stable sunshine, snow-free modules and normal operation. Wattmorgen gives eligible readings more weight when it learns shade. When reports overlap at the same calendar minute, the newer eligible reading has priority. [Reporting and weighting](https://github.com/DeBaschdi/docker.wattmorgen/blob/main/ADMIN.md#reporting-a-clear-day)
