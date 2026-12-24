/*
 * te-engine: см. te-engine.h
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "te-engine.h"

#include <fcntl.h>
#include <math.h>
#include <uchar.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#define SC      1024.0f
#define NOWORD  65535
#define MAXKEYS 64
#define BEAM    300
#define ZONES   15

/* Разброс касания в долях ширины клавиши. Измерен на началах реальных свайпов
 * (FUTO, Yandex Cup 2023), см. bench/README.md. Не константы природы: ручка. */
#define SIGMA_X 0.31f
#define SIGMA_Y 0.25f
/* Люди бьют к середине экрана и чуть ниже центра (те же данные) */
#define PULL_X  0.30f
#define DROP_Y  0.05f

#define C_OMIT   6.0f       /* пропущенная буква */
#define C_DOUBLE 3.5f       /* пропущена вторая из двух одинаковых */
#define C_MARK   1.0f       /* пропущен дефис или апостроф */
#define C_EXTRA  7.0f       /* лишнее касание */
#define C_SWAP   5.0f       /* две буквы переставлены */
#define C_ALT    1.0f       /* ё через е, ъ через ь */
#define C_COMPL  2.5f       /* слово ещё не дописано */
#define C_NEW    17.0f       /* набранного нет в словаре: цена слова и каждой буквы */
#define C_NEWCH  0.7f
#define C_LAYOUT 3.0f       /* раскладку забывают переключить редко */
#define C_SURE   2.0f       /* запас, чтобы сменить язык слова без спроса */
#define C_FIX    2.0f       /* запас, с которым замена должна победить */

typedef struct {
  uint32_t node;
  float    sp;              /* касания и правки */
  float    tot;             /* sp + язык */
} Hyp;

typedef struct { uint32_t node; float p; } CtxEnt;

struct _Te {
  Te             *user;     /* слова человека; чужой, не освобождаем */
  uint8_t        *map;
  size_t          size;
  uint32_t        n, np, ns;
  const uint32_t *child, *parent, *pv, *po, *sw;
  const uint16_t *ch, *mass, *word, *best, *flag, *sc;

  /* условные вероятности после предыдущего слова: узел -> масса */
  CtxEnt         *ctx;
  uint32_t        ctx_cap, ctx_n;
  float           lambda;

  TeKey           keys[MAXKEYS];
  int             nk;
  float           kw, kh;   /* размер обычной буквы */
  float           x0, x1, y0;
  int16_t         keyof[0x500]; /* буква -> клавиша; латиница и кириллица */

  float           off_n[ZONES], off_x[ZONES], off_y[ZONES];

  Hyp             hyp[TE_MAX_WORD + 3][BEAM * 2];
  int             nh[TE_MAX_WORD + 3];
};

/* ---------- словарь ---------- */

Te *
te_new (const char *path)
{
  int fd = open (path, O_RDONLY | O_CLOEXEC);
  struct stat st;
  Te *te;
  const uint32_t *h;
  const uint8_t *p;
  uint64_t need;

  if (fd < 0)
    return NULL;
  if (fstat (fd, &st) < 0 || st.st_size < 16) {
    close (fd);
    return NULL;
  }
  te = calloc (1, sizeof *te);
  te->size = st.st_size;
  te->map = mmap (NULL, te->size, PROT_READ, MAP_SHARED, fd, 0);
  close (fd);
  if (te->map == MAP_FAILED) {
    free (te);
    return NULL;
  }
  h = (const uint32_t *) te->map;
  te->n = h[1], te->np = h[2], te->ns = h[3];
  need = 16 + 4ull * ((uint64_t) te->n * 2 + 1 + (uint64_t) te->np * 2 + 1 + te->ns)
    + 2ull * ((uint64_t) te->n * 5 + te->ns);
  if (memcmp (te->map, "OPK1", 4) || need != te->size || te->n < 2) {
    te_free (te);
    return NULL;
  }
  p = te->map + 16;
#define TAKE(f, t, c) te->f = (const t *) p, p += sizeof (t) * (size_t) (c)
  TAKE (child, uint32_t, te->n + 1);
  TAKE (parent, uint32_t, te->n);
  TAKE (pv, uint32_t, te->np);
  TAKE (po, uint32_t, te->np + 1);
  TAKE (sw, uint32_t, te->ns);
  TAKE (ch, uint16_t, te->n);
  TAKE (mass, uint16_t, te->n);
  TAKE (word, uint16_t, te->n);
  TAKE (best, uint16_t, te->n);
  TAKE (flag, uint16_t, te->n);
  TAKE (sc, uint16_t, te->ns);
#undef TAKE
  te_set_context (te, NULL);
  te_set_keys (te, NULL, 0);
  return te;
}

void
te_free (Te *te)
{
  if (!te)
    return;
  if (te->size)
    munmap (te->map, te->size);
  else
    free (te->map);
  free (te->ctx);
  free (te);
}

