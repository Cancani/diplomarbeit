<div align="center">

# Agentenbasierte Hybrid-Cloud-Bereitstellung von Lernumgebungen

**Diplomarbeit ITCNE24: eine YAML-Definition, ein Agent, zwei Plattformen (Kubernetes mit KubeVirt und AWS EC2), verbunden über MCP**

<p>
<a href="https://github.com/Cancani/diplomarbeit/actions/workflows/docs.yaml"><img src="https://github.com/Cancani/diplomarbeit/actions/workflows/docs.yaml/badge.svg" alt="docs" /></a>
</p>

<p>
<img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
<img src="https://img.shields.io/badge/3.12-blue?style=for-the-badge" alt="3.12" />
<img src="https://img.shields.io/badge/Kubernetes-326CE5?style=for-the-badge&logo=kubernetes&logoColor=white" alt="Kubernetes" />
<img src="https://img.shields.io/badge/KubeVirt-00AAB5?style=for-the-badge&logo=kubernetes&logoColor=white" alt="KubeVirt" />
<img src="https://img.shields.io/badge/AWS_EC2-FF9900?style=for-the-badge&logo=amazonec2&logoColor=white" alt="AWS EC2" />
<img src="https://img.shields.io/badge/MCP-000000?style=for-the-badge&logo=modelcontextprotocol&logoColor=white" alt="MCP" />
<img src="https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite" />
<img src="https://img.shields.io/badge/MkDocs_Material-526CFE?style=for-the-badge&logo=materialformkdocs&logoColor=white" alt="MkDocs Material" />
</p>

</div>

---

## Dokumentation

