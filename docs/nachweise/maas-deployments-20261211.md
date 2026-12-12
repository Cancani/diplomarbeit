# Auswertung der MAAS-Deployments auf der LernMAAS-Anlage

Abfrage am 11.12.2026 über die Tabelle `maasserver_event` der fünf Rack-Controller (MAAS 3.5.3, Paketinstallation). Die Tabelle behält Ereignisse auch von gelöschten Maschinen. Gezählt wird der Statuswechsel nach `Deployed` (Ereignistyp `NODE_CHANGED_STATUS`) sowie die Deploy-Aufforderung (`REQUEST_NODE_START_DEPLOYMENT`). Die Klasse ergibt sich aus dem Hostnamen ohne laufende Nummer. Maschinen je Klasse sind verschiedene Maschinen (system_id) im jeweiligen Monat.

## Abgedeckter Zeitraum

| Rack | Controller | Ereignisse | ältestes | neuestes |
| --- | --- | ---: | --- | --- |
| 1 | cloud-au-2 | 242 063 | 10.02.2025 | 10.12.2026 |
| 2 | cloud-au-09 | 181 399 | 12.02.2025 | 11.12.2026 |
| 3 | cloud-au-16 | 66 923 | 12.02.2025 | 10.12.2026 |
| 4 | cloud-au-23 | 85 309 | 13.02.2025 | 11.12.2026 |
| 5 | cloud-au-30 | 1 338 810 | 13.02.2025 | 11.12.2026 |

Alle fünf Installationen stammen vom Februar 2025; die Ereignistabellen reichen bis zur Installation zurück. Alle Deployments stammen auf jedem Controller von einem einzigen MAAS-Benutzer.

## Gesamt (10.02.2025 bis 11.12.2026)

| Rack | Deploy-Aufforderungen | davon Deployed | fehlgeschlagen |
| --- | ---: | ---: | ---: |
| 1 | 188 | 175 | 0 |
| 2 | 141 | 135 | 0 |
| 3 | 162 | 150 | 0 |
| 4 | 176 | 170 | 0 |
| 5 | 244 | 230 | 5 |
| Summe | 911 | 860 | 5 |

## Nach Semester (Annahme: FS Februar bis Juli, HS August bis Januar)

In der wirtschaftlichen Betrachtung der Dokumentation zählt der Juli zum folgenden Herbstsemester. Die drei vollen Semester FS 2025 bis FS 2026 umfassen dann 612 Maschinen in 26 Klassenumgebungen statt 684 in 29, weil die drei Klassenumgebungen m169-PE25a, PE25b und PE25d vom Juli 2026 zum HS 2026/27 zählen.

Klassenumgebungen ohne Hosts (`cloud-au-*`), Testpools (`*-test`, `m300-doatest`), zufällige MAAS-Namen und die Messläufe der Diplomarbeit (`daref-*`, `m254-da01`, `m254-mess01`).

| Semester | Deployed-Ereignisse | Klassenumgebungen | Maschinen in Klassen | Racks genutzt |
| --- | ---: | ---: | ---: | --- |
| FS 2025 | 564 | 17 | 386 | 1 bis 5 |
| HS 2025/26 | 89 | 3 | 87 | 1, 4 |
| FS 2026 | 213 | 9 | 211 | 1 bis 4 (Rack 5: 1 Einzelmaschine) |
| HS 2026/27 bis 11.12. | 61 | 1 | 26 | 4 (Rack 5: 10 Messläufe) |

In FS 2025 enthalten die 564 Ereignisse den Aufbau der Anlage: 30 Host-Deployments, rund 30 Testmaschinen und auf Rack 5 viele Wiederholungen (126 Aufforderungen für 66 Maschinen im Februar 2025).

## Klassenumgebungen je Semester

FS 2025: m169-ICT-PE25 (Rack 1, 24; Rack 2, 48), m254-ap23d (30), m437-ict22a (9), m437-ict24a (10), m169-PE23a, PE23b, PE24a, PE24b (je 24), m169-PE23d (24), m122-ap24b (30), m437-ICT23d (23), m122-pe24b (24), m122-pe24e (25), m431-pe24e (24), m122-wup24a (18), m114-wup24a (1).

HS 2025/26: m254-ap23d (30), m431-ap25b (39), m431-wup25 (18).

FS 2026: m254-ap24b (25), m437-ICT25b-CAL (20), m254-pe24e (23), m437-ICT25c (24), m254-ap24c (29), m254-wup25a (18), m169-PE25a, PE25b, PE25d (je 24, Juli 2026).

HS 2026/27: m321-ap23c (26, August 2026).

## Rohdaten je Rack und Monat (Deployed-Ereignisse, verschiedene Maschinen)

Rack 1: 2025-02 41/35, 2025-05 60/30, 2025-11 71/69, 2026-02 45/45, 2026-11 1/1
Rack 2: 2025-02 60/60, 2025-03 30/20, 2025-06 4/3, 2026-02 47/47
Rack 3: 2025-02 108/108 (114 Aufforderungen), 2026-07 48/48
Rack 4: 2025-02 36/36, 2025-11 18/18, 2026-02 47/47, 2026-03 1/1, 2026-07 24/24, 2026-08 48/28, 2026-09 2/2
Rack 5: 2025-02 125/65, 2025-04 2/2, 2025-05 74/73, 2025-06 5/5, 2025-07 19/19, 2026-02 1/1, 2026-09 3/3, 2026-10 3/3, 2026-12 4/4

Auffälligkeit: Rack 1 zeigt im November 2025 71 Deployed-Ereignisse bei 41 Deploy-Aufforderungen. Für Aussagen je Klasse werden deshalb verschiedene Maschinen gezählt, nicht Ereignisse.

Die vollständigen Ausgaben bewahre ich ausserhalb des Repositorys auf. Die Abfrage erfolgte mit zwei Shell-Skripten, die auf den Controllern lesend auf die Datenbank zugreifen; sie liegen bei den Ausgaben.
