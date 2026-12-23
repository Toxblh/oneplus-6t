#!/bin/sh
# apply.sh СПИСОК: наложить патчи из СПИСКА (пути от patches/) на дерево ядра в текущем каталоге
set -eu
P=$(cd "$(dirname "$0")/.." && pwd)
while read -r p; do
	case "$p" in ''|'#'*) continue ;; esac
	patch -p1 --no-backup-if-mismatch -i "$P/$p" > .apply.log 2>&1 || { echo "НЕ ЛЁГ $p"; cat .apply.log; exit 1; }
	echo "ok $p$(grep -oE 'with fuzz [0-9]+|offset -?[0-9]+ lines?' .apply.log | sort -u | paste -sd, | sed 's/^./ (&/;s/$/)/;s/^)$//')"
done < "${1:-$P/kernel-op6t2/series}"
rm -f .apply.log
