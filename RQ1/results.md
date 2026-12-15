# RQ1 main-sample results

The table reports all 23 measures for the sample of 9,643 skill files. **Early** means October–December 2025, and **Late** means May–June 2026.

## How to read the table

- **Usable files** counts files eligible for each measure across all ten months. For file-level measures, the numbers in parentheses show how many early and late files contributed.
- **Difference [95% interval]** subtracts the early result from the late result. For measures shown as percentages, the difference is in percentage points. The interval is the middle 95% of differences from 500 rounds of drawing repositories with replacement and keeping their files together.
- **Difference with one file per repo** is the late value minus the early value after keeping one fixed file from each repository across all months. This checks how much the result depends on some repositories contributing several files.
- **Monthly trend** is Spearman's rho. It compares the order of the months with the rank of their values. A score near −1 means values generally fall, near +1 means they generally rise, and near 0 means little overall direction. The first score uses all months and the second leaves out partial July. A flat series has an undefined score.

For the three within-month measures at the bottom of the table, Early and Late are averages of the monthly scores, with each month given equal weight. These differences are descriptive.

| Measure | Usable files | Early → late | Difference [95% interval] | Interpretation | Difference with one file per repo | Monthly trend (all / without July) |
| --- | ---: | --- | --- | --- | ---: | --- |
| Nonempty description length | 8,858 | 220.000 → 248.000 (2,367/1,863) | 28.000 [11.000, 44.762] | Higher in the late group | 32.000 | 0.370 / 0.133 |
| Description availability | 9,643 | 89.557 → 93.150 (2,643/2,000) | 3.593 [1.108, 6.126] | Higher in the late group | 2.557 | 0.872 / 0.824 |
| Raw file length | 9,643 | 8057.000 → 6049.000 (2,643/2,000) | -2008.000 [-2703.050, -1292.625] | Lower in the late group | -1156.500 | -0.358 / -0.583 |
| Retained prose length | 9,643 | 290.000 → 386.000 (2,643/2,000) | 96.000 [59.000, 128.525] | Higher in the late group | 85.000 | 0.442 / 0.233 |
| Flesch–Kincaid grade | 8,288 | 9.696 → 8.011 (2,307/1,795) | -1.686 [-1.937, -1.436] | Lower in the late group | -1.467 | -0.830 / -0.933 |
| Requirement/prohibition vocabulary | 9,643 | 1.541 → 6.926 (2,643/2,000) | 5.385 [4.660, 6.436] | Higher in the late group | 5.049 | 0.915 / 0.883 |
| Heading count | 9,643 | 19.000 → 10.000 (2,643/2,000) | -9.000 [-10.000, -8.000] | Lower in the late group | -8.000 | -0.994 / -0.996 |
| Heading density | 9,643 | 22.368 → 17.475 (2,643/2,000) | -4.894 [-5.869, -3.948] | Lower in the late group | -5.357 | -0.806 / -0.733 |
| Maximum heading depth (0=absent) | 9,643 | 3.000 → 3.000 (2,643/2,000) | 0.000 [0.000, 0.000] | Interval includes zero | 0.000 | undefined / undefined |
| Bullet-item density | 9,643 | 39.236 → 28.875 (2,643/2,000) | -10.361 [-12.073, -8.636] | Lower in the late group | -10.588 | -0.952 / -0.933 |
| Numbered-item density | 9,643 | 7.843 → 7.350 (2,643/2,000) | -0.493 [-1.408, 0.354] | Interval includes zero | -1.196 | -0.552 / -0.383 |
| Parsed table presence | 9,643 | 28.680 → 41.500 (2,643/2,000) | 12.820 [8.770, 16.982] | Higher in the late group | 13.645 | 0.492 / 0.450 |
| Numbered/step-heading presence | 9,643 | 47.560 → 40.700 (2,643/2,000) | -6.860 [-11.334, -2.193] | Lower in the late group | -10.410 | -0.576 / -0.550 |
| Ordered-list presence | 9,643 | 71.888 → 66.750 (2,643/2,000) | -5.138 [-9.279, -1.086] | Lower in the late group | -8.673 | -0.503 / -0.667 |
| Literal-block count | 9,643 | 8.000 → 2.000 (2,643/2,000) | -6.000 [-7.000, -5.000] | Lower in the late group | -6.000 | -0.985 / -0.983 |
| Literal-block line share | 9,643 | 43.284 → 18.712 (2,643/2,000) | -24.571 [-28.276, -21.225] | Lower in the late group | -20.390 | -0.964 / -0.950 |
| Code/config-labeled line share | 9,643 | 23.394 → 2.778 (2,643/2,000) | -20.617 [-24.776, -17.098] | Lower in the late group | -17.844 | -0.952 / -0.983 |
| Example-heading presence | 9,643 | 37.760 → 12.500 (2,643/2,000) | -25.260 [-28.531, -21.685] | Lower in the late group | -27.988 | -1.000 / -1.000 |
| Opening metadata-block presence | 9,643 | 91.298 → 96.650 (2,643/2,000) | 5.352 [3.154, 7.412] | Higher in the late group | 4.927 | 0.927 / 0.900 |
| Dataset frontmatter-validity flag | 9,643 | 88.384 → 91.250 (2,643/2,000) | 2.866 [0.131, 5.253] | Higher in the late group | 1.436 | 0.661 / 0.533 |
| Literal heading-set similarity | 9,337 | 0.010 → 0.004 | -0.005 | Descriptive comparison | -0.005 | -0.952 / -0.933 |
| Provisional heading-role-set similarity | 8,529 | 0.294 → 0.232 | -0.062 | Descriptive comparison | -0.058 | -0.782 / -0.950 |
| Fixed structural-profile dispersion | 9,643 | 1.693 → 1.729 | 0.036 | Descriptive comparison | 0.072 | -0.006 / 0.217 |

## Readability checks

All scores in this section are Flesch–Kincaid grades. For the main score, we add missing sentence endings to the extracted prose. We checked how the results change when we keep the original punctuation or require longer prose.

- **Keep the original punctuation.** For the same eligible files, the median score went from 20.821 early to 9.820 late. The difference was -11.001 [-11.899, -10.262]. With one file per repository, the difference was -10.501.
- **Require at least 200 prose words.** The main check requires at least 100 words and three sentences. Here we raise the word minimum and compare both punctuation versions descriptively.
  - **With added punctuation.** The median went from 9.655 early to 8.092 late. The difference was -1.563, based on 1,735 early and 1,461 late files.
  - **With original punctuation.** The median went from 21.058 early to 9.823 late. The difference was -11.235, based on 1,735 early and 1,461 late files.

## Other checks and outputs

- **Partial July.** July is included in the monthly results. The early and late periods used in the table both end before July.
- **Copying check.** We looked for files that matched after standardizing spaces and line breaks, with and without opening metadata. These checks describe possible reuse of text. All selected files stayed in the analysis.
- **Detailed results.** The rerun saves monthly estimates in `outputs/monthly.csv`, similarity and pair counts in `outputs/convergence.csv`, trend scores in `outputs/temporal_descriptions.csv`, and the one-file-per-repository comparisons in `outputs/one_per_repository_*.csv`. The measure definitions and checks are in `analysis_plan.md`.
