#!/usr/bin/env python3
"""Стенд: реальные промахи людей на реальных фразах. Что откуда: README.md рядом.

bench.py LIB DICTDIR DATADIR [tap|swipe|layout|all] [ru|en|all] [сколько]
"""
import bz2, collections, ctypes as C, json, math, random, re, sys, time
from pathlib import Path

W = 360                                   # логическая ширина экрана телефона
RH = 53                                   # высота ряда stevia на OnePlus 6T (см. README)
ROWS = {'ru': ['йцукенгшщзх', 'фывапролджэ', 'ячсмитьбю'],
        'en': ['qwertyuiop', 'asdfghjkl', 'zxcvbnm']}
LETTER, SPACE, PUNCT, HARD = range(4)

class Key(C.Structure):
    _fields_ = [('ch', C.c_uint32), ('kind', C.c_int32)] + [(f, C.c_float) for f in 'xywh']
class Touch(C.Structure):
    _fields_ = [('x', C.c_float), ('y', C.c_float), ('ch', C.c_uint32)]
class Result(C.Structure):
    _fields_ = [('word', C.c_uint32 * 33), ('cost', C.c_float), ('flag', C.c_int32), ('kind', C.c_int32)]

def u32(s):
    return (C.c_uint32 * (len(s) + 1))(*map(ord, s), 0)
def text(r):
    return ''.join(chr(c) for c in r.word[:list(r.word).index(0)])

