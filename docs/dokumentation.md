# Diplomarbeit: Agentenbasierte Hybrid-Cloud-Bereitstellung von Lernumgebungen mit Kubernetes, KubeVirt und MCP

| | |
| --- | --- |
| Diplomand | Efekan Demirci, ITCNE24, TBZ Höhere Fachschule |
| Auftraggeber | Technische Berufsschule Zürich, Informatikdienst |
| Firmenexperte | Kuno Vogt, Leiter Informatikdienst TBZ |
| Schulexperte | Thanam Pangri, HF-Lehrgangsleitung |
| Bewilligter Zeitraum | 11.09.2026 bis 18.12.2026 |
| Arbeitsplanung | 14.09.2026 bis 18.12.2026 |
| Grundlage | Bewilligte Projektbeschreibung vom 10.09.2026; schulische Vorgaben gemäss gültigem Merkblatt |

---

## Zusammenfassung

Die TBZ stellt virtuelle Übungsumgebungen für den Unterricht heute mit MAAS und LernMAAS bereit. Das Verfahren funktioniert, ist aber an die lokale Plattform gebunden und verlangt mehrere manuelle Schritte in Konsole und Weboberfläche. Diese Diplomarbeit prüft in einem Proof of Concept, ob sich eine Lernumgebung aus einer einzigen Beschreibung auf zwei Plattformen bereitstellen lässt und was das Model Context Protocol (MCP) als Schnittstelle dazu beiträgt.

Dafür habe ich einen regelbasierten Agenten in Python gebaut. Er liest eine YAML-Definition, erstellt daraus eine Ubuntu-VM auf dem lokalen KubeVirt-Cluster oder auf AWS, prüft, ob ihr HTTP-Testdienst antwortet, setzt sie auf Wunsch zurück und kontrolliert nach dem Löschen, ob Ressourcen übrig geblieben sind.

Auf beiden Plattformen verliefen je drei vollständige Durchläufe ohne korrigierenden Eingriff. Bis der Dienst antwortete, vergingen im Median rund 106 Sekunden auf KubeVirt, 61 Sekunden auf AWS und 532 Sekunden mit LernMAAS. Die kürzere Dauer stammt vor allem aus der Plattform, den Anteil des Agenten habe ich nicht getrennt gemessen. Beim Abbau war LernMAAS schneller. Wie viel Arbeitszeit eine Lehrperson spart, bleibt offen.

In der Bewertung der MCP-Anbindung schnitt der direkte Python-Aufruf mit 2,4 von 3 Punkten besser ab als MCP mit 2,2. Für die Verbindung auf demselben Rechner bringt MCP mehr Aufwand als Nutzen. Nützlich ist es für externe Programme, die den Status einer Lernumgebung abfragen.

Ich empfehle der TBZ, die Lösung nach der Diplomarbeit in einem Pilotversuch mit einer Lehrperson und einem Modul zu erproben. Die wichtigste offene Frage ist, ob eine ganze Klasse zu Beginn der Lektion arbeiten kann.

---

## 1 Einleitung

### 1.1 Ausgangslage

Die Technische Berufsschule Zürich stellt für den Unterricht virtuelle Übungsumgebungen bereit. Heute übernimmt MAAS die Verwaltung der Maschinen und die Installation des Betriebssystems, LernMAAS ergänzt dazu Modulprofile und Hilfsskripte. Eine Bedienperson wählt ein Profil, legt die benötigten Maschinen mit dem Skript `createvms` an und löst das Deployment anschliessend von Hand in der MAAS-Oberfläche aus. Für den lokalen Unterrichtsbetrieb funktioniert das, bringt aber einige typische Probleme mit sich:

- Zwischen dem Anlegen der Maschinen und einer nutzbaren Lernumgebung liegen mehrere manuelle Schritte, verteilt auf Konsole und Weboberfläche.
- Ob eine Umgebung wirklich bereit ist, zeigt erst eine Prüfung von Hand. Weder der Dienst noch die Adresse der Maschine werden automatisch kontrolliert.
- Der Abbau besteht aus drei getrennten Vorgängen (Freigeben, Maschine löschen, Pool löschen), von denen jeder einzeln vergessen werden kann.
- Das Verfahren ist eng an MAAS und die lokale Hardware gebunden. Auf einer anderen Plattform müssten sowohl die Aufrufe als auch Teile der Konfiguration neu geschrieben werden.

Diese Bindung an eine Plattform ist der Ausgangspunkt der Diplomarbeit.

### 1.2 Problemstellung

Die Arbeit untersucht, ob sich eine Lernumgebung aus einer einzigen, plattformneutralen Beschreibung automatisiert erstellen, prüfen, zurücksetzen und vollständig wieder abbauen lässt, sowohl auf dem lokalen Kubernetes-Cluster mit KubeVirt als auch in der Public Cloud auf AWS. Dafür übernimmt ein Agent die Zustandsführung und spricht die beiden Plattformen über je einen Adapter an, der über das Model Context Protocol (MCP) angebunden ist. Daraus ergeben sich zwei Forschungsfragen:

1. Lässt sich eine reduzierte Lernumgebung mit derselben Definition auf KubeVirt und AWS bereitstellen?
2. Welchen Nutzen und welchen zusätzlichen Aufwand bringt MCP gegenüber direkten Aufrufen der Plattformadapter?

### 1.3 Zielbild

Im Zielbild übergibt die Bedienperson dem Agenten nur noch eine YAML-Datei und wählt die Zielplattform. Der Agent prüft das Modell, der Adapter setzt es in die Ressourcen der gewählten Plattform um, und die Umgebung gilt erst dann als bereit, wenn die VM läuft und der HTTP-Testdienst mit dem erwarteten Inhalt antwortet. Beim Abbau prüft der Agent, ob alle zum Lauf gehörenden Ressourcen ihren Endzustand erreicht haben, damit nichts unbemerkt stehen bleibt.

#### Begriffe und Zusammenspiel

Für das Verständnis der weiteren Kapitel genügen wenige Begriffe. Eine Lernumgebung ist eine virtuelle Maschine, auf der Lernende im Unterricht arbeiten. Im Proof of Concept ist das eine Ubuntu-VM mit einem kleinen HTTP-Testdienst, an dem sich prüfen lässt, ob sie bereit ist. Was die Lernumgebung braucht, beschreibt eine YAML-Datei, die Definition.

Der Agent ist ein Python-Programm, das die Bedienperson mit vier Befehlen steuert: create, status, reset und delete. Er prüft die Definition, hält in einer Zustandsdatei fest, was er erstellt hat, und entscheidet nach festen Regeln über den nächsten Schritt. Ein Sprachmodell ist nicht beteiligt. Die Plattform spricht der Agent nicht selbst an, sondern über einen Adapter je Plattform, einen für KubeVirt auf dem lokalen Server und einen für AWS. Der Adapter übersetzt einen Auftrag wie das Erstellen einer Lernumgebung in die Aufrufe seiner Plattform. MCP ist das Protokoll, über das der Agent die Adapter als eigene Programme aufruft. Ob sich das gegenüber einem direkten Aufruf lohnt, ist die zweite Forschungsfrage.

Ein Lauf ist eine Lernumgebung von der Erstellung bis zum Abbau. Der Agent führt ihn unter einem Namen, der Laufkennung, und erkennt ihn deshalb bei Status, Reset und Abbau wieder. Für die Messungen dieser Arbeit umfasst ein formaler Lauf immer dieselben Schritte: erstellen und warten, bis der Testdienst antwortet, Status und Dienst prüfen, zurücksetzen und erneut prüfen, abbauen und nachkontrollieren, dass keine Ressourcen zurückbleiben. Die Bedienperson gibt dabei die Befehle ein, ein Messwerkzeug führt die Prüfungen dazwischen aus und hält Zeiten und Ergebnisse fest. Die Abbildung zeigt das Zusammenspiel.

```mermaid
flowchart LR
    Person["Bedienperson"]
    Definition["YAML-Definition"]
    Agent["Agent"]
    Zustand["Zustandsdatei"]
    Adapter["Adapter für KubeVirt oder AWS"]
    VM["Lernumgebung: VM mit Testdienst"]
    Person -->|"create, status, reset, delete"| Agent
    Definition -->|"beschreibt die Lernumgebung"| Agent
    Agent <-->|"Lauf festhalten"| Zustand
    Agent -->|"Auftrag über MCP"| Adapter
    Adapter -->|"erstellen, zurücksetzen, löschen"| VM
    Agent -->|"Bereitschaft und Abbau prüfen"| VM
```

<small id="abb-01"><em>Abbildung 1: Zusammenspiel der Bestandteile in einem Lauf</em></small>

### 1.4 Ziele und Erfolgskriterien

Die fünf Teilziele stammen aus der bewilligten Projektbeschreibung, die in dieser Arbeit auch Auftragsblatt heisst. Ob sie erreicht sind, zeigt die Zielerreichung.

| ID | Ziel | Messkriterium | Zielwert | Nachweis |
| --- | --- | --- | --- | --- |
| Z1 | Plattformneutrales Modell für Lernumgebungen | Versioniertes YAML-Modell mit JSON-Schema, gültige Definition wird akzeptiert, ungültige abgewiesen | 1 Modell, 1 Schema, je 1 positiver und 1 negativer Testfall bestehen | Repository, Testprotokoll |
| Z2 | Zentraler Agent mit Zustandsführung | create, status, reset und delete laufen über festgelegte Zustandsübergänge, Zustand ist persistent | 4 Operationen funktionsfähig, reset erzeugt aus derselben Definition neu | Quellcode, Zustandsdiagramm, Testprotokoll |
| Z3 | On-Prem-Backend mit Kubernetes und KubeVirt | Test-Lernumgebung wird automatisiert bereitgestellt und vollständig entfernt | 3 vollständige Durchläufe ohne manuelle Korrektur | Laufprotokolle, Screenshots |
| Z4 | Bewertung der MCP-basierten Adapterarchitektur | Dieselbe Definition läuft lokal und auf genau einer Public Cloud, Bewertung gegen direkte API-Anbindung | 3 vollständige Durchläufe in der Cloud, Bewertung nach 5 Kriterien dokumentiert | Laufprotokolle, Bewertungstabelle |
| Z5 | Messbarer Vergleich mit dem heutigen Vorgehen | Bereitstellungszeit, manuelle Eingriffe, Reproduzierbarkeit, vollständiger Abbau | Vorher- und Nachher-Werte für denselben Testfall protokolliert | Messprotokoll, Vergleichstabelle |

Die Projektbeschreibung nennt dazu sieben Erfolgskriterien. Die [Abnahmematrix](#abnahmematrix-der-erfolgskriterien) im Anhang prüft jedes einzeln gegen die Nachweise. Drei Festlegungen daraus gelten in der ganzen Arbeit:

- Ein vollständiger Lauf umfasst die erste Bereitstellung, die Status- und Dienstprüfung, einen Reset mit erneuter Prüfung und den endgültigen Abbau. Je Plattform müssen drei solche Läufe in Folge ohne korrigierenden Eingriff von Hand bestehen.
- Ein Reset bedeutet vollständiger Abbau und Neuerstellung aus derselben gespeicherten Definition, nicht aus der Datei auf der Festplatte.
- Der Abbau gilt erst als vollständig, wenn ein vor dem Löschen gesichertes Inventar abgearbeitet ist: Gemeinsame Basisressourcen bleiben bestehen, alle laufbezogenen Ressourcen haben ihren Endzustand erreicht.

### 1.5 Abgrenzung

Das Modell beschreibt eine Ubuntu-VM mit einem HTTP-Testdienst. Pro Lauf wählt die Bedienperson KubeVirt oder AWS. Damit prüft der Proof of Concept (PoC) denselben technischen Testfall auf zwei Plattformen.

| Nicht im Umfang | Begründung |
| --- | --- |
| Migration oder Abschaltung der bestehenden MAAS-Umgebung | Die produktive Umgebung bleibt unverändert in Betrieb und dient als Vergleichsbasis |
| Produktiver Betrieb der neuen Infrastruktur | Der Nachweis erfolgt als Proof of Concept, nicht als Einführung |
| Vollständige Umsetzung aller Unterrichtsmodule | Eine technisch reduzierte Test-Lernumgebung genügt für den Nachweis des Lebenszyklus |
| Sprachmodellbasierte Entscheidungslogik | Der Agent arbeitet nach festgelegten Regeln, um Abläufe und Fehlerfälle eindeutig prüfen zu können |
| Bedienoberfläche | Die Bedienung erfolgt über die CLI. Eine grafische Oberfläche ist nicht Teil der Arbeit. |
| Zweite Public Cloud | Eine Plattform genügt, um die Austauschbarkeit über die Adapterschicht zu zeigen |
| GitOps oder Argo CD | Wird in dieser Arbeit nicht behandelt |
| Hochverfügbarkeit, verteilter Storage, produktive Skalierung | Betriebsthemen, die erst bei einer produktiven Einführung relevant werden |
| Hardwarebeschaffung und betriebliche Netzwerkumstellungen | Es wird ausschliesslich vorhandene, freigegebene Hardware verwendet |

### 1.6 Zielgruppe und Aufbau

Die Dokumentation richtet sich an die beiden Experten, den Informatikdienst und die HF-Lehrgangsleitung. Wer nur das Ergebnis sucht, findet es in der Zusammenfassung, im Ergebnisüberblick und im Fazit. Sprintberichte, Backlog, Architekturentscheide und die Abnahme gegen das Auftragsblatt stehen im Anhang.

### 1.7 Themenfeldabdeckung

Die Arbeit deckt die vier Themenfelder der bewilligten Projektbeschreibung ab. Gemessen wurde auf der verwendeten Laborhardware und im AWS Learner Lab.

| Themenfeld | Abdeckung in dieser Arbeit |
| --- | --- |
| Cloud Engineering | Ausgangslage der Infrastruktur, Auswahl der Public Cloud, Zielarchitektur, ADR-004, AWS-Adapter, wirtschaftliche Betrachtung, Übertragbarkeit |
| DevOps und Automatisierung | Agent und Kommandozeile, persistenter Zustand, Lebenszyklus und Fehlerbehandlung, Funktionsprüfungen, formale Serien, Dokumentationsworkflow mit CI |
| Cloud-native Virtualisierung | Vorgefundener Zustand auf dl380-01, Referenz-Lernumgebung auf KubeVirt, KubeVirt-Adapter, Bedienung auf der lokalen Plattform, ADR-001 bis ADR-003 |
| Schnittstellen- und Architekturdesign | Zielarchitektur, plattformneutrales Fachmodell, MCP-Vertrag, Bewertung der MCP-Anbindung, ADR-005 bis ADR-008 |

## 2 Projektmanagement

### 2.1 Vorgehen und Organisation

Ich führte die Diplomarbeit als Einzelprojekt in drei Sprints. Backlog, Review und Retrospektive lehnen sich an den [Scrum Guide](https://scrumguides.org/scrum-guide.html) an. Zwei Anpassungen ergaben sich aus der Arbeit: Die Sprints dauerten vier bis fünf Wochen, und eine getrennte Besetzung von Product Owner und Scrum Master gab es nicht. Planung, Priorisierung und Ablaufsteuerung lagen bei mir.

| Person | Rolle | Aufgaben |
| --- | --- | --- |
| Efekan Demirci | Diplomand und Projektleiter | Planung, Priorisierung des Backlogs, technische Entscheide, Umsetzung, Tests und Dokumentation |
| Kuno Vogt | Firmenexperte, Leiter Informatikdienst | Vertritt den Auftraggeber, bringt fachliche und betriebliche Anforderungen ein und beurteilt die Ergebnisse |
| Thanam Pangri | Schulexperte | Begleitet die Einhaltung der schulischen Vorgaben und beurteilt Projektfortschritt und Ergebnisse |

Technische Entscheide innerhalb des bewilligten Umfangs traf ich selbst. Änderungen an Zielen oder zugesagten Ergebnissen stimmte ich mit beiden Experten ab. Seit dem ersten Review besprach ich den Projektstand im wöchentlichen 1:1 mit Kuno Vogt. Für Fragen und Ergebnisse, die beide Experten betreffen, nutzten wir den gemeinsamen Teams-Kanal.

Die Aufgaben führte ich als Issues mit Akzeptanzkriterien im öffentlichen [Project Board](https://github.com/users/Cancani/projects/7). Eine Story gilt als Done, wenn Akzeptanzkriterien und Abschlussnachweise erfüllt sind und die Dokumentation nachgeführt ist. Die Beurteilung durch die Experten erfolgte getrennt davon im Review. Zusammengehörige Änderungen fasste ich in kleinen Commits auf `main` zusammen. Der [Dokumentationsworkflow](https://github.com/Cancani/diplomarbeit/blob/main/.github/workflows/docs.yaml) prüft Repository-Konsistenz, Tests und den MkDocs-Build und veröffentlicht die Dokumentation danach über GitHub Pages. Die Ablage von Code, Tests, Nachweisen und Dokumentation beschreibt die [Repository-Struktur im README](https://github.com/Cancani/diplomarbeit#repository-struktur).

![GitHub Actions mit dem erfolgreichen Lauf des Workflows docs.yaml, Jobs build und deploy grün](bilder/screenshots/docs-workflow-lauf.png)

<small id="abb-02"><em>Abbildung 2: Erfolgreicher Lauf des Dokumentationsworkflows mit den Jobs build und deploy</em></small>

### 2.2 Zeitplan, Aufwand und Backlog

Der bewilligte Projektzeitraum begann am 11.09.2026. Die operative Planung umfasst 14 Wochen vom 14.09. bis zur Abgabe am 18.12.2026.

| Abschnitt | Zeitraum | Geplantes Ergebnis |
| --- | --- | --- |
| Sprint 1 | 14.09. bis 18.10.2026 | Ausgangsmessungen, lokaler Referenzlauf, AWS-Smoke-Test und Architekturentwurf |
| Sprint 2 | 19.10. bis 15.11.2026 | Modell und Agent, vollständiger lokaler Lebenszyklus sowie automatisiertes create, status und delete auf AWS |
| Sprint 3 | 16.11. bis 18.12.2026 | AWS-Reset und Wiederaufnahme, sechs formale PoC-Läufe, Bewertung und Abgabe |

Die Meilensteine legen fest, welcher Stand zu welchem Termin erreicht sein muss. Die Reviews und der Scope-Freeze fanden an diesen Terminen statt.

| ID | Meilenstein | Termin | Erforderlicher Stand |
| --- | --- | --- | --- |
| M0 | Arbeitsbeginn | 14.09.2026 | Projektbeschreibung von den Experten geprüft, Projektstart ohne separates Kickoff-Meeting |
| M1 | Erstes Review | 23.10.2026 | Ausgangsmessungen, lokaler Referenzlauf, AWS-Smoke-Test und Architekturentwurf |
| M2 | Zweites Review | 18.11.2026 | Vollständiger lokaler Durchlauf und automatisierter AWS-Durchstich demonstrierbar |
| M3 | Scope-Freeze | 04.12.2026 | Kernfunktionen stehen, danach nur noch Fehlerkorrekturen, Messungen und Abschluss |
| M4 | Drittes Review | 16.12.2026 | Sechs erfolgreiche PoC-Läufe und Bewertung dokumentiert |
| M5 | Abgabe | 18.12.2026 | Dokumentation, Management Summary mit Ehrenwort und vereinbarte Abgabeunterlagen fertig |
| M6 | Kolloquium | 06.01.2027 | Präsentation der Arbeit |
| M7 | Mündliche Prüfung | 13.01.2027 | Mündliche Prüfung zum Lehrgang |

Für die Planung rechnete ich mit 14 Stunden pro Woche, über 14 Wochen also mit 196 Stunden. Die Stunden habe ich nicht erfasst. Rückblickend schätze ich den Gesamtaufwand auf rund 180 Stunden. Die Arbeit fand ausserhalb der bezahlten TBZ-Arbeitszeit und an den Schultagen statt.

Das Backlog umfasst 37 Stories in elf Epics mit 108 Story Points. Aufwand und Unsicherheit schätzte ich mit 1, 2, 3, 5 oder 8 Punkten, als Bezug diente US01 mit zwei Punkten. Für die Planung setzte ich acht Punkte pro Woche an.

| Sprint | Wochen | Orientierungsbudget | Geplanter Backlog |
| --- | ---: | ---: | ---: |
| 1 | 5 | 40 SP | 38 SP |
| 2 | 4 | 32 SP | 35 SP |
| 3 | 5 | 40 SP | 35 SP |
| Gesamt | 14 | 112 SP | 108 SP |

Alle Stories mit Epic, Punkten und Priorität stehen im [Backlog](#backlog) im Anhang.

### 2.3 Verlauf der drei Sprints

Jeder Sprint endete mit einem Review vor beiden Experten und einer Retrospektive nach dem Starfish-Modell. Planung, Zeitpläne, Retrospektiven und Reviewprotokolle stehen ungekürzt in den [Sprintberichten](#sprintberichte) im Anhang, die datierten Entscheide im [Projektverlauf](#projektverlauf-und-entscheide).

#### Sprint 1: Grundlagen und Referenzläufe

**Ziel:** Die Ausgangslage und den bisherigen Bereitstellungsablauf verstehen, eine belastbare Vergleichsgrundlage vorbereiten, die Referenzumgebung auf beiden Plattformen praktisch prüfen und die Zielarchitektur festlegen.

**Ergebnis:** Repository, Board und Dokumentationsveröffentlichung standen. Auf KubeVirt erstellte ich die Referenz-VM von Hand, prüfte HTTP und SSH und entfernte sie wieder. Auf LernMAAS liefen drei Basisläufe, auf AWS der Smoke-Test mit Budget und Preisabschätzung. Systemkontext, Komponentensicht und die ersten vier Architekturentscheide lagen vor. Fachmodell und Modellprüfung (US17 und US18, 8 SP) zog ich aus Sprint 2 vor.

**Abweichungen:** Der wöchentliche Statusbericht (US05) entfiel. Die Architekturstory US16 schloss ich erst nach dem Review ab. Von den 16 geplanten Stories sind damit 15 mit 37 Story Points abgeschlossen, dazu die beiden vorgezogenen.

**Review vom 23.10.2026:** Die Experten beurteilten Arbeitsstand und Präsentation positiv. Im Gespräch legten wir die Prioritäten fest.

| Rückmeldung | Umsetzung |
| --- | --- |
| Erste Priorität hat der vollständige Lebenszyklus auf KubeVirt | In Sprint 2 zuerst create, status, reset und delete lokal umgesetzt, danach AWS angebunden |
| MCP weiterverfolgen und seinen Nutzen bewerten | MCP in allen formalen Läufen verwendet und gegen den direkten Aufruf bewertet |
| Ein Sprachmodell wurde angesprochen, daraus entsteht keine Anforderung | Der Agent blieb regelbasiert |
| AWS bleibt Bestandteil, der lokale Lebenszyklus hat Vorrang | AWS-Durchstich am Ende von Sprint 2, Reset und Wiederaufnahme vorgezogen |
| Projektstand regelmässig besprechen | Rund zehn Minuten im wöchentlichen 1:1 mit Kuno Vogt, wichtige Punkte im Teams-Kanal |

**Erkenntnis:** Nach der ersten Nachricht hatte ich die Experten zu wenig über den Fortschritt informiert. Für Sprint 2 nahm ich mir vor, Zwischenstände früher zu zeigen und vor einem Review den Dokumentationsstand und die offenen Fragen bereitzustellen.

#### Sprint 2: Agent und Adapter

**Ziel:** Den vollständigen Lebenszyklus auf KubeVirt mit dem Agenten umsetzen und dieselbe Referenzdefinition auf AWS erproben.

**Ergebnis:** CLI, SQLite-Zustand und MCP-Adapter arbeiteten zusammen. Auf KubeVirt führte ich Erstellung, Status, Reset und Abbau aus und prüfte Abbruch und Wiederaufnahme. Auf AWS erstellte der Agent dieselbe Referenzumgebung im Learner Lab, prüfte sie per HTTP und baute sie ab. Ein zusätzlicher MCP-Server bietet eine lesende Statusabfrage an.

**Abweichungen:** Den AWS-Reset mit Wiederaufnahme (US25, 5 SP) zog ich aus Sprint 3 vor. Von den neun geplanten Stories lagen US17 und US18 bereits vor, die übrigen sieben mit 27 Story Points schloss ich im Sprint ab. Am 18.11.2026 schaltete ich zudem die Software-Emulation von KubeVirt auf `dl380-01` ab. Alle Messungen liefen danach mit KVM, die früheren Läufe belegen nur die Funktion.

**Review vom 18.11.2026:** Die Experten beurteilten die Präsentation und das strukturierte Vorgehen sehr positiv. Ihre Rückmeldungen betrafen vor allem die Bedienung.

| Rückmeldung | Umsetzung |
| --- | --- |
| Befehle, Parameter und Ausgaben einheitlicher gestalten | `status` ohne `--name` liefert eine Übersicht, mit `--name` den Status einer einzelnen Lernumgebung. Die Plattform wird nur beim Erstellen angegeben |
| Lauf- und Operationskennung und `--count` verständlicher erklären | Die Laufkennung heisst `--name`, die Operationskennung dient nur der Fortsetzung, `--count` gilt für die ganze Gruppe. Die Hilfe erklärt alle drei |
| Statusausgabe klarer zwischen VMs und Ressourcen trennen | Die Statusansicht zählt virtuelle Maschinen und zugehörige Ressourcen getrennt |
| MCP-Statusserver und Start über `python -m agent` erläutern | Programmstart, Stationen eines Befehls und die beiden MCP-Verbindungen sind im Kapitel Umsetzung beschrieben |
| Kurze praktische Schulung mit einer Lehrperson durchführen | Schulung am 03.12.2026 mit Feedbackauswertung |
| RASCI-Zuordnung besprechen und fertigstellen | Entwurf am 23.11.2026, Version 0.3 am 15.12.2026 nach einer Besprechung mit Kuno Vogt |
| Die Projektbeschreibung bleibt Grundlage des Umfangs | Scope-Freeze am 04.12.2026 eingehalten |

**Erkenntnis:** Für die Dokumentation musste ich die Angaben nachträglich aus langen Terminalausgaben heraussuchen. Für Sprint 3 erstellte ich deshalb ein gemeinsames Messprotokoll für KubeVirt und AWS.

#### Sprint 3: Messung, Schulung und Abschluss

**Ziel:** Die Referenzumgebung auf beiden Plattformen vollständig prüfen, die Ergebnisse mit dem heutigen Verfahren vergleichen, die MCP-Architektur bewerten und die Abgabe abschliessen.

**Ergebnis:** Die Rückmeldungen zur Bedienung setzte ich vor der Schulung vom 03.12.2026 um. Die letzte Funktionsänderung am Agenten ist vom 29.11.2026, seit dem Scope-Freeze vom 04.12.2026 sind Agent, Adapter, Modell und Prozessschutz unverändert. Am 06.12.2026 führte ich die formalen Serien auf KubeVirt und AWS durch und wiederholte die LernMAAS-Basisserie, am 07.12.2026 folgten Messung und Bewertung der MCP-Anbindung.

**Abweichungen:** Im zweiten Review wurde die bisher optionale Schulung verbindlich, mit Vorbereitung, Durchführung und Feedbackauswertung. Die Schätzung von 3 Story Points für US35 passte ich nicht an und plante den Sprint nicht neu. Messserien, Schulung, Bewertung und Abschluss der Dokumentation fielen dadurch in dieselben Wochen. Das Risiko R03, dass der Umfang die verfügbare Zeit überschreitet, ist damit eingetreten. Der geschätzte Gesamtaufwand von rund 180 Stunden liegt zwar unter den geplanten 196 Stunden. Eng wurde es, weil sich die Arbeit auf die letzten Wochen konzentrierte und ich die Gruppenfunktionen vor den formalen Serien umgesetzt hatte.

**Review vom 16.12.2026:** Thanam Pangri hob den Zeitplan, die Darstellung der Ergebnisse und die Erkenntnisse aus der Schulung hervor. Kritisiert wurden mein Tempo, eine fehlende einfache Übersicht zu Beginn und meine Planung des letzten Sprints.

| Rückmeldung | Umsetzung |
| --- | --- |
| Die Übertragbarkeit beurteilt der Diplomand selbst, über eine Verwendung entscheidet die TBZ | Eigene Einteilung der Bestandteile in vier Stufen, getrennt nach Nachweis und Einschätzung |
| Nachvollziehbarer Ausblick zur Nutzung durch die TBZ | Empfehlung einer begrenzten Erprobung nach der Diplomarbeit |
| Zentrales Repository der Schule, AWS-Konten je Lehrperson | Vorschlag mit `main` als Basis, einem Branch je Modul und lokaler AWS-Konfiguration |
| Der Stundensatz von CHF 100 ist zu tief | Neue Rechnung mit CHF 150 und CHF 180 |
| RASCI ist ein Vorschlag des Diplomanden | Zuordnung als eigener Vorschlag, der für die TBZ nichts festlegt |
| Eine einfache Übersicht zu Agent und Lauf fehlte | Begriffe und Abbildung am Anfang der Dokumentation |
| Projektplanung und Priorisierung | Selbstkritische Reflexion im Schlusskapitel |
| Kolloquium als eigenständige Präsentation | Aufbau nach der Abgabe mit einfacher Übersicht und Zeitreserve |

**Erkenntnis:** Sprint 3 war der Sprint mit dem wenigsten Code und der meisten Arbeit. Messen, schulen und schreiben brauchte mehr Zeit als bauen.

#### Sprintbilanz

| Sprint | Geplant | Im Sprint abgeschlossen | Entfallen oder offen |
| --- | --- | --- | --- |
| 1 | 16 Stories, 38 SP | 15 geplante Stories mit 37 SP, dazu US17 und US18 mit 8 SP aus Sprint 2 | US05 entfallen, 1 SP |
| 2 | 9 Stories, 35 SP | 7 geplante Stories mit 27 SP, dazu US25 mit 5 SP aus Sprint 3 | Keine |
| 3 | 12 Stories, 35 SP | 11 geplante Stories mit 30 SP | Keine |

Alle 107 Story Points der umgesetzten Stories sind abgeschlossen, US05 mit einem Punkt ist entfallen.

### 2.4 Schulung

Am 03.12.2026 erprobte eine Lehrperson der TBZ die Bedienung in einer 45-minütigen Schulung. Sie hat MAAS bis Ende des letzten Schuljahres im Unterricht eingesetzt. Beide Experten waren vor Ort. Auf eine kurze Präsentation folgte der praktische Teil mit der [Schulungsseite](schulung/index.html) und ihrem Befehlsbaukasten, am Ende standen Kontrollfragen. Die Unterlagen liegen im Repository: [Instruktionsplanung](schulung/unterlagen/Benutzerinstruktionsplanung_Schulung_Lernumgebungen_V1.1.docx), [Lernunterlage](schulung/unterlagen/Lernunterlage_Schulung_Lernumgebungen_V1.1.docx) und [Präsentation](schulung/unterlagen/Schulung_Lernumgebungen_Efekan_Demirci_V1.3.pptx).

Die Lehrperson beurteilte die Anleitung als verständlich und den Zugang als benutzerfreundlich. Als heutige Schwierigkeit nannte sie das fehlerhafte Erstellen von VMs. Die Experten beurteilten das Programm, den Aufbau der YAML-Datei und die Kontrollfragen positiv. Ihre Kritik betraf den Einstieg und das Tempo: Ich hatte nicht erklärt, was vorher installiert sein muss, wo der Agent läuft und wo die Arbeit beginnt, und ich ging zu schnell vor. Einen Fehler des Agenten meldete niemand.

Die Schulungsseite beginnt deshalb neu mit einem Abschnitt zur Ausgangslage, zeigt zuerst die Definition, erklärt `--parallel` genauer und nennt, wo die Kennung eines unterbrochenen Auftrags steht. Bei einer weiteren Schulung würde ich jeden Schritt auf einem eigenen Gerät vormachen und der Lehrperson Zeit geben, ihn selbst auszuführen. Vier Vorschläge, darunter eine Logdatei und eine benannte Option für die Definition, stellte ich zurück, weil sie eine Codeänderung nach dem Scope-Freeze oder den späteren Betrieb betreffen. Das vollständige [Feedbackprotokoll](#schulung-und-feedbackruckfluss) steht im Anhang. Die Rückmeldungen stammen aus einer einzelnen Schulung.

### 2.5 Projektstand und Berichte

Die Projektbeschreibung sieht ein laufend geführtes Projektjournal vor. Nach Rückmeldung von Thanam Pangri im ersten Review war ein regelmässiges Wochenjournal nicht erforderlich, und Kuno Vogt erfuhr den Stand in den wöchentlichen 1:1-Sitzungen. Deshalb habe ich [US05 gestrichen](https://github.com/Cancani/diplomarbeit/issues/5). An die Stelle des Journals treten die Issues mit Aufgaben und Abschlussnachweisen, die Commit-Historie, die automatischen Prüfungen der CI, die [Sprintberichte](#sprintberichte) mit Review und Retrospektive und die Tabelle der [datierten Entscheide](#projektverlauf-und-entscheide). Die Experten konnten den Stand jederzeit im öffentlichen Board und in der veröffentlichten Dokumentation einsehen.

### 2.6 Risiken und Änderungen

Eintrittswahrscheinlichkeit (EW) und Auswirkung (AW) schätzte ich je von 1 bis 5. Das Produkt bestimmt die Priorität, Werte ab 12 erhielten besondere Aufmerksamkeit. Wie ich jedes Risiko behandelt habe, steht in der [vollständigen Risikotabelle](#risiken-im-detail) im Anhang.

| ID | Risiko | EW | AW | Wert | Stand |
| --- | --- | ---: | ---: | ---: | --- |
| R01 | Technische Komplexität von Agent, MCP und zwei Plattformen | 4 | 4 | 16 | Nicht eingetreten |
| R02 | Cloud-Berechtigungen, Quotas und Kosten | 3 | 3 | 9 | Nicht eingetreten |
| R03 | Umfang überschreitet die verfügbare Zeit | 4 | 5 | 20 | Eingetreten |
| R04 | Netzwerk und Berechtigungen für den Zugang zu den Zielsystemen | 1 | 3 | 3 | Entschärft vor Sprint 1 |
| R05 | Restressourcen oder Abweichung zwischen gespeichertem und tatsächlichem Zustand | 3 | 3 | 9 | Nicht eingetreten |
| R06 | Ausfall des lokalen Hosts | 2 | 3 | 6 | Nicht eingetreten |
| R07 | Reviewtermine kommen nicht rechtzeitig zustande oder fallen aus | 2 | 3 | 6 | Nicht eingetreten |
| R08 | Dokumentation läuft der Umsetzung hinterher | 3 | 4 | 12 | Nicht eingetreten |
| R09 | Änderungen im MCP-Umfeld | 3 | 3 | 9 | Nicht eingetreten |
| R10 | Weniger Zeit durch Krankheit oder berufliche Engpässe | 3 | 4 | 12 | Nicht eingetreten |
| R11 | Remote-Zugang fällt nach Neustart oder Netzwerkänderung aus | 3 | 4 | 12 | Nicht eingetreten |

![Risikomatrix mit allen elf Risiken, R03 eingetreten, R04 seit der ersten Bewertung gesunken](bilder/projektmanagement/risikomatrix.png)

<small id="abb-03"><em>Abbildung 3: Risikomatrix der elf Risiken</em></small>

Eingetreten ist R03 im dritten Sprint: Der verbleibende Umfang überstieg die Zeit der letzten Wochen. Die vorgesehene Behandlung wendete ich mit dem Scope-Freeze an. Die Vorschläge aus der Schulung, die eine Änderung am Agenten bedeuten würden, stellte ich zurück. Kernumfang und Abgabetermin blieben bestehen. Die übrigen Risiken sind bis zum Projektende nicht eingetreten. R04 führt das Auftragsblatt als mittleres Risiko. Weil Fernzugang, Clusterzugang und AWS-Konto vor Sprint 1 bereitstanden, sank sein Wert von 8 auf 3. Der Ersatzhost `kvcontrol` wurde nicht gebraucht, einen eigenen Referenzlauf habe ich deshalb nicht durchgeführt.

Ein weiteres Risiko betraf die Aussagekraft des Vergleichs. In der ersten LernMAAS-Serie vergingen zwischen dem Zustand `Ready` und meinem Start des Deployments 64 bis 419 Sekunden. Ich wiederholte die Serie deshalb am 06.12.2026 mit einheitlichem Ablauf. Nur diese Wiederholung fliesst in den Vergleich ein.

## 3 Analyse und Konzept

Bevor ich den Agenten bauen konnte, musste ich wissen, worauf er aufsetzt und woran er gemessen wird. Dazu habe ich die vorgefundene Infrastruktur aufgenommen, die heutige Bereitstellung analysiert, die Public Cloud gewählt und die Zielarchitektur festgelegt.

### 3.1 Ausgangslage der Infrastruktur

Ich habe die beiden vorgesehenen KubeVirt-Systeme lesend untersucht und dabei auf Virtualisierungsunterstützung, erreichbaren Cluster und verfügbaren Speicher geachtet. Die [Systemausgaben](#nachweise-und-aussagegrenzen) halten diesen Ausgangszustand fest. Die getrennte LernMAAS-Anlage ist die Vergleichsbasis. Für die dortigen Messläufe habe ich Konfiguration und installiertes Erstellungsskript gesichert.

#### Freigegebene Hardware

Der DL380 und alle Terra-Rechner stehen mir für die Diplomarbeit exklusiv zur Verfügung. Es gibt keine parallele Nutzung dieser Geräte durch den Unterricht oder andere Projekte. Für die Versuche auf diesen Geräten ist keine zusätzliche Nutzungsfreigabe nötig. Die gemeinsam genutzte Netzinfrastruktur wird davon getrennt betrachtet.

Die Systemaufnahme ergab folgende Werte:

| System | Hostname | CPU | Arbeitsspeicher | Datenträger | Rolle im Projekt |
| --- | --- | --- | --- | --- | --- |
| HP DL380 | `dl380-01` | Intel Xeon E5-2620 v3, 24 logische Kerne | 125 GB, davon 121 GB frei | 1,7 TB, davon 1,6 TB frei | Zielplattform für die Umsetzung |
| Terra | `kvcontrol` | Intel Core i7-9700T, 8 Kerne | 15 GB, davon 12 GB frei | 238 GB NVMe, davon 184 GB frei | Zweitsystem und Ausweichumgebung |
| Terra, vier weitere | noch nicht in Betrieb genommen | | | | Reserve, im Proof of Concept nicht benötigt |

Beide Systeme liefen bei der Erhebung unter Ubuntu 24.04.4 LTS. Der praktische Einzel-VM-Nachweis erfolgte auf `dl380-01`. Warum der DL380 genügte und die Terra-Rechner nicht gebraucht wurden, begründet ADR-001.

#### Zugang und Netzwerk

Die Geräte stehen im HF-Labor in einem eigenen VLAN der TBZ-Cloud am Init7-Anschluss, das ich konfiguriert habe. Die beiden Steuerknoten `dl380-01` und `kvcontrol` haben feste Adressen, die vier Terra-Rechner DHCP-Reservationen. Die Terra-Rechner sind in meiner Netzwerkaufnahme als Worker bezeichnet. Für diese Arbeit habe ich ihre Adressierung erfasst, eine Einbindung in den KubeVirt-Zielcluster wurde nicht gemacht.

Der Fernzugriff erfolgt über WireGuard und danach SSH mit Schlüssel. Die Geräte bauen die Tunnel selbst auf. Dafür benötigen sie weiterhin eine funktionierende lokale Verbindung und Route zum WireGuard-Gateway. Eine Änderung der LAN-Adresse oder ein Neustart kann deshalb auch den Fernzugriff betreffen (R11).

#### Vorgefundener Zustand auf dl380-01

Auf dem Zielsystem lief bei Projektbeginn bereits eine vollständige Plattform.

| Komponente | Zustand |
| --- | --- |
| MicroK8s | v1.35.6, Einzelknoten, nicht hochverfügbar |
| Netzwerk im Cluster | Calico |
| Aktivierte Erweiterungen | dns, ha-cluster, helm, helm3, hostpath-storage, metrics-server, rbac, cert-manager |
| KubeVirt | v1.9.0, Zustand `Deployed`, inklusive Export-Proxy und Vorlagenverwaltung |
| CDI, Containerized Data Importer | vorhanden, vier Komponenten aktiv |
| Kommandozeilenwerkzeug | `virtctl` unter `/usr/local/bin/virtctl` |
| Virtualisierung auf dem Host | `vmx` vorhanden, Kernelmodul `kvm_intel` geladen, keine aktive Nutzung |
| Laufende virtuelle Maschinen | keine |
| Fachliche Arbeitslasten | keine Test-VMs; die bestehende PVC `default/data-claim` mit PV `rwm-volume` gehört zur Basis und wird nicht entfernt |

KubeVirt selbst lief zu diesem Zeitpunkt mit Software-Emulation. Die Umstellung auf KVM ist bei den formalen PoC-Serien beschrieben.

Nicht vorhanden sind ein Ingress-Controller und ein Load-Balancer. Die Erreichbarkeit von Diensten muss deshalb über andere Mechanismen gelöst werden, siehe ADR-002.

#### Zweitsystem kvcontrol

Auf `kvcontrol` läuft ein eigenständiges MicroK8s derselben Version. KubeVirt und CDI sind vorhanden. Cert-manager, Export-Proxy und Vorlagenverwaltung fehlen gegenüber `dl380-01`. Bei der Erhebung liefen dort keine Test-VMs.

`kvcontrol` ist der mögliche Ersatz. Vor seiner Nutzung ist ein eigener Referenzlauf einschliesslich Abbau erforderlich.

#### Einordnung der übernommenen Vorarbeit

Der Kubernetes-Cluster und die KubeVirt-Installation auf beiden Systemen waren bei Projektbeginn bereits vorhanden und sind nicht Eigenleistung dieser Arbeit. Eingerichtet hat sie Marcel Bernet vor dem bewilligten Projektbeginn.

Die Eigenleistung dieser Arbeit beginnt oberhalb dieser Plattform und umfasst:

- die Verifikation und Dokumentation des vorgefundenen Zustands
- das plattformneutrale Fachmodell und dessen Validierung
- den Agenten mit Zustandsführung
- die MCP-basierte Adapterschicht für beide Zielplattformen
- die Messung, den Vergleich und die Bewertung

Weil die Plattform bereitstand, verschob sich Aufwand von der Einrichtung zur Verifikation. Der Umfang der Arbeit blieb gleich. Aus dem vorgefundenen Zustand ergaben sich drei Entscheide zu Zielplattform, Diensterreichbarkeit und Speicherklasse, die als ADR-001 bis ADR-003 im Abschnitt Architekturentscheide festgehalten sind.

#### Umgebung der Ausgangsmessung

LernMAAS läuft auf einer von `dl380-01` getrennten Anlage. Die Betriebsbeschreibung umfasst fünf Racks mit jeweils einem MAAS-Controller und sechs Virtualisierungshosts. Für die Versuche wurde Rack 5 mit Controller `cloud-au-30` verwendet. Die drei Basisläufe liefen auf `cloud-au-32`, MAAS-Pod 7.

Als Beispiel für die bestehende Hostgeneration wurde `cloud-au-31` aufgenommen: HP ProDesk 600 G1 SFF, Intel Core i7-4790 mit acht logischen Kernen, 32 GiB RAM und einem 1-TB-Datenträger unter Ubuntu 22.04 LTS. Das ist eine andere Hardwareklasse als der DL380. Die Stromsteuerung der physischen Maschinen ist in MAAS als `Manual` erfasst. Die virtuellen Maschinen werden über Virsh gesteuert.

### 3.2 IST-Analyse der heutigen Bereitstellung

Die heutige Bereitstellung läuft über LernMAAS. Um den Vergleich fair zu halten, habe ich zuerst festgehalten, welche Komponenten beteiligt sind, wie ein Ablauf heute aussieht und wo die manuellen Schritte liegen.

#### Beteiligte Komponenten

| Komponente | Aufgabe |
| --- | --- |
| [MAAS](https://canonical.com/maas/docs/stable/) | Verwaltung der Maschinen, DHCP, PXE, Installation des Betriebssystems |
| `config.yaml` | Zentrale Beschreibung aller Modulprofile, Grösse und Dienste der virtuellen Maschinen |
| `createvms` | Legt Resource Pool und virtuelle Maschinen anhand eines Profils an |
| `updateaz` | Erzeugt WireGuard-Schlüssel und legt sie in der Availability Zone ab |
| [cloud-init](https://docs.cloud-init.io/en/latest/) | Erstkonfiguration beim ersten Start, bindet Dienste und Modul-Repositories ein |
| Modul-Repositories | Je Modul ein eigenes Repository mit Installationsskripten und Anleitung |
| Reservationsliste | Tabelle, in der die Belegung der VPN-Umgebungen von Hand geführt wird |

#### Die zentrale Konfigurationsdatei

Die gesicherte [Originalkonfiguration](messungen/laeufe/lernmaas-basis-20260930/config-original.yaml) enthält 28 Modulprofile. Sie beschreibt VM-Grössen, Anzahl, Dienste und Modul-Repositories. Die drei ausgewählten Profile enthalten folgende Werte:

| Feld | m239 | m254 | m426 |
| --- | --- | --- | --- |
| `vm.storage` | 8 | 12 | 8 |
| `vm.memory` | 2048 | 2048 | 3584 |
| `vm.cores` | 2 | 2 | 2 |
| `vm.count` | 24 | 20 | 6 |
| `services.nfs` | true | true | true |
| `services.docker` | false | false | true |
| `services.k8s` | leer | k3s | minimal |
| `services.wireguard` | use | use | use |
| `services.ssh` | generate | generate | generate |
| `services.samba` | true | false | false |
| `services.firewall` | false | false | false |
| `repositories` | tbz-it/M239 | tbz-it/M254 | tbz-it/M426 |

Daraus lässt sich die fachliche Struktur der heutigen Beschreibung ablesen: Grösse der Maschine, Anzahl, ein Satz von Diensten als Schalter und ein Verweis auf ein Modul-Repository.

Die Profile enthalten bereits die zentralen fachlichen Angaben. Der PoC übernimmt daraus ausgewählte Anforderungen und ergänzt eine formale Prüfung sowie einen gemeinsamen Lebenszyklus:

| Merkmal | Bestehende Beschreibung | Fachmodell und Lebenszyklus des PoC |
| --- | --- | --- |
| Plattformneutral | nein, die Felder zielen auf `maas pod compose` | ja |
| Dienste | boolesche Schalter, umgesetzt in Shellskripten | fachlich beschriebener Zielzustand mit prüfbarem Readiness-Kriterium |
| Gemeinsamer Lebenszyklus | Im beobachteten Hilfsskript nicht vollständig enthalten, MAAS besitzt eigene Maschinenzustände | create, status, reset, delete über festgelegte Zustandsübergänge |
| Abbau | nicht Teil der Beschreibung | Teil des Lebenszyklus, mit Nachweis |

#### Das Skript `createvms`

Der Aufruf `createvms <config.yaml> <Modul> <Anzahl> <Suffix> <Offset>` erzeugt einen Resource Pool und legt darin virtuelle Maschinen an. In den beobachteten Läufen folgten Commissioning und ein getrenntes Deployment über die MAAS-Oberfläche.

Die [gesicherte installierte Skriptversion](messungen/laeufe/lernmaas-basis-20260930/createvms-original.sh) liest die VM-Werte aus YAML in Shellvariablen ein. Sie prüft die Mindestzahl der Argumente und das Vorhandensein der Datei. Eine Schema-Validierung ist darin nicht enthalten. Weitere Werkzeuge des bestehenden Systems wurden dafür nicht vollständig untersucht.

Die Verteilung verwendet die ganzzahlige Division der angeforderten VM-Zahl durch die Zahl der Hosts, mindestens jedoch eine VM je durchlaufenem Host. Bei einer nicht teilbaren Anzahl kann die Zielzahl unterschritten werden: Bei 20 VMs und sechs Hosts ergibt die Rechnung drei VMs pro Host, insgesamt 18. Dies ist ein Befund aus dem Quellcode, kein zusätzlich durchgeführter Lasttest. Die Ein-VM-Basisläufe sind davon nicht betroffen.

#### Ablauf und Zählung der manuellen Schritte

Im Lernlauf auf `cloud-au-30` habe ich in der Zone des Racks 5 eine VM mit dem Profil m254 erstellt und wieder entfernt. Ich hielt fest, welche Schritte ich bedienen musste und welche automatisch abliefen. Der Versuch diente dazu, den Ablauf zu verstehen. Die Beobachtungen stehen im [Lernlaufprotokoll](nachweise/lernlauf-lernmaas-00-20260916.txt).

| Nr | Schritt | Art |
| --- | --- | --- |
| 1 | WireGuard-Verbindung zum Rack aufbauen | manuell |
| 2 | Per SSH auf den MAAS-Controller verbinden | manuell |
| 3 | `createvms` mit Profil und Anzahl aufrufen | manuell |
| 4 | Commissioning abwarten | automatisch |
| 5 | Zone in der Oberfläche setzen | manuell |
| 6 | Deploy-Dialog öffnen | manuell |
| 7 | Betriebssystem wählen | manuell |
| 8 | Erstkonfiguration in das Textfeld einfügen | manuell |
| 9 | Bereitstellung bestätigen | manuell |
| 10 | Bereitstellung abwarten | automatisch |
| 11 | Adresse der Maschine ermitteln | manuell |
| 12 | Testdienst prüfen | manuell |
| 13 | Maschine freigeben | manuell |
| 14 | Maschine löschen | manuell |
| 15 | Resource Pool löschen | manuell |

Die Liste enthält zehn manuelle Schritte für Zugang, Aufbau und Prüfung sowie drei für den Abbau. Zwei technische Wartephasen sind keine Bedienhandlungen. VPN und SSH liegen im Plattformvergleich als vorbereiteter Zugang ausserhalb der Messgrenze, die das Messkonzept festlegt.

Im Lernlauf vergingen 569 Sekunden vom Start von `createvms` bis zum MAAS-Zustand `Deployed`. Für die erste erfolgreiche HTTP-Antwort fehlt ein Zeitstempel. Ich habe die aktive Bedienzeit in diesem Lernlauf nicht separat gemessen. Der `createvms`-Prozess lief 21 Sekunden, davon fünf Sekunden bereits während des Commissionings. Die im ursprünglichen Protokoll geschätzte Bedienzeit ist deshalb kein Messwert für den Plattformvergleich.

Das Commissioning läuft nach `createvms` selbsttätig an und dauerte 157 Sekunden. Der Zustand `Ready` wird also nicht unmittelbar erreicht, und die Bereitstellung kann erst danach ausgelöst werden.

Die Adresse der Maschine wechselt. Während des Commissionings hatte sie eine andere Adresse als nach der Bereitstellung. Eine automatisierte Prüfung darf die Adresse deshalb nicht annehmen, sondern muss sie aus der Plattform auslesen.

Ich habe die Erstkonfiguration im Deployment-Dialog von Hand in das Cloud-init-Textfeld eingefügt. Im beobachteten Ablauf wurde dieser Inhalt separat vom Modulprofil eingegeben. Ein Fehler in der Eingabe kann sich erst beim Start der VM oder bei der Dienstprüfung zeigen.

Über cloud-init lässt sich auf LernMAAS derselbe HTTP-Dienst einrichten wie auf KubeVirt und AWS. Für die Vergleichsläufe wurde deshalb `lernumgebung bereit` auf Gastport 8080 als gemeinsames Endkriterium festgelegt. Der erste KubeVirt-Versuch mit `testvm bereit` bleibt ein eigener Vorversuch.

#### Abbau

Im beobachteten Ablauf wird der Abbau über drei getrennte Vorgänge ausgeführt:

| Vorgang | Wirkung | Dauer |
| --- | --- | --- |
| Freigeben | Die Maschine wechselt zurück nach `Ready`. Sie bleibt bestehen | 5 s |
| Maschine löschen | Die Maschine verschwindet, die Ressourcen des Hosts werden freigegeben | 6 s |
| Resource Pool löschen | Der beim Aufbau angelegte Pool wird entfernt | eigener Vorgang |

Nach dem Freigeben waren die VM und der Resource Pool `m254-da01` weiterhin vorhanden. Die Gesamtzahl blieb bei 31 Maschinen. Erst das Löschen der Maschine gab die Ressourcen des Virtualisierungshosts zurück, nachweisbar an den Werten von 10 auf 8 Kernen, von 10240 auf 8192 MB und von 60 auf 48 GB. Der Resource Pool blieb auch danach bestehen und musste getrennt entfernt werden.

Die Ereignisabfrage von MAAS löst über den Hostnamen auf und lieferte nach dem Löschen der Maschine keine Daten mehr. Nachweise müssen deshalb erhoben werden, solange die Objekte bestehen. Diese Regel wurde in die [Messprotokollvorlage](#messprotokollvorlage) übernommen.

#### Zusammenfassung der Befunde

Neben dem Lernlauf stützen sich die Befunde auf die frühen Messversuche `mess01` und `parallel01` auf LernMAAS. Sie sind unter [Vorversuche](#vorversuche) im Anhang beschrieben.

| Befund | Grundlage | Konsequenz für den PoC |
| --- | --- | --- |
| Eine deklarative Profilbeschreibung besteht bereits | Gesicherte `config-original.yaml` mit 28 Profilen | Ausgewählte Felder übernehmen und formal validieren |
| Zwischen Maschinenanlage und nutzbarem Dienst liegen weitere Schritte | Lernlauf und `mess01` | Lebenszyklus bis zur tatsächlichen Readiness steuern |
| Die IP-Adresse kann sich zwischen Commissioning und Deployment ändern | Lernlauf | Endpunkt von der Plattform auslesen |
| Freigeben, Maschine löschen und Pool löschen sind getrennte Schritte | Lernlauf | Abbau vollständig ausführen und prüfen |
| Eine Umgebung kann teilweise entstehen | `parallel01` | Ressourcen sofort erfassen und Teilfehler bereinigbar halten |
| Die manuelle Reservationsliste und der erfasste Bestand wichen voneinander ab | Eigene Aufnahme, vollständiger Auditexport offen | Grenzen der bestehenden Organisation benennen |

Die Aussagen zur Skriptlogik beziehen sich auf den gesicherten Stand. Der I/O-Fehler auf dem Host `cloud-au-36` im Versuch `parallel01` ist davon getrennt zu betrachten.

#### Quellen und Umgang mit internen Unterlagen

Die Analyse stützt sich auf das öffentliche Repository [LernMAAS](https://github.com/mc-b/lernmaas), das Projekt [Lerncloud](https://github.com/mc-b/lerncloud), die internen Unterlagen zum TBZ-Cloud-Zugang sowie eigene Beobachtungen und Protokolle. Für die untersuchte Skriptlogik sind die gesicherte Konfiguration und die installierte Version von `createvms` massgeblich.

Das bestehende Verfahren erfüllt die lokale Unterrichtsbereitstellung. Die hier beschriebenen Grenzen beziehen sich auf die zusätzliche Anforderung dieser Arbeit: dieselbe fachliche Definition auf unterschiedlichen Plattformen zu verwenden und den gesamten Lebenszyklus gemeinsam zu steuern.

### 3.3 Ableitung der Test-Lernumgebung

Die drei Profile unterscheiden sich bei Arbeitsspeicher, Datenträgergrösse und Diensten. Für einen Plattformvergleich habe ich daraus einen gemeinsamen technischen Testfall abgeleitet: eine Ubuntu-VM, SSH-Zugang und ein HTTP-Dienst mit festem Antwortinhalt. Damit lassen sich Erstellung, Nutzbarkeit, Reset und Abbau prüfen, ohne komplette Unterrichtsmodule nachzubauen.

| Merkmal | Festlegung für neue Läufe | Herleitung und Grenze |
| --- | --- | --- |
| Anzahl und Rolle | 1 Server | Gemeinsamer reduzierter Testfall |
| CPU | mindestens 2 vCPU | An den zwei Kernen der drei Profile orientiert |
| Arbeitsspeicher | mindestens 2048 MiB | Explizite Einheit; Profilwerte ohne Einheit werden nicht stillschweigend umgedeutet |
| Systemdatenträger | mindestens 12 GiB | Bewusst vereinheitlichte Zielgrösse; MAAS-Eingabe in Bytes beziehungsweise GB passend aufrunden und tatsächliche Grösse protokollieren |
| Betriebssystem | Ubuntu 24.04, x86_64 | Konkrete Abbildversion, URL beziehungsweise AMI-ID je Plattform festhalten |
| Zugang | SSH mit öffentlichem Schlüssel | Anmeldung getrennt vom HTTP-Check nachweisen |
| Dienst | HTTP, Gastport 8080 | Status 200 und Antwort `lernumgebung bereit`, abschliessender Zeilenumbruch zulässig |
| Nutzbarkeit | VM läuft und Dienstprüfung erfolgreich | Externe Adresse und Port sind plattformspezifisch |

Die Vergleichsläufe verwenden den festgelegten Systemdatenträger von 12 GiB. Bei EC2 sind CPU und RAM an Instanztypen gebunden. Der AWS-Adapter lässt nur den Instanztyp `t3.small` mit 2 vCPU und 2048 MiB zu und protokolliert dessen tatsächliche Kapazitäten. Diese Begrenzung dient der Kostenkontrolle im Learner Lab: Ein einziger kleiner Instanztyp hält den Preis je Lauf planbar und schliesst aus, dass eine Definition mit grossen Werten eine teure Instanz startet. Für MAAS wurden die Einheiten des verwendeten API-Aufrufs vor der Messung geprüft. Ungültige oder nicht unterstützte Anforderungen werden vor der Bereitstellung abgewiesen.

NFS, Samba, Docker, Kubernetes innerhalb der Gast-VM und die Modul-Repositories werden nicht übernommen. Ihre bestehende Einbindung würde zusätzlichen Konfigurationsaufwand erzeugen, der für den Lebenszyklusnachweis nicht nötig ist. Diese Dienste wären grundsätzlich auch in der Cloud möglich.

Die festgelegte Spezifikation bildet die Grundlage der Basis- und PoC-Läufe. Für jede Messserie werden die verwendete Definition und der Abbildstand versioniert und unverändert verwendet.

### 3.4 Auswahl der Public-Cloud-Plattform

#### Entscheid für AWS

Die Projektbeschreibung verlangt genau eine Public Cloud neben der lokalen Plattform. Die Wahl fiel auf AWS, die Begründung mit den geprüften Alternativen steht in ADR-004.

Die bewilligte Projektbeschreibung nennt einen Student-Account. Tatsächlich wird das AWS Academy Learner Lab als Ausbildungszugang mit temporären Zugangsdaten und eingeschränkten Diensten verwendet. Diese Konkretisierung des Zugangs und seine Bedingungen sind nachfolgend dokumentiert. Das private Kostenlimit von CHF 50 bleibt vom angezeigten Lab-Guthaben von USD 50 getrennt.

#### Kontobedingungen und Kostenkontrolle

Die Angaben zu den Lab-Bedingungen stammen aus der bereitgestellten Readme. Im praktischen Test reichten die verfügbaren Rechte für eine einzelne Referenz-VM aus.

| Bedingung | Verwendeter Stand |
| --- | --- |
| Konto und Rolle | AWS Academy Learner Lab mit temporären Zugangsdaten und Rolle `voclabs` |
| Region | `us-east-1`; laut Lab-Anleitung ist auch `us-west-2` erlaubt |
| EC2 | On-Demand, unterstützte Grössen nano bis large; laut Anleitung höchstens neun gleichzeitig laufende Instanzen und 32 vCPU je unterstützter Region |
| Speicher | Bis 100 GiB je Volume laut Anleitung, unter anderem `gp2` und `gp3`; im Test 12 GiB `gp3` |
| Abbild und Zugang | Ubuntu 24.04 von Canonical, vorhandenes Schlüsselpaar `vockey` |
| Sitzung | Starttimer 03:59; ungefähr vier Stunden, über Start Lab verlängerbar |
| Sitzungsende | Ressourcen bleiben grundsätzlich erhalten. EC2-Instanzen werden gestoppt und können beim nächsten Start wieder anlaufen. Der vollständige Abbau erfolgt deshalb vor End Lab. |

Beim ersten CLI-Aufruf wurde die Infrastrukturrolle des Webterminals verwendet. Ein eigenes Zugangsprofil und die Prüfung der Konto-ID stellten anschliessend den richtigen Zugang sicher. Temporäre Zugangsdaten und private SSH-Schlüssel sind ausserhalb der veröffentlichten Nachweise abgelegt.

Das konkrete Ablaufdatum des Lab-Zugangs beziehungsweise Guthabens ist nicht bekannt. Sitzungstimer und Kostenbudget geben darüber keine Auskunft.

#### Budgetwarnungen und Kostenstand

Ich habe mit [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) das Budget `diplomarbeit-gesamt` eingerichtet. Der [CSV-Export](nachweise/aws-budget-20261015/budgets.csv) bestätigt Betrag, Zeitraum und Status `HEALTHY`.

| Einstellung | Stand |
| --- | --- |
| Budget | USD 50, Zeitraum 15.10.2026 bis 01.02.2027 gemäss Export |
| Warnschwellen | 50 und 80 Prozent der tatsächlichen Kosten, entsprechend USD 25 und USD 40 |
| Empfänger | Eigene E-Mail-Adresse eingetragen, nicht verifiziert; Warnungen nur in der Konsole sichtbar |
| Automatische Aktionen | Keine automatische Abschaltung eingerichtet |
| Historische Kontokosten | USD 0,92 für 29.06. bis 15.10.2026; keine eindeutige Zuordnung zum einzelnen Smoke-Test |
| Kostenstand am 13.12.2026 | USD 0,07 seit Budgetstart am 15.10.2026; zusammen mit den USD 0,92 davor rund USD 1 für das gesamte Projekt |

Budgetwarnungen sind keine harte Kostensperre. Laut Lab-Anleitung führt dagegen eine Überschreitung des Lab-Guthabens zur Deaktivierung des Kontos.

Die Konsole zeigt die beiden Warnschwellen des Budgets. Bis zum Projektende wurde keine der beiden Schwellen überschritten.

![AWS Budgets mit den zwei Warnungen bei 50 und 80 Prozent der tatsächlichen Kosten, beide nicht überschritten](bilder/screenshots/aws-budget-schwellen.png)

<small id="abb-04"><em>Abbildung 4: Warnschwellen des Budgets in der AWS-Konsole</em></small>

Die gespeicherten Kostenfilter sind im CSV-Export nicht auswertbar. Die [Auswertungsnotiz](nachweise/aws-budget-20261015/auswertung.txt) hält den damaligen Erfassungsstand fest.

#### Preisabschätzung der Referenz-VM

Die Planungsrechnung verwendet die veröffentlichten Preisangaben der angegebenen Quellen. Grundlage ist die getestete Konfiguration in `us-east-1`: Linux auf `t3.small`, 12 GiB `gp3` und eine öffentliche IPv4-Adresse. Die dokumentierten 3000 IOPS und 125 MiB/s des Datenträgers entsprechen der enthaltenen Basisleistung.

| Bestandteil | Rechenansatz | USD je Stunde |
| --- | --- | ---: |
| EC2 `t3.small` | Veröffentlichter Linux/Unix-On-Demand-Preis für Nord-Virginia | 0,0209 |
| 12 GiB EBS `gp3` | 12 × USD 0,08 je GiB-Monat, verteilt auf einen angenommenen Monat mit 720 Stunden | 0,00133 |
| Öffentliche IPv4-Adresse | Eine zugewiesene Adresse | 0,0050 |
| Summe | Eine VM mit diesen Ressourcen | rund 0,02723 |

Quellen: [AWS T3](https://aws.amazon.com/ec2/instance-types/t3/), [AWS gp3-Speicherpreis](https://docs.aws.amazon.com/prescriptive-guidance/latest/optimize-costs-microsoft-workloads/ebs-migrate-gp2-gp3.html), [EBS-Abrechnung](https://aws.amazon.com/ebs/pricing/) und [IPv4-Preis](https://aws.amazon.com/vpc/pricing/). Die EBS-Umrechnung mit 30 Tagen ist eine einheitliche Rechenannahme. Abgerechnet werden die tatsächlichen Nutzungszeiträume der einzelnen Ressourcen.

Für die CHF-Einordnung dient das auf dem [SNB-Datenportal](https://data.snb.ch/en) veröffentlichte Monatsmittel August 2026: 1 USD = CHF 0,8078. Die Umrechnung ist damit historisch nachvollziehbar. Die tatsächliche Abrechnung kann einen anderen Kurs verwenden.

Die Schätzung umfasst EC2, Basisleistung des Datenträgers und eine öffentliche IPv4-Adresse während der angenommenen Laufzeit. Zusätzliche CPU-Surplus-Credits, IOPS, Durchsatzoptionen, S3, weiterer Datenverkehr, Steuern und andere Dienste sind nicht eingerechnet. Sie setzt einen zeitnahen vollständigen Abbau voraus und wird nicht als gemessener Preis des Smoke-Tests verwendet.

Das Lab-Budget von USD 50 entspricht mit dieser Rechenbasis CHF 40,39. Das private Limit bleibt CHF 50.

### 3.5 Zielarchitektur

Der Agent liest die YAML-Definition, speichert den Lauf in SQLite und ruft für die gewählte Plattform den passenden Adapter auf.

#### Systemkontext

Die Bedienperson übergibt der CLI eine YAML-Definition und wählt KubeVirt oder AWS. Die gleiche CLI steuert beide Plattformen.

```mermaid
flowchart TD
    Person["Bedienperson: Diplomand oder Lehrperson"]
    Definition["Plattformneutrale YAML-Definition"]

    subgraph Grenze["Systemgrenze der entwickelten Lösung"]
        System["Bereitstellung von Lernumgebungen"]
    end

    Lokal["Lokale Plattform: Kubernetes mit KubeVirt"]
    Cloud["Public Cloud: AWS EC2 im Learner Lab"]

    Person -->|"create, status, reset, delete"| System
    Definition -->|"Anforderungen an VM und Testdienst"| System
    System -->|"Status, Ergebnisse und Fehler"| Person
    System <-->|"VM-Lebenszyklus und Zustandsabfragen"| Lokal
    System <-->|"create, status, reset, delete"| Cloud
```

<small id="abb-05"><em>Abbildung 5: Systemkontext der Bereitstellungslösung</em></small>

Die Systemgrenze umfasst die CLI, den Agenten, SQLite und die Adapter. Der lesende Statusserver greift auf denselben gespeicherten Zustand zu. Kubernetes mit KubeVirt sowie AWS liegen ausserhalb dieser Grenze. Pro Lernumgebung wird eine der beiden Zielplattformen verwendet. Die YAML-Definition beschreibt die fachlichen Anforderungen. Die Zuordnung zu konkreten Plattformressourcen übernimmt die Lösung.

Agent, Adapter und Zustandsdatei liegen auf dem Laborserver, die Bedienperson arbeitet per SSH im Terminal, und AWS wird über das Internet angesprochen.

![Laptop der Bedienperson, Laborserver dl380-01 mit Agent, Adaptern und Zustandsdatei sowie AWS Learner Lab](bilder/diagramme/diagramm-umgebung.png)

<small id="abb-06"><em>Abbildung 6: Verteilung von Agent, Adaptern und Zustandsdatei auf die beteiligten Systeme</em></small>

#### Komponentensicht

```mermaid
flowchart TD
    Eingabe["CLI und YAML"] --> Agent["Agent: Validierung und Lebenszyklus"]
    Agent <--> Zustand["Zustandsspeicher: Modell und Ressourcen-IDs"]
    Agent -->|MCP / stdio| KubeVirtAdapter["KubeVirt-Adapter"]
    Agent -->|MCP / stdio| AWSAdapter["AWS-Adapter"]
    Agent -->|HTTP-Prüfung| Testdienst["HTTP-Testdienst der VM"]
    KubeVirtAdapter -->|kubectl| KubeVirt["Kubernetes und KubeVirt"]
    AWSAdapter -->|Boto3| AWS["AWS EC2 und STS"]
```

<small id="abb-07"><em>Abbildung 7: Aufbau von CLI, Agent und Adaptern</em></small>

Die Kommandozeilenschnittstelle nimmt Definition und Zielplattform entgegen. Der Agent validiert die Eingabe und entscheidet anhand der Operation und des gespeicherten Zustands über den nächsten Schritt.

SQLite speichert Modell-Snapshot, Laufkennung, Operationskennung, Phase und Ressourcen-UIDs.

| Zustand | Bedeutung | Zulässige nächste Aktion |
| --- | --- | --- |
| Nicht vorhanden | Keine laufbezogenen Ressourcen vorhanden | create |
| Wird erstellt | Aufbau begonnen, Dienst noch nicht bereit | status; laufenden Auftrag abwarten |
| Bereit | VM läuft und Dienstprüfung ist erfolgreich | status, reset oder delete |
| Wird gelöscht | Abbau begonnen, Endkontrolle läuft | status; laufenden Auftrag abwarten |
| Fehler | Aufbau, Dienstprüfung oder Abbau fehlgeschlagen | status; behandelten Reset oder Abbau fortsetzen beziehungsweise bereinigen |

Nur eine schreibende Operation darf gleichzeitig auf derselben Umgebung laufen, und die Operationskennung unterscheidet einen neuen Auftrag von der Wiederaufnahme nach einem Abbruch.

Die Adapter kapseln die Übersetzung in Kubernetes- beziehungsweise AWS-Aufrufe. Beispielsweise kann die Mindestanforderung an CPU und RAM auf AWS nur über einen passenden Instanztyp erfüllt werden. Auf KubeVirt entstehen daraus VM-Ressourcen im Manifest. Die fachliche Definition enthält diese Unterschiede nicht.

Agent und lokal gestarteter MCP-Adapter kommunizieren über stdio.

Der lesende Statuszugriff ergänzt diesen Ablauf. Der Statusserver verwendet dieselbe Live-Prüfung für VM und HTTP-Dienst wie der Befehl `status`.

### 3.6 Architekturentscheide im Überblick

Wichtige technische Entscheide halte ich als Architectural Decision Records (ADRs) fest. Kontext, betrachtete Alternativen und Konsequenzen stehen bei den [Architekturentscheiden](#architekturentscheide-adrs) im Anhang.

| ADR | Thema | Entscheid |
| --- | --- | --- |
| [ADR-001](#adr-001-dl380-01-als-zielplattform-statt-zweiknoten-cluster) | dl380-01 als Zielplattform statt Zweiknoten-Cluster | Die Umsetzung erfolgt auf `dl380-01`, `kvcontrol` dient als Ausweichumgebung. |
| [ADR-002](#adr-002-nodeport-fur-die-erreichbarkeit-des-testdienstes) | NodePort für die Erreichbarkeit des Testdienstes | HTTP-Testdienst und SSH werden über einen Service vom Typ NodePort erreichbar gemacht. |
| [ADR-003](#adr-003-microk8s-hostpath-als-speicherklasse) | microk8s-hostpath als Speicherklasse | Virtuelle Maschinen verwenden `microk8s-hostpath`. |
| [ADR-004](#adr-004-aws-als-zweite-zielplattform) | AWS als zweite Zielplattform | AWS ist die zweite Zielplattform. Der Python-Adapter verwendet Boto3 für die [EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/concepts.html)- und [STS](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html)-Aufrufe. |
| [ADR-005](#adr-005-eigener-regelbasierter-agent-statt-terraform-opentofu-oder-lerncloud) | Eigener regelbasierter Agent statt Terraform, OpenTofu oder lerncloud | Ich baue einen eigenen regelbasierten Agenten mit persistentem Zustand und je einem Adapter pro Plattform. |
| [ADR-006](#adr-006-kubectl-als-unterprozess-statt-kubernetes-api-bibliothek) | kubectl als Unterprozess statt Kubernetes-API-Bibliothek | Der KubeVirt-Adapter ruft `microk8s kubectl` als Unterprozess auf. |
| [ADR-007](#adr-007-sqlite-als-zustandsspeicher-des-agenten) | SQLite als Zustandsspeicher des Agenten | Der Zustand liegt in einer SQLite-Datei. |
| [ADR-008](#adr-008-mcp-als-schnittstelle-zwischen-agent-und-adaptern) | MCP als Schnittstelle zwischen Agent und Adaptern | Agent und Adapter sprechen über MCP mit stdio. Derselbe Provider-Code bleibt direkt aufrufbar, damit die Bewertung beide Wege vergleichen kann. |

## 4 Umsetzung

Vier Probleme bestimmten die Umsetzung. Eine Definition muss auf zwei Plattformen dasselbe bedeuten. Ein abgebrochener Auftrag darf beim zweiten Versuch keine zweite Maschine erzeugen. Der gespeicherte Zustand kann von der Plattform abweichen. Und ein Abbau ist erst fertig, wenn auf der Plattform nachweislich nichts mehr steht.

Meine Lösung dafür: Das Fachmodell trennt die fachlichen Angaben von den Plattformdetails. Der Agent speichert jeden Auftrag mit Operationskennung und Inventar in SQLite. `status` mit `--name` fragt die Plattform direkt ab, und `delete` endet mit einer Nachkontrolle. Am Anfang steht die Bedienung an einer Lernumgebung, danach folgen Referenzumgebung, Fachmodell, Agent und die beiden Adapter.

### 4.1 Bedienung auf der lokalen Plattform

Der erprobte Betriebsweg führt per SSH auf den lokalen Clusterknoten `dl380-01`. Dort laufen Agent, MCP-Adapter und Speicherprüfung, denn die Speicherprüfung braucht Zugriff auf das lokale Datenverzeichnis. Die Arbeitskopie läuft in einem virtuellen Umfeld von Python ([venv](https://docs.python.org/3/library/venv.html)). Voraussetzungen, Einrichtung, alle Optionen, die Exit- und Fehlercodes mit Massnahmen, die Wiederaufnahme und den Abbau mit Nachkontrolle fasst das [Runbook](runbook.md) auf einer eigenen Seite zusammen. Hier zeige ich die Bedienung an einer Lernumgebung.

Die Befehle für eine Beispielumgebung mit der Laufkennung `demo-01`:

```bash
python -m agent create modell/beispiele/referenz.yaml --platform kubevirt --name demo-01
python -m agent status --name demo-01
python -m agent reset --name demo-01
python -m agent delete --name demo-01
```

Die Terminalfenster zeigen Erstellung, Einzelabfrage und Abbau auf `dl380-01`. Der Reset dazwischen baut die bekannten Ressourcen ab und erstellt die Umgebung aus dem gespeicherten Modell neu, die Ports ändern sich dabei.

![Terminal mit python -m agent create für demo-01 auf KubeVirt: bestätigte Ressourcen, Bereitschaftsprüfung, HTTP-Adresse und SSH-Port](bilder/terminal/terminal-kv-demo-create.png)

<small id="abb-08"><em>Abbildung 8: Erstellung der Lernumgebung demo-01 auf KubeVirt</em></small>

![Terminal mit python -m agent status --name demo-01: Auftrag, Zustand Bereit, VM läuft, HTTP-Dienst bereit, sieben Ressourcen, Adresse und Ports](bilder/terminal/terminal-kv-demo-status-name.png)

<small id="abb-09"><em>Abbildung 9: Einzelabfrage der laufenden Lernumgebung demo-01</em></small>

![Terminal mit python -m agent delete --name demo-01: Entfernung von neun und vier Ressourcen bestätigt, Lernumgebung vollständig entfernt](bilder/terminal/terminal-kv-demo-delete.png)

<small id="abb-10"><em>Abbildung 10: Abbau der Lernumgebung demo-01</em></small>

Für eine [Wiederaufnahme](runbook.md#wiederaufnahme-nach-abbruch) wird die Operationskennung aus der Ausgabe des unterbrochenen Auftrags erneut angegeben.

Die direkte Abfrage mit `kubectl` bestätigt den Abbau unabhängig vom Agenten. Bei laufender Maschine stehen VM, VM-Instanz, DataVolume, PersistentVolumeClaim und NodePort-Service mit dem Namen des Laufs im Namespace, nach delete ist der Namespace leer.

![Terminal mit kubectl get vm,vmi,dv,pvc,svc im Namespace diplomarbeit-agent: No resources found](bilder/terminal/terminal-kv-demo-kubectl-nachher.png)

<small id="abb-11"><em>Abbildung 11: Leerer Namespace nach dem Abbau</em></small>

#### Mehrere Lernumgebungen erstellen

Mit `--count` werden mehrere Läufe aus derselben Definition erstellt, und `--parallel` legt auf beiden Plattformen fest, wie viele Starts gleichzeitig laufen. Das folgende Beispiel erstellt `kv-parallel-1` und `kv-parallel-2`:

```bash
python -m agent create modell/beispiele/referenz.yaml --platform kubevirt \
  --name kv-parallel --count 2 --parallel 2
```

Eine einzelne Maschine wird über ihren Namen mit Nummer angesprochen, Reset und Abbau einer Gruppe laufen nacheinander.

Die Aufträge einer Gruppe erhalten eine gemeinsame Operationskennung mit der Nummer der Maschine als Endung. Bei einem Fehler wartet der Agent auf die bereits gestarteten Aufträge und startet keine weiteren. Nach Ctrl+C hält er die laufenden Aufträge an und sichert ihren Zustand, was einige Sekunden dauert, und nennt danach einmal die gemeinsame Kennung. Derselbe Befehl mit dieser Kennung setzt die Gruppe fort: Abgeschlossene Aufträge werden bestätigt, unterbrochene fortgesetzt und noch nicht begonnene ausgeführt.

### 4.2 Referenz-Lernumgebung auf KubeVirt

Als erste Umsetzung habe ich die Referenz-VM auf der vorhandenen KubeVirt-Plattform von Hand bereitgestellt, bevor eine Zeile Agentencode existierte. Die [Referenzkonfiguration](messungen/laeufe/kv-ref-20260922-01/manifest.yaml) enthält einen eigenen Namespace, die VM mit DataVolume und einen NodePort-Service für SSH und HTTP, cloud-init hinterlegt den öffentlichen Schlüssel und startet den Testdienst.

Der Lauf hat zwei Dinge gezeigt. Erstens funktioniert die Referenz: Ich erreichte die VM über HTTP und SSH. Zweitens reicht die Löschung des Namespace als Abbau nicht aus: Der PV blieb danach zunächst im Zustand `Released`, und erst die Nachkontrolle bestätigte, dass PV und Datenverzeichnis entfernt waren. Der automatisierte Abbau prüft deshalb bis heute beide Endzustände.

Aus dem Manifest habe ich die fachlichen Felder für das gemeinsame Modell abgeleitet: Grösse der VM, Betriebssystem, Zugang und Testdienst. Abbild-URL, Namespace, StorageClass, NodePorts und Ressourcen-IDs bleiben Plattformdetails, die der Adapter kennt und das Modell nicht. Konfiguration, Zeiten und Belege des Versuchs stehen bei den [Vorversuchen](#vorversuche) im Anhang.

### 4.3 Plattformneutrales Fachmodell

Das Fachmodell trennt den gewünschten Testfall von seiner technischen Umsetzung: Es beschreibt, was eine Lernumgebung braucht, und sagt nichts darüber, wie KubeVirt oder AWS das bereitstellen. Umgesetzt sind Modellversion `1.0`, das JSON-Schema, Beispiele und die lokale Validierung.

#### Dateien und Beispiel

Das Modell besteht aus folgenden Dateien:

| Datei | Aufgabe |
| --- | --- |
| `modell/lernumgebung-v1.schema.json` | JSON-Schema nach [Draft 2020-12](https://json-schema.org/draft/2020-12) für Modellversion 1.0 |
| `modell/beispiele/referenz.yaml` | Vollständige fachliche Definition der reduzierten Referenzumgebung |
| `modell/beispiele/ungueltig-ram.yaml` | Bewusst ungültige Variante mit 1024 statt mindestens 2048 MiB RAM |
| `modell/beispiele/m239.yaml`, `m254.yaml`, `m426.yaml` | Aus den drei LernMAAS-Profilen abgeleitete Definitionen |
| `modell/validierung.py` | Gemeinsame YAML- und Schemaprüfung für Modellwerkzeug und Agent |
| `scripts/modell-pruefen.py` | Eigenständiger Aufruf der Modellprüfung |
| `tests/test_modell.py` | Automatisierte positive und negative Validierungsfälle |

Die Beispieldefinition zeigt die vollständige Eingabe aus `modell/beispiele/referenz.yaml`:

```yaml
modelVersion: "1.0"
name: referenzumgebung
vm:
  role: server
  resources:
    minVcpus: 2
    minMemoryMiB: 2048
    minDiskGiB: 12
  os:
    distribution: ubuntu
    release: "24.04"
    architecture: x86_64
  ssh:
    username: ubuntu
    publicKeys:
      - ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAICDeni6OPrsYaCfeayWMiGPRKbpcOZf+4Q6T+lFv9tAz diplomarbeit-referenz
  testService:
    protocol: http
    port: 8080
    path: /
    expectedStatus: 200
    expectedBody: lernumgebung bereit
```

Der öffentliche Schlüssel stammt aus dem Referenzmanifest. Wer einen eigenen Lauf startet, braucht den zugehörigen privaten Schlüssel auf dem Zugangsrechner, denn die Validierung prüft nur das Format des öffentlichen Schlüssels, die Anmeldung wird separat getestet.

#### Fachliche Festlegungen

Die Felder und ihre Grenzen:

| Feld | Bedeutung und Grenze |
| --- | --- |
| `modelVersion` | Zeichenkette `1.0`; unbekannte Modellversionen werden abgewiesen |
| `name` | Name der Definition aus Kleinbuchstaben, Ziffern und einzelnen Bindestrichen, beginnend mit einem Buchstaben; höchstens 63 Zeichen. Der Name der Maschine kommt beim Aufruf aus `--name` |
| `vm.role` | `server`; Version 1.0 beschreibt genau eine VM |
| `vm.resources` | Ganzzahlige Mindestkapazitäten: mindestens 2 vCPU, 2048 MiB RAM und 12 GiB Systemdatenträger |
| `vm.os` | Ubuntu `24.04` auf `x86_64`; die Release-Angabe bleibt eine Zeichenkette |
| `vm.ssh` | Benutzer `ubuntu` und mindestens ein öffentlicher Ed25519-Schlüssel im OpenSSH-Format |
| `vm.testService` | HTTP auf Gastport 8080, Pfad `/`, Status 200 und Antwort `lernumgebung bereit` |

Der Adapter ermittelt den tatsächlichen Prüfendpunkt selbst, in der Definition stehen nur Gastport und erwarteter Inhalt. Dadurch bleibt dieselbe fachliche Eingabe für einen NodePort-Service auf KubeVirt und für die öffentliche Adresse einer EC2-Instanz verwendbar.

Höhere Kapazitäten als die Mindestwerte sind zulässig. Ob die Plattform sie auch liefern kann, prüft das Schema nicht: Auf KubeVirt entscheidet der Cluster über die tatsächliche Bereitstellung, auf AWS lassen sich Kontorechte, Quotas und verfügbare Instanztypen durch das Schema allein nicht prüfen.

Das Schema weist unbekannte Felder auf jeder Ebene zurück. Damit fallen Schreibfehler ebenso auf wie Plattformfelder, die nicht ins Modell gehören, etwa `amiId`, `storageClass` oder `nodePort`. Für mehrere VMs wird dieselbe Definition in mehreren Läufen verwendet. Weitere Betriebssysteme oder mehrere VMs innerhalb derselben Lernumgebung erfordern eine Erweiterung des Modells.

#### Modulprofile als Definitionen

Die drei in der IST-Analyse ausgewählten LernMAAS-Profile liegen als eigene Definitionen vor. Sie zeigen, welche Angaben eines Modulprofils Modellversion 1.0 aufnimmt und welche nicht.

| Definition | Werte im LernMAAS-Profil | Werte in der Definition | Von den Adaptern angenommen |
| --- | --- | --- | --- |
| `modell/beispiele/m239.yaml` | `cores` 2, `memory` 2048, `storage` 8 | 2 vCPU, 2048 MiB, 12 GiB | KubeVirt und AWS |
| `modell/beispiele/m254.yaml` | `cores` 2, `memory` 2048, `storage` 12 | 2 vCPU, 2048 MiB, 12 GiB | KubeVirt und AWS |
| `modell/beispiele/m426.yaml` | `cores` 2, `memory` 3584, `storage` 8 | 2 vCPU, 3584 MiB, 12 GiB | KubeVirt |

Der Datenträger von m239 und m426 ist auf den Mindestwert des Modells angehoben. Dienste und Modul-Repositories der Profile bildet Modellversion 1.0 nicht ab, die drei Definitionen stellen deshalb dieselbe Ubuntu-VM mit HTTP-Testdienst bereit wie die Referenz.

Die Definitionen sind mit der Modellprüfung und den automatisierten Tests geprüft. Auf KubeVirt habe ich alle drei Profile erstellt und wieder entfernt, bei m426 waren in der VM 3409 MiB Arbeitsspeicher sichtbar. Auf AWS liegen für die Profile keine Läufe vor, m426 weist der AWS-Adapter wegen des festgelegten Instanztyps ab.

#### Lokale Validierung

Für die Modellprüfung sind [PyYAML](https://pyyaml.org/wiki/PyYAMLDocumentation) 6.0.3 und jsonschema 4.26.0 in `requirements.txt` festgeschrieben. Die Validierung verwendet ein lokales Schema und benötigt nach der Installation keinen Netzwerkzugriff. Die explizite Auswahl von `Draft202012Validator` und die zusätzliche Formatprüfung folgen der [jsonschema-Dokumentation](https://python-jsonschema.readthedocs.io/en/stable/validate/).

Im aktivierten Python-Umfeld, aus dem Repository-Verzeichnis:

```bash
python -m pip install -r requirements.txt
python scripts/modell-pruefen.py modell/beispiele/referenz.yaml
python scripts/modell-pruefen.py modell/beispiele/ungueltig-ram.yaml
```

Die gültige Definition liefert Exitcode 0, die ungültige Exitcode 1 mit dem betroffenen Feldpfad und der verletzten Mindestanforderung. Auf dem Zielsystem liefern die beiden Aufrufe die folgende Ausgabe.

![Terminal mit gültiger Prüfung der Referenzdefinition und abgewiesener Definition mit zu wenig Arbeitsspeicher](bilder/terminal/terminal-modell-pruefen.png)

<small id="abb-12"><em>Abbildung 12: Modellprüfung einer gültigen und einer ungültigen Definition</em></small>

Neben den Schemaregeln prüft der YAML-Lader mehrdeutige Eingaben: doppelte Feldnamen, Alias-Verweise, mehrere Dokumente und nicht JSON-kompatible Werte werden abgewiesen. Die Ed25519-Prüfung kontrolliert auch den binären Aufbau des öffentlichen Schlüssels. Fehlermeldungen nennen den betroffenen Feldpfad, ohne eingegebene Werte oder YAML-Zeilen auszugeben. Das Werkzeug validiert Dateien und verändert keine Infrastruktur.

Automatisierte Modelltests prüfen Pflichtfelder, Mindestkapazitäten, Datentypen, Versionen, Plattformfelder, öffentliche Schlüssel und fehlerhafte YAML-Eingaben. Befehlsaufrufe aus einem anderen Arbeitsverzeichnis prüfen zusätzlich Ausgabe und Exitcodes. Die Abgrenzung zu echten Infrastrukturtests steht bei den Funktionsprüfungen.

### 4.4 Agent und Kommandozeile

Der Agent ist der Teil, der alles zusammenhält: Er prüft das Modell, führt den Zustand und ruft den Plattformadapter auf. Der Einstieg erfolgt über `python -m agent`, die Lebenszyklussteuerung liegt in `agent/lebenszyklus.py`, und die CLI nimmt die Argumente entgegen und gibt Ergebnisse und Fehler zurück. Vier Befehle steuern den Lebenszyklus, der fünfte, `platform-status`, liest nur den Zustand der Plattform. Beide Plattformen bieten dieselben fünf Operationen an, nur die erzeugten Ressourcen unterscheiden sich:

| Operation | KubeVirt | AWS EC2 |
| --- | --- | --- |
| `platform-status` | Knoten, KubeVirt und VM-/VMI-Bestand | Region und gekennzeichnete EC2-Instanzen |
| `create` | VM, Datenträger und NodePort-Service | EC2-Instanz, EBS-Datenträger, Netzwerkschnittstelle und Security Group |
| `status` | Aktueller Bestand sowie VM- und HTTP-Bereitschaft | Aktueller Bestand sowie Instanz- und HTTP-Bereitschaft |
| `reset` | Abbau und Neuerstellung aus dem gespeicherten Modell | Abbau und Neuerstellung aus dem gespeicherten Modell |
| `delete` | Laufbezogener Abbau mit Speicherabschluss | Laufbezogener Abbau mit Kontrolle der gespeicherten AWS-IDs |

Der Code ist in folgende Bestandteile gegliedert:

| Bestandteil | Aufgabe |
| --- | --- |
| `agent/cli.py` | Befehle, Argumente, Hilfe und Exitcodes |
| `agent/ausgabe.py` | Fortschritt, Ergebnisübersicht und vollständige JSON-Ausgabe |
| `agent/konfiguration.py` | Externe Konfiguration einlesen und prüfen |
| `agent/lebenszyklus.py` | Erstellung, Statusprüfung, Reset und Abbau steuern |
| `agent/zustand.py` | Modell, Operationen und Ressourcen persistent speichern |
| `agent/mcp_client.py` | Konfigurierten MCP-Prozess aufrufen und Antworten prüfen |
| `adapter/` | Werkzeugvertrag, KubeVirt- und AWS-Aufrufe sowie gemeinsame Cloud-init-Erzeugung |

#### Aufruf und Zusammenspiel

`agent` ist ein Python-Package, also ein Verzeichnis mit Python-Modulen. Der Aufruf `python -m agent` startet die Datei `agent/__main__.py`, die die Funktion `main` in `agent/cli.py` aufruft. Eine Installation als eigenes Programm ist dafür nicht nötig, der Aufruf erfolgt aus dem Repository-Verzeichnis mit aktiviertem Python-Umfeld.

Ein Befehl durchläuft immer dieselben Stationen:

1. **CLI:** `agent/cli.py` liest Befehl und Optionen und lädt die Konfiguration.
2. **Zustand:** `agent/zustand.py` speichert Modell, Auftrag und Ressourcen in einer SQLite-Datei.
3. **Adapter:** `agent/mcp_client.py` startet den Adapter der gewählten Plattform als eigenen Prozess und ruft dessen Werkzeuge über MCP auf.
4. **Ausgabe:** `agent/ausgabe.py` zeigt Fortschritt und Ergebnis.

Das Sequenzdiagramm zeigt diesen Weg für einen Erstellungsbefehl von der Eingabe bis zur Meldung, dass die Lernumgebung bereit ist.

![Sequenzdiagramm mit Bedienperson, Agent, MCP-Adapter, Plattform und Lernumgebung](bilder/diagramme/sequenz-weg-eines-befehls.png)

<small id="abb-13"><em>Abbildung 13: Weg eines Erstellungsbefehls von der Eingabe bis zur Bereitschaftsmeldung</em></small>

Die Lösung enthält zwei voneinander unabhängige MCP-Verbindungen. Die erste verbindet den Agenten mit dem KubeVirt- oder AWS-Adapter und wird bei jedem Befehl verwendet. Die zweite ist der lesende Statusserver, über den ein externer MCP-Client den Zustand einer Lernumgebung abfragen kann. Für die Bedienung über die CLI wird der Statusserver nicht gebraucht.

#### Kennungen

Drei Angaben kommen in fast jedem Befehl vor, die Hilfe `python -m agent --help` erklärt sie ebenfalls und zeigt Beispielbefehle:

| Angabe | Bedeutung | Beispiel |
| --- | --- | --- |
| Name, `--name` | Frei gewählter Name der Maschine. Er bleibt für create, status, reset und delete gleich. Intern heisst er Laufkennung; die frühere Schreibweise `--run-id` gilt weiter. | `demo-01` |
| Operationskennung, `--operation-id` | Kennung eines einzelnen Auftrags. Der Agent erzeugt sie selbst. Sie wird nur angegeben, um einen unterbrochenen Auftrag fortzusetzen. | `reset-demo-01` |
| Anzahl, `--count` | Mehrere gleiche Lernumgebungen aus derselben Definition. Die Namen erhalten die Endungen `-1`, `-2` und so weiter. Mit derselben Anzahl gelten status, reset und delete für die ganze Gruppe. | `--name demo --count 2` ergibt `demo-1` und `demo-2` |

Für den normalen Ablauf genügt der Name. Nach einem Fehler nennt die Ausgabe die Operationskennung, mit der sich der Auftrag fortsetzen lässt. Bei falschen Eingaben hilft die CLI weiter. Eine ungültig geschriebene Kennung weist sie mit der Schreibregel und einem Beispiel zurück. Bei einer unbekannten Laufkennung nennt die Meldung die Kennung und verweist auf die Übersicht. Ist unter dem Namen eine Gruppe gespeichert, nennt sie deren Maschinen und die passende Anzahl für `--count`.

#### Konfiguration

Die Konfiguration trennt technische Einstellungen vom fachlichen Modell. Mit `--platform` wählt die CLI automatisch die passende Standarddatei:

| Plattform | Standardkonfiguration |
| --- | --- |
| `kubevirt` | `agent/beispiele/konfiguration.yaml` im Repository, unabhängig vom Arbeitsverzeichnis |
| `aws` | `~/.config/diplomarbeit/aws.yaml` im Benutzerverzeichnis |

Eine ausdrücklich mit `--config` vor dem Befehlsnamen angegebene Datei hat Vorrang. Die Standarddateien müssen vorhanden und gültig sein, insbesondere legt der Agent die lokale AWS-Konfiguration weder selbst an noch ersetzt er sie durch die Vorlage für reine Statusabfragen. Fehlt eine Datei, nennt die Fehlermeldung den Standardpfad und verweist auf `--config`.

```bash
python -m agent create modell/beispiele/referenz.yaml \
  --platform kubevirt --name lokal-01
python -m agent create modell/beispiele/referenz.yaml \
  --platform aws --name cloud-01
python -m agent status --name cloud-01
```

Die Plattform wird nur bei `create` gewählt. `status`, `reset` und `delete` lesen sie aus dem gespeicherten Lauf und verwenden die Standardkonfiguration dieser Plattform, ausgehend von der Zustandsdatei der KubeVirt-Standardkonfiguration. `--platform` bleibt bei diesen Befehlen erlaubt, muss dann aber zum gespeicherten Lauf passen. Bestehende Aufrufe mit `--platform` oder einer expliziten Konfiguration funktionieren unverändert.

Ohne `--name` zeigt `status` eine Übersicht der vorhandenen Lernumgebungen mit Laufkennung, Plattform, gespeichertem Zustand und Zeitpunkt der letzten Änderung, nach Namen geordnet und Zahlen nach ihrem Wert. Abgebaute Lernumgebungen nennt die Übersicht nur als Zahl, mit `--all` erscheinen auch sie, und mit `--platform` nur die Läufe dieser Plattform.

```bash
python -m agent status
python -m agent status --all
python -m agent status --name lokal-01
```

Die Übersicht liest nur die SQLite-Datei und ruft keine Plattform auf. Sie bestätigt deshalb weder den VM-Zustand noch die HTTP-Bereitschaft, dafür ist `status --name` da. Im JSON-Modus erscheint die Übersicht als ein Objekt mit dem Ereignis `overview` und der Liste `runs` und enthält dort immer alle gespeicherten Läufe.

Die KubeVirt-Vorlage lautet:

```yaml
stateFile: zustand.sqlite3
adapters:
  kubevirt:
    command: python
    args: ["-m", "adapter.kubevirt"]
    timeoutSeconds: 30
```

`command` und `args` bestimmen den Adapterprozess, `timeoutSeconds` begrenzt einen MCP-Aufruf einschliesslich Verbindungsaufbau. Der Adapter wird mit dem Repository als Arbeitsverzeichnis gestartet, und bei `command: python` verwendet der Agent dafür seinen eigenen Python-Interpreter. Das virtuelle Python-Umfeld muss deshalb nicht aktiviert sein, solange der Agent selbst mit dessen Interpreter läuft.

Die Hilfe funktioniert ohne Konfigurationsdatei. Die CLI beendet sich mit Exitcode 0 bei Erfolg, 1 bei Konfigurations-, Modell-, Zustands- oder Adapterfehlern, 2 bei ungültigen Argumenten und 130 nach Ctrl+C, die zugehörigen Massnahmen führt die [Fehleranalyse im Runbook](runbook.md#fehleranalyse) auf.

#### Ausgabe

Standardausgabe und Fehlerausgabe verwenden UTF-8. Die CLI zeigt standardmässig lesbare Meldungen: den Namen in der Zeile `Maschine`, den Auftrag, den aktuellen Fortschritt und eine Ergebnisübersicht. Bei Erstellung und Reset unterscheidet sie ausdrücklich zwischen laufender VM und bestätigtem HTTP-Dienst, weil eine laufende VM allein noch keine nutzbare Lernumgebung ist. Die Statusansicht trennt gespeicherte Phase, VM-Zustand, VM-Bereitschaft und HTTP-Bereitschaft und zeigt den Ressourcenbestand in zwei Zeilen: die Zahl der virtuellen Maschinen und die Zahl der zugehörigen Ressourcen, gegliedert nach Ausführung, Speicher und Netzwerk. Eine Lernumgebung mit einer VM umfasst auf KubeVirt deshalb mehrere Ressourcen, etwa Datenträger und Netzwerkdienst. Der Zustand der VM-Instanz erscheint nur, wenn er vom VM-Zustand abweicht. Verfügbare HTTP- und SSH-Zugangsangaben stehen beim Ergebnis. Beim Abbau zeigt die CLI bestätigte Entfernungen und die verbleibende Anzahl bekannter Ressourcen, unveränderte Abbaumeldungen höchstens alle 30 Sekunden.

Mit `--json` bleibt die vollständige maschinenlesbare Ausgabe verfügbar. Lebenszyklusereignisse erscheinen dann als JSON-Zeilen mit UTC-Zeitstempel, Ereignis, Laufkennung und Operationskennung, einschliesslich Zustandsangaben, Ressourcen-UIDs und Speichermetadaten. `platform-status` liefert in diesem Modus das strukturierte Plattformobjekt einschliesslich MCP-Protokollversion. Die Option kann vor oder nach dem Befehlsnamen stehen. Skripte, die CLI-Ausgaben als JSON lesen, müssen `--json` setzen, direkte Python-Aufrufe der Lebenszyklusfunktionen behalten die JSON-Ereignisse als Voreinstellung.

Fehlermeldungen gehen unabhängig vom Ausgabeformat lesbar an stderr. Ein behandelter Lebenszyklusfehler erscheint im JSON-Modus zusätzlich als strukturiertes Fehlerereignis auf stdout. Die Textansicht nennt den gespeicherten Fehlerzustand, die Zahl bekannter Ressourcen und das Vorgehen zur Wiederaufnahme. Das Ausgabeformat verändert weder Exitcodes noch Zustandsübergänge.

### 4.5 Persistenter Zustand und Kapazitätsgrenze

Der Agent merkt sich alles, was er über eine Lernumgebung weiss, in einer SQLite-Datenbank. Die Wahl begründet ADR-007. Bevor der Agent zum ersten Mal etwas auf der Plattform verändert, speichert er die Definition und den Auftrag. Bricht ein Lauf später ab, ist damit immer noch bekannt, welche Umgebung verwaltet wird und welche Ressourcen schon entstanden sind.

Die Datenbank besteht aus drei Tabellen:

| Tabelle | Gespeicherte Daten |
| --- | --- |
| `runs` | Laufkennung, Plattform, unveränderter Modell-Snapshot, Modell-Hash, Phase und aktuelle Operationskennung |
| `operations` | Operationskennung, Art create/reset/delete, Status running/succeeded/failed, letzte Ablaufphase, Kennzeichnung des Prozessschutzes, Fehlercode und Zeitstempel |
| `resources` | Laufkennung, Ressourcentyp, Name, UID, Namespace beziehungsweise clusterweiter Bereich und zusätzliche Speichermetadaten |

Aus dem geprüften Modell erzeugt `modell/snapshot.py` einen Schnappschuss: Das Modell wird als JSON mit sortierten Schlüsseln serialisiert und daraus ein SHA-256-Hash gebildet. Formatierung und Reihenfolge der YAML-Datei spielen für den Hash keine Rolle, nur der Inhalt. Dieser Schnappschuss ist die Grundlage für `reset`: Der Agent baut die Umgebung aus der gespeicherten Definition neu, nicht aus der YAML-Datei auf der Festplatte. Wer die Datei nachträglich ändert, verändert damit keinen bestehenden Lauf. Für eine andere Definition braucht es eine neue Laufkennung.

Zwei Mechanismen verhindern, dass sich zwei Agentenprozesse gegenseitig in die Quere kommen. Erstens laufen Zustandsprüfung und Änderung in einer kurzen Transaktion mit `BEGIN IMMEDIATE`, und ein eindeutiger Index lässt pro Lauf höchstens eine Operation im Status `running` zu. Die Transaktion bleibt dabei nicht offen, während der Agent auf die Plattform wartet, sonst würde ein langsamer Plattformaufruf die ganze Datenbank blockieren. Zweitens schützt `gemeinsam/prozessschutz.py` die gesamte schreibende Operation über eine Sperrdatei pro Lauf im Verzeichnis `<Zustandsdatei>.agent-locks`. Ein neuer Agent muss diese Datei exklusiv öffnen und schreibt eine zufällige Sitzungskennung hinein. Danach halten Agent und Adapter eine Lesetransaktion darauf, solange sie arbeiten. Ein zweiter Agent kommt erst wieder an die Sperre, wenn beide fertig sind, auch dann nicht, wenn er dieselbe Operationskennung verwendet. Die Datenbank ist damit für den lokalen Agentenbetrieb ausgelegt, nicht für mehrere Hosts.

Der Adapter hält den Schutz sowohl während seines Prozesses als auch innerhalb der Werkzeugausführung und prüft vor jedem Werkzeugaufruf die Sitzungskennung. Ein verspätet gestarteter Adapter einer abgelösten Sitzung wird dadurch abgewiesen, und der Client verlangt zusätzlich die Bestätigung des Adapters über MCP. Die Sperrdateien sind von Git ausgeschlossen und dürfen nicht gelöscht werden, um einen Auftrag freizugeben: Ein neuer Dateipfad würde die Sperre noch aktiver Prozesse umgehen.

Das Schema trägt mit `PRAGMA user_version` eine Versionsnummer. Version 5 speichert zusätzlich mit `guarded`, ob eine Operation unter Prozessschutz begonnen wurde, und die gespeicherte Ablaufphase unterscheidet bei einem fehlgeschlagenen Reset zwischen Abbau und Neuerstellung. Ältere unterstützte Versionen werden migriert, wobei vorhandene Ressourcenkennungen und Speicherdetails erhalten bleiben, unbekannte Versionen werden abgewiesen. Alte laufende Aufträge erhalten bei der Migration keinen nachträglichen Prozessschutz und werden nicht automatisch übernommen.

#### Zustandsübergänge im Normalablauf

```mermaid
stateDiagram-v2
    direction LR

    state "Nicht vorhanden" as absent
    state "Wird erstellt" as creating
    state "Bereit" as ready
    state "Wird gelöscht" as deleting

    [*] --> absent
    absent --> creating: create
    creating --> ready: VM und HTTP bereit
    ready --> deleting: reset oder delete
    deleting --> absent: delete abgeschlossen
    deleting --> creating: reset, Abbau bestätigt
```

<small id="abb-14"><em>Abbildung 14: Zustandsübergänge im Normalablauf</em></small>

Ein Übergang von `deleting` nach `creating` oder `absent` setzt voraus, dass das bestätigte Ressourceninventar leer ist. Vorher gleicht der Lebenszyklus zusätzlich mit der Plattform ab, denn der Zustandsspeicher allein kann nicht beweisen, dass auf Kubernetes nichts mehr vorhanden ist. Für `ready` müssen Ressourcen gespeichert sein, und VM- und HTTP-Bereitschaft prüft der Agent selbst. status liest den Plattformzustand und prüft die Dienstbereitschaft, verändert die gespeicherte Phase aber nie.

#### Fehlerbehandlung und Wiederaufnahme

```mermaid
stateDiagram-v2
    direction LR

    state "Wird erstellt" as creating
    state "Fehler" as error
    state "Wird gelöscht" as deleting

    creating --> error: Fehler oder Abbruch
    deleting --> error: Fehler oder Abbruch
    error --> creating: Erstellung fortsetzen
    error --> deleting: Abbau fortsetzen oder bereinigen
```

<small id="abb-15"><em>Abbildung 15: Zustandsübergänge bei Fehler und Wiederaufnahme</em></small>

Die Fehlerpfade gelten für behandelte Adapterfehler, Timeouts und Ctrl+C. In allen drei Fällen bleiben der Auftrag, seine letzte Ablaufphase und das bekannte Inventar gespeichert, damit sich der Auftrag später fortsetzen lässt. Für die Wiederaufnahme gilt je nach Situation:

| Situation | Voraussetzung und Vorgehen |
| --- | --- |
| Fehlgeschlagenes create | Dieselbe Erstellungskennung mit unverändertem Modell und unveränderter Plattform fortsetzen, die gespeicherte Ablaufphase ist `creating`. Alternativ mit einem neuen delete-Auftrag bereinigen |
| Reset nach behandeltem Fehler | Dieselbe Reset-Kennung erneut verwenden, die gespeicherte Abbau- oder Erstellungsphase `deleting` oder `creating` wird fortgesetzt |
| delete nach behandeltem Fehler | Dieselbe Löschkennung erneut verwenden und den Restbestand abgleichen, die gespeicherte Ablaufphase ist `deleting` |
| Hart beendeter Prozess mit geschütztem Auftrag `running` | Dieselbe Kennung verwenden. Der Agent erwirbt zuerst die Prozesssitzung, liest den Bestand und setzt dann die gespeicherte Phase fort |
| Noch aktiver Agent oder Adapter | Ein zweiter Schreibbefehl wird abgewiesen, der ursprüngliche Auftrag läuft weiter |
| Alter laufender Auftrag ohne Prozessschutz | Die automatische Übernahme wird abgewiesen, eine fehlende alte Prozesssperre bestätigt kein Prozessende |
| Fremde UID, unpassende Kennzeichnung oder unklare Speicherzuordnung | Fehler prüfen, der Adapter übernimmt oder entfernt das widersprüchliche Objekt nicht ungeprüft |

Ein harter Prozessabbruch führt nicht automatisch in die Phase `error`, denn in SQLite bleibt der Auftrag zunächst als `running` gespeichert. Beim nächsten Schreibbefehl muss der Agent zuerst die exklusive Prozesssitzung erwerben. Für einen geschützten Auftrag gleicht er danach den Plattformbestand lesend ab, ergänzt das Inventar und markiert den verlassenen Auftrag als `interrupted`, sichtbar am Ereignis `operation_recovered`. Derselbe Auftrag kann anschliessend in seiner gespeicherten Ablaufphase fortfahren. Scheitert der Bestandsabgleich, bleibt der laufende Auftrag erhalten. Freigegeben wird er nie allein aufgrund seines Alters oder einer nicht mehr sichtbaren PID, weil ein von Kubernetes angenommener Auftrag unabhängig vom aufrufenden Prozess weiterlaufen kann.

Neue Beobachtungen ergänzen das Inventar, aber eine reine Statusabfrage trägt nie etwas aus: Erst der Abbau bestätigt die Entfernung einer Ressource. Dadurch bleiben auch früher beobachtete Importer-Pods oder temporäre Datenträger für die Abschlusskontrolle bekannt. Antworten eines inzwischen abgelösten Auftrags weist der Agent über die aktuelle Operationskennung ab.

#### Obergrenze von 30 VMs

Modellversion 1.0 beschreibt genau eine VM pro Lauf, eine Schülerzahl oder eine frei wählbare Anzahl VMs ist kein Eingabefeld des Modells. Begrenzt wird deshalb der verwaltete Bestand:

- Innerhalb einer Zustandsdatenbank reservieren höchstens 30 nicht als `absent` bestätigte Läufe einen Platz. Begonnene, bereite, im Abbau befindliche und fehlgeschlagene Läufe zählen mit.
- Prüfung und Reservierung erfolgen atomar beim Erstellungsauftrag. Zwei gleichzeitige Aufträge können denselben freien Platz nicht beide erhalten.
- Auf KubeVirt begrenzt eine ResourceQuota im verwalteten Namespace zusätzlich die Anzahl der VM- und VMI-Objekte auf jeweils 30.

Die Quota schützt den lokalen Namespace auch bei konkurrierenden API-Aufrufen, und der Adapter prüft ihren beobachteten Zustand, bevor er eine VM erstellt. Gemeinsame Basisressourcen ausserhalb des verwalteten Namespace gehören nicht zu dieser Quota, und ein Reset behält seine bestehende Reservierung. Die Zahl 30 ist eine festgelegte Obergrenze, keine nachgewiesene Kapazität des Hosts: Ein Lastversuch mit 30 gleichzeitig nutzbaren VMs wurde nicht durchgeführt, und die Ressourcenanforderungen einer einzelnen VM prüfen weiterhin Modell und Plattform.

### 4.6 MCP-Vertrag und Adapterkommunikation

Agent und Adapter sind getrennte Programme. Der Agent startet den konfigurierten Adapter als lokalen Unterprozess und spricht mit ihm über [MCP mit stdio](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio), also über Standardein- und Standardausgabe des Prozesses. Für jeden Werkzeugaufruf werden Verbindung und Prozess im SDK-Kontext verwaltet. stdout ist dem Protokoll vorbehalten, Diagnosen werden davon getrennt ausgegeben, sonst würden sie die Protokollnachrichten stören. Der KubeVirt-Adapter führt die Kubernetes-Aufrufe über kubectl aus, der AWS-Adapter ruft EC2 und STS über Boto3 auf, und für beide verwendet der Agent denselben MCP-Client.

Die direkten Abhängigkeiten stehen festgeschrieben in `requirements.txt`: PyYAML 6.0.3, jsonschema 4.26.0, MCP-Python-SDK 2.3.0, AnyIO 4.15.1, httpx2 2.16.0 und Boto3 1.43.123. Grundlage der Client- und Server-Anbindung ist das [MCP-Python-SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0). Die Protokollversion bestimmt das SDK, der lokale Durchstich verwendete `2026-07-28`. Nach der Spezifikation dieser Fassung trägt jede Anfrage ihre Protokollversion, den Aushandlungsschritt beim Verbindungsaufbau aus früheren Fassungen gibt es nicht mehr. Im eigenen Client ist keine Protokollversion fest eingetragen.

Beide Adapter bieten fünf gemeinsame Werkzeuge an, der AWS-Adapter zusätzlich das lesende `check_reset`. Für `adapter/kubevirt.py` sind das:

| Werkzeug | Argumente | Ergebnis |
| --- | --- | --- |
| `platform_status()` | Keine | Plattform, Knotenbereitschaft, KubeVirt-Phase und VM-/VMI-Bestand |
| `process_guard()` | Keine; Sitzung aus der Prozessumgebung | Bestätigung der aktuellen Sitzungskennung vor einem geschützten Werkzeugaufruf |
| `create(run_id, operation_id, model)` | Lauf, Auftrag und validierbares Modell | `complete` und die im Schritt bestätigten Ressourcen |
| `status(run_id)` | Lauf | Tatsächlicher Ressourcenbestand, VM-/VMI-Zustand, Modell-Hash und ermittelte Zugangsangaben |
| `delete(run_id, operation_id, resources)` | Lauf, Auftrag und bekanntes Inventar | `complete`, beobachtete Ressourcen und als entfernt bestätigte Ressourcen |

`adapter/aws.py` bietet ebenfalls `platform_status`, `process_guard`, `create`, `status` und `delete` an. Sein Löschaufruf erhält zusätzlich den gespeicherten `model_hash`, gegen den er das gefundene Inventar prüft, sein Plattformstatus enthält die Region und die gekennzeichneten EC2-Instanzen, und beim laufbezogenen Status bezeichnet `vmiPhase` den auf den gemeinsamen Vertrag abgebildeten EC2-Zustand.

Der Agent setzt Reset auf beiden Plattformen aus delete und create zusammen. Bei AWS ruft er zuvor das lesende Werkzeug `check_reset` auf, das Startkonfiguration, Subnetzzuordnung und Verfügbarkeit des AMI prüft, damit der Abbau nicht beginnt, wenn die Neuerstellung von vornherein scheitern würde.

Ein Lebenszykluswerkzeug antwortet mit `{ok: true, data: ...}` oder `{ok: false, error: ...}`, `platform_status` verwendet bei Erfolg das Feld `status`. Das technische Hilfswerkzeug `process_guard` bestätigt die Sitzung separat mit `{session: ...}`, und eine fehlende oder abweichende Bestätigung verhindert den anschliessenden Werkzeugaufruf. Der Server liefert diese Objekte als strukturierte MCP-Inhalte, und `adapter/vertrag.py` prüft die fachlichen Antworten mit JSON-Schemas: Unbekannte Felder oder unpassende Typen führen zu einem Fehler, statt still durchgereicht zu werden.

Ein Ressourceneintrag enthält `kind`, `name`, `resource_id` und `scope`. Bei Kubernetes ist `resource_id` die UID und `scope` der Namespace, bei einem PV bleibt `scope` leer. Bei AWS enthält `resource_id` die EC2-Ressourcenkennung und `scope` die Region. Optionale `details` sichern bei KubeVirt die PVC-Zuordnung, den Hostpath und den Knotennamen für die Speicherprüfung, und `pathSource` unterscheidet aus der API gelesene Angaben von kontrolliert abgeleiteten historischen Scratch-Pfaden.

Fehler melden die Adapter mit festen Codes:

| Fehlercode | Bedeutung |
| --- | --- |
| `invalid_request` | Ungültiges Modell oder ungültige Auftragskennung |
| `command_not_found`, `transport_error` | Kubernetes-Werkzeug oder MCP-Verbindung nicht verfügbar |
| `platform_error` | Plattformaufruf fehlgeschlagen |
| `timeout` | Zeitgrenze überschritten |
| `invalid_response` | Antwort verletzt den Vertrag |
| `resource_conflict` | Ressourcenbestand, Zuordnung oder Kennzeichnung widerspricht dem Auftrag |
| `capacity_limit` | VM-Obergrenze erreicht |
| `storage_unverified` | Datenträgerzuordnung oder Speicherabschluss nicht bestätigt |
| `aws_query_failed` | AWS-Aufruf fehlgeschlagen, beispielsweise wegen Profil, Lab-Sitzung oder Berechtigung |
| `aws_launch_unconfigured` | Erforderliche Angaben für den EC2-Start fehlen |
| `aws_model_unsupported` | Modell überschreitet den vom EC2-Adapter unterstützten Umfang |
| `aws_image_unavailable` | AMI für die Neuerstellung ist nicht verfügbar |

Der Agent gibt begrenzte Fehlermeldungen aus: Freie Kubernetes- und AWS-Fehlertexte werden weder als Ergebnis durchgereicht noch in SQLite gespeichert, dort stehen nur die zusammengefassten Fehlercodes `timeout`, `platform_error` und `interrupted`. Die Werkzeuge sind nach ihrer Wirkung als lesend oder schreibend gekennzeichnet, die Löschung zusätzlich als destruktiv.

### 4.7 KubeVirt-Adapter und Ressourcenverwaltung

Der KubeVirt-Adapter verwendet die vorhandene MicroK8s-Installation über `microk8s kubectl`, den Entscheid für das Kommandozeilenwerkzeug statt einer Client-Bibliothek begründet ADR-006. Der Kubernetes-Zugriff setzt die bereits berechtigte lokale Benutzerumgebung voraus, die Agent-Konfiguration enthält deshalb keine Clusterzugangsdaten.

#### Umsetzung des Modells

`adapter/kubevirt_manifest.py` übersetzt Modellversion 1.0 in eine [VM](https://kubevirt.io/user-guide/user_workloads/lifecycle/) mit [DataVolume](https://kubevirt.io/user-guide/storage/containerized_data_importer/) und einen NodePort-Service. Die wesentlichen Zuordnungen sind:

| Fachliche Angabe | KubeVirt-Umsetzung |
| --- | --- |
| CPU, RAM und Datenträger | CPU-Kerne, Gastspeicher und Speicheranforderung des DataVolume |
| Ubuntu 24.04, x86_64 | Festgelegtes [Canonical-Cloud-Abbild für Noble](https://cloud-images.ubuntu.com/noble/) auf amd64 |
| Benutzer und öffentlicher SSH-Schlüssel | cloud-init mit gesperrter Passwortanmeldung |
| HTTP-Testdienst | systemd-Dienst mit Python-HTTP-Server und erwartetem Inhalt auf Gastport 8080 |
| HTTP und SSH | NodePort-Service mit dynamisch vergebenen Ports |

Das verwendete Abbild ist der Canonical-Build `20260911` aus dem manuellen Referenzlauf. Bei jedem create lädt CDI es von `cloud-images.ubuntu.com` herunter und importiert es in den Datenträger der Maschine. Die veröffentlichte Prüfsumme steht als Annotation an der VM, der Agent prüft das heruntergeladene Abbild zur Laufzeit aber nicht nochmals dagegen. Die gemeinsame Funktion in `adapter/cloud_init.py` richtet Benutzer, öffentliche SSH-Schlüssel und HTTP-Testdienst für beide Plattformen ein. Paketaktualisierungen und Distributionsupgrades sind darin deaktiviert, damit der Start reproduzierbar bleibt.

Der gemeinsame Namespace `diplomarbeit-agent` und die Quota `vm-limit` sind Agent-Infrastruktur und bleiben beim Löschen eines einzelnen Laufs erhalten. Ressourcenname und Labels stehen vor der Erstellung fest: Der Name entsteht deterministisch aus der Laufkennung, die Labels nennen verwaltenden Agenten, Lauf und Erstellungsauftrag, und der Modell-Hash steht als Annotation auf VM und Service. Trifft der Adapter auf vorhandene VM- und Service-Objekte, prüft er diese Besitzkennzeichnungen und die Annotation mit dem Modell-Hash. Die tatsächlichen CPU-, RAM- und Service-Einstellungen liest er dabei nicht gegen das Sollmodell zurück.

#### Laufbezogenes Inventar

Zum Bestand eines Laufs gehören VM, VMI, DataVolume, PVC, Service, Pods, EndpointSlices und die zugehörigen PVs, also auch die Folgeobjekte, die Controller erzeugen. Die Zuordnung erfolgt über Labels, bekannte UIDs und OwnerReferences, beim gebundenen PV zusätzlich über die `claimRef`-Zuordnung zu PVC-UID, Name und Namespace.

CDI kann während des Imports temporäre Scratch-PVCs, Scratch-PVs und Importer-Pods erzeugen. Diese Einträge bleiben im bekannten Inventar, auch wenn sie später bereits verschwunden sind, und wiederverwendete Namen mit anderen UIDs werden getrennt behandelt. So kann ein früherer Pod-Eintrag nie zum Löschen eines fremden Ersatzobjekts führen.

#### Abbau und Speicherabschluss

Vor dem Löschen sichert der Agent die PV-/PVC-Zuordnung und die Angaben zum lokalen Datenverzeichnis. Neue Speichermetadaten gibt der Adapter zuerst zurück, und der Agent speichert sie, bevor der nächste destruktive Schritt folgt.

Löschanfragen enthalten eine UID-Precondition und verwenden Foreground-Löschung, damit sich ein Auftrag auf das beobachtete Objekt bezieht und nicht nur auf dessen wiederverwendbaren Namen. VM und Folgeobjekte werden schrittweise entfernt oder als bereits abwesend bestätigt. Der Adapter erzwingt keine PV-Löschung, der Storage-Provisioner muss den Datenträger und das PV-Objekt selbst bereinigen.

Bei `microk8s-hostpath` reicht ein fehlendes PVC- oder PV-Objekt als Speicherabschluss nicht aus. Geprüft werden auch die Reclaim Policy `Delete`, die gesicherte Zuordnung, der lokale Knoten und das fehlende Datenverzeichnis, und deshalb läuft dieser Adapter auf dem Clusterknoten. Ein fehlender Pfad wird über `lstat` festgestellt, fehlende Zugriffsrechte gelten nicht als bestätigte Entfernung.

Für ältere Inventare mit einem bereits verschwundenen Scratch-PV kann der Pfad nur unter engen Voraussetzungen ergänzt werden: Die Scratch-PVC-UID muss bekannt sein, der PV-Name muss dazu passen und ein vorhandener, verifizierter PV desselben Laufs muss das lokale Speicherverzeichnis bestätigen. Die Scratch-Speicherklasse wird mit der CDI-Konfiguration oder der Klasse des bekannten Ziel-PVC abgeglichen. Bei unvollständiger oder widersprüchlicher Zuordnung stoppt der Abbau mit `storage_unverified` oder `resource_conflict`, statt etwas Falsches zu löschen. Die Pfadbildung und der Fallback auf die Ziel-PVC-Klasse folgen dem [MicroK8s-Hostpath-Provisioner](https://github.com/canonical/hostpath-provisioner/blob/master/hostpath-provisioner.go) und der [Scratch-Auswahl von CDI](https://github.com/kubevirt/containerized-data-importer/blob/main/pkg/controller/util.go).

Der Abbau gilt erst als abgeschlossen, wenn das bekannte Inventar leer ist und eine abschliessende Plattformabfrage keine laufbezogenen Ressourcen mehr findet. Vorhandene Basis-PVCs und Basis-PVs gehören nicht zum Lauf und bleiben unangetastet.

### 4.8 Lebenszyklus und Fehlerbehandlung

#### create und status

create prüft Modell, Kennungen und Zielplattform und speichert danach Snapshot, Auftrag und Reservierung in SQLite. Erst dann ruft es den Adapter auf. Der MCP-Adapter bestätigt die im jeweiligen Erstellungsschritt angelegten oder beobachteten Ressourcen, bei AWS kann ein einziger EC2-Start zugleich eine Instanz, einen Datenträger und eine Netzwerkschnittstelle erzeugen. Der Agent sichert die zurückgemeldeten Ressourcen-IDs vor dem nächsten Schritt. Ist die Erstellung vollständig, beginnt die Bereitschaftsprüfung.

Eine laufende VM genügt dafür nicht. Zusätzlich muss der HTTP-Test Status 200 und den erwarteten Inhalt liefern, bei KubeVirt wird dazu die VMI-Phase geprüft, bei AWS der entsprechend abgebildete EC2-Instanzzustand. Der HTTP-Client folgt keinen Weiterleitungen, verwendet keine Umgebungs-Proxys und begrenzt Zeit und Antwortgrösse. Eine Antwort über 4096 Byte oder mit falschem Inhalt gilt nicht als bereit.

`status` mit `--name` liest den gespeicherten Lauf und fragt die Plattform neu ab. Es zeigt `storedPhase`, `vmState`, `vmiPhase`, `vmReady` und `serviceReady` getrennt, weil die gespeicherte Phase und die Wirklichkeit auseinanderliegen können. Ein fehlgeschlagener Auftrag kann `storedPhase: error` haben, obwohl die bisherige VM weiterläuft und der Dienst antwortet. Umgekehrt beweist eine früher gespeicherte Phase `ready` keine aktuelle Nutzbarkeit. Die Übersicht ohne `--name` liest nur den gespeicherten Stand. Die Statusprüfung ergänzt das Inventar, repariert den Ablauf aber nicht automatisch.

Wird create für eine bereits als bereit gespeicherte Umgebung mit demselben Modell und derselben Plattform wiederholt, prüft der Agent nur den bestehenden Lauf und erstellt keine zweite VM. Ein abweichendes Modell unter derselben Laufkennung weist er zurück.

#### reset und delete

Reset startet für eine bereite Umgebung einen Abbau. Erst wenn der gesamte bekannte Bestand als entfernt bestätigt ist, wechselt die gespeicherte Ablaufphase von `deleting` nach `creating`, danach erstellt der Agent die Umgebung aus dem unveränderten Snapshot neu und wartet erneut auf die HTTP-Bereitschaft. Die neue VM hat auf KubeVirt eine neue UID und auf AWS eine neue Instanz-ID.

Die Wiederholung des zuletzt abgeschlossenen Reset-Auftrags löst nur eine Statusprüfung aus, eine ältere, bereits verwendete Operationskennung wird abgewiesen, und eine neue Reset-Kennung startet einen neuen Reset. Nach einem behandelten Reset-Fehler setzt dieselbe Kennung die gespeicherte Phase fort.

delete verwendet dieselbe Abbaukontrolle und schliesst den Lauf mit `absent` ab. Bei einer Wiederholung prüft es die tatsächliche Abwesenheit und meldet `alreadyAbsent: true`. Auf KubeVirt bleiben gemeinsamer Namespace und Quota bestehen, auf AWS gehört die für den Lauf angelegte Security Group zum Abbau.

#### Zeitgrenzen und Wiederaufnahme

Jede Operation hat eine Zeitgrenze, damit ein hängender Plattformaufruf den Agenten nicht endlos blockiert:

| Grenze | Standardwert | Geltungsbereich |
| --- | --- | --- |
| create | 900 Sekunden | Erstellung bis zur HTTP-Bereitschaft |
| reset | 1200 Sekunden | Abbau und erneute Erstellung bis zur HTTP-Bereitschaft |
| delete | 300 Sekunden | Abbau und Abschlusskontrolle |
| MCP-Aufruf | 30 Sekunden in den versionierten Beispielen, 60 Sekunden in der verwendeten AWS-Laufkonfiguration | Prozessstart, Verbindung und ein Werkzeugaufruf |
| Provider-Aufruf | 15 Sekunden | Kubernetes-Aufrufe sowie Verbindungs- und Lesezeitgrenze der AWS-SDK-Aufrufe |
| HTTP-Prüfung | Höchstens 2 Sekunden pro Versuch | Vollständige Antwort innerhalb der verbleibenden Operationszeit |

Die CLI-Option `--timeout-seconds` verändert die Zeitgrenze von create, reset oder delete. Für einzelne Aufrufe verwendet der Agent die kleinere Grenze aus verbleibender Operationszeit und Adapterkonfiguration. Nach einem Fehler versucht er zusätzlich einen begrenzten lesenden Plattformabgleich und beendet den MCP-Kontext, und dieser Fehlerabgleich und die Prozessbereinigung können über die fachliche Zeitgrenze hinaus dauern. Eine Vorgabe von einer Sekunde bedeutet deshalb nicht, dass der gesamte Prozess nach genau einer Sekunde beendet ist.

### 4.9 AWS-Adapter und EC2-Betrieb

Für AWS läuft der Agent ebenfalls auf `dl380-01` und startet `adapter/aws.py` als MCP-Prozess. Der Adapter verwendet Boto3 1.43.123 mit dem lokalen AWS-Profil `diplomarbeit`: EC2 stellt die VM-Ressourcen bereit, STS prüft das erwartete Konto. Die Zugangsdaten des Learner Labs liegen im AWS-Profil und nicht im Repository.

#### Zuordnung der Referenz-YAML

Der AWS-Adapter verarbeitet unverändert dieselbe `modell/beispiele/referenz.yaml` wie KubeVirt, die Plattformwahl erfolgt mit `--platform aws`. Alles, was AWS-spezifisch ist, gehört zur Adapterkonfiguration und nicht ins Modell:

| Fachliche Anforderung | Umsetzung auf EC2 |
| --- | --- |
| Mindestens zwei vCPU und 2048 MiB RAM | Festgelegter Instanztyp `t3.small` mit zwei vCPU und 2048 MiB |
| Ubuntu 24.04 für x86_64 | Canonical-AMI `ami-0fa5967347d08d2df` in `us-east-1` |
| Mindestens 12 GiB Systemdatenträger | EBS-Volume `gp3` in der angeforderten Grösse, `DeleteOnTermination: true` |
| Benutzer und öffentliche Schlüssel | Gemeinsame Cloud-init-Erzeugung mit gesperrter Passwortanmeldung |
| Testdienst | Python-HTTP-Server als systemd-Dienst auf Port 8080 mit `lernumgebung bereit` |
| Erreichbarkeit von HTTP-Prüfung und SSH | Öffentliche IPv4 der Instanz und eigene Security Group mit je einer Regel für TCP 8080 und TCP 22, beide nur für die öffentliche Agentenadresse als `/32` |

Die unterstützten Anforderungen sind durch `t3.small` begrenzt. Mehr als zwei vCPU, mehr als 2048 MiB RAM, mehr als 100 GiB Datenträger oder mehr als 16 KiB Cloud-init-Daten weist der Adapter ab, bevor er eine Ressource erstellt. Die CLI prüft dieselben Grenzen bereits vor dem Speichern des Laufs, eine unpassende Definition hinterlässt deshalb weder einen Eintrag noch einen belegten VM-Platz.

#### Erstellung und Ressourceninventar

Vor dem ersten Plattformaufruf sichert der Agent das Modell und den Auftrag. Der Adapter prüft dann die Subnetzzuordnung zur konfigurierten VPC, legt eine deterministisch benannte Security Group an und setzt in einem weiteren Schritt die beiden Eingangsregeln für HTTP und SSH in einem Aufruf. Danach startet er genau eine Instanz mit öffentlicher IPv4, Systemdatenträger und Netzwerkschnittstelle. Der Start verlangt IMDSv2 und verwendet die CPU-Credit-Einstellung `standard`.

Ein aus Lauf- und Operationskennung berechneter [`ClientToken`](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/Run_Instance_Idempotency.html) kennzeichnet den EC2-Start, damit ein wiederholter Aufruf keine zweite Instanz erzeugt. Vorhandene Ressourcen werden auf Modell, Auftrag und Startkonfiguration geprüft, und ein bereits sichtbarer passender Instanzbestand wird wiederverwendet. Diesen Wiederholungsfall prüfen die automatisierten Tests über die SDK-Schnittstelle, der Live-Nachweis in den Funktionsprüfungen umfasst einen regulären Start. Alle Ressourcen tragen fünf Tags:

| Kennzeichnung | Zuordnung |
| --- | --- |
| `ManagedBy` | Verwaltung durch `diplomarbeit-agent` |
| `RunId` | Lernumgebung |
| `OperationId` | Erstellungsauftrag |
| `ModelHash` | Unveränderter YAML-Snapshot |
| `LaunchConfig` | Hash aus VPC, Subnetz, HTTP-Quelladresse und AMI |

Die Tags werden beim Anlegen von Security Group, Instanz, EBS-Volume und Netzwerkschnittstelle gesetzt, und der Agent sichert die gemeldeten IDs in SQLite. Die Bestandsabfrage liest alle vier Ressourcentypen mit Seitennavigation und erfasst Datenträger, Netzwerkschnittstelle und Security Group unabhängig davon, ob die Instanz noch aktiv ist. Eine beendete Instanz zählt als entfernt.

#### Status und Abbau

Nach bestätigter Erstellung fragt der Agent den Instanzzustand und den HTTP-Testdienst ab. Erst eine laufende Instanz zusammen mit der erwarteten HTTP-Antwort führt zur gespeicherten Phase `ready`, und ein Statusaufruf mit `--name` fragt AWS und den Dienst jedes Mal neu ab. Die Security Group enthält neben der HTTP-Freigabe eine SSH-Regel für dieselbe Agentenadresse, der Status nennt bei laufender Instanz die öffentliche Adresse mit Port 22, und die Anmeldung erfolgt wie auf KubeVirt vom Agentenhost aus mit dem Schlüssel der Definition.

Vor einem schreibenden Werkzeugaufruf bestätigt der Adapter seine Prozesssitzung und gleicht das AWS-Konto über STS mit der Konfiguration ab, damit er nie im falschen Konto arbeitet. Für delete prüft er die gefundenen Ressourcen gegen Laufkennung, Modell-Hash und Region. Bekannte IDs, die in der Tag-Suche fehlen, sucht er zusätzlich über ihren ID-Filter, und widersprüchliche Besitzkennzeichnungen führen zu einem Fehler.

Der Abbau beendet zuerst die Instanz. Verbliebene EBS-Datenträger und Netzwerkschnittstellen löscht der Adapter nur im Zustand `available`, die Security Group erst, wenn die laufbezogenen Netzwerkschnittstellen verschwunden sind. Neu entdeckte IDs meldet er zuerst an den Agenten zurück, damit sie vor einem Löschaufruf gespeichert sind. Eine erfolgreiche Löschanforderung gilt erst bei einer nachfolgenden Bestandsabfrage als bestätigte Entfernung. Der Agent trägt die IDs einzeln aus und setzt den Lauf nach leerer Abschlusskontrolle auf `absent`.

#### Verwendete Betriebskonfiguration

Die lokale Datei `~/.config/diplomarbeit/aws.yaml` enthält das erwartete Konto, die VPC, das Subnetz und die öffentliche Quelladresse von `dl380-01` als `/32`. Sie verwendet dieselbe Zustandsdatei wie das KubeVirt-Beispiel, die MCP-Zeitgrenze beträgt in dieser Konfiguration 60 Sekunden. Die versionierte Datei `agent/beispiele/aws-status.yaml` enthält die Einstellungen für reine Bestandsabfragen.

| Adapterargument | Wert oder Zweck |
| --- | --- |
| `--profile` | `diplomarbeit`, Profil mit den temporären Learner-Lab-Zugangsdaten |
| `--region` | `us-east-1` |
| `--account-id` | Erwartetes zwölfstelliges AWS-Konto |
| `--vpc-id`, `--subnet-id` | Verifiziertes Netz des Learner Labs |
| `--http-source-cidr` | Öffentliche IPv4 des Agentenhosts als `/32` |

### 4.10 Lesender Statuszugriff

Neben der Verbindung zwischen Agent und Adaptern gibt es eine zweite MCP-Schnittstelle nach aussen. Der MCP-Statusserver `agent.mcp_server` bietet genau ein Werkzeug an: `lernumgebung_status` erhält die Laufkennung und liefert die gespeicherte Phase, den aktuellen VM-Zustand und die HTTP-Bereitschaft zurück. Der Server öffnet die SQLite-Datei im Lesemodus und nutzt für die Live-Abfrage `inspect_status`. Erstellung, Reset und Löschung bleiben der CLI vorbehalten. In den automatisierten Tests ruft ein MCP-Client das Statuswerkzeug über stdio auf und vergleicht dabei die SQLite-Datei vor und nach der Abfrage.

Ich habe den lesenden Zugriff mit Claude Code am KubeVirt-Lauf `s2-kv-01` geprüft. Der aufgeklappte Werkzeugaufruf zeigt die Laufkennung und die Antwort des MCP-Servers. Die VM meldete `Running`, der HTTP-Dienst war bereit (`httpReady: true`).

![Claude Code ruft den MCP-Status für s2-kv-01 auf. Die Antwort zeigt Running und httpReady: true.](bilder/claude-code-mcp-status.png)

<small id="abb-16"><em>Abbildung 16: Lesende MCP-Statusabfrage mit Claude Code</em></small>

## 5 Ergebnisse

Am Anfang steht das Ergebnis. Danach folgen Messkonzept, formale Serien, Vergleich mit LernMAAS, MCP-Bewertung, Funktionsprüfungen und die Grenzen der Aussage.

### 5.1 Ergebnis im Überblick

Alle sechs formalen Läufe waren gültig: je drei aufeinanderfolgende vollständige Läufe auf KubeVirt und AWS mit create, reset und delete, ohne korrigierenden Eingriff.

Für den Vergleich mit dem heutigen Vorgehen nennt das Auftragsblatt vier Vergleichsgrössen. Die Mediane stammen aus je drei Läufen mit derselben Referenzumgebung. Die elf Bedienhandlungen auf LernMAAS stammen aus einem separaten Lernlauf und sind mit den drei Befehlen des Agenten nur eingeschränkt vergleichbar.

| Vergleichsgrösse | LernMAAS | Agent auf KubeVirt | Agent auf AWS |
| --- | --- | --- | --- |
| Bereitstellungszeit bis zur HTTP-Bereitschaft, Median | rund 532 s, davon im Median rund 17 s für den Abschnitt zwischen `Ready` und `Deploying` | rund 106 s | rund 61 s |
| Manuelle Eingriffe je Lauf | elf Bedienhandlungen innerhalb der Messgrenze im beobachteten Lernlauf | drei Befehle | drei Befehle |
| Reproduzierbarkeit | drei Basisläufe in Folge mit gleicher Eingabe und gleichem Ablauf | drei gültige Läufe in Folge ohne Korrektur | drei gültige Läufe in Folge ohne Korrektur |
| Vollständiger Abbau, Median | rund 17 s, Maschine und Pool gelöscht | rund 47 s mit Nachkontrolle von PV und Datenverzeichnis | rund 228 s mit Nachkontrolle bis zum Zustand `terminated` |

Mit dem Agenten war die Lernumgebung auf KubeVirt rund sieben und auf AWS rund acht Minuten früher erreichbar als mit LernMAAS. Beim Abbau ist es umgekehrt, weil der Agent auf die Nachkontrolle wartet. Die Zeitdifferenz stammt vor allem aus der Plattform, den Anteil des Agenten habe ich nicht getrennt gemessen. Der Beitrag des Agenten liegt beim Bedienaufwand und bei der Sicherheit des Ablaufs: ein Befehl statt mehrerer Schritte in Konsole und Oberfläche, die Bereitschaftsprüfung am Dienst statt einer Sichtkontrolle und die Nachkontrolle des Bestands nach dem Abbau.

Die Bewertung der MCP-Anbindung ergab 2,4 Punkte für den direkten Aufruf der Adapter und 2,2 Punkte für MCP. Was die Ergebnisse nicht belegen, steht in den Grenzen der Aussage.

### 5.2 Messkonzept

Die technische Gesamtdauer und der notwendige Bedienaufwand beantworten unterschiedliche Fragen. Eine schnelle Maschine kann lange manuelle Arbeit nicht ausgleichen. Umgekehrt kann ein automatisierter Ablauf trotz längerer Wartezeit weniger Bedienung benötigen. Deshalb werden beide Grössen getrennt betrachtet.

#### Vergleich und Messgrenzen

Vor jedem Lauf sind Zugang, Werkzeuge und Basisinfrastruktur vorbereitet, für die konkrete Lernumgebung bestehen aber noch keine Ressourcen. Einmalige Einrichtung und Reservation liegen ausserhalb der Zeitmessung. Abbildversion, Hardware und bekannte Cache- oder Lastbedingungen werden festgehalten.

Die Aufbaudauer beginnt unmittelbar vor der ersten wiederkehrenden Bedienhandlung und endet bei der ersten beobachteten erfolgreichen HTTP-Antwort. Erwartet werden Status 200 und `lernumgebung bereit`; ein abschliessender Zeilenumbruch ist zulässig. Die VM muss zusätzlich laufen. Gastport 8080 und der tatsächlich erreichbare Prüfendpunkt werden getrennt erfasst, beispielsweise bei einem NodePort-Service.

Der HTTP-Beobachter prüft standardmässig alle zwei Sekunden mit begrenzter Anfragezeit. Weil die Bereitschaft zwischen zwei Prüfungen eintreten kann, bezeichnen die angegebenen Zeitstempel den Beobachtungszeitpunkt. Abweichende Intervalle historischer Versuche stehen beim jeweiligen Ergebnis.

#### Bedienhandlungen und Zeit

Als Bedienhandlung zählt eine bewusste Aktion, etwa ein ausgeführter Befehl, das Öffnen eines Dialogs oder das Setzen zusammengehöriger Eingaben. Automatische API-Aufrufe und Polling zählen nicht dazu. Befehlsblöcke werden nicht in einzelne Tastendrücke zerlegt.

Für Aufbau, Reset und endgültigen Abbau werden aktive Bedienzeit und Handlungszahl getrennt erfasst. Technisches Warten pausiert die aktive Zeitnahme. Zusätzliche Fehlerkorrekturen werden eigens notiert. Die verstrichene Laufzeit eines Befehls ist deshalb keine Messung der aktiven Arbeit.

#### Umfang der Serien

Die Vergleichsbasis umfasst drei abgeschlossene LernMAAS-Läufe. Für den formalen PoC-Nachweis gilt als Zielwert je eine Serie mit drei vollständigen Läufen auf KubeVirt und AWS.

Die drei PoC-Läufe je Plattform müssen aufeinanderfolgend ohne manuelle Korrektur bestehen. Nach einem Fehler und seiner Behebung beginnt die Serie dieser Plattform neu; Fehlversuche bleiben dokumentiert. Lern- und Smoke-Tests zählen nicht zu den formalen Serien.

Für den Vorher-Nachher-Vergleich werden Aufbau bis Readiness und endgültiger Abbau gegenübergestellt. Reset wird als zusätzliche Funktion separat ausgewertet. Minimum, Median und Maximum beschreiben die drei Beobachtungen. Eine allgemeine Zuverlässigkeit lässt sich daraus nicht ableiten.

#### Vollständiger Abbau

Vor dem Löschen wird ein Inventar mit Laufkennung, Ressourcentyp, Name oder ID und Abhängigkeiten gesichert. Gemeinsame Basisressourcen sind darin von den erzeugten Testressourcen getrennt.

| Plattform | Prüfung des Endzustands |
| --- | --- |
| KubeVirt | VM, VMI, DataVolume, PVC, Service und zugeordnete Folgeobjekte sind entfernt. Der gebundene PV wird vor dem PVC-Abbau ermittelt und anschliessend clusterweit geprüft. |
| AWS | Die Instanz ist `terminated`; erzeugte Volumes, Interfaces und weitere laufbezogene Ressourcen sind entfernt oder freigegeben. Die Prüfung verwendet gespeicherte IDs und ergänzende Suchabfragen. |
| LernMAAS | Testmaschine und Testpool sind entfernt. Die gemeldete Hostzuteilung und der vorherige Maschinenbestand werden verglichen. |

Ein PV ist clusterweit und wird durch eine Namespace-Abfrage nicht vollständig erfasst. Tags unterstützen in AWS die Suche, erfassen aber nicht alle Ressourcen. Deshalb reichen weder `kubectl get all` noch eine Tag-Abfrage allein aus. Die Grundlagen sind in der [PV-Dokumentation](https://kubernetes.io/docs/concepts/storage/persistent-volumes/) und der [AWS-Referenz zu GetResources](https://docs.aws.amazon.com/resourcegroupstagging/latest/APIReference/API_GetResources.html) beschrieben.

Fehlende Berechtigung, eine fehlgeschlagene Abfrage und ein Timeout werden als Fehler gewertet. Sie gelten nicht als leerer Bestand. Nach Ablauf der vorab festgelegten Zeitgrenze werden bekannte Restressourcen im Ergebnis aufgeführt.

#### Ablauf eines Laufs

Damit die Läufe vergleichbar bleiben, wird auf beiden Zielplattformen dieselbe Reihenfolge verwendet:

| Phase | Durchführung |
| --- | --- |
| Vorbereitung | Laufkennung vergeben, Codeversion, Definition und Abbild festhalten. Zugang vorbereiten und freien Ausgangsbestand prüfen. |
| create | Zeitnahme vor der ersten Bedienhandlung starten. Erstellung auslösen und den ermittelten HTTP-Endpunkt bis zum erwarteten Inhalt beobachten. |
| status und SSH | Laufenden VM-Zustand, zugeteilte Kapazitäten, Anmeldung und aktiven Testdienst prüfen. |
| reset | Inventar sichern, vollständig abbauen und aus derselben gespeicherten Definition neu erstellen. Neue IDs und zweite Dienstbereitschaft erfassen. |
| delete | Endgültigen Abbau auslösen und Ressourcenabschluss anhand des Inventars prüfen. |
| Auswertung | Verstrichene Zeiten, aktive Arbeit, Bedienhandlungen und Abweichungen je Phase zusammenführen. |

Die Protokolle verwenden UTC. Pollingintervall, Anfrage-Timeout und Gesamtgrenzen werden vor einer Serie festgelegt. Nachkommastellen in den Ergebnistabellen stammen aus der Berechnung mit den gespeicherten Zeitstempeln und bedeuten keine entsprechend hohe Messgenauigkeit.

#### Durchführung der LernMAAS-Basisserie

Die Basisserie habe ich auf `cloud-au-30` mit dem Hilfswerkzeug [`maas-lauf.sh`](messungen/laeufe/lernmaas-basis-20260930/maas-lauf.sh) ausgeführt. Ein Aufruf entspricht einem vollständigen Lauf. Das Werkzeug startet den Beobachter `maas-beobachten.py`, der Eingaben und Ausgangszustand prüft und MAAS sowie den HTTP-Dienst beobachtet, und führt danach das gesicherte `createvms` aus.

Sobald die Maschine den Zustand `Ready` erreicht hatte, habe ich in der MAAS-Oberfläche das Deployment ausgelöst und dabei Betriebssystem und Cloud-init gesetzt. Den Text der Erstkonfiguration hatte ich vor dem Start in der Zwischenablage.

Sobald der Deployment-Endpunkt vorlag, begann das HTTP-Polling. Nach der ersten erfolgreichen HTTP-Antwort prüfte das Werkzeug die Anmeldung per SSH. Nach meiner Bestätigung löschte es die Maschine und den Testpool des Laufs und prüfte, dass beide in Maschinenbestand und Poolliste fehlen. Die Aufbaugrenze lag bei 1800 Sekunden, das HTTP-Polling bei höchstens 900 Sekunden innerhalb dieser Gesamtzeit. Vor der Serie lief ein Probelauf, der nicht zur Serie zählt.

#### Durchführung der formalen PoC-Serien

Die formalen Läufe auf KubeVirt und AWS habe ich auf `dl380-01` mit dem Hilfswerkzeug `scripts/agent-messlauf.py` ausgeführt. Ein Aufruf entspricht einem vollständigen Lauf in dieser Reihenfolge. Das Werkzeug zeigt die Befehle für create, reset und delete an, misst die Zeiten und führt pro Lauf 49 einzelne Prüfungen aus, von den Exitcodes des Agenten über die Anmeldung in der Maschine bis zum Bestand nach dem Abbau. Schlägt eine Prüfung fehl, hält es den Lauf an und wertet ihn als ungültig.

Es galten die Zeitgrenzen des Agenten von 900 s für create, 1200 s für reset und 300 s für delete. Auf AWS habe ich die Grenze für delete vorab auf 600 s gesetzt, weil der Abbau dort in der Funktionsprüfung rund 200 s pro Maschine dauerte. Die Befehle habe ich aus der Zwischenablage eingefügt. Der Regeltext in den Belegen spricht von Eintippen. Vor jeder Serie lief ein Probelauf, der nicht zur Serie zählt.

### 5.3 Formale PoC-Serien

Die formalen Serien sind der Nachweis für die Ziele Z3 und Z4: je drei aufeinanderfolgende vollständige Läufe auf KubeVirt und AWS, wie sie das Messkonzept verlangt. Jeder Lauf besteht aus create, Status- und Gastprüfung, reset mit erneuter Prüfung und delete mit Nachkontrolle. Alle sechs Läufe waren gültig, keine Serie musste neu begonnen werden.

**Gemeinsame Eingaben**

| Merkmal | KubeVirt | AWS |
| --- | --- | --- |
| Serie | `kv-serie-20261205` | `aws-serie-20261206` |
| Zeitraum | 06.12.2026, 11:43 bis 12:02 UTC | 06.12.2026, 12:51 bis 13:26 UTC |
| Ausführung | Agent und Plattform auf `dl380-01` | Agent auf `dl380-01`, AWS Learner Lab in `us-east-1` |
| Abbild | `noble-server-cloudimg-amd64.img` vom 11.09.2026 | `ami-0fa5967347d08d2df` auf `t3.small` |

Beide Serien verwendeten `modell/beispiele/referenz.yaml` mit 2 vCPU, 2048 MiB Arbeitsspeicher und 12 GiB Datenträger sowie den Commit `78d8ecd`. Die Systemuhr des Hosts war vor jedem Lauf synchronisiert. Der Name der KubeVirt-Serie trägt das Datum 05.12., die Läufe fanden am 06.12.2026 statt.

Bis zum 18.11.2026 lief KubeVirt auf dl380-01 mit Software-Emulation (`useEmulation: true`, im Inventar des Referenzlaufs als `--allow-emulation` sichtbar), obwohl der Host KVM unterstützt, wie die Erhebung vom 14.09. zeigt. In der Nacht auf den 18.11.2026 habe ich die Emulation deaktiviert. Der anschliessende Testlauf kvm-test-01 lief mit `-accel kvm` und brauchte 106,479 s bis zur Bereitschaft. Der Referenzlauf vom 22.09. und der Normalablauf vom 13.11. liefen noch emuliert und brauchten für den Aufbau rund 303 und 324 s, die formalen Läufe vom 06.12. mit KVM 104 bis 109 s. Die früheren Läufe belegen deshalb nur die Funktion. Gegenüberstellung und Wirtschaftlichkeit rechnen mit dem Betrieb unter KVM.

**Zeitmessung und Ergebnisse**

Alle Dauern beginnen mit der Bestätigung unmittelbar vor der Eingabe des Befehls. Der Aufbau endet mit der ersten erfolgreichen Antwort des HTTP-Beobachters, der Reset mit der zweiten Bereitschaft und der Abbau mit der abgeschlossenen Nachkontrolle.

| Lauf | Aufbau in s | Reset in s | Abbau mit Nachkontrolle in s |
| --- | ---: | ---: | ---: |
| `kv-serie-20261205-01` | 106,058 | 143,068 | 47,197 |
| `kv-serie-20261205-02` | 109,178 | 142,630 | 47,246 |
| `kv-serie-20261205-03` | 103,700 | 145,316 | 52,653 |
| `aws-serie-20261206-01` | 69,015 | 243,615 | 227,849 |
| `aws-serie-20261206-02` | 60,736 | 277,239 | 231,136 |
| `aws-serie-20261206-03` | 48,978 | 242,146 | 223,109 |

| Phase | Plattform | Minimum in s | Median in s | Maximum in s |
| --- | --- | ---: | ---: | ---: |
| Aufbau bis HTTP-Bereitschaft | KubeVirt | 103,700 | 106,058 | 109,178 |
| Aufbau bis HTTP-Bereitschaft | AWS | 48,978 | 60,736 | 69,015 |
| Reset bis zur zweiten Bereitschaft | KubeVirt | 142,630 | 143,068 | 145,316 |
| Reset bis zur zweiten Bereitschaft | AWS | 242,146 | 243,615 | 277,239 |
| Endgültiger Abbau mit Nachkontrolle | KubeVirt | 47,197 | 47,246 | 52,653 |
| Endgültiger Abbau mit Nachkontrolle | AWS | 223,109 | 227,849 | 231,136 |

Die drei Läufe je Plattform liegen eng beieinander: Auf KubeVirt streut der Aufbau um gut fünf Sekunden, auf AWS um rund 20 Sekunden. Auf AWS war die Referenzumgebung im Median rund 45 Sekunden früher erreichbar als auf KubeVirt, dafür dauerten Reset und Abbau dort deutlich länger. Der Grund ist die Nachkontrolle: Beim Abbau wartet der Agent auf AWS, bis die Instanz beendet ist und Datenträger, Netzwerkschnittstelle und Security Group entfernt sind, und das dauert bei EC2 mehrere Minuten.

Der Zeitverlauf des jeweils ersten Laufs beider Serien zeigt die drei Phasen auf einer gemeinsamen Zeitachse.

![Balken für Aufbau, Reset und Abbau des ersten KubeVirt-Laufs und des ersten AWS-Laufs auf einer Zeitachse](bilder/diagramme/diagramm-zeitverlauf-serie-01.png)

<small id="abb-17"><em>Abbildung 17: Zeitverlauf der Phasen im ersten Lauf der KubeVirt- und der AWS-Serie</em></small>

**Bedienaufwand**

Pro Lauf waren drei Bedienhandlungen nötig, je ein Befehl für create, reset und delete. Alle Prüfungen dazwischen führte das Messwerkzeug aus.

| Serie | Handlungen je Lauf | Aktive Zeit je Lauf in s | Abgewiesene Fehleingaben |
| --- | ---: | --- | --- |
| KubeVirt | 3 | 4,614; 3,911; 9,038 | keine |
| AWS | 3 | 10,835; 16,011; 13,602 | je eine in Lauf 01 und Lauf 02 |

Die aktive Zeit umfasst das Einfügen und Absenden der drei Befehle eines Laufs. In der AWS-Serie hat das Messwerkzeug zwei leere Eingaben vor dem Absenden abgewiesen und als Fehleingabe gezählt. In den Zeitdateien der Läufe heissen sie `korrekturen`. Sie haben den Agenten nie erreicht, am Lauf und an der Plattform war kein Eingriff nötig. Das Kriterium ohne manuelle Korrektur ist damit in allen sechs Läufen erfüllt.

**Ressourcenabschluss und Belege**

Nach create und nach reset bestätigte die Prüfung in der Maschine jeweils 2 vCPU, 2 GiB Arbeitsspeicher, 12 GiB Datenträger und den aktiven Testdienst. Nach jedem delete waren alle Ressourcen beider Erstellungen entfernt, auf AWS standen die Instanzen im Zustand `terminated`, und gegenüber dem Ausgangsbestand war auf beiden Plattformen nichts Neues übrig. Die drei AWS-Läufe haben mit dem Ansatz aus der Preisabschätzung zusammen rund USD 0,014 gekostet, geschätzt nach Listenpreis und nicht abgerechnet.

Im Repository liegen pro Lauf das Ergebnis, die Zeiten, die Laufangaben und die Prüfsummen aller Dateien des Laufs. Die vollständigen Laufordner bewahre ich ausserhalb des Repositorys auf.

| Lauf | Ergebnis | Zeiten | Laufangaben | Prüfsummen |
| --- | --- | --- | --- | --- |
| `kv-serie-20261205-01` | [Ergebnis](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-01/ergebnis.json) | [Zeiten](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-01/zeiten.json) | [Laufangaben](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-01/lauf.json) | [SHA256SUMS](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-01/SHA256SUMS) |
| `kv-serie-20261205-02` | [Ergebnis](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-02/ergebnis.json) | [Zeiten](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-02/zeiten.json) | [Laufangaben](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-02/lauf.json) | [SHA256SUMS](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-02/SHA256SUMS) |
| `kv-serie-20261205-03` | [Ergebnis](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-03/ergebnis.json) | [Zeiten](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-03/zeiten.json) | [Laufangaben](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-03/lauf.json) | [SHA256SUMS](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-03/SHA256SUMS) |
| `aws-serie-20261206-01` | [Ergebnis](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-01/ergebnis.json) | [Zeiten](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-01/zeiten.json) | [Laufangaben](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-01/lauf.json) | [SHA256SUMS](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-01/SHA256SUMS) |
| `aws-serie-20261206-02` | [Ergebnis](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-02/ergebnis.json) | [Zeiten](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-02/zeiten.json) | [Laufangaben](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-02/lauf.json) | [SHA256SUMS](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-02/SHA256SUMS) |
| `aws-serie-20261206-03` | [Ergebnis](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-03/ergebnis.json) | [Zeiten](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-03/zeiten.json) | [Laufangaben](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-03/lauf.json) | [SHA256SUMS](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-03/SHA256SUMS) |

### 5.4 Vergleich mit LernMAAS

Die drei LernMAAS-Basisläufe bilden die Ausgangsmessung, an der sich der Agent messen lassen muss.

#### LernMAAS-Basisserie

Die drei Basisläufe auf `cloud-au-30` verwendeten dieselbe reduzierte Referenzdefinition und umfassten jeweils Erstellung, manuelles Deployment, HTTP, SSH und anschliessenden Abbau. Alle drei Läufe waren erfolgreich.

Die erste Serie vom 07.10.2026 ergab 568, 693 und 919 Sekunden bis zur HTTP-Bereitschaft. Die Streuung lag fast vollständig in meiner Wartezeit bis zum manuellen Deployment, die zwischen 64 und 419 Sekunden dauerte, und die Bedienung war nur im ersten Lauf erfasst. Am 06.12.2026 habe ich die Serie deshalb mit einheitlichem Ablauf wiederholt, bei dem das Deployment unmittelbar nach dem Zustand `Ready` ausgelöst und in jedem Lauf nachgewiesen ist. Ausgewertet wird diese Wiederholungsserie. Die Belege der ersten Serie bleiben im Repository, ihre Dateien sind in der [Prüfsummenliste](messungen/laeufe/lernmaas-basis-20260930/SHA256SUMS-b01-b03) aufgeführt.

**Gemeinsame Eingaben**

| Merkmal | Stand |
| --- | --- |
| Zeitraum | 06.12.2026, 17:12 bis 18:50 UTC |
| Ausführung | KVM-Host `cloud-au-32`, MAAS-Pod 7 |
| Referenz | Profil `daref`, eine VM, 2 vCPU, 2048 MiB RAM, 13 GB Datenträger |
| Abbild | Ubuntu 24.04 LTS, `noble`, amd64, Kernel `ga-24.04`; identischer gesicherter MAAS-Abbildstand |
| Erstkonfiguration | Vollständige `cloud-init-referenz.yaml` mit öffentlichem SSH-Schlüssel und HTTP-Dienst als `nobody:nogroup` |
| Prüfung | HTTP 200 mit `lernumgebung bereit`, erfolgreiche SSH-Anmeldung als `ubuntu`, aktiver Dienst und Gastdatenträger bestätigt |
| Zeitführung | UTC; vor jedem Lauf `NTPSynchronized=yes` |
| Zeitgrenzen | 1800 s Aufbau, HTTP höchstens 900 s darin; Sollintervall und Anfrage-Timeout je 2 s. MAAS-Abfragen des Beobachters höchstens 30 s, für den Abbau war keine Zeitgrenze gesetzt. |

Referenzprofil, Cloud-init, Erstellungsskript, öffentlicher Schlüssel und Beobachter sind in den drei Laufordnern identisch und gegenüber der ersten Serie unverändert, ebenso Name, Architektur und Abbildsätze. Das veränderliche Feld `last_deployed` zählt nicht zur Abbildversion. Cache und Hintergrundlast wurden nicht separat gemessen.

Die Laufkennungen tragen weiterhin das Datum der Vorbereitung.

**Zeitmessung und Ergebnisse**

Die Aufbaudauer reicht vom Startmarker vor `createvms` bis zum ersten Ereignis `ready_observed` im HTTP-Protokoll. Die Abbaudauer reicht vom Abbaustartmarker bis zur bestätigten Prüfung von Maschinenbestand und Pool.

| Lauf | Aufbau bis HTTP in s | davon `Ready` bis `Deploying` in s | Abbau mit Nachkontrolle in s | Ergebnis |
| --- | ---: | ---: | ---: | --- |
| b05 | 523,764 | 12,892 | 17,058 | HTTP und SSH erfolgreich, Maschine und Pool entfernt |
| b06 | 532,055 | 16,594 | 17,660 | HTTP und SSH erfolgreich, Maschine und Pool entfernt |
| b07 | 540,505 | 22,610 | 17,419 | HTTP und SSH erfolgreich, Maschine und Pool entfernt |

Der Abschnitt von `Ready` bis `Deploying` enthält das Deployment in der Oberfläche und die Zeit bis zu meiner Reaktion auf den Zustandswechsel. Der Beobachter fragte MAAS im Abstand von rund drei Sekunden ab.

**Bedienung**

Pro Lauf fielen in der Konsole zwei Bestätigungen an, eine für den Start mit `createvms` und eine für den Abbau. Dazu kam das Deployment in der Oberfläche. Eine Stoppuhr habe ich nicht verwendet. Als Mass für die Arbeit in der Oberfläche dient der Abschnitt von `Ready` bis `Deploying`, der zwischen rund 13 und 23 Sekunden lag. Die einzelnen Handlungen in der Oberfläche habe ich nicht gezählt.

**Ressourcenabschluss und Belege**

Nach jedem Lauf fehlten die gesicherte Maschinen-ID, der VM-Name und der Testpool in MAAS. Alle zuvor erfassten Maschinen blieben vorhanden. Die gesamte gemeldete Hostzuteilung von Pod 7 entsprach jeweils wieder dem Ausgangsstand: acht Kerne, 8192 MiB RAM und 48 000 000 000 Bytes Speicher. Eine direkte Kontrolle der libvirt-Domänen und Datenträgerdateien auf dem KVM-Host erfolgte nicht. Der Abschluss ist durch MAAS-Inventare und Hostzuteilung belegt.

Die [zusammengefasste Auswertung](messungen/laeufe/lernmaas-basis-20260930/auswertung-b05-b07-20261206.json) enthält die Zeitstempel und Teilzeiten. Im Repository liegen pro Lauf die Zeitmarken, das Statusprotokoll, das HTTP-Protokoll, die SSH-Prüfung und die Inventare zum Abbau. Die vollständigen Laufordner bewahre ich ausserhalb des Repositorys auf, die [Prüfsummen](messungen/laeufe/lernmaas-basis-20260930/SHA256SUMS-b05-b07) aller ihrer Dateien liegen bei.

| Lauf | Aufbau | HTTP und SSH | Abbau |
| --- | --- | --- | --- |
| b05 | [Start](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/start-utc.txt), [Status](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/statusbeobachtung.jsonl) | [HTTP](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/http-create.jsonl), [SSH](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/ssh-pruefung.txt) | [Beginn](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/abbau-start-utc.txt), [Kontrolle](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/abbau-kontrolle-utc.txt), [Inventar](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/inventar-vor-abbau.json), [Maschinen](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/maschinen-nachher.json), [Pools](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/pools-nachher.json) |
| b06 | [Start](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/start-utc.txt), [Status](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/statusbeobachtung.jsonl) | [HTTP](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/http-create.jsonl), [SSH](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/ssh-pruefung.txt) | [Beginn](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/abbau-start-utc.txt), [Kontrolle](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/abbau-kontrolle-utc.txt), [Inventar](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/inventar-vor-abbau.json), [Maschinen](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/maschinen-nachher.json), [Pools](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/pools-nachher.json) |
| b07 | [Start](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/start-utc.txt), [Status](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/statusbeobachtung.jsonl) | [HTTP](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/http-create.jsonl), [SSH](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/ssh-pruefung.txt) | [Beginn](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/abbau-start-utc.txt), [Kontrolle](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/abbau-kontrolle-utc.txt), [Inventar](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/inventar-vor-abbau.json), [Maschinen](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/maschinen-nachher.json), [Pools](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/pools-nachher.json) |

#### Gegenüberstellung mit der Ausgangsmessung

Für den Vorher-Nachher-Vergleich stehen die beiden Phasen nebeneinander, die das Messkonzept dafür vorsieht: der Aufbau bis zur ersten HTTP-Antwort und der endgültige Abbau mit Nachkontrolle. Alle Werte gelten für die Referenzumgebung mit einer VM und stammen aus je drei Läufen.

| Phase | Verfahren | Minimum in s | Median in s | Maximum in s |
| --- | --- | ---: | ---: | ---: |
| Aufbau bis HTTP-Bereitschaft | LernMAAS | 523,764 | 532,055 | 540,505 |
| Aufbau bis HTTP-Bereitschaft | Agent auf KubeVirt | 103,700 | 106,058 | 109,178 |
| Aufbau bis HTTP-Bereitschaft | Agent auf AWS | 48,978 | 60,736 | 69,015 |
| Endgültiger Abbau mit Nachkontrolle | LernMAAS | 17,058 | 17,419 | 17,660 |
| Endgültiger Abbau mit Nachkontrolle | Agent auf KubeVirt | 47,197 | 47,246 | 52,653 |
| Endgültiger Abbau mit Nachkontrolle | Agent auf AWS | 223,109 | 227,849 | 231,136 |

Mit dem Agenten war die Lernumgebung auf KubeVirt 7 min 6 s und auf AWS 7 min 51 s früher erreichbar als mit LernMAAS. Beim Abbau ist es umgekehrt, weil der Agent auf die Nachkontrolle wartet, wie oben beschrieben.

Die drei Verfahren liefen auf unterschiedlicher Hardware, und die Nachkontrolle prüft beim Agenten die Plattform direkt statt über MAAS-Inventare. Die Zahlen beschreiben deshalb den Ablauf aus Sicht der Bedienperson und sind kein Leistungsvergleich der Plattformen. Ausserdem stecken im LernMAAS-Aufbau 13 bis 23 Sekunden, in denen ich das Deployment in der Oberfläche ausgelöst habe. Der Median von 532 Sekunden in der Tabelle enthält diesen Bedienabschnitt, ohne ihn liegt er bei rund 515 Sekunden. Die Gegenüberstellung der Mediane in der folgenden Abbildung und die wirtschaftliche Betrachtung verwenden den Wert ohne Bedienabschnitt, weil sie dem Agenten nur die Zeit der Plattform gegenüberstellen.

Zur Einordnung der Differenz gehört, was die Plattform und was der Agent dazu beitragen. Auf LernMAAS entfällt der grösste Teil der rund neun Minuten Aufbauzeit auf die Plattform selbst: MAAS führt vor dem Deployment das Commissioning der virtuellen Maschine durch und installiert danach das Betriebssystem auf einem Host der Generation von 2014. Auf KubeVirt lädt die Plattform bei jedem create das Cloud-Abbild herunter, importiert es und startet die Maschine daraus auf dem DL380, und auf AWS startet sie aus einem AMI. Beides dauert ohne Installation rund eine bis zwei Minuten. Wie viel der Agent selbst zur Zeitersparnis beiträgt, lässt sich aus meinen Messungen nicht isoliert beurteilen, weil mit dem Agenten zugleich Plattform und Hardware wechselten. Einen Vergleich mit einer geübten Person, die dieselbe Plattform ohne Agent bedient, habe ich nicht gemessen. Sein Beitrag liegt, wie im Ergebnisüberblick beschrieben, beim Bedienaufwand und bei der Sicherheit des Ablaufs, und die Nachkontrolle kostet beim Abbau Zeit. Ein Anteil der Zeitdifferenz, der allein auf die Hardware entfällt, lässt sich aus den Daten nicht abtrennen.

![Balkendiagramm der Mediane für Aufbau und Abbau mit LernMAAS, Agent auf KubeVirt und Agent auf AWS](bilder/diagramme/diagramm-mediane.png)

<small id="abb-18"><em>Abbildung 18: Mediane von Aufbau und Abbau im Vergleich von LernMAAS und Agent</em></small>

Beim Bedienaufwand ist der Unterschied deutlicher als bei der Zeit. Mit dem Agenten sind Aufbau und Abbau je ein Befehl, Adresse und Testdienst prüft er selbst. Die aktive Zeit für alle drei Befehle eines Laufs, also create, reset und delete, lag zwischen 3,911 und 16,011 Sekunden, bei eingefügten Befehlen. Bei LernMAAS kam zum Aufruf von `createvms` und zum Abbau das Deployment in der Oberfläche mit Zone, Betriebssystem und Cloud-init-Text dazu. Weil die Basisläufe einen auf eine VM verkürzten Ablauf zeigen und ich die einzelnen Handlungen in der Oberfläche nicht gezählt habe, bleibt es bei dieser qualitativen Aussage. Eine prozentuale Veränderung leite ich daraus nicht ab.

### 5.5 Bewertung der MCP-Anbindung

Dieser Abschnitt beantwortet die zweite Forschungsfrage: Was bringt MCP gegenüber dem direkten Aufruf der Plattformadapter aus Python, und was kostet es? Kriterien, Gewichte und Skala waren vor der Messung festgelegt, damit das Ergebnis die Bewertung nicht beeinflusst. Beide Wege verwenden denselben Provider-Code, verglichen wird also nur der Weg dorthin.

#### Kriterien und Vorgehen

Der Vergleich setzt denselben Provider-Code und dieselben Eingaben voraus. Ein Weg ruft den Provider direkt aus Python auf, der andere über MCP. Mit Provider bezeichne ich den Python-Code eines Adapters, der die Plattformaufrufe ausführt. Der Adapter ist der MCP-Prozess um diesen Code. Die folgenden Kriterien bestimmen, welche Unterschiede der Vergleich erfasst.

| Kriterium | Gewicht | Leitfrage |
| --- | ---: | --- |
| Kopplung | 20 % | Welche Abhängigkeiten entstehen zwischen Agent, Vertrag und Provider? |
| Aufwand | 20 % | Welche zusätzlichen Komponenten, Konfigurationen und Aufrufe benötigt MCP? |
| Testbarkeit | 20 % | Wie lassen sich Adapter und Fehlerfälle jeweils isoliert prüfen? |
| Fehlerbehandlung | 20 % | Wie werden Plattformfehler, Timeouts und Prozessabbrüche an den Agenten übermittelt? |
| Erweiterbarkeit | 20 % | Welche Änderungen wären für einen weiteren Adapter erforderlich? |

Die Projektbeschreibung nennt die fünf Kriterien ohne Rangfolge, deshalb gewichte ich sie gleich. Jeder Weg erhält pro Kriterium 1 bis 3 Punkte: 3 Punkte für gut erfüllt, 2 Punkte für erfüllt mit Einschränkungen und 1 Punkt für schlecht erfüllt. Die gewichtete Summe liegt damit zwischen 1 und 3 Punkten. Gewichte und Skala habe ich am 07.12.2026 vor dem Vergleich festgelegt, ein Ergebnis zugunsten des direkten Aufrufs ist zulässig.

Die Aufteilung in einen Adapter pro Plattform und das MCP-Protokoll zwischen Agent und Adapter sind zwei Entscheide, die Bewertung beurteilt sie getrennt. Für das Kriterium Aufwand messe ich zusätzlich, wie lange die lesende Abfrage des Plattformstatus auf KubeVirt auf beiden Wegen dauert, mit je zehn Aufrufen.

#### Messung der lesenden Abfrage

Am 07.12.2026 habe ich auf `dl380-01` die lesende Abfrage `platform_status` des KubeVirt-Adapters je zehnmal auf beiden Wegen ausgeführt. Der direkte Weg ruft den Provider im selben Python-Prozess auf, der Weg über MCP nutzt den Client des Agenten, der für jeden Aufruf einen eigenen Adapterprozess startet und eine Verbindung aufbaut.

| Weg | Minimum in s | Median in s | Maximum in s |
| --- | ---: | ---: | ---: |
| Direkter Aufruf | 1,114 | 1,145 | 1,241 |
| Über MCP | 2,365 | 2,487 | 2,667 |
| Differenz pro Runde | 1,173 | 1,337 | 1,526 |

Beide Wege lieferten in allen zehn Runden dasselbe Ergebnis. Über MCP dauerte die Abfrage im Median rund 1,3 Sekunden länger und damit gut doppelt so lang wie der direkte Aufruf. Die Differenz entspricht dem Prozessstart und dem Verbindungsaufbau, die bei jedem Werkzeugaufruf anfallen.

#### Bewertung nach fünf Kriterien

Jeder Weg erhält pro Kriterium 1 bis 3 Punkte, jedes Kriterium zählt 20 %. Weil der Agent selbst nie mit direkten Aufrufen gelaufen ist, stützen sich die Punkte für den direkten Weg auf den vorhandenen Code und die Tests.

| Kriterium | Direkter Aufruf | Über MCP | Begründung |
| --- | ---: | ---: | --- |
| Kopplung | 2 | 3 | Über MCP kennt der Agent nur Werkzeugnamen, Vertrag und Startbefehl des Adapters; drei Hilfsfunktionen importiert er trotzdem direkt aus dem Adapterpaket. Beim direkten Aufruf laufen die Provider und ihre Bibliotheken im Prozess des Agenten. |
| Aufwand | 3 | 1 | MCP braucht das SDK, einen Client im Agenten, einen Server pro Adapter, die Adapterkonfiguration und die Sitzungsprüfung `process_guard`. Der direkte Aufruf braucht nichts davon. In meiner Umsetzung startet zudem jeder Werkzeugaufruf einen Prozess, die gemessene Abfrage dauerte gut doppelt so lang. |
| Testbarkeit | 3 | 3 | Die automatisierten Tests prüfen die Provider ohne MCP mit nachgestellter Plattform und den MCP-Transport mit Testadaptern über stdio. Beide Wege lassen sich damit isoliert prüfen. |
| Fehlerbehandlung | 2 | 2 | Über MCP begrenzt der Client jeden Aufruf mit einer äusseren Zeitgrenze, und Fehler des Adapterprozesses erreichen den Agenten als Fehlercode. Dafür kommen Transport- und Protokollfehler dazu, und die Stelle des Fehlers im Adapter bleibt dem Agenten verborgen. Direkt entfallen diese Fehlerquellen, der Agent ist aber allein auf die Fristen im Provider angewiesen. |
| Erweiterbarkeit | 2 | 2 | Auf beiden Wegen sind die Plattformnamen im Agenten an mehreren Stellen fest eingetragen, und der Vertrag enthält ein Statusformat pro Plattform. Für eine weitere Plattform kommt über MCP ein eigenständiges Adapterprogramm dazu, direkt ein Modul im Agenten. |
| Gewichtete Summe | 2,4 | 2,2 | Summe der Punkte mal 20 % |

Der direkte Aufruf erreicht 2,4 Punkte, die MCP-Anbindung 2,2. Den Ausschlag gibt der Aufwand, bei der Kopplung liegt MCP vorn, bei den übrigen drei Kriterien sind beide Wege gleichauf.

#### Einordnung der Bewertung

Die Aufteilung in einen Adapter pro Plattform mit gemeinsamem Vertrag und das MCP-Protokoll als Verbindung dazwischen sind getrennt zu beurteilen. Die Aufteilung trägt die Plattformneutralität und hängt nicht an MCP, denn in der Messung lief derselbe Provider-Code ohne MCP und lieferte dasselbe Ergebnis. MCP fügt eine Prozess- und Protokollgrenze hinzu. Für die Verbindung zwischen Agent und Adaptern auf einem Host zeigt der Proof of Concept keinen Vorteil dieser Grenze, der den Mehraufwand ausgleicht.

Seinen Nutzen hat MCP dort, wo ein fremder Client zugreift, wie beim lesenden Statusserver.

Die gemessene Mehrzeit gehört zu meiner Umsetzung und nicht zum Protokoll. Eine Verbindung, die über eine ganze Operation offen bleibt, habe ich nicht gebaut und nicht gemessen. Mit ihr fiele der Prozessstart nur einmal an.

Die Messung umfasst eine lesende Abfrage auf KubeVirt auf einem Host. Für AWS und für schreibende Werkzeuge liegt kein Messwert vor. Im Repository liegen das [Ergebnis](messungen/laeufe/mcp-vergleich-20261207/ergebnis.json) mit allen Einzelwerten und das [Messwerkzeug](messungen/laeufe/mcp-vergleich-20261207/mcp-vergleich.py).

### 5.6 Funktionsprüfungen auf KubeVirt und AWS

Die Funktionsprüfungen entstanden während der Entwicklung und ergänzen die formalen Serien um Abbruch, Wiederaufnahme und Gruppen. Sie stützen sich auf Konsolenausgaben und zählen nicht zu den formalen Serien.

#### Automatisierte Tests

Das Repository umfasst 64 [Tests](https://github.com/Cancani/diplomarbeit/tree/main/tests) in fünf Dateien. Sie laufen mit [unittest](https://docs.python.org/3/library/unittest.html) unter Python 3.12 ohne Clusterzugriff und prüfen Modell und Konfiguration, CLI und Ausgabe, SQLite-Transaktionen, MCP-Transport und Prozessschutz sowie Erstellung, Bereitschaft, Reset und Abbau. Testbestände und Fake-Provider ersetzen dabei die Kubernetes-API, die erwarteten Boto3-Aufrufe prüft [`botocore.stub.Stubber`](https://docs.aws.amazon.com/botocore/latest/reference/stubber.html). Der Aufruf lautet `python -m unittest discover -s tests -q`, der Testlauf auf dem Zielsystem meldet alle Tests als bestanden. Einen Infrastrukturaufbau belegt ein erfolgreicher Testlauf nicht.

![Terminal mit dem Ergebnis von python -m unittest discover, alle Tests bestanden](bilder/terminal/terminal-unittest.png)

<small id="abb-19"><em>Abbildung 19: Automatisierte Tests auf dem Zielsystem</em></small>

#### Prüffälle auf beiden Plattformen

Auf `dl380-01` und im Learner Lab prüfte ich dieselben Fälle mit derselben `modell/beispiele/referenz.yaml`.

| Prüffall | KubeVirt | AWS |
| --- | --- | --- |
| Normalablauf mit create, status, reset und delete | Testdienst nach Erstellung und Reset erreichbar, beim Reset entstand eine neue VM. Nach dem Abbau keine Ressourcen des Laufs, vier Speichervolumes und ihre Verzeichnisse entfernt | Security Group, Instanz, Netzwerkschnittstelle und EBS-Datenträger erstellt, HTTP-Dienst bereit. Beim Reset neue IDs bei gleichem Modell-Hash. Nach delete lieferten fünf direkte Abfragen mit der AWS CLI leere Listen |
| Wiederholung eines abgeschlossenen Auftrags | Wiederholtes create zeigt den Status der bestehenden VM mit unveränderter UID, wiederholtes delete meldet `alreadyAbsent: true` | Die wiederholte Reset-Kennung liefert nur den Status, alle vier IDs und der Modell-Hash bleiben gleich |
| Ctrl+C während create | Zustand `error` mit bekanntem Inventar. Derselbe Befehl mit derselben Operationskennung stellt die Umgebung fertig, der Status zeigt genau eine VM | Beim Abbruch bestand erst die Security Group. Dieselbe Operationskennung erstellt die Instanz, der Status zeigt genau eine Instanz |
| Ctrl+C während des Abbaus | Zustand `error` mit `interrupted`. Derselbe Auftrag setzt bei `deleting` fort und schliesst ab | Zustand `error` mit vier bekannten Ressourcen. Dieselbe Kennung setzt den Abbau fort und erreicht nach der Neuerstellung HTTP-Bereitschaft |
| Harter Abbruch mit SIGKILL während des Abbaus | Der nächste Start derselben Reset-Kennung meldet `operation_recovered`, bestätigt den Abbau und erreicht HTTP-Bereitschaft | Der nächste Start derselben Reset-Kennung übernimmt den Auftrag, bestätigt den Abbau und erreicht HTTP-Bereitschaft |
| Zweiter Schreibbefehl während eines laufenden Resets | Mit Sperrmeldung und Exitcode 1 abgewiesen, der erste Reset läuft weiter | Kein Live-Test |
| Timeout | Kurze Zeitgrenze vor dem Abbau und um 45 s verzögerte Adapterantwort bei 30 s Zeitgrenze: `timeout`, das Inventar bleibt erhalten, derselbe Auftrag schliesst danach ab | Kein Live-Test, die Fortsetzung nach Timeouts ist automatisiert geprüft |
| Gruppen | Zwei VMs parallel erstellt. Nach dem Abbruch einer Gruppe von drei stellte dieselbe gemeinsame Kennung alle drei bereit, danach `reset --count` und `delete --count` | Gruppe von zwei nach Ctrl+C mit derselben Kennung fertiggestellt. Mit `--parallel 2` endete das Erstellen nach 81 s und 50 s, der Abbau lief nacheinander und dauerte 399 s |
| Bereitschaftsprüfung vom 07.12.2026 | Ein Erfolgsfall und drei Störfälle: falscher Inhalt, Verbindungsfehler und Timeout. Nur im Erfolgsfall meldet der Agent `serviceReady: true` | Gleiches Ergebnis in allen vier Fällen |

Die Belege: [Normalablauf auf KubeVirt](messungen/laeufe/kv-normal-20261113-091803/normalablauf.txt), [Fehlerbehandlung auf KubeVirt](nachweise/agent-fehlerbehandlung.txt), [AWS-Lauf](nachweise/aws-agent-durchstich.txt), [AWS-Reset und Wiederaufnahme](nachweise/aws-agent-reset.txt) sowie die Ergebnisse der Bereitschaftsprüfung auf [KubeVirt](messungen/laeufe/bereitschaft-20261207/bereitschaft-rd-kv-20261207-2/ergebnis.json) und [AWS](messungen/laeufe/bereitschaft-20261207/bereitschaft-rd-aws-20261207-2/ergebnis.json). Bildschirmfotos eines vollständigen AWS-Laufs stehen bei den [Bildnachweisen](#bildnachweise-zum-aws-lauf) im Anhang.

![Terminal mit drei Auszügen: operation_recovered nach SIGKILL, Sperrmeldung mit Exitcode 1 und Fortsetzung nach timeout](bilder/terminal/terminal-kv-wiederaufnahme.png)

<small id="abb-20"><em>Abbildung 20: Wiederaufnahme nach hartem Abbruch, Sperrmeldung und Fortsetzung nach Timeout</em></small>

![Terminal mit fünf leeren Listen der AWS CLI für Instanzen, Datenträger, Netzwerkschnittstellen, Security Groups und Elastic IPs](bilder/terminal/terminal-aws-nachkontrolle.png)

<small id="abb-21"><em>Abbildung 21: Direkte Nachkontrolle mit der AWS CLI nach dem Abbau</em></small>

#### Unterschiede und Erkenntnisse

Nach einem Abbruch verhielten sich beide Plattformen gleich: Der Auftrag bleibt mit seinem Inventar gespeichert, und dieselbe Operationskennung setzt ihn fort, ohne eine zweite Maschine zu erzeugen. Der Unterschied liegt im Abbau. Auf KubeVirt prüft der Adapter zusätzlich den Speicherabschluss auf dem Knoten, auf AWS wartet er, bis die Instanz beendet ist. Die direkte Nachkontrolle mit der AWS CLI bestätigte den Abbau unabhängig von den Tags des Agenten.

Nach einem Timeout können gespeicherter Zustand und Wirklichkeit auseinanderliegen. Die Statusausgabe zeigte in einem Fall einen fehlgeschlagenen Auftrag und zugleich eine weiterhin bereite VM, in einem anderen die Phase `error`, während die VM bereits fehlte. `status` mit `--name` fragt die Plattform deshalb jedes Mal neu ab. Die Übersicht ohne `--name` zeigt nur den gespeicherten Stand aus SQLite.

In einem von zwei Gruppenläufen auf AWS meldete der Abbau der zweiten Lernumgebung einmal `resource_conflict`. Die Wiederholung von delete entfernte die Lernumgebung vollständig. Die Ursache liess sich nicht eingrenzen, weil der Adapter die Fehlertexte von AWS verwirft. Meine Vermutung ist eine kurz widersprüchliche Sicht der EC2-API unmittelbar nach dem Reset, die der Adapter ohne Wiederholung als Konflikt gewertet hat. Der Befund bleibt offen. In den formalen Serien trat er nicht auf.

Die Prüfungen haben Grenzen. Der Normalablauf auf KubeVirt lief noch mit Software-Emulation, seine Dauern sind mit den formalen Serien nicht vergleichbar. Der Timeout-Nachweis betrifft eine gezielte Antwortverzögerung, ein beliebiger Netzwerkausfall ist damit nicht geprüft. Einen Abbruch während gleichzeitiger Starts habe ich auf AWS nicht geprüft.

### 5.7 Grenzen der Aussage

Alle Aussagen dieser Arbeit stützen sich auf Läufe mit einer VM und auf Funktionsprüfungen mit kleinen Gruppen.

| Nr. | Grenze | Bedeutung |
| --- | --- | --- |
| G1 | Je drei formale Läufe pro Plattform mit einer VM | Keine Aussage über Zuverlässigkeit über Wochen oder über Klassensätze |
| G2 | Die drei Verfahren liefen auf unterschiedlicher Hardware | Die Zahlen beschreiben den Ablauf aus Sicht der Bedienperson und sind kein Leistungsvergleich der Plattformen. Ein Hardwareanteil der Zeitdifferenz lässt sich nicht abtrennen |
| G3 | Gemessen ist die Durchlaufzeit einer VM, nicht die Arbeitszeit | Während der Bereitstellung kann die Lehrperson anderes tun. Die aktive Bedienzeit wurde nicht unter vergleichbaren Bedingungen gemessen |
| G4 | Bedienhandlungen auf LernMAAS in der Basisserie nicht einzeln gezählt | Die elf Bedienhandlungen stammen aus einem separaten Lernlauf und sind mit den drei Befehlen des Agenten nur eingeschränkt vergleichbar |
| G5 | Funktionsprüfungen mit Gruppen von höchstens drei Lernumgebungen | Sie ersetzen keinen Lastversuch. Ein Lastversuch mit rund 24 Maschinen fehlt |
| G6 | Obergrenze von 30 Läufen je Zustandsdatei, keine nachgewiesene Kapazität | Die tragfähige Zahl gleichzeitiger Lernumgebungen pro Host ist nicht gemessen |
| G7 | Reset und Abbau von Gruppen laufen nacheinander | Der Abbau grosser Gruppen dauert entsprechend lange |
| G8 | Learner Lab mit höchstens neun laufenden Instanzen | Klassensätze auf AWS wurden nicht geprüft |
| G9 | Modellversion 1.0 ohne Dienste und Modul-Repositories | Vollständige Unterrichtsmodule sind nicht abgebildet |
| G10 | Ein Knoten, lokaler Speicher, NodePort | Mehrknotenbetrieb, verteilter Speicher und Gastnetz sind nicht erprobt |
| G11 | MCP-Messung mit einer lesenden Statusabfrage auf KubeVirt, bei der meine Umsetzung für jeden Aufruf einen Adapterprozess startet | Die gemessene Mehrzeit gehört zu meiner Umsetzung und nicht zum Protokoll. Für AWS und für schreibende Werkzeuge liegt kein Messwert vor. Der Agent lief nie mit direkten Aufrufen, die Punkte für den direkten Weg stützen sich auf Code und Tests |
| G12 | Offener Befund `resource_conflict` | In einem Gruppenlauf ausserhalb der Serien meldete ein Abbau einmal `resource_conflict`. Die Wiederholung von delete baute vollständig ab, die Ursache ist offen |
| G13 | Arbeitsstunden nicht erfasst | Entwicklungs- und Gesamtaufwand sind rückblickend geschätzt. Der Aufwand für Übernahme und Betrieb ist eine Vorausschätzung auf Basis von Annahmen |

## 6 Übertragbarkeit und Wirtschaftlichkeit

Was liesse sich von den Ergebnissen in einen Betrieb übernehmen, was würde das kosten, und wer wäre dafür zuständig?

### 6.1 Übertragbarkeit in den Produktivbetrieb

Die Übertragbarkeit beurteile ich aus meiner fachlichen Sicht. Ich unterscheide dabei, was der Proof of Concept nachgewiesen hat und was ich für eine künftige Umgebung erwarte. Über eine Verwendung entscheidet die TBZ.

#### Einteilung der Bestandteile

Ich teile die Bestandteile in vier Stufen ein. Direkt übernehmbar ist ein Bestandteil, der ohne Änderung am Code weiterverwendet werden kann, wenn die genannte Voraussetzung erfüllt ist. Mit Anpassungen übernehmbar ist er, wenn der Aufbau bleibt, Code oder Konfiguration aber an die Zielumgebung angepasst werden müssen. Teilweise übernehmbar heisst, dass nur ein Teil brauchbar ist und der Rest neu zu erarbeiten wäre. Vor einem weiteren Einsatz zu validieren sind Einsatzarten, die der Proof of Concept nicht geprüft hat. Die Spalte Nachgewiesen nennt den Stand des Proof of Concept, die beiden letzten Spalten enthalten meine Einschätzung.

| Bestandteil oder Einsatzart | Nachgewiesen | Einteilung | Begründung und Voraussetzung |
| --- | --- | --- | --- |
| JSON-Schema und Modellprüfung | Gültige Definitionen angenommen, ungültige vor jedem Plattformaufruf abgewiesen, durch automatisierte Tests abgesichert | Direkt übernehmbar | Die Prüfung hängt an keiner Plattform. Eine erweiterte Modellversion braucht ein neues Schema, der Prüfweg bleibt gleich. |
| Python-Agent | create, status, reset und delete mit festen Zustandsübergängen und Wiederaufnahme, sechs formale Läufe ohne Eingriff | Direkt übernehmbar | Für KubeVirt und AWS ist keine Änderung nötig. Eine weitere Plattform verlangt Änderungen am Agenten, weil die Plattformnamen dort fest eingetragen sind. |
| Zustandsverwaltung mit SQLite | Transaktionen, Sperre je Lauf und Fortsetzung unterbrochener Aufträge in den Funktionsprüfungen | Direkt übernehmbar | Gilt für den Betrieb auf einem Host. Für mehrere Hosts wäre ein anderer Zustandsspeicher nötig. |
| Lesender MCP-Statusserver | Statusabfrage mit Claude Code an einem KubeVirt-Lauf, Zustandsdatei nur lesend geöffnet | Direkt übernehmbar | Über ihn kann ein fremder Client wie eine Bedienoberfläche den Zustand abfragen, ohne etwas zu verändern. |
| Automatisierte Tests | 64 Tests mit nachgestellter Plattform, in der CI bei Änderungen am Code ausgeführt | Direkt übernehmbar | Sie brauchen weder Cluster noch Cloud-Konto und sichern spätere Änderungen am Agentenkern ab. |
| Referenz-Lernumgebung | Auf beiden Plattformen je dreimal erstellt, geprüft, zurückgesetzt und vollständig abgebaut | Direkt übernehmbar | Sie eignet sich als erste Prüfung einer neuen Plattform, bevor ein Modulprofil eingesetzt wird. |
| MCP zwischen Agent und Adaptern | In allen formalen Läufen verwendet, in der Bewertung knapp hinter dem direkten Aufruf | Mit Anpassungen übernehmbar | Die Anbindung funktioniert. Für die Weiterentwicklung auf einem Host empfehle ich den direkten Aufruf, die Begründung folgt nach der Tabelle. |
| KubeVirt-Adapter | Drei formale Läufe mit Speicherabschluss auf `dl380-01` | Mit Anpassungen übernehmbar | Namespace, Speicherklasse `microk8s-hostpath` und Abbildquelle sind im Code fest eingetragen, und der Speicherabschluss verlangt die Ausführung auf dem Clusterknoten. Ein verteilter Speicher verlangt einen neuen Speicherabschluss. |
| AWS-Adapter | Drei formale Läufe im Learner Lab mit Kontoprüfung, Security Group für eine Adresse und Abbaukontrolle | Mit Anpassungen übernehmbar | Region `us-east-1`, Abbild und Instanztyp `t3.small` sind im Code fest eingetragen, grössere Profile werden abgewiesen. Konto, Profil, VPC und Subnetz stehen in einer lokalen Konfiguration und lassen sich je Lehrperson setzen. |
| Messwerkzeuge | Alle formalen Läufe damit ausgeführt und belegt | Mit Anpassungen übernehmbar | Sie messen einen Lauf mit einer Lernumgebung. Für Lastschritte mit Gruppen wären sie zu erweitern. |
| Runbook | Befehle entsprechen dem abgegebenen Code | Mit Anpassungen übernehmbar | Die Befehle bleiben, Host, Zugang, Adressen, Konfigurationsdateien und AWS-Konto ändern sich mit der Zielumgebung. |
| Schulungsunterlagen | Schulung mit einer Lehrperson durchgeführt und ausgewertet | Mit Anpassungen übernehmbar | Ablauf und Kontrollfragen bleiben, Zugang und Beispiele beziehen sich auf den Agentenhost `dl380-01`. |
| Schulungsseite mit Befehlsbaukasten | In der Schulung eingesetzt und nach dem Feedback ergänzt | Mit Anpassungen übernehmbar | Sie setzt Befehle zusammen, bedient den Agenten aber nicht. Ihr Betriebsort ist offen. |
| YAML-Modell | Dieselbe Definition auf beiden Plattformen ohne Änderung verwendet | Teilweise übernehmbar | Der Aufbau ist plattformneutral und versioniert. Modellversion 1.0 beschreibt aber nur Grösse, Abbild, Zugang und den HTTP-Testdienst, keine Dienste wie Docker, Kubernetes, NFS oder Samba und keine Modul-Repositories. |
| Modulprofile m239, m254 und m426 | Mit der Modellprüfung geprüft, auf KubeVirt erstellt und entfernt, auf AWS nicht gelaufen | Teilweise übernehmbar | Sie übernehmen nur die Grösse der Maschine aus den LernMAAS-Profilen. m426 übersteigt den Instanztyp auf AWS und wird dort abgewiesen. |
| Gruppen und Klassensätze | Gruppen mit höchstens drei Lernumgebungen, Reset und Abbau nacheinander | Vor einem weiteren Einsatz zu validieren | Ein Lastversuch mit rund 24 Maschinen fehlt. Das Learner Lab erlaubt höchstens neun laufende Instanzen und reicht für eine Klasse nicht. |
| Bedienung durch mehrere Lehrpersonen | Nicht geprüft | Vor einem weiteren Einsatz zu validieren | Getrennte Konfigurationen mit eigener Zustandsdatei sind möglich. Auf KubeVirt teilen sich aber alle denselben Namespace und dieselbe Quota, und gleiche Laufkennungen zweier Personen führen zu `resource_conflict`. |
| Zugriff der Lernenden aus dem Unterrichtsnetz | Nicht geprüft | Vor einem weiteren Einsatz zu validieren | Der Testdienst war nur aus dem Verwaltungsnetz und auf AWS nur von der Adresse des Agentenhosts erreichbar. Der Weg hängt vom Zielnetz ab. |

Der Kern der Lösung mit Schema, Agent, Zustandsführung und Tests lässt sich nach meiner Einschätzung unverändert weiterverwenden. Anzupassen sind vor allem die Teile, die an `dl380-01` und das Learner Lab gebunden sind, also die beiden Adapter, das Runbook und die Schulungsunterlagen. Das Modell trägt nur so weit, wie Modellversion 1.0 reicht, und für den Unterricht mit ganzen Klassen fehlen die Nachweise noch.

Bei MCP folge ich meiner eigenen Bewertung. Der direkte Aufruf hat besser abgeschnitten, und für die Verbindung zwischen Agent und Adaptern auf einem Host sehe ich keinen Grund, MCP als Vorteil weiterzuführen. Die Aufteilung in Adapter mit gemeinsamem Vertrag hängt nicht an MCP und bleibt in jedem Fall erhalten. Für eine erste Nutzung würde ich den geprüften Stand trotzdem unverändert lassen, damit derselbe Code läuft, der die formalen Serien bestanden hat. Einen Nutzen hat MCP beim lesenden Statusserver, über den eine Bedienoberfläche oder ein Sprachmodell den Zustand abfragen könnte.

#### Zielumgebung

Der Proof of Concept lief auf `dl380-01` mit MicroK8s, KubeVirt und CDI auf einem einzelnen Knoten. Unabhängig von dieser Arbeit plant die TBZ den Ersatz der heutigen MAAS-Hardware. Beschaffung, Netzwerkkomponenten und Aufbau dieser Plattform gehören nicht zu dieser Arbeit, und meine Einschätzung setzt voraus, dass dort eine geeignete Plattform mit Kubernetes und KubeVirt betrieben wird. Je nach Ausstattung wären dann in erster Linie die Speicherklasse, die Netzwerkanbindung der Gäste und ein Betrieb mit mehreren Knoten neu zu prüfen, der im Proof of Concept bewusst ausgeschlossen war.

#### Netzwerk und Zugriff

Die Versuche liefen im eigenen VLAN der TBZ-Cloud im HF-Labor. Der Fernzugriff erfolgt über WireGuard und SSH mit Schlüssel, der Testdienst ist über NodePort aus dem Verwaltungsnetz erreichbar. Auf AWS öffnet der Adapter HTTP und SSH nur für die öffentliche Adresse des Agentenhosts. Das reicht für den automatisierten Nachweis, aber nicht für eine Klasse, die von ihren Laptops im Unterrichtsnetz auf die Lernumgebungen zugreift. Das Netz des HF-Labors soll zudem im Vorhaben zum Ersatz der TBZ-Cloud neu gestaltet werden.

Vor einem Einsatz im Unterricht sind offen:

- Der Weg vom Unterrichtsnetz zu den Lernumgebungen auf beiden Plattformen. Der produktionsnahe Weg über Multus mit einer Adresse im Labornetz wurde im Proof of Concept bewusst nicht umgesetzt, weil er Eingriffe in die Netzwerkkonfiguration des Systems verlangt, das den Fernzugriff trägt. Auf AWS lässt der Adapter heute nur eine einzelne Quelladresse zu.
- Der Umzug in das neu gestaltete Netz mit angepassten Adressen und erneuter Prüfung von MicroK8s und Fernzugriff.
- Die Abgrenzung zwischen Netzwerkbetrieb durch den Informatikdienst und Plattformbetrieb, einschliesslich der Eskalation bei Störungen.

#### Speicher

Die Speicherklasse `microk8s-hostpath` bindet die Daten einer VM an einen Knoten. Deshalb prüft der Adapter beim Abbau PV, PVC, Reclaim Policy und das lokale Datenverzeichnis und muss dafür auf dem Clusterknoten selbst laufen. Auf einer Plattform mit mehreren Knoten wäre entweder ein verteilter Speicher oder eine feste Zuordnung jeder Lernumgebung zu einem Knoten nötig. Beides verändert den Speicherabschluss und müsste neu geprüft werden. Sicherung und Wiederherstellung der Zustandsdatei, der Konfiguration und allfälliger VM-Daten sind im Proof of Concept nicht vorgesehen, weil eine Lernumgebung jederzeit aus ihrer Definition neu erstellt werden kann.

#### Sicherheit und Berechtigungen

Der Proof of Concept enthält bereits Vorkehrungen, die sich in einen Betrieb übernehmen lassen. Beide Adapter richten die VM mit gesperrter Passwortanmeldung und öffentlichem SSH-Schlüssel ein. Der AWS-Adapter verlangt IMDSv2, öffnet HTTP und SSH nur für die Quelladresse des Agentenhosts als `/32` und prüft über STS, dass er im erwarteten Konto arbeitet. Der KubeVirt-Adapter ruft `kubectl` als Argumentliste ohne Shell-Auswertung auf und hält keine Clusterzugangsdaten in der Konfiguration. Modell und Konfiguration gehen durch einen strikten YAML-Lader, der MCP-Statusserver öffnet die Zustandsdatei nur lesend, und Zugangsdaten, private Schlüssel und lokale Konfigurationen liegen nicht im Repository.

Offen für einen Betrieb sind:

- Vergabe, Freigabe und Entzug von Zugängen und Schlüsseln für Bedienpersonen und Lernende. Im Proof of Concept gibt es ein Schlüsselpaar und eine berechtigte lokale Benutzerumgebung.
- Rollen und Rechte auf dem Cluster. Der Agent arbeitet mit den Rechten der lokalen Benutzerumgebung. Eine eigene Rolle mit minimalen Rechten für den Namespace `diplomarbeit-agent` gibt es nicht.
- Unterschiedliche AWS-Konten je Lehrperson. Konto, Profil, VPC und Subnetz stehen in der lokalen Konfiguration ausserhalb des Repositorys, und der Adapter prüft vor jeder schreibenden Operation das erwartete Konto. Damit kann jede Lehrperson mit ihrem eigenen Konto arbeiten, ohne Zugangsdaten zu teilen. Erprobt ist das nur mit einem Konto, und offen ist, welche Kontoart die TBZ zulässt.
- Zugangsdaten und Quoten. Die temporären Zugangsdaten des Learner Labs laufen nach rund vier Stunden ab und müssen nach jedem Start einer Lab-Sitzung erneuert werden. Ein reguläres Konto hätte dauerhafte, rotierbare Zugangsdaten und bräuchte Budget und Warnschwellen wie im Proof of Concept.
- Schutz der Zustandsdatei. Sie ist für den lokalen Betrieb vorgesehen und nicht für mehrere gleichzeitig schreibende Hosts.
- Netzwerktrennung der Lernumgebungen untereinander, sobald Klassen gleichzeitig arbeiten.

#### Betriebsprozesse

Monitoring, Updates von MicroK8s, KubeVirt und den Python-Abhängigkeiten, Support, Störungsbearbeitung und Kostenkontrolle haben im Proof of Concept keine Lösung. Die Statusabfrage des Agenten und der lesende MCP-Server zeigen den Zustand einzelner Läufe, ein Monitoring der Plattform sind sie nicht. Die Wartung der Plattform gehört zu ihrem Betrieb, die Aufgaben rund um den Agenten ordnet der Vorschlag zu den Zuständigkeiten zu. Für die Pflege des Codes führt die Pipeline heute die Tests und die Prüfung der Dokumentation aus, eine statische Codeprüfung fehlt.

#### Folgerung

Der Proof of Concept zeigt, dass eine Lernumgebung aus einer Definition auf zwei Plattformen erstellt, zurückgesetzt und vollständig abgebaut werden kann. Klassensätze, der Zugriff der Lernenden und ein Betrieb über mehrere Wochen lassen sich nicht am Schreibtisch nachweisen, sondern nur in einem begrenzten Versuch auf der Zielplattform. Daraus leite ich die Empfehlung im Ausblick ab.

### 6.2 Wirtschaftliche Betrachtung

Für die TBZ zählt, wie viel Arbeit nach der Diplomarbeit noch anfällt und was ihr gegenübersteht. Die Rechnung ist eine Grobschätzung mit Zahlen unterschiedlicher Herkunft. Rückblickend geschätzt sind der Entwicklungsaufwand und der Gesamtaufwand der Diplomarbeit, weil ich keine Stunden erfasst habe. Vorausgeschätzt ist der einmalige Aufwand für eine Übernahme. Der laufende Aufwand beruht auf Annahmen zu einem künftigen Betrieb. Gemessen sind die Zeiten der Messserien, tatsächlich angefallen sind die Cloud-Kosten im AWS-Konto. Ich rechne mit CHF 150 und CHF 180 pro Stunde. Diese kalkulatorischen Ansätze sind weder mein Lohn noch ein Verrechnungssatz der TBZ.

| Bereich | Stunden | CHF bei 150 je Stunde | CHF bei 180 je Stunde | Einordnung |
| --- | ---: | ---: | ---: | --- |
| Geleistete Entwicklung | rund 80 | 12 000 | 14 400 | Rückblickend geschätzt, bereits erbracht |
| Einmaliger Aufwand zur Übernahme und Nutzung | 68 bis 120 | 10 200 bis 18 000 | 12 240 bis 21 600 | Vorausschätzung, vor dem ersten Einsatz |
| Laufender Aufwand je Semester | 17 bis 33 | 2 550 bis 4 950 | 3 060 bis 5 940 | Annahmen zu einem künftigen Betrieb, ohne AWS-Nutzung und Weiterentwicklung |

Beschaffung, Aufbau und Betrieb der Plattform sind nicht enthalten. Diese Kosten fallen mit der Modernisierung der TBZ-Cloud unabhängig von meiner Lösung an. Ich gehe davon aus, dass die TBZ eine Plattform mit Kubernetes und KubeVirt bereitstellt.

#### Bereits geleistete Arbeit

Agent, Adapter und MCP-Anbindung entstanden in den fünf Wochen zwischen dem ersten Commit des Agenten am 26.10. und der letzten Funktionsänderung am 29.11.2026, wie die Git-Historie zeigt. Für diese Wochen schätze ich rund 16 Stunden pro Woche, zusammen rund 80 Stunden. Für die übrigen neun Wochen schätze ich rund 11 Stunden pro Woche, zusammen rund 100 Stunden oder CHF 15 000 bis 18 000. Der Gesamtaufwand liegt damit bei rund 180 Stunden, kalkulatorisch CHF 27 000 bis 32 400.

Für die Entwicklung ist auch ein Aufwand von 60 bis 100 h denkbar, entsprechend CHF 9 000 bis 18 000. Die Beträge sind keine Ausgaben der TBZ, denn ich habe ausserhalb der bezahlten TBZ-Arbeitszeit gearbeitet. Für eine Weiterverwendung zählt der Wert der Entwicklung. Analyse, Vergleichsmessungen, Dokumentation und Reviews fallen nicht erneut an.

#### Einmaliger Aufwand zur Übernahme und Nutzung

Der Proof of Concept ist auf eine Referenzumgebung, einen einzelnen Host und das Learner Lab zugeschnitten. Vor einem ersten Einsatz mit einer Lehrperson und einem Modul wären deshalb sieben Arbeiten nötig.

| Position | Stunden | CHF bei 150 je Stunde | CHF bei 180 je Stunde | Was zu tun ist und warum |
| --- | ---: | ---: | ---: | --- |
| Lernprofile und Dienste | 8 bis 16 | 1 200 bis 2 400 | 1 440 bis 2 880 | Dienste des ersten Moduls in Schema, Erstkonfiguration und Bereitschaftsprüfung aufnehmen. Modellversion 1.0 kennt nur Kerne, Arbeitsspeicher und Datenträger |
| Lasttests und Fehlerbehebung | 12 bis 20 | 1 800 bis 3 000 | 2 160 bis 3 600 | Zahl schrittweise bis rund 24 Maschinen erhöhen, Durchlaufzeit und Auslastung messen, Obergrenze neu setzen. Geprüft sind Gruppen mit höchstens drei Lernumgebungen |
| Logging und Monitoring | 8 bis 16 | 1 200 bis 2 400 | 1 440 bis 2 880 | Logdatei des Agenten und Diagnoseausgabe der Adapter ergänzen. Ohne sie lassen sich Supportfälle wie der einmalige `resource_conflict` nicht eingrenzen |
| AWS-Konto und Berechtigungen | 4 bis 8 | 600 bis 1 200 | 720 bis 1 440 | Kontoart, minimale Rechte, Budgetwarnungen und lokale Konfiguration festlegen. Das Learner Lab erlaubt höchstens neun laufende Instanzen, seine Zugangsdaten laufen nach rund vier Stunden ab |
| Integration in die bestehende Zielplattform | 16 bis 24 | 2 400 bis 3 600 | 2 880 bis 4 320 | Speicherklasse und Speicherabschluss, Namespace und Kontingent, Rechte des Agenten und Erreichbarkeit anpassen, danach die Referenzumgebung erneut prüfen |
| Schulung, Dokumentation und Übergabe | 12 bis 20 | 1 800 bis 3 000 | 2 160 bis 3 600 | Runbook und Schulungsunterlagen an die Zielplattform anpassen, die erste Lehrperson schulen, die Lösung übergeben |
| Projektkoordination | 8 bis 16 | 1 200 bis 2 400 | 1 440 bis 2 880 | Abstimmung zwischen HF-Leitung, Informatikdienst und Lehrperson, Termine, Freigaben und Auswertung des ersten Einsatzes |
| Summe | 68 bis 120 | 10 200 bis 18 000 | 12 240 bis 21 600 |  |

Braucht die Zielplattform einen verteilten Speicher oder der Agent nach den Lasttests mehrere Hosts, ist der Aufwand neu zu schätzen.

#### Laufender Aufwand je Semester

Erfahrungswerte gibt es weder an der TBZ noch aus dem Proof of Concept. Das Szenario geht vom heutigen Umfang von LernMAAS aus: rund 9 Klassenumgebungen je Semester, drei Module mit je einer Lehrperson und eigener AWS-Konfiguration, eine neue Lehrperson und eine Wartungsrunde je Semester.

| Position | Stunden je Semester | CHF bei 150 je Stunde | CHF bei 180 je Stunde | Annahme und Begründung |
| --- | ---: | ---: | ---: | --- |
| Technischer Support | 4,5 bis 9 | 675 bis 1 350 | 810 bis 1 620 | 0,5 bis 1 h je Klassenumgebung. In den Funktionsprüfungen trat ein `resource_conflict` auf, und die Schulung zeigte Schwachstellen in der Bedienung |
| Didaktischer Support | 2 bis 3 | 300 bis 450 | 360 bis 540 | 2 bis 3 h je neue Lehrperson. Die Schulung dauerte 45 Minuten, dazu kommen Vorbereitung, Zugang und Begleitung beim ersten Einsatz |
| Wartung und Pflege der Lösung | 4 bis 8 | 600 bis 1 200 | 720 bis 1 440 | 4 bis 8 h je Wartungsrunde. Python-Abhängigkeiten, MCP-SDK und Boto3 aktualisieren und mit den 64 Tests und je einem Referenzlauf prüfen |
| Anpassung von Modulprofilen | 3 bis 6 | 450 bis 900 | 540 bis 1 080 | 1 bis 2 h je Modul. Definitionen vor jedem Semester an geänderte Modulinhalte anpassen und prüfen |
| Dokumentation und Schulungsunterlagen | 2 bis 4 | 300 bis 600 | 360 bis 720 | 2 bis 4 h je Semester. Nach einer Wartungsrunde oder einer Änderung an den Profilen nachführen |
| Verwaltung der AWS-Konfigurationen | 1,5 bis 3 | 225 bis 450 | 270 bis 540 | 0,5 bis 1 h je Lehrperson. Rechte, Budgetwarnungen und Zugangsdaten je Lehrperson einrichten und prüfen |
| Summe | 17 bis 33 | 2 550 bis 4 950 | 3 060 bis 5 940 |  |

Support, Pflege der Profile und Dokumentation fallen mit jeder Bereitstellungslösung an, auch heute mit LernMAAS. Spezifisch für meine Lösung sind die Wartung des Codes und die Verwaltung der AWS-Konfigurationen. Die Weiterentwicklung ist nicht beziffert.

#### AWS-Nutzung

Im Learner Lab fielen für das gesamte Projekt rund USD 1 an. Für eine weitere Nutzung rechne ich mit Listenpreisen: Die Referenz-VM kostet nach der Preisabschätzung rund USD 0,027 je Stunde, Profile mit 4 und 8 GiB Arbeitsspeicher rund USD 0,048 und USD 0,090.

| Szenario auf AWS | Rechenansatz | USD je Unterrichtstag | USD je Semester bei rund 9 Klassenumgebungen mit je einem Unterrichtstag |
| --- | --- | ---: | ---: |
| Referenzprofil, 2 GiB | 24 Maschinen, 4 h, USD 0,027 je Stunde | rund 2,60 | rund 23 |
| Profil mit 4 GiB | 24 Maschinen, 4 h, rund USD 0,048 je Stunde | rund 4,60 | rund 41 |
| Profil mit 8 GiB | 24 Maschinen, 4 h, rund USD 0,090 je Stunde | rund 8,60 | rund 78 |
| Vergessener Abbau, Referenzprofil | 24 Maschinen laufen eine Woche durch | rund 110 je Woche | |

Der grösste Kostentreiber ist ein unterlassener Abbau: Eine Klasse, die nach dem Unterricht eine Woche weiterläuft, kostet mehr als ein ganzes Semester mit diszipliniertem Abbau. `delete` schliesst den Abbau deshalb mit einer Nachkontrolle ab.

#### Nutzen

Gemessen ist eine kürzere Durchlaufzeit: 409 s je Maschine zwischen LernMAAS mit einem Median von 515,461 s ohne den Abschnitt von `Ready` bis `Deploying` und dem Agenten auf KubeVirt mit 106,058 s. Das ist die Durchlaufzeit einer einzelnen VM und keine Arbeitszeit, denn während der Bereitstellung kann die Lehrperson anderes tun. Die Differenz stammt zudem vor allem aus der Plattform und nicht aus dem Agenten. In eingesparte Arbeitszeit oder Franken rechne ich sie deshalb nicht um.

Nachgewiesen sind Eigenschaften, die Aufwand und Fehler vermeiden können: je ein Befehl für Aufbau, Reset und Abbau, die Prüfung der Definition vor dem Aufbau, die Bereitschaftsprüfung am Dienst und die Nachkontrolle nach dem Abbau. Diese Wirkungen sind ein Potenzial und kein bezifferter Nutzen.

Dem einmaligen Aufwand steht bisher kein bezifferter Nutzen gegenüber. Damit er sich innerhalb von sechs Semestern deckt, müssten je Semester rund 11 bis 20 h Arbeitszeit eingespart werden. Bei rund 200 Maschinen je Semester, dem Mittel aus der [Auswertung der MAAS-Ereignistabellen](nachweise/maas-deployments-20261211.md), sind das rund 3,4 bis 6 Minuten je Maschine. Die sechs Semester sind meine Annahme für die Nutzungsdauer einer Bereitstellungslösung im Labor. Ob diese Schwelle erreicht wird, zeigen die vorliegenden Daten nicht, das würde erst der empfohlene Pilotversuch zeigen.

Die Beteiligten gewichten den Nutzen unterschiedlich. Für die Lehrpersonen zählt, dass die Umgebung zu Beginn der Lektion bereit ist. Den Informatikdienst betreffen Pflege, Support und die Frage, wer den Agenten nach der Arbeit betreibt. Die HF-Leitung erwartet, dass der Agent auf der künftigen Plattform ohne zusätzliche Investition läuft und die Bereitstellung über die Lebensdauer der Plattform unabhängig von einzelnen Personen nachvollziehbar bleibt. Der einmalige Aufwand zur Übernahme ist eine solche Investition in Arbeitszeit und gehört deshalb in den Entscheid.

#### Ressourcen, Skalierbarkeit und Nachhaltigkeit

Der Proof of Concept lief auf dem vorhandenen Server `dl380-01` aus dem Jahr 2015, der Schule sind keine zusätzlichen direkten Ausgaben für Hardwarebeschaffung oder Cloud-Nutzung entstanden. Eine Klassenumgebung umfasst im Mittel 24 Maschinen und belegt mit den Modulprofilen zwischen 24 und 96 Kernen und zwischen 48 und 180 GiB Arbeitsspeicher. Wie viele Klassen eine Plattform gleichzeitig trägt, ist ohne Lastversuch nicht belegt. LernMAAS verteilt die Maschinen einer Klasse auf fünf Racks, der Proof of Concept bündelt sie auf einem Server. Ob das Strom spart, wurde nicht gemessen. Eine Aussage zur Nachhaltigkeit ist erst nach einer Messung mit einer ganzen Klasse möglich.

### 6.3 Schulrepository und Zuständigkeiten

Für eine Weiterverwendung braucht die Lösung einen festen Ort und klare Zuständigkeiten. Beides halte ich als eigenen Vorschlag fest, der für die TBZ nichts festlegt.

#### Zentrales Schulrepository

Den Vorschlag von Thanam Pangri, die Ergebnisse in einem zentralen Repository der Schule zu führen, halte ich für einen geeigneten Rahmen. Das Repository wäre nach der Diplomarbeit einzurichten. Ich schlage dafür folgende Regeln vor:

- Das Repository liegt unter Kontrolle der TBZ und übernimmt den Abgabestand dieser Arbeit, gekennzeichnet mit einem Tag.
- `main` enthält Agent, Adapter, Schema, Tests und Dokumentation in einem geprüften Stand. Änderungen am Agentenkern kommen nur über `main` und durchlaufen die automatisierten Tests.
- Je Modul gibt es einen Branch mit Definition und Unterlagen, der regelmässig den Stand von `main` übernimmt.
- Plattformangaben wie AWS-Konto, Profil, VPC und Subnetz bleiben in der lokalen Konfiguration der Lehrperson. Zugangsdaten und private Schlüssel gehören nicht in das Repository.
- Änderungen kommen über Pull Requests, die eine benannte Person freigibt.

Modulbranches laufen mit der Zeit auseinander, Korrekturen am Agenten erreichen dann nicht mehr alle Module. Mit einem oder zwei Branches, die nur Definitionen und Unterlagen enthalten, lässt sich das beherrschen. Unterscheiden sich die Module nur in ihren Definitionen, wäre ein Ordner je Modul in `main` einfacher als ein Branch.

#### Zuständigkeiten

Die Gesamtverantwortung sehe ich bei der HF-Leitung, weil sie über eine Einführung entscheiden und die Lösung in ihrem Bereich einsetzen würde. Die Ausführung sehe ich bei Personen der Weiterbildung, die die Ergebnisse weiterbearbeiten. Der Informatikdienst kommt dort dazu, wo Netz, Firewall oder Fernzugriff betroffen sind. Die Lehrpersonen bedienen den Agenten selbst, bauen ihre Lernumgebungen nach dem Einsatz ab und melden den Bedarf ihres Moduls. Meine Rolle endet mit der Übergabe von Code, Dokumentation, Runbook und Schulungsunterlagen.

Die [RASCI-Matrix](#zustandigkeiten-nach-rasci) im Anhang ordnet 18 Aufgaben von der Übergabe bis zur Pflege zu, jede mit genau einer Gesamtverantwortung. Die Spalte Bemerkung begründet die Zuordnung und hält fest, was die TBZ noch klären müsste. Nicht zugeordnet sind Beschaffung, Betrieb und Wartung der Plattform. Ob und in welchem Umfang Personen und Entlastungsstunden bereitstehen, entscheidet die TBZ.

## 7 Fazit und Ausblick

### 7.1 Fazit

Das Hauptziel war, die technische Machbarkeit einer plattformübergreifenden Bereitstellung von Lernumgebungen in einem begrenzten Proof of Concept zu prüfen und ihren Nutzen gegenüber dem heutigen Vorgehen zu bewerten. Beides liegt vor.

**Lässt sich eine reduzierte Lernumgebung mit derselben Definition auf KubeVirt und AWS bereitstellen?** Ja, für den gewählten Testfall. Dieselbe YAML-Datei beschreibt eine Ubuntu-VM mit HTTP-Testdienst, und der Agent hat sie auf beiden Plattformen erstellt, geprüft, aus der gespeicherten Definition neu aufgebaut und vollständig entfernt, in je drei Läufen hintereinander ohne Eingriff.

**Welchen Nutzen und welchen zusätzlichen Aufwand bringt MCP gegenüber direkten Aufrufen der Plattformadapter?** Für die Verbindung zwischen Agent und Adaptern auf einem Host bringt MCP keinen Vorteil, der den Mehraufwand ausgleicht. Der direkte Aufruf erreichte 2,4 Punkte, MCP 2,2. Gemessen habe ich eine lesende Statusabfrage auf KubeVirt, bei der meine Umsetzung für jeden Aufruf einen eigenen Adapterprozess startet: Sie dauerte über MCP im Median rund 1,3 Sekunden länger. Seinen Nutzen hat MCP beim Zugriff fremder Clients.

Gegenüber LernMAAS war die Referenzumgebung auf KubeVirt rund sieben und auf AWS rund acht Minuten früher erreichbar. Diese Differenz stammt vor allem aus der Plattform, den Anteil des Agenten habe ich nicht getrennt gemessen. Der Agent trägt den geringeren Bedienaufwand und die Sicherheit des Ablaufs bei: je ein Befehl für Aufbau, Reset und Abbau, die Bereitschaftsprüfung am Dienst und die Nachkontrolle nach dem Abbau. Ob sich die Lösung für die TBZ wirtschaftlich lohnt, bleibt offen. Dafür müsste die tatsächlich eingesparte Arbeitszeit im Unterrichtsbetrieb erhoben werden.

Das Ergebnis ist eine Entscheidungsgrundlage und keine Empfehlung zur Ablösung von LernMAAS. Der Proof of Concept belegt die Machbarkeit für eine Referenzumgebung mit einer VM pro Lauf, die Grenzen der Aussage stehen gesammelt im Kapitel Ergebnisse. Ob LernMAAS abgelöst werden soll, hängt an Erfahrungen mit Klassensätzen auf der Nachfolgeplattform und an organisatorischen Voraussetzungen wie den Zuständigkeiten.

### 7.2 Zielerreichung

| Teilziel | Stand | Nachweis |
| --- | --- | --- |
| Z1 Plattformneutrales Modell für Lernumgebungen | Erreicht | Modellversion 1.0 mit JSON-Schema, Referenzdefinition, ungültiger Variante und drei Profildefinitionen im Fachmodell |
| Z2 Zentraler Agent mit Zustandsführung | Erreicht | Zustandsübergänge und Wiederaufnahme im Kapitel Persistenter Zustand, Fehlerfälle in den Funktionsprüfungen |
| Z3 On-Prem-Backend mit Kubernetes und KubeVirt | Erreicht | Serie `kv-serie-20261205` mit drei gültigen Läufen in den formalen Serien |
| Z4 Bewertung der MCP-basierten Adapterarchitektur | Erreicht | Serie `aws-serie-20261206` mit drei gültigen Läufen und Bewertung der MCP-Anbindung nach fünf Kriterien. Das Ergebnis fällt zugunsten des direkten Aufrufs aus, verlangt war die Bewertung und nicht der Nachweis eines Vorteils |
| Z5 Messbarer Vergleich mit dem heutigen Vorgehen | Erreicht | Gegenüberstellung auf Basis der LernMAAS-Basisserie und der formalen Serien. Die Verfahren liefen auf unterschiedlicher Hardware |

Die sieben Erfolgskriterien prüft die [Abnahmematrix](#abnahmematrix-der-erfolgskriterien) im Anhang. Dort stehen auch die [Lieferobjekte](#lieferobjekte) und die [Abweichungen vom Auftragsblatt](#abweichungen-vom-auftragsblatt).

Die Cloud-Kosten blieben mit rund USD 1 innerhalb des Lab-Guthabens, der TBZ sind keine zusätzlichen direkten Ausgaben entstanden. Der Aufwand liegt nach rückblickender Schätzung bei rund 180 Stunden und damit etwas unter der geplanten Kapazität von 196 Stunden. Von den fünf Risiken des Auftragsblatts ist eines eingetreten: Im dritten Sprint überstieg der verbleibende Umfang die verfügbare Zeit.

### 7.3 Ausblick

Mit dem Proof of Concept ist die Diplomarbeit abgeschlossen. Eine produktive Einführung, eine Ablösung von LernMAAS und die Beschaffung von Infrastruktur waren nicht Teil davon. Ob und wie die TBZ die Ergebnisse weiterverwendet, entscheidet sie selbst, die folgenden Abschnitte halten meine Einschätzung dazu fest.

#### Nutzung der Ergebnisse durch die TBZ

Nach meiner Einschätzung kann die TBZ die Ergebnisse auf drei Arten nutzen. Den grössten Nutzen sehe ich im ersten Punkt, weil auf der künftigen Plattform ohnehin ein Bereitstellungsweg nötig ist.

1. **Bereitstellung auf der künftigen Plattform.** Nach den Anpassungen aus der Übertragbarkeit stellt der Agent die Lernumgebungen ausgewählter Module auf der künftigen Kubernetes-Plattform bereit, setzt sie zurück und baut sie mit Nachkontrolle ab.
2. **AWS als zusätzliche Plattform.** Mit derselben Definition lassen sich Lernumgebungen bei Bedarf auf AWS bereitstellen, etwa bei Engpässen oder im Fernunterricht. Voraussetzung ist ein reguläres Konto anstelle des Learner Labs.
3. **Referenz für eine neue Plattform.** Die Referenz-Lernumgebung und das Messwerkzeug eignen sich als erste Prüfung einer neuen Plattform, mit denselben Start- und Endkriterien wie in dieser Arbeit.

Vor einer Einführung empfehle ich, die Lösung nach der Diplomarbeit in einem begrenzten Pilotversuch mit einer Lehrperson und einem Modul zu erproben und die Last schrittweise bis zu einer Klasse von rund 24 Maschinen zu steigern. Voraussetzungen sind eine betriebene Zielplattform, geklärte Zuständigkeiten und ein zentrales Schulrepository, und die nötigen Arbeiten entsprechen dem einmaligen Aufwand zur Übernahme und Nutzung.

Ein solcher Versuch würde die Werte liefern, die der wirtschaftlichen Betrachtung heute fehlen, vor allem den aktiven Zeitaufwand je Klassenumgebung, den Supportaufwand, den Anteil der Bereitstellungen ohne Eingriff und die abgerechneten AWS-Kosten. Die Zielwerte dafür würde ich wie bei der MCP-Bewertung vor der Messung festlegen.

#### Weitere Entwicklung

Die Projektbeschreibung nennt als Ausblick weitere Lernumgebungen, eine zweite Public-Cloud-Plattform, einen Mehrknoten-Cluster, eine benutzerfreundliche Bedienoberfläche und die optionale sprachmodellgestützte Eingabe, dazu kommen zurückgestellte Punkte aus den Versuchen und der Schulung. Was davon vor einem ersten Einsatz nötig ist, etwa die Dienste des ersten Moduls, der Lastversuch in Klassengrösse und eine Diagnoseausgabe der Adapter, enthält bereits der einmalige Aufwand zur Übernahme. Die übrigen Punkte ordne ich nach Priorität.

**Bei einem weiteren Einsatz**

- Eine Modellversion 2.0 mit NFS, Samba, Docker, Kubernetes und den Modul-Repositories der LernMAAS-Profile, sobald weitere Module dazukommen.
- Ein Mehrknoten-Cluster mit einer anderen Speicherklasse, einer eigenen Rolle mit minimalen Rechten für den Namespace des Agenten und einer Netztrennung der Lernumgebungen untereinander.
- Ein paralleler Abbau von Gruppen, der heute nacheinander läuft, und grössere Instanztypen auf AWS für die Profile über 2 GiB Arbeitsspeicher.
- Ein einmal importiertes Abbild, das für jede neue Maschine geklont wird, statt des Downloads bei jedem create. Der Aufbau auf KubeVirt hängt dann nicht mehr vom Internetzugang ab.
- Die zurückgestellten Vorschläge aus dem Schulungsfeedback, also eine benannte Option für die Definition auf der Kommandozeile und der Betriebsort der Schulungsseite.
- Der direkte Aufruf der Adapter anstelle von MCP für die Verbindung auf einem Host, wie in der Einteilung der Bestandteile begründet.
- Ein Vergleich derselben Referenzumgebung mit einer Umsetzung in Terraform oder OpenTofu, der in dieser Arbeit fehlt und den ADR-005 als offen benennt.

**Langfristig**

- Eine zweite Public-Cloud-Plattform als weiterer Adapter mit demselben Werkzeugvertrag. Vorher wären die fest eingetragenen Plattformnamen im Agenten und das Statusformat je Plattform im Vertrag zu bereinigen.
- Eine Bedienoberfläche auf der Grundlage des Befehlsbaukastens der Schulungsseite. Zustand und Entscheide bleiben beim Agenten, die Oberfläche ruft ihn auf.
- Die sprachmodellgestützte Eingabe über den lesenden Statusserver. Ein Sprachmodell käme als MCP-Client dazu, der den Zustand abfragt und später Aufträge vorbereiten könnte, während der Agent regelbasiert entscheidet.

### 7.4 Reflexion

#### Was gelungen ist

Die technischen Kernziele sind erreicht: Dieselbe Definition läuft auf zwei sehr unterschiedlichen Plattformen, und alle sechs formalen Läufe bestanden ohne Eingriff. Am meisten gelernt habe ich bei der Zustandsführung. Der Aufruf einer Plattform ist der einfache Teil. Schwierig ist zu wissen, was bereits entstanden ist, einen abgebrochenen Auftrag fortzusetzen, ohne eine zweite Maschine zu erzeugen, und beim Abbau nachzuprüfen, dass nichts stehen geblieben ist.

Bewährt hat sich die Reihenfolge, den Lebenszyklus zuerst auf KubeVirt vollständig zu bauen und AWS danach über denselben Vertrag anzubinden. Zustandsführung, Wiederaufnahme und MCP-Client konnte ich für AWS unverändert übernehmen. Ganz ohne Anpassung ging es nicht: Der Lebenszyklus im Agenten musste AWS als Plattform zulassen, beim Abbau zusätzlich den Modell-Hash übergeben und vor einem Reset das Werkzeug `check_reset` aufrufen. Dazu kamen kleine Ergänzungen an der Ausgabe und später am parallelen Erstellen. Die Änderungen blieben auf wenige Zeilen begrenzt. Das zeigt mir, dass die Trennung zwischen Agent und Adaptern trägt.

Zwei Entscheide würde ich wieder so treffen. Als sich die erste LernMAAS-Serie wegen meiner uneinheitlichen Wartezeiten nicht als Vergleichsbasis eignete, habe ich sie wiederholt, statt die Werte zu erklären. Und die Kriterien und Gewichte der MCP-Bewertung standen vor der Messung fest. Deshalb konnte die Bewertung auch gegen die Architektur ausfallen, die ich selbst gewählt hatte. Der Scope-Freeze hat gehalten, obwohl das Schulungsfeedback und ein offener Befund Anlass zu Änderungen gegeben hätten. Die Schulung mit einer Lehrperson hat Schwachstellen in der Bedienung gezeigt, die ich danach in der Schulungsseite behoben habe.

#### Was ich anders machen würde

Der dritte Sprint war enger, als er hätte sein müssen. Das lag weniger am Gesamtaufwand als an meiner Planung. Daraus nehme ich vier Punkte mit.

- **Umfangsänderungen neu schätzen.** Als die Schulung nach dem zweiten Review verbindlich wurde, habe ich den Mehraufwand übernommen, ohne die Schätzung anzupassen und den Sprint neu zu planen. Künftig behandle ich eine solche Änderung wie eine neue Story und entscheide sofort, was dafür später kommt oder wegfällt.
- **Nachweise vor Erweiterungen.** Vor dem Scope-Freeze habe ich an Gruppen und parallelem Erstellen gearbeitet, während die formalen Serien noch offen waren. Ein Teil davon war Reviewnacharbeit, die Serien hätten trotzdem zuerst kommen müssen. Künftig beginne ich eine Erweiterung erst, wenn die Nachweise für alle Erfolgskriterien vorliegen.
- **Retrospektiven mit Folgen.** Aus den Retrospektiven habe ich Änderungen an meiner Arbeitsweise abgeleitet, etwa das gemeinsame Messprotokoll, aber keine an den Prioritäten. Künftig leite ich aus jeder Retrospektive mindestens eine Änderung am Backlog oder an den Terminen ab.
- **Zeit erfassen.** Ohne erfasste Stunden blieb der Mehraufwand der Schulung unsichtbar, und die wirtschaftliche Betrachtung stützt sich beim geleisteten Aufwand auf Schätzungen. In einem nächsten Projekt erfasse ich die Zeit je Woche und Story.

In der Zusammenarbeit habe ich die Experten im ersten Sprint zu wenig informiert. Die wöchentlichen 1:1-Sitzungen haben das danach aufgefangen. Technisch würde ich die Fehlertexte der Plattformen von Anfang an ausgeben, denn ohne sie liess sich der einmalige `resource_conflict` nicht eingrenzen.

#### Was ich mitnehme

Als Cloud Engineer nehme ich mit, dass sich eine Automatisierung an ihren Fehlerfällen beweist und nicht am Normalablauf. Als Projektleiter nehme ich mit, eine Zahl erst zu nennen, wenn klar ist, was sie misst, und die Prioritäten an den Erfolgskriterien auszurichten statt an der nächsten Funktion.

Für Code, Tests, Auswertungen und Texte habe ich KI-Werkzeuge eingesetzt, wie im Kapitel Hilfsmittel deklariert. Sie liefern Entwürfe schnell. Die Verantwortung für jeden Entscheid und jede übernommene Zeile bleibt aber bei mir, und die Prüfung gegen Anforderungen und Tests lässt sich nicht abkürzen.

Zuletzt habe ich gesehen, dass in einem Betrieb wie der TBZ die technische Machbarkeit die kleinere Hürde ist. Der Agent läuft. Ob er im Unterricht eingesetzt wird, hängt von den offenen Entscheiden zu Zuständigkeiten, Netz und Speicher ab. Wer eine Lösung entwickelt und untersucht hat, kennt ihre Grenzen am besten und muss sie selbst benennen.

## Anhang

Der Anhang enthält die Unterlagen, auf die sich die Kapitel stützen: Architekturentscheide im Volltext, Abnahme gegen das Auftragsblatt, Projektverlauf, Backlog, Sprintberichte, Risikotabelle, RASCI-Matrix, Bildnachweise, Vorversuche und die Vorlage der Messprotokolle.

### Architekturentscheide (ADRs)

Wichtige technische Entscheide halte ich als Architectural Decision Records (ADRs) fest. Jeder ADR beschreibt den Kontext, die betrachteten Alternativen, den Entscheid und seine Konsequenzen.

#### ADR-001: dl380-01 als Zielplattform statt Zweiknoten-Cluster

**Kontext und Problemstellung**

Auf dl380-01 und kvcontrol sind MicroK8s, KubeVirt und CDI vorhanden. Der vollständige Referenzlauf ist auf dl380-01 nachgewiesen; kvcontrol benötigt vor einem Einsatz einen eigenen Referenzlauf. Zu entscheiden war, auf welchem System die Umsetzung läuft und ob beide Systeme zu einem Cluster zusammengeschlossen werden.

**Entscheidungstreiber**

- Die Plattform ist auf dl380-01 bereits betriebsbereit und geprüft
- Die sechs PoC-Läufe erfolgen nacheinander mit vollständigem Abbau, der Speicherbedarf summiert sich nicht
- Der Fernzugriff über WireGuard darf durch Eingriffe in die Netzwerkkonfiguration nicht gefährdet werden
- Ein Mehrknoten-Cluster ist in der bewilligten Projektbeschreibung dem Ausblick zugeordnet

**Betrachtete Optionen**

1. Umsetzung auf dl380-01, kvcontrol als Ausweichumgebung
2. Zusammenschluss von dl380-01 und kvcontrol zu einem Cluster mit zwei Knoten
3. Umsetzung auf kvcontrol

**Entscheid**

Die Umsetzung erfolgt auf `dl380-01`, `kvcontrol` dient als Ausweichumgebung.

**Begründung**

Auf dl380-01 steht die benötigte Plattform bereit, und der erste VM-Versuch wurde dort durchgeführt. Die vorhandenen Reserven sind ausreichend. Für den Nachweis ist kein Mehrmaschinenbetrieb erforderlich. Der Zusammenschluss beider Systeme würde Eingriffe in die Netzwerkkonfiguration erfordern, die den Fernzugriff gefährden, und gehört laut Projektbeschreibung nicht zum Umfang. kvcontrol allein hätte zuerst einen eigenen Referenzlauf gebraucht.

**Konsequenzen**

*Positiv*

- Kein Umbau der Plattform vor der Umsetzung, die Zeit geht in Agent und Adapter
- Ein geprüfter Referenzlauf liegt für das Zielsystem bereits vor

*Negativ*

- Der Ersatzhost senkt das Ausfallrisiko erst nach einem eigenen Referenzlauf
- Aussagen zu Platzierung und Ausfallsicherheit über mehrere Knoten bleiben offen

*Neutral*

- Die übrigen Terra-Rechner bleiben adressiert und für einen späteren Mehrknotenversuch verfügbar

Zurück zu [Architekturentscheide im Überblick](#36-architekturentscheide-im-uberblick)

#### ADR-002: NodePort für die Erreichbarkeit des Testdienstes

**Kontext und Problemstellung**

Der Readiness-Check muss den Testdienst in der virtuellen Maschine automatisiert erreichen. Auf dem Cluster sind weder ein Ingress-Controller noch ein Load-Balancer vorhanden. Zu entscheiden war, auf welchem Weg der Agent HTTP und SSH der Maschine erreicht.

**Entscheidungstreiber**

- Der Check läuft automatisiert und ohne offen gehaltenen Hilfsprozess
- Keine Änderung an der Plattform, die den Fernzugriff trägt
- Erreichbarkeit aus dem Verwaltungsnetz genügt für den Nachweis
- Der Adapter soll den Weg mit wenigen Zeilen selbst anlegen und wieder entfernen können

**Betrachtete Optionen**

1. Service vom Typ NodePort
2. Weiterleitung über `virtctl port-forward`
3. [Multus](https://github.com/k8snetworkplumbingwg/multus-cni) mit Netzwerkbrücke, die Maschine erhält eine Adresse im Labornetz

**Entscheid**

HTTP-Testdienst und SSH werden über einen Service vom Typ NodePort erreichbar gemacht.

**Begründung**

[NodePort](https://kubernetes.io/docs/concepts/services-networking/service/) ist ein Standardmittel von Kubernetes, braucht keine Änderung an der Plattform, ist aus dem Verwaltungsnetz direkt erreichbar und vom Adapter mit wenigen Zeilen erzeugbar. `virtctl port-forward` eignet sich für manuelle Arbeit, für einen automatisierten Check müsste der Agent aber einen Prozess offen halten. Multus mit Netzwerkbrücke liegt am nächsten an einer produktiven Lernumgebung, erfordert aber Eingriffe in die Netzwerkkonfiguration des Systems, das den Fernzugriff trägt. Dieser Weg ist für den Proof of Concept verworfen und wird bei der Übertragbarkeit unter Netzwerk und Zugriff als produktionsnaher Weg behandelt.

**Konsequenzen**

*Positiv*

- HTTP und SSH sind ohne zusätzliche Netzwerktechnik erreichbar
- Der NodePort-Service gehört zum Inventar des Laufs und wird mit ihm abgebaut

*Negativ*

- Die Maschine hat keine Adresse im Labornetz, eine produktive Netzwerkanbindung bleibt ausserhalb des PoC
- Pro Lauf werden zwei Ports aus dem NodePort-Bereich belegt, je einer für SSH und HTTP

*Neutral*

- Auf AWS übernimmt die Security Group mit öffentlicher Adresse die entsprechende Rolle

Zurück zu [Architekturentscheide im Überblick](#36-architekturentscheide-im-uberblick)

#### ADR-003: microk8s-hostpath als Speicherklasse

**Kontext und Problemstellung**

Auf dem Cluster stehen zwei Speicherklassen zur Verfügung, `microk8s-hostpath` und `local-storage`. Zu entscheiden war, welche Klasse die Datenträger der virtuellen Maschinen trägt.

**Entscheidungstreiber**

- Datenträger sollen ohne manuellen Schritt entstehen, manuelle Schritte sollen durch diese Arbeit entfallen
- Der Abbau muss nachweisbar vollständig sein, auch für PV und Datenverzeichnis
- Einzelknotenbetrieb ohne verteilten Speicher

**Betrachtete Optionen**

1. `microk8s-hostpath`, Standardklasse des Clusters mit dynamischer Bereitstellung
2. `local-storage` mit dem Provisioner `kubernetes.io/no-provisioner`
3. Verteilter Speicher als zusätzliche Komponente

**Entscheid**

Virtuelle Maschinen verwenden `microk8s-hostpath`.

**Begründung**

`local-storage` legt keine Datenträger selbst an. Jede virtuelle Maschine würde damit ein von Hand erstelltes PersistentVolume benötigen. `microk8s-hostpath` ist die [Standardklasse des Clusters](https://canonical.com/microk8s/docs/addon-hostpath-storage) und legt Datenträger bei Bedarf an. Ein verteilter Speicher wäre eine zusätzliche Komponente, die für den Einzelknotenbetrieb keinen Nutzen bringt. Die beobachtete Speicherklasse hat die Reclaim Policy Delete; ob der zugehörige PV tatsächlich entfernt wird, prüft der Adapter nach jedem Lauf.

**Konsequenzen**

*Positiv*

- Datenträger entstehen und verschwinden mit dem Lauf, ohne manuellen Schritt

*Negativ*

- Daten sind an einen einzelnen Knoten gebunden; Hostausfall und lokaler Datenverlust bleiben relevant
- Der Speicherabschluss ist an den Hostpath-Provisioner von MicroK8s gebunden, eine andere Speicherklasse verlangt eine Anpassung im Adapter

*Neutral*

- In einem Mehrknotenbetrieb wäre lokaler Speicher weiterhin möglich, würde aber Platzierung und Ausfallsicherheit begrenzen

Zurück zu [Architekturentscheide im Überblick](#36-architekturentscheide-im-uberblick)

#### ADR-004: AWS als zweite Zielplattform

**Kontext und Problemstellung**

Die Projektbeschreibung verlangt genau eine Public Cloud neben der lokalen Plattform und lässt Azure oder AWS offen. Der Zugang erfolgt über einen Ausbildungszugang mit privatem Kostenlimit von CHF 50.

**Entscheidungstreiber**

- Vorhandener Zugang und Vorkenntnisse aus dem Lehrgang
- Die Plattform muss Erstellen, Abfragen und Beenden einer VM über eine Python-Bibliothek anbieten
- Kostenkontrolle mit Budget und Warnungen
- Ein zusätzlicher Anbieter würde den Umfang erhöhen, ohne den Nachweis zu erweitern

**Betrachtete Optionen**

1. AWS EC2 über das Academy Learner Lab mit Boto3
2. Azure über einen Student-Account

**Entscheid**

AWS ist die zweite Zielplattform. Der Python-Adapter verwendet Boto3 für die [EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/concepts.html)- und [STS](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html)-Aufrufe.

**Begründung**

Der Zugang über das Academy Learner Lab ist vorhanden, und ich kenne die Plattform aus dem Lehrgang. EC2 bietet die benötigten Aufrufe. Der Smoke-Test belegt die praktische Eignung für die Referenzkonfiguration: Die Referenz-VM konnte erstellt, über SSH und HTTP erreicht und mit ihren abhängigen Ressourcen entfernt werden.

**Konsequenzen**

*Positiv*

- Zweite ausführbare Zielplattform ohne neuen Anbieterzugang
- Budget und Warnungen im Konto eingerichtet, das private Kostenlimit bleibt vom Lab-Guthaben getrennt

*Negativ*

- Temporäre Zugangsdaten, eingeschränkte Dienste und unbekanntes Ablaufdatum des Labs
- Für den Betrieb wäre ein reguläres AWS-Konto nötig

*Neutral*

- Ein Wechsel auf Azure wäre ein eigener Adapter mit denselben fünf Werkzeugen

Zurück zu [Architekturentscheide im Überblick](#36-architekturentscheide-im-uberblick)

#### ADR-005: Eigener regelbasierter Agent statt Terraform, OpenTofu oder lerncloud

**Kontext und Problemstellung**

Die Aufgabe verlangt einen Agenten, der eine Lernumgebung aus einer plattformneutralen Definition auf KubeVirt und AWS bereitstellt, ihren Zustand führt, create, status, reset und delete über festgelegte Übergänge ausführt, die Bereitschaft des Testdienstes prüft und den vollständigen Abbau nachweist. Infrastructure-as-Code-Werkzeuge wie Terraform und OpenTofu sind Stoff des vierten Semesters, und das Projekt lerncloud stellt mit Terraform und Cloud-init bereits VMs auf mehreren Plattformen bereit. Zu entscheiden war, ob die Arbeit auf einem solchen Werkzeug aufsetzt oder einen eigenen Agenten baut.

**Entscheidungstreiber**

- Lebenszyklus mit reset als eigener Operation und mit Wiederaufnahme nach einem Abbruch
- Bereitschaftsprüfung am Dienst in der Maschine, nicht nur am Zustand der Ressource
- Geprüfter Speicherabschluss auf dem Hostpath-Speicher und Nachkontrolle des Bestands auf der Plattform
- Gleiche Eingaben und gleicher gespeicherter Zustand führen zur gleichen Aktion, ohne Sprachmodell
- Die Bewertung der MCP-Anbindung verlangt eigene Adapter mit gemeinsamem Vertrag

**Betrachtete Optionen**

1. Eigener regelbasierter Agent in Python mit je einem Adapter pro Plattform
2. [Terraform](https://developer.hashicorp.com/terraform/docs) oder [OpenTofu](https://opentofu.org/docs/) mit je einem Provider für Kubernetes und AWS, ergänzt um Skripte für Prüfung und Reset
3. Übernahme oder Erweiterung von lerncloud

**Entscheid**

Ich baue einen eigenen regelbasierten Agenten mit persistentem Zustand und je einem Adapter pro Plattform.

**Begründung**

Terraform und OpenTofu decken Erstellen und Zerstören deklarativ ab und beherrschen beide Plattformen über Provider. Nicht abgedeckt sind die Teile, die den Kern der Aufgabe ausmachen: reset als Operation mit gespeichertem Inventar, die Fortsetzung eines unterbrochenen Auftrags, die Bereitschaftsprüfung am HTTP-Dienst und die Kontrolle, dass PV und Datenverzeichnis nach dem Abbau verschwunden sind. Diese Teile hätte ich um das Werkzeug herum bauen müssen, und die Frage nach dem Nutzen von MCP zwischen Agent und Adaptern liesse sich so nicht untersuchen. lerncloud habe ich als Quelle für die Erstkonfiguration verwendet; es ist eine Sammlung von Skripten und Terraform-Modulen für den Aufbau von Lernumgebungen, führt aber keinen Zustand je Lernumgebung und kennt weder reset noch eine Nachkontrolle des Abbaus. Der eigene Agent lässt sich auf die vier Operationen und die Fehlerfälle zuschneiden und mit Testbeständen automatisiert prüfen.

**Konsequenzen**

*Positiv*

- Lebenszyklus, Zustandsführung, Bereitschaft und Abbaunachweis sind in einem Programm nachvollziehbar und getestet
- Die Trennung in Adapter mit gemeinsamem Vertrag erlaubt die Bewertung der MCP-Anbindung

*Negativ*

- Erstellen und Zerstören sind selbst geschrieben, wofür Terraform eine fertige Lösung gewesen wäre
- Kein Zustandsabgleich im Sinn von `terraform plan`, der Agent kennt nur die Ressourcen seines Inventars
- Ein Vergleich mit einer Terraform-Umsetzung derselben Referenz liegt nicht vor und gehört in den Ausblick

*Neutral*

- Die Definition bleibt plattformneutral, eine spätere Terraform-Umsetzung könnte dieselbe YAML-Datei lesen

**Links**

- lerncloud: https://github.com/mc-b/lerncloud

Zurück zu [Architekturentscheide im Überblick](#36-architekturentscheide-im-uberblick)

#### ADR-006: kubectl als Unterprozess statt Kubernetes-API-Bibliothek

**Kontext und Problemstellung**

Die Projektbeschreibung sagt, die Adapter übersetzen die Definition in Aufrufe der nativen Plattform-APIs. Für AWS erfüllt Boto3 das wörtlich. Für KubeVirt stand die Wahl zwischen einer Kubernetes-Client-Bibliothek für Python und dem Aufruf von `microk8s kubectl` als Unterprozess.

**Entscheidungstreiber**

- Der Adapter läuft wegen der Speicherprüfung ohnehin auf dem Clusterknoten
- Keine Clusterzugangsdaten in der Konfiguration des Agenten
- Keine zusätzliche Bibliothek und keine eigene Zugangskonfiguration
- Die Ausgabe muss maschinell auswertbar sein

**Betrachtete Optionen**

1. [`microk8s kubectl`](https://kubernetes.io/docs/reference/kubectl/) als Unterprozess mit Argumentliste, Objekte als JSON über stdin, Ausgabe als JSON
2. [Kubernetes-Client-Bibliothek für Python](https://github.com/kubernetes-client/python) mit eigener kubeconfig
3. Direkte HTTP-Aufrufe gegen die Kubernetes-API

**Entscheid**

Der KubeVirt-Adapter ruft `microk8s kubectl` als Unterprozess auf.

**Begründung**

Auf dem Knoten ist `microk8s kubectl` vorhanden und bereits berechtigt. Der Adapter nutzt die berechtigte Benutzerumgebung des Knotens und hält keine Zugangsdaten in der Konfiguration. Die Aufrufe erfolgen als Argumentliste ohne Shell-Auswertung, schreibende Objekte gehen als JSON über stdin, lesende Aufrufe liefern JSON zurück, das sich wie eine API-Antwort auswerten lässt. Eine Client-Bibliothek hätte eine zusätzliche Abhängigkeit, eine kubeconfig für den Agenten und für die KubeVirt-Objekte den Umweg über die dynamische API gebraucht, ohne dass der Nachweis etwas gewinnt. Direkte HTTP-Aufrufe hätten Authentifizierung und Zertifikate selbst behandeln müssen.

**Konsequenzen**

*Positiv*

- Keine Clusterzugangsdaten im Agenten, keine zusätzliche Abhängigkeit
- Derselbe Befehl, den die Bedienperson zur Kontrolle verwendet, auch im Adapter

*Negativ*

- Bindung an MicroK8s und an das Werkzeug; für eine andere Distribution oder für den Betrieb von einem anderen Host aus ist der Adapter anzupassen, der Agent nicht
- Fehlertexte von kubectl werden nicht ausgewertet, es bleibt beim Fehlercode
- Ein harter Abbruch eines laufenden kubectl-Unterprozesses ist nicht geprüft

*Neutral*

- Für den Nachweis ist der Weg gleichwertig zur API-Bibliothek; die Grenze steht in der Übertragbarkeit

Zurück zu [Architekturentscheide im Überblick](#36-architekturentscheide-im-uberblick)

#### ADR-007: SQLite als Zustandsspeicher des Agenten

**Kontext und Problemstellung**

Der Agent muss Definition, Auftrag, Phase und die Kennungen aller erzeugten Ressourcen dauerhaft speichern, damit ein unterbrochener Auftrag fortgesetzt und ein Abbau vollständig nachgewiesen werden kann. Mehrere Agentenprozesse dürfen denselben Zustand nicht gleichzeitig verändern. Zu entscheiden war, wie dieser Zustand gespeichert wird.

**Entscheidungstreiber**

- Keine Serverinfrastruktur auf dem Clusterknoten
- Transaktionen und ein eindeutiger Index für höchstens eine laufende Operation je Lauf
- Schema-Migrationen über die Entwicklung hinweg
- Lesender Zugriff durch den MCP-Statusserver ohne Schreibrecht

**Betrachtete Optionen**

1. SQLite-Datei aus der Python-Standardbibliothek
2. JSON- oder YAML-Dateien je Lauf
3. Datenbankserver wie PostgreSQL

**Entscheid**

Der Zustand liegt in einer SQLite-Datei.

**Begründung**

SQLite ist eine Datenbank in einer einzelnen Datei, braucht keinen eigenen Server und gehört mit dem Modul [sqlite3](https://docs.python.org/3/library/sqlite3.html) zur Python-Standardbibliothek. Sie bietet Transaktionen, eindeutige Indizes und `PRAGMA user_version` für Migrationen, womit konkurrierende Starts und zulässige Übergänge geprüft werden können. Einzelne JSON-Dateien hätten diese Prüfungen im Agenten selbst nachbauen müssen und bieten keine atomaren Änderungen über mehrere Einträge. Ein Datenbankserver wäre eine zusätzliche Komponente für einen Agenten, der lokal auf dem Knoten läuft.

**Konsequenzen**

*Positiv*

- Prozessschutz, Reservierung der VM-Plätze und Wiederaufnahme stützen sich auf Transaktionen
- Der Statusserver öffnet dieselbe Datei nur lesend

*Negativ*

- Der Zustand ist an den Host gebunden; für mehrere Bedienpersonen oder mehrere Agentenhosts wäre ein gemeinsamer Speicher nötig
- Die Datenbankdatei und ihre Journaldateien müssen gesichert werden

*Neutral*

- Schreibende Konkurrenz ist durch SQLite serialisiert, ein Lauf hat höchstens eine laufende Operation

Zurück zu [Architekturentscheide im Überblick](#36-architekturentscheide-im-uberblick)

#### ADR-008: MCP als Schnittstelle zwischen Agent und Adaptern

**Kontext und Problemstellung**

Der Agent soll beide Plattformen über je einen Adapter mit demselben Satz von Werkzeugen ansprechen. Die Projektbeschreibung nennt MCP als einheitliches Protokoll zwischen Agent und Adaptern und verlangt eine Bewertung gegenüber einer direkten API-Anbindung. Zu entscheiden war, ob die Adapter als getrennte Prozesse über MCP oder als Python-Module im Prozess des Agenten angebunden werden.

**Entscheidungstreiber**

- Ein Vertrag für beide Plattformen mit prüfbaren Antworten
- Prozessgrenze zwischen Agent und Plattformzugriff
- Die Frage aus dem Titel der Arbeit muss sich beantworten lassen
- Zugriff eines fremden Clients auf den Zustand

**Betrachtete Optionen**

1. Adapter als eigene Prozesse, Anbindung über MCP mit stdio
2. Adapter als Python-Module, direkter Aufruf im Prozess des Agenten
3. Eigenes RPC-Protokoll über HTTP

**Entscheid**

Agent und Adapter sprechen über MCP mit stdio. Derselbe Provider-Code bleibt direkt aufrufbar, damit die Bewertung beide Wege vergleichen kann.

**Begründung**

Die Projektbeschreibung setzt MCP als Protokoll und verlangt die Bewertung. Ohne MCP hätte die Arbeit die Frage aus dem Titel nicht beantworten können. MCP bringt einen Werkzeugvertrag mit JSON-Schemas, strukturierte Antworten und eine Prozessgrenze mit, die ein eigenes Protokoll erst hätte definieren müssen. Der Provider-Code ist so aufgebaut, dass er ohne MCP im selben Prozess läuft; damit lässt sich messen, was die zusätzliche Grenze kostet.

**Konsequenzen**

*Positiv*

- Ein Vertrag mit fünf Werkzeugen für beide Plattformen, Antworten mit JSON-Schemas geprüft
- Der lesende Statusserver stellt den Zustand einem externen MCP-Client bereit, geprüft mit Claude Code

*Negativ*

- Zusätzliche Prozess- und Protokollgrenze; die lesende Abfrage dauert über MCP im Median rund 1,3 Sekunden länger als direkt
- Freie Fehlertexte der Plattform werden an der Grenze auf Fehlercodes reduziert

*Neutral*

- Die Plattformneutralität trägt die Aufteilung in Adapter mit gemeinsamem Vertrag, nicht das Protokoll

**Links**

- MCP-Python-SDK: https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0

Zurück zu [Architekturentscheide im Überblick](#36-architekturentscheide-im-uberblick)

### Abnahmematrix der Erfolgskriterien

Die Abnahmematrix ordnet jedem der sieben Erfolgskriterien des Auftragsblatts den Nachweis und das Ergebnis zu. Die Spalte Ergebnis nennt auch, was bewusst als Einschränkung bleibt.

| Kriterium laut Auftragsblatt | Nachweis | Ergebnis |
| --- | --- | --- |
| Modell und Schema versioniert; ausgewählte Merkmale der Profile m239, m254 und m426 abgedeckt; gültige Definition akzeptiert, ungültige abgewiesen; Test-Lernumgebung festgelegt | [JSON-Schema](https://github.com/Cancani/diplomarbeit/blob/main/modell/lernumgebung-v1.schema.json) und [Beispiele](https://github.com/Cancani/diplomarbeit/tree/main/modell/beispiele) im Repository, Ableitung der Test-Lernumgebung, Fachmodell | Erfüllt. Übernommen sind Kerne, Arbeitsspeicher und Datenträger; die Auswahl ist im Fachmodell begründet. |
| Agent validiert, speichert den Zustand persistent und führt create, status, reset und delete über festgelegte Übergänge aus; reset löscht und erstellt aus derselben Definition neu | Zustandsdiagramme und Zustandsdatei im Kapitel Persistenter Zustand und Kapazitätsgrenze, Abläufe im Kapitel Lebenszyklus und Fehlerbehandlung, Reset in den Funktionsprüfungen | Erfüllt. Reset baut aus der gespeicherten Definition neu und nicht aus der Datei auf der Festplatte. |
| Gemeinsame Definition über MCP-Adapter lokal mit KubeVirt und auf genau einer Public Cloud bereitgestellt; VM erreicht den festgelegten Zustand, Testdienst besteht die Readiness-Prüfung | Formale Serien, Bereitschaftsprüfung mit einem Erfolgsfall und drei Störfällen je Plattform | Erfüllt. Die Public Cloud ist AWS EC2 im Academy Learner Lab. |
| Drei aufeinanderfolgende vollständige Durchläufe je Plattform, sechs total, alle ohne manuelle Korrektur | Sechs Ergebnisdateien mit dem Ergebnis `gültig` und leerer Fehlerliste, alle mit Commit `78d8ecd` in den Laufangaben, verlinkt in den formalen Serien | Erfüllt. Die zwei vom Messwerkzeug abgewiesenen Leereingaben in der AWS-Serie haben den Agenten nie erreicht und waren kein Eingriff am Lauf oder an der Plattform. |
| Nach jedem delete keine dem Testlauf zugeordneten Ressourcen | Ressourcenabschluss in den formalen Serien, Speicherabschluss im KubeVirt-Adapter, direkte Nachkontrolle in den Funktionsprüfungen | Erfüllt. Namespace und Quota bleiben als gemeinsame Basis bestehen. In einem Gruppenlauf ausserhalb der Serien meldete ein Abbau einmal `resource_conflict`; die Wiederholung von delete baute vollständig ab, die Ursache ist offen. |
| Bereitstellungszeit und manuelle Eingriffe für das heutige Vorgehen und den Proof of Concept protokolliert; Vorher-Nachher-Vergleich und Bewertung der MCP-Architektur dokumentiert | LernMAAS-Basisserie, Gegenüberstellung, Bewertung der MCP-Anbindung | Erfüllt mit einer Lücke in der Erfassung. Die Bedienhandlungen auf LernMAAS wurden in der Basisserie nicht einzeln gezählt, die Zahl stammt aus dem Lernlauf. |
| Erkenntnisse und Komponenten hinsichtlich der Übertragbarkeit auf eine künftige produktive Umgebung beurteilt und dokumentiert | Übertragbarkeit in den Produktivbetrieb, Ausblick | Erfüllt. Die Einteilung der Bestandteile ist meine eigene fachliche Beurteilung, wie im dritten Review geklärt. Ergänzt ist sie um Vorschläge für ein zentrales Schulrepository und für die Zuständigkeiten, der Ausblick nennt meine Einschätzung zur Nutzung durch die TBZ. |

Zurück zu [Ziele und Erfolgskriterien](#14-ziele-und-erfolgskriterien) oder [Zielerreichung](#72-zielerreichung)

### Lieferobjekte

Die Projektbeschreibung nennt sechs Lieferobjekte. Die Tabelle zeigt, wo jedes zu finden ist.

| Lieferobjekt | Stand | Fundstelle |
| --- | --- | --- |
| Projektdokumentation mit Ausgangslage, Anforderungen, Architektur, Entscheidungen, Umsetzung, Tests, Auswertung und Schlussfolgerungen | Vorhanden | Diese Dokumentation, veröffentlicht als GitHub Pages. Das Management Summary mit der ehrenwörtlichen Erklärung liegt nach der Vorlage der TBZ als eigenes Dokument vor. |
| Technische Artefakte: Quellcode des Agenten, YAML-Modell, JSON-Schema, MCP-Adapter, Infrastrukturdefinitionen | Vorhanden | [Repository](https://github.com/Cancani/diplomarbeit) mit `agent/`, `adapter/`, `modell/`, `gemeinsam/` und 64 automatisierten Tests in `tests/` |
| Testnachweise: Testkonzept, Protokolle der sechs Durchläufe, Messwerte, Readiness-Nachweise, Nachweis des Abbaus | Vorhanden | Messkonzept, sechs Laufordner mit Ergebnis, Zeiten, Laufangaben und Prüfsummen in den formalen Serien |
| Vergleich und Bewertung: Vorher-Nachher-Vergleich, MCP-Bewertung, Wirtschaftlichkeitsbetrachtung | Vorhanden | Gegenüberstellung, Bewertung der MCP-Anbindung, Wirtschaftliche Betrachtung |
| Betriebsunterlagen: Runbook für Aufbau, Bedienung, Fehleranalyse und vollständigen Abbau | Vorhanden | [Runbook](runbook.md) als eigene Seite mit Voraussetzungen, Aufbau, Bedienung, Exit- und Fehlercodes mit Massnahmen, Wiederaufnahme, Abbau mit Nachkontrolle und Grenzen |
| Projektführung: laufend geführtes Projektjournal, Termin- und Risikokontrolle, Eigen- und Fremdleistungen | Vorhanden, Journal bewusst ersetzt | Projektstand und Berichte, Zeitplan, Aufwand und Backlog, Risiken und Änderungen, Sprintberichte, Einordnung der übernommenen Vorarbeit, Hilfsmittel |

Zurück zu [Zielerreichung](#72-zielerreichung)

### Abweichungen vom Auftragsblatt

An sechs Stellen weicht die Umsetzung vom Wortlaut des Auftragsblatts ab oder konkretisiert ihn. Keine davon verändert den verbindlichen Kernumfang, und alle sind in den Fachkapiteln begründet. Die Tabelle fasst sie zusammen.

| Vorgabe im Auftragsblatt | Umsetzung | Begründung und Fundstelle |
| --- | --- | --- |
| Laufend geführtes Projektjournal | Issues mit Abschlussnachweisen, Commit-Historie, CI und Sprintkapitel mit Review und Retrospektive | Nach Rückmeldung des Schulexperten nicht erforderlich, der Firmenexperte erfuhr den Stand im wöchentlichen 1:1. Projektstand und Berichte |
| Fünf Terra-Rechner und der Server DL380-01 | Nur `dl380-01` genutzt, ein Terra als Ausweichsystem, vier als Reserve | Einzelknoten und eine VM je Lauf genügten dem Proof of Concept, der DL380 deckte den Bedarf. ADR-001 |
| Aufbau der lokalen Plattform in Sprint 1 | Verifikation und Dokumentation der vorhandenen Plattform | Cluster und KubeVirt standen bei Projektbeginn bereit; der Aufwand verschob sich zur Verifikation und ist als Fremdleistung ausgewiesen. Einordnung der übernommenen Vorarbeit |
| Adapter übersetzen in Aufrufe der nativen Plattform-APIs | KubeVirt-Adapter ruft `microk8s kubectl` als Unterprozess auf, AWS-Adapter verwendet Boto3 | Für den Nachweis gleichwertig, ein Wechsel auf eine Bibliothek wäre eine Anpassung im Adapter und nicht im Agenten. ADR-006 |
| Agent ohne Sprachmodell | Beibehalten; die im ersten Review angesprochene Verwendung eines Sprachmodells wurde nicht zur Anforderung | Im ersten Review gemeinsam festgehalten, dass daraus keine zusätzliche Anforderung entsteht. MCP wurde wie vorgesehen gegen die direkte Anbindung bewertet. Erstes Review |
| Schulung nicht im Auftragsblatt, US35 als optionale Einführung geplant | Verbindliche Schulung mit Feedbackauswertung | Vereinbarung im zweiten Review. Schulung und Feedbackrückfluss |

Zurück zu [Zielerreichung](#72-zielerreichung)

### Projektverlauf und Entscheide

Die Tabelle fasst die Stationen der Arbeit vom Start bis zur Abgabe mit den jeweils getroffenen Entscheiden zusammen.

| Datum | Ereignis | Entscheid |
| --- | --- | --- |
| 14.09.2026 | Arbeitsbeginn, Repository und Dokumentationspipeline angelegt | Kein separates Kickoff; operative Planung ab Montag 14.09. in drei Sprints zu fünf, vier und fünf Wochen |
| 23.10.2026 | Erstes Review vor Ort | Erste Priorität für den vollständigen Lebenszyklus auf KubeVirt, MCP wird weiterverfolgt und bewertet, der Agent bleibt regelbasiert, AWS bleibt Bestandteil, Projektstand in den 1:1-Sitzungen und im Teams-Kanal |
| 26.10.2026 | Erster Commit des Agenten, CLI-Grundgerüst | Beginn der fünf Entwicklungswochen für Agent, Adapter und MCP-Anbindung |
| 18.11.2026 | Zweites Review online | CLI vereinheitlichen und Statusausgabe klarer trennen, Schulung verbindlich mit Feedbackauswertung, RASCI abstimmen, Projektbeschreibung bleibt Umfang, Scope-Freeze bestätigt |
| 18.11.2026 | Software-Emulation von KubeVirt auf `dl380-01` deaktiviert | Alle Messungen laufen ab hier mit KVM; die früheren Läufe belegen nur die Funktion |
| 23.11.2026 | RASCI-Entwurf für Aufbau, Übergabe und Betrieb | Entwurf beiden Experten zur Abstimmung vorgelegt |
| 29.11.2026 | Letzte Funktionsänderung am Agenten, paralleles Erstellen auch auf AWS | Danach nur noch Messwerkzeug, Dokumentation und Aufräumen |
| 03.12.2026 | Schulung mit einer Lehrperson, beide Experten anwesend | Textänderungen auf der Schulungsseite umgesetzt; Vorschläge mit Codeänderung zurückgestellt |
| 04.12.2026 | Scope-Freeze | Keine Änderung mehr an Agent und Adaptern; Kernumfang und Abgabetermin bleiben |
| 06.12.2026 | Formale Serien auf KubeVirt und AWS, Wiederholung der LernMAAS-Basisserie | Sechs gültige Läufe als Nachweis; die Wiederholungsserie b05 bis b07 ist die Vergleichsbasis |
| 07.12.2026 | Messung und Bewertung der MCP-Anbindung | Gewichte und Skala vor der Messung festgelegt; Ergebnis zugunsten des direkten Aufrufs akzeptiert |
| 16.12.2026 | Drittes Review vor Ort | Übertragbarkeit als eigene Beurteilung mit Ausblick zur Nutzung durch die TBZ, Diplomarbeit und produktive Einführung getrennt, Stundensatz auf CHF 150 bis 180 angehoben, RASCI als eigener Vorschlag, zentrales Schulrepository als Vorschlag für die Zeit nach der Arbeit, Kolloquium als eigenständige Präsentation der gesamten Arbeit |
| 18.12.2026 | Abgabe | Dokumentation, Management Summary und Ehrenwort abgegeben |

Zurück zu [Verlauf der drei Sprints](#23-verlauf-der-drei-sprints) oder [Projektstand und Berichte](#25-projektstand-und-berichte)

### Backlog

Die Aufgaben steuerte ich über das öffentliche [Project Board](https://github.com/users/Cancani/projects/7). Die [Milestones](https://github.com/Cancani/diplomarbeit/milestones) bündeln die Issues nach Sprint und führen die jeweiligen Endtermine. Die Karten enthalten Sprint, Story Points, Priorität, Epic sowie Start- und Enddatum. Die Statusspalten werden wie folgt verwendet:

| Status | Bedeutung und Übergang |
| --- | --- |
| Backlog | Geplante Aufgabe, deren Bearbeitung noch nicht begonnen hat. |
| Ready | Aufgabe ist für die Bearbeitung vorbereitet: Ziel, prüfbare Kriterien, Zuordnung und notwendige Voraussetzungen sind geklärt. |
| In Progress | Aufgabe wird aktiv bearbeitet. Offene Fragen und Hindernisse werden im Issue sichtbar gehalten. |
| Done | Akzeptanzkriterien und Abschlussnachweise sind erfüllt, Änderungen geprüft und Dokumentation nachgeführt. Issue-Abschluss und Boardstatus müssen zusammenpassen. |

![GitHub-Milestones der drei Sprints mit Fortschrittsbalken](bilder/projektmanagement/milestones.png)

<small id="abb-22"><em>Abbildung 22: Milestone-Übersicht der drei Sprints während Sprint 1</em></small>

Die Backlog-Ansicht zeigt die Aufgaben vor ihrer Einordnung in die Bearbeitung. Sprint, Story Points und weitere Merkmale sind auf den Karten sichtbar.

![Project Board mit Aufgaben im Backlog](bilder/projektmanagement/board-backlog.png)

<small id="abb-23"><em>Abbildung 23: Project Board mit Aufgaben im Backlog</em></small>

Die [User-Story-Vorlage](https://github.com/Cancani/diplomarbeit/blob/main/.github/ISSUE_TEMPLATE/01_user_story.yml) enthält die Definition of Ready und die Definition of Done. Eine entfallene Aufgabe wird mit Begründung geschlossen und in der Sprintbilanz separat ausgewiesen. Ein geschlossener Issue zählt dadurch nicht automatisch als fachlich erbrachtes Ergebnis.

Die Tabellen zeigen die ursprüngliche Sprintzuordnung. Die Ergebnisse stehen in den jeweiligen Sprintabschnitten.

Die Sprintplanung umfasst 37 Stories mit 108 Story Points. US05 ist entfallen, die Begründung steht im Kapitel Projektstand und Berichte. Der Eintrag bleibt hier zur Nachvollziehbarkeit der ursprünglichen Planung erhalten. Das Kolloquium am 06.01.2027 liegt nach der Abgabe und ist deshalb nicht Teil der Sprintplanung, sondern als Meilenstein M6 geführt.

Die Epics bündeln Initialisierung (E1), IST-Aufnahme (E2), lokale Plattform (E3), AWS-Vorbereitung (E4), Fachmodell (E5), Agent (E6), Adapter (E7), Validierung (E8), Bewertung (E9), Betrieb und Schulung (E10) sowie Architektur und Abschluss (E11).

#### Backlog Sprint 1

16 Stories, 38 Story Points.

| ID | Aufgabe | Epic | SP | Priorität |
| --- | --- | --- | --- | --- |
| US01 | Repository mit klarer Struktur | E1 | 2 | Must |
| US02 | Öffentlich einsehbares Project Board | E1 | 2 | Must |
| US03 | Vorlagen, Labels, Milestones und Regeln | E1 | 1 | Must |
| US04 | Dokumentation über GitHub Pages | E1 | 2 | Must |
| US05 | Wöchentlicher Statusbericht am Wochenende | E1 | 1 | Must |
| US07 | IST-Analyse der heutigen Bereitstellung | E2 | 2 | Must |
| US08 | Test-Lernumgebung aus m239, m254 und m426 ableiten | E2 | 3 | Must |
| US09 | Messkonzept mit identischen Start- und Endkriterien | E2 | 3 | Must |
| US10 | Ausgangsmessung am heutigen Vorgehen | E2 | 5 | Must |
| US11 | Hardware betriebsbereit und dokumentiert | E3 | 2 | Must |
| US12 | Kubernetes-Cluster verifizieren und dokumentieren | E3 | 2 | Must |
| US13 | KubeVirt verifizieren und Storage klären | E3 | 2 | Must |
| US38 | Referenz-VM manuell erstellen und wieder abbauen | E3 | 3 | Must |
| US14 | AWS-Entscheid und Kontobedingungen begründen | E4 | 2 | Must |
| US15 | Cloud-Smoke-Test mit Budgetwarnung und Quotas | E4 | 3 | Must |
| US16 | Zielarchitektur, ADRs und Zwischenpräsentation 1 | E11 | 3 | Must |

#### Backlog Sprint 2

9 Stories, 35 Story Points.

| ID | Aufgabe | Epic | SP | Priorität |
| --- | --- | --- | --- | --- |
| US17 | Plattformneutrales YAML-Modell für Lernumgebungen | E5 | 5 | Must |
| US18 | JSON-Schema mit positiver und negativer Validierung | E5 | 3 | Must |
| US19 | Agent-Grundgerüst mit Kommandozeilenschnittstelle | E6 | 3 | Must |
| US20 | Persistenter Zustandsspeicher mit Zustandsübergängen | E6 | 5 | Must |
| US21 | create und status | E6 | 5 | Must |
| US22 | reset und delete | E6 | 3 | Must |
| US23 | Einheitliches Funktionsset über MCP | E7 | 3 | Must |
| US24 | MCP-Adapter für KubeVirt, erster End-to-End-Durchlauf | E7 | 5 | Must |
| US39 | Automatisierter AWS-Durchstich create, status und delete | E7 | 3 | Must |

#### Backlog Sprint 3

12 Stories, 35 Story Points.

| ID | Aufgabe | Epic | SP | Priorität |
| --- | --- | --- | --- | --- |
| US25 | AWS-Adapter um Reset und Wiederaufnahme vervollständigen | E7 | 5 | Must |
| US26 | Readiness auf beiden Plattformen validieren | E8 | 2 | Must |
| US27 | Drei vollständige Durchläufe auf der lokalen Plattform | E8 | 2 | Must |
| US28 | Drei vollständige Durchläufe in der Public Cloud | E8 | 3 | Must |
| US29 | Nachweis des vollständigen Abbaus | E8 | 3 | Must |
| US30 | Vorher-Nachher-Vergleich | E9 | 3 | Must |
| US31 | Bewertung der MCP-Architektur gegen eine direkte API-Anbindung | E9 | 3 | Must |
| US32 | Wirtschaftlichkeitsbetrachtung | E9 | 3 | Must |
| US33 | Beurteilung der Übertragbarkeit in den Produktivbetrieb | E9 | 3 | Must |
| US34 | Runbook für Aufbau, Bedienung, Fehleranalyse und Abbau | E10 | 2 | Must |
| US35 | Schulungsunterlage und Einführung | E10 | 3 | Must |
| US36 | Dokumentation finalisieren, Management Summary, Ehrenwort | E11 | 3 | Must |

Must bezeichnet die verbindlichen Ergebnisse und ihre notwendigen Arbeitsschritte. US35 war ursprünglich als ergänzende Einführung ein Should und ist seit dem zweiten Review als verbindliche Schulung ein Must, wie im Kapitel Sprint 3 beschrieben.

Zurück zu [Zeitplan, Aufwand und Backlog](#22-zeitplan-aufwand-und-backlog)

### Sprintberichte

Die ungekürzten Berichte der drei Sprints mit Planung, Zeitplan, Retrospektive und Reviewprotokoll.

#### Sprint 1

##### Sprint 1 Planung

**Zeitraum:** 14.09. bis 18.10.2026. Das zugehörige Review fand in der anschliessenden Reviewwoche statt.

**Sprintziel:** Die Ausgangslage und den bisherigen Bereitstellungsablauf verstehen, eine belastbare Vergleichsgrundlage vorbereiten, die reduzierte Referenzumgebung auf beiden Zielplattformen praktisch prüfen und die Zielarchitektur festlegen.

Der Sprint fasst die Stories aus dem Backlog zu folgenden Arbeitspaketen zusammen:

| Arbeitspaket | Stories | Erwartetes Ergebnis |
| --- | --- | --- |
| Projektgrundlagen | US01 bis US05 | Repository, Board, Vorlagen, Dokumentationsveröffentlichung und ursprünglich vorgesehene Statusberichte |
| IST-Analyse und Messgrundlage | US07 bis US10 | Bestehendes Verfahren, abgeleitete Referenzdefinition, Messkonzept und Ausgangsmessungen |
| Lokale Plattform | US11 bis US13 und US38 | Verifizierte Hardware und Plattform sowie erfolgreicher KubeVirt-Referenzlauf |
| Public Cloud | US14 und US15 | Begründete AWS-Auswahl, geprüfter Zugang, Kostenkontrolle und erfolgreicher Smoke-Test |
| Architektur und Zwischenpräsentation | US16 | Systemkontext, Komponentensicht, Architekturentscheide und erstes Review mit Rückmeldungen |

US06 ist als entfallenes Kickoff nicht Teil des aktiven Backlogs.

###### Zeitplan der User Stories

Die geplanten Zeiträume sind im [GitHub-Zeitplan](https://github.com/users/Cancani/projects/7/views/2) hinterlegt. Die folgende Darstellung zeigt die Aufgaben innerhalb des Sprints sowie die anschliessende Reviewvorbereitung und den Abschluss von US16. Die Balken zeigen Plantermine, keine tatsächlich geleisteten Arbeitszeiten.

```mermaid
gantt
    title Sprint 1: User Stories und Review
    dateFormat YYYY-MM-DD
    axisFormat %d.%m.
    tickInterval 1week
    todayMarker off
    section Projektgrundlagen
    US01 Repository :s1us01, 2026-09-14, 2026-09-16
    US02 Project Board :s1us02, 2026-09-16, 2026-09-18
    US03 Vorlagen und Regeln :s1us03, 2026-09-18, 2026-09-19
    US04 Dokumentation :s1us04, 2026-09-19, 2026-09-21
    section Analyse und Referenz
    US07 IST-Analyse :s1us07, 2026-09-21, 2026-09-24
    US08 Referenzdefinition :s1us08, 2026-09-24, 2026-09-26
    US09 Messkonzept :s1us09, 2026-09-26, 2026-09-28
    section Lokale Plattform
    US11 Hardware :s1us11, 2026-09-28, 2026-09-30
    US12 Kubernetes :s1us12, 2026-09-30, 2026-10-02
    US13 KubeVirt und Storage :s1us13, 2026-10-02, 2026-10-05
    US38 Referenzlauf :s1us38, 2026-10-05, 2026-10-07
    section Messung und Public Cloud
    US10 Ausgangsmessungen :s1us10, 2026-10-07, 2026-10-11
    US14 AWS-Auswahl :s1us14, 2026-10-11, 2026-10-13
    US15 AWS-Smoke-Test :s1us15, 2026-10-13, 2026-10-15
    section Architektur und Modell
    US16 Zielarchitektur und ADRs :s1us16a, 2026-10-15, 2026-10-19
    US17 YAML-Modell, vorgezogen :s1us17, 2026-10-16, 2026-10-18
    US18 Modellprüfung, vorgezogen :s1us18, 2026-10-18, 2026-10-19
    Sprintende :milestone, s1ende, 2026-10-18, 0d
    section Review und Abschluss
    US16 und PM Reviewvorbereitung :s1us16b, 2026-10-20, 2026-10-23
    Review 1 :milestone, crit, s1review, 2026-10-23, 0d
    US16 Rückmeldungen :s1us16c, 2026-10-24, 2026-10-26
```

<small id="abb-24"><em>Abbildung 24: Zeitplan der User Stories für Sprint 1 mit anschliessendem Review</em></small>

US05 entfällt und erhält keinen Zeitbalken, US17 und US18 sind aus Sprint 2 vorgezogen. US16 ist in Architekturarbeit, Reviewvorbereitung und Nachbereitung aufgeteilt und umfasst im GitHub-Zeitplan deshalb den Zeitraum vom 15.10. bis 25.10.2026.

###### Bearbeitungsstand vor dem ersten Review

| Bereich | Erreichtes Ergebnis |
| --- | --- |
| Projektorganisation | Repository, öffentliches Board, Vorlagen und Dokumentationsveröffentlichung eingerichtet |
| Infrastruktur | System- und Netzwerkaufnahme vorhanden; DL380 und Terra stehen exklusiv zur Verfügung |
| KubeVirt-Referenzlauf | VM erstellt, HTTP und SSH erfolgreich geprüft und Testressourcen entfernt; US38 abgeschlossen |
| Vergleichsbasis | Drei LernMAAS-Basisläufe vom 07.10.2026 erfolgreich; Erfassung der Bedienung bei den Ergebnissen beschrieben |
| AWS | Smoke-Test erfolgreich; Budget, Preisabschätzung und Ressourcenabbau dokumentiert |
| Architektur | Systemkontext, Komponentensicht und die vier ADRs aus Erhebung und Cloud-Auswahl (ADR-001 bis ADR-004) vorhanden |
| Vorgezogene Arbeiten | Fachmodell und Modellprüfung mit JSON-Schema aus US17 und US18 umgesetzt |

Vor dem Review waren 14 der ursprünglichen Sprint-1-Stories fachlich abgeschlossen und US16 in Bearbeitung. Die Milestone-Ansicht zeigt diesen Stand mit US16 als einzigem offenen Issue. US05 war darin bereits geschlossen, entfiel aber erst nach der Rückmeldung im Review und zählt nicht als fachlich erbrachte Leistung.

![Milestone Sprint 1 mit offener US16](bilder/projektmanagement/sprint1-us16-offen.png)

<small id="abb-25"><em>Abbildung 25: Milestone Sprint 1 mit offener US16</em></small>

Mit dem Abschluss von US16 nach dem Review sind in Sprint 1 insgesamt 15 Stories mit 37 Story Points fachlich abgeschlossen.

##### Sprint 1 Retrospektive

![Starfish-Retrospektive zu Sprint 1](./bilder/projektmanagement/Sprint1_Retrospektive.png)

<small id="abb-26"><em>Abbildung 26: Starfish-Retrospektive zu Sprint 1</em></small>

###### Was gut funktioniert hat

GitHub und das Project Board haben mir geholfen, die Aufgaben zu organisieren und den Überblick zu behalten. Kleine Commits machen Änderungen nachvollziehbar. Die Planung, Dokumentation und technischen Abklärungen konnte ich selbstständig bearbeiten.

###### Was schwierig war

Nach der ersten Nachricht habe ich Kuno Vogt und Thanam Pangri zu wenig über den Fortschritt informiert. Im Gespräch mit Kuno Vogt wurde deutlich, dass wir die Erwartungen an die Planung und das Review früher hätten abstimmen sollen.

###### Verbesserungen für Sprint 2

Ich möchte Zwischenstände früher zeigen und gezielt Feedback einholen. Vor den Reviews stelle ich den aktuellen Dokumentationsstand und offene Fragen bereit. Grössere Aufgaben teile ich in kleinere, überprüfbare Schritte auf.

##### Sprint 1 Review mit den Experten

**Termin:** Freitag, 23.10.2026, 11:30 bis 12:00 Uhr, vor Ort.

Das erste Review fand gemeinsam mit den Experten statt. Ich stellte die Planung und die Ergebnisse von Sprint 1, meine Retrospektive sowie die vorgesehene Umsetzung für Sprint 2 vor. Die Experten gaben eine positive Rückmeldung zum bisherigen Arbeitsstand und zur Präsentation.

Im Gespräch wurden die Prioritäten für die weitere Umsetzung festgelegt. Bis zum Ende von Sprint 2 muss der Agent die Grundfunktionen ausführen können. Sie sind Voraussetzung für die Messungen und die Auswertung in Sprint 3.

###### Rückmeldungen und Vereinbarungen

| Thema | Ergebnis der Besprechung |
| --- | --- |
| Lokaler Lebenszyklus | Erste Priorität hat ein vollständiger Ablauf auf KubeVirt mit Erstellung, Statusprüfung, Zurücksetzen und vollständigem Löschen. |
| MCP | Die Umsetzung mit MCP wird weiterverfolgt. Die praktische Einbindung und ihre Eigenschaften werden im weiteren Projektverlauf untersucht. |
| Sprachmodell | Im Gespräch wurde eine mögliche Verwendung eines Sprachmodells angesprochen. Wir haben gemeinsam festgehalten, dass daraus keine zusätzliche Anforderung entsteht: Der Agent bleibt regelbasiert, wie es die Projektbeschreibung vorsieht. MCP wird, wie im Auftragsblatt vorgesehen, im weiteren Verlauf daraufhin bewertet, ob es sich gegenüber einer direkten Anbindung lohnt. |
| AWS | Die AWS-Anbindung bleibt Bestandteil des Projekts. Bei der Umsetzung hat zunächst der funktionierende lokale Lebenszyklus Vorrang. |
| Zusammenarbeit | In den bestehenden wöchentlichen 1:1-Sitzungen mit Kuno Vogt werden ungefähr zehn Minuten für den Projektstand und offene Fragen genutzt. Wichtige Ergebnisse, Fragen und Entscheidungen werden zusätzlich im gemeinsamen Teams-Kanal für alle Experten festgehalten. |
| Projektjournal | Ein regelmässiges Wochenjournal ist nach Rückmeldung von Thanam Pangri nicht erforderlich. Den Projektstand bespreche ich in den wöchentlichen 1:1-Sitzungen mit Kuno Vogt. US05 entfällt. |

Als betrieblicher Hintergrund wurde die angestrebte Ablösung der bestehenden lokalen LernMAAS-Installation besprochen. Dabei wurden die veraltete Hardware sowie der Aufwand für Erweiterung und Pflege der bestehenden Umgebung angesprochen.

Zurück zu [Verlauf der drei Sprints](#23-verlauf-der-drei-sprints)

#### Sprint 2

##### Sprint 2 Planung

**Zeitraum:** 19.10. bis 15.11.2026. Das zweite Review fand am 18.11.2026 statt.

**Sprintziel:** Den vollständigen Lebenszyklus auf KubeVirt mit dem Agenten umsetzen und dieselbe Referenzdefinition auf AWS erproben.

US17 und US18 mit 8 SP waren bereits in Sprint 1 umgesetzt. Damit verblieben zu Beginn der weiteren Arbeiten sieben ursprünglich Sprint 2 zugeordnete Stories mit 27 SP.

###### Zeitplan der User Stories

Das Gantt-Diagramm zeigt die Plantermine für die verbleibenden Aufgaben.

```mermaid
gantt
    title Sprint 2: Agent, Adapter und Review
    dateFormat YYYY-MM-DD
    axisFormat %d.%m.
    tickInterval 1week
    todayMarker off
    section Grundlagen
    US19 Agent und CLI :s2us19, 2026-10-26, 2026-10-29
    US20 Zustandsführung :s2us20, 2026-10-29, 2026-11-02
    section MCP und Lebenszyklus
    US23 MCP-Funktionsset :s2us23, 2026-11-02, 2026-11-04
    US21 create und status :s2us21, 2026-11-04, 2026-11-07
    US22 reset und delete :s2us22, 2026-11-07, 2026-11-09
    section Plattformdurchläufe
    US24 KubeVirt-Adapter und Durchlauf :s2us24, 2026-11-09, 2026-11-13
    US39 AWS-Durchstich :s2us39, 2026-11-13, 2026-11-16
    Sprintende :milestone, s2ende, 2026-11-15, 0d
    section Review
    PM Reviewvorbereitung und Reserve :s2pm, 2026-11-16, 2026-11-18
    Review 2 :milestone, crit, s2review, 2026-11-18, 0d
```

<small id="abb-27"><em>Abbildung 27: Ursprüngliche Zeitplanung für Sprint 2 und Review</em></small>

![GitHub-Milestone Sprint 2 mit offenen und geschlossenen Stories](bilder/projektmanagement/sprint2-milestone.png)

<small id="abb-28"><em>Abbildung 28: Milestone Sprint 2 mit den geplanten Stories</em></small>

##### Ergebnisse

| Bereich | Umgesetztes und geprüftes Ergebnis |
| --- | --- |
| US19 bis US24 | Ich habe CLI, SQLite-Zustand und MCP-Adapter verbunden. Auf KubeVirt habe ich Erstellung, Status, Reset und Abbau ausgeführt. Die Funktionsprüfung beschreibt auch die getesteten Abbruch- und Wiederaufnahmefälle. |
| US39 | Der Agent hat dieselbe Referenzumgebung im Learner Lab erstellt, per HTTP geprüft und abgebaut. Die direkte AWS-Nachkontrolle zeigt die Abfrageergebnisse. |
| US25, aus Sprint 3 vorgezogen | Im Learner Lab habe ich einen regulären Reset und die Fortsetzung eines mit Ctrl+C unterbrochenen Resets geprüft. |
| Statusabfrage | Der zusätzliche MCP-Server bietet eine lesende Abfrage von VM-Zustand und HTTP-Bereitschaft an. |

##### Sprint 2 Retrospektive

![Starfish-Retrospektive zu Sprint 2](bilder/projektmanagement/sprint2-retrospektive.png)

<small id="abb-29"><em>Abbildung 29: Starfish-Retrospektive zu Sprint 2</em></small>

###### Was gut funktioniert hat

Den Projektstand habe ich im wöchentlichen 1:1 mit Kuno Vogt besprochen, offene Fragen für den gemeinsamen Teams-Kanal gab es in Sprint 2 keine.

Für die Funktionsprüfungen auf KubeVirt und AWS habe ich dieselbe Referenzdefinition verwendet.

###### Was schwierig war

Für die Dokumentation musste ich die relevanten Angaben nachträglich aus langen Terminalausgaben heraussuchen.

###### Verbesserungen für Sprint 3

In Sprint 2 habe ich auf beiden Plattformen Funktionsprüfungen durchgeführt. Für die Messläufe in Sprint 3 erstelle ich ein gemeinsames Messprotokoll für KubeVirt und AWS.

##### Sprint 2 Review mit den Experten

**Termin:** Mittwoch, 18.11.2026, 16:00 bis 17:00 Uhr, online, mit Kuno Vogt als Firmenexperte und Thanam Pangri als Schulexperte.

Im zweiten Review stellte ich die Ziele von Sprint 1 und 2, den aktuellen Projektstand und meine Planung für Sprint 3 vor. Anhand einer aufgezeichneten Demonstration zeigte ich die Bereitstellung und Verwaltung der Referenzumgebung auf KubeVirt und AWS. Ergänzend demonstrierte ich die Statusabfrage über den MCP-Statusserver.

Die Experten beurteilten die Präsentation und das strukturierte Vorgehen sehr positiv. Der Rückblick, die Einordnung des aktuellen Stands und der Ausblick machten den Projektfortschritt nachvollziehbar. Die Grundfunktionen waren demonstrierbar. Die formalen Messserien und die abschliessende Bewertung bleiben Aufgaben von Sprint 3.

###### Rückmeldungen und Vereinbarungen

| Thema | Ergebnis der Besprechung |
| --- | --- |
| Bedienung der CLI | Befehle, Parameter und Ausgaben sollen intuitiver und einheitlicher werden. Eine Statusabfrage ohne einzelne VM-Auswahl soll eine Übersicht liefern; eine gezielte Auswahl den Status der entsprechenden VM. |
| Kennungen und VM-Anzahl | Der Zweck von Lauf- und Operationskennung sowie die Erstellung mehrerer VMs mit `--count` müssen verständlicher erklärt werden. Die YAML-Datei beschreibt die gewünschte Konfiguration. |
| Statusausgabe | Die Anzahl beobachteter Infrastrukturressourcen ist für Nutzende nicht unmittelbar verständlich. Die Darstellung soll klarer zwischen VMs und zugehörigen Ressourcen unterscheiden. |
| MCP und Programmaufruf | Die Funktionsweise des MCP-Statusservers und der beteiligten Komponenten soll genauer erläutert werden. Ebenso ist verständlich zu erklären, wie `python -m agent` das eigene Python-Package startet. |
| Schulung | Eine kurze praktische Schulung mit einer Lehrperson und Beteiligung der Experten wird durchgeführt. Schulungsunterlagen, Rückmeldungen und daraus abgeleitete Verbesserungen werden dokumentiert. |
| Zuständigkeiten | Die RASCI-Zuordnung wird mit den beteiligten Personen besprochen und fertiggestellt. |
| Umfang und Abschluss | Die Projektbeschreibung bleibt Grundlage des Umfangs. Der Scope-Freeze am 04.12.2026 bleibt bestehen. Messungen und Auswertung erfolgen gemäss Roadmap. |

Zurück zu [Verlauf der drei Sprints](#23-verlauf-der-drei-sprints)

#### Sprint 3

##### Sprint 3 Planung

**Zeitraum:** 16.11. bis 18.12.2026.

**Sprintziel:** Die Referenzumgebung auf beiden Plattformen vollständig prüfen, die Ergebnisse mit dem heutigen Verfahren vergleichen, die MCP-Architektur bewerten und die Abgabe abschliessen. Die Bedienung wird anhand der Reviewrückmeldungen und einer praktischen Schulung verbessert.

Der Sprint-3-Backlog mit 12 Stories steht im Backlog. US25 wurde vorgezogen und ist bei den Ergebnissen von Sprint 2 beschrieben. Nach dem zweiten Review wurde die Planung um die verbindliche Durchführung der Schulung und die Besprechung der schulischen Vorgaben ergänzt. Die folgenden Arbeitspakete beschreiben diese Ergänzungen, die [Plantermine](https://github.com/users/Cancani/projects/7/views/2) stehen im Projektboard.

###### Ergänzte Arbeitspakete aus dem zweiten Review

| Arbeitspaket | Zuordnung | Erwartetes Ergebnis |
| --- | --- | --- |
| Handbuch und Bewertungskriterien besprechen | Abschlussplanung, US36 | Mit Kuno Vogt und Thanam Pangri klären, welche Unterlagen und Nachweise erforderlich sind. Vereinbarungen dokumentieren. |
| Bedienung verständlicher gestalten | Reviewnacharbeit zu US19 und US21 | Einheitliche Statusübersicht, gezielte Einzelabfrage und verständliche Bezeichnungen und Hilfetexte. |
| Schulung vorbereiten, durchführen und Feedback einarbeiten | US35 und US34 | Zielgruppe und Vorwissen klären, Zugänge und Anleitung vorbereiten, die wichtigsten Anwendungsfälle praktisch durchführen lassen, Rückmeldungen auswerten und umgesetzte oder zurückgestellte Verbesserungen begründen. |

###### Stand der Reviewnacharbeit

Die Rückmeldungen zur Bedienung aus dem zweiten Review habe ich vor der Schulung umgesetzt. Die Tabelle ordnet jede Rückmeldung der Anpassung zu.

| Rückmeldung | Umsetzung |
| --- | --- |
| Bedienung der CLI | `status` ohne `--name` liefert eine Übersicht aller Lernumgebungen, mit `--name` den aktuellen Status einer einzelnen. Die Plattform wird nur beim Erstellen angegeben. |
| Kennungen und VM-Anzahl | Die Laufkennung heisst in der CLI `--name`, die Operationskennung wird nur zur Fortsetzung eines unterbrochenen Auftrags angegeben, und `--count` gilt für die ganze Gruppe. Die Hilfe erklärt alle drei. |
| Statusausgabe | Die Statusansicht zählt virtuelle Maschinen und zugehörige Ressourcen getrennt. |
| MCP und Programmaufruf | Der Start über `python -m agent`, die Stationen eines Befehls und die beiden MCP-Verbindungen sind beschrieben. |

Nach den Anpassungen habe ich Erstellung, Reset, Abbau, Abbruch und Wiederaufnahme auf KubeVirt und AWS erneut geprüft, für einzelne Lernumgebungen und für Gruppen. Die Schulung ist durchgeführt, ihr Ergebnis steht im folgenden Abschnitt.

###### Schulung und Feedbackrückfluss

Die Schulung fand am Donnerstag, 03.12.2026, von 16:30 bis 17:15 Uhr statt. Sie richtete sich an eine Lehrperson der TBZ, die MAAS bis Ende des letzten Schuljahres im Unterricht eingesetzt hat. Auf eine Präsentation zu Programm, Architektur, Aufbau der YAML-Datei, Aufbau eines Befehls und Statusausgabe folgte der praktische Teil mit der [Schulungsseite](schulung/index.html) und ihrem Befehlsbaukasten. Am Ende standen Kontrollfragen. Die Schulungsunterlagen liegen im Repository: die [Instruktionsplanung](schulung/unterlagen/Benutzerinstruktionsplanung_Schulung_Lernumgebungen_V1.1.docx) mit Zielgruppe, Lernzielen, Ablauf und Lernerfolgskontrolle, die [Lernunterlage](schulung/unterlagen/Lernunterlage_Schulung_Lernumgebungen_V1.1.docx), die die Lehrperson vor der Schulung erhalten hat, und die [Präsentation](schulung/unterlagen/Schulung_Lernumgebungen_Efekan_Demirci_V1.3.pptx) mit Sprechernotizen.

Der Befehlsbaukasten setzt aus Aktion, Plattform, Definition und Name den passenden Befehl zusammen und nennt daneben die Befehle, die nach dem Anmelden zuerst ausgeführt werden.

Beide Experten waren vor Ort und haben Rückmeldung gegeben, Thanam Pangri schriftlich und Kuno Vogt mündlich. Die schriftlichen Rückmeldungen vermerken positiv das klare Programm, den Aufbau der YAML-Datei und besonders die Kontrollfragen am Ende. Ebenfalls positiv vermerkt ist, dass ich vor der Schulung nach den heutigen Schwierigkeiten der Anwender gefragt hatte. Genannt wurde das aktuell fehlerhafte Erstellen von VMs. Kuno Vogt beurteilte die Theorie als sehr gut und die Präsentation als gut. Die Lehrperson beurteilte die Anleitung als verständlich und nachvollziehbar und den Zugang als benutzerfreundlich. Auch sie schätzte, dass ich vorab nach ihren Schwierigkeiten gefragt hatte. Die Kontrollfragen habe ich mündlich gestellt. Die Rückmeldung der Lehrperson und meine Beobachtungen habe ich im Gespräch aufgenommen und von Hand notiert. Den freiwilligen Feedbackbogen hat sie nicht ausgefüllt, und ein ausgefüllter Beobachtungsbogen liegt nicht vor.

Die Kritik betrifft den Einstieg, das Tempo und das didaktische Vorgehen. Laut den schriftlichen Rückmeldungen war die Ausgangslage nicht erklärt: ob vorher etwas installiert werden muss, wo der Agent läuft und an welchem Ort die Arbeit beginnt. Für das Vormachen und Nachmachen sollte der Trainer eine eigene Maschine haben, und Fragen zum Vorgehen bei Problemen sollen als Fallbeispiel gestellt werden. Auf der Schulungsseite war der Zweck von `--parallel` ungenau erklärt. Kuno Vogt merkte an, dass ich die Präsentation zu schnell gehalten und zu wenig gewartet habe, wenn die Lehrperson etwas nicht wusste. Sie soll die Schritte in Ruhe selbst ausführen können. Die übrigen Fragen und Vorschläge stehen in der Tabelle.

Keine Rückmeldung meldet einen Fehler des Agenten. Am Code ändert sich deshalb nichts. Die Tabelle nennt zu den Rückmeldungen den Entscheid und die Begründung.

| Rückmeldung | Entscheid | Begründung |
| --- | --- | --- |
| Ausgangslage: Muss vorher etwas installiert werden, wo läuft der Agent, wo befinde ich mich und wo starte ich | Umgesetzt | Die Schulungsseite beginnt mit dem Abschnitt «Ausgangslage». Er nennt den eingerichteten Agentenhost, die Voraussetzungen auf dem eigenen Gerät und die drei Orte, an denen gearbeitet wird. |
| Wurde die Beispieldefinition im Vorfeld angesehen | Umgesetzt | Der Schritt «Erstellen» der Schulungsseite zeigt zuerst die Definition und nennt, was sie festlegt. |
| Warum hat die Definition keinen Schalter | Umgesetzt | Der Schritt «Erstellen» erklärt, warum die Definition ohne Schalter steht und warum `status`, `reset` und `delete` sie nicht mehr brauchen. |
| Zweck und Vorteil von `--parallel` sind auf der Schulungsseite ungenau erklärt | Umgesetzt | Der Abschnitt zu den Gruppen beschreibt das Erstellen nacheinander und gleichzeitig und nennt den Nutzen. |
| Wo steht die Kennung eines unterbrochenen Auftrags | Umgesetzt | Der Abschnitt «Wenn etwas nicht klappt» nennt die Zeile «Auftrag» von `status --name` und das Vorgehen bei einer Gruppe. |
| Vormachen und Nachmachen: Der Trainer sollte eine eigene Maschine haben | Übernommen | Gilt für künftige Schulungen: Trainer und Lehrperson arbeiten an je einem Gerät. Der Trainer macht einen Schritt vor, die Lehrperson macht ihn nach. |
| Bei Problemen nicht direkt fragen, sondern ein Fallbeispiel schildern und einen Hinweis geben | Übernommen | Gilt für künftige Schulungen: Fragen zum Vorgehen bei Problemen werden als Fallbeispiel gestellt. |
| Tempo: Präsentation zu schnell, zu wenig gewartet, wenn die Lehrperson etwas nicht wusste | Übernommen | Gilt für künftige Schulungen: langsameres Tempo, und die Lehrperson führt die Schritte in Ruhe selbst aus. |
| Benannte Option für die Definition, abgeleitet aus der Frage zum Schalter | Zurückgestellt | Die Option wäre eine Änderung der Kommandozeile nach dem Scope-Freeze. |
| Logdatei für unterbrochene Aufträge | Zurückgestellt | Auftrag und Zustand stehen in SQLite und sind mit `status --name` lesbar. Vorgänge auf der Plattform zeigen deren eigene Werkzeuge, auf KubeVirt `kubectl`. Eine Logdatei des Agenten wäre eine Codeänderung nach dem Scope-Freeze. |
| Definitionen zentral für die Module bereitstellen | Zurückgestellt | Der Punkt gehört zur Überführung in den Betrieb und nicht zum PoC. |
| Wo wird die Schulungsseite mit dem Befehlsbaukasten final betrieben | Zurückgestellt | Der Betriebsort gehört zur Überführung in den Betrieb und nicht zum PoC. |

![Schulungsseite mit dem Abschnitt Ausgangslage und der Navigationsleiste](bilder/screenshots/schulung-ausgangslage.png)

<small id="abb-30"><em>Abbildung 30: Abschnitt Ausgangslage der Schulungsseite nach dem Schulungsfeedback</em></small>

![Schulungsseite mit Befehlsbaukasten aus Aktion, Plattform, Definition, Name und Anzahl](bilder/screenshots/schulung-baukasten.png)

<small id="abb-31"><em>Abbildung 31: Befehlsbaukasten der Schulungsseite</em></small>

US35 ist damit von einer optionalen Einführung zu einer verbindlichen Schulung mit Feedbackauswertung geworden. Die ursprüngliche Schätzung von 3 SP für US35 bleibt als Planstand bestehen. Den ergänzten Aufwand habe ich nicht neu bewertet.

Zurück zu [Schulung](#24-schulung)

##### Sprint 3 Retrospektive

![Starfish-Retrospektive zu Sprint 3](bilder/projektmanagement/sprint3-retrospektive.png)

<small id="abb-32"><em>Abbildung 32: Starfish-Retrospektive zu Sprint 3</em></small>

###### Was gut funktioniert hat

Das gemeinsame Messprotokoll für KubeVirt und AWS, das ich mir in der zweiten Retrospektive vorgenommen hatte, hat sich bewährt. Die formalen Serien auf beiden Plattformen und die Wiederholung der LernMAAS-Basisserie liefen an einem Wochenende durch, und die Auswertung stand ohne Nacharbeit in den Terminalausgaben bereit. Der Scope-Freeze hat gehalten.

###### Was schwierig war

Der Sprint war mit fünf Wochen der längste und mit Messserien, Schulung, Bewertung und Abschluss der Dokumentation zugleich der dichteste. Weil ich meine Arbeitsstunden nicht erfasst habe, musste ich den Aufwand für die wirtschaftliche Betrachtung rückblickend schätzen. Die befristeten Zugangsdaten des Learner Labs liefen mehrfach ab und haben Messungen und Nachkontrollen auf AWS unterbrochen.

###### Was ich mitnehme

Sprint 3 war der Sprint mit dem wenigsten Code und der meisten Arbeit. Messen, schulen und schreiben hat mehr Zeit gebraucht als bauen. Das plane ich beim nächsten Projekt von Anfang an so ein.

Die Schulung hat mir am meisten gebracht. Eine Lehrperson und die beiden Experten haben in 45 Minuten mehr Schwachstellen in der Bedienung gefunden als ich in den Wochen davor selbst. Beim nächsten Mal hole ich solche Rückmeldungen früher ein, nicht erst im letzten Sprint.

##### Sprint 3 Review mit den Experten

**Termin:** Mittwoch, 16.12.2026, 15:00 Uhr, vor Ort, gemeinsam mit Kuno Vogt und Thanam Pangri.

Im dritten Review stellte ich den Zeitplan, den Stand von Sprint 3, die sechs formalen Läufe, den Vergleich mit LernMAAS, die Bewertung der MCP-Anbindung, die wirtschaftliche Betrachtung, die Schulung, die Zielerreichung und die Retrospektive vor. Danach bat ich die Experten, meine Einteilung zur Übertragbarkeit zu beurteilen, und wir besprachen meinen Entwurf der Zuständigkeiten nach RASCI.

Kuno Vogt beurteilte die Arbeit aus seiner Sicht als inhaltlich und technisch abgeschlossen. Thanam Pangri nahm die Präsentation und meine Erklärungen als souverän und fachlich kompetent wahr. Positiv hob er den Zeitplan, die Zielsetzungen, die Darstellung der Ergebnisse, die Nachvollziehbarkeit des Nutzens, die Vereinfachung der Bedienung und die Erkenntnisse aus der Schulung hervor. Wegen des Zeitdrucks präsentierte ich teilweise zu zügig, und zu Beginn fehlte ihm eine einfache Übersicht, was ein Agent und was ein Lauf ist und wie die Bestandteile zusammenhängen. Die Experten hinterfragten zudem meine Projektplanung und Priorisierung. Anlass war meine Retrospektive, in der ich zu viele Aufgaben im letzten Sprint genannt hatte. Mit der verbindlichen Schulung war zusätzlicher Aufwand entstanden, auf den ich mit einer angepassten Planung hätte reagieren müssen.

###### Rückmeldungen und Vereinbarungen

| Thema | Ergebnis der Besprechung |
| --- | --- |
| Übertragbarkeit | Ich hatte erwartet, dass die Experten meine Einteilung abschliessend beurteilen. Geklärt wurde, dass die fachliche Beurteilung meine Aufgabe als Diplomand ist und der Entscheid über eine spätere Verwendung danach bei der TBZ liegt. Erwartet wird meine persönliche fachliche Einschätzung, wie die TBZ die Ergebnisse künftig nutzen könnte, mit einem nachvollziehbaren Ausblick. |
| Abgrenzung | Die Diplomarbeit und ein künftiges Projekt zur produktiven Einführung sind klar zu trennen. Die Beschaffung neuer Server und Netzwerkkomponenten und der Aufbau einer vollständigen produktiven Infrastruktur gehören nicht zum Auftrag. |
| Zentrales Repository | Thanam Pangri schlug für die Weiterverwendung ein zentrales Repository der Schule vor, mit dem geprüften Stand als gemeinsamer Basis in `main` und separaten Branches für die Anpassungen der Unterrichtsmodule. Der Vorschlag betrifft die Zeit nach der Diplomarbeit. |
| AWS-Konten | Die AWS-Konten und ihre Konfiguration können sich von Lehrperson zu Lehrperson unterscheiden. Das ist bei der Übertragbarkeit zu berücksichtigen. |
| Weitere Bearbeitung | Für die weitere Bearbeitung nach der Diplomarbeit wurden mögliche Personen und Entlastungsstunden genannt. Verbindliche Stunden, eine Abgeltung oder eine Betriebsverantwortung leite ich daraus nicht ab. |
| Wirtschaftliche Betrachtung | Beide Experten beurteilten den kalkulatorischen Stundensatz von CHF 100 als zu tief und empfahlen für eine nachvollziehbare Grobschätzung einen Ansatz von CHF 150 bis 180 je Stunde. |
| Zuständigkeiten | Die RASCI-Zuordnung ist als mein eigener Vorschlag im Rahmen der Diplomarbeit zu verstehen und legt für die TBZ nichts fest. |
| Kolloquium und Prüfung | Das Kolloquium ist eine eigenständige Präsentation der gesamten Arbeit und darf keine Kenntnisse aus den Zwischenpräsentationen voraussetzen. Es deckt Ausgangslage, Problemstellung, Zielsetzungen, Projektmethodik und Vorgehen, Architektur und Umsetzung, Untersuchungen und Messmethodik, Ergebnisse und Bewertung, Wirtschaftlichkeit, Erkenntnisse und Reflexion sowie Übertragbarkeit und Zukunftsperspektiven ab. Die mündliche Prüfung kann die ganze Arbeit, die Zwischenpräsentationen, das Kolloquium und weitere fachliche Zusammenhänge umfassen. |

###### Umsetzung der Rückmeldungen

Die Tabelle ordnet den Rückmeldungen meine Massnahmen zu.

| Rückmeldung | Meine Massnahme |
| --- | --- |
| Eigene Beurteilung der Übertragbarkeit | Einteilung der Bestandteile in vier Stufen, getrennt nach Nachweis und eigener Einschätzung, mit einer Empfehlung zu MCP |
| Ausblick | Einschätzung, wie die TBZ die Ergebnisse nutzen könnte, mit der Empfehlung einer begrenzten Erprobung nach der Diplomarbeit und nach Priorität geordneten Erweiterungen |
| Zentrales Repository und AWS-Konten | Vorschlag mit gekennzeichnetem Abgabestand, `main` als Basis, einem Branch je Modul und lokaler AWS-Konfiguration je Lehrperson, einschliesslich der Nachteile auseinanderlaufender Branches |
| Stundensatz | Neue Rechnung mit CHF 150 und 180, getrennt nach geleisteter Arbeit, einmaligem Aufwand zur Übernahme und Nutzung und laufenden Kosten als Szenario, ohne Infrastruktur |
| RASCI als eigener Vorschlag | Zuordnung für Übergabe und Weiterverwendung der Lösung mit genau einer Gesamtverantwortung je Aufgabe, einer Begründung je Aufgabe und einem Vorschlag zu den Diskussionspunkten des Entwurfs |
| Einführende Übersicht | Begriffe und eine Abbildung zum Zusammenspiel der Bestandteile am Anfang der Dokumentation |
| Projektplanung | Selbstkritische Reflexion, wie ich auf den Mehraufwand der Schulung mit neuer Schätzung, Priorisierung und dem Zurückstellen weniger wichtiger Arbeiten hätte reagieren müssen |
| Tempo und Kolloquium | Das Kolloquium baue ich nach der Abgabe als eigenständige Präsentation der gesamten Arbeit neu auf, beginnend mit einer einfachen Übersicht und mit Zeitreserve für Rückfragen. |

Mit der Abgabe ist auch US36 mit Management Summary und ehrenwörtlicher Erklärung abgeschlossen.

Zurück zu [Verlauf der drei Sprints](#23-verlauf-der-drei-sprints) oder [Projektstand und Berichte](#25-projektstand-und-berichte)

### Risiken im Detail

| ID | Risiko | EW | AW | Wert | Behandlung und Auslöser | Stand |
| --- | --- | ---: | ---: | ---: | --- | --- |
| R01 | Technische Komplexität von Agent, MCP und zwei Plattformen | 4 | 4 | 16 | Frühe Durchstiche und kleine Umsetzungsschritte. Nach zwei blockierten Arbeitseinheiten Alternativweg prüfen; überzogene Schätzungen machen die Blockade sichtbar. | Nicht eingetreten |
| R02 | Cloud-Berechtigungen, Quotas und Kosten | 3 | 3 | 9 | Einzel-VM-Smoke-Test bestanden, Budgetwarnungen bei USD 25 und USD 40 eingerichtet. Ressourcen nach jedem Test abbauen; Quota-Fehler und Kostenstand beobachten. | Nicht eingetreten |
| R03 | Umfang überschreitet die verfügbare Zeit | 4 | 5 | 20 | Kernumfang priorisieren, optionale Ausarbeitung zuerst kürzen. Scope-Freeze am 04.12.2026 umgesetzt; verschobene Zwischenziele früh mit den Experten besprechen. | Eingetreten |
| R04 | Netzwerk und Berechtigungen für den Zugang zu den Zielsystemen | 1 | 3 | 3 | Im Auftragsblatt als mittleres Risiko geführt, in der ersten Bewertung dieser Dokumentation mit dem Wert 8. Fernzugang, Clusterzugang und AWS-Konto wurden vor Sprint 1 verifiziert; ein späterer Ausfall des Zugangs wird unter R11 behandelt. | Entschärft vor Sprint 1 |
| R05 | Restressourcen oder Abweichung zwischen gespeichertem und tatsächlichem Zustand | 3 | 3 | 9 | Ressourcen-IDs nach jedem Erstellungsschritt speichern und Endzustände abfragen. Ein verbliebener Datenträger oder ein unvollständiger Abbau führt zum Fehler. | Nicht eingetreten |
| R06 | Ausfall des lokalen Hosts | 2 | 3 | 6 | Konfiguration sichern. `kvcontrol` ist als Ersatz vorgesehen und wird vor einem tatsächlichen Einsatz mit einem eigenen Referenzlauf geprüft. | Nicht eingetreten |
| R07 | Reviewtermine kommen nicht rechtzeitig zustande oder fallen aus | 2 | 3 | 6 | Alle drei Reviews fanden statt. Bei einem Ausfall zeitnah einen Ersatz abstimmen und Auswirkungen auf Rückmeldungen und nächste Schritte prüfen. | Nicht eingetreten |
| R08 | Dokumentation läuft der Umsetzung hinterher | 3 | 4 | 12 | Änderungen zusammen mit der betroffenen Story dokumentieren. Vor jedem Review aktuellen Stand, alte Aussagen und Nachweislinks abgleichen. | Nicht eingetreten |
| R09 | Änderungen im MCP-Umfeld | 3 | 3 | 9 | Verwendete Versionen festschreiben und Adaptervertrag klein halten. Inkompatible Änderungen zuerst im isolierten Test prüfen. | Nicht eingetreten |
| R10 | Weniger Zeit durch Krankheit oder berufliche Engpässe | 3 | 4 | 12 | Wochenkapazität prüfen. Wenn zwei Wochen lang wesentliche Sprintaufgaben nicht vorankommen, Planung und optionale Ausarbeitung prüfen und den Firmenexperten informieren. | Nicht eingetreten |
| R11 | Remote-Zugang fällt nach Neustart oder Netzwerkänderung aus | 3 | 4 | 12 | Adressierung und DHCP-Zuordnung abstimmen. Vor Änderungen Konfiguration sichern; anschliessend WireGuard, SSH und Clusterzugang prüfen. | Nicht eingetreten |

Zurück zu [Risiken und Änderungen](#26-risiken-und-anderungen)

### Zuständigkeiten nach RASCI

In der Tabelle steht HF für die HF-Leitung, ID für den Informatikdienst, WB für die ausführenden Personen der Weiterbildung, LP für die Lehrpersonen und EF für mich als Diplomanden. R führt die Aufgabe aus, A trägt die Gesamtverantwortung, S unterstützt mit eigener Arbeit, C wird vorher angehört und I wird informiert. Jede Aufgabe hat genau ein A, und die Spalte Bemerkung begründet die Zuordnung, nennt bei den Diskussionspunkten des Entwurfs meinen Vorschlag und hält fest, was die TBZ noch klären müsste.

<div class="rasci" markdown>

| Nr. | Aufgabe | HF | ID | WB | LP | EF | Bemerkung |
| ---: | --- | :---: | :---: | :---: | :---: | :---: | --- |
| | **Übergabe und Entscheid** | | | | | | |
| 1 | Proof of Concept und Unterlagen übergeben | A | I | C | | R | Ich übergebe Code, Dokumentation, Runbook und Schulungsunterlagen im Abgabestand an die HF-Leitung. Damit endet meine Rolle. |
| 2 | Über die Weiterverwendung entscheiden | R, A | C | C | I | | Im Entwurf zur Diskussion gestellt. Der Entscheid liegt bei der TBZ, wie im dritten Review festgehalten, mein Vorschlag ist die HF-Leitung. Ohne positiven Entscheid enden die Zuständigkeiten mit der Übergabe. |
| | **Vorbereitung nach einem positiven Entscheid** | | | | | | |
| 3 | Zentrales Repository bereitstellen | A | C | R | I | | Vorschlag von Thanam Pangri aus dem dritten Review. Übernommen wird der gekennzeichnete Abgabestand, die Regeln stehen beim zentralen Schulrepository. |
| 4 | Zugänge und Schlüssel für die Zielplattform verwalten | R, A | C | S | I | | Im Entwurf zur Diskussion gestellt. Vergabe, Freigabe und Entzug liegen bei der HF-Leitung, der Informatikdienst wird bei Netzzugang und Fernzugriff einbezogen. Im Proof of Concept gibt es nur ein Schlüsselpaar. |
| 5 | AWS-Konto und Berechtigungen je Lehrperson einrichten | A | | S | R | | Konten und Konfiguration können sich je Lehrperson unterscheiden, wie im dritten Review festgehalten. Die Konfiguration bleibt lokal ausserhalb des Repositorys. Zu klären ist, welche Kontoart die TBZ zulässt. |
| 6 | Vorgaben zu Datenschutz und Zugangsdaten festlegen | R, A | C | C | I | | Im Entwurf zur Diskussion gestellt. Lernumgebungen sollen keine Personendaten enthalten, Zugangsdaten und Schlüssel bleiben ausserhalb der Umgebungen. Zu klären ist, wer die Vorgaben für die Abteilungen macht. |
| 7 | Lernprofile der Module anpassen | A | | R | C | | Die Lehrpersonen melden den Bedarf ihres Moduls, die Profile werden zentral im Repository gepflegt. |
| 8 | Adapter auf der Zielplattform technisch prüfen | A | S | R | | | Schnittstelle zum Plattformbetrieb. Die Wartung der Plattform selbst war im Entwurf zur Diskussion gestellt und gehört zu ihrem Betrieb. Nach Updates von Kubernetes oder KubeVirt ist die Prüfung zu wiederholen. |
| 9 | Lehrpersonen schulen und einführen | A | | R | C | | Grundlage sind die Unterlagen der Schulung vom 03.12.2026 und die Rückmeldungen daraus. |
| | **Erprobung und Nutzung im Unterricht** | | | | | | |
| 10 | Lösung auf der Zielplattform erproben und protokollieren | A | C | R | S | | Begrenzte Erprobung mit einer Lehrperson und einem Modul, wie im Ausblick empfohlen. Protokolliert werden Zeitaufwand, Support, Eingriffe und AWS-Kosten. |
| 11 | Lernumgebungen erstellen, zurücksetzen und abbauen | A | | S | R | | Die Lehrperson bedient den Agenten selbst, die Personen der Weiterbildung helfen bei Problemen. Zu klären ist, ob alle oder nur geschulte Lehrpersonen bedienen. |
| 12 | Nutzungskosten kontrollieren und Ressourcen abbauen | A | | S | R | | Die Lehrperson baut ihre Lernumgebungen nach dem Einsatz ab. Am Semesterende wird auf Reste in der Plattform und im AWS-Konto geprüft, mit Budget und Warnschwellen wie im Proof of Concept. |
| 13 | Technischen Support leisten | A | S | R | I | | Im Entwurf zur Diskussion gestellt. Erste Anlaufstelle sind die Personen der Weiterbildung, Netzstörungen gehen an den Informatikdienst. Zu klären sind Reaktionszeiten, Erreichbarkeit vor dem Unterricht und Eskalationsweg. |
| 14 | Didaktischen Support leisten | A | | R | I | | Im Entwurf zur Diskussion gestellt, als Ergänzung von Kuno Vogt. Jede Abteilung trägt ihn für ihre Lehrpersonen. Zu klären ist, ob der pädagogische ICT-Support (PICTS) einbezogen wird. |
| 15 | Erprobung auswerten und Entscheid vorbereiten | A | C | R | C | | Grundlage für den Entscheid über eine Einführung. Die Zielwerte werden vor der Erprobung festgelegt. |
| | **Pflege und Weiterentwicklung** | | | | | | |
| 16 | Modulbranches verwalten und Änderungen freigeben | A | | R | C | | Änderungen kommen über Pull Requests mit den automatisierten Tests. Freigeben würde eine benannte Person der Weiterbildung. |
| 17 | Dokumentation, Runbook und Schulungsunterlagen nachführen | A | | R | C | | Nach jeder Wartungsrunde und jeder Änderung an den Profilen. |
| 18 | Agent und Adapter pflegen und weiterentwickeln | A | C | R | C | | Im Entwurf zur Diskussion gestellt. Die HF-Leitung priorisiert fachlich, Hardware und Netz bleiben beim Informatikdienst. Ohne benannte Person für die Pflege des Codes bleibt der Agent ein Proof of Concept. |

</div>

Zurück zu [Schulrepository und Zuständigkeiten](#63-schulrepository-und-zustandigkeiten)

### Bildnachweise zum AWS-Lauf

Den Ablauf mit create, status und delete auf AWS habe ich mit der Laufkennung `aws-demo-01` wiederholt und dabei die AWS-Konsole aufgenommen. Der Agent bestätigte Security Group, EC2-Instanz, Netzwerkschnittstelle und EBS-Datenträger und meldete die HTTP-Bereitschaft nach weniger als einer Minute. Die Konsole zeigt die laufende Instanz, die vom Agenten gesetzten Tags und die Security Group mit je einer Regel für TCP 8080 und TCP 22 auf die Agentenadresse. Nach delete steht die Instanz auf `terminated`, Security Group und Datenträger sind entfernt. Öffentliche Adressen und die Konto-ID sind in den Bildern abgedeckt.

![Terminal mit python -m agent create für aws-demo-01 auf AWS: bestätigte Ressourcen und HTTP-Bereitschaft, Adresse abgedeckt](bilder/terminal/terminal-aws-demo-create.png)

<small id="abb-33"><em>Abbildung 33: Erstellung der Lernumgebung aws-demo-01 auf AWS</em></small>

![EC2-Konsole mit der laufenden Instanz aws-demo-01 vom Typ t3.small in us-east-1a, Adressen abgedeckt](bilder/screenshots/aws-konsole-instanz-laufend.png)

<small id="abb-34"><em>Abbildung 34: Laufende Instanz aws-demo-01 in der EC2-Konsole</em></small>

![EC2-Konsole mit den Tags der Instanz: Name, RunId, LaunchConfig, ManagedBy, OperationId und ModelHash](bilder/screenshots/aws-konsole-instanz-tags.png)

<small id="abb-35"><em>Abbildung 35: Vom Agenten gesetzte Tags der Instanz</em></small>

![EC2-Konsole mit der Security Group des Laufs und zwei Eingangsregeln für TCP 8080 und TCP 22, Quelladresse und Konto abgedeckt](bilder/screenshots/aws-konsole-security-group.png)

<small id="abb-36"><em>Abbildung 36: Security Group des Laufs mit den zwei Eingangsregeln</em></small>

![Terminal mit python -m agent delete --name aws-demo-01: schrittweise Bestätigung der Entfernung bis Lernumgebung vollständig entfernt](bilder/terminal/terminal-aws-demo-delete.png)

<small id="abb-37"><em>Abbildung 37: Abbau der Lernumgebung aws-demo-01</em></small>

![EC2-Konsole mit der Instanz aws-demo-01 im Zustand Terminated ohne Adressen](bilder/screenshots/aws-konsole-instanz-terminated.png)

<small id="abb-38"><em>Abbildung 38: Instanz aws-demo-01 nach dem Abbau im Zustand terminated</em></small>

Zurück zu [Funktionsprüfungen auf KubeVirt und AWS](#56-funktionsprufungen-auf-kubevirt-und-aws)

### Vorversuche

Die ersten Versuche dienten dazu, Ablauf und Fehlerfälle zu verstehen. Daraus habe ich die spätere Referenzdefinition und die gemeinsamen Messgrenzen entwickelt.

| Versuch | Beobachtung | Verwendung in der Arbeit |
| --- | --- | --- |
| LernMAAS `lernmaas-00` | 569 s bis `Deployed`; der HTTP-Prüfung fehlt ein Zeitstempel | Grundlage für die beobachteten Bedienhandlungen und den getrennten Abbau |
| LernMAAS `mess01` | 673 s bis `Deployed`, HTTP-Erfolg nach 797 s geprüft | Zeigt, weshalb `Deployed` und Dienstbereitschaft unterschiedliche Endpunkte sind |
| LernMAAS `parallel01` | Eine von zwei Maschinen angelegt, I/O-Fehler auf `cloud-au-36` | Grundlage für die Erfassung und Bereinigung von Teilressourcen |
| KubeVirt `testlauf-01` | Laufende VM und HTTP-Antwort | Erster Machbarkeitsversuch vor dem vollständigen Referenzlauf |

Diese Protokolle enthalten keine vergleichbare Serie mit vollständigen Zeit- und Bedienmessungen. Insbesondere ist die spätere einzelne HTTP-Prüfung bei `mess01` kein genauer Zeitpunkt der ersten Dienstbereitschaft. Der Parallelversuch enthält zudem keinen abschliessenden Bereinigungsnachweis. Die Originalprotokolle bleiben im [Nachweisverzeichnis](#nachweise-und-aussagegrenzen) erreichbar, für die Vergleichsbasis werden die drei LernMAAS-Basisläufe verwendet.

Der KubeVirt-Referenzlauf und der AWS-Smoke-Test belegen die technische Machbarkeit, der LernMAAS-Vorversuch bereitete die Messung vor. Die Ergebnisse werden entsprechend diesem Zweck verwendet und nicht mit den formalen Serien verrechnet.

#### KubeVirt-Referenzlauf

Der Lauf `kv-ref-20260922-01` auf `dl380-01` bestätigte die manuelle Erstellung und Entfernung der Referenzumgebung. VM, HTTP-Dienst und SSH funktionierten.

| Merkmal | Konfiguration |
| --- | --- |
| Plattform | MicroK8s v1.35.6 mit KubeVirt und CDI, Einzelknoten `dl380-01` |
| Definition | [Manifest](messungen/laeufe/kv-ref-20260922-01/manifest.yaml), eigener Namespace `da-kv-ref-20260922-01` |
| VM | 2 vCPU, 2 GiB RAM, 12 GiB Datenträger; Ubuntu 24.04 amd64, Build `20260911` |
| Endpunkte | NodePort 31946 für HTTP und 30526 für SSH, geprüft vom Clusterhost |
| Speicher | `microk8s-hostpath`, `WaitForFirstConsumer`, Reclaim-Policy `Delete` |

| Prüfung | Ergebnis |
| --- | --- |
| Erstellung und HTTP | HTTP 200 mit `lernumgebung bereit`, 302,922 s ab Startmarker |
| Plattformstatus | VM und VMI `Running/Ready`, DataVolume erfolgreich, PVC gebunden |
| SSH | Anmeldung erfolgreich, Dienst aktiv und Gastdatenträger geprüft |
| Namespace-Abbau | Namespace entfernt, Test-PV zunächst noch `Released` |
| Storage-Nachkontrolle | PV und zugeordnetes Datenverzeichnis entfernt |

Der Speicherabschluss wurde rund 163 Sekunden nach Abbaustart festgestellt. Als beobachtete Aufbaudauer gelten die rund 303 Sekunden ab Startmarker. Bedienzeit, Handlungszahl, Zugriff vom Laptop und Reset wurden in diesem Referenzlauf nicht gemessen. Der Lauf lief noch mit Software-Emulation, seine Dauer ist mit den formalen Serien nicht vergleichbar.

Belege: [HTTP](messungen/laeufe/kv-ref-20260922-01/http-create.jsonl), [SSH](messungen/laeufe/kv-ref-20260922-01/ssh-pruefung.txt), [Ressourceninventar](messungen/laeufe/kv-ref-20260922-01/inventar-vor-abbau.json), [PV-Zuordnung](messungen/laeufe/kv-ref-20260922-01/pv-vor-abbau.json), [Abbau](messungen/laeufe/kv-ref-20260922-01/abbau.txt) und [Storage-Nachkontrolle](messungen/laeufe/kv-ref-20260922-01/storage-nachkontrolle.txt).

#### LernMAAS-Vorversuch

Mit `lernmaas-20260930-01` habe ich die gemeinsame Referenz auf LernMAAS erprobt, mit 2 vCPU, 2048 MiB RAM und 13 GB Datenträger unter Ubuntu 24.04. Bis zur HTTP-Bereitschaft vergingen rund 652 Sekunden, also knapp elf Minuten. Nach dem Abbau waren Maschine und Pool entfernt.

Der Versuch zeigte zwei Probleme für die geplante Serie. Im Deployment-Dialog wurde eine verkürzte Cloud-init-Vorlage verwendet, wodurch der Dienst als root lief, und bei SSH wurde der Laptop-Schlüssel abgewiesen. Für die Basisserie habe ich deshalb die vollständige Cloud-init-Datei und den passenden öffentlichen Schlüssel festgeschrieben. Die [nachträglich rekonstruierte Eingabe](messungen/laeufe/lernmaas-basis-20260930/lauf-01/cloud-init-verwendet-rekonstruiert.yaml) ist als Rekonstruktion bezeichnet. Wegen der abweichenden Eingabe bleibt der Lauf ein Vorversuch.

Belege: [Referenzprofil](messungen/laeufe/lernmaas-basis-20260930/config-referenz.yaml), [Erstellungsskript](messungen/laeufe/lernmaas-basis-20260930/createvms-original.sh), [Abbildstand](messungen/laeufe/lernmaas-basis-20260930/ubuntu-noble-ga24.04.json), [HTTP](messungen/laeufe/lernmaas-basis-20260930/lauf-01/http-create.jsonl), [SSH](messungen/laeufe/lernmaas-basis-20260930/lauf-01/ssh-pruefung-02.txt), [ausgelesener Dienst](messungen/laeufe/lernmaas-basis-20260930/lauf-01/testdienst-tatsaechlich.txt), [Maschinen nach Abbau](messungen/laeufe/lernmaas-basis-20260930/lauf-01/maschinen-abschluss.json) und [Pools nach Abbau](messungen/laeufe/lernmaas-basis-20260930/lauf-01/pools-abschluss.json). Die [Aufbereitung](messungen/laeufe/lernmaas-basis-20260930/aufbereitung.json) dokumentiert das Entfernen privater Zoneninhalte aus den öffentlichen Inventaren.

#### AWS-Smoke-Test

**Zweck:** Früher Machbarkeitsnachweis für US14 und US15. Geprüft wurden eine einzelne Referenz-VM, SSH, der erwartete HTTP-Inhalt und der Abbau. Agent, MCP und Reset waren nicht Bestandteil dieses Tests.

| Merkmal | Verwendete Konfiguration |
| --- | --- |
| Plattform | AWS Academy Learner Lab, `us-east-1`, Availability Zone `us-east-1a` |
| VM | `t3.small`, zwei vCPU und 2048 MiB zugewiesener RAM; im Gast 1905 MiB sichtbar |
| Betriebssystem | Ubuntu 24.04.5 LTS; AMI `ami-0fa5967347d08d2df`, Canonical-Abbild |
| Speicher | 12 GiB EBS `gp3`, automatische Löschung bei Terminierung aktiviert |
| Netzwerk | Vorhandene Default-VPC, Subnetz und Internet-Gateway; automatische öffentliche IPv4-Adresse, keine Elastic IP angelegt |
| Zugang und Dienst | Benutzer `ubuntu`, Schlüsselpaar `vockey`; HTTP auf Port 8080, Inhalt `lernumgebung bereit` |

Die [Cloud-init-Konfiguration](messungen/laeufe/aws-smoke-20261013/cloud-init-aws.yaml) übernimmt HTML-Datei, systemd-Unit und Dienststart unverändert aus der LernMAAS-Basisserie. Der SSH-Zugang verwendet den Ubuntu-Standardbenutzer und den AWS-Schlüssel. Der Dienst läuft auf beiden Plattformen als `nobody:nogroup`; Paketaktualisierungen sind deaktiviert. Die Abbildwege und Infrastruktur unterscheiden sich weiterhin.

| Prüfung | Ergebnis |
| --- | --- |
| Aufbau bis HTTP-Bereitschaft | 27,634 s; HTTP 200 und erwarteter Inhalt |
| SSH und Gast | Ubuntu, CPU-Zahl, Datenträger und Dienst geprüft; Cloud-init ohne Fehler abgeschlossen |
| Vollständiger Abbau | 30,656 s bis zur abschliessenden Nachkontrolle |

Beim SSH-Zugriff hatte sich nach einem Wechsel des Lab-Terminals dessen öffentliche Quelladresse geändert. Die Verbindung gelang erst, nachdem ich die Regel der Security Group angepasst hatte. Die eingehenden Ports 22 und 8080 blieben auf die jeweilige einzelne Quelladresse beschränkt.

**Ressourcenabschluss**

Bei der Nachkontrolle war die Instanz beendet, und die ID-Abfragen nach EBS-Datenträger, Netzwerkinterface und eigener Security Group lieferten keinen Treffer. VPC, Subnetz, Internet-Gateway und Schlüsselpaar gehörten zur vorhandenen Lab-Basis und blieben bestehen. Für den Nachweistransfer wurde anschliessend ein privater S3-Bucket verwendet. Nach dem Download wurde der Bucket gelöscht. Diese spätere Bestätigung ergänzt die im Laufarchiv enthaltenen API-Abfragen des VM-Abbaus.

**Einordnung und Nachweise**

Das [HTTP-Protokoll](messungen/laeufe/aws-smoke-20261013/http-create.jsonl), die [SSH-Prüfung](messungen/laeufe/aws-smoke-20261013/ssh-pruefung.txt), das [Instanzinventar](messungen/laeufe/aws-smoke-20261013/instanz-vor-abbau.json), die [Datenträgerprüfung](messungen/laeufe/aws-smoke-20261013/datentraeger-pruefung.json) und das [Abbauergebnis](messungen/laeufe/aws-smoke-20261013/abbau-ergebnis.json) belegen den Ablauf.

HTTP wurde alle fünf Sekunden geprüft, und der Startmarker hat Sekundenauflösung. Bedienzeit und Handlungszahl wurden nicht erfasst. Der Test enthält direkte CLI-Bedienung und einen korrigierenden Eingriff bei SSH, und Reset wurde nicht geprüft. Er bestätigt die Machbarkeit in der Cloud, zählt aber nicht zur formalen PoC-Serie. Die [damalige Budgetaufnahme](messungen/laeufe/aws-smoke-20261013/budget-nach-test.txt) wird durch den späteren Kostenstand bei der Auswahl der Public-Cloud-Plattform ergänzt.

Zurück zu [IST-Analyse der heutigen Bereitstellung](#32-ist-analyse-der-heutigen-bereitstellung) oder [Referenz-Lernumgebung auf KubeVirt](#42-referenz-lernumgebung-auf-kubevirt)

### Messprotokollvorlage

Jeder Lauf wird nach derselben Vorlage protokolliert, damit sich die Läufe später Zeile für Zeile vergleichen lassen. Fehlende Daten werden als fehlend gekennzeichnet, und die Ressourcen vor und nach einem Reset werden getrennt zugeordnet. Ein Laufprotokoll enthält folgende Angaben:

| Bereich | Inhalt |
| --- | --- |
| Zuordnung | Laufkennung, Plattform, Datum, Person, Serien- und Versuchsnummer |
| Eingaben und Umgebung | Git-Commit, YAML-Definition, Cloud-init, Abbild-ID oder datierte URL, Host beziehungsweise Region und tatsächliche Kapazitäten |
| Ausgangsbestand | Vorbereiteter Zugang, bestehende Basisressourcen und freie Testumgebung |
| Zeitmessung | Startmarker, erste Readiness, Resetbeginn, bestätigter interner Abbau, zweite Readiness, endgültiger Abbaustart und abgeschlossene Nachkontrolle |
| Prüfparameter | Endpunkt, Pollingintervall, Anfrage-Timeout und Gesamtgrenzen |
| Bedienaufwand | Aktive Zeit und Handlungszahl je Phase sowie zusätzliche Fehlerkorrekturen |
| Ressourcenabschluss | Ressourcentyp, ID, Abhängigkeiten und Endzustand für beide Erstellungen; bekannte Restressourcen bei Fehlern |
| Ergebnis | Erfolg oder Fehler, Abweichungen, Kosten soweit verfügbar und Verweise auf die Rohprotokolle |

Zurück zu [IST-Analyse der heutigen Bereitstellung](#32-ist-analyse-der-heutigen-bereitstellung)

## Verzeichnisse

### Glossar

| Begriff | Bedeutung |
| --- | --- |
| Adapter | Eigenes Programm je Plattform, das die Aufträge des Agenten in Aufrufe von KubeVirt oder AWS übersetzt und über MCP angebunden ist |
| ADR | Architectural Decision Record; hält Kontext, Entscheid, Alternativen und Folgen einer Architekturentscheidung fest |
| Agent | In dieser Arbeit ein Programm, das Operationen anhand festgelegter Regeln und gespeicherter Zustände steuert |
| CDI | Containerized Data Importer; unterstützt unter anderem den Import eines VM-Abbilds in den Kubernetes-Speicher |
| cloud-init | Erstkonfiguration einer Maschine beim ersten Start, beispielsweise für SSH-Schlüssel und Dienststart |
| DataVolume | Von CDI verwendetes Objekt zur Verwaltung der Befüllung eines Volumes |
| KubeVirt | Kubernetes-Erweiterung für den Betrieb virtueller Maschinen als Kubernetes-Ressourcen |
| Lauf | Eine Lernumgebung von der Erstellung bis zum Abbau unter einer Laufkennung. Ein formaler Lauf umfasst in dieser Arbeit Erstellung, Prüfung, Reset, erneute Prüfung, Abbau und Nachkontrolle |
| Laufkennung | Name einer Lernumgebung im Agenten; bleibt für Erstellung, Statusprüfung, Reset und Abbau gleich. In der CLI mit `--name` angegeben und in der Zeile `Maschine` angezeigt |
| LernMAAS | TBZ-Umsetzung von Lernumgebungen mit MAAS, Modulprofilen und Hilfsskripten |
| Lernumgebung | Virtuelle Maschine für den Unterricht, im Proof of Concept eine Ubuntu-VM mit HTTP-Testdienst |
| MAAS | Metal as a Service; Grundlage der heutigen Maschinenverwaltung und Bereitstellung |
| MCP | Model Context Protocol; verbindet den Agenten mit dem lokal gestarteten Plattformadapter |
| Modell-Snapshot | Unveränderte Kopie der für einen Lauf verwendeten fachlichen Definition |
| NodePort | Kubernetes-Service, der einen Dienst über einen Port auf dem Knoten erreichbar macht |
| Operationskennung | Kennung eines einzelnen Auftrags; der Agent erzeugt sie selbst, angegeben wird sie nur zur Fortsetzung eines unterbrochenen Auftrags. Die Aufträge einer Gruppe teilen eine Kennung mit der Nummer der Maschine als Endung |
| Proof of Concept (PoC) | Machbarkeitsnachweis in begrenztem Umfang, in dieser Arbeit der Agent mit einer Referenz-Lernumgebung auf zwei Plattformen |
| Provider | Python-Code eines Adapters, der die Plattformaufrufe ausführt; der Adapter ist der MCP-Prozess um diesen Code |
| PV und PVC | PersistentVolume als clusterweite Speicherressource und PersistentVolumeClaim als Speicheranforderung im Namespace |
| RASCI | Zuordnung von Aufgaben zu Rollen mit R für die Durchführung, A für die Gesamtverantwortung, S für Unterstützung, C für Anhörung und I für Information |
| Readiness | Geprüfte Nutzbarkeit: VM läuft, HTTP-Status und Antwortinhalt entsprechen der Definition |
| Reset | Vollständiger Abbau und Neuerstellung aus derselben gespeicherten Definition |
| Story Point | Relative Schätzgrösse für Aufwand, Komplexität und Unsicherheit |
| Zustandsdatei | SQLite-Datei des Agenten mit den Definitionen, Aufträgen und Ressourcen aller Läufe |

### Quellenverzeichnis

Alle Quellen habe ich im Verlauf der drei Sprints für die Recherche, für Entscheide oder als Referenz für Umsetzungsdetails verwendet. Der Abruf ist auf den Monat genau angegeben und bezieht sich auf den Sprint, in dem ich die Quelle zuerst herangezogen habe. Bei Quellen, die ich im Text bisher nicht verlinkt hatte, steht der Monat, in dem ich sie für dieses Verzeichnis nachgeprüft habe. Alle Adressen habe ich im Dezember 2026 nochmals aufgerufen. Interne Unterlagen ohne öffentliche Adresse nenne ich mit ihrem Ablageort. Der Einsatz von Werkzeugen ist nicht Teil dieses Verzeichnisses, er ist unter Hilfsmittel beschrieben.

**Vorgaben und Unterlagen der TBZ.** Diese Unterlagen legen Umfang, Form und Bewertung der Arbeit fest.

| Quelle | URL oder Ablage | Verwendung | Abruf |
| --- | --- | --- | --- |
| Bewilligte Projektbeschreibung «Agentenbasierte Hybrid-Cloud-Bereitstellung von Lernumgebungen mit Kubernetes, KubeVirt und MCP», Efekan Demirci, unterzeichnet am 10.09.2026 | Originaldatei, als separate Abgabe bereitgestellt | Verbindlicher Umfang, Teilziele, Erfolgskriterien, Lieferobjekte, Risiken und Budget | September 2026 |
| TBZ, Diplomprüfung Merkblatt A, Lehrgang dipl. Informatiker/in HF, Ausgabe Juni 2026 | TBZ, Unterlagen zur Diplomprüfung | Ablaufplan, Anforderungen an Dokumentation, Quellenangaben, Management Summary und ehrenwörtliche Erklärung | September 2026 |
| TBZ, Informationsveranstaltung Firmenexperten der Diplomprüfungen 2026 | TBZ, Unterlagen zur Diplomprüfung | Hinweise zur Begleitung, zu den Reviews und zur Bewertung | September 2026 |
| TBZ, Vorlage Management Summary zur Diplomarbeit, Ausgabe Dezember 2025 | TBZ, Unterlagen zur Diplomprüfung | Aufbau des Management Summary und der ehrenwörtlichen Erklärung | Dezember 2026 |
| Bewertungsblatt Semesterarbeit 5 | Persönliche Unterlage | Rückmeldungen zu Demo, Testerklärung und Nachweisführung | September 2026 |
| Efekan Demirci, Dokumentation der Semesterarbeit 5 «GitOps Plattform» | <https://cancani.com/gitops-platform-semesterarbeit5/dokumentation/> | Vorbild für Aufbau, Schreibstil, ADR-Format und Quellenverzeichnis | September 2026 |

**Plattformen und Betriebssystem.** Dokumentation und Quelltext der lokalen Plattform, des Betriebssystems der virtuellen Maschinen und des heutigen Verfahrens.

| Quelle | URL oder Ablage | Verwendung | Abruf |
| --- | --- | --- | --- |
| Kubernetes Documentation: Persistent Volumes | <https://kubernetes.io/docs/concepts/storage/persistent-volumes/> | Clusterweiter PV, Bindung an das PVC und Reclaim Policy `Delete` | September 2026 |
| Kubernetes Documentation: Service | <https://kubernetes.io/docs/concepts/services-networking/service/> | Service vom Typ NodePort für die Erreichbarkeit des Testdiensts, siehe ADR-002 | Dezember 2026 |
| Kubernetes Documentation: Command line tool (kubectl) | <https://kubernetes.io/docs/reference/kubectl/> | Aufrufe des KubeVirt-Adapters über `microk8s kubectl`, siehe ADR-006 | Dezember 2026 |
| Canonical, MicroK8s Documentation: Addon Hostpath Storage | <https://canonical.com/microk8s/docs/addon-hostpath-storage> | Speicherklasse `microk8s-hostpath`, Bindung der Datenträger an den Knoten und Datenpfad, siehe ADR-003 | Dezember 2026 |
| Canonical, Hostpath Provisioner, Quelltext `hostpath-provisioner.go` | <https://github.com/canonical/hostpath-provisioner/blob/master/hostpath-provisioner.go> | Bildung der lokalen Datenpfade und Bereinigung beim Löschen, Grundlage der Speicherprüfung des Adapters | Oktober 2026 |
| KubeVirt User Guide: Lifecycle | <https://kubevirt.io/user-guide/user_workloads/lifecycle/> | VirtualMachine und VirtualMachineInstance, Start und Stopp | Dezember 2026 |
| KubeVirt User Guide: virtctl | <https://kubevirt.io/user-guide/user_workloads/virtctl_client_tool/> | Kommandozeilenwerkzeug der Plattform; `virtctl port-forward` als verworfene Alternative in ADR-002 | Dezember 2026 |
| KubeVirt User Guide: Containerized Data Importer | <https://kubevirt.io/user-guide/storage/containerized_data_importer/> | DataVolume als Datenträger der VM und Import des Cloud-Abbilds | Dezember 2026 |
| KubeVirt, Containerized Data Importer, Quelltext `pkg/controller/util.go` | <https://github.com/kubevirt/containerized-data-importer/blob/main/pkg/controller/util.go> | Anlage der Scratch-PVC und Rückgriff auf die Speicherklasse des Ziel-PVC | Oktober 2026 |
| Multus CNI | <https://github.com/k8snetworkplumbingwg/multus-cni> | Verworfene Alternative mit Netzwerkbrücke in ADR-002, bei der Übertragbarkeit als produktionsnaher Weg genannt | Dezember 2026 |
| cloud-init Documentation | <https://docs.cloud-init.io/en/latest/> | Erstkonfiguration mit Benutzer, SSH-Schlüssel, gesperrter Passwortanmeldung und Dienststart auf allen drei Plattformen | Dezember 2026 |
| Canonical, Ubuntu Cloud Images: Noble (24.04 LTS) | <https://cloud-images.ubuntu.com/noble/> | Cloud-Abbild der KubeVirt-Maschinen, Build 20260911 | Dezember 2026 |
| Netplan Documentation: YAML configuration | <https://netplan.readthedocs.io/en/stable/netplan-yaml/> | DHCP-Client-Kennung beim networkd-Backend und statische Adressen der Steuerknoten | Oktober 2026 |
| Canonical, MAAS Documentation | <https://canonical.com/maas/docs/stable/> | Begriffe und Ablauf der Bereitstellung mit MAAS: Resource Pool, Maschinenzustände, Deploy | Dezember 2026 |
| mc-b, LernMAAS | <https://github.com/mc-b/lernmaas> | Profilstruktur, `config.yaml` und Hilfsskripte; Repository-Commit, installiertes `createvms` und Konfigurationsdatei sind gesichert, siehe LernMAAS-Vorversuch | September 2026 |
| mc-b, LernCloud | <https://github.com/mc-b/lerncloud> | Bestehende Erstkonfiguration und Dienste; verworfene Alternative in ADR-005 | September 2026 |

**AWS.** Herstellerdokumentation, Preisangaben und Lab-Bedingungen der zweiten Zielplattform.

| Quelle | URL oder Ablage | Verwendung | Abruf |
| --- | --- | --- | --- |
| Amazon EC2 User Guide: What is Amazon EC2? | <https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/concepts.html> | Instanzen, AMI, Security Groups, EBS-Volumes und Tags als Bausteine des AWS-Adapters | Oktober 2026 |
| Amazon EC2 API Reference: Ensuring idempotency in Amazon EC2 API requests | <https://docs.aws.amazon.com/AWSEC2/latest/APIReference/Run_Instance_Idempotency.html> | `ClientToken` beim Instanzstart, damit ein wiederholter Aufruf keine zweite Instanz erzeugt | Dezember 2026 |
| Boto3 Documentation: EC2 `run_instances` | <https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/run_instances.html> | SDK-Aufruf mit `ClientToken`, `UserData` für cloud-init und `TagSpecifications` | November 2026 |
| Boto3 Documentation: EC2 `delete_security_group` | <https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/delete_security_group.html> | Abbaureihenfolge: Security Group erst nach Instanz und Netzwerkschnittstelle | November 2026 |
| Botocore Documentation: Stubber Reference | <https://docs.aws.amazon.com/botocore/latest/reference/stubber.html> | `botocore.stub.Stubber` für die AWS-Tests ohne Plattformzugriff | Dezember 2026 |
| AWS Security Token Service API Reference: GetCallerIdentity | <https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html> | Prüfung des erwarteten Kontos durch den AWS-Adapter | Dezember 2026 |
| Resource Groups Tagging API Reference: GetResources | <https://docs.aws.amazon.com/resourcegroupstagging/latest/APIReference/API_GetResources.html> | Grenze der Tag-Abfragen, deshalb Inventar aus den gemeldeten IDs | September 2026 |
| AWS Cost Management User Guide: Managing your costs with AWS Budgets | <https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html> | Budget `diplomarbeit-gesamt` mit zwei Warnschwellen | Oktober 2026 |
| AWS Command Line Interface User Guide, Version 2 | <https://docs.aws.amazon.com/cli/latest/userguide/cli-chap-welcome.html> | Direkte Nachkontrolle des Bestands nach dem Abbau, unabhängig vom Agenten | November 2026 |
| Amazon EC2 T3 Instances | <https://aws.amazon.com/ec2/instance-types/t3/> | Instanztyp `t3.small` mit 2 vCPU und 2 GiB sowie Stundenpreis in `us-east-1` | Oktober 2026 |
| AWS Prescriptive Guidance: Migrate Amazon EBS volumes from gp2 to gp3 | <https://docs.aws.amazon.com/prescriptive-guidance/latest/optimize-costs-microsoft-workloads/ebs-migrate-gp2-gp3.html> | Preis je GiB-Monat für `gp3` | Oktober 2026 |
| Amazon EBS Pricing | <https://aws.amazon.com/ebs/pricing/> | Abrechnung der Volumes nach Nutzungszeitraum | Oktober 2026 |
| Amazon VPC Pricing | <https://aws.amazon.com/vpc/pricing/> | Stundenpreis einer öffentlichen IPv4-Adresse | Oktober 2026 |
| AWS Academy | <https://aws.amazon.com/training/awsacademy/> | Öffentliche Beschreibung des Learner Lab | Dezember 2026 |
| AWS Academy Learner Lab, Readme vom 24.06.2025 | <https://awsacademy.instructure.com/courses/182558/modules/items/18005637>, Zugang nur mit Lab-Konto | Lab-Bedingungen zu Regionen, Instanztypen, Speicher, Sitzungen und Guthaben, siehe Auswahl der Public-Cloud-Plattform | Oktober 2026 |
| Schweizerische Nationalbank, SNB data portal | <https://data.snb.ch/en> | Monatsmittel August 2026, CHF 0,8078 je USD, als historische Umrechnungsbasis | Oktober 2026 |

**MCP und Python.** Protokollspezifikation, SDK und Bibliotheken, aus denen Agent und Adapter bestehen, sowie die geprüften Alternativen.

| Quelle | URL oder Ablage | Verwendung | Abruf |
| --- | --- | --- | --- |
| Model Context Protocol, Specification 2025-06-18: Transports | <https://modelcontextprotocol.io/specification/2025-06-18/basic/transports> | Transportgrundlage des Architekturentwurfs: stdio, stdout nur für Protokollnachrichten | September 2026 |
| Model Context Protocol, Specification 2026-07-28: Transports | <https://modelcontextprotocol.io/specification/2026-07-28/basic/transports> | Im Durchstich verwendete Protokollversion, Nachrichten über stdio weiterhin zeilenweise, stdout nur für Protokollnachrichten | Dezember 2026 |
| MCP Python SDK, Version 2.3.0 | <https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0> | Client- und Server-Anbindung, stdio-Transport und strukturierte Werkzeugantworten | Oktober 2026 |
| PyYAML 6.0.3, Documentation | <https://pyyaml.org/wiki/PyYAMLDocumentation> | YAML-Lader für Modell und Konfiguration, Grundlage der strikten Prüfung mehrdeutiger Eingaben | September 2026 |
| jsonschema 4.26.0: Schema Validation | <https://python-jsonschema.readthedocs.io/en/stable/validate/> | `Draft202012Validator` und explizite Formatprüfung | September 2026 |
| JSON Schema, Draft 2020-12 | <https://json-schema.org/draft/2020-12> | Schemasprache von `lernumgebung-v1.schema.json` | September 2026 |
| AnyIO 4.15.1, Documentation | <https://anyio.readthedocs.io/en/stable/> | Asynchrone Laufzeitbibliothek des MCP-SDK, in `requirements.txt` festgeschrieben | Oktober 2026 |
| Python Documentation: sqlite3 | <https://docs.python.org/3/library/sqlite3.html> | Zustandsspeicher des Agenten mit Transaktionen und `PRAGMA user_version`, siehe ADR-007 | Oktober 2026 |
| Python Documentation: unittest | <https://docs.python.org/3/library/unittest.html> | Testrahmen der automatisierten Tests, `python -m unittest discover` | Oktober 2026 |
| Python Documentation: venv | <https://docs.python.org/3/library/venv.html> | Virtuelles Umfeld auf dem Clusterknoten | November 2026 |
| Kubernetes Python Client | <https://github.com/kubernetes-client/python> | Verworfene Alternative zum Aufruf von `microk8s kubectl` in ADR-006 | Dezember 2026 |
| Terraform Documentation | <https://developer.hashicorp.com/terraform/docs> | Verworfene Alternative zum eigenen Agenten in ADR-005, Vergleich im Ausblick | Dezember 2026 |
| OpenTofu Documentation | <https://opentofu.org/docs/> | Verworfene Alternative zum eigenen Agenten in ADR-005 | Dezember 2026 |

**Vorgehen und Dokumentationswerkzeuge.** Methodische Grundlage des Vorgehens und die Werkzeuge, mit denen Backlog und Dokumentation geführt werden.

| Quelle | URL oder Ablage | Verwendung | Abruf |
| --- | --- | --- | --- |
| Ken Schwaber, Jeff Sutherland: The 2020 Scrum Guide | <https://scrumguides.org/scrum-guide.html> | Backlog, Review und Retrospektive; Abgrenzung des angepassten Vorgehens im Einzelprojekt | September 2026 |
| MADR, Markdown Architectural Decision Records, Version 4.0.0 | <https://adr.github.io/madr/> | Verkürzte Vorlage der acht Architekturentscheide | Dezember 2026 |
| MkDocs 1.6.1 | <https://www.mkdocs.org/> | Erzeugung der Dokumentationsseite, `mkdocs build --strict` im Workflow | September 2026 |
| Material for MkDocs 9.7.7 | <https://squidfunk.github.io/mkdocs-material/> | Darstellung, Navigation und Einbindung von Mermaid | September 2026 |
| Mermaid | <https://mermaid.js.org/> | Fluss-, Gantt- und Sequenzdiagramme im Text | September 2026 |
| GitHub Docs: About Projects | <https://docs.github.com/en/issues/planning-and-tracking-with-projects/learning-about-projects/about-projects> | Project Board, Milestones und Issues als Backlog | September 2026 |
| GitHub Docs: GitHub Actions | <https://docs.github.com/en/actions> | Dokumentationsworkflow mit Repository-Prüfung, Tests und Build | September 2026 |
| GitHub Docs: GitHub Pages | <https://docs.github.com/en/pages> | Veröffentlichung der Dokumentation | September 2026 |

**Eigene Erhebungen und interne Unterlagen.** Aufnahmen, Auswertungen und Unterlagen, die nicht veröffentlicht sind oder nur in dieser Arbeit vorliegen.

| Quelle | URL oder Ablage | Verwendung | Abruf |
| --- | --- | --- | --- |
| Eigene Netzwerkaufnahme, Efekan Demirci | Zusammenfassung unter Zugang und Netzwerk | Zuordnung der Geräte, Art der Adressvergabe und VLAN | Oktober 2026 |
| Systemaufnahmen von `dl380-01`, `kvcontrol` und Cluster | Nachweise und Aussagegrenzen | Ausgangszustand der übernommenen Plattform | September 2026 |
| MAAS-Ereignistabellen der fünf Rack-Controller | [Auswertung](nachweise/maas-deployments-20261211.md) | Zahl der Bereitstellungen je Semester für die wirtschaftliche Betrachtung | Dezember 2026 |
| Interne Unterlagen zum TBZ-Cloud-Zugang und Reservationsliste | TBZ, intern, nicht veröffentlicht | IST-Analyse der heutigen Bereitstellung, in eigenen Worten eingeordnet | September 2026 |
| Offerten für die Nachfolgehardware, November 2026 | TBZ, intern, nicht veröffentlicht | Zielumgebung der Übertragbarkeit, ohne Beträge und Lieferanten | Dezember 2026 |
| Interne Analyse «TBZ-Cloud, weiteres Vorgehen» mit Kostenübersicht | TBZ Informatikdienst, intern, nicht veröffentlicht | Abgrenzung der Infrastrukturkosten in der wirtschaftlichen Betrachtung, ohne Zahlen | Dezember 2026 |
| Eigene Board- und Milestone-Screenshots | Abbildungen im Anhang, Backlog und Sprintberichte | Statusspalten, Sprintzuordnung, Issue-Zahlen und Reviewtermine | September bis Dezember 2026 |
| Rückmeldungen der Experten und Teilnehmenden zur Schulung | Schulung und Feedbackrückfluss | Schulungsfeedback und daraus abgeleitete Änderungen | Dezember 2026 |
| Rückmeldungen der Experten im dritten Review, eigene Notizen | Sprint 3 Review mit den Experten | Übertragbarkeit, Ausblick, Stundensatz, Projektplanung, Schulrepository und Zuständigkeiten | Dezember 2026 |
| Eigener Entwurf der Zuständigkeiten für den Betrieb der TBZ-Cloud, Version 0.3 | Eigene Unterlage, nicht veröffentlicht | Grundlage der Zuständigkeiten für Übergabe und Weiterverwendung mit Kommentaren und Diskussionspunkten | Dezember 2026 |
| Rohprotokolle und Laufordner der Messserien | Nachweise und Aussagegrenzen | Messwerte, Zeiten und Prüfsummen aller Serien | September bis Dezember 2026 |

Die Rohprotokolle sind eigene Erhebungen. Zugangsdaten, private VPN-Konfigurationen, Beträge und Lieferanten werden nicht veröffentlicht.

### Nachweise und Aussagegrenzen

Die Rohprotokolle und verwendeten Eingaben bleiben in den ursprünglichen Laufordnern erhalten. Die Abschnitte zu den Versuchen verlinken die für ihre Ergebnisse massgeblichen Dateien, die Übersicht ordnet sie zu:

| Nachweis | Inhalt und Verwendung |
| --- | --- |
| KubeVirt-Referenzlauf | Manifest, HTTP, SSH, Ressourceninventar und Storage-Nachkontrolle für die lokale Machbarkeit |
| Lokaler Agentenlebenszyklus | Automatisierte Codeprüfungen und beobachtete Funktionsabläufe |
| Formale PoC-Serien | Je drei Läufe auf KubeVirt und AWS mit Ergebnis, Zeiten, Laufangaben und Prüfsummen |
| LernMAAS-Vorversuch | Vorbereitung der gemeinsamen Referenz; abweichende Eingabe und Messgrenzen bei den Vorversuchen im Anhang beschrieben |
| LernMAAS-Basisserie | Drei Läufe vom 06.12.2026 mit Zeitmarken, Protokollen und MAAS-Inventaren; Belege der ersten Serie vom 07.10.2026 weiterhin im Repository |
| AWS-Smoke-Test | EC2-Aufbau, HTTP, SSH und API-Abbauprüfung; S3-Transfer-Bucket nach dem Download gelöscht |
| AWS-Agentenlauf, [Terminalauszüge](nachweise/aws-agent-durchstich.txt) | create, status, HTTP-Bereitschaft, delete und direkte regionale AWS-Nachkontrolle |
| AWS-Reset und Wiederaufnahme, [Terminalauszüge](nachweise/aws-agent-reset.txt) | Reset, Fortsetzung nach Ctrl+C, Wiederholung derselben Operationskennung und Abbauprüfung anhand der IDs |
| Bereitschaftsprüfung auf beiden Plattformen | Vier Fälle an je einer laufenden Maschine auf KubeVirt und AWS mit je einer Ergebnisdatei |
| Bewertung der MCP-Anbindung, [Ergebnis](messungen/laeufe/mcp-vergleich-20261207/ergebnis.json), [Messwerkzeug](messungen/laeufe/mcp-vergleich-20261207/mcp-vergleich.py) | Zehn lesende Abfragen pro Weg auf `dl380-01` mit allen Einzelwerten; eine Abfrage auf einem Host, kein Betrieb des Agenten mit direkten Aufrufen |
| AWS-Budget | CSV-Export und Warnschwellen; historische Erfassungsnotiz bleibt unverändert |
| [LernMAAS-Lernlauf](nachweise/lernlauf-lernmaas-00-20260916.txt), [mess01](messungen/messprotokoll-mess01.txt), [parallel01](messungen/messprotokoll-parallel01.txt) | Frühe Ablaufanalyse; Einordnung der unvollständigen Mess- und Abbaudaten bei den Vorversuchen im Anhang |
| [Erster KubeVirt-Versuch](nachweise/nachweis-testvm-20260914.txt), [damaliges Manifest](nachweise/testvm.yaml), [frühe Cloud-init-Vorlage](messungen/cloud-init-messlauf.yaml) | Historische Vorbereitung; das bearbeitete Manifest und die frühe Vorlage sind keine unveränderten Definitionen der späteren Serie |
| [DL380](nachweise/recon-dl380-01-20260914.txt), [kvcontrol](nachweise/recon-kvcontrol-20260914.txt) | Systemaufnahme |
| [Kubernetes](nachweise/recon-k8s-20260914.txt), [Details](nachweise/recon-detail-20260914.txt), [Cluster](nachweise/recon-cluster-20260914.txt) | Ausgangszustand der übernommenen Plattform |

Eine tatsächlich ausgelöste Budgetwarnung wurde nicht getestet. Die später bestätigte Bucket-Löschung wird von den im Smoke-Test gespeicherten API-Prüfungen unterschieden. Die historische Budgetnotiz enthält entsprechend noch das damalige Prüfergebnis.

### Abbildungsverzeichnis

| Nr. | Abbildung |
| --- | --- |
| 1 | [Zusammenspiel der Bestandteile in einem Lauf](#abb-01) |
| 2 | [Erfolgreicher Lauf des Dokumentationsworkflows mit den Jobs build und deploy](#abb-02) |
| 3 | [Risikomatrix der elf Risiken](#abb-03) |
| 4 | [Warnschwellen des Budgets in der AWS-Konsole](#abb-04) |
| 5 | [Systemkontext der Bereitstellungslösung](#abb-05) |
| 6 | [Verteilung von Agent, Adaptern und Zustandsdatei auf die beteiligten Systeme](#abb-06) |
| 7 | [Aufbau von CLI, Agent und Adaptern](#abb-07) |
| 8 | [Erstellung der Lernumgebung demo-01 auf KubeVirt](#abb-08) |
| 9 | [Einzelabfrage der laufenden Lernumgebung demo-01](#abb-09) |
| 10 | [Abbau der Lernumgebung demo-01](#abb-10) |
| 11 | [Leerer Namespace nach dem Abbau](#abb-11) |
| 12 | [Modellprüfung einer gültigen und einer ungültigen Definition](#abb-12) |
| 13 | [Weg eines Erstellungsbefehls von der Eingabe bis zur Bereitschaftsmeldung](#abb-13) |
| 14 | [Zustandsübergänge im Normalablauf](#abb-14) |
| 15 | [Zustandsübergänge bei Fehler und Wiederaufnahme](#abb-15) |
| 16 | [Lesende MCP-Statusabfrage mit Claude Code](#abb-16) |
| 17 | [Zeitverlauf der Phasen im ersten Lauf der KubeVirt- und der AWS-Serie](#abb-17) |
| 18 | [Mediane von Aufbau und Abbau im Vergleich von LernMAAS und Agent](#abb-18) |
| 19 | [Automatisierte Tests auf dem Zielsystem](#abb-19) |
| 20 | [Wiederaufnahme nach hartem Abbruch, Sperrmeldung und Fortsetzung nach Timeout](#abb-20) |
| 21 | [Direkte Nachkontrolle mit der AWS CLI nach dem Abbau](#abb-21) |
| 22 | [Milestone-Übersicht der drei Sprints während Sprint 1](#abb-22) |
| 23 | [Project Board mit Aufgaben im Backlog](#abb-23) |
| 24 | [Zeitplan der User Stories für Sprint 1 mit anschliessendem Review](#abb-24) |
| 25 | [Milestone Sprint 1 mit offener US16](#abb-25) |
| 26 | [Starfish-Retrospektive zu Sprint 1](#abb-26) |
| 27 | [Ursprüngliche Zeitplanung für Sprint 2 und Review](#abb-27) |
| 28 | [Milestone Sprint 2 mit den geplanten Stories](#abb-28) |
| 29 | [Starfish-Retrospektive zu Sprint 2](#abb-29) |
| 30 | [Abschnitt Ausgangslage der Schulungsseite nach dem Schulungsfeedback](#abb-30) |
| 31 | [Befehlsbaukasten der Schulungsseite](#abb-31) |
| 32 | [Starfish-Retrospektive zu Sprint 3](#abb-32) |
| 33 | [Erstellung der Lernumgebung aws-demo-01 auf AWS](#abb-33) |
| 34 | [Laufende Instanz aws-demo-01 in der EC2-Konsole](#abb-34) |
| 35 | [Vom Agenten gesetzte Tags der Instanz](#abb-35) |
| 36 | [Security Group des Laufs mit den zwei Eingangsregeln](#abb-36) |
| 37 | [Abbau der Lernumgebung aws-demo-01](#abb-37) |
| 38 | [Instanz aws-demo-01 nach dem Abbau im Zustand terminated](#abb-38) |

## Hilfsmittel

Für diese Arbeit habe ich zwei KI-Werkzeuge eingesetzt, Claude und ChatGPT. Die Tabelle zeigt, in welchem Teil der Arbeit, wozu und mit welcher eigenen Prüfung.

| In welchem Teil der Arbeit wurde das Hilfsmittel eingesetzt? | Wozu wurde das Hilfsmittel eingesetzt? | Welches Hilfsmittel wurde eingesetzt? |
| --- | --- | --- |
| Gesamte Dokumentation | Formulierung von Abschnitten nach eigenen Stichworten und Verbesserungsvorschläge zu Verständlichkeit, Aufbau und Schreibstil. Dazu die Ausformulierung der Architekturentscheide, die Aufbereitung eigener Terminalausgaben zu Nachweisauszügen und die Umsetzung eigener Messwerte in Diagramme. ChatGPT habe ich zusätzlich für Vorschläge zur Struktur, zum Nachrechnen der Kennzahlen und zur Prüfung der Konsistenz zwischen den Kapiteln eingesetzt. Übernahme nach eigener Prüfung gegen Rohdaten, Rechnungen und Annahmen. Die Entscheide über Gliederung, Inhalte und Aussagen lagen bei mir. | Claude, ChatGPT |
| Code im Repository: Agent, KubeVirt- und AWS-Adapter, MCP-Anbindung, Modell und JSON-Schema, Tests, Mess- und Prüfskripte, Dokumentationsworkflow | Entwürfe für Code und Tests nach eigenen Vorgaben zu Verhalten, Zustandsführung, Fehlerbehandlung und Abbaukontrolle, Unterstützung bei der Fehlersuche und Durchsicht von Änderungen. Architektur, Schnittstellen und Abläufe habe ich vorgegeben. Jeden Entwurf habe ich gelesen, auf dem Zielsystem mit den Tests und echten Läufen geprüft und erst danach übernommen. | Claude |
| Schulungsseite | Aufbau der Schulungsseite mit Befehlsbaukasten nach eigenem Konzept und eigenen Beispielen, Prüfung der Befehle auf dem Zielsystem. Die Schulung habe ich selbst vorbereitet und durchgeführt. | Claude |

KI habe ich in dieser Arbeit ausschliesslich als Hilfsmittel und nicht als Quelle eingesetzt. Keine Aussage der Dokumentation stützt sich auf eine KI-Antwort als Beleg, die fachlichen Aussagen sind mit den Messdaten, den Nachweisen und den Quellen im Quellenverzeichnis belegt. Jede übernommene Zeile Code und jeden übernommenen Satz habe ich gelesen, gegen Anforderungen und Tests geprüft, und ich verantworte sie.

## Kontakt

Efekan Demirci, ITCNE24, TBZ Höhere Fachschule
efekan.demirci@tbz.ch