Te *
te_new_words (const uint32_t *const *words, const float *cost, const int *flag, int n)
{
  size_t cap = 2;
  uint32_t *lo, *hi, *child, *parent, nn = 1;
  uint16_t *ch, *mass, *word, *best, *fl;
  Te *te;

  if (n < 1)
    return NULL;
  for (int i = 0; i < n; i++)
    for (const uint32_t *p = words[i]; *p; p++)
      cap++;
  te = calloc (1, sizeof *te);
  te->map = calloc (cap, 4 * 4 + 5 * 2);
  child = (uint32_t *) te->map, parent = child + cap, lo = parent + cap, hi = lo + cap;
  ch = (uint16_t *) (hi + cap), mass = ch + cap, word = mass + cap, best = word + cap, fl = best + cap;
  hi[0] = n;
  /* в ширину: дети каждого узла идут подряд, как в файле */
  for (uint32_t i = 0, d = 0, level = 1; i < nn; i++) {
    float sum = 0, min = 60;
    uint32_t j = lo[i];

    if (i == level)
      d++, level = nn;
    for (uint32_t k = lo[i]; k < hi[i]; k++)
      sum += expf (-cost[k]), min = fminf (min, cost[k]);
    mass[i] = SC * fminf (60, fmaxf (0, -logf (sum)));
    best[i] = SC * min;
    word[i] = NOWORD;
    if (!words[j][d]) {
      word[i] = SC * cost[j], fl[i] = flag[j];
      j++;
    }
    child[i] = nn;
    while (j < hi[i]) {
      uint32_t c = words[j][d];

      ch[nn] = c, parent[nn] = i, lo[nn] = j;
      while (j < hi[i] && words[j][d] == c)
        j++;
      hi[nn++] = j;
    }
  }
  child[nn] = nn;
  te->n = nn, te->child = child, te->parent = parent;
  te->ch = ch, te->mass = mass, te->word = word, te->best = best, te->flag = fl;
  te_set_context (te, NULL);
  te_set_keys (te, NULL, 0);
  return te;
}

void
te_set_user (Te *te, Te *user)
{
  te->user = user;
  if (user)
    te_set_keys (user, te->keys, te->nk);
}

static uint32_t
find_child (Te *te, uint32_t node, uint32_t c)
{
  for (uint32_t i = te->child[node]; i < te->child[node + 1]; i++)
    if (te->ch[i] == c)
      return i;
  return 0;
}

static uint32_t
find_word (Te *te, const uint32_t *w)
{
  uint32_t node = 0;

  for (; *w; w++)
    if (!(node = find_child (te, node, *w)))
      return 0;
  return node;
}

int
te_known (Te *te, const uint32_t *w)
{
  uint32_t node = find_word (te, w);

  return (node && te->word[node] != NOWORD) || (te->user && te_known (te->user, w));
}

static float *
ctx_slot (Te *te, uint32_t node, int add)
{
  uint32_t i;

  if (!te->ctx_cap)
    return NULL;
  for (i = node * 2654435761u % te->ctx_cap; te->ctx[i].node; i = (i + 1) % te->ctx_cap)
    if (te->ctx[i].node == node)
      return &te->ctx[i].p;
  if (!add)
    return NULL;
  te->ctx[i].node = node;
  te->ctx_n++;
  return &te->ctx[i].p;
}

void
te_set_context (Te *te, const uint32_t *prev)
{
  uint32_t node, lo = 0, hi = te->np, a, b;
  float sum = 0;

  free (te->ctx);
  te->ctx = NULL;
  te->ctx_cap = te->ctx_n = 0;
  te->lambda = 1;
  if (!prev)
    return;
  node = find_word (te, prev);
  if (*prev && !node)
    return;
  while (lo < hi) {
    uint32_t m = (lo + hi) / 2;
    if (te->pv[m] < node) lo = m + 1; else hi = m;
  }
  if (lo == te->np || te->pv[lo] != node)
    return;
  a = te->po[lo], b = te->po[lo + 1];
  te->ctx_cap = (b - a) * 24 + 7;   /* слово из 10 букв даёт до 10 узлов: заполнение < 1/2 */
  te->ctx = calloc (te->ctx_cap, sizeof *te->ctx);
  for (uint32_t i = a; i < b && te->ctx_n < te->ctx_cap / 2; i++) {
    float p = expf (-te->sc[i] / SC);
    sum += p;
    /* +N: само слово отдельно от своего префикса */
    *ctx_slot (te, te->sw[i] + te->n, 1) += p;
    for (uint32_t k = te->sw[i]; k; k = te->parent[k])
      *ctx_slot (te, k, 1) += p;
  }
  te->lambda = fmaxf (0.05f, 1 - sum);
}

/* -ln p узла (word: слова, которое в нём кончается) с учётом предыдущего слова */
static inline float
lm (Te *te, uint32_t node, int word)
{
  uint16_t u = word ? te->word[node] : te->mass[node];
  float *b;

  if (u == NOWORD)
    return 1e6f;
  if (!te->ctx_cap)
    return u / SC;
  b = ctx_slot (te, word ? node + te->n : node, 0);
  return -logf (te->lambda * expf (-u / SC) + (b ? *b : 0));
}

