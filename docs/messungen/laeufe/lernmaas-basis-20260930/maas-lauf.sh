#!/bin/bash
# LernMAAS-Referenzlauf mit einem Befehl.
#
# Führt die unveränderten Werkzeuge der Basisserie der Reihe nach aus
# (maas-beobachten.py, createvms-original.sh), prüft die Anmeldung auf der
# Maschine und baut danach genau die Maschine und den Pool dieses Laufs ab.
# Von Hand bleiben: zweimal Enter und die Schritte in der MAAS-Oberfläche.
#
# Aufruf:  bash maas-lauf.sh b05          ganzer Lauf
#          bash maas-lauf.sh b05 abbau    nur Abbau eines angefangenen Laufs
set -Eeuo pipefail

LAUF=${1:-}
MODUS=${2:-lauf}
if ! [[ $LAUF =~ ^b(0[1-9]|[1-9][0-9])$ ]] || ! [[ $MODUS == lauf || $MODUS == abbau ]]; then
  echo "Aufruf: bash maas-lauf.sh b05   (oder: bash maas-lauf.sh b05 abbau)"
  exit 1
fi

ROOT=~/diplomarbeit-laeufe/lernmaas-basis-20260930
DIR=$ROOT/maas-$LAUF-20260930
NAME=daref-01-da20260930$LAUF
POOL=daref-da20260930$LAUF
ZONE=10-1-45-0
KEY=~/.ssh/diplomarbeit-lernmaas-20260930
OBS=""
HINT=""

jetzt() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }

aufraeumen() {
  if [ -n "$HINT" ]; then kill "$HINT" 2>/dev/null || true; fi
  if [ -n "$OBS" ]; then kill "$OBS" 2>/dev/null || true; fi
}

stopp() {
  echo
  echo "STOPP in Zeile $1. Der Lauf $LAUF ist so nicht gültig."
  echo "Nichts von Hand löschen. Diese Ausgabe an Claude schicken."
  aufraeumen
}
trap 'stopp $LINENO' ERR
trap 'stopp $LINENO; exit 130' INT

# Vorab gedrückte Tasten verwerfen, damit kein Schritt von selbst bestätigt wird.
frage() {
  while read -r -t 0; do read -r -t 0.2 _ || break; done
  printf '%s' "$1"
  read -r _
}

# Löscht nur die Maschine und den Pool dieses Laufs und prüft das Ergebnis.
abbau() {
  cd "$DIR"
  local id="" poolid=""
  if [ -s system-id.txt ]; then
    id=$(cat system-id.txt)
  else
    id=$(maas ubuntu machines read | jq -r --arg n "$NAME" '[.[] | select(.hostname == $n) | .system_id] | if length == 1 then .[0] else "" end')
  fi
  if [ -n "$id" ]; then
    maas ubuntu machine read "$id" | jq '{system_id, hostname, status_name, pool: {id: .pool.id, name: .pool.name}, pod: {id: .pod.id, name: .pod.name}, cpu_count, memory}' > inventar-vor-abbau.json
    test "$(jq -r .hostname inventar-vor-abbau.json)" = "$NAME"
    test "$(jq -r .pool.name inventar-vor-abbau.json)" = "$POOL"
    jetzt > vm-loeschaufruf-start-utc.txt
    maas ubuntu machine delete "$id" > vm-loeschen.txt
    jetzt > vm-loeschaufruf-ende-utc.txt
  else
    echo "Keine Maschine $NAME vorhanden."
  fi
  poolid=$(maas ubuntu resource-pools read | jq -r --arg p "$POOL" '[.[] | select(.name == $p) | .id] | if length == 1 then .[0] else "" end')
  if [ -n "$poolid" ]; then
    maas ubuntu resource-pool delete "$poolid" > pool-loeschen.txt
  else
    echo "Kein Pool $POOL vorhanden."
  fi
  maas ubuntu machines read | jq '[.[] | {system_id, hostname, pool: {id: .pool.id, name: .pool.name}}]' > maschinen-nachher.json
  maas ubuntu resource-pools read | jq '[.[] | {id, name}]' > pools-nachher.json
  maas ubuntu pods read | jq '[.[] | {id, name, total, used, available}]' > hosts-nachher.json
  jq -e --arg n "$NAME" 'all(.[]; .hostname != $n)' maschinen-nachher.json > /dev/null
  jq -e --arg p "$POOL" 'all(.[]; .name != $p)' pools-nachher.json > /dev/null
  jetzt > abbau-kontrolle-utc.txt
  echo "Abbau geprüft: $NAME und $POOL sind weg. Maschinen jetzt: $(jq length maschinen-nachher.json), vor dem Lauf: $(jq length maschinen-vorher.json)."
}

