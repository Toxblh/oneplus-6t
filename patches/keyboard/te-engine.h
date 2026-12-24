/*
 * te-engine: вероятностные попадания, исправление слов и набор скольжением.
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Без GLib и GTK: один и тот же код работает в stevia и в стенде.
 * Координаты в пикселях виджета. Буквы: строчные, Юникод.
 */
#pragma once
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define TE_MAX_WORD 32
#define TE_MAX_RESULTS 8

typedef enum { TE_LETTER, TE_SPACE, TE_PUNCT, TE_HARD } TeKind; /* HARD: Backspace, Shift, Enter… */

typedef struct {
  uint32_t ch;              /* буква; для остальных 0 */
  int32_t  kind;
  float    x, y, w, h;      /* нарисованный прямоугольник */
} TeKey;

typedef struct {
  float    x, y;            /* x < -1000: место неизвестно, буква точная */
  uint32_t ch;              /* буква, которая появилась на экране */
} TeTouch;

typedef struct {
  uint32_t word[TE_MAX_WORD + 1];
  float    cost;            /* -ln p, меньше лучше */
  int32_t  flag;            /* 0 строчное, 1 с большой, 2 всё большими */
  int32_t  kind;            /* 0 слово целиком, 1 продолжение, 2 набрано как есть */
} TeResult;

typedef struct _Te Te;

Te  *te_new         (const char *dict_path);
void te_free        (Te *te);
/* Словарь из своих слов человека: по возрастанию кодов, без повторов; cost: -ln p, flag как в TeResult */
Te  *te_new_words   (const uint32_t *const *words, const float *cost, const int *flag, int n);
/* Искать и среди них; NULL: только в основном. user принадлежит вызвавшему */
void te_set_user    (Te *te, Te *user);
void te_set_keys    (Te *te, const TeKey *keys, int n);
/* prev: предыдущее слово; NULL: неизвестно; "": начало фразы */
void te_set_context (Te *te, const uint32_t *prev);
/* Какую клавишу имели в виду. lm = 0: без языка (пароли, терминал) */
int  te_resolve     (Te *te, float x, float y, const TeTouch *before, int n, int lm);
int  te_suggest     (Te *te, const TeTouch *t, int n, TeResult *out, int max);
/* Стоит ли заменить набранное на out[i]; -1: оставить */
int  te_autocorrect (const TeResult *out, int n);
/* Забыли переключить раскладку («ghbdtn»). other: словарь второго языка; keys, t, own: то, что
 * набрано и найдено в своём. 0: нет, 1: стоит подсказать *res, 2: можно менять самим */
int  te_wrong_layout (Te *other, const TeKey *keys, int nk, const TeTouch *t, int n,
                      const TeResult *own, int n_own, TeResult *res);
int  te_swipe       (Te *te, const float *xy, int n, TeResult *out, int max);
int  te_predict     (Te *te, TeResult *out, int max);
int  te_known       (Te *te, const uint32_t *word);
/* Подстройка под руку: только средние смещения по 15 зонам, без букв и текста */
void te_learn       (Te *te, float x, float y, uint32_t ch);
int  te_learn_load  (Te *te, const char *path);
int  te_learn_save  (Te *te, const char *path);

#ifdef __cplusplus
}
#endif