/* ---------- касания ---------- */

void
te_set_keys (Te *te, const TeKey *keys, int n)
{
  int nl = 0;

  if (te->user) {
    te_set_keys (te->user, keys, n);
    memcpy (te->user->off_n, te->off_n, sizeof te->off_n);
    memcpy (te->user->off_x, te->off_x, sizeof te->off_x);
    memcpy (te->user->off_y, te->off_y, sizeof te->off_y);
  }
  te->nk = n = n > MAXKEYS ? MAXKEYS : n;
  memset (te->keyof, -1, sizeof te->keyof);
  te->kw = te->kh = 0;
  te->x0 = te->y0 = 1e9f, te->x1 = -1e9f;
  for (int i = 0; i < n; i++) {
    te->keys[i] = keys[i];
    if (keys[i].kind != TE_LETTER)
      continue;
    te->kw += keys[i].w, te->kh += keys[i].h, nl++;
    te->x0 = fminf (te->x0, keys[i].x), te->x1 = fmaxf (te->x1, keys[i].x + keys[i].w);
    te->y0 = fminf (te->y0, keys[i].y);
    if (keys[i].ch < 0x500)
      te->keyof[keys[i].ch] = i;
  }
  if (nl)
    te->kw /= nl, te->kh /= nl;
  else
    te->kw = te->kh = 1;
}

/* Клавиша буквы; *alt: буква спрятана под долгим нажатием */
static inline int
key_for (Te *te, uint32_t c, float *alt)
{
  int k = c < 0x500 ? te->keyof[c] : -1;

  *alt = 0;
  if (k >= 0)
    return k;
  *alt = C_ALT;
  if (c == 0x451) return te->keyof[0x435];   /* ё */
  if (c == 0x44a) return te->keyof[0x44c];   /* ъ */
  return -1;
}

static inline float
unit (Te *te)
{
  /* в альбомной раскладке клавиши широкие, а палец тот же */
  return fminf (te->kw, te->kh * 0.75f);
}

static int
zone (Te *te, const TeKey *k)
{
  int c = (k->x + k->w / 2 - te->x0) * 5 / fmaxf (1, te->x1 - te->x0);
  int r = (k->y - te->y0) / te->kh + 0.5f;

  c = c < 0 ? 0 : c > 4 ? 4 : c;
  r = r < 0 ? 0 : r > 2 ? 2 : r;
  return r * 5 + c;
}

static void
center (Te *te, const TeKey *k, float *cx, float *cy)
{
  int z = zone (te, k);
  float u = unit (te), n = te->off_n[z];
  float side = 0.5f - (k->x + k->w / 2 - te->x0) / fmaxf (1, te->x1 - te->x0);

  /* смещение по данным других людей + своё, пока своих касаний мало, веса меньше */
  *cx = k->x + k->w / 2 + u * (PULL_X * side + te->off_x[z] * n / (n + 15));
  *cy = k->y + k->h / 2 + u * (DROP_Y + te->off_y[z] * n / (n + 15));
}

static inline float
gauss (float d2)
{
  if (d2 > 100)             /* дальше порядок не важен, а expf даёт ноль */
    return 12 + 0.01f * fminf (d2, 1e4f);
  /* редкие промахи идут из широкого хвоста, иначе одно касание губит слово */
  return -logf (0.96f * expf (-0.5f * d2) + 0.04f * expf (-0.5f * d2 / 6) / 6);
}

static float
touch_cost (Te *te, const TeKey *k, const TeTouch *t)
{
  float cx, cy, u = unit (te), dx, dy, x = t->x, y = t->y;

  /* слово взято из готового текста: место касания неизвестно, буква точная */
  if (x < -1000) {
    float alt;
    int own = key_for (te, t->ch, &alt);
    return own >= 0 && k == &te->keys[own] ? 0 : 7;
  }

  center (te, k, &cx, &cy);
  dx = (x - cx) / (SIGMA_X * u), dy = (y - cy) / (SIGMA_Y * u);
  return gauss (dx * dx + dy * dy);
}

/* ---------- поиск слова по касаниям ---------- */

static int
hyp_cmp (const void *a, const void *b)
{
  float d = ((const Hyp *) a)->tot - ((const Hyp *) b)->tot;
  return d < 0 ? -1 : d > 0;
}

static void
push (Te *te, int step, uint32_t node, float sp)
{
  Hyp *h = te->hyp[step];
  int n = te->nh[step];

  if (n == BEAM * 2) {
    qsort (h, n, sizeof *h, hyp_cmp);
    n = te->nh[step] = BEAM;
  }
  h[n].node = node, h[n].sp = sp, h[n].tot = sp + lm (te, node, 0);
  te->nh[step] = n + 1;
}

