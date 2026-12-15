"""Shared helpers for reading skill files and screening their prose for English

The screening script calls extract() to decide which files pass
The main analysis reuses the Markdown parser, text helpers, and the
keyword lists for section roles and code labels
"""
import os
import re
from pathlib import Path

# 1. Set up the shared tools
# Point Textstat to the bundled pronunciation dictionary before importing it
os.environ['NLTK_DATA'] = str(Path(__file__).resolve().parents[1] / '.nltk_data')

from langdetect import DetectorFactory, detect_langs
from markdown_it import MarkdownIt
from textstat import textstat

# Fix the detector seed so screening the same text gives a repeatable result
DetectorFactory.seed = 20261029
textstat.set_lang('en_US')
MD = MarkdownIt('commonmark').enable('table')
# Match heading words to section roles and recognize labels on fenced blocks
FAMILIES = {
    'purpose': r'\b(overview|introduction|purpose|objective|goals?)\b',
    'applicability': r'\b(when.*(?:use|apply)|triggers?)\b',
    'procedure': r'\b(workflow|steps?|phases?|process|methodology|instructions|execution|procedure|scaffolding|pipeline)\b',
    'constraints': r'\b(rules?|constraints?|anti.patterns?|common mistakes|avoid)\b',
    'examples': r'\b(examples?|samples?|demonstrations?)\b',
    'verification': r'\b(tests?|testing|validation|verification|quality|checkpoints?|success metrics)\b',
    'setup': r'\b(installation|prerequisites?|setup|dependencies|compatibility|environments?)\b',
    'references': r'\b(references?|resources?|related|see also)\b',
}
CODE_LABELS = set('python py javascript js typescript ts tsx jsx bash sh shell powershell ps1 '
                  'sql css scss html vue rust rs go java c cpp csharp cs ruby rb php '
                  'clojure clj kotlin swift r dockerfile makefile toml yaml yml json jsonc'.split())


# 2. Separate the opening metadata
def strip_frontmatter(text):
    """Return the text after opening metadata and whether a block was found"""
    lines = text.splitlines()
    if lines and lines[0].strip() == '---':
        for i in range(1, len(lines)):
            if lines[i].strip() in ('---', '...'):
                return '\n'.join(lines[i + 1:]), True
    return text, False


# 3. Pull the prose out of formatted text
def inline_text(token):
    """Collect plain text from an inline Markdown token and remove URLs"""
    pieces = []
    for child in token.children or []:
        if child.type == 'text':
            pieces.append(child.content)
        elif child.type in ('softbreak', 'hardbreak'):
            pieces.append(' ')
    value = ' '.join(pieces)
    # Drop URLs before collapsing extra whitespace
    value = re.sub(r'https?://\S+|www\.\S+', ' ', value)
    return ' '.join(value.split())


def extract(row):
    """Screen one skill file and return its language decision and supporting measurements"""
    # 4. Collect prose from the file
    body, _ = strip_frontmatter(row['content'] or '')
    tokens = MD.parse(body)
    prose = []
    table_depth = 0
    for i, token in enumerate(tokens):
        if token.type == 'table_open':
            table_depth += 1
        elif token.type == 'table_close':
            table_depth -= 1
        # Keep paragraph and list-item prose outside tables, skipping very short fragments
        if token.type == 'inline' and i and tokens[i - 1].type == 'paragraph_open' and not table_depth:
            value = inline_text(token)
            if len(re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", value)) >= 3:
                prose.append(value)

    # 5. Decide whether the prose passes the English screen
    # Add sentence endings for Textstat while keeping the original prose for language detection
    plain = '\n\n'.join(prose)
    punctuated = '\n\n'.join(p if re.search(r'[.!?]["\u201d\u2019\')\]]?$', p) else p + '.' for p in prose)
    words = textstat.lexicon_count(punctuated, removepunct=True)
    # Try language detection only when the cleaned prose is long enough
    candidates = []
    try:
        if words >= 20 and len(plain) >= 100:
            candidates = detect_langs(plain[:20000])
    except Exception:
        pass
    best = candidates[0] if candidates else None
    language = best.lang if best else 'unknown_short_or_failed'
    probability = float(best.prob) if best else 0.0
    # Use only letters when calculating the fraction outside the Latin alphabet
    letters = [ch for ch in plain if ch.isalpha()]
    nonlatin_fraction = sum(not ('a' <= ch.lower() <= 'z' or '\u00c0' <= ch <= '\u024f')
                            for ch in letters) / max(len(letters), 1)
    english = language == 'en' and probability >= .90 and nonlatin_fraction <= .02
    return {'english_eligible': english, 'detected_language': language,
            'language_probability': probability,
            'nonlatin_letter_fraction': nonlatin_fraction, 'prose_words': words}
