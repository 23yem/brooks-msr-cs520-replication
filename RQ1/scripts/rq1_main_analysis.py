"""Run the RQ1 analysis on the bundled sample of 9,643 skill files.

Get measurements for each file, summarize them by last-update month, and
compare the early and late groups. Also measure how similar files are within
each month. Save and check the tables, figures, and run details.

Run .venv/Scripts/python scripts/rq1_main_analysis.py from the submission folder.
Use --cached to require a complete cache of previously measured files.
"""
import argparse
import csv
import difflib
import hashlib
import json
import os
import platform
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np
from rq1_main_features import CACHE, CONFIG, OUT, ROOT, feature_signature, load_or_extract, save_json, sha256, smoke_check
from rq1_text import FAMILIES, strip_frontmatter

SAMPLE = ROOT / 'sample'
PLAN = ROOT / 'analysis_plan.md'
SELECTION = SAMPLE / 'selection_summary.json'

# The period comparison uses the months below, while the monthly tables cover all ten months
EARLY = ['2025-10', '2025-11', '2025-12']
LATE = ['2026-05', '2026-06']
MONTHS = EARLY + [f'2026-{m:02d}' for m in range(1, 8)]
BOOT_SEED, PAIR_SEED, REPS, PAIR_BUDGET = 20261107, 20261108, 500, 5000
# Each measure lists its column name, display label, whether it's yes/no, and units
METRICS = [
    ('description_chars', 'Nonempty description length', False, 'characters'),
    ('description_present', 'Description availability', True, '%'),
    ('raw_chars', 'Raw file length', False, 'characters'),
    ('prose_words', 'Retained prose length', False, 'textstat words'),
    ('fk_grade', 'Flesch–Kincaid grade', False, 'grade'),
    ('requirement_vocab_per1000', 'Requirement/prohibition vocabulary', False, 'per 1000 ASCII tokens'),
    ('heading_count', 'Heading count', False, 'headings'),
    ('heading_density', 'Heading density', False, 'per 100 outside-block lines'),
    ('max_heading_depth', 'Maximum heading depth (0=absent)', False, 'level'),
    ('bullet_density', 'Bullet-item density', False, 'per 100 outside-block lines'),
    ('numbered_density', 'Numbered-item density', False, 'per 100 outside-block lines'),
    ('has_table', 'Parsed table presence', True, '%'),
    ('has_numbered_heading', 'Numbered/step-heading presence', True, '%'),
    ('has_ordered_list', 'Ordered-list presence', True, '%'),
    ('literal_block_count', 'Literal-block count', False, 'blocks'),
    ('fenced_share_pct', 'Literal-block line share', False, '%'),
    ('labeled_code_share_pct', 'Code/config-labeled line share', False, '%'),
    ('has_example_heading', 'Example-heading presence', True, '%'),
    ('has_frontmatter_block', 'Opening metadata-block presence', True, '%'),
    ('frontmatter_valid', 'Dataset frontmatter-validity flag', True, '%'),
]
ALT = ('fk_grade_no_added_punctuation', 'FK without added punctuation (sensitivity)', False, 'grade')
CONVERGENCE = [('literal_heading_similarity', 'Literal heading-set similarity'),
               ('section_family_similarity', 'Provisional heading-role-set similarity'),
               ('structural_dispersion', 'Fixed structural-profile dispersion')]


def write_csv(path, rows):
    """Save a nonempty set of result rows as CSV, using the first row for column names"""
    rows = list(rows)
    assert rows, path
    with Path(path).open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    """Read a saved CSV into a list of dictionaries keyed by column name"""
    with Path(path).open(newline='', encoding='utf-8') as stream:
        return list(csv.DictReader(stream))


def month_rows(rows, month):
    """Select the files in one last-update month for summaries or similarity comparisons"""
    return [r for r in rows if r['month'] == month]


def statistic(rows, metric, binary):
    """Summarize one measure across files with a value for it

    For a yes/no measure, return the percentage marked yes. For a numeric
    measure, return the median. Return None when every value is missing.
    """
    values = np.array([r[metric] for r in rows if r[metric] is not None], dtype=float)
    return float(np.mean(values) * 100 if binary else np.median(values)) if len(values) else None


def monthly_table(rows):
    """Build one row per month and file-level measure, including alternate readability

    Record how many files have a usable value and how many are missing one.
    Report a percentage for yes/no measures and a median with the 25th and
    75th percentiles for numeric measures.
    """
    result = []
    for month in MONTHS:
        group = month_rows(rows, month)
        for metric, _, binary, _ in METRICS + [ALT]:
            # Keep the full monthly file count and use available values to calculate the estimate
            values = np.array([r[metric] for r in group if r[metric] is not None], dtype=float)
            result.append({'month': month, 'metric': metric, 'total_n': len(group),
                           'eligible_n': len(values), 'missing_n': len(group) - len(values),
                           'estimate': statistic(group, metric, binary),
                           'q1': float(np.quantile(values, .25)) if len(values) and not binary else None,
                           'q3': float(np.quantile(values, .75)) if len(values) and not binary else None})
    return result