static void
prune (Te *te, int step)
{
  Hyp *h = te->hyp[step];
  int n = te->nh[step], m = 0;

  qsort (h, n, sizeof *h, hyp_cmp);
  for (int i = 0; i < n && m < BEAM && h[i].tot < h[0].tot + 14; i++) {
    int j = 0;
    /* тот же узел дороже: лишний; смотрим только ближних, этого хватает */
    for (j = m > 24 ? m - 24 : 0; j < m && h[j].node != h[i].node; j++);
    if (j == m)
      h[m++] = h[i];
  }
  te->nh[step] = m;
}

static void
search (Te *te, const TeTouch *t, int n)
{
  float cost[TE_MAX_WORD + 1][MAXKEYS];

  for (int i = 0; i <= n + 1; i++)
    te->nh[i] = 0;
  for (int i = 0; i < n; i++)
    for (int k = 0; k < te->nk; k++)
      cost[i][k] = te->keys[k].kind == TE_LETTER ? touch_cost (te, &te->keys[k], &t[i]) : 1e6f;

  push (te, 0, 0, 0);
  for (int i = 0; i <= n; i++) {
    int first = te->nh[i];

    /* пропущенная буква: остаёмся на том же касании, не больше одной подряд */
    for (int h = 0; h < first && h < BEAM; h++) {
      Hyp H = te->hyp[i][h];
      for (uint32_t c = te->child[H.node]; c < te->child[H.node + 1]; c++) {
        uint16_t ch = te->ch[c];
        float p = ch == '-' || ch == '\'' ? C_MARK : ch == te->ch[H.node] ? C_DOUBLE : C_OMIT;
        if (i > 0 && (i < n || p == C_MARK || p == C_DOUBLE))
          push (te, i, c, H.sp + p);
      }
    }
    prune (te, i);
    if (i == n)
      break;
    for (int h = 0; h < te->nh[i]; h++) {
      Hyp H = te->hyp[i][h];
      if (i > 0)
        push (te, i + 1, H.node, H.sp + C_EXTRA);
      for (uint32_t c = te->child[H.node]; c < te->child[H.node + 1]; c++) {
        float alt, a2;
        int k = key_for (te, te->ch[c], &alt);
        if (k < 0)
          continue;
        /* буква, выбранная долгим нажатием, выбрана точно */
        if (t[i].ch == te->ch[c] && alt > 0)
          push (te, i + 1, c, H.sp);
        else
          push (te, i + 1, c, H.sp + cost[i][k] + alt);
        if (i + 1 < n && cost[i + 1][k] < 3)
          for (uint32_t d = te->child[c]; d < te->child[c + 1]; d++) {
            int k2 = key_for (te, te->ch[d], &a2);
            if (k2 >= 0 && k2 != k && cost[i][k2] < 3)
              push (te, i + 2, d, H.sp + C_SWAP + cost[i][k2] + cost[i + 1][k] + alt + a2);
          }
      }
    }
    prune (te, i + 1);
  }
}

int
te_resolve (Te *te, float x, float y, const TeTouch *before, int n, int use_lm)
{
  float next[0x500], pend = 0, tot = 0, bestc = 1e9f, u = unit (te);
  int best = -1;

  if (!te->nk)
    return -1;

  /* уверенное попадание в середину клавиши язык не меняет */
  for (int i = 0; i < te->nk; i++) {
    const TeKey *k = &te->keys[i];
    float ix = k->kind == TE_LETTER ? k->w * 0.25f : fminf (k->w * 0.25f, te->kw * 0.25f);
    float iy = k->kind == TE_SPACE ? k->h * 0.35f : k->h * 0.2f;
    if (x >= k->x + ix && x < k->x + k->w - ix && y >= k->y + iy && y < k->y + k->h - iy)
      return i;
  }

  memset (next, 0, sizeof next);
  if (use_lm && n < TE_MAX_WORD) {
    search (te, before, n);
    for (int h = 0; h < te->nh[n]; h++) {
      Hyp *H = &te->hyp[n][h];
      float w = expf (te->hyp[n][0].tot - H->tot), base = lm (te, H->node, 0);

      tot += w;
      if (te->word[H->node] != NOWORD)
        pend += w * expf (base - lm (te, H->node, 1));
      for (uint32_t c = te->child[H->node]; c < te->child[H->node + 1]; c++) {
        uint32_t ch = te->ch[c];
        if (ch == 0x451) ch = 0x435;
        if (ch == 0x44a) ch = 0x44c;
        if (ch < 0x500)
          next[ch] += w * expf (base - lm (te, c, 0));
      }
    }
  }
  for (int i = 0; i < te->nk; i++) {
    const TeKey *k = &te->keys[i];
    int inside = x >= k->x && x < k->x + k->w && y >= k->y && y < k->y + k->h;
    float c;

    if (k->kind == TE_LETTER) {
      float p = tot > 0 && k->ch < 0x500 ? next[k->ch] / tot : 0;
      c = touch_cost (te, k, &(TeTouch) { x, y, 0 }) - (use_lm ? 0.8f * logf (0.93f * p + 0.07f / 32) : -3.5f);
    } else {
      /* широкая клавиша: середина равномерна, края как у буквы */
      float ex = fmaxf (0, k->w - te->kw) / 2, ey = fmaxf (0, k->h - te->kh) / 2;
      float dx = fmaxf (0, fabsf (x - k->x - k->w / 2) - ex) / (SIGMA_X * u);
      float dy = fmaxf (0, fabsf (y - k->y - k->h / 2 - DROP_Y * u) - ey) / (SIGMA_Y * u);
      float prior = 3.5f;

      /* Shift, Backspace и Enter чужого не берут, но край буквы могут отдать */
      if (k->kind == TE_HARD && !inside)
        continue;
      if (use_lm && k->kind == TE_SPACE)
        prior = -0.8f * logf (0.9f * (tot > 0 ? pend / tot : 0.2f) + 0.02f);
      c = gauss (dx * dx + dy * dy) + logf (fmaxf (1, k->w / te->kw)) + prior;
    }
    if (c < bestc)
      bestc = c, best = i;
  }
  return best;
}

