import bz2
import xml.etree.ElementTree as ET
import re
import sys

# Minimum character count for an article to be included in the output.
# Short stubs are generally not useful for language model training.
MIN_ARTICLE_LENGTH = 200


def clean_wikitext(text):
    """Clean Wikipedia markup and return plain text suitable for LLM training."""
    if not text:
        return ""

    # ── Remove structural wiki markup ──────────────────────────────────

    # XML/HTML comments
    text = re.sub(r'<!--.*?-->', '', text, flags=re.DOTALL)

    # Paired tags: <ref>…</ref>, <math>…</math>, <gallery>…</gallery>, etc.
    paired_tags = (
        'ref', 'math', 'gallery', 'source', 'code',
        'syntaxhighlight', 'nowiki', 'score', 'timeline',
        'imagemap', 'poem', 'hiero', 'chem', 'mapframe',
        'maplink', 'categorytree', 'inputbox', 'section',
    )
    for tag in paired_tags:
        text = re.sub(
            rf'<{tag}[^>]*>.*?</{tag}>',
            '', text, flags=re.DOTALL | re.IGNORECASE,
        )

    # Self-closing tags like <ref name="x" /> or <br /> or <br>
    text = re.sub(r'<[^>]+/>', '', text)

    # ── Remove remaining HTML tags (opening and closing) ─────────────
    text = re.sub(r'</?\w[^>]*>', '', text)

    # ── Remove templates {{…}} (handle up to 5 levels of nesting) ─────
    for _ in range(5):
        text = re.sub(r'\{\{[^{}]*\}\}', '', text, flags=re.DOTALL)

    # ── Remove tables {|…|} ──────────────────────────────────────────
    for _ in range(3):
        text = re.sub(r'\{\|[^{}]*\|\}', '', text, flags=re.DOTALL)

    # Remove table row/cell markers that survived
    text = re.sub(r'^\s*\|\-.*$', '', text, flags=re.MULTILINE)     # |- row separators
    text = re.sub(r'^\s*[|!].*=\s*"[^"]*".*$', '', text, flags=re.MULTILINE)  # | style="" cells
    text = re.sub(r'^\s*\|\+.*$', '', text, flags=re.MULTILINE)     # |+ table caption

    # ── Remove leftover template/table parameter lines ───────────────
    text = re.sub(r'^\s*\|[\s]*\w[\s]*=.*$', '', text, flags=re.MULTILINE)

    # ── Remove category / file / image links ─────────────────────────
    # Handle nested brackets in file/image links (up to 2 levels)
    for _ in range(2):
        text = re.sub(
            r'\[\[(?:Kategori|Category|Dosya|File|Resim|Image|Vikipedi|Wikipedia|Şablon|Template|Modül|Module|MediaWiki|Yardım|Help|Portal):[^\[\]]*(?:\[\[[^\[\]]*\]\][^\[\]]*)*\]\]',
            '', text, flags=re.IGNORECASE,
        )

    # ── Simplify internal links (loop for nested links) ──────────────
    # [[Target|Displayed Text]] → Displayed Text
    # [[Link text]] → Link text
    for _ in range(3):
        new_text = re.sub(r'\[\[(?:[^|\]]*\|)?([^\[\]]+)\]\]', r'\1', text)
        if new_text == text:
            break
        text = new_text

    # Strip any remaining stray [[ or ]]
    text = text.replace('[[', '').replace(']]', '')

    # ── Simplify / remove external links ─────────────────────────────
    # [http://... Displayed Text] → Displayed Text
    text = re.sub(r'\[https?://[^\s\]]+ ([^\]]+)\]', r'\1', text)
    # [http://...] (no display text) → remove entirely
    text = re.sub(r'\[https?://[^\]]*\]', '', text)

    # ── Remove bare URLs ─────────────────────────────────────────────
    text = re.sub(r'https?://[^\s\]\)]+', '', text)

    # ── Remove bold / italic markup ──────────────────────────────────
    text = re.sub(r"'{2,5}", '', text)

    # ── Convert headings to plain text (lenient: mismatched = counts) ─
    text = re.sub(r'^=+\s*(.*?)\s*=+$', r'\1', text, flags=re.MULTILINE)

    # ── Remove list / indent markers at line start (including indented) ─
    text = re.sub(r'^\s*[*#:;]+\s?', '', text, flags=re.MULTILINE)

    # ── Remove leftover image sizing / alignment params ──────────────
    text = re.sub(r'(?:thumb|thumbnail|frame|frameless|border)\|', '', text, flags=re.IGNORECASE)
    text = re.sub(r'\d+(?:x\d+)?px\|?', '', text)
    text = re.sub(r'(?:right|left|center|centre|none|upright(?:=[0-9.]+)?)\|', '', text, flags=re.IGNORECASE)

    # ── Remove remaining HTML entities ───────────────────────────────
    text = re.sub(r'&nbsp;', ' ', text)
    text = re.sub(r'&[a-zA-Z]+;', '', text)
    text = re.sub(r'&#\d+;', '', text)

    # ── Remove magic words / behaviour switches ──────────────────────
    text = re.sub(r'__[A-Z]+__', '', text)

    # ── Remove zero-width / invisible Unicode characters ─────────────
    text = re.sub(r'[\u200b\u200c\u200d\u200e\u200f\ufeff]', '', text)

    # ── Strip leftover {{ }} braces ──────────────────────────────────
    text = text.replace('{{', '').replace('}}', '')

    # ── Final whitespace cleanup ─────────────────────────────────────
    # Collapse multiple spaces on a line into one
    text = re.sub(r'[ \t]+', ' ', text)
    # Remove leading/trailing space from each line
    text = re.sub(r'^ +| +$', '', text, flags=re.MULTILINE)
    # Collapse 3+ newlines into 2
    text = re.sub(r'\n{3,}', '\n\n', text)
    # Remove lines that are only whitespace / punctuation leftovers
    text = re.sub(r'^\s*[|!\-}{]+\s*$', '', text, flags=re.MULTILINE)
    # Final collapse again after removing junk lines
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()