def contrast(rows, bootstrap=False, minimum_words=100):
    """Compare files in October–December 2025 with files in May–June 2026

    Subtract the early median or percentage from the late one. When bootstrap
    is enabled, run 500 rounds. In each round, draw repositories with replacement
    and include all their selected files from both periods for every draw. Use
    each round's draw for all measures and take the middle 95% of the differences
    for each measure's interval.
    A higher minimum_words compares only the two readability variants.

    Return the early and late summaries, differences, and any resampled differences.
    """
    early = [r for r in rows if r['month'] in EARLY]
    late = [r for r in rows if r['month'] in LATE]
    selected = early + late
    # Use one repo pool across both periods so the same repo gets one draw count for all its files
    repos = sorted({r['repo_full_name'] for r in selected})
    ids = {repo: i for i, repo in enumerate(repos)}
    repo_ids = np.array([ids[r['repo_full_name']] for r in selected])
    early_mask = np.arange(len(selected)) < len(early)
    values, distributions = {}, {}
    measures = METRICS + [ALT] if minimum_words == 100 else [METRICS[4], ALT]
    for metric, _, binary, _ in measures:
        values[metric] = np.array([float(r[metric]) if r[metric] is not None and
                                  (metric not in ('fk_grade', ALT[0]) or r['prose_words'] >= minimum_words)
                                  else np.nan for r in selected])
        distributions[metric] = []
    if bootstrap:
        rng = np.random.default_rng(BOOT_SEED)
        for _ in range(REPS):
            # Draw with replacement and count how many times each repo appears in this round
            repo_weights = np.bincount(rng.integers(len(repos), size=len(repos)), minlength=len(repos))
            weights = repo_weights[repo_ids]
            for metric, _, binary, _ in measures:
                valid = np.isfinite(values[metric])
                # A repo picked twice contributes each of its usable files twice in its original period
                a = np.repeat(values[metric][valid & early_mask], weights[valid & early_mask])
                b = np.repeat(values[metric][valid & ~early_mask], weights[valid & ~early_mask])
                fn = np.mean if binary else np.median
                distributions[metric].append(float((fn(b) - fn(a)) * (100 if binary else 1))
                                             if len(a) and len(b) else None)
    # Compute the reported early and late estimates from the original files
    result = []
    for metric, _, binary, _ in measures:
        valid = np.isfinite(values[metric])
        a, b = values[metric][valid & early_mask], values[metric][valid & ~early_mask]
        fn = np.mean if binary else np.median
        scale = 100 if binary else 1
        first = float(fn(a) * scale) if len(a) else None
        last = float(fn(b) * scale) if len(b) else None
        reps = [v for v in distributions[metric] if v is not None]
        # The 2.5th and 97.5th percentiles give the bounds of the middle 95% of resampled differences
        interval = np.quantile(reps, [.025, .975]) if reps else [None, None]
        result.append({'metric': metric, 'early_total_n': len(early), 'late_total_n': len(late),
                       'early_n': len(a), 'late_n': len(b), 'early': first, 'late': last,
                       'late_minus_early': last - first if first is not None and last is not None else None,
                       'ci_low': float(interval[0]) if reps else None,
                       'ci_high': float(interval[1]) if reps else None, 'valid_bootstrap_reps': len(reps),
                       'bootstrap_repositories_n': len(repos),
                       'statistic': 'percentage; difference in percentage points' if binary else 'median; difference in original units'})
    return result, distributions


def structural_matrix(rows):
    """Build the rows of numbers used to measure how much file structure varies

    Use heading density, combined list-item density, literal-block line share,
    and maximum heading depth. Return the files with all four measurements
    and their values in the same order.
    """
    valid = [r for r in rows if all(r[k] is not None for k in
             ['heading_density', 'bullet_density', 'numbered_density', 'fenced_share_pct', 'max_heading_depth'])]
    x = np.array([[r['heading_density'], r['bullet_density'] + r['numbered_density'],
                   r['fenced_share_pct'], r['max_heading_depth']] for r in valid], dtype=float)
    return valid, x


def convergence(rows, scaling, scenario):
    """Measure heading overlap, section-role overlap, and structural spread within months

    For each overlap measure, sample up to 5,000 distinct pairs of eligible
    files per month. Average their Jaccard scores, which divide the number of
    shared headings or roles by the number of distinct items in the pair. For
    structural spread, use the supplied scaling and average each file's distance
    from its month's average structural profile.

    Return the monthly results and details of the saved file-pair CSV.
    """
    result, pair_records = [], []
    for month in MONTHS:
        group = month_rows(rows, month)
        for field, metric in [('normalized_headings', 'literal_heading_similarity'),
                              ('section_families', 'section_family_similarity')]:
            # Sort eligible files by hash so a sampled pair number maps to the same two files each run
            eligible = sorted([r for r in group if r[field]], key=lambda r: r['file_sha'])
            n = len(eligible)
            total_pairs = n * (n - 1) // 2
            budget = min(PAIR_BUDGET, total_pairs)
            rng = np.random.default_rng(PAIR_SEED)
            # Pick distinct pair numbers without building the full list of possible pairs
            numbers = np.sort(rng.choice(total_pairs, size=budget, replace=False)) if budget else []
            # starts[i] is the first pair number for file i, with its partners following in order
            starts = np.arange(n, dtype=np.int64)
            starts = starts * (2 * n - starts - 1) // 2
            scores = []
            for number in numbers:
                i = int(np.searchsorted(starts, number, side='right') - 1)
                j = int(i + 1 + number - starts[i])
                a, b = set(eligible[i][field]), set(eligible[j][field])
                # One shared heading out of three distinct headings gives a Jaccard score of 1/3
                score = len(a & b) / len(a | b)
                scores.append(score)
                pair_records.append({'scenario': scenario, 'month': month, 'metric': metric,
                                     'sha_a': eligible[i]['file_sha'], 'sha_b': eligible[j]['file_sha'], 'jaccard': score})
            result.append({'month': month, 'metric': metric, 'total_n': len(group), 'eligible_n': n,
                           'missing_n': len(group) - n, 'coverage_pct': 100 * n / len(group) if group else None,
                           'possible_pairs': total_pairs, 'sampled_pairs': budget,
                           'estimate': float(np.mean(scores)) if scores else None})
        valid, x = structural_matrix(group)
        if len(valid):
            # Put the four measures on comparable scales and find each file's distance from its month average
            z = (x - scaling['mean']) / scaling['effective_sd']
            distances = np.linalg.norm(z - z.mean(axis=0), axis=1)
        else:
            distances = []
        result.append({'month': month, 'metric': 'structural_dispersion', 'total_n': len(group),
                       'eligible_n': len(valid), 'missing_n': len(group) - len(valid),
                       'coverage_pct': 100 * len(valid) / len(group) if group else None,
                       'possible_pairs': None, 'sampled_pairs': None,
                       'estimate': float(np.mean(distances)) if len(distances) else None})
    pair_path = CACHE / f'pairs_{scenario}.csv'
    write_csv(pair_path, pair_records)
    return result, {'path': str(pair_path.relative_to(ROOT)), 'sha256': sha256(pair_path), 'rows': len(pair_records)}


