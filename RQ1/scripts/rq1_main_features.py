"""Measure the selected SKILL.md files for the main RQ1 analysis

This module measures file structure, descriptions, and prose, then saves the
measurements so the analysis can reuse them on later runs. The sample already
contains the English-screening results used to select the files.
"""
import hashlib
import importlib.metadata
import json
import re
from pathlib import Path

import numpy as np
from rq1_extraction_v2 import structural_features
from rq1_text import CODE_LABELS, FAMILIES, MD, inline_text, strip_frontmatter
from textstat import textstat

# Find the submission folder from this script so paths work from any working directory
ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'cache'
OUT = ROOT / 'outputs'
VERSION = 'rq1_main_features_v1'
# Match words made of letters a through z and keep the apostrophe in a word like "don't"
WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
# Record the rules for the run report and for deciding which saved measurements can be reused
CONFIG = {
    'version': VERSION, 'readability_min_words': 100, 'readability_min_sentences': 3,
    'vocabulary': ['must', 'should', 'never', 'do not'],
    'section_patterns': FAMILIES, 'code_labels': sorted(CODE_LABELS),
    'outside_zero_denominator': 'missing', 'english': 'reuse selected cached decisions',
}


def sha256(path):
    """Return the SHA-256 hash of a file's contents

    Used to track the exact files behind the analysis, including its inputs,
    source code, and saved outputs.
    """
    h = hashlib.sha256()
    # Feed the hash 1 MiB at a time to keep memory use low even for large files
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def save_json(path, value):
    """Write a value as readable JSON and create the destination folder if needed

    Used for validation reports, cache details, and other analysis records.
    """
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')


def feature_signature():
    """Return a hash of the measurement setup and the details used to build it

    The analysis uses this hash to find the matching cache. It depends on the
    code, measurement settings, library versions, and pronunciation files.
    """
    # Hash the complete source files, including comments, to identify this exact version of the code
    sources = ['scripts/rq1_main_features.py', 'scripts/rq1_extraction_v2.py',
               'scripts/rq1_text.py', 'requirements-rq1.txt']
    resources = sorted((ROOT / '.nltk_data').rglob('*'))
    # A library or pronunciation dictionary update can change the measured values too
    signature = {'config': CONFIG, 'code': {p: sha256(ROOT / p) for p in sources},
                 'versions': {p: importlib.metadata.version(p) for p in
                              ['textstat', 'markdown-it-py', 'numpy', 'langdetect', 'duckdb', 'matplotlib']},
                 'pronunciation_resources': {str(p.relative_to(ROOT)): sha256(p)
                                             for p in resources if p.is_file()}}
    # Sort the keys so the same setup gives the same hash regardless of dictionary order
    digest = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()
    return digest, signature


def prose_features(content):
    """Pull ordinary written text from one file for extract_features()

    Use paragraphs and list-item text to measure word count, readability, and
    requirement vocabulary. Add missing sentence endings to a copy of the
    prose for the main readability score.
    """
    # Set aside the opening metadata and split the Markdown body into elements the parser recognizes
    body, opening = strip_frontmatter(content)
    tokens = MD.parse(body)
    # Track when we're inside a table so its text stays out of the prose measurements
    paragraphs, table_depth = [], 0
    for i, token in enumerate(tokens):
        if token.type == 'table_open':
            table_depth += 1
        elif token.type == 'table_close':
            table_depth -= 1
        # Keep paragraph and list-item text with at least three word matches
        if token.type == 'inline' and i and tokens[i - 1].type == 'paragraph_open' and not table_depth:
            value = inline_text(token)
            if len(WORD.findall(value)) >= 3:
                paragraphs.append(value)
    plain = '\n\n'.join(paragraphs)
    # Give Textstat a sentence ending for fragments like "Run the setup script"
    # Keep plain as the version without added punctuation so we can compare the two scores
    punctuated = '\n\n'.join(p if re.search(r'[.!?]["\u201d\u2019\')\]]?$', p) else p + '.'
                              for p in paragraphs)
    words = textstat.lexicon_count(punctuated, removepunct=True)
    sentences = textstat.sentence_count(punctuated)
    # Files with too little prose stay in the sample and get a missing readability score
    eligible = words >= 100 and sentences >= 3
    # Count requirement expressions and total word matches to get a rate per 1,000 words
    vocabulary_n = token_n = 0
    for paragraph in paragraphs:
        words_in_paragraph = WORD.findall(paragraph.lower())
        token_n += len(words_in_paragraph)
        vocabulary_n += sum(w in {'must', 'should', 'never'} for w in words_in_paragraph)
        # Count "do not" once when the two words appear next to each other in the same paragraph
        vocabulary_n += sum(a == 'do' and b == 'not' for a, b in zip(words_in_paragraph, words_in_paragraph[1:]))
    # Use the counts from punctuated to decide whether to report either readability score
    return {
        'cleaned_prose': plain, 'prose_words': words, 'has_frontmatter_block': opening,
        'fk_sentence_count': sentences, 'alternate_sentence_count': textstat.sentence_count(plain),
        'fk_grade': float(textstat.flesch_kincaid_grade(punctuated)) if eligible else None,
        'fk_grade_no_added_punctuation': float(textstat.flesch_kincaid_grade(plain)) if eligible else None,
        'requirement_vocab_per1000': 1000 * vocabulary_n / token_n if token_n else None,
        'requirement_vocab_n': vocabulary_n, 'vocabulary_token_n': token_n,
        'has_table': any(t.type == 'table_open' for t in tokens),
    }