/* ---------- ответы ---------- */

static void
spell (Te *te, uint32_t node, uint32_t *out)
{
  uint32_t tmp[TE_MAX_WORD];
  int n = 0;

  for (; node && n < TE_MAX_WORD; node = te->parent[node])
    tmp[n++] = te->ch[node];
  for (int i = 0; i < n; i++)
    out[i] = tmp[n - 1 - i];
  out[n] = 0;
}

static int
same (const uint32_t *a, const uint32_t *b)
{
  while (*a && *a == *b) a++, b++;
  return *a == *b;
}

/* вставка по возрастанию цены, без повторов */
static int
add_result (TeResult *out, int n, int max, const TeResult *r)
{
  int i;

  for (i = 0; i < n; i++)
    if (same (out[i].word, r->word)) {
      if (out[i].cost <= r->cost)
        return n;
      memmove (out + i, out + i + 1, (n - i - 1) * sizeof *out);
      n--;
      break;
    }
  for (i = n; i > 0 && out[i - 1].cost > r->cost; i--);
  if (i >= max)
    return n;
  memmove (out + i + 1, out + i, ((n < max ? n : max - 1) - i) * sizeof *out);
  out[i] = *r;
  return n < max ? n + 1 : max;
}

static int
add_node (Te *te, TeResult *out, int n, int max, uint32_t node, float cost, int kind)
{
  TeResult r;

  if (n == max && cost >= out[n - 1].cost)
    return n;
  spell (te, node, r.word);
  r.cost = cost, r.flag = te->flag[node], r.kind = kind;
  return add_result (out, n, max, &r);
}

/* самые частые продолжения префикса */
static int
complete (Te *te, uint32_t node, float sp, TeResult *out, int n, int max)
{
  uint32_t q[64];
  int nq = 0;

  q[nq++] = node;
  for (int it = 0; it < 60 && nq; it++) {
    int b = 0;
    uint32_t c;

    for (int i = 1; i < nq; i++)
      if (te->best[q[i]] < te->best[q[b]])
        b = i;
    c = q[b], q[b] = q[--nq];
    if (c != node && te->word[c] != NOWORD)
      n = add_node (te, out, n, max, c, sp + lm (te, c, 1) + C_COMPL, 1);
    for (uint32_t i = te->child[c]; i < te->child[c + 1] && nq < 64; i++)
      q[nq++] = i;
  }
  /* то, что часто идёт после предыдущего слова */
  for (uint32_t i = 0; i < te->ctx_cap; i++) {
    uint32_t w = te->ctx[i].node, k;
    if (w <= te->n || te->ctx[i].p < 0.002f)
      continue;
    w -= te->n;
    for (k = te->parent[w]; k > node; k = te->parent[k]);
    if (k == node)
      n = add_node (te, out, n, max, w, sp + lm (te, w, 1) + C_COMPL, 1);
  }
  return n;
}

static int
suggest (Te *te, const TeTouch *t, int n, TeResult *out, int max)
{
  TeResult lit;
  float new;
  int m = 0;

  if (n <= 0 || n > TE_MAX_WORD || max < 1)
    return 0;
  search (te, t, n);
  for (int i = 0; i < te->nh[n]; i++) {
    Hyp *H = &te->hyp[n][i];
    if (te->word[H->node] != NOWORD)
      m = add_node (te, out, m, max, H->node, H->sp + lm (te, H->node, 1), 0);
  }
  for (int i = 0; i < te->nh[n] && i < 6; i++)
    m = complete (te, te->hyp[n][i].node, te->hyp[n][i].sp, out, m, max);

  /* набранное как есть */
  lit.cost = new = C_NEW - logf (te->lambda); /* после известного слова незнакомое тоже реже */
  lit.flag = 0;
  lit.kind = 2;
  for (int i = 0; i < n; i++) {
    float alt;
    int k = key_for (te, t[i].ch, &alt);
    lit.word[i] = t[i].ch;
    lit.cost += C_NEWCH + (k >= 0 && alt == 0 ? touch_cost (te, &te->keys[k], &t[i]) : 0);
  }
  lit.word[n] = 0;
  if (te_known (te, lit.word)) {
    float c = lit.cost - new - C_NEWCH * n + lm (te, find_word (te, lit.word), 1);
    lit.cost = c < lit.cost ? c : lit.cost;
    lit.flag = te->flag[find_word (te, lit.word)];
  }
  for (int i = 0; i < m; i++)
    if (same (out[i].word, lit.word)) {
      out[i].kind = 2;
      return m;
    }
  if (m == max)
    m--;
  out[m++] = lit;           /* всегда в списке, даже если дорогое */
  return m;
}