def ranks(values):
    """Give each value its position in sorted order, averaging positions for ties

    Return the ranks in input order so temporal_table() can compare them with
    the order of the months.
    """
    order = np.argsort(values, kind='stable')
    result = np.zeros(len(values), dtype=float)
    start = 0
    while start < len(values):
        end = start + 1
        while end < len(values) and values[order[end]] == values[order[start]]:
            end += 1
        # Assign tied values the average of the positions they occupy in the sorted list
        result[order[start:end]] = (start + end - 1) / 2
        start = end
    return result


def temporal_table(monthly, conv, scenario):
    """Use Spearman correlation to describe how each measure moves over the months

    Compare the order of the months with the ranks of their estimates. Repeat
    the calculation without partial July to see how much that month matters.
    """
    result = []
    for metric in [m[0] for m in METRICS + [ALT]] + [m[0] for m in CONVERGENCE]:
        table = conv if metric in {m[0] for m in CONVERGENCE} else monthly
        for omit_july in [False, True]:
            selected = [r for r in table if r['metric'] == metric and r['estimate'] is not None
                        and (not omit_july or r['month'] != '2026-07')]
            y = ranks(np.array([r['estimate'] for r in selected]))
            # Compare the ranks of the estimates with the chronological order of the months
            rho = float(np.corrcoef(np.arange(len(y)), y)[0, 1]) if len(y) > 1 and np.std(y) else None
            result.append({'scenario': scenario, 'metric': metric, 'omit_july': omit_july,
                           'months_n': len(y), 'spearman_month_order': rho})
    return result


def convergence_contrast(conv):
    """Compare early and late months for the three convergence measures

    Average the monthly estimates in each period, giving each month equal
    weight, then subtract early from late. Report the differences descriptively.
    """
    result = []
    for metric, _ in CONVERGENCE:
        a = [r['estimate'] for r in conv if r['metric'] == metric and r['month'] in EARLY]
        b = [r['estimate'] for r in conv if r['metric'] == metric and r['month'] in LATE]
        result.append({'metric': metric, 'early_equal_month_mean': float(np.mean(a)),
                       'late_equal_month_mean': float(np.mean(b)), 'late_minus_early': float(np.mean(b) - np.mean(a)),
                       'early_months_n': len(a), 'late_months_n': len(b), 'inference': 'descriptive only; dependent pairs'})
    return result


def review_exports(source, features):
    """Save examples for reviewing extracted text and possible duplicates

    Pick one file per month using a fixed hash order so its original text,
    cleaned prose, and heading and role matches can be inspected together.
    Also report exact matches after normalizing whitespace, with and without
    opening metadata, and save a few similar-looking pairs for inspection.
    """
    lookup = {r['file_sha']: r for r in source}
    rank = lambda r: hashlib.sha256(('RQ1_MAIN_REVIEW_20261107|' + r['file_sha']).encode()).hexdigest()
    chosen = [sorted(month_rows(features, month), key=rank)[0] for month in MONTHS]
    cases = []
    import re
    for i, f in enumerate(chosen, 1):
        original = lookup[f['file_sha']]
        cases.append({'id': f'M{i:02d}', 'file_sha': f['file_sha'], 'month': f['month'],
                      'repo_full_name': f['repo_full_name'], 'path': f['path'],
                      'description': original['description'], 'raw_chars': f['raw_chars'],
                      'heading_texts': f['heading_texts'], 'normalized_headings': f['normalized_headings'],
                      'matches': [{'heading': h, 'roles': [role for role, pattern in FAMILIES.items()
                                   if re.search(pattern, h, re.I)]} for h in f['normalized_headings']],
                      'roles': f['section_families'], 'raw_excerpt': original['content'][:1800],
                      'cleaned_excerpt': f['cleaned_prose'][:1200]})
    save_json(OUT / 'source_review.json', {'selection': 'first seeded hash per month; fixed before interpretation', 'cases': cases})
    # Find exact text matches after collapsing whitespace, with and without opening metadata
    groups = {'whitespace_full_text': defaultdict(list), 'whitespace_body_without_metadata': defaultdict(list)}
    for r in source:
        body, _ = strip_frontmatter(r['content'])
        for name, text in [('whitespace_full_text', r['content']), ('whitespace_body_without_metadata', body)]:
            digest = hashlib.sha256(' '.join(text.split()).encode()).hexdigest()
            groups[name][digest].append(r['file_sha'])
    duplicates, summary = [], {}
    for name, mapping in groups.items():
        clusters = [ids for ids in mapping.values() if len(ids) > 1]
        summary[name] = {'duplicate_groups': len(clusters), 'files_in_groups': sum(map(len, clusters)),
                         'redundant_files_beyond_one_per_group': sum(len(ids) - 1 for ids in clusters),
                         'cross_repository_groups': sum(len({lookup[s]['repo_full_name'] for s in ids}) > 1 for ids in clusters)}
        for ids in clusters:
            for s in sorted(ids):
                duplicates.append({'normalization': name, 'group_sha': min(ids), 'file_sha': s,
                                   'month': lookup[s]['month'], 'repo_full_name': lookup[s]['repo_full_name']})
    if duplicates:
        write_csv(OUT / 'normalized_duplicate_members.csv', duplicates)
    # For a closer look, group files with matching heading sets and look at neighbors in hash order
    signatures = defaultdict(list)
    for f in features:
        if f['normalized_headings'] and f['raw_chars'] <= 30000:
            signatures[tuple(f['normalized_headings'])].append(f)
    candidates = []
    for signature in sorted(signatures):
        members = sorted(signatures[signature], key=rank)
        for a, b in zip(members, members[1:]):
            if min(a['raw_chars'], b['raw_chars']) / max(a['raw_chars'], b['raw_chars']) >= .8:
                candidates.append((rank(a) + rank(b), a, b))
    inspected = []
    for _, a, b in sorted(candidates, key=lambda x: x[0])[:8]:
        x, y = lookup[a['file_sha']]['content'], lookup[b['file_sha']]['content']
        inspected.append({'sha_a': a['file_sha'], 'sha_b': b['file_sha'],
                          'repo_a': a['repo_full_name'], 'repo_b': b['repo_full_name'],
                          'month_a': a['month'], 'month_b': b['month'],
                          'character_sequence_match_ratio': difflib.SequenceMatcher(None, x, y, autojunk=False).ratio(),
                          'excerpt_a': x[:700], 'excerpt_b': y[:700]})
    save_json(OUT / 'copying_audit.json', {'summary': summary, 'candidate_rule':
              'First 8 seeded adjacent pairs with identical nonempty heading sets, <=30000 chars and length ratio >=.8; no corpus-wide near-copy estimate',
              'candidate_pairs_inspected': inspected, 'limitation': 'No rigorous near-copy clustering or exclusion; whitespace/body identity is narrow.'})


