#!/bin/sh
# Apply the rehearsed Q3 fix to the scorer (human-run). Undo: sh apply.sh undo
set -e
SELF="$(cd "$(dirname "$0")" && pwd)"; PATCH="$SELF/q3.patch"
ROOT="${Q3_ROOT:-$(cd "$SELF/../../.." && pwd)}"; cd "$ROOT"
case "${1:-apply}" in apply) R=""; WANT=0 ;; undo) R="-R"; WANT=1 ;; *) echo "usage: apply.sh [apply|undo]"; exit 2 ;; esac
have=0; grep -q centre_bar_plateaus loop/oracle/oracle.py && have=1
[ "$have" = "$WANT" ] || { echo "nothing to do (fix already $([ $have = 1 ] && echo applied || echo absent))"; exit 0; }
(cd loop/oracle && sha256sum -c LOCK.sha256 --quiet) || { echo "scorer checksum fails BEFORE the change: stop"; exit 1; }
chmod u+w loop/oracle loop/oracle/oracle.py loop/oracle/LOCK.sha256
patch $R --no-backup-if-mismatch loop/oracle/oracle.py < "$PATCH"
PYTHONDONTWRITEBYTECODE=1 python3 -c 'import importlib.util as u; s=u.spec_from_file_location("oracle","loop/oracle/oracle.py"); m=u.module_from_spec(s); s.loader.exec_module(m); m.relock()'
(cd loop/oracle && sha256sum -c LOCK.sha256 --quiet)
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s loop/oracle/tests -q
echo "DONE: ${1:-apply}"