def extract_features(row):
    """Collect the measurements for one skill file

    Combine structure and prose measurements with file and description lengths.
    Keep the source identifiers alongside them. The cache and the extraction
    checks both use this function.
    """
    structural = structural_features(row['content'])
    prose = prose_features(row['content'])
    # Heading and list densities use nonblank lines outside literal blocks
    # Literal-block share also includes the nonblank content inside those blocks in its total
    outside = structural['outside_literal_nonblank_lines']
    denominator = structural['body_metric_nonblank_lines']
    # Use the dataset's description and ignore whitespace at its start and end
    description = row['description'].strip() if isinstance(row['description'], str) else ''
    # Keep the file identifiers and the month and repository needed for later comparisons
    result = {k: row[k] for k in ['file_sha', 'repo_full_name', 'path', 'month',
              'first_commit_at', 'last_commit_at', 'inclusion_probability'] if k in row}
    result.update(structural)
    result.update(prose)
    result.update({
        'measurement_version': VERSION,
        # Report a missing length for an empty description and count every character in the full file
        'description_chars': len(description) if description else None,
        'description_present': bool(description), 'raw_chars': len(row['content']),
        'frontmatter_valid': row['frontmatter_valid'] if row['frontmatter_valid'] in (0, 1) else None,
        # Convert counts to a rate per 100 outside-block lines when there are lines to divide by
        'heading_density': 100 * structural['heading_count'] / outside if outside else None,
        'bullet_density': 100 * structural['unordered_items'] / outside if outside else None,
        'numbered_density': 100 * structural['ordered_items'] / outside if outside else None,
        'literal_block_count': sum(structural['fence_labels'].values()),
        'fenced_share_pct': structural['fenced_share_pct'] if denominator else None,
        'labeled_code_share_pct': structural['labeled_code_share_pct'] if denominator else None,
    })
    return result


def smoke_check(source):
    """Run a quick extraction check before a regular analysis run

    Check short Markdown examples against expected values and compare a few
    files from the sample with their saved screening word counts. Stop if a
    check fails and save a summary when they pass.
    """
    # Build a short example where we can count headings, list items, and requirement phrases by hand
    content = ('---\nname: check\n---\n# Title\n\n## Step 1: Setup\n\n'
               '1. You MUST run this.\n   - You should not stop.\n2. Do not skip this.\n\n'
               '| A | B |\n|---|---|\n| must | never |\n\n'
               '```python\n# not a heading\nnever()\n```\n\nYou must never fail.\n')
    row = {'content': content, 'description': '  A description  ', 'frontmatter_valid': 1}
    f = extract_features(row)
    # Check the expected counts and make sure text inside the code block stays out of prose and headings
    assert f['heading_count'] == 2 and f['ordered_items'] == 2 and f['unordered_items'] == 1
    assert f['has_table'] and f['has_numbered_heading'] and f['literal_block_count'] == 1
    assert f['requirement_vocab_n'] == 5 and f['description_chars'] == 13
    assert 'never()' not in f['cleaned_prose'] and 'not a heading' not in f['heading_texts']
    # An empty fenced block counts as one block and has zero content lines to divide by
    empty = extract_features({'content': '```\n```\n', 'description': None, 'frontmatter_valid': None})
    assert empty['heading_density'] is None and empty['fenced_share_pct'] is None
    assert empty['description_chars'] is None and empty['literal_block_count'] == 1
    # Put the sample in a repeatable order for these checks by hashing each file's ID with a fixed string
    rank = lambda r: hashlib.sha256(('RQ1_MAIN_SMOKE_20261107|' + r['file_sha']).encode()).hexdigest()
    ordered = sorted(source, key=rank)
    # Take the first four files, up to four over 8,000 characters, and the longest file
    # Key by file hash so any file picked twice is checked once
    chosen = {r['file_sha']: r for r in ordered[:4]}
    chosen.update({r['file_sha']: r for r in [r for r in ordered if len(r['content']) > 8000][:4]})
    longest = max(source, key=lambda r: len(r['content']))
    chosen[longest['file_sha']] = longest
    examples = []
    for r in chosen.values():
        new = extract_features(r)
        # Confirm our word count matches screening and that code lines are a subset of literal lines
        assert new['prose_words'] == r['prose_words'], r['file_sha']
        assert 0 <= new['labeled_code_share_pct'] <= new['fenced_share_pct'] <= 100
        examples.append({k: new[k] for k in ['file_sha', 'month', 'raw_chars', 'prose_words',
                        'heading_count', 'literal_block_count', 'has_table', 'outside_literal_nonblank_lines']})
    # Record the real files checked so we can see which examples ran
    save_json(OUT / 'smoke_checks.json', {'syntax_checks_passed': True,
              'deterministic_source_cases': examples, 'longest_file_characters': len(longest['content'])})