def validate(source, rows, monthly, conv, effects, provenance, pair_info):
    """Check that the analysis agrees with the sample and saved intermediate data

    Verify file identities, feature values, counts, bootstrap totals, and the
    saved pairs and their overlap scores. Recalculate monthly and period
    summaries independently with DuckDB and save the validation reports.
    """
    # Start with the expected sample size, monthly counts, and hashes of the bundled inputs
    report = json.loads(SELECTION.read_text(encoding='utf-8'))
    assert len(rows) == len(source) == len({r['file_sha'] for r in rows}) == 9643
    assert len({r['repo_full_name'] for r in rows}) == 6325
    observed = Counter(r['month'] for r in rows)
    assert observed == {m: 643 if m == '2025-10' else 1000 for m in MONTHS}
    assert set(observed) == set(MONTHS)
    for name, meta in report['files'].items():
        assert sha256(ROOT / name) == meta['sha256'], name
    manifest = {r['file_sha']: r for r in read_csv(SAMPLE / 'selection_manifest.csv')}
    assert set(manifest) == {r['file_sha'] for r in rows}
    by_sha = {r['file_sha']: r for r in rows}
    # Check the source, feature record, and manifest agree for every file
    for r in source:
        f, m = by_sha[r['file_sha']], manifest[r['file_sha']]
        for key in ['repo_full_name', 'path', 'month', 'first_commit_at', 'last_commit_at']:
            assert r[key] == f[key] == m[key], (r['file_sha'], key)
        assert float(m['inclusion_probability']) == r['inclusion_probability'] == f['inclusion_probability']
        data = r['content'].encode('utf-8')
        assert hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() == r['file_sha']
        assert f['prose_words'] == r['prose_words']
        assert bool(f['fk_grade'] is not None) == (f['prose_words'] >= 100 and f['fk_sentence_count'] >= 3)
        assert (f['description_chars'] is not None) == f['description_present']
        assert f['heading_count'] == len(f['heading_texts']) and '' not in f['normalized_headings']
        for key in ['fenced_share_pct', 'labeled_code_share_pct']:
            assert f[key] is None or 0 <= f[key] <= 100
        assert f['labeled_code_share_pct'] <= f['fenced_share_pct']
        assert 0 <= f['max_heading_depth'] <= 6
        for metric, _, binary, _ in METRICS:
            if binary:
                assert f[metric] in (None, 0, 1)
    for r in monthly + conv:
        assert r['eligible_n'] + r['missing_n'] == r['total_n'] == observed[r['month']]
    for r in effects:
        assert r['early_total_n'] == 2643 and r['late_total_n'] == 2000
        assert r['valid_bootstrap_reps'] == REPS
        assert abs(r['late'] - r['early'] - r['late_minus_early']) < 1e-10
    # Read the saved pairs back and recalculate each overlap score from the two files
    for info in pair_info.values():
        pairs = read_csv(ROOT / info['path'])
        assert len(pairs) == info['rows']
        assert len({(p['month'], p['metric'], p['sha_a'], p['sha_b']) for p in pairs}) == len(pairs)
        counts = Counter((p['month'], p['metric']) for p in pairs)
        for p in pairs:
            assert p['sha_a'] < p['sha_b']
            assert by_sha[p['sha_a']]['month'] == by_sha[p['sha_b']]['month'] == p['month']
            field = 'normalized_headings' if p['metric'] == 'literal_heading_similarity' else 'section_families'
            a, b = set(by_sha[p['sha_a']][field]), set(by_sha[p['sha_b']][field])
            assert float(p['jaccard']) == len(a & b) / len(a | b)
        assert all(n <= PAIR_BUDGET for n in counts.values())
    assert sha256(ROOT / provenance['path']) == provenance['sha256']
    # Recalculate the monthly and period summaries with DuckDB as a separate check on the Python results
    numeric_path = CACHE / 'per_file_metrics.csv'
    write_csv(numeric_path, [{k: r[k] for k in ['file_sha', 'repo_full_name', 'month'] +
                             [m[0] for m in METRICS + [ALT]]} for r in rows])
    con = duckdb.connect()
    con.execute('SET threads=1')
    con.execute("SET memory_limit='2GB'")
    con.execute('CREATE TEMP TABLE metrics AS SELECT * FROM read_csv_auto(?)', [str(numeric_path)])
    checked = 0
    for metric, _, binary, _ in METRICS + [ALT]:
        aggregation = f'100*avg({metric}::DOUBLE)' if binary else f'median({metric}::DOUBLE)'
        fresh = con.execute(f'SELECT month,count({metric}),{aggregation},'
                            f'quantile_cont({metric}::DOUBLE,.25),quantile_cont({metric}::DOUBLE,.75) '
                            'FROM metrics GROUP BY month').fetchall()
        for month, n, estimate, q1, q3 in fresh:
            saved = next(r for r in monthly if r['month'] == month and r['metric'] == metric)
            assert n == saved['eligible_n'] and np.isclose(estimate, saved['estimate'], rtol=0, atol=1e-9)
            if not binary:
                assert np.isclose(q1, saved['q1'], rtol=0, atol=1e-9)
                assert np.isclose(q3, saved['q3'], rtol=0, atol=1e-9)
            checked += 1
        effect = next(r for r in effects if r['metric'] == metric)
        for months, name in [(EARLY, 'early'), (LATE, 'late')]:
            placeholders = ','.join('?' for _ in months)
            n, estimate = con.execute(f'SELECT count({metric}),{aggregation} FROM metrics '
                                      f'WHERE month IN ({placeholders})', months).fetchone()
            assert n == effect[name + '_n'] and np.isclose(estimate, effect[name], rtol=0, atol=1e-9)
            checked += 1
    con.close()
    save_json(OUT / 'independent_aggregation_checks.json', {'all_checks_passed': True,
              'engine': 'DuckDB', 'monthly_and_period_metric_summaries_checked': checked,
              'per_file_numeric_cache': str(numeric_path.relative_to(ROOT)),
              'numeric_cache_sha256': sha256(numeric_path), 'absolute_tolerance': 1e-9})
    save_json(OUT / 'validation.json', {'all_checks_passed': True, 'main_files': len(rows),
              'repositories': 6325, 'git_blob_hashes_verified': len(source), 'cached_word_counts_matched': len(rows),
              'monthly_n': observed, 'metrics': len(METRICS) + len(CONVERGENCE), 'bootstrap_reps': REPS,
              'checks': ['Original sample hashes unchanged; manifest identifiers/paths/dates/probabilities agree',
                         'All feature cache identities/signatures and cached screen word counts agree',
                         'Monthly eligible+missing reconcile; readability eligibility, binary values and shares bounded',
                         'All 21 file-level contrast intervals have 500 joint-repository resamples',
                         'Every saved sampled pair is unique, same-month, and has independently recomputed Jaccard'],
              'limitations': 'Computational checks and assistant source review, not independent human validation.'})


