"""Extract the references cited by the English manuscript in order of first use."""
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]/'docs/paper'
EN = ROOT/'en'


def bibliography():
    all_refs = json.loads((ROOT/'references.json').read_bytes())
    source = (EN/'main.tex').read_text(encoding='utf8')
    keys = list(dict.fromkeys(key for match in re.findall(r'\\cite\{(.*?)\}',source) for key in match.split(',')))
    def escape(s):
        return (s.replace('&',r'\&').replace('_',r'\_').replace('%',r'\%')
                .replace('τ²',r'$\tau^2$').replace('τ',r'$\tau$').replace('–','--'))
    lines = [r'\begin{thebibliography}{99}']
    for key in keys:
        if not re.fullmatch('r[1-9][0-9]*',key):
            raise ValueError(key)
        entry = all_refs[int(key[1:])-1]
        venue = entry['venue']
        if venue=='arXiv':
            venue += ' ' + entry['url'].split('/abs/')[-1]
        lines.append(r'\bibitem{'+key+'} '+escape(entry['author'])+' ('+str(entry['year'])+
                     r'). \href{'+entry['url']+'}{'+escape(entry['title'])+r'}. \emph{'+escape(venue)+'}.')
    lines.append(r'\end{thebibliography}')
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    (EN/'references.tex').write_text(bibliography(),encoding='utf8',newline='\n')