def load_or_extract(source, *, cached_only=False):
    """Give the main analysis measurements for every file in the sample

    On a regular run, main() calls smoke_check() before calling this function.

    - feature_signature() identifies which cache matches the measurement setup
    - extract_features(row) measures a missing file by calling
      structural_features() for Markdown and prose_features() for written text
    - save_json() writes cache details or records an extraction error
    - sha256() hashes the finished cache file for the run record

    Save each new record so an interrupted run can resume. Return measurements
    in sample order along with cache details. With cached_only=True, require
    that every file already has a compatible record.
    """
    # Use the setup hash to find the folder and each file's hash to find its record inside
    digest, signature = feature_signature()
    folder = CACHE / digest[:16]
    cache_path = folder / 'features.jsonl'
    # Read saved measurements one line at a time and check that each file appears at most once
    cached = {}
    if cache_path.exists():
        with cache_path.open(encoding='utf-8') as stream:
            for line in stream:
                f = json.loads(line)
                assert f['file_sha'] not in cached
                cached[f['file_sha']] = f
    # Check that every saved record belongs to this sample
    # In cached-only mode, also require a saved record for every selected file
    source_ids = {r['file_sha'] for r in source}
    assert set(cached) <= source_ids
    if cached_only and set(cached) != source_ids:
        raise RuntimeError('Feature cache incomplete. Run the main analysis without --cached first.')
    reused = len(cached)
    folder.mkdir(parents=True, exist_ok=True)
    save_json(folder / 'signature.json', {'sha256': digest, **signature})
    # Walk the sample and add one new JSON line for each file missing from the cache
    with cache_path.open('a', encoding='utf-8') as stream:
        for i, row in enumerate(source, 1):
            if row['file_sha'] not in cached:
                try:
                    f = extract_features(row)
                    # Verify that feature extraction finds the same number of prose words as screening did
                    assert f['prose_words'] == row['prose_words'], 'cached English-screen word count differs'
                    f['feature_signature'] = digest
                    stream.write(json.dumps(f, ensure_ascii=False, allow_nan=False) + '\n')
                    # Flush Python's write buffer after each file so a later run can reuse completed records
                    stream.flush()
                    cached[row['file_sha']] = f
                except Exception as error:
                    # Save the file hash and error before stopping the analysis
                    save_json(folder / 'failure.json', {'file_sha': row['file_sha'], 'error': repr(error)})
                    raise
            if i % 1000 == 0:
                print(f'Features {i:,}/{len(source):,} (cache initially {reused:,})', flush=True)
    # Return measurements in the same order as the input sample, even when some came from the cache
    features = [cached[r['file_sha']] for r in source]
    assert all(f['feature_signature'] == digest for f in features)
    # Leave a small file pointing to the cache used for this run
    save_json(CACHE / 'current.json', {'signature': digest, 'path': str(cache_path.relative_to(ROOT))})
    return features, {'signature': digest, 'path': str(cache_path.relative_to(ROOT)),
                      'sha256': sha256(cache_path), 'reused_files': reused, 'new_files': len(source) - reused,
                      'provenance': signature}