class Engine:
    def __init__(self, lib, path):
        L = self.L = C.CDLL(lib)
        L.te_new.restype = C.c_void_p
        for f in ('te_set_keys', 'te_set_context', 'te_resolve', 'te_suggest', 'te_swipe', 'te_predict',
                  'te_known', 'te_learn', 'te_free', 'te_learn_load', 'te_learn_save'):
            getattr(L, f).argtypes = None
        self.p = C.c_void_p(L.te_new(str(path).encode()))
        assert self.p, f'нет словаря {path}'
        self.out = (Result * 8)()
    def keys(self, ks):
        self.L.te_set_keys(self.p, (Key * len(ks))(*ks), len(ks))
    def context(self, prev):
        self.L.te_set_context(self.p, None if prev is None else u32(prev))
    def resolve(self, x, y, t, lm=1):
        return self.L.te_resolve(self.p, C.c_float(x), C.c_float(y), (Touch * len(t))(*t), len(t), lm)
    def suggest(self, t, n=4):
        m = self.L.te_suggest(self.p, (Touch * len(t))(*t), len(t), self.out, n)
        return m, self.L.te_autocorrect(self.out, m)
    def swipe(self, xy, n=4):
        a = (C.c_float * len(xy))(*xy)
        return [text(self.out[i]) for i in range(self.L.te_swipe(self.p, a, len(xy) // 2, self.out, n))]
    def predict(self, n=3):
        return [text(self.out[i]) for i in range(self.L.te_predict(self.p, self.out, n))]
    def learn(self, x, y, ch):
        self.L.te_learn(self.p, C.c_float(x), C.c_float(y), ord(ch))

def layout(lang, side):
    """side: ширина Shift и Backspace в клавишах (в stevia 1.5)"""
    rows = ROWS[lang]
    n = max(len(rows[0]), len(rows[2]) + 2 * side)
    u, ks = W / n, []
    for r, row in enumerate(rows):
        x = (W - u * (len(row) + (2 * side if r == 2 else 0))) / 2
        if r == 2:
            ks.append(Key(0, HARD, x, r * RH, side * u, RH)); x += side * u
        for c in row:
            ks.append(Key(ord(c), LETTER, x, r * RH, u, RH)); x += u
        if r == 2:
            ks.append(Key(0, HARD, x, r * RH, side * u, RH))
    x = 0
    for kind, w in ((HARD, 1), (HARD, 1), (PUNCT, 1), (SPACE, n - 6), (PUNCT, 1), (HARD, 2)):
        ks.append(Key(0, kind, x, 3 * RH, w * u, RH)); x += w * u
    return ks

def rect(ks, x, y):
    """stevia 0.59, pos_osk_widget_locate_key: ряд по y, крайние клавиши тянутся до края"""
    r = min(3, max(0, int(y // RH))) * RH
    row = [i for i, k in enumerate(ks) if k.y == r]
    return next((i for i in row if x <= ks[i].x + ks[i].w), row[-1])

# ---------- реальные люди ----------

def futo(path):
    off = [0, .5, 1.5]
    for l in open(path, encoding='utf-8'):
        try: d = json.loads(l)
        except ValueError: continue       # файл скачан не целиком
        w = d['word'].lower()
        if not re.fullmatch("[a-z']+", w): continue
        a = d['canvas_height'] / d['canvas_width']
        xy = [v for p in d['data'] for v in (p['x'], p['y'] * a)]
        # центр клавиши в долях ширины
        ctr = {c: ((i + o + .5) / 10, (r + .5) / 3 * a) for r, (s, o) in enumerate(zip(ROWS['en'], off)) for i, c in enumerate(s)}
        yield d['session'], w, xy, ctr, a / 3

def yandex(d):
    ref = [l.split(',')[0].strip() for l in open(d / 'valid.ref', encoding='utf-8')]
    for l, w in zip(open(d / 'valid.jsonl', encoding='utf-8'), ref):
        c = json.loads(l)['curve']; g = c['grid']; s = g['width']
        ctr = {k['label']: ((k['hitbox']['x'] + k['hitbox']['w'] / 2) / s, (k['hitbox']['y'] + k['hitbox']['h'] / 2) / s)
               for k in g['keys'] if len(k.get('label', '')) == 1}
        yield 'все', w, [v / s for p in zip(c['x'], c['y']) for v in p], ctr, 154 / s

def swipes(lang, data, part=20):
    if lang == 'en':
        return futo(data / ('futo-test.jsonl' if part else 'futo-dev.jsonl'))
    return (s for i, s in enumerate(yandex(data / 'ya')) if (i % 5 == 0) == (part == 0))

def people(lang, data):
    """человек -> буква -> промахи первого касания (доли ширины экрана)"""
    P = collections.defaultdict(lambda: collections.defaultdict(list))
    for who, w, xy, ctr, rh in swipes(lang, data):
        if w[0] in ctr:
            dx, dy = xy[0] - ctr[w[0]][0], xy[1] - ctr[w[0]][1]
            if abs(dx) < .15 and abs(dy) < 1.5 * rh:   # тот же отсев, что у Yin и др.
                P[who][w[0]].append((dx, dy))
    return [p for p in P.values() if sum(map(len, p.values())) >= 60]

def fold(s):
    return s.replace('ё', 'е')

def phrases(lang, data, part, source):
    pat = re.compile(r"[а-яё]+(?:-[а-яё]+)*" if lang == 'ru' else r"[a-z]+(?:'[a-z]+)*", re.I)
    out = []
    if source == 'cv':                    # чужой для словаря текст: Common Voice, CC0
        lines = [w for l in open(data / f'cv-{lang}.txt', encoding='utf-8') if 3 <= len(w := pat.findall(l.replace('’', "'").lower())) <= 14]
        random.Random(1).shuffle(lines)
        return lines[:len(lines) // 2] if part == 0 else lines[len(lines) // 2:]
    for l in bz2.open(data / f"{'rus' if lang == 'ru' else 'eng'}_sentences.tsv.bz2", 'rt', encoding='utf-8'):
        i, _, s = l.rstrip('\n').split('\t', 2)
        if int(i) % 40 == part:           # в словарь не попали
            w = pat.findall(s.replace('’', "'").lower())
            if 3 <= len(w) <= 14: out.append(w)
    random.Random(1).shuffle(out)
    return out

def slip(rnd, letters):
    """Ошибки не пальца, а головы. Доли на букву: наше допущение, не измерение"""
    out = []
    for c in letters:
        r = rnd.random()
        if r < .008 and len(letters) > 3: continue       # пропустил
        out.append(c)
        if r > .994: out.append(c)                       # дрогнул дважды
        elif r > .990 and len(out) > 1: out[-2:] = out[:-3:-1]
    return out or letters

def tap(lang, lib, dicts, data, limit, part, scale, source='tatoeba', slips=False):
    rnd = random.Random(7)
    pool = people(lang, data)
    allp = collections.defaultdict(list)
    for p in pool:
        for c, v in p.items(): allp[c] += v
    every = [o for v in allp.values() for o in v]
    old, new = layout(lang, 1.5), layout(lang, 1.0 if lang == 'ru' else 1.5)
    te = Engine(lib, dicts / f'{lang}.opk'); te.keys(new)
    n = collections.Counter(); lat = []
    ph = phrases(lang, data, part, source)[:limit]
    per = 60                              # фраз подряд от одного человека
    for i, words in enumerate(ph):
        if i % per == 0:
            who = rnd.choice(pool)
            te.L.te_learn_load(te.p, b'/nonexistent')
        prev = ''
        for w in words:
            letters = [c for c in fold(w).replace('ъ', 'ь') if c.isalpha()]
            if slips: letters = slip(rnd, letters)
            lit, touches, okold, oklm, okgeo = '', [], True, True, True
            te.context(prev)
            for c in letters:
                own = who.get(c, [])
                o = rnd.choice(own if len(own) >= 3 else allp.get(c) or every)
                dx, dy = o[0] * W * scale, o[1] * W * scale
                def at(ks):
                    k = next(k for k in ks if k.ch == ord(c))
                    return k.x + k.w / 2 + dx, k.y + k.h / 2 + dy
                n['букв'] += 1
                x, y = at(old)
                if old[rect(old, x, y)].ch != ord(c): n['old'] += 1; okold = False
                x, y = at(new)
                if new[rect(new, x, y)].ch != ord(c): n['wide'] += 1
                if new[te.resolve(x, y, touches, 0)].ch != ord(c): n['geo'] += 1; okgeo = False
                t0 = time.perf_counter()
                r = te.resolve(x, y, touches, 1)
                got = new[r].ch
                if got != ord(c): n['lm'] += 1; oklm = False
                if not got: got = ord(c); oklm = None if oklm is None else False; n['служ'] += 1
                touches.append(Touch(x, y, got)); lit += chr(got)
                if len(touches) <= 32: m, ac = te.suggest(touches)
                lat.append(time.perf_counter() - t0)
            n['слов'] += 1
            want = fold(w).replace('ъ', 'ь'); plain = re.sub("[-']", '', want)
            res = [te.out[j] for j in range(m)]
            final = text(res[ac]) if ac >= 0 else lit
            cmp = lambda s: fold(s).replace('ъ', 'ь')
            n['wold'] += not okold or ''.join(letters) != plain
            n['wgeo'] += not okgeo or ''.join(letters) != plain
            n['wlm'] += lit != plain
            bad = cmp(final) != want and not (ac < 0 and lit == want)
            n['wac'] += bad
            if lit == want and bad: n['испорчено'] += 1
            n['top3'] += want in [cmp(text(r)) for r in res[:3]] or not bad
            pre = [cmp(x) for x in pred] if (pred := te.predict()) else []
            n['pred3'] += want in pre
            if not bad:                   # принятое слово учит смещения
                if len(plain) == len(touches):
                    for c, t in zip(plain, touches): te.learn(t.x, t.y, c)
            prev = w                      # человек исправил бы ошибку
    L, S = n['букв'], n['слов']
    pc = lambda a, b: f'{100 * a / b:.2f} %'
    lat.sort()
    print(f'\n## касания, {lang}, {source}, разброс x{scale}{', свои описки' if slips else ''}: людей {len(pool)}, фраз {len(ph)}, слов {S}, букв {L}')
    print(f"неверных букв: stevia 0.59 {pc(n['old'], L)}; широкие клавиши {pc(n['wide'], L)}; + смещения {pc(n['geo'], L)}; + язык {pc(n['lm'], L)}")
    print(f"неверных слов: stevia 0.59 {pc(n['wold'], S)}; + смещения {pc(n['wgeo'], S)}; + язык {pc(n['wlm'], S)}; + автозамена {pc(n['wac'], S)}")
    print(f"верное слово испорчено автозаменой: {pc(n['испорчено'], S)}; слово в трёх подсказках: {pc(n['top3'], S)}; следующее слово угадано заранее: {pc(n['pred3'], S)}")
    print(f'время на букву здесь: среднее {1e3 * sum(lat) / len(lat):.2f} мс, 99 % {1e3 * lat[int(len(lat) * .99)]:.2f} мс')

EN, RU = 'qwertyuiopasdfghjklzxcvbnm', 'йцукенгшщзфывапролдячсмить'

def wrong_layout(lang, lib, dicts, data, limit, part):
    """Включена раскладка lang. Свой текст: ложные срабатывания; чужой: узнали ли"""
    rnd = random.Random(7); alt = 'en' if lang == 'ru' else 'ru'
    ks = layout(lang, 1.0 if lang == 'ru' else 1.5); K = {chr(k.ch): k for k in ks if k.ch}
    every = [o for p in people(lang, data) for v in p.values() for o in v]
    te, other = Engine(lib, dicts / f'{lang}.opk'), Engine(lib, dicts / f'{alt}.opk'); te.keys(ks)
    swap = str.maketrans(RU, EN) if lang == 'en' else str.maketrans(EN, RU)
    for text_lang in (lang, alt):
        n = collections.Counter()
        for words in phrases(text_lang, data, part, 'cv')[:limit]:
            prev = ''
            for w in words:
                letters = [c for c in fold(w).replace('ъ', 'ь') if c.isalpha()]
                if text_lang == alt: letters = [c.translate(swap) for c in letters]
                n['слов'] += 1
                if len(letters) < 2 or not all(c in K for c in letters): continue
                n['можно'] += 1
                te.context(prev if text_lang == lang else None); t = []
                for c in letters:
                    o = rnd.choice(every); x, y = K[c].x + K[c].w / 2 + o[0] * W, K[c].y + K[c].h / 2 + o[1] * W
                    t.append(Touch(x, y, te_ch if (te_ch := ks[te.resolve(x, y, t, 1)].ch) else ord(c)))
                m, _ = te.suggest(t); res = Result()
                r = te.L.te_wrong_layout(other.p, (Key * len(ks))(*ks), len(ks), (Touch * len(t))(*t), len(t), te.out, m, C.byref(res))
                ok = text_lang == alt and fold(text(res)) == fold(w)
                n['сам'] += r == 2 and (ok or text_lang == lang); n['подсказал'] += r > 0 and (ok or text_lang == lang)
                n['сам не то'] += r == 2 and not ok
                prev = w
        print(f"\n## раскладка {lang}, текст {text_lang}: слов {n['слов']}, набираемы в ней {n['можно']}")
        if text_lang == lang: print(f"ложно: сменил сам {100 * n['сам'] / n['можно']:.3f} %, подсказал {100 * n['подсказал'] / n['можно']:.2f} %")
        else: print(f"узнал: сменил сам {100 * n['сам'] / n['можно']:.1f} %, хотя бы подсказал {100 * n['подсказал'] / n['можно']:.1f} %, сменил на другое слово {100 * n['сам не то'] / n['можно']:.2f} %")

def swipe(lang, lib, dicts, data, limit, part):
    te = Engine(lib, dicts / f'{lang}.opk')
    ks = layout(lang, 1.0 if lang == 'ru' else 1.5); te.keys(ks)
    mine = {chr(k.ch): k for k in ks if k.ch}
    n = collections.Counter(); lat = []; miss = []
    for j, (who, w, xy, ctr, rh) in enumerate(swipes(lang, data, part)):
        if n['всего'] >= limit: break
        if len(w) < 2: continue
        n['всего'] += 1
        # переносим точки на нашу раскладку: поклавишно линейно по рядам
        a, b = ctr[ROWS[lang][0][0]], ctr[ROWS[lang][0][-1]]
        A, B = mine[ROWS[lang][0][0]], mine[ROWS[lang][0][-1]]
        sx = (B.x - A.x) / (b[0] - a[0]); sy = RH / rh
        pts = [v for i in range(0, len(xy), 2)
               for v in (A.x + A.w / 2 + (xy[i] - a[0]) * sx, A.y + RH / 2 + (xy[i + 1] - a[1]) * sy)]
        te.context(None)                  # у этих данных нет предыдущего слова
        t0 = time.perf_counter(); r = te.swipe(pts); lat.append(time.perf_counter() - t0)
        r = [fold(x) for x in r]; w = fold(w)
        n['1'] += r[:1] == [w]; n['3'] += w in r[:3]
        n['нет'] += not te.L.te_known(te.p, u32(w)) and w not in r
        if r[:1] != [w] and len(miss) < 60: miss.append(f"{w}→{'/'.join(r[:3])}")
    N = n['всего']; lat.sort()
    print(f'\n## скольжение, {lang}: настоящих свайпов {N}, без контекста')
    print(f"первая подсказка {100 * n['1'] / N:.1f} %, первые три {100 * n['3'] / N:.1f} %, слова нет в словаре {100 * n['нет'] / N:.1f} %")
    print(f'время здесь: среднее {1e3 * sum(lat) / N:.1f} мс, 99 % {1e3 * lat[int(N * .99)]:.1f} мс')
    print('ошибки:', ' '.join(miss))

if __name__ == '__main__':
    lib, dicts, data = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    what, langs, limit = (sys.argv[4:] + ['all', 'all', '1500'][len(sys.argv) - 4:])[:3]
    part = 0 if 'tune' in what else 20    # подбор и проверка на разных фразах
    for lang in ('ru', 'en') if langs == 'all' else (langs,):
        if 'layout' in what or what == 'all':
            wrong_layout(lang, lib, dicts, data, int(limit), part)
        if 'swipe' not in what and 'layout' not in what:
            # 1.15: два больших пальца, см. README
            for scale, src, sl in ((1.0, 'tatoeba', 0), (1.15, 'tatoeba', 0), (1.0, 'cv', 0), (1.0, 'cv', 1)):
                tap(lang, lib, dicts, data, int(limit), part, scale, src, sl)
        if 'tap' not in what and 'layout' not in what:
            swipe(lang, lib, dicts, data, int(limit) * 2, part)
