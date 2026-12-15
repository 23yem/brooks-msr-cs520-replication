"""Measure headings, lists, and literal blocks in a skill file

rq1_main_features.py calls structural_features() and combines its output
with measurements for description length, prose, and readability
"""
import re
from collections import Counter

from rq1_text import CODE_LABELS, FAMILIES, MD, strip_frontmatter

VERSION = 'rq1_extraction_v2'


def heading_text(inline):
    """Read the visible words in a heading, including inline code and link labels"""
    pieces = []
    for child in inline.children or []:
        if child.type in ('text', 'code_inline'):
            pieces.append(child.content)
        elif child.type in ('softbreak', 'hardbreak'):
            pieces.append(' ')
    # Join the pieces before tidying spaces so inline formatting does not split a word
    return ' '.join(''.join(pieces).split())


def structural_features(content):
    """Measure headings, lists, and literal blocks in the Markdown body"""
    body, _ = strip_frontmatter(content or '')
    tokens = MD.parse(body)
    # Use the same line numbering as the parser for Windows and Unix line endings
    # Keep other Unicode line separators inside the original line
    lines = body.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    list_stack = []
    ordered = unordered = 0
    headings, levels = [], []
    covered = set()
    literal_n = labeled_n = 0
    labels = Counter()
    for i, token in enumerate(tokens):
        if token.type in ('ordered_list_open', 'bullet_list_open'):
            list_stack.append(token.type)
        elif token.type in ('ordered_list_close', 'bullet_list_close'):
            list_stack.pop()
        elif token.type == 'list_item_open':
            # The closest enclosing list determines whether this item is numbered or bulleted
            if list_stack[-1] == 'ordered_list_open':
                ordered += 1
            else:
                unordered += 1
        elif token.type == 'heading_open':
            # The parser puts the heading's text in the next token
            headings.append(heading_text(tokens[i + 1]))
            levels.append(int(token.tag[1:]))
        elif token.type in ('fence', 'code_block'):
            # Remove the block's entire source span from the outside-line count
            if token.map is None:
                raise ValueError('Literal block has no source map')
            start, end = token.map
            covered.update(range(start, end))
            # Count nonblank block content lines after the parser strips fences and container markers
            n = sum(bool(line.strip()) for line in token.content.split('\n'))
            literal_n += n
            label = token.info.strip().split()[0].lower() if token.info.strip() else '(unlabeled)'
            labels[label] += 1
            # Count indented blocks and fences with a recognized language label as code
            if label in CODE_LABELS or token.type == 'code_block':
                labeled_n += n
    # For block share, count nonblank lines outside blocks plus nonblank block content
    outside_n = sum(bool(line.strip()) for i, line in enumerate(lines) if i not in covered)
    denominator = outside_n + literal_n

    # The similarity measures use headings at H2 and below
    normalized = []
    for text, level in zip(headings, levels):
        if level < 2:
            continue
        # Strip punctuation and leading step numbers so variations of a heading can match
        text = ' '.join(re.sub(r'[^\w\s]', ' ', text.lower()).split())
        text = re.sub(r'^\s*(?:step|phase)?\s*\d+[.):\s-]*', '', text).strip()
        if text:
            normalized.append(text)
    families = sorted(key for key, pattern in FAMILIES.items()
                      if any(re.search(pattern, text, re.I) for text in normalized))
    return {
        'extractor_version': VERSION, 'heading_texts': headings,
        'heading_count': len(headings), 'max_heading_depth': max(levels, default=0),
        'heading_density': 100 * len(headings) / max(outside_n, 1),
        'ordered_items': ordered, 'unordered_items': unordered,
        'has_ordered_list': ordered > 0,
        'has_numbered_heading': any(re.match(r'^\s*(?:(?:step|phase)\s+)?\d+[.):\s]', h, re.I) for h in headings),
        'has_example_heading': any(re.search(r'\b(examples?|samples?|demonstrations?)\b', h, re.I) for h in headings),
        'normalized_headings': sorted(set(normalized)), 'section_families': families,
        'fenced_share_pct': 100 * literal_n / max(denominator, 1),
        'labeled_code_share_pct': 100 * labeled_n / max(denominator, 1),
        'fence_labels': dict(labels),
        'literal_nonblank_lines': literal_n,
        'outside_literal_nonblank_lines': outside_n,
        'body_metric_nonblank_lines': denominator,
    }