/* То же вместе со словами человека */
int
te_suggest (Te *te, const TeTouch *t, int n, TeResult *out, int max)
{
  TeResult r[TE_MAX_RESULTS], lit;
  int m = suggest (te, t, n, out, max), k, i;

  if (!te->user || m < 1 || max < 2)
    return m;
  k = suggest (te->user, t, n, r, max < TE_MAX_RESULTS ? max : TE_MAX_RESULTS);
  for (i = 0; out[i].kind != 2; i++);
  lit = out[i];
  memmove (out + i, out + i + 1, (--m - i) * sizeof *out);
  for (int j = 0; j < k; j++)
    if (r[j].kind != 2)
      m = add_result (out, m, max - 1, &r[j]);
    else if (te_known (te->user, lit.word))
      lit.cost = fminf (lit.cost, r[j].cost), lit.flag = r[j].flag;
  for (i = m; i > 0 && out[i - 1].cost > lit.cost; i--);
  memmove (out + i + 1, out + i, (m - i) * sizeof *out);
  out[i] = lit;
  return m + 1;
}

int
te_autocorrect (const TeResult *out, int n)
{
  int lit = -1, best = -1;

  for (int i = 0; i < n; i++) {
    if (out[i].kind == 2)
      lit = i;
    else if (out[i].kind == 0 && best < 0)
      best = i;
  }
  if (best < 0 || lit < 0)
    return -1;
  return out[best].cost + C_FIX < out[lit].cost ? best : -1;
}

/* Буква на той же клавише обычной клавиатуры; 0: в той раскладке там не буква
 * ponytail: х ъ ж э б ю в английской раскладке телефона нет, слова с ними не узнаём */
static uint32_t
other_layout (uint32_t c)
{
  static const char16_t en[] = u"qwertyuiopasdfghjklzxcvbnm", ru[] = u"йцукенгшщзфывапролдячсмить";

  for (int i = 0; en[i]; i++)
    if (en[i] == c || ru[i] == c)
      return en[i] == c ? ru[i] : en[i];
  return 0;
}

int
te_wrong_layout (Te *other, const TeKey *keys, int nk, const TeTouch *t, int n,
                 const TeResult *own, int n_own, TeResult *res)
{
  TeKey k2[MAXKEYS];
  TeTouch t2[TE_MAX_WORD];
  float best = 1e9f;
  int m;

  if (n < 2 || n > TE_MAX_WORD)
    return 0;
  for (int i = 0; i < n_own; i++) {
    best = fminf (best, own[i].cost);
    /* такое слово есть и в своём языке */
    if (own[i].kind == 2 && own[i].cost < C_NEW + C_NEWCH * n)
      return 0;
  }
  nk = nk > MAXKEYS ? MAXKEYS : nk;
  for (int i = 0; i < nk; i++) {
    k2[i] = keys[i];
    if (k2[i].kind == TE_LETTER && !(k2[i].ch = other_layout (k2[i].ch)))
      k2[i].kind = TE_PUNCT;
  }
  for (int i = 0; i < n; i++) {
    t2[i] = t[i];
    if (!(t2[i].ch = other_layout (t[i].ch)))
      return 0;
  }
  te_set_keys (other, k2, nk);
  te_set_context (other, NULL);
  m = te_suggest (other, t2, n, res, 1);
  /* с одним местом в списке там всегда набранное буквально: промахи и чужая раскладка
   * сразу в одном слове бывают слишком редко */
  if (m < 1 || !te_known (other, res->word) || res->cost + C_LAYOUT >= best)
    return 0;
  return n >= 4 && res->cost + C_LAYOUT + C_SURE < best ? 2 : 1;
}

int
te_predict (Te *te, TeResult *out, int max)
{
  int n = 0;

  for (uint32_t i = 0; i < te->ctx_cap; i++)
    if (te->ctx[i].node > te->n)
      n = add_node (te, out, n, max, te->ctx[i].node - te->n, -logf (te->ctx[i].p), 1);
  return n;
}

/* ---------- скольжение ---------- */

#define SMAX   64           /* точек после выравнивания */
#define STOK   700
#define S_HIT  0.45f        /* мимо буквы по пути, доли ширины клавиши */
#define S_LINE 0.42f        /* отход от прямой между буквами */
#define S_DEV  0.08f        /* вес отхода и направления за каждую четверть клавиши пути */
#define S_TURN 0.6f
#define S_TAIL 6.0f         /* с какого места промах дорожает медленнее */
#define S_KNEE 8.0f
#define S_CUT  14.0f
#define S_LM   1.0f         /* вес языка против формы */

