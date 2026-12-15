# RQ1 - Skill writing and structure

We compare 9,643 English-dominant GitSkills files from 6,325 repositories, grouped by the month of their last recorded commit. This package includes the exact sample used for the paper and recreates all 23 measures, including 20 file-level measures and three measures of within-month similarity or spread.

## Reproduce the paper results

Install Python 3.14 and open a terminal in this RQ1 folder, where `requirements-rq1.txt` is located. The rerun was verified on Windows with Python 3.14.3.

**Windows PowerShell**

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-rq1.txt
```

**macOS or Linux (bash or zsh)**

```sh
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-rq1.txt
```

If PowerShell blocks activation, run `.\.venv\Scripts\python.exe -m pip install -r requirements-rq1.txt`. For the remaining commands, use `.\.venv\Scripts\python.exe` in place of `python` and `.\.venv\Scripts\hf.exe` in place of `hf`.

Run these two commands in order.

```sh
python scripts/rq1_main_analysis.py
python scripts/rq1_paper_figure.py
```

The first command verifies the bundled sample, calculates the measures, and runs 500 rounds of resampling repositories with replacement. It independently checks 252 monthly and early-to-late summaries using DuckDB. The second command uses the saved monthly results to generate the paper's figure.

The Flesch–Kincaid grade estimates a U.S. school reading level. A score of 8 means roughly an eighth-grade reading level. The formula gives higher scores to prose with longer sentences or more syllables per word. Textstat uses the bundled pronunciation dictionary in `.nltk_data/corpora/cmudict/` to help count the syllables that go into the formula.

| Paper item | Generated file under `outputs/` |
| --- | --- |
| RQ1 Table 1, early–late file characteristics | `effects.csv` |
| RQ1 Table 2, within-month similarity and spread | `convergence_effects.csv` |
| RQ1 Figure 1, monthly medians | `rq1_monthly_trends.png`, from `monthly.csv` |
| Results and definitions for all 23 measures | `complete_results.md` and `metric_dictionary.csv` |
| Validation | `validation.json`, `independent_aggregation_checks.json` |

In both paper tables, **Early** means October–December 2025 and **Late** means May–June 2026. Figure 1 includes all ten months from October 2025 through July 2026. July is partial.

### Reproduce Table 1 - File characteristics

Open `outputs/effects.csv` and find these three rows using the `metric` column.

| Row in the paper | `metric` in the CSV | Round each number to |
| --- | --- | --- |
| Median file length | `raw_chars` | A whole number |
| Median heading count | `heading_count` | A whole number |
| Median literal-block share | `fenced_share_pct` | One decimal place |

For each row, fill in the paper's columns in this order.

1. **Early** comes from `early`.
2. **Late** comes from `late`.
3. **Late − early [95% interval]** comes from `late_minus_early`, followed by the lower bound `ci_low` and upper bound `ci_high` in brackets.

For example, the file-length row has **8,057** under Early, **6,049** under Late, and **−2,008 [−2,703, −1,293]** in the last column. For literal-block share, Early and Late are percentages and the difference and interval are in percentage points (`pp`).

### Reproduce Table 2 - Within-month similarity and spread

Open `outputs/convergence_effects.csv` and find these three rows using the `metric` column.

| Row in the paper | `metric` in the CSV | Round each number to |
| --- | --- | --- |
| Mean heading-set overlap | `literal_heading_similarity` | Five decimal places |
| Mean keyword role overlap | `section_family_similarity` | Three decimal places |
| Mean structural spread | `structural_dispersion` | Three decimal places |

1. **Early** comes from `early_equal_month_mean`.
2. **Late** comes from `late_equal_month_mean`.
3. **Late − early** comes from `late_minus_early`.

For example, the heading-set overlap row gives **0.00977** for Early, **0.00436** for Late, and **−0.00541** for Late − early. For both tables, use the saved difference from the CSV and round it separately.

For the results discussed in the paper's text, use `outputs/monthly.csv` for month-by-month estimates and `outputs/effects.csv` for early-to-late comparisons. Find each measure's name and definition in `outputs/metric_dictionary.csv`. The examples used to inspect heading and section-role matches are in `outputs/source_review.json`.

The [full result summary](results.md) is also available without running the code. The [analysis plan](analysis_plan.md) defines the measures, comparison windows, and validation. The analysis puts intermediate files in `cache/` and can resume from compatible measurements after an interruption.

## Data and sample provenance

`sample/skills.parquet` contains the full text and metadata for each selected file. The manifest at `sample/selection_manifest.csv` records each file's repository, path, content hash, last-update month, English-screening result, and selection rank. The [selection summary](sample/selection_summary.json) records the GitSkills revision, monthly counts, and SHA-256 checksums for `skills.parquet`, `selection_manifest.csv`, and `flagged_english_cases.csv`. The analysis verifies all three checksums. Copy the whole `sample/` folder and keep the submission's `.gitattributes` so Git preserves the checksummed files' exact contents.

### Obtain the original GitSkills snapshot (optional rebuild)

The paper rerun above starts from the bundled sample. These steps are for tracing or rebuilding that sample from the original data.

1. Install the Hugging Face CLI in your virtual environment. Use the exact GitSkills revision recorded in the selection summary. [GitSkills dataset](https://huggingface.co/datasets/mvaccargiu/gitskills) - [Hugging Face CLI guide](https://huggingface.co/docs/huggingface_hub/guides/cli#hf-download)

   ```sh
   python -m pip install huggingface_hub
   hf download mvaccargiu/gitskills data/mining_runs/part-00000.parquet --repo-type dataset --revision ebab17454a7c236f8f26b183567f1a126f42e3f8 --local-dir downloads
   ```

   That small collection-log file checks access to the chosen revision before the multi-gigabyte download.

2. To reproduce the original download, fetch the artifact data, repository metadata, and collection log. Rerun the same command to resume an interrupted download.

   ```sh
   hf download mvaccargiu/gitskills --repo-type dataset --revision ebab17454a7c236f8f26b183567f1a126f42e3f8 --include "data/*/*.parquet" --exclude "data/artifact_siblings/*" --local-dir downloads
   ```

   The full command downloads about 6.47 GB. It saves 31 Parquet files in `downloads/data/artifacts/` with **3,797,117** records, one in `downloads/data/repos/` with 282,200 rows, and one in `downloads/data/mining_runs/` with 7 rows. The rebuild scripts read just the artifact files. To download only those files, replace the `--include` and `--exclude` options with `--include "data/artifacts/*.parquet"`. Git ignores `downloads/`, `cache/`, and `outputs/`.

3. Run the English screen, then rebuild the sample. The screen saves progress in `cache/english_screen/language_cache.sqlite`. Rerun the screening command after an interruption to resume. If you already downloaded the artifact files to a different folder, append `--artifacts "path/to/artifacts"` to both commands and substitute the path to the folder containing the 31 Parquet files.

   ```sh
   python scripts/rq1_full_english_screen.py
   python scripts/rq1_select_full_sample.py
   ```

   The screen takes the 268,296 canonical `SKILL.md` records marked as the dataset's representative for a distinct text, with fetched history and a first recorded commit on or after October 1, 2025. It extracts prose and uses fixed-seed `langdetect`. Eligible prose has at least 20 words and 100 characters, a top English prediction of at least 0.90, and at most 2% non-Latin letters. The detector sees at most the first 20,000 prose characters. The expected screen total is **219,288** passing records.

   Selection requires nonempty text, valid timestamps with the first commit no later than the last, and a GitSkills content-check code of `1` or `2`. Code `1` means the downloaded text matched the recorded Git content hash. Code `2` means GitSkills recovered the matching content from GitHub by requesting it using that hash. [GitSkills schema](https://github.com/giuseppedestefanis/gitskills-sample#schema)

   Of the English-screened records, 17 had a last recorded commit earlier than the first, and one had text whose Git content hash differed from the recorded hash. The 18 exclusions are listed in `sample/flagged_english_cases.csv`, leaving **219,270** eligible records.

   Within each last-update month, the selector orders files by `MD5("CS520_RQ1_20261030|" + file_sha)`, breaks any ties by `file_sha`, and keeps up to 1,000. October has 643 eligible files, so all 643 are kept. Each of the other nine months contributes 1,000.

   The rebuild writes to `cache/rebuilt_sample/`. It verifies the expected month counts, Git blob hashes, and the SHA-256 digest of the sorted list of selected content hashes against the original selection summary. The rebuilt manifest records the selection fields. The bundled manifest’s `markdown_path` column records where individual files were saved during the original sample build. The submission stores those same texts in `sample/skills.parquet`, which the analysis reads.
