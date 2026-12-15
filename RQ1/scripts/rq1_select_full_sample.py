"""Rebuild the RQ1 sample from the saved English-screening decisions

Read the downloaded GitSkills data and select up to 1,000 eligible files
from each last-update month
Save the rebuild in cache/rebuilt_sample/ and verify that it contains
the same files as the bundled sample

Run with python scripts/rq1_select_full_sample.py
"""
import argparse
import csv
import hashlib
import json
import sqlite3
from pathlib import Path

import duckdb
from rq1_full_english_screen import BASE_FILTER, REVISION, ROOT

# Reuse the original seed so each month gets the same ranking on a rebuild
SEED = 'CS520_RQ1_20261030|'


def main():
    """Filter and rank eligible files, then save and verify the rebuilt sample"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path, default=ROOT / 'downloads/data/artifacts',
                        help='Directory containing the 31 pinned artifact Parquet files')
    args = parser.parse_args()
    # Save the rebuilt files separately from the bundled sample
    output_dir = ROOT / 'cache/rebuilt_sample'
    output_dir.mkdir(parents=True, exist_ok=True)
    # Read the original selection SQL and the counts we expect to reproduce
    report_path = ROOT / 'sample/selection_summary.json'
    frozen = json.loads(report_path.read_text(encoding='utf-8'))
    assert frozen['revision'] == REVISION
    expected = [(row['month'], row['n']) for row in frozen['monthly']]
    expected_n = frozen['selected_n']
    selection_sql = frozen['selection_sql']
    assert SEED in selection_sql and '<=1000' in selection_sql

    # Open the saved English-screening decisions in read-only mode
    cache_path = ROOT / 'cache/english_screen/language_cache.sqlite'
    with sqlite3.connect(cache_path.as_uri() + '?mode=ro', uri=True) as cache:
        signature = cache.execute("SELECT value FROM metadata WHERE key='signature'").fetchone()[0]
        assert json.loads(signature)['revision'] == REVISION
        labels = cache.execute('SELECT * FROM decisions ORDER BY file_sha').fetchall()
    # Each English pass is stored as 1, so summing that column gives the pass count
    assert len(labels) == 268296 and sum(row[1] for row in labels) == 219288
    # Export the labels as a CSV so DuckDB can read them as a table
    labels_path = output_dir / 'screening_labels.csv'
    with labels_path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(['file_sha', 'english', 'detected_language', 'probability',
                         'nonlatin_fraction', 'prose_words'])
        writer.writerows(labels)
    del labels

    # Give DuckDB a memory budget and a scratch folder for larger queries
    con = duckdb.connect()
    con.execute('SET threads=1').fetchall()
    con.execute("SET memory_limit='2GB'").fetchall()
    con.execute('SET preserve_insertion_order=false').fetchall()
    spill = output_dir / 'duckdb_tmp'
    spill.mkdir(exist_ok=True)
    con.execute('SET temp_directory=?', [str(spill)]).fetchall()
    parts = sorted(args.artifacts.glob('part-*.parquet'))
    if len(parts) != 31:
        parser.error(f'Expected 31 GitSkills artifact parts in {args.artifacts}; found {len(parts)}.')
    # Create views so the SQL can refer to the source files and labels by name
    con.read_parquet([str(part) for part in parts]).create_view('artifacts')
    con.read_csv(str(labels_path), header=True).create_view('language_labels')
    print('Selecting skills from cached English labels and source Parquet...', flush=True)
    # Match files to their English decisions using the content hash
    # Flag text and date problems here so excluded records can still be exported
    con.execute(f"""CREATE TEMP TABLE english_candidates AS SELECT
        a.repo_full_name,a.path,a.file_sha,substr(a.last_commit_at,1,7) AS month,
        a.first_commit_at,a.last_commit_at,a.content_sha_ok,
        a.body_chars,a.frontmatter_valid,a.commit_count,
        coalesce(length(trim(a.content))>0 AND a.content_sha_ok IN (1,2),false) AS usable_text,
        coalesce(try_cast(a.first_commit_at AS TIMESTAMPTZ) IS NOT NULL
          AND try_cast(a.last_commit_at AS TIMESTAMPTZ) IS NOT NULL
          AND try_cast(a.first_commit_at AS TIMESTAMPTZ)<=try_cast(a.last_commit_at AS TIMESTAMPTZ),false)
          AS valid_date_order,
        coalesce(length(trim(a.description))>0,false) AS has_description,
        l.english,l.detected_language,l.probability,l.nonlatin_fraction,l.prose_words
        FROM artifacts a JOIN language_labels l ON a.file_sha=l.file_sha
        WHERE {BASE_FILTER} AND l.english=1""").fetchall()
    con.sql('SELECT * FROM english_candidates').create_view('candidates')
    assert con.execute('SELECT count(*) FROM candidates WHERE usable_text AND valid_date_order').fetchone()[0] == frozen['eligible_n']
    assert con.execute('SELECT count(*),count(DISTINCT file_sha) FROM english_candidates').fetchall()[0] == (219288,219288)
    # Rank eligible files by seeded MD5 within each month and keep up to 1,000
    con.execute('CREATE TEMP TABLE selected AS ' + selection_sql).fetchall()
    # Check the number selected from each month and the total distinct texts
    observed = con.execute('SELECT month,count(*) FROM selected GROUP BY 1 ORDER BY 1').fetchall()
    assert observed == expected
    assert con.execute('SELECT count(DISTINCT file_sha) FROM selected').fetchall()[0][0] == expected_n
    print(f'Selected {expected_n:,} skills; exporting text and manifest...', flush=True)

    # Record the 18 files that passed English screening but failed the text or date checks
    flagged_path = output_dir / 'flagged_english_cases.csv'
    con.sql('''SELECT repo_full_name,path,file_sha,first_commit_at,last_commit_at,
        content_sha_ok,usable_text,valid_date_order FROM english_candidates
        WHERE NOT (usable_text AND valid_date_order) ORDER BY file_sha''').write_csv(str(flagged_path), header=True)
    flag_summary = con.execute('''SELECT count(*),sum(NOT usable_text),sum(NOT valid_date_order)
        FROM english_candidates WHERE NOT (usable_text AND valid_date_order)''').fetchall()[0]
    assert flag_summary == (frozen['flagged_cases_n'], frozen['flagged_text_n'], frozen['flagged_date_n'])

    # Record each selected file's rank and the fraction of eligible files picked that month
    manifest_path = output_dir / 'selection_manifest.csv'
    con.sql(f"""WITH ranked AS (SELECT repo_full_name,path,file_sha,month,first_commit_at,last_commit_at,
        row_number() OVER(PARTITION BY month ORDER BY md5('{SEED}'||file_sha),file_sha) AS selection_rank,
        md5('{SEED}'||file_sha) AS selection_key,
        (SELECT count(*) FROM candidates c WHERE c.month=s.month
            AND c.usable_text AND c.valid_date_order) AS eligible_month_n,
        count(*) OVER(PARTITION BY month) AS selected_month_n,
        detected_language,probability AS english_probability,prose_words
        FROM selected s)
        SELECT *,selected_month_n::DOUBLE/eligible_month_n AS inclusion_probability
        FROM ranked ORDER BY month,selection_rank""").write_csv(str(manifest_path), header=True)
    con.read_csv(str(manifest_path), header=True).create_view('manifest')
    sample_path = output_dir / 'skills.parquet'
    # Join the manifest back to the original rows to export full texts and selection details
    # Match by content hash, repository, and path to get the exact source record
    con.sql(f"""SELECT a.*,m.month,m.selection_rank,m.selection_key,
        m.eligible_month_n,m.selected_month_n,m.inclusion_probability,
        m.detected_language,m.english_probability,m.prose_words
        FROM (SELECT * FROM artifacts WHERE {BASE_FILTER}) a JOIN manifest m ON a.file_sha=m.file_sha
          AND a.repo_full_name=m.repo_full_name AND a.path=m.path
        ORDER BY m.month,m.selection_rank""").write_parquet(str(sample_path), compression='zstd')

    # Check that the Parquet contains one row per selected file and every manifest hash
    con.read_parquet(str(sample_path)).create_view('exported')
    assert con.execute('SELECT count(*),count(DISTINCT file_sha) FROM exported').fetchall()[0] == (expected_n,expected_n)
    assert con.execute('SELECT count(*) FROM (SELECT file_sha FROM manifest EXCEPT SELECT file_sha FROM exported)').fetchall()[0][0] == 0
    # Recalculate each Git blob hash from the exact text bytes and their length
    for file_sha, content in con.execute('SELECT file_sha,content FROM exported').fetchall():
        encoded = content.encode('utf-8')
        actual = hashlib.sha1(b'blob ' + str(len(encoded)).encode('ascii') + b'\0' + encoded).hexdigest()
        assert actual == file_sha, f'Exported content hash mismatch: {file_sha}'
    repositories = con.execute('SELECT count(DISTINCT repo_full_name) FROM exported').fetchall()[0][0]
    # Hash the sorted list of file hashes to verify we picked the same set of texts
    membership = hashlib.sha256('\n'.join(r[0] for r in con.execute(
        'SELECT file_sha FROM exported ORDER BY file_sha').fetchall()).encode()).hexdigest()
    assert membership == frozen['selection_membership_sha256']
    assert repositories == frozen['repositories_n']
    con.close()
    print(json.dumps({'selected': expected_n, 'repositories': repositories,
                      'selection_membership_sha256': membership,
                      'output_directory': str(output_dir)}, indent=2))


if __name__ == '__main__':
    main()
