"""Check both locally rendered PDFs, including every reference target and page boundary."""
from pathlib import Path
import json
import re
import pymupdf

PAPER = Path(__file__).resolve().parents[1] / 'docs/paper'


def validate(path, expected_links, figures, english=False):
    with pymupdf.open(path) as doc:
        seen = {}
        images = 0
        for page in doc:
            text = page.get_text()
            if len(text) < 450 or any(s in text for s in ('\ufffd', '??')):
                raise ValueError(f'{path.name} p. {page.number+1}: sparse page or decoding error')
            if '\x00' in text:
                # CMEX10 left/right delimiters use slots 0/1. Adjacent binomials can share one span.
                spans = [s for block in page.get_text('dict')['blocks'] for line in block.get('lines',[])
                         for s in line['spans'] if '\x00' in s['text']]
                if not spans or any(s['font']!='CMEX10' or s['text'] not in ('\x00','\x01\x00') for s in spans):
                    raise ValueError(f'Unexpected null character on page {page.number+1}')
            for block in page.get_text('blocks'):
                if not page.rect.contains(pymupdf.Rect(*block[:4])):
                    raise ValueError(f'{path.name} p. {page.number+1}: overflowing block {block[:4]}')
            for link in page.get_links():
                if 'uri' in link:
                    seen[link['uri']] = True
                if 'page' in link and not 0 <= link['page'] < len(doc):
                    raise ValueError('Unresolved page target')
            images += len(page.get_images())
        if images != figures or list(seen) != list(dict.fromkeys(expected_links)):
            raise ValueError(f'{path.name}: image count, links or link order changed')
        toc = doc.get_toc()
        if english:
            if not doc[9].get_text().strip().startswith('References') or 'Limitations and conclusion' not in doc[8].get_text():
                raise ValueError('English body page count or final section')
        elif [row[2] for row in toc] != list(range(1, len(doc)+1)):
            raise ValueError('Chinese bookmarks')
        print(path.name, len(doc), 'pages,', images, 'figures,', len(seen), 'unique URLs,', len(toc), 'bookmarks')


if __name__ == '__main__':
    refs = json.loads((PAPER/'references.json').read_bytes())
    validate(PAPER/'manuscript.pdf', [r['url'] for r in refs], 8)
    tex = (PAPER/'en/main.tex').read_text(encoding='utf8')
    bib = (PAPER/'en/references.tex').read_text(encoding='utf8')
    urls = re.findall(r'\\href\{(https://[^}]+)\}',tex.replace(r'\input{references.tex}',bib))
    validate(PAPER/'en/main.pdf', urls, 6, english=True)