# ── Redirect & disambiguation detection ─────────────────────────────
_REDIRECT_RE = re.compile(r'^\s*#(?:YÖNLENDİRME|REDIRECT)\s*\[\[', re.IGNORECASE)
_DISAMBIG_RE = re.compile(
    r'\{\{\s*(?:anlam ayrımı|ayrım|disambig|harf dizini)',
    re.IGNORECASE,
)


def is_skippable(title_text, wikitext):
    """Return True if this page should be excluded from training data."""
    # Namespace pages (Kategori:, Şablon:, Wikipedia:, etc.)
    if ':' in (title_text or ''):
        return True
    # Redirects
    if _REDIRECT_RE.match(wikitext or ''):
        return True
    # Disambiguation pages
    if _DISAMBIG_RE.search(wikitext or ''):
        return True
    return False


class LimitedReader:
    """Wraps a file object and raises StopIteration after char_limit characters."""

    def __init__(self, fileobj, char_limit):
        self._file = fileobj
        self._remaining = char_limit

    def read(self, size=-1):
        if self._remaining <= 0:
            return ''
        if size < 0:
            size = self._remaining
        size = min(size, self._remaining)
        data = self._file.read(size)
        self._remaining -= len(data)
        return data


def parse_dump(input_file, output_file, char_limit=None):
    """Parse a Turkish Wikipedia bz2 dump and write plain text for LLM training."""
    print(f"Starting to parse: {input_file}")
    print(f"Output format: plain text")
    print(f"Minimum article length: {MIN_ARTICLE_LENGTH} characters")
    if char_limit:
        print(f"Character limit: {char_limit:,} chars (test mode)")

    count: int = 0
    skipped: int = 0

    with bz2.open(input_file, 'rt', encoding='utf-8') as f_in, \
         open(output_file, 'w', encoding='utf-8') as f_out:

        source = LimitedReader(f_in, char_limit) if char_limit else f_in
        context = ET.iterparse(source, events=('end',))

        def strip_ns(t):
            return t.split('}', 1)[1] if '}' in t else t

        try:
            for event, elem in context:
                if strip_ns(elem.tag) != 'page':
                    continue

                title_elem = elem.find('.//{*}title')
                title_text = (title_elem.text or '') if title_elem is not None else ''

                text_node = elem.find('.//{*}revision/{*}text')
                wikitext = text_node.text if text_node is not None else ''

                # Skip non-article pages
                if is_skippable(title_text, wikitext):
                    skipped += 1
                    elem.clear()
                    continue

                if wikitext:
                    plain_text = clean_wikitext(wikitext)

                    if len(plain_text) >= MIN_ARTICLE_LENGTH:
                        f_out.write(plain_text + '\n\n')
                        count = int(count) + 1

                        if count % 5000 == 0:
                            print(f"  ✓ {count:,} articles written, {skipped:,} skipped ...")
                    else:
                        skipped += 1
                else:
                    skipped += 1

                # Free memory
                elem.clear()
        except ET.ParseError:
            # LimitedReader truncates XML mid-stream; this is expected
            if char_limit:
                print(f"  (reached character limit, stopping parse)")

    print(f"\nDone!  {count:,} articles written to {output_file}")
    print(f"       {skipped:,} pages skipped (namespaces, redirects, stubs, disambig)")


if __name__ == '__main__':
    input_bz2 = ''
    output_file = ''
    char_limit = None

    if len(sys.argv) > 1:
        input_bz2 = sys.argv[1]
    if len(sys.argv) > 2:
        output_file = sys.argv[2]
    if len(sys.argv) > 3:
        char_limit = int(sys.argv[3])

    parse_dump(input_bz2, output_file, char_limit)