typedef struct { uint32_t node; float c; } Tok;

static int
tok_cmp (const void *a, const void *b)
{
  float d = ((const Tok *) a)->c - ((const Tok *) b)->c;
  return d < 0 ? -1 : d > 0;
}

static int
swipe (Te *te, const float *xy, int n, TeResult *out, int max)
{
  enum { HS = 8192 };
  float px[SMAX], py[SMAX], dx[SMAX], dy[SMAX], len = 0, step, u = unit (te), acc = 0;
  static __thread float line[MAXKEYS][MAXKEYS];
  static __thread Tok a[HS / 2], b[HS / 2];
  static __thread int32_t hash[HS];
  float cx[MAXKEYS], cy[MAXKEYS], hit[MAXKEYS];
  int J = 0, na = 0, m = 0;

  if (n < 2 || te->nk == 0)
    return 0;
  for (int i = 1; i < n; i++)
    len += hypotf (xy[2 * i] - xy[2 * i - 2], xy[2 * i + 1] - xy[2 * i - 1]);
  step = fmaxf (len / (SMAX - 3), 0.25f * u);
  px[0] = xy[0], py[0] = xy[1], J = 1;
  for (int i = 1; i < n; i++) {
    float ax = xy[2 * i - 2], ay = xy[2 * i - 1], bx = xy[2 * i], by = xy[2 * i + 1];
    float l = hypotf (bx - ax, by - ay), at = 0;
    while (l > 0 && acc + (l - at) >= step && J < SMAX - 1) {
      at += step - acc, acc = 0;
      px[J] = ax + (bx - ax) * at / l, py[J] = ay + (by - ay) * at / l, J++;
    }
    acc += l - at;
  }
  px[J] = xy[2 * n - 2], py[J] = xy[2 * n - 1], J++;
  for (int j = 0; j < J; j++) {
    int p = j ? j - 1 : 0, q = j < J - 1 ? j + 1 : j;
    float l = hypotf (px[q] - px[p], py[q] - py[p]);
    dx[j] = l > 0 ? (px[q] - px[p]) / l : 0, dy[j] = l > 0 ? (py[q] - py[p]) / l : 0;
  }
  for (int k = 0; k < te->nk; k++)
    center (te, &te->keys[k], &cx[k], &cy[k]);

  memset (hash, -1, sizeof hash);
  for (int j = 0; j < J; j++) {
    int nb = 0, keep;
    float w = step / (0.25f * u), lo;     /* цена пути не зависит от числа точек */

    for (int k = 0; k < te->nk; k++) {
      float ex = (px[j] - cx[k]) / (S_HIT * u), ey = (py[j] - cy[k]) / (S_HIT * u);
      hit[k] = te->keys[k].kind == TE_LETTER ? S_TAIL * log1pf ((ex * ex + ey * ey) / (2 * S_TAIL)) : 1e6f;
      for (int q = 0; q < te->nk; q++)
        line[k][q] = -1;
    }
#define PUT(nd, cc) do { \
      uint32_t _n = (nd); float _c = (cc); uint32_t _h = _n * 2654435761u >> 19; \
      while (hash[_h] >= 0 && b[hash[_h]].node != _n) _h = (_h + 1) & (HS - 1); \
      if (hash[_h] >= 0) { if (_c < b[hash[_h]].c) b[hash[_h]].c = _c; } \
      else if (nb < HS / 2) { b[nb].node = _n; b[nb].c = _c; hash[_h] = nb++; } } while (0)

    if (j == 0) {
      for (uint32_t c = te->child[0]; c < te->child[1]; c++) {
        float alt;
        int k = key_for (te, te->ch[c], &alt);
        if (k >= 0 && hit[k] < S_CUT)
          PUT (c, S_LM * lm (te, c, 0) + alt);
      }
    }
    for (int i = 0; i < na; i++) {
      uint32_t t = a[i].node;
      float alt;
      int kt = key_for (te, te->ch[t], &alt), kp;
      uint32_t par = te->parent[t];

      while (par && (te->ch[par] == '-' || te->ch[par] == '\'')) par = te->parent[par];
      kp = par ? key_for (te, te->ch[par], &alt) : kt;
      if (line[kp][kt] < 0) {
        float vx = cx[kt] - cx[kp], vy = cy[kt] - cy[kp], l = hypotf (vx, vy), ex, ey, dev, turn = 0;
        if (l > 1) {
          float s = ((px[j] - cx[kp]) * vx + (py[j] - cy[kp]) * vy) / (l * l);
          s = s < 0 ? 0 : s > 1 ? 1 : s;
          ex = px[j] - cx[kp] - s * vx, ey = py[j] - cy[kp] - s * vy;
          turn = S_TURN * (1 - (dx[j] * vx + dy[j] * vy) / l);
        } else {
          ex = px[j] - cx[kt], ey = py[j] - cy[kt];
        }
        dev = (ex * ex + ey * ey) / (S_LINE * S_LINE * u * u);
        line[kp][kt] = w * (S_DEV * S_KNEE * log1pf (dev / S_KNEE) + turn);
      }
      PUT (t, a[i].c + line[kp][kt]);
    }
    /* буква достигнута: начинаем путь к следующим; b растёт по ходу цикла */
    for (int i = 0; i < nb; i++) {
      uint32_t t = b[i].node;
      float alt, c0 = b[i].c, h;
      uint16_t ct = te->ch[t];
      int kt = key_for (te, ct, &alt);

      h = kt < 0 ? 0 : hit[kt];
      if (h > S_CUT)
        continue;
      for (uint32_t c = te->child[t]; c < te->child[t + 1]; c++) {
        uint16_t cc = te->ch[c];
        float lmd;
        int kc = key_for (te, cc, &alt);
        if (cc == '-' || cc == '\'') {      /* знак без клавиши: сразу к его детям */
          for (uint32_t d = te->child[c]; d < te->child[c + 1]; d++) {
            float a2;
            if (key_for (te, te->ch[d], &a2) >= 0)
              PUT (d, c0 + h + C_MARK + a2 + S_LM * (lm (te, d, 0) - lm (te, t, 0)));
          }
          continue;
        }
        if (kc < 0)
          continue;
        lmd = S_LM * (lm (te, c, 0) - lm (te, t, 0));
        /* та же клавиша ещё раз: попадание уже оплачено */
        PUT (c, c0 + (kc == kt ? 0.3f : h) + alt + lmd);
      }
    }
#undef PUT
    if (j == J - 1) {
      for (int i = 0; i < nb; i++) {
        uint32_t t = b[i].node;
        float alt;
        int k = key_for (te, te->ch[t], &alt);
        if (te->word[t] != NOWORD && k >= 0 && hit[k] < S_CUT)
          m = add_node (te, out, m, max, t, b[i].c + hit[k] + S_LM * (lm (te, t, 1) - lm (te, t, 0)), 0);
      }
    }
    for (int i = 0; i < nb; i++) {
      uint32_t h = b[i].node * 2654435761u >> 19;
      while (hash[h] >= 0) hash[h] = -1, h = (h + 1) & (HS - 1);
    }
    qsort (b, nb, sizeof *b, tok_cmp);
    lo = nb ? b[0].c : 0;
    for (keep = 0; keep < nb && keep < STOK && b[keep].c < lo + 16; keep++);
    memcpy (a, b, keep * sizeof *a);
    na = keep;
  }
  return m;
}

