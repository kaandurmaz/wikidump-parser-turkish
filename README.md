# wikidump-parser

Parses a Turkish Wikipedia `.xml.bz2` dump into plain text suitable for LLM training.

## What it does

- Streams the compressed dump without fully decompressing it into memory
- Skips redirects, disambiguation pages, and namespace pages (categories, templates, etc.)
- Strips all Wikitext markup: templates, tables, HTML tags, external links, image params
- Drops articles shorter than 200 characters (configurable via `MIN_ARTICLE_LENGTH`)
- Writes one article per double-newline-separated block to the output file

## Usage

```bash
python parse_wiki.py <input.xml.bz2> <output.txt> [char_limit]
```

| Argument | Description |
|---|---|
| `input.xml.bz2` | Path to the Wikipedia dump file |
| `output.txt` | Path for the plain-text output |
| `char_limit` | Optional — stop after this many uncompressed characters (useful for testing) |

**Example — full parse:**
```bash
python parse_wiki.py trwiki-latest-pages-articles.xml.bz2 output.txt
```

**Example — quick test run (first ~50 MB):**
```bash
python parse_wiki.py trwiki-latest-pages-articles.xml.bz2 output.txt 50000000
```

## Tested with

- `trwiki-latest-pages-articles.xml.bz2` — 01 Apr 2026 16:52

## Requirements

Python 3.8+ — no third-party dependencies (uses only `bz2`, `xml.etree.ElementTree`, and `re` from the standard library).
