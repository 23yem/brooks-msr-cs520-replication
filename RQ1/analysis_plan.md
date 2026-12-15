# RQ1 analysis plan

We compare the writing and structure of 9,643 English-dominant skill files grouped by the month of their last recorded commit. We also ask whether files in later months are more alike. The sample contains one stored version of each file. We chose the measures and comparison periods before running the main analysis. The [README](README.md) explains how the sample was selected and how to rerun the analysis.

## Measures

We use **20 file-level measures** and **three within-month measures**. For readability, we score the same eligible files with and without added punctuation to see how that choice affects the results.

Eligibility tells you when a measure gets a value. For example, a file without a description still has a file length. Its description length is missing. In the table, the body is the text after the opening metadata block, if present.

| # | Key | Definition and eligibility |
| --- | --- | --- |
| 1 | description_chars | Count the characters in the dataset's text description after trimming whitespace at both ends. The value is missing if the description is absent or empty after trimming. |
| 2 | description_present | Check whether the dataset has a text description that contains something after trimming whitespace. |
| 3 | raw_chars | Count every character in the stored file, including opening metadata and code blocks. |
| 4 | prose_words | Use Textstat to count the words in the retained paragraph and list text. We skip tables and fragments with fewer than three word matches. |
| 5 | fk_grade | Estimate the U.S. school reading level of the retained prose using Flesch–Kincaid. The file needs at least 100 words and three sentences after we add missing sentence endings. We also score those same files with their original punctuation. |
| 6 | requirement_vocab_per1000 | Count `must`, `should`, `never`, and `do not` in the retained prose, ignoring case. Count `do not` as one match when `do` and `not` are consecutive words in the same paragraph, even if punctuation separates them. Report the rate per 1,000 words matched using A–Z letters and at most one internal apostrophe. The rate is missing if no words match. |
| 7 | heading_count | Count Markdown headings at all levels in the body. Skip anything inside fenced or indented blocks. |
| 8 | heading_density | Count headings per 100 nonblank body lines outside fenced or indented blocks. The value is missing if there are no such lines. |
| 9 | max_heading_depth | Record the deepest Markdown heading level, from 1 for `#` to 6 for `######`. A file with no headings gets 0. |
| 10 | bullet_density | Count bullet items per 100 nonblank body lines outside fenced or indented blocks. A bullet nested inside a numbered list still counts as a bullet. The value is missing if there are no such lines. |
| 11 | numbered_density | Count numbered list items per 100 nonblank body lines outside fenced or indented blocks. The value is missing if there are no such lines. |
| 12 | has_table | Check whether the Markdown parser recognizes at least one table in the body. |
| 13 | has_numbered_heading | Check whether the body has a heading that starts like `1. Setup`, `Step 2: Setup`, or `Phase 2: Setup`. |
| 14 | has_ordered_list | Check whether the body has at least one numbered list item. |
| 15 | literal_block_count | Count fenced blocks and indented code blocks in the body. Empty blocks count too. |
| 16 | fenced_share_pct | Find the percentage of nonblank body lines inside fenced or indented blocks. Leave out the fence markers. The value is missing if there are no body lines to count. |
| 17 | labeled_code_share_pct | Use the same total number of body lines as literal-block share. Find what percentage are inside indented code blocks or fences with a recognized label such as `python` or `yaml`. The value is missing if there are no body lines to count. |
| 18 | has_example_heading | Check whether any heading contains `example`, `sample`, or `demonstration`, including their plurals. |
| 19 | has_frontmatter_block | Check whether the file starts with a `---` line and has a later closing line of `---` or `...`. These lines mark the opening metadata block. |
| 20 | frontmatter_valid | Use GitSkills' flag for whether the opening metadata is valid. A `1` means valid and a `0` means invalid. Other values are treated as missing. |
| 21 | literal_heading_similarity | For each sampled pair in a month, divide the number of shared headings by the number of distinct headings across the pair. Average those scores. Use headings at levels 2–6 after cleaning up capitalization, punctuation, spacing, and leading numbering such as `Step 1`. Each file needs at least one heading after cleaning. |
| 22 | section_family_similarity | Apply the same within-month overlap calculation to the roles assigned from heading keywords. For example, `Installation` and `Setup` both map to the setup role. Each file needs at least one assigned role. |
| 23 | structural_dispersion | Measure each file's distance from its month's average formatting, then average those distances. Use heading density, combined bullet and numbered-list density, literal-block share, and deepest heading level. Put them on a common scale using the full sample. Each file needs all four values. |

## How we compare files

- **Monthly summaries.** We report all ten months from October 2025 to July 2026. For numeric file measures, we show the median and the lower and upper bounds of the middle half of the values. For yes/no measures, we show the percentage marked yes. We also report how many files have usable or missing values.
- **Month-by-month trends.** Spearman rank correlation compares the order of the months with the ranks of their values, from lowest to highest. A score near +1 means values generally rise, a score near −1 means they generally fall, and a score near 0 means little overall upward or downward trend. The score is undefined if fewer than two monthly values are available or all values are identical. We calculate it with and without partial July.
- **Early-to-late comparison.** The early group is October–December 2025 (2,643 files). The late group is May–June 2026 (2,000 files). Each file counts equally within its group. To estimate a 95% interval for each file-level difference, we run 500 rounds of drawing repositories with replacement, keeping each repository's files together. We use the middle 95% of the resulting differences.
- **Within-month similarity.** For each overlap measure, we average the scores of up to 5,000 distinct pairs of eligible files per month, chosen with a fixed seed. We compare early and late overlap and structural spread by giving each month equal weight. These comparisons are descriptive because file pairs can share files and the periods contain few months.

## Checks and scope

- We repeat the comparisons with one file per repository across all months, selected in a fixed hash order. We also check readability with a 200-word minimum.
- We verify file hashes and monthly counts, check examples of text extraction and heading-role matches, recalculate summaries with DuckDB, and compare plotted values with the saved tables.
- The findings describe the selected files and can reflect differences in which repositories appear in each month. We check for text matches after normalizing whitespace, both with and without opening metadata. Similar copies may still be present.
