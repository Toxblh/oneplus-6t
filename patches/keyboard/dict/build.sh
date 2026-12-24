#!/bin/sh
# Собирает ru.opk и en.opk. Нужны: python3, hunspell, hunspell-ru-lebedev, hunspell-en_US.
# build.sh КАТАЛОГ_ДАННЫХ КУДА    (скачанное не качается повторно; телефону сеть не нужна)
set -e
here=$(cd "$(dirname "$0")" && pwd); data=$1; out=$2; mkdir -p "$data" "$out"
get() { [ -s "$data/$1" ] || { curl -fL -o "$data/$1.part" "$2" && mv "$data/$1.part" "$data/$1"; }; }
for l in ru:rus:ru_RU en:eng:en_US; do
	IFS=: read -r two three dic <<-X
	$l
	X
	get ${three}_sentences.tsv.bz2 https://downloads.tatoeba.org/exports/per_language/$three/${three}_sentences.tsv.bz2
	get ${two}_full.txt https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/$two/${two}_full.txt
	python3 - "$data" $two $three > "$data/$two.try" <<-'P'
	import bz2, re, sys
	d, two, three = sys.argv[1:]
	w = {l.split()[0].lower() for l in open(f'{d}/{two}_full.txt', encoding='utf-8') if int(l.split()[1]) >= 5}
	for l in bz2.open(f'{d}/{three}_sentences.tsv.bz2', 'rt', encoding='utf-8'):
	    w.update(x.lower() for x in re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", l.split('\t')[2].replace('’', "'")))
	for x in sorted(w):
	    print(x); print(x.capitalize()); len(x) < 6 and print(x.upper())
	P
	LC_ALL=C.UTF-8 hunspell -i utf-8 -d $dic -G "$data/$two.try" | awk '!s[tolower($0)]++' > "$data/$two.ok"
	python3 "$here/build-dict.py" $two "$out/$two.opk" "$data/${three}_sentences.tsv.bz2" "$data/${two}_full.txt" "$data/$two.ok"
done