def figures():
    """Build four overview figures from the saved monthly tables

    Check that the main lines match the table values. Save the figures as PNG
    and SVG along with a CSV of the values plotted.
    """
    os.environ['MPLCONFIGDIR'] = str(CACHE / '.mplconfig')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    tables = {r['month'] + '|' + r['metric']: r for r in read_csv(OUT / 'monthly.csv') + read_csv(OUT / 'convergence.csv')}
    plot_rows = []
    groups = [
        ('size_language', [('description_chars', 'Description length (characters)'), ('raw_chars', 'Raw file length (characters)'),
                           ('prose_words', 'Retained prose (words)'), ('fk_grade', 'FK grade: punctuation sensitivity'),
                           ('requirement_vocab_per1000', 'Requirement/prohibition terms per 1,000 tokens'),
                           ('description_present', 'Nonempty description (%)')]),
        ('organization', [('heading_count', 'Heading count'), ('heading_density', 'Headings per 100 outside-block lines'),
                          ('max_heading_depth', 'Maximum heading depth (0 = absent)'), ('bullet_density', 'Bullet items per 100 outside-block lines'),
                          ('numbered_density', 'Numbered items per 100 outside-block lines'), ('has_table', 'Files with parsed tables (%)')]),
        ('components', [('has_numbered_heading', 'Files with numbered/step headings (%)'), ('has_ordered_list', 'Files with ordered lists (%)'),
                        ('literal_block_count', 'Literal-block count'), ('fenced_share_pct', 'Literal-block line share (%)'),
                        ('labeled_code_share_pct', 'Code/config-labeled line share (%)'), ('has_example_heading', 'Files with example headings (%)')]),
        ('metadata_convergence', [('has_frontmatter_block', 'Opening metadata block (%)'), ('frontmatter_valid', 'Dataset validity flag (%)'),
                                  ('literal_heading_similarity', 'Mean literal heading-set Jaccard'), ('section_family_similarity', 'Mean provisional role-set Jaccard'),
                                  ('structural_dispersion', 'Mean pooled-scaled distance to month centroid')]),
    ]
    xs = np.arange(10)
    binary = {m[0] for m in METRICS if m[2]}
    for figure, panels in groups:
        fig, axes = plt.subplots(2, 3, figsize=(15, 8))
        for ax, (metric, label) in zip(axes.flat, panels):
            records = [tables[m + '|' + metric] for m in MONTHS]
            ys = [float(r['estimate']) for r in records]
            line, = ax.plot(xs, ys, marker='o', markersize=4, color='#2459a6', label='Main definition')
            assert np.allclose(line.get_ydata(), ys, rtol=0, atol=0)
            for r in records:
                plot_rows.append({'figure': figure, 'series': 'main', 'month': r['month'], 'metric': metric,
                                  'estimate': r['estimate'], 'eligible_n': r['eligible_n']})
            if metric not in binary and metric not in {m[0] for m in CONVERGENCE}:
                # Shade the middle half of the file measurements in each month
                ax.fill_between(xs, [float(r['q1']) for r in records], [float(r['q3']) for r in records],
                                color='#2459a6', alpha=.12, label='IQR (not confidence interval)')
            if metric == 'fk_grade':
                other = [tables[m + '|' + ALT[0]] for m in MONTHS]
                ax.plot(xs, [float(r['estimate']) for r in other], marker='s', color='#b35c14', label='No added punctuation')
                for r in other:
                    plot_rows.append({'figure': figure, 'series': 'alternate', 'month': r['month'], 'metric': ALT[0],
                                      'estimate': r['estimate'], 'eligible_n': r['eligible_n']})
                ax.legend(fontsize=7)
            if metric in binary or metric.endswith('share_pct'):
                ax.set_ylim(0, 103)
            if metric == 'literal_heading_similarity':
                ax.set_ylim(0, .015)
            if metric == 'section_family_similarity':
                ax.set_ylim(0, .4)
            if metric == 'structural_dispersion':
                ax.set_ylim(0, 2.05)
            ax.set_title(label, fontsize=10)
            ax.set_xticks(xs, [m[2:] + ('*' if m == '2026-07' else '') for m in MONTHS], rotation=45)
            ax.text(.01, -.28, 'Eligible n: ' + '/'.join(r['eligible_n'] for r in records),
                    transform=ax.transAxes, fontsize=6.5)
            ax.grid(alpha=.2)
        for ax in list(axes.flat)[len(panels):]:
            ax.axis('off')
        fig.suptitle('RQ1 main sample: ' + figure.replace('_', ' ') + ' by last-update month', fontsize=14)
        fig.text(.02, .015, 'Medians or percentages; shading = IQR, not uncertainty. Similarity/dispersion are means (see axis ranges). * July partial. Source n: 643, then 1,000/month.', fontsize=9)
        fig.tight_layout(rect=(0, .05, 1, .95), h_pad=3)
        for extension in ['png', 'svg']:
            fig.savefig(OUT / f'{figure}.{extension}', dpi=160)
        plt.close(fig)
    write_csv(OUT / 'figure_data.csv', plot_rows)
    assert len(plot_rows) == 240
    save_json(OUT / 'figure_validation.json', {'all_checks_passed': True, 'figures': 4, 'series': 24,
              'plotted_values': len(plot_rows), 'source': 'saved monthly.csv and convergence.csv',
              'main_line_arrays_equal_tables': True})


