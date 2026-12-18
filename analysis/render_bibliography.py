"""Build a UTF-8 BibTeX library from the same ordered metadata as both papers."""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1] / 'docs/paper'


def author_name(name):
    # Preserve unspaced Chinese names and the uppercase compound surname.
    if ' ' not in name:
        return '{' + name + '}'
    if name.endswith(' Van Horn'):
        return 'Van Horn, ' + name.removesuffix(' Van Horn')
    return name


def library(refs):
    entries = []
    for index, ref in enumerate(refs, 1):
        names = ref['authors']
        if not names or not ref['author'].startswith(names[0]) or any(
                not name.strip() or 'et al.' in name or ' and ' in name for name in names):
            raise ValueError(f'Incomplete author list r{index}')
        if sum(k in ref for k in ('journal', 'booktitle')) != int(ref['venue'] != 'arXiv'):
            raise ValueError(f'Publication type r{index}')
        kind = 'article' if 'journal' in ref else 'inproceedings' if 'booktitle' in ref else 'misc'
        title = ref['title'].replace('τ²', r'$\tau^{2}$').replace('τ', r'$\tau$')
        fields = {'author': ' and '.join(map(author_name, names)), 'title': '{' + title + '}',
                  'year': ref['year']}
        for key in ('journal', 'booktitle', 'series', 'volume', 'number', 'pages', 'doi'):
            if key in ref:
                fields[key] = ref[key]
        if 'arxiv_version' in ref:
            version = ref['arxiv_version']
            if type(version) is not int or version < 1 or '/abs/' not in ref['url']:
                raise ValueError(f'arXiv version r{index}')
            fields.update(archivePrefix='arXiv', eprint=ref['url'].split('/abs/')[1] + 'v' + str(version))
            if kind == 'misc':
                fields['howpublished'] = 'arXiv:' + fields['eprint']
        if 'doi' in fields and not re.fullmatch(r'10\.\d{4,9}/\S+', fields['doi']):
            raise ValueError(f'DOI r{index}')
        fields['url'] = ref['url']
        content = ',\n'.join(f'  {key} = {{{value}}}' for key, value in fields.items())
        entries.append('@' + kind + '{r' + str(index) + ',\n' + content + '\n}')
    return '\n\n'.join(entries) + '\n'


if __name__ == '__main__':
    references = json.loads((ROOT / 'references.json').read_bytes())
    (ROOT / 'references.bib').write_text(library(references), encoding='utf8', newline='\n')
