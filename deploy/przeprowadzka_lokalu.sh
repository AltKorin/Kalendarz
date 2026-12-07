#!/usr/bin/env bash
# Przeprowadzka lokalu między instalacjami (np. samiswoi-prod → kalendarz-prod). Logika i prawa: przyjecia/przenosiny.py.
#   deploy/przeprowadzka_lokalu.sh ZRODLO CEL            # próba: eksport + import wycofany, liczniki
#   deploy/przeprowadzka_lokalu.sh ZRODLO CEL --zapisz   # kopia bazy celu, potem import
# Źródło nie potrzebuje nowej wersji (serwis idzie przez manage.py shell); cel musi mieć komendę import_lokalu.
# Firma (uuid z Konta) = firma lokalu w źródle. Plik z danymi (dane klientów!) zostaje w deploy/backups/ (600).
set -euo pipefail
zrodlo=$1 cel=$2 zapisz=${3:-}
mkdir -p deploy/backups && chmod 700 deploy/backups
plik=deploy/backups/lokal-$zrodlo-$(date +%F-%H%M).json
umask 077
{ cat przyjecia/przenosiny.py
  echo 'import json; l = Lokal.objects.get(demo_do__isnull=True); print(json.dumps(eksportuj(l) | {"firma": l.firma}, ensure_ascii=False))'
} | ssh "$zrodlo" 'cd /opt/kalendarz && docker compose exec -T app python manage.py shell -v 0 -c "$(cat)"' > "$plik"
firma=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["firma"] or "")' "$plik")
[ -n "$firma" ] || { echo "Lokal w $zrodlo nie ma firmy z Konta — przerwane."; exit 1; }
echo "Eksport: $plik (firma $firma)"
if [ "$zapisz" = --zapisz ]; then
  ssh "$cel" 'cd /opt/kalendarz && docker compose exec -T app python -c "import sqlite3; s=sqlite3.connect(\"/data/db.sqlite3\"); d=sqlite3.connect(\"/data/kopia.sqlite3\"); s.backup(d); d.close()" \
    && k=deploy/backups/przed-przeprowadzka-$(date +%F-%H%M).sqlite3 && docker compose cp app:/data/kopia.sqlite3 "$k" && chmod 600 "$k" && echo "Kopia celu: $k"'
fi
ssh "$cel" "cd /opt/kalendarz && docker compose exec -T app python manage.py import_lokalu - --firma $firma $zapisz" < "$plik"