def complete_results(features, effects, repo_effects, conv, repo_conv, temporal, min200_effects):
    """Write a Markdown summary of the results for all 23 planned measures

    Include the early-to-late differences, monthly trends, and the results
    when keeping one file per repository or changing the readability rules.
    Explain how to read the table and where to find the detailed results.
    """
    number = lambda x: 'undefined' if x is None else f'{x:.3f}'
    repo = {r['metric']: r for r in repo_effects}
    rho = {(r['metric'], r['omit_july']): r['spearman_month_order'] for r in temporal if r['scenario'] == 'main'}
    text = [
        '# RQ1 main-sample results', '',
        'The table reports all 23 measures for the sample of 9,643 skill files. '
        '**Early** means October–December 2025, and **Late** means May–June 2026.', '',
        '## How to read the table', '',
        '- **Usable files** counts files eligible for each measure across all ten months. '
        'For file-level measures, the numbers in parentheses show how many early and late files contributed.',
        '- **Difference [95% interval]** subtracts the early result from the late result. '
        'For measures shown as percentages, the difference is in percentage points. '
        'The interval is the middle 95% of differences from 500 rounds of drawing repositories with replacement and keeping their files together.',
        '- **Difference with one file per repo** is the late value minus the early value after keeping one fixed file '
        'from each repository across all months. This checks how much the result depends on some repositories contributing several files.',
        '- **Monthly trend** is Spearman\'s rho. It compares the order of the months with the rank of their values. '
        'A score near −1 means values generally fall, near +1 means they generally rise, and near 0 means little overall direction. '
        'The first score uses all months and the second leaves out partial July. A flat series has an undefined score.', '',
        'For the three within-month measures at the bottom of the table, Early and Late are averages '
        'of the monthly scores, with each month given equal weight. These differences are descriptive.', '',
        '| Measure | Usable files | Early → late | Difference [95% interval] | Interpretation | Difference with one file per repo | Monthly trend (all / without July) |',
        '| --- | ---: | --- | --- | --- | ---: | --- |',
    ]
    # Give each planned file-level measure a row and report alternate readability below the table
    for effect, (metric, label, _, _) in zip(effects, METRICS + [ALT]):
        if metric == ALT[0]:
            continue
        n = sum(r[metric] is not None for r in features)
        direction = 'higher' if effect['late_minus_early'] > 0 else 'lower'
        interpretation = f'{direction.capitalize()} in the late group' if effect['ci_low'] > 0 or effect['ci_high'] < 0 else 'Interval includes zero'
        text.append(f"| {label} | {n:,} | {number(effect['early'])} → {number(effect['late'])} ({effect['early_n']:,}/{effect['late_n']:,}) | "
                    f"{number(effect['late_minus_early'])} [{number(effect['ci_low'])}, {number(effect['ci_high'])}] | {interpretation} | "
                    f"{number(repo[metric]['late_minus_early'])} | {number(rho[metric, False])} / {number(rho[metric, True])} |")
    main_conv = {r['metric']: r for r in convergence_contrast(conv)}
    other_conv = {r['metric']: r for r in convergence_contrast(repo_conv)}
    for metric, label in CONVERGENCE:
        n = sum(r['eligible_n'] for r in conv if r['metric'] == metric)
        c = main_conv[metric]
        text.append(f"| {label} | {n:,} | {number(c['early_equal_month_mean'])} → {number(c['late_equal_month_mean'])} | "
                    f"{number(c['late_minus_early'])} | Descriptive comparison | "
                    f"{number(other_conv[metric]['late_minus_early'])} | {number(rho[metric, False])} / {number(rho[metric, True])} |")
    alt = effects[-1]
    text += [
        '', '## Readability checks', '',
        'All scores in this section are Flesch–Kincaid grades. For the main score, we add missing sentence endings to the extracted prose. '
        'We checked how the results change when we keep the original punctuation or require longer prose.', '',
        f"- **Keep the original punctuation.** For the same eligible files, the median score went from "
        f"{number(alt['early'])} early to {number(alt['late'])} late. The difference was {number(alt['late_minus_early'])} "
        f"[{number(alt['ci_low'])}, {number(alt['ci_high'])}]. With one file per repository, the difference was "
        f"{number(repo[ALT[0]]['late_minus_early'])}.",
        '- **Require at least 200 prose words.** The main check requires at least 100 words and three sentences. '
        'Here we raise the word minimum and compare both punctuation versions descriptively.',
    ]
    for r in min200_effects:
        label = 'With added punctuation' if r['metric'] == 'fk_grade' else 'With original punctuation'
        text.append(f"  - **{label}.** The median went from {number(r['early'])} early to {number(r['late'])} late. "
                    f"The difference was {number(r['late_minus_early'])}, based on {r['early_n']:,} early and {r['late_n']:,} late files.")
    text += [
        '', '## Other checks and outputs', '',
        '- **Partial July.** July is included in the monthly results. The early and late periods used in the table both end before July.',
        '- **Copying check.** We looked for files that matched after standardizing spaces and line breaks, '
        'with and without opening metadata. These checks describe possible reuse of text. All selected files stayed in the analysis.',
        '- **Detailed results.** The rerun saves monthly estimates in `outputs/monthly.csv`, '
        'similarity and pair counts in `outputs/convergence.csv`, trend scores in `outputs/temporal_descriptions.csv`, '
        'and the one-file-per-repository comparisons in `outputs/one_per_repository_*.csv`. '
        'The measure definitions and checks are in `analysis_plan.md`.',
    ]
    (OUT / 'complete_results.md').write_text('\n'.join(text) + '\n', encoding='utf-8')