auswertung() {
  python3 - "$DIR" <<'PY'
import json
import sys
from datetime import datetime
from pathlib import Path

d = Path(sys.argv[1])


def t(text):
    return datetime.fromisoformat(text.strip().replace('Z', '+00:00'))


def dauer(a, b):
    return '%9.3f s' % (b - a).total_seconds()


start = t((d / 'start-utc.txt').read_text())
erst = {}
for zeile in (d / 'statusbeobachtung.jsonl').read_text().splitlines():
    satz = json.loads(zeile)
    status = satz.get('status_name')
    if status and status not in erst:
        erst[status] = t(satz['time_utc'])
http = None
for zeile in (d / 'http-create.jsonl').read_text().splitlines():
    satz = json.loads(zeile)
    if satz.get('event') == 'ready_observed':
        http = t(satz['time_utc'])
        break
abbau_start = t((d / 'abbau-start-utc.txt').read_text())
kontrolle = t((d / 'abbau-kontrolle-utc.txt').read_text())
print()
print('Zeiten des Laufs (aus den Dateien im Laufordner)')
print('  Aufbau bis HTTP                      ', dauer(start, http))
print('    Start bis Ready                    ', dauer(start, erst['Ready']))
print('    Ready bis Deploying (Oberfläche)   ', dauer(erst['Ready'], erst['Deploying']))
print('    Deploying bis HTTP                 ', dauer(erst['Deploying'], http))
print('  Abbau mit Nachkontrolle              ', dauer(abbau_start, kontrolle))
PY
}

if [[ $MODUS == abbau ]]; then
  if [ ! -d "$DIR" ]; then echo "Laufordner fehlt: $DIR"; exit 1; fi
  if [ -e "$DIR/abbau-kontrolle-utc.txt" ]; then echo "Der Abbau von $LAUF ist schon geprüft."; exit 0; fi
  frage "Enter löscht nur $NAME und $POOL: "
  abbau
  exit 0
fi

# 1 Vorbereitung: ändert nichts in MAAS.
cd "$ROOT"
python3 maas-beobachten.py prepare "$LAUF"
cd "$DIR"

echo
echo "Lauf $LAUF: Maschine $NAME, Pool $POOL, Zone $ZONE."
echo "----- Text für das Cloud-init-Feld. Jetzt markieren und kopieren. -----"
cat cloud-init-referenz.yaml
echo "----- Ende des Textes -----"
echo "Regel: In der Oberfläche erst etwas tun, wenn unten READY erscheint."
frage "Enter startet die Messung und führt createvms aus: "

# 2 Beobachter starten. Er setzt den Startmarker, danach folgt createvms.
echo "Hinweis: Die nächsten Zeilen zu Stoppuhr und zweitem Terminal stammen vom Beobachter. Du musst dafür nichts tun."
echo | python3 "$ROOT/maas-beobachten.py" observe "$LAUF" &
OBS=$!
for _ in $(seq 1 600); do
  if [ -e start-utc.txt ]; then break; fi
  if ! kill -0 "$OBS" 2>/dev/null; then break; fi
  sleep 0.1
done
test -e start-utc.txt

PROFILE=ubuntu bash createvms-original.sh config-referenz.yaml daref 1 "da20260930$LAUF" 0 2>&1 | tee erstellen.txt
echo
grep -q '"system_id"' erstellen.txt
echo "Maschine ist angelegt. Jetzt warten, bis READY erscheint. Das dauert rund 3 Minuten."

# 3 Hinweis, sobald die Maschine Ready ist.
(
  trap - ERR INT
  set +e
  until grep -q '"status_name": "Ready"' statusbeobachtung.jsonl 2>/dev/null; do
    kill -0 "$OBS" 2>/dev/null || exit 0
    sleep 1
  done
  printf '\a\n>>> READY. Jetzt in der Oberfläche: auf Pool %s filtern, Zone %s setzen,\n>>> Deploy mit Ubuntu 24.04 LTS, kopierten Text ins Cloud-init-Feld, bestätigen.\n\n' "$POOL" "$ZONE"
) &
HINT=$!

# 4 Der Beobachter endet mit «HTTP erfolgreich».
wait "$OBS"
OBS=""
kill "$HINT" 2>/dev/null || true
HINT=""

# 5 Anmeldung auf der Maschine prüfen.
echo
echo "Prüfe die Anmeldung auf der Maschine."
versuch=1
until ssh -n -i "$KEY" -o BatchMode=yes -o ConnectTimeout=20 -o UserKnownHostsFile=known_hosts -o StrictHostKeyChecking=accept-new ubuntu@"$(cat vm-ip.txt)" 'date; hostname; id; systemctl is-active testdienst.service; systemctl cat testdienst.service; lsblk -b -o NAME,TYPE,SIZE' > ssh-pruefung.txt; do
  if [ "$versuch" -ge 3 ]; then
    echo "Die Anmeldung ist nach 3 Versuchen nicht gelungen."
    false
  fi
  echo "Anmeldung noch nicht möglich (Versuch $versuch). Neuer Versuch in 5 Sekunden."
  versuch=$((versuch + 1))
  sleep 5
done
cat ssh-pruefung.txt
grep -qx "$NAME" ssh-pruefung.txt
grep -qx "active" ssh-pruefung.txt
echo "Anmeldung in Ordnung."

# 6 Abbau.
echo
frage "Enter startet den Abbau. Gelöscht werden nur $NAME und $POOL: "
echo | python3 "$ROOT/maas-beobachten.py" mark-delete "$LAUF" > /dev/null
echo
echo "Abbau läuft."
abbau

# 7 Zeiten anzeigen.
auswertung || echo "Die Zeiten konnten nicht angezeigt werden. Die Dateien liegen im Laufordner."
echo
echo "Lauf $LAUF ist fertig. Diese Ausgabe an Claude schicken."
