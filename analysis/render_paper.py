"""Render the Markdown draft and linked bibliography. Windows TTC fonts, A4."""
from pathlib import Path
from functools import lru_cache
from itertools import groupby
import json
import re
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import ImageReader

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / 'docs/paper'
FONTS = Path('C:/Windows/Fonts')
for family, source in [('song','simsun.ttc'),('cn','msyh.ttc'),('bold','msyhbd.ttc'),
                       ('roman','times.ttf'),('latin','cambria.ttc'),('eng','arial.ttf')]:
    fm.registerFont(TTFont(family, str(FONTS / source)))
W, H = A4
LEFT = 58
WIDTH = W - 2*LEFT
INK, NAVY, TEAL, MUTED, LINE = '#172837', '#132f48', '#006d67', '#526978', '#c6d4da'
source = (PAPER / 'manuscript.md').read_text(encoding='utf8')
pages = [s.strip() for s in source.split('<!-- page -->')]
refs = json.loads((PAPER / 'references.json').read_bytes())
doc = Canvas(str(PAPER / 'manuscript.pdf'), pagesize=A4, invariant=True)
doc.setTitle('单条纠错何以改变冠军 · 多轮智能体配置选择中的复核、重跑与停止条件')
doc.setAuthor('Meta-Tuning Engine')


def fill(color):
    doc.setFillColor(HexColor(color))


def rule(y, color=LINE, width=.55):
    doc.setStrokeColor(HexColor(color))
    doc.setLineWidth(width)
    doc.line(LEFT, y, W-LEFT, y)


def text(x, y, value, size=10, font='cn', color=INK, align='left'):
    fill(color)
    doc.setFont(font, size)
    {'left':doc.drawString, 'right':doc.drawRightString, 'center':doc.drawCentredString}[align](x, y, value)


@lru_cache(None)
def face(ch, family):
    first = 'roman' if family == 'song' and ord(ch) < 0x3000 else family
    for name in [first, family, 'latin', 'cn']:
        if ord(ch) in fm.getFont(name).face.charWidths:
            return name
    raise ValueError(f'No glyph for {ch}')


def runs(value, family):
    for name, group in groupby(value, key=lambda c: face(c, family)):
        yield name, ''.join(group)


def width(value, size, family):
    return sum(fm.stringWidth(s, name, size) for name, s in runs(value, family))


def wrap(value, avail, size, family):
    line, length = '', 0
    for token in re.findall(r'[A-Za-z0-9À-ÿᵢᵣⱼ]+(?:[.%-][A-Za-z0-9À-ÿ]+)*%?|.', value):
        extra = width(token,size,family)
        if length + extra > avail and line:
            if token in '。，、！？：；）］》」”】,.):]%' or line[-1] in '《「（“【([':
                last = re.search(r'[A-Za-z0-9À-ÿ]+(?:[.%-][A-Za-z0-9À-ÿ]+)*%?$', line)
                split = -len(last[0]) if last else -1
                while len(line) > -split and line[split] in '。，、！？：；）］》」”】,.):]%':
                    split -= 1
                yield line[:split].rstrip()
                line = line[split:] + token
            else:
                yield line.rstrip()
                line = token.lstrip()
            length = width(line, size, family)
        else:
            line += token
            length += extra
    if line:
        yield line.rstrip()


def paragraph(x, y, value, avail, size, leading, family, color, draw):
    for value_line in wrap(value, avail, size, family):
        pos = x
        for name, segment in runs(value_line, family):
            if draw:
                text(pos, y, segment, size, name, color)
            pos += fm.stringWidth(segment, name, size)
        if pos > x + avail + 2:
            raise ValueError('Overflow ' + value_line)
        y -= leading
    return y


def table(lines, y, scale, draw):
    cells = [[v.strip() for v in s.strip('|').split('|')] for s in lines if '---' not in s]
    n = len(cells[0])
    widths = [max(width(r[i], 9.3, 'cn') for r in cells)+11 for i in range(n)]
    if sum(widths)>WIDTH:
        widths = [w*WIDTH/sum(widths) for w in widths]
    else:
        widths[0] += (WIDTH-sum(widths))*.48
        slack = (WIDTH-sum(widths))/(n-1)
        widths = [widths[0]]+[w+slack for w in widths[1:]]
    h = 19.5*scale
    if draw:
        rule(y+9, NAVY, .9)
        for j, row in enumerate(cells):
            if not j or j%2==0:
                fill('#e4eeef' if not j else '#f4f7f8')
                doc.rect(LEFT, y+9-(j+1)*h, WIDTH, h, stroke=0, fill=1)
            x=LEFT
            for i, v in enumerate(row):
                size = 9.4 if j else 9.2
                family='cn' if j else 'bold'
                while width(v, size, family)>widths[i]-9:
                    size -= .1
                if size < 7.8:
                    raise ValueError('Table overflow ' + v)
                text(x+5 if i==0 else x+widths[i]-5, y+9-(j+.5)*h-3.3, v, size, family,
                     INK if j else NAVY, 'left' if i==0 else 'right')
                x += widths[i]
        rule(y+9-len(cells)*h, NAVY, .7)
    return y-len(cells)*h-12