Die Projektdokumentation ist als Website unter [cancani.com/diplomarbeit](https://cancani.com/diplomarbeit/) veröffentlicht. Die Tabelle nennt alle Unterlagen der Arbeit, jeweils mit der Datei im Repository und der Seite auf der Website.

| Unterlage | Inhalt | Repository | Website |
| --- | --- | --- | --- |
| Management Summary | Kurzfassung für die Geschäftsleitung mit Ausgangslage, Ergebnissen und Empfehlungen | [PDF](./docs/F_DA_Management%20Summary%20Efekan%20Demirci%20ITCNE24.pdf) | [PDF](https://cancani.com/diplomarbeit/F_DA_Management%20Summary%20Efekan%20Demirci%20ITCNE24.pdf) |
| Dokumentation | Hauptdokument mit Projektmanagement, Analyse und Konzept, Umsetzung, Ergebnissen, Übertragbarkeit, Wirtschaftlichkeit, Fazit und Ausblick | [Markdown](./docs/dokumentation.md) | [Seite](https://cancani.com/diplomarbeit/dokumentation/) |
| Runbook | Betriebsunterlage mit Voraussetzungen, Bedienung, Fehleranalyse, Wiederaufnahme und Abbau | [Markdown](./docs/runbook.md) | [Seite](https://cancani.com/diplomarbeit/runbook/) |
| Schulung | Einführung für Lehrpersonen mit Befehlsbaukasten | [HTML](./docs/schulung/index.html) | [Seite](https://cancani.com/diplomarbeit/schulung/) |
| Schulungsunterlagen | Benutzerinstruktionsplanung, Lernunterlage und Präsentation der Schulung | [Ordner](./docs/schulung/unterlagen/) | [Abschnitt Unterlagen](https://cancani.com/diplomarbeit/schulung/#unterlagen) |
| Fachmodell | JSON-Schema der plattformneutralen Lernumgebungsdefinition | [JSON-Schema](./modell/lernumgebung-v1.schema.json) | – |
| Messläufe | Ergebnisse, Zeiten, Laufangaben und Prüfsummen der formalen Serien | [Ordner](./docs/messungen/laeufe/) | – |
| Nachweise | Nachweisauszüge der Messungen und Prüfungen mit Prüfsummen | [Ordner](./docs/nachweise/) | – |
| Projektboard | Backlog mit User Stories, Sprints und Status der Arbeit | [GitHub Projects](https://github.com/users/Cancani/projects/7) | [Registerkarte Projektboard](https://github.com/users/Cancani/projects/7) |

---

## Schnelleinstieg

Wer nicht die ganze Dokumentation lesen will, findet hier die wichtigsten Stellen:

- [Ergebnis im Überblick](https://cancani.com/diplomarbeit/dokumentation/#51-ergebnis-im-uberblick): was der Proof of Concept auf beiden Plattformen erreicht hat.
- [Vergleich mit LernMAAS](https://cancani.com/diplomarbeit/dokumentation/#54-vergleich-mit-lernmaas): Aufbau- und Abbauzeiten gegenüber dem heutigen Verfahren.
- [Bewertung der MCP-Anbindung](https://cancani.com/diplomarbeit/dokumentation/#55-bewertung-der-mcp-anbindung): Nutzen und Aufwand von MCP gegenüber direkten Aufrufen.
- [Übertragbarkeit in den Produktivbetrieb](https://cancani.com/diplomarbeit/dokumentation/#61-ubertragbarkeit-in-den-produktivbetrieb): was für einen Einsatz an der TBZ bleibt und was angepasst werden muss.
- [Wirtschaftliche Betrachtung](https://cancani.com/diplomarbeit/dokumentation/#62-wirtschaftliche-betrachtung): Kosten und Nutzen, Ressourcen, Skalierbarkeit und Nachhaltigkeit.
- [Zielerreichung](https://cancani.com/diplomarbeit/dokumentation/#72-zielerreichung): Erfolgskriterien mit Nachweis, ergänzt durch die [Abnahmematrix der Erfolgskriterien](https://cancani.com/diplomarbeit/dokumentation/#abnahmematrix-der-erfolgskriterien).
- [Fazit und Ausblick](https://cancani.com/diplomarbeit/dokumentation/#7-fazit-und-ausblick): Antworten auf die zwei Fragen und Empfehlungen für die Weiterentwicklung.
- [Architekturentscheide (ADRs)](https://cancani.com/diplomarbeit/dokumentation/#architekturentscheide-adrs): die wichtigsten technischen Entscheide mit Begründung.
- [Bedienung im Runbook](https://cancani.com/diplomarbeit/runbook/#bedienung): die vier Befehle create, status, reset und delete im Betrieb.

---

## Kurzbeschreibung

Die Technische Berufsschule Zürich stellt für den Unterricht virtuelle Übungsumgebungen bereit. Das heutige Verfahren mit MAAS und LernMAAS ist auf die lokale Infrastruktur abgestimmt. Für eine Bereitstellung auf einer anderen Plattform müssten die technischen Aufrufe und Teile der Konfiguration angepasst werden.

Diese Diplomarbeit baut als Proof of Concept einen Agenten, der eine Lernumgebung aus derselben YAML-Definition auf Kubernetes mit KubeVirt und auf AWS EC2 bereitstellt. Der Agent prüft die Definition gegen ein JSON-Schema, speichert Modell, Auftrag und Ressourcen in SQLite und spricht die Plattformadapter über MCP an. Mit Agent ist ein Programm mit festen Regeln gemeint, keine Sprachmodellentscheidung.

Die Arbeit beantwortet zwei Fragen:

1. Lässt sich eine reduzierte Lernumgebung mit derselben Definition auf KubeVirt und AWS bereitstellen?
2. Welchen Nutzen und welchen zusätzlichen Aufwand bringt MCP gegenüber direkten Aufrufen der Plattformadapter?

Die Ziele und die Erfolgskriterien dazu stehen in der Dokumentation unter [Ziele und Erfolgskriterien](https://cancani.com/diplomarbeit/dokumentation/#14-ziele-und-erfolgskriterien).

---

## Sprint Status

| Sprint | Zeitraum | Sprint Ziel | Status |
| --- | --- | --- | --- |
| Sprint 1 | 14.09. bis 18.10.2026 | Ausgangsmessungen, lokaler Referenzlauf, AWS-Smoke-Test, Architekturentwurf | ![status](https://img.shields.io/badge/done-brightgreen?style=flat-square) |
| Sprint 2 | 19.10. bis 15.11.2026 | Modell und Agent, lokaler Lebenszyklus, automatisiertes create, status und delete auf AWS | ![status](https://img.shields.io/badge/done-brightgreen?style=flat-square) |
| Sprint 3 | 16.11. bis 18.12.2026 | AWS-Reset und Wiederaufnahme, sechs formale PoC-Läufe, Schulung, Bewertung, Abgabe | ![status](https://img.shields.io/badge/done-brightgreen?style=flat-square) |

Wie die Sprints verlaufen sind, beschreibt die Dokumentation unter [Verlauf der drei Sprints](https://cancani.com/diplomarbeit/dokumentation/#23-verlauf-der-drei-sprints).

---

## Architektur auf einen Blick

Die Kommandozeile nimmt Definition und Zielplattform entgegen. Der Agent validiert die Eingabe, führt den Zustand und ruft den Adapter der gewählten Plattform als eigenen Prozess über MCP auf. Die Adapter übersetzen die fachliche Definition in Kubernetes- beziehungsweise AWS-Ressourcen.

```mermaid
flowchart TD
    Eingabe["CLI und YAML-Definition"] --> Agent["Agent: Validierung und Lebenszyklus"]
    Agent <--> Zustand[("SQLite: Modell, Auftrag, Ressourcen-IDs")]
    Agent -->|MCP über stdio| KubeVirtAdapter["KubeVirt-Adapter"]
    Agent -->|MCP über stdio| AWSAdapter["AWS-Adapter"]
    Agent -->|HTTP-Prüfung| Testdienst["HTTP-Testdienst der VM"]
    KubeVirtAdapter -->|kubectl| KubeVirt["Kubernetes mit KubeVirt"]
    AWSAdapter -->|Boto3| AWS["AWS EC2"]
    Status["MCP-Statusserver, nur lesend"] --> Zustand
```

Ein Erstellungsbefehl durchläuft immer dieselben Stationen: Modell prüfen, Auftrag speichern, Ressourcen über den Adapter anlegen, Kennungen sichern und den HTTP-Testdienst prüfen, bis er antwortet. Die ganze Architektur beschreibt die Dokumentation unter [Zielarchitektur](https://cancani.com/diplomarbeit/dokumentation/#35-zielarchitektur), die Begründungen stehen in den [Architekturentscheiden (ADRs)](https://cancani.com/diplomarbeit/dokumentation/#architekturentscheide-adrs).

![Sequenzdiagramm mit Bedienperson, Agent, MCP-Adapter, Plattform und Lernumgebung](docs/bilder/diagramme/sequenz-weg-eines-befehls.png)

---

## Tech Stack

| Bereich | Technologie |
| --- | --- |
| Lokale Plattform | MicroK8s mit KubeVirt und CDI |
| Public Cloud | AWS EC2 im Learner Lab |
| Agent und Adapter | Python 3.12, PyYAML, jsonschema, Boto3 |
| Adapterkommunikation | MCP über stdio mit dem MCP-Python-SDK |
| Zustandsspeicher | SQLite, eine Datei, kein eigener Server |
| Fachmodell | YAML-Definition mit JSON-Schema Draft 2020-12 |
| Tests | unittest, ausgeführt im docs-Workflow |
| Doku | MkDocs Material auf GitHub Pages |

---

## Schnellstart

Der erprobte Betriebsweg führt per SSH auf den lokalen Clusterknoten. Voraussetzungen für KubeVirt sind Python 3.12 mit venv, Git, berechtigter MicroK8s-Zugriff sowie KubeVirt, CDI und die Speicherklasse `microk8s-hostpath`. Für AWS kommt eine lokale Konfigurationsdatei mit Profil, Region, Konto und Netz hinzu, wie in der Dokumentation beschrieben.

```bash
# 1. Repository klonen und Python-Umfeld einrichten
git clone https://github.com/Cancani/diplomarbeit.git
cd diplomarbeit
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

# 2. Definition prüfen, ohne Infrastruktur zu verändern
python scripts/modell-pruefen.py modell/beispiele/referenz.yaml
python scripts/modell-pruefen.py modell/beispiele/ungueltig-ram.yaml

# 3. Hilfe und Erreichbarkeit der Plattform prüfen
python -m agent --help
python -m agent platform-status --platform kubevirt

# 4. Lebenszyklus einer Lernumgebung
python -m agent create modell/beispiele/referenz.yaml --platform kubevirt --name demo-01
python -m agent status --name demo-01
python -m agent reset --name demo-01
python -m agent delete --name demo-01

# 5. Dieselbe Definition auf AWS
python -m agent create modell/beispiele/referenz.yaml --platform aws --name cloud-01
python -m agent status --name cloud-01
python -m agent delete --name cloud-01
```

Die Plattform wird nur bei `create` gewählt. `status`, `reset` und `delete` lesen sie aus dem gespeicherten Lauf. Mit `--count` und `--parallel` entstehen mehrere Lernumgebungen als Gruppe, mit `--json` liefert jeder Befehl eine maschinenlesbare Ausgabe. Nach einem Abbruch nennt die Ausgabe eine Operationskennung, mit der derselbe Befehl den Auftrag fortsetzt. Voraussetzungen, Fehleranalyse und Wiederaufnahme beschreibt das [Runbook](https://cancani.com/diplomarbeit/runbook/).

Die Tests laufen ohne Cluster und ohne AWS-Konto:

```bash
python -m unittest discover -s tests -q
python scripts/check-repository.py
```

---

## Ergebnisse in Kürze

Auf beiden Plattformen bestanden je drei aufeinanderfolgende Läufe mit create, reset und delete ohne manuelle Korrektur. Die Tabelle zeigt die Mediane für die Referenzumgebung mit einer VM. Alle Läufe stehen unter [Formale PoC-Serien](https://cancani.com/diplomarbeit/dokumentation/#53-formale-poc-serien), die Einordnung unter [Vergleich mit LernMAAS](https://cancani.com/diplomarbeit/dokumentation/#54-vergleich-mit-lernmaas).

| Phase | LernMAAS | Agent auf KubeVirt | Agent auf AWS |
| --- | ---: | ---: | ---: |
| Aufbau bis HTTP-Bereitschaft | 532 s (515 s ohne manuelles Deployment) | 106 s | 61 s |
| Endgültiger Abbau mit Nachkontrolle | 17 s | 47 s | 228 s |

Der Aufbau war mit dem Agenten auf beiden Plattformen kürzer als mit LernMAAS, der Abbau dauerte länger, weil der Agent auf den Endzustand aller Ressourcen wartet. Im LernMAAS-Aufbau stecken rund 17 Sekunden, in denen das Deployment in der Oberfläche von Hand ausgelöst wird. Das Diagramm zeigt den Wert ohne diesen Bedienabschnitt. Die Verfahren liefen auf unterschiedlicher Infrastruktur. Die Werte beschreiben den beobachteten Ablauf und sind kein reiner Leistungsvergleich der Plattformen.

![Balkendiagramm der Mediane für Aufbau und Abbau mit LernMAAS, Agent auf KubeVirt und Agent auf AWS](docs/bilder/diagramme/diagramm-mediane.png)

Die Bewertung der MCP-Anbindung nach fünf Kriterien ergab 2,4 Punkte für den direkten Aufruf der Adapter und 2,2 Punkte für MCP. In meiner Umsetzung startet jeder Werkzeugaufruf einen eigenen Adapterprozess. Für die Verbindung auf demselben Host bringt MCP mehr Aufwand als Nutzen. Die Einordnung steht unter [Bewertung der MCP-Anbindung](https://cancani.com/diplomarbeit/dokumentation/#55-bewertung-der-mcp-anbindung).

---

## Repository Struktur

```
.
├── README.md
├── mkdocs.yml
├── requirements.txt
├── requirements-docs.txt
├── agent/                      Kommandozeile, Konfiguration, Lebenszyklus, Zustand, MCP-Client und Statusserver
│   └── beispiele/              Standardkonfiguration für KubeVirt und Vorlage für AWS-Statusabfragen
├── adapter/                    Werkzeugvertrag, KubeVirt- und AWS-Adapter, Cloud-init-Erzeugung
├── gemeinsam/                  Prozessschutz für Agent und Adapter
├── modell/
│   ├── lernumgebung-v1.schema.json
│   ├── validierung.py
│   └── beispiele/              referenz.yaml, m239, m254, m426 und eine ungültige Definition
├── scripts/                    Modellprüfung, Messlauf, HTTP-Beobachter, Repository-Prüfung
├── tests/                      Fünf Testdateien je Baustein mit Fixtures für Adapter und Prozessschutz
├── docs/
│   ├── dokumentation.md        Hauptdokument
│   ├── F_DA_Management Summary Efekan Demirci ITCNE24.pdf Management Summary als PDF
│   ├── index.md
│   ├── runbook.md              Betriebsunterlage
│   ├── schulung/               Schulungsseite mit Befehlsbaukasten
│   │   └── unterlagen/         Instruktionsplanung, Lernunterlage, Präsentation
│   ├── bilder/                 Diagramme, Terminalbilder, Screenshots, Projektmanagement
│   ├── messungen/              Messprotokolle und Laufordner der formalen Serien
│   └── nachweise/              Nachweisauszüge mit Prüfsummen
└── .github/
    ├── ISSUE_TEMPLATE/
    └── workflows/
        └── docs.yaml           Tests, Repository-Prüfung, MkDocs-Build und Deployment
```

---

## Referenzprojekte aus früheren Semesterarbeiten

- **Semesterarbeit 5, GitOps Plattform:** [https://cancani.com/gitops-platform-semesterarbeit5/](https://cancani.com/gitops-platform-semesterarbeit5/)
- **Semesterarbeit 4, Geräteausleihe:** [https://cancani.com/geraeteausleihe-sem4/](https://cancani.com/geraeteausleihe-sem4/)

---

## Autor und Rahmen

| Feld | Wert |
| --- | --- |
| Diplomand | Efekan Demirci |
| Klasse | ITCNE24 |
| Schule | Technische Berufsschule Zürich TBZ, Höhere Fachschule |
| Auftraggeber | Technische Berufsschule Zürich, Informatikdienst |
| Firmenexperte | Kuno Vogt |
| Schulexperte | Thanam Pangri |
| Zeitraum | 14.09.2026 bis 18.12.2026 |
| Abgabe | 18.12.2026 |
| Repository | [github.com/Cancani/diplomarbeit](https://github.com/Cancani/diplomarbeit) |