def main():
    """Run the main RQ1 analysis from the bundled sample through saved results

    Read the sample with DuckDB and get each file's measurements from the
    feature module. Summarize months, compare the early and late periods, and
    measure within-month similarity and structural spread. Repeat the analysis
    with one file per repository to check how repositories with many files
    affect the results, and check alternate readability and July choices.
    Validate the results and save the tables, figures, and run details.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cached', action='store_true', help='Require complete feature cache; do not repeat smoke extraction')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    start = datetime.now(timezone.utc).isoformat()
    assert PLAN.exists()
    # Read the bundled sample and turn each row into a record keyed by column name
    con = duckdb.connect()
    con.execute('SET threads=1')
    con.execute("SET memory_limit='2GB'")
    cur = con.execute("SELECT repo_full_name,path,file_sha,month,first_commit_at,last_commit_at,description,"
                      "frontmatter_valid,content,prose_words,inclusion_probability FROM read_parquet(?) ORDER BY file_sha",
                      [str(SAMPLE / 'skills.parquet')])
    names = [c[0] for c in cur.description]
    source = [dict(zip(names, row)) for row in cur.fetchall()]
    con.close()
    # Run the quick extraction check on a regular run or verify the cache when using --cached
    if not args.cached:
        smoke_check(source)
    else:
        pointer = CACHE / 'current.json'
        if not pointer.is_file() or json.loads(pointer.read_text(encoding='utf-8'))['signature'] != feature_signature()[0]:
            parser.error('No compatible feature cache. Run the main analysis without --cached first.')
    features, provenance = load_or_extract(source, cached_only=args.cached)
    print('Features complete; computing summaries and clustered uncertainty', flush=True)
    monthly = monthly_table(features)
    effects, distributions = contrast(features, bootstrap=True)
    # Use scaling from the full main sample for every month and for the one-file-per-repo check
    _, matrix = structural_matrix(features)
    sd = matrix.std(axis=0)
    scaling = {'features': ['heading_density', 'combined_list_density', 'fenced_share_pct', 'max_heading_depth'],
               'mean': matrix.mean(axis=0).tolist(), 'sd': sd.tolist(),
               'effective_sd': np.where(sd > 0, sd, 1).tolist(), 'zero_spread_features': np.where(sd == 0)[0].tolist(),
               'pooled_complete_n': len(matrix), 'ddof': 0}
    conv, pair_main = convergence(features, scaling, 'main')
    # Keep the first file per repo in a repeatable hash order and rerun the comparisons
    # This checks how much the results depend on including several files from some repos
    rank = lambda r: (hashlib.sha256(('RQ1_MAIN_REPO_20261107|' + r['file_sha']).encode()).hexdigest(), r['file_sha'])
    one_per = {}
    for r in sorted(features, key=rank):
        one_per.setdefault(r['repo_full_name'], r)
    reduced = list(one_per.values())
    repo_monthly = monthly_table(reduced)
    repo_effects, _ = contrast(reduced)
    repo_conv, pair_repo = convergence(reduced, scaling, 'one_per_repository')
    # Compare both readability scores again using only files with at least 200 prose words
    min200_effects, _ = contrast(features, minimum_words=200)
    min200 = [dict(r, **{k: r[k] if r['prose_words'] >= 200 else None for k in ['fk_grade', ALT[0]]}) for r in features]
    min200_monthly = [r for r in monthly_table(min200) if r['metric'] in ['fk_grade', ALT[0]]]
    temporal = temporal_table(monthly, conv, 'main') + temporal_table(repo_monthly, repo_conv, 'one_per_repository')
    # Save the summary tables and the differences from each resampling round
    for filename, rows in [('monthly.csv', monthly), ('effects.csv', effects), ('convergence.csv', conv),
                           ('convergence_effects.csv', convergence_contrast(conv)), ('one_per_repository_monthly.csv', repo_monthly),
                           ('one_per_repository_effects.csv', repo_effects), ('one_per_repository_convergence.csv', repo_conv),
                           ('one_per_repository_convergence_effects.csv', convergence_contrast(repo_conv)),
                           ('readability_min200_monthly.csv', min200_monthly), ('readability_min200_effects.csv', min200_effects),
                           ('temporal_descriptions.csv', temporal)]:
        write_csv(OUT / filename, rows)
    write_csv(CACHE / 'bootstrap_replicates.csv', [{'replicate': i + 1, **{k: v[i] for k, v in distributions.items()}} for i in range(REPS)])
    # Add definitions and eligibility rules from the analysis plan to the saved measure list
    dictionary = [{'number': i + 1, 'metric': key, 'label': label, 'level': 'file',
                   'summary': 'percentage' if binary else 'median + IQR', 'unit': unit,
                   'definition_source': PLAN.name}
                  for i, (key, label, binary, unit) in enumerate(METRICS)]
    dictionary += [{'number': i + 21, 'metric': key, 'label': label, 'level': 'month', 'summary': 'mean',
                    'unit': 'distance' if i == 2 else 'Jaccard 0–1', 'definition_source': PLAN.name}
                   for i, (key, label) in enumerate(CONVERGENCE)]
    definitions = {}
    for line in PLAN.read_text(encoding='utf-8').splitlines():
        cells = [cell.strip() for cell in line.split('|')]
        if len(cells) >= 5 and cells[1].isdigit():
            definitions[cells[2]] = cells[3]
    assert len(definitions) == 23
    for record in dictionary:
        record['definition_and_eligibility'] = definitions[record['metric']]
    save_json(OUT / 'metric_dictionary.json', {'measurement': CONFIG, 'metrics': dictionary, 'readability_alternate': ALT[0]})
    write_csv(OUT / 'metric_dictionary.csv', dictionary)
    save_json(OUT / 'scaling.json', scaling)
    save_json(OUT / 'sensitivity_counts.json', {'main_n': len(features), 'one_per_repository_n': len(reduced),
              'one_per_repository_months': Counter(r['month'] for r in reduced),
              'readability_min100_n': sum(r['fk_grade'] is not None for r in features),
              'readability_min200_n': sum(r['fk_grade'] is not None for r in min200),
              'omit_july_n': sum(r['month'] != '2026-07' for r in features),
              'omit_july_contrast': 'Unchanged by design: July was never in the planned early/late periods.'})
    review_exports(source, features)
    pair_info = {'main': pair_main, 'one_per_repository': pair_repo}
    validate(source, features, monthly, conv, effects, provenance, pair_info)
    figures()
    complete_results(features, effects, repo_effects, conv, repo_conv, temporal, min200_effects)
    # Leave a run record of the settings and input and output hashes for later verification
    output_hashes = {str(p.relative_to(ROOT)): sha256(p) for p in sorted(OUT.iterdir())
                     if p.is_file() and p.name not in {'run_manifest.json', 'rq1_monthly_trends.png'}}
    save_json(OUT / 'run_manifest.json', {
        'started_utc': start, 'finished_utc': datetime.now(timezone.utc).isoformat(),
        'command': '.\\.venv\\Scripts\\python.exe scripts/rq1_main_analysis.py' + (' --cached' if args.cached else ''),
        'scope': 'Frozen main sample',
        'python': sys.version, 'platform': platform.platform(),
        'feature_cache': provenance, 'analysis_code_sha256': sha256(Path(__file__)),
        'input_sha256': sha256(SAMPLE / 'skills.parquet'),
        'manifest_sha256': sha256(SAMPLE / 'selection_manifest.csv'),
        'plan_sha256': sha256(PLAN), 'sampling_report_sha256': sha256(SELECTION),
        'bootstrap': {'seed': BOOT_SEED, 'replicates': REPS, 'unit': 'joint repositories across planned periods',
                      'replicates_path': str((CACHE / 'bootstrap_replicates.csv').relative_to(ROOT)),
                      'replicates_sha256': sha256(CACHE / 'bootstrap_replicates.csv')},
        'pairs': {'seed': PAIR_SEED, 'budget_per_month_field': PAIR_BUDGET, 'artifacts': pair_info},
        'outputs_sha256': output_hashes, 'all_checks_passed': True,
        'notes': ['23 measures plus one paired readability preprocessing sensitivity',
                  '500 pointwise exploratory cluster intervals; no p-values',
                  'File contrasts pool selected files unweighted; convergence contrasts weight months equally',
                  'Prose extraction checked against cached word counts, no language screen rerun']})
    print(json.dumps({'completed': True, 'main_n': len(features), 'one_per_repository_n': len(reduced),
                      'readability_n': sum(r['fk_grade'] is not None for r in features), 'outputs': str(OUT)}, indent=2))


if __name__ == '__main__':
    main()
