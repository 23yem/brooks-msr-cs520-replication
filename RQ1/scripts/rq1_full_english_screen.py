"""Check which GitSkills files contain English-dominant prose

Read the downloaded Parquet files and save language decisions in
cache/english_screen/language_cache.sqlite so screening can resume later
The sample-selection script reads these decisions when rebuilding the sample

Run with python scripts/rq1_full_english_screen.py
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
import sqlite3
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb
from rq1_text import extract

ROOT = Path(__file__).resolve().parents[1]
# Match the GitSkills revision in the README download commands
REVISION = 'ebab17454a7c236f8f26b183567f1a126f42e3f8'
# Keep distinct skill texts in standard locations with fetched commit history
BASE_FILTER = """dedup_primary=1 AND filename='SKILL.md'
AND location_class='canonical' AND history_fetched=1
AND first_commit_at>='2025-10-01'"""


def screen_one(task):
    """Return one file's language decision and screening measurements"""
    sha, content = task
    r = extract({'content': content})
    # Store pass or fail as 1 or 0 so SQLite can count passes by adding them up
    return (sha, int(r['english_eligible']), r['detected_language'],
            r['language_probability'], r['nonlatin_letter_fraction'], r['prose_words'])


def main():
    """Run the screening workers and save new decisions in SQLite"""
    parser = argparse.ArgumentParser(description=__doc__)
    # Use up to six workers and leave two CPU cores free when possible
    parser.add_argument('--workers', type=int, default=max(1, min(6, (os.cpu_count() or 2) - 2)))
    parser.add_argument('--limit', type=int, default=None, help='Only process this many new rows; resume later')
    parser.add_argument('--artifacts', type=Path, default=ROOT / 'downloads/data/artifacts',
                        help='Directory containing the 31 pinned artifact Parquet files')
    args = parser.parse_args()
    # Workers inherit these limits on numerical-library threads
    os.environ['OPENBLAS_NUM_THREADS'] = '1'
    os.environ['OMP_NUM_THREADS'] = '1'
    local_dir = ROOT / 'cache/english_screen'
    local_dir.mkdir(parents=True, exist_ok=True)
    # Tie cached decisions to the dataset version and screening rules
    versions = {name: importlib.metadata.version(name) for name in ['langdetect', 'textstat', 'markdown-it-py', 'duckdb']}
    signature = json.dumps({'revision': REVISION, 'filter': BASE_FILTER, 'versions': versions,
        'screening_code_sha256': hashlib.sha256((ROOT / 'scripts/rq1_text.py').read_bytes()).hexdigest()}, sort_keys=True)
    cache = sqlite3.connect(local_dir / 'language_cache.sqlite')
    cache.execute('CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY,value TEXT)')
    cache.execute('''CREATE TABLE IF NOT EXISTS decisions (file_sha TEXT PRIMARY KEY,
        english INTEGER,detected_language TEXT,probability REAL,nonlatin_fraction REAL,prose_words INTEGER)''')
    existing = cache.execute("SELECT value FROM metadata WHERE key='signature'").fetchone()
    if existing and existing[0] != signature:
        raise ValueError('Screening code/rule/version changed; preserve cache and use a versioned new cache before rerunning')
    cache.execute("INSERT OR IGNORE INTO metadata VALUES ('signature',?)", (signature,))
    cache.commit()
    # Remember which files already have a decision so a rerun can skip them
    known = {r[0] for r in cache.execute('SELECT file_sha FROM decisions')}
    con = duckdb.connect()
    con.execute('SET threads=2').fetchall()
    con.execute("SET memory_limit='1GB'").fetchall()
    # Give DuckDB a scratch folder for work that does not fit in memory
    temp_dir = local_dir / 'duckdb_tmp'
    temp_dir.mkdir(exist_ok=True)
    con.execute('SET temp_directory=?', [str(temp_dir)]).fetchall()
    # Open all Parquet parts as one table and check the expected row counts
    parts = sorted(args.artifacts.glob('part-*.parquet'))
    if len(parts) != 31:
        parser.error(f'Expected 31 GitSkills artifact parts in {args.artifacts}; found {len(parts)}.')
    con.read_parquet([str(part) for part in parts]).create_view('artifacts')
    assert con.execute('SELECT count(*) FROM artifacts').fetchone()[0] == 3797117
    total = con.execute(f'SELECT count(*) FROM artifacts WHERE {BASE_FILTER}').fetchall()[0][0]
    assert total == 268296
    start = time.monotonic()
    print(f'Resuming with {len(known):,}/{total:,} screened; {args.workers} local worker processes', flush=True)
    if len(known) < total:
        cursor = con.execute(f'SELECT file_sha,content FROM artifacts WHERE {BASE_FILTER}')

        def tasks():
            """Yield uncached files and stop at the limit if one was supplied"""
            sent = 0
            # Read one batch at a time to avoid holding every skill text in memory
            while batch := cursor.fetchmany(256):
                for sha, content in batch:
                    if sha in known:
                        continue
                    if args.limit is not None and sent >= args.limit:
                        return
                    sent += 1
                    yield sha, content

        new = 0
        pending = []
        last_report = start
        # Limit how many batches can be queued ahead of the workers
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            for result in executor.map(screen_one, tasks(), chunksize=16, buffersize=args.workers * 3):
                pending.append(result)
                new += 1
                # Save each completed batch so the next run can pick up from it
                if len(pending) >= 256:
                    cache.executemany('INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?,?)', pending)
                    cache.commit()
                    pending.clear()
                now = time.monotonic()
                if now - last_report >= 20:
                    print(f'Screened {len(known)+new:,}/{total:,}; this run {new/(now-start):.1f} files/sec', flush=True)
                    last_report = now
        # Save the final batch even if it has fewer than 256 results
        if pending:
            cache.executemany('INSERT OR REPLACE INTO decisions VALUES (?,?,?,?,?,?)', pending)
            cache.commit()
        print(f'This run: {new:,} files in {time.monotonic()-start:.1f}s', flush=True)
    completed = cache.execute('SELECT count(*) FROM decisions').fetchone()[0]
    if completed != total:
        print(f'Checkpoint saved: {completed:,}/{total:,}. No full-population counts claimed.', flush=True)
        return
    # A full rebuild should match the English count from the original screen
    english = cache.execute('SELECT sum(english) FROM decisions').fetchone()[0]
    assert english == 219288
    print(f'English screening complete: {english:,}/{total:,} files passed.', flush=True)


if __name__ == '__main__':
    main()