int
te_swipe (Te *te, const float *xy, int n, TeResult *out, int max)
{
  TeResult r[TE_MAX_RESULTS];
  int m = swipe (te, xy, n, out, max);

  for (int i = 0, k = te->user ? swipe (te->user, xy, n, r, TE_MAX_RESULTS) : 0; i < k; i++)
    m = add_result (out, m, max, &r[i]);
  return m;
}

/* ---------- подстройка ---------- */

void
te_learn (Te *te, float x, float y, uint32_t ch)
{
  float alt, u = unit (te), side, ex, ey;
  int k = key_for (te, ch, &alt), z;
  const TeKey *key;

  if (k < 0)
    return;
  key = &te->keys[k];
  side = 0.5f - (key->x + key->w / 2 - te->x0) / fmaxf (1, te->x1 - te->x0);
  ex = (x - key->x - key->w / 2) / u - PULL_X * side;
  ey = (y - key->y - key->h / 2) / u - DROP_Y;
  if (fabsf (ex) > 1 || fabsf (ey) > 1)
    return;
  z = zone (te, key);
  if (te->off_n[z] < 300)   /* потом скользящее среднее: рука и хват меняются */
    te->off_n[z]++;
  te->off_x[z] += (ex - te->off_x[z]) / te->off_n[z];
  te->off_y[z] += (ey - te->off_y[z]) / te->off_n[z];
}

int
te_learn_load (Te *te, const char *path)
{
  FILE *f = fopen (path, "re");
  float n, x, y;

  memset (te->off_x, 0, sizeof te->off_x);
  memset (te->off_y, 0, sizeof te->off_y);
  memset (te->off_n, 0, sizeof te->off_n);
  if (!f)
    return 0;
  for (int i = 0; i < ZONES && fscanf (f, "%f %f %f", &n, &x, &y) == 3; i++)
    if (n >= 0 && n <= 300 && fabsf (x) <= 1 && fabsf (y) <= 1)
      te->off_n[i] = n, te->off_x[i] = x, te->off_y[i] = y;
  fclose (f);
  return 1;
}

int
te_learn_save (Te *te, const char *path)
{
  char tmp[4096];
  FILE *f;

  if (snprintf (tmp, sizeof tmp, "%s.new", path) >= (int) sizeof tmp || !(f = fopen (tmp, "we")))
    return 0;
  for (int i = 0; i < ZONES; i++)
    fprintf (f, "%.0f %.3f %.3f\n", te->off_n[i], te->off_x[i], te->off_y[i]);
  return fclose (f) == 0 && rename (tmp, path) == 0;
}