def content(page, scale=1, draw=False):
    y=H-85
    size=11.35*scale
    leading=19.5*scale
    for block in page.split('\n\n'):
        block=block.strip().replace('**','')
        if not block:
            continue
        if block.startswith('# '):
            y-=12
            if draw:
                text(LEFT, y, block[2:], 23, 'bold', NAVY)
            y-=32
        elif block.startswith('## '):
            if draw:
                text(LEFT, y, block[3:], 15.3, 'cn', TEAL)
            y-=25
        elif block.startswith('### '):
            if draw:
                text(LEFT, y, block[4:], 16.5, 'bold', NAVY)
            y-=30*scale
        elif block.startswith('#### '):
            if draw:
                text(LEFT, y, block[5:], 12.5, 'bold', TEAL)
            y-=23*scale
        elif block.startswith('|'):
            y=table(block.splitlines(), y, scale, draw)
        elif block.startswith('!['):
            img=ImageReader(str(PAPER / block.split('](')[1].rstrip(')')))
            w,h=img.getSize()
            ht=WIDTH*h/w
            if draw:
                doc.drawImage(img, LEFT, y+9-ht, width=WIDTH, height=ht)
            y-=ht+9
        elif block.startswith('> '):
            y2=paragraph(LEFT+12,y,block[2:],WIDTH-19,10.65*scale,18*scale,'cn',TEAL,draw)
            if draw:
                fill(TEAL)
                doc.rect(LEFT,y2+10,2.1,y-y2+3,stroke=0,fill=1)
            y=y2-6
        elif block.startswith('- '):
            for item in block.splitlines():
                if draw:
                    text(LEFT,y,'•',11,'cn',TEAL)
                y=paragraph(LEFT+13,y,item[2:],WIDTH-13,size,leading,'song',INK,draw)-6*scale
        elif block.startswith(('表 ', '图 ', '关键词','研究初稿')):
            y=paragraph(LEFT,y,block,WIDTH,9.55*scale,15*scale,'cn',MUTED,draw)-7*scale
        elif block.startswith('['):
            n=int(block.split(']')[0][1:])
            entry=refs[n-1]
            venue = ('arXiv ' + entry['url'].split('/abs/')[-1]) if entry['venue'] == 'arXiv' else entry['venue']
            value=f"{entry['author']} ({entry['year']}). {entry['title']}. {venue}."
            if entry['url'] not in block or entry['title'] not in block:
                raise ValueError('Citation drift')
            if draw:
                text(LEFT,y,f'[{n}]',9.5,'eng',TEAL)
            y2=paragraph(LEFT+29,y,value,WIDTH-29,10.6*scale,13.9*scale,'song',NAVY,draw)
            if draw:
                doc.linkURL(entry['url'], (LEFT, y2+10, LEFT+WIDTH, y+10), relative=0)
            y=y2-8*scale
        else:
            y=paragraph(LEFT,y,block,WIDTH,size,leading,'song',INK,draw)-8*scale
    return y


for number,page in enumerate(pages,1):
    text(LEFT,H-42,'META-TUNING ENGINE',8.8,'eng',TEAL)
    text(W-LEFT,H-42,'智能体评测与选择   /   研究初稿',8.8,'cn',MUTED,'right')
    rule(H-54)
    rule(51)
    text(LEFT,33,'2026.12.18    /    研究资料 · 开发数据与历史回放',8.4,'cn',MUTED)
    text(W-LEFT,33,f'{number:02d}   /   {len(pages):02d}',8.8,'eng',NAVY,'right')
    heading=next((l.strip('# ') for l in page.splitlines() if l.startswith('#')), '附录')
    doc.bookmarkPage(str(number))
    doc.addOutlineEntry(heading,str(number))
    scale = 1.06
    while content(page, scale)<60 and scale>.83:
        scale=round(scale-.01,2)
    leftover=content(page,scale,True)
    print(number,scale,round(leftover))
    if leftover<58:
        raise ValueError('Page overflow')
    doc.showPage()
doc.save()
