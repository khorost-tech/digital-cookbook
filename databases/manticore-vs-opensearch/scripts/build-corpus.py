"""Сборка реального корпуса: абзацы статей khorost.tech, вышедших не позже CUTOFF, без черновиков.

    python3 scripts/build-corpus.py <путь к site/content>    → dataset/sentences.txt.gz

Убираются frontmatter, код, таблицы, шорткоды и разметка ссылок. Файл закоммичен: стенду исходники сайта не нужны.
"""
import gzip
import re
import sys
from pathlib import Path

CUTOFF = '2026-10-31'
root = Path(sys.argv[1])
out = set()
articles = 0
for p in sorted(root.rglob('*.md')):
    t = p.read_text(errors='ignore')
    m = re.match(r'---\n(.*?)\n---\n(.*)', t, re.S)
    if not m or re.search(r'^draft:\s*true', m.group(1), re.M):
        continue
    d = re.search(r'^date:\s*"?(\d{4}-\d\d-\d\d)', m.group(1), re.M)
    if not d or d.group(1) > CUTOFF:
        continue
    articles += 1
    body = re.sub(r'```.*?```|\{\{<.*?>\}\}|<!--.*?-->|<[^>]+>', ' ', m.group(2), flags=re.S)
    body = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', body)
    for line in body.split('\n'):
        if line.startswith(('|', '#', '    ', '---')):
            continue
        line = re.sub(r'[*`_>]+', '', line).strip(' -\t')
        for s in re.split(r'(?<=[.!?])\s+', line):
            if len(s.split()) >= 5 and re.search('[а-яё]', s, re.I):
                out.add(s.strip())
Path('dataset').mkdir(exist_ok=True)
with gzip.GzipFile('dataset/sentences.txt.gz', 'wb', mtime=0) as f:
    f.write('\n'.join(sorted(out)).encode() + b'\n')
print(articles, 'статей,', len(out), 'предложений')
