#!/usr/bin/env python3
"""Словарь для te-engine: префиксное дерево слов и пары слов.

build-dict.py ru out.opk sentences.tsv.bz2 freq.txt words.dic-ok
  sentences  Tatoeba, <lang>_sentences.tsv.bz2 (CC BY 2.0 FR)
  freq       FrequencyWords 2018 <lang>_full.txt (CC BY-SA 4.0)
  ok         слова из freq, прошедшие hunspell (по одному в строке, регистр важен)
Каждое двадцатое предложение (id % 20 == 0) не берётся: на них идёт проверка.
"""
import bz2, collections, math, re, sys
from array import array

lang, out, sent, freq, ok = sys.argv[1:]
LET = {'ru': 'а-яё', 'en': 'a-z'}[lang]
TOK = re.compile(rf"[{LET}]+(?:['-][{LET}]+)*", re.I)
MAXW = {'ru': 250000, 'en': 120000}[lang]

uni, case, big = collections.Counter(), collections.defaultdict(collections.Counter), collections.Counter()
start = collections.Counter()
for line in bz2.open(sent, 'rt', encoding='utf-8'):
    sid, _, s = line.rstrip('\n').split('\t', 2)
    if int(sid) % 20 == 0:
        continue
    for part in re.split(r'[.!?…]+\s', s.replace('’', "'")):
        prev = None
        end = 0
        for m in TOK.finditer(part):
            w = m[0].lower()
            uni[w] += 1
            if prev is not None and part[end:m.start()].strip() == '':
                case[w][m[0]] += 1       # регистр считаем только в середине фразы
                big[prev, w] += 1
            elif prev is None:
                start[w] += 1
            prev, end = w, m.end()

good = {}                                # строчное слово -> как писать
for w in open(ok, encoding='utf-8'):
    w = w.strip()
    good.setdefault(w.lower(), w)
fr = collections.Counter()
for line in open(freq, encoding='utf-8'):
    w, n = line.split()
    fr[w.lower()] += int(n)
nt, nf = sum(uni.values()), sum(fr.values())
p = {}
for w in set(uni) | set(fr):
    if not TOK.fullmatch(w) or len(w) > 28:
        continue
    known = w in good
    # без словаря hunspell слово берём, только если оно действительно ходовое
    if not known and not (uni[w] >= 8 or fr[w] >= (400 if lang == 'ru' else 3000)):
        continue
    if len(w) == 1 and w not in ('аувиякосбж' if lang == 'ru' else 'ai'):
        continue
    p[w] = .5 * uni[w] / nt + .5 * fr[w] / nf
top = sorted(p, key=p.get, reverse=True)[:MAXW]
tot = sum(p[w] for w in top)

def flag(w):
    """0 строчное, 1 с большой буквы, 2 всё большими"""
    c = case.get(w)
    if c and sum(c.values()) >= 5:
        f = c.most_common(1)[0][0]
    else:
        f = good.get(w, w)
    if len(w) > 1 and f.isupper():
        return 2
    return int(f[0].isupper())

SC = 1024
q = lambda x: min(65534, max(0, round(-math.log(x) * SC)))
root = [{}, 0.0, 0.0, None]              # дети, масса, p слова, слово
for w in top:
    n = root
    n[1] += p[w] / tot
    for ch in w:
        n = n[0].setdefault(ch, [{}, 0.0, 0.0, None])
        n[1] += p[w] / tot
    n[2], n[3] = p[w] / tot, w
order, idx = [(root, 0)], {}
i = 0
child, parent, chs, mass, word, flags = array('I'), array('I'), array('H'), array('H'), array('H'), array('H')
chars = [0]
while i < len(order):
    n, par = order[i]
    child.append(len(order)); parent.append(par); chs.append(chars[i])
    mass.append(q(n[1])); word.append(q(n[2]) if n[2] else 65535)
    flags.append(flag(n[3]) if n[3] else 0)
    if n[3]:
        idx[n[3]] = i
    for ch in sorted(n[0]):
        order.append((n[0][ch], i)); chars.append(ord(ch))
    i += 1
N = len(order)
child.append(N)
best = array('H', word)
for i in range(N - 1, 0, -1):
    best[parent[i]] = min(best[parent[i]], best[i])

succ = collections.defaultdict(list)
for (a, b), n in big.items():
    if a in idx and b in idx and n >= 2:
        succ[idx[a]].append((n, idx[b]))
succ[0] = [(n, idx[w]) for w, n in start.items() if w in idx and n >= 2]
pv, po, sw, sc = array('I'), array('I'), array('I'), array('H')
ctx = collections.Counter()
for (a, _), n in big.items():
    ctx[a] += n
back = {idx[w]: n for w, n in ctx.items() if w in idx}
back[0] = sum(start.values())
for a in sorted(succ):
    l = sorted(succ[a], reverse=True)[:400]
    pv.append(a); po.append(len(sw))
    for n, b in l:
        sw.append(b); sc.append(q((n - .7) / back[a]))
po.append(len(sw))
with open(out, 'wb') as f:
    f.write(b'OPK1'); array('I', [N, len(pv), len(sw)]).tofile(f)
    for a in (child, parent, pv, po, sw, chs, mass, word, best, flags, sc):
        a.tofile(f)
print(lang, 'слов', len(top), 'узлов', N, 'контекстов', len(pv), 'пар', len(sw))
