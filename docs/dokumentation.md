# Diplomarbeit: Agentenbasierte Hybrid-Cloud-Bereitstellung von Lernumgebungen mit Kubernetes, KubeVirt und MCP

| | |
| --- | --- |
| Diplomand | Efekan Demirci, ITCNE24, TBZ Höhere Fachschule |
| Auftraggeber | Technische Berufsschule Zürich, Informatikdienst |
| Firmenexperte | Kuno Vogt, Leiter Informatikdienst TBZ |
| Schulexperte | Thanam Pangri, HF-Lehrgangsleitung |
| Bewilligter Zeitraum | 11.09.2026 bis 18.12.2026 |
| Arbeitsplanung | 14.09.2026 bis 18.12.2026 |
| Version | 0.25 |
| Grundlage | Bewilligte Projektbeschreibung vom 10.09.2026; schulische Vorgaben gemäss gültigem Merkblatt |

---

## Zusammenfassung

In dieser Diplomarbeit habe ich einen Agenten gebaut, der eine Lernumgebung aus einer einzigen YAML-Datei auf zwei Plattformen bereitstellt: lokal auf Kubernetes mit KubeVirt und in der Public Cloud auf AWS EC2. Der Agent prüft die Datei gegen ein JSON-Schema, speichert die Definition und die IDs aller erzeugten Ressourcen in SQLite und spricht die beiden Plattformen über je einen Adapter an, der über das Model Context Protocol (MCP) angebunden ist. Vier Befehle decken den ganzen Lebenszyklus ab: create erstellt die Maschine und wartet, bis der HTTP-Testdienst antwortet, status zeigt den tatsächlichen Zustand, reset baut die Umgebung aus der gespeicherten Definition neu, und delete entfernt alle Ressourcen und prüft danach auf der Plattform, dass nichts stehen geblieben ist.

Auf beiden Plattformen bestanden je drei aufeinanderfolgende formale Läufe mit create, reset und delete ohne korrigierenden Eingriff. Bis zur ersten erfolgreichen HTTP-Antwort dauerte es im Median rund 106 Sekunden auf KubeVirt und rund 61 Sekunden auf AWS. Mit dem heutigen Verfahren auf LernMAAS waren es in der Wiederholungsserie von drei Basisläufen rund 532 Sekunden, davon rund 17 Sekunden für das manuelle Deployment in der Oberfläche. Zusätzlich habe ich geprüft, wie sich der Agent nach Fehlern verhält: ein hart beendeter Agentenprozess und eine verzögerte Adapterantwort auf KubeVirt, ein mit Ctrl+C abgebrochener Reset auf AWS, der mit derselben Operationskennung fortgesetzt wurde. Mehrere Lernumgebungen lassen sich als Gruppe und mit `--parallel` gleichzeitig erstellen, zurücksetzen und abbauen, und ein unterbrochener Gruppenauftrag wird mit der gemeinsamen Operationskennung fortgesetzt. Die Nachweise stehen bei den [KubeVirt-](#55-funktionsprufung-des-lokalen-agenten) und [AWS-Funktionsprüfungen](#56-funktionsprufung-des-aws-agenten) und bei den [formalen Serien](#57-formale-poc-serien).

Die [Bewertung der MCP-Anbindung](#58-bewertung-der-mcp-anbindung) nach fünf Kriterien ergab 2,4 Punkte für den direkten Aufruf der Adapter und 2,2 Punkte für MCP: Für die Verbindung zwischen Agent und Adaptern auf demselben Host bringt MCP mehr Aufwand als Nutzen, sein Vorteil liegt beim Zugriff fremder Clients. Das Kapitel [Zielerreichung, Fazit und Ausblick](#6-zielerreichung-fazit-und-ausblick) prüft die Ziele gegen die Projektbeschreibung und ordnet diese Ergebnisse und die Grenzen des Vergleichs ein.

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

### 1.4 Zielsetzungen und Erfolgskriterien

Die fünf Teilziele stammen aus der bewilligten Projektbeschreibung. Die Tabelle zeigt zu jedem Ziel das Messkriterium, den Zielwert und den Stand des Nachweises. Die Spalte Status verlinkt auf die Kapitel mit den Belegen.

| ID | Ziel | Messkriterium | Zielwert | Nachweis | Status |
| --- | --- | --- | --- | --- | --- |
| Z1 | Plattformneutrales Modell für Lernumgebungen | Versioniertes YAML-Modell mit JSON-Schema, gültige Definition wird akzeptiert, ungültige abgewiesen | 1 Modell, 1 Schema, je 1 positiver und 1 negativer Testfall bestehen | Repository, Testprotokoll | Erfüllt: Modell und Schema versioniert, lokale Tests und CI erfolgreich, siehe [Fachmodell](#42-plattformneutrales-fachmodell) |
| Z2 | Zentraler Agent mit Zustandsführung | create, status, reset und delete laufen über festgelegte Zustandsübergänge, Zustand ist persistent | 4 Operationen funktionsfähig, reset erzeugt aus derselben Definition neu | Quellcode, Zustandsdiagramm, Testprotokoll | Erfüllt auf KubeVirt und AWS, geprüfte Fehlerfälle und Grenzen in den Funktionsprüfungen [lokal](#55-funktionsprufung-des-lokalen-agenten) und [auf AWS](#56-funktionsprufung-des-aws-agenten) |
| Z3 | On-Prem-Backend mit Kubernetes und KubeVirt | Test-Lernumgebung wird automatisiert bereitgestellt und vollständig entfernt | 3 vollständige Durchläufe ohne manuelle Korrektur | Laufprotokolle, Screenshots | Erfüllt: drei formale Durchläufe in Folge gültig und ohne Korrektur, siehe [Formale PoC-Serien](#57-formale-poc-serien) |
| Z4 | Bewertung der MCP-basierten Adapterarchitektur | Dieselbe Definition läuft lokal und auf genau einer Public Cloud, Bewertung gegen direkte API-Anbindung | 3 vollständige Durchläufe in der Cloud, Bewertung nach 5 Kriterien dokumentiert | Laufprotokolle, Bewertungstabelle | Erfüllt: drei formale Durchläufe auf AWS in Folge gültig, siehe [Formale PoC-Serien](#57-formale-poc-serien), und Bewertung nach fünf Kriterien in der [Bewertung der MCP-Anbindung](#58-bewertung-der-mcp-anbindung) |
| Z5 | Messbarer Vergleich mit dem heutigen Vorgehen | Bereitstellungszeit, manuelle Eingriffe, Reproduzierbarkeit, vollständiger Abbau | Vorher- und Nachher-Werte für denselben Testfall protokolliert | Messprotokoll, Vergleichstabelle | Erfüllt: Werte von LernMAAS, KubeVirt und AWS protokolliert und in der [Gegenüberstellung](#gegenuberstellung-mit-der-ausgangsmessung) verglichen |

### 1.5 Erfolgskriterien des Proof of Concept

Das Auftragsblatt nennt sieben Erfolgskriterien, nach denen der Proof of Concept als erfolgreich gilt. Damit die Zieltabelle prüfbar bleibt, fasse ich sie hier zu fünf Punkten zusammen; die Abnahmematrix im Schlusskapitel prüft alle sieben einzeln gegen die Nachweise:

- Das versionierte Modell beschreibt den festgelegten Testfall. Die Validierung nimmt eine gültige Definition an und weist eine bewusst ungültige Definition mit einer verständlichen Meldung zurück.
- create, status, reset und delete arbeiten mit einem persistent gespeicherten Zustand. Ein Reset bedeutet vollständiger Abbau und Neuerstellung aus derselben gespeicherten Definition, nicht aus der Datei auf der Festplatte.
- Auf KubeVirt und AWS bestehen je drei aufeinanderfolgende vollständige Läufe ohne korrigierenden Eingriff von Hand. Ein Lauf umfasst die erste Bereitstellung, die Status- und Dienstprüfung, einen Reset mit erneuter Prüfung und den endgültigen Abbau.
- Der Abbau gilt erst als vollständig, wenn ein vor dem Löschen gesichertes Inventar abgearbeitet ist: Gemeinsame Basisressourcen bleiben bestehen, alle laufbezogenen Ressourcen haben ihren Endzustand erreicht.
- Der Vergleich mit LernMAAS wertet Bereitstellungszeit und Bedienaufwand aus und benennt die Unterschiede in Infrastruktur und Erfassung. Dazu kommen die Bewertung von MCP gegenüber dem direkten Aufruf der Adapter und die Beurteilung, was davon in einen produktiven Betrieb übernommen werden könnte.

Das [Messkonzept](#34-messkonzept) legt die Zeitgrenzen fest, die Ergebnisse stehen im Kapitel Tests und Messungen.

### 1.6 Abgrenzung

Das Modell beschreibt eine Ubuntu-VM mit einem HTTP-Testdienst. Pro Lauf wählt die Bedienperson KubeVirt oder AWS. Damit prüft der PoC denselben technischen Testfall auf zwei Plattformen.

| Nicht im Umfang | Begründung |
| --- | --- |
| Migration oder Abschaltung der bestehenden MAAS-Umgebung | Die produktive Umgebung bleibt unverändert in Betrieb und dient als Vergleichsbasis |
| Produktiver Betrieb der neuen Infrastruktur | Der Nachweis erfolgt als Proof of Concept, nicht als Einführung |
| Vollständige Umsetzung aller Unterrichtsmodule | Eine technisch reduzierte Test-Lernumgebung genügt für den Nachweis des Lebenszyklus |
| Sprachmodellbasierte Entscheidungslogik | Der Agent arbeitet nach festgelegten Regeln, um Abläufe und Fehlerfälle eindeutig prüfen zu können |
| Bedienoberfläche | Die Bedienung erfolgt über die CLI. Eine grafische Oberfläche ist gemäss Projektbeschreibung nicht Teil der Arbeit. |
| Zweite Public Cloud | Eine Plattform genügt, um die Austauschbarkeit über die Adapterschicht zu zeigen |
| GitOps oder Argo CD | Wird in dieser Arbeit nicht behandelt |
| Hochverfügbarkeit, verteilter Storage, produktive Skalierung | Betriebsthemen, die erst bei einer produktiven Einführung relevant werden |
| Hardwarebeschaffung und betriebliche Netzwerkumstellungen | Es wird ausschliesslich vorhandene, freigegebene Hardware verwendet |

### 1.7 Zielgruppe und Lesehinweise

Die Dokumentation richtet sich an die beiden Experten, den Informatikdienst und die HF-Lehrgangsleitung. Wer nur das Ergebnis sucht, findet es in der Zusammenfassung und im Schlusskapitel zur Zielerreichung. Die Analyse der heutigen Bereitstellung und die technischen Entscheide stehen im Kapitel Analyse und Konzept, der Aufbau von Modell, Agent und Adaptern im Kapitel Umsetzung. Das Kapitel Tests und Messungen enthält die Prüfungen und verlinkt die Laufprotokolle. Das Schlusskapitel prüft die Zielerreichung, beantwortet die beiden Forschungsfragen und beurteilt, was sich in einen Betrieb übertragen liesse.

### 1.8 Themenfeldabdeckung

Die Arbeit behandelt Cloud Engineering und Automatisierung anhand von VM-Bereitstellung, Modellvalidierung, Zustandsführung und Plattformadaptern. Die Betriebsbetrachtung bezieht sich auf die verwendete Laborhardware und das AWS Learner Lab.

## 2 Projektmanagement

Dieses Kapitel beschreibt, wie die Arbeit geplant und gesteuert wurde: das Vorgehen in drei Sprints, die Zusammenarbeit mit den Experten, Termine, Backlog, Kapazität, Risiken und die wirtschaftliche Betrachtung. Die drei Sprintkapitel am Ende halten Planung, Verlauf und Bilanz je Sprint fest.

### 2.1 Vorgehensmodell

Ich teile die Arbeit in drei Abschnitte. Sprint 1 umfasste die LernMAAS-Basisläufe, die manuellen Referenzversuche und den Architekturentwurf. In Sprint 2 setzte ich den Agenten und die Plattformadapter um, in Sprint 3 folgten Messung, Bewertung und Abschluss.

Ich führe die Aufgaben im GitHub Project Board. Im Review bespreche ich mit den Experten die gezeigten Ergebnisse und die Prioritäten. In der Retrospektive halte ich fest, was ich an meiner Arbeitsweise ändere. Backlog, Review und Retrospektive lehnen sich an den [Scrum Guide](https://scrumguides.org/scrum-guide.html) an. Die längeren Zeitabschnitte und die Durchführung als Einzelprojekt sind Anpassungen an diese Arbeit.

### 2.2 Organisation und Zusammenarbeit

```mermaid
flowchart TD
    Auftraggeber["TBZ Informatikdienst"] --> Firmenexperte["Kuno Vogt, Firmenexperte"]
    Lehrgang["TBZ Weiterbildung, Lehrgangsleitung"] --> Schulexperte["Thanam Pangri, Schulexperte"]
    Firmenexperte --> Diplomand["Efekan Demirci, Diplomand und Projektleiter"]
    Schulexperte --> Diplomand
```

<small id="abb-01"><em>Abbildung 1: Projektorganisation und Berichtswege</em></small>

Die Arbeit wird als Einzelprojekt durchgeführt. Die bewilligte Projektbeschreibung überträgt mir die technischen Entscheide und die Umsetzung.

| Person und Rolle | Aufgaben | Entscheidungsbefugnisse und Abstimmung |
| --- | --- | --- |
| Efekan Demirci, Diplomand und Projektleiter | Planung, Priorisierung des Backlogs, technische Auswahl, Umsetzung, Tests und Dokumentation | Technische Entscheide innerhalb des bewilligten Umfangs selbst treffen und begründen. Ergebnisse anhand der Akzeptanzkriterien prüfen und zur Beurteilung im Review vorlegen. |
| Kuno Vogt, Firmenexperte und Leiter Informatikdienst | Auftraggeberinteressen vertreten, fachliche und betriebliche Anforderungen einbringen, Ergebnisse beurteilen | Betriebliche Rahmenbedingungen und Prioritäten aus Sicht des Auftraggebers klären. Auswirkungen auf den Auftrag und offene Fragen gemeinsam mit dem Diplomanden und dem Schulexperten abstimmen. |
| Thanam Pangri, Schulexperte | Einhaltung der schulischen Vorgaben begleiten, Projektfortschritt und Ergebnisse beurteilen | Schulische Anforderungen und Vorgaben zur Prüfungsleistung klären. Änderungen am bewilligten Kernumfang gemeinsam mit dem Firmenexperten und dem Diplomanden abstimmen. |

Planung, Priorisierung und Ablaufsteuerung liegen im Einzelprojekt bei mir. Eine getrennte Besetzung der Rollen Product Owner und Scrum Master besteht nicht. Änderungen an Zielen oder zugesagten Ergebnissen werden mit beiden Experten abgestimmt.

#### Ergebnisprüfung und Abnahme

Ich prüfe die Akzeptanzkriterien und dokumentiere den fachlichen Abschluss einer Story mit den zugehörigen Nachweisen. Der Status Done bezeichnet diesen Bearbeitungsstand. Die Beurteilung durch die Experten wird beim Review separat festgehalten.

Mit Kuno Vogt bespreche ich den Projektstand im wöchentlichen 1:1. Für Fragen und Ergebnisse, die beide Experten betreffen, haben wir den gemeinsamen Teams-Kanal vereinbart.

### 2.3 Termine und Meilensteine

Der bewilligte Projektzeitraum beginnt am 11.09.2026. Die operative Wochenplanung beginnt am Montag, 14.09.2026, und umfasst 14 Wochen bis zur Abgabe am 18.12.2026. Für die drei Reviews liegen konkrete Termine vor. Der Kolloquiumstermin ist noch mit der Schule zu bestätigen.

Die GitHub-Milestones bündeln die User Stories nach Sprint. Die Bearbeitungsstände werden in den jeweiligen Sprintkapiteln erläutert.

![Milestone-Übersicht der drei Sprints](bilder/projektmanagement/milestones.png)

<small id="abb-02"><em>Abbildung 2: Milestone-Übersicht der drei Sprints</em></small>

| Abschnitt | Zeitraum | Ergebnis am Ende |
| --- | --- | --- |
| Sprint 1 | 14.09. bis 18.10.2026 | Ausgangsmessungen, lokaler Referenzlauf, AWS-Smoke-Test und Architekturentwurf |
| Sprint 2 | 19.10. bis 15.11.2026 | Modell und Agent, vollständiger lokaler Lebenszyklus sowie automatisiertes create, status und delete auf AWS |
| Sprint 3 | 16.11. bis 18.12.2026 | AWS-Reset und Wiederaufnahme, sechs formale PoC-Läufe, Bewertung und Abgabe |

| ID | Meilenstein | Plantermin | Erforderlicher Stand |
| --- | --- | --- | --- |
| M0 | Arbeitsbeginn | 14.09.2026 | Die Experten haben den Antrag geprüft; Projektstart ohne separates Kickoff-Meeting |
| M1 | Erstes Review | 23.10.2026 | Durchgeführt; positive Rückmeldung und Priorität für den lokalen Lebenszyklus festgehalten |
| M2 | Zweites Review | 18.11.2026 | Vollständiger lokaler Durchlauf und automatisierter AWS-Durchstich demonstrierbar |
| M3 | Scope-Freeze | 04.12.2026 | Kernfunktionen stehen; danach Fehlerkorrekturen, Messungen und Abschluss |
| M4 | Drittes Review | 16.12.2026 | Sechs erfolgreiche PoC-Läufe und Bewertung dokumentiert |
| M5 | Abgabe | 18.12.2026 | Dokumentation, Management Summary, Ehrenwort und vereinbarte Abgabeunterlagen fertig |
| M6 | Kolloquium | Mit Schule bestätigen | Präsentation, kurze Demo und vorbereitete Ersatznachweise verfügbar |

Die Reviewtermine sind fest vereinbart, alle Uhrzeiten gelten für Zürich. Die Aufgaben mit ihren Start- und Enddaten stehen im [GitHub-Zeitplan](https://github.com/users/Cancani/projects/7/views/2), die Sprintplanungen in den Kapiteln zu [Sprint 1](#210-sprint-1), [Sprint 2](#211-sprint-2) und [Sprint 3](#212-sprint-3).

| Review | Termin | Durchführung |
| --- | --- | --- |
| 1 | Freitag, 23.10.2026, 11:30 bis 12:00 Uhr | Vor Ort, durchgeführt |
| 2 | Mittwoch, 18.11.2026, 16:00 bis 17:00 Uhr | Online, durchgeführt |
| 3 | Mittwoch, 16.12.2026, 15:00 Uhr | Online |

Die Sprintzeiträume geben die ursprüngliche Planung wieder. Das erste Review fand nach dem Ende von Sprint 1 statt.

### 2.4 Backlog und Prioritäten

Die laufenden Aufgaben steuere ich über das öffentliche [Project Board](https://github.com/users/Cancani/projects/7). Die [Milestones](https://github.com/Cancani/diplomarbeit/milestones) bündeln die Issues nach Sprint und führen die jeweiligen Endtermine. Die Karten enthalten Sprint, Story Points, Priorität, Epic sowie Start- und Enddatum. Die Statusspalten werden wie folgt verwendet:

| Status | Bedeutung und Übergang |
| --- | --- |
| Backlog | Geplante Aufgabe, deren Bearbeitung noch nicht begonnen hat. |
| Ready | Aufgabe ist für die Bearbeitung vorbereitet: Ziel, prüfbare Kriterien, Zuordnung und notwendige Voraussetzungen sind geklärt. |
| In Progress | Aufgabe wird aktiv bearbeitet. Offene Fragen und Hindernisse werden im Issue sichtbar gehalten. |
| Done | Akzeptanzkriterien und Abschlussnachweise sind erfüllt, Änderungen geprüft und Dokumentation nachgeführt. Issue-Abschluss und Boardstatus müssen zusammenpassen. |

Die Backlog-Ansicht zeigt die Aufgaben vor ihrer Einordnung in die Bearbeitung. Sprint, Story Points und weitere Merkmale sind auf den Karten sichtbar.

![Project Board mit Aufgaben im Backlog](bilder/projektmanagement/board-backlog.png)

<small id="abb-03"><em>Abbildung 3: Project Board mit Aufgaben im Backlog</em></small>

Die [User-Story-Vorlage](https://github.com/Cancani/diplomarbeit/blob/main/.github/ISSUE_TEMPLATE/01_user_story.yml) enthält die Definition of Ready und die Definition of Done. Eine entfallene Aufgabe wird mit Begründung geschlossen und in der Sprintbilanz separat ausgewiesen. Ein geschlossener Issue zählt dadurch nicht automatisch als fachlich erbrachtes Ergebnis.

Die Tabellen zeigen die ursprüngliche Sprintzuordnung. Die Ergebnisse stehen in den jeweiligen Sprintabschnitten.

Die ursprüngliche Planung umfasst 38 Stories mit 111 Story Points. US05 ist gemäss [Entscheid im Issue](https://github.com/Cancani/diplomarbeit/issues/5) entfallen; zusätzliche Wochenberichte werden nur bei ausdrücklichem Bedarf erstellt. Der Eintrag bleibt hier zur Nachvollziehbarkeit der ursprünglichen Planung erhalten.

Die Epics bündeln Initialisierung (E1), IST-Aufnahme (E2), lokale Plattform (E3), AWS-Vorbereitung (E4), Fachmodell (E5), Agent (E6), Adapter (E7), Validierung (E8), Bewertung (E9), Betrieb und Schulung (E10) sowie Architektur und Abschluss (E11).

#### Sprint 1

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

#### Sprint 2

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

#### Sprint 3

13 Stories, 38 Story Points.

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
| US35 | Schulungsunterlage und Einführung | E10 | 3 | Should |
| US36 | Dokumentation finalisieren, Management Summary, Ehrenwort | E11 | 3 | Must |
| US37 | Kolloquiumspräsentation und Demo-Skript | E11 | 3 | Must |


Must bezeichnet die verbindlichen Ergebnisse und ihre notwendigen Arbeitsschritte. Die Tabellen zeigen die ursprüngliche Priorisierung, in der US35 als ergänzende Einführung noch ein Should war. Nach dem zweiten Review wurde die Schulung mit Durchführung und Feedbackauswertung für [Sprint 3](#212-sprint-3) verbindlich eingeplant. Das Runbook bleibt auch bei Zeitdruck vollständig und enthält Aufbau, Bedienung, Fehleranalyse und Abbau. Eine knappe Beurteilung der Produktivübertragbarkeit bleibt ebenfalls bestehen. Zusätzliche Workshops, doppelte Grafiken und ausführliche Wiederholungen werden zuerst gekürzt.

### 2.5 Aufwand und Kapazität

Für die Planung rechnete ich mit 14 Stunden pro Woche. Über 14 Wochen ergibt das 196 Stunden. Die Stunden habe ich nicht laufend erfasst; eine rückblickende Schätzung von rund 200 Stunden steht in der [wirtschaftlichen Betrachtung](#29-wirtschaftliche-betrachtung). Die Arbeit erfolgt gemäss bewilligter Projektbeschreibung ausserhalb der bezahlten TBZ-Arbeitszeit und im vorgesehenen Rahmen an Schultagen.

Ich schätze Aufwand und Unsicherheit mit 1, 2, 3, 5 oder 8 Story Points. Als Bezug dient US01 mit zwei Punkten. Für die Planung setzte ich acht Punkte pro Woche an.

| Sprint | Wochen | Orientierungsbudget | Ursprünglicher Backlog | Differenz |
| --- | --- | --- | --- | --- |
| 1 | 5 | 40 SP | 38 SP | -2 SP |
| 2 | 4 | 32 SP | 35 SP | +3 SP |
| 3 | 5 | 40 SP | 38 SP | -2 SP |
| Gesamt | 14 | 112 SP | 111 SP | -1 SP |

### 2.6 Arbeitsweise und Qualität

#### Ablagestruktur

Die fachliche Dokumentation steht in dieser Datei. Code, Testdaten und Originalprotokolle liegen separat im Repository:

| Ablage | Inhalt |
| --- | --- |
| `docs/dokumentation.md` | Projektbericht mit Planung, Entscheiden, Umsetzung und Ergebnissen |
| `docs/nachweise/`, `docs/messungen/` | Systemausgaben, Laufprotokolle und verwendete Manifeste |
| `modell/` | JSON-Schema, YAML-Beispiele und Validierung |
| `agent/` | CLI, Konfiguration, Lebenszyklus, SQLite, MCP-Client und Statusserver |
| `adapter/` | MCP-Werkzeugvertrag, Server sowie KubeVirt- und AWS-Aufrufe |
| `gemeinsam/` | Prozesssperre für Agent und Adapter |
| `scripts/` | Hilfswerkzeuge für Messungen, Modellprüfung und Repository-Prüfung |
| `tests/` | Automatisierte Tests des vorhandenen Codes |
| `.github/`, `mkdocs.yml`, `requirements-docs.txt` | Vorlagen und Veröffentlichung der Dokumentation |
| `requirements.txt` | Festgeschriebene Abhängigkeiten von Modellprüfung, Agent und MCP |

README und Einstiegsseite verweisen auf diese Dokumentation.

#### Vorgehen und Prüfungen

Ich bearbeite Aufgaben anhand der Akzeptanzkriterien im Issue. Zu einer technischen Änderung gehören die passenden Tests und, bei Aufrufen auf den Zielplattformen, die Laufprotokolle. Ich fasse zusammengehörige Änderungen in kleinen Commits auf `main` zusammen.

Der [Dokumentationsworkflow](https://github.com/Cancani/diplomarbeit/blob/main/.github/workflows/docs.yaml) prüft Repository-Konsistenz, Tests und den MkDocs-Build. GitHub Pages veröffentlicht die Dokumentation nach erfolgreicher Prüfung.

Der Lauf vom 10.12.2026 nach dem Commit mit den eingefügten Abbildungen war erfolgreich. Die Übersicht zeigt die beiden Jobs build und deploy mit Status und Dauer.

![GitHub Actions mit dem erfolgreichen Lauf des Workflows docs.yaml, Jobs build und deploy grün](bilder/screenshots/docs-workflow-lauf.png)

<small id="abb-04"><em>Abbildung 4: Erfolgreicher Lauf des Dokumentationsworkflows mit den Jobs build und deploy</em></small>


### 2.7 Projektstand und Berichte

Die Projektbeschreibung sieht ein laufend geführtes Projektjournal vor. Nach Rückmeldung von Thanam Pangri ist ein regelmässiges Wochenjournal nicht erforderlich, und Kuno Vogt braucht es als Firmenexperte nicht, weil er den Stand in den wöchentlichen 1:1-Sitzungen erfährt. Ein Journal wäre erst dann nötig gewesen, wenn die Arbeit vom Plan abgewichen wäre und die Abweichung hätte nachvollzogen werden müssen. Deshalb habe ich [US05 gestrichen](https://github.com/Cancani/diplomarbeit/issues/5). An die Stelle des Journals treten die Issues mit Aufgaben und Abschlussnachweisen, die Commit-Historie, die automatischen Prüfungen der CI und die Sprintkapitel mit Review und Retrospektive. Die Fachkapitel ordnen die Laufprotokolle den jeweiligen Versuchen zu. Die Experten konnten den Stand jederzeit im öffentlichen Board und in der veröffentlichten Dokumentation einsehen.

#### Verlauf und Entscheide

Die folgende Tabelle fasst die Stationen der Arbeit vom Start bis zur Abgabe mit den jeweils getroffenen Entscheiden zusammen. Die Entscheide aus den Reviews sind in den Reviewabschnitten der Sprintkapitel ausführlich festgehalten.

| Datum | Ereignis | Entscheid |
| --- | --- | --- |
| 14.09.2026 | Arbeitsbeginn, Repository und Dokumentationspipeline angelegt | Kein separates Kickoff; operative Planung ab Montag 14.09. in drei Sprints zu fünf, vier und fünf Wochen |
| 23.10.2026 | Erstes Review vor Ort | Erste Priorität hat der vollständige Lebenszyklus auf KubeVirt; MCP wird weiterverfolgt und im Verlauf bewertet; der Agent bleibt regelbasiert, ein Sprachmodell wird nicht zur Anforderung; AWS bleibt Bestandteil; Projektstand in den 1:1-Sitzungen und im Teams-Kanal |
| 26.10.2026 | Erster Commit des Agenten, CLI-Grundgerüst | Beginn der fünf Entwicklungswochen für Agent, Adapter und MCP-Anbindung |
| 18.11.2026 | Zweites Review online | CLI vereinheitlichen, Übersicht ohne Einzelauswahl, Statusausgabe nach VMs und Ressourcen trennen; Schulung verbindlich mit Feedbackauswertung; RASCI abstimmen; Projektantrag bleibt Umfang, Scope-Freeze am 04.12. bestätigt |
| 23.11.2026 | RASCI-Entwurf für Aufbau, Übergabe und Betrieb | Entwurf beiden Experten zur Abstimmung vorgelegt |
| 29.11.2026 | Letzte Funktionsänderung am Agenten, paralleles Erstellen auch auf AWS | Danach nur noch Messwerkzeug, Dokumentation und Aufräumen |
| 03.12.2026 | Schulung mit einer Lehrperson, beide Experten anwesend | Textänderungen auf der Schulungsseite umgesetzt; Vorschläge mit Codeänderung zurückgestellt |
| 04.12.2026 | Scope-Freeze | Keine Änderung mehr an Agent und Adaptern; Kernumfang und Abgabetermin bleiben |
| 06.12.2026 | Formale Serien auf KubeVirt und AWS, Wiederholung der LernMAAS-Basisserie | Sechs gültige Läufe als Nachweis; die Wiederholungsserie b05 bis b07 ist die Vergleichsbasis |
| 07.12.2026 | Messung und Bewertung der MCP-Anbindung | Gewichte und Skala vor der Messung festgelegt; Ergebnis zugunsten des direkten Aufrufs akzeptiert |
| 16.12.2026 | Drittes Review online | Vorgesehen: Beurteilung der Übertragbarkeit durch die Experten, Abschluss der Stories im Board |
| 18.12.2026 | Abgabe | Vorgesehen: Dokumentation, Management Summary und Ehrenwort |

#### Sprintbilanz

Die Sprintbilanz stellt den geplanten Umfang je Sprint dem fachlichen Stand am 12.12.2026 gegenüber. Die Issues im Board werden nach dem dritten Review geschlossen, die Zwischenbilanz vor dem ersten Review steht im Kapitel zu Sprint 1.

| Sprint | Geplant | Fachlich abgeschlossen | Verschoben oder entfallen | Offen am 12.12.2026 |
| --- | --- | --- | --- | --- |
| Sprint 1 | 16 Stories, 38 SP | 15 Stories, 37 SP; US16 nach dem Review abgeschlossen | US05 entfallen, 1 SP | Keine |
| Sprint 2 | 9 Stories, 35 SP | 9 Stories, 35 SP; dazu US25 mit 5 SP aus Sprint 3 vorgezogen | Keine | Keine |
| Sprint 3 | 13 Stories, 38 SP | 11 Stories, 32 SP; davon US25 bereits in Sprint 2, US26 bis US35 in Sprint 3 | Keine | US36 Abschluss der Dokumentation und US37 Kolloquium, zusammen 6 SP |

Von den 111 geplanten Story Points sind 104 fachlich abgeschlossen, 1 Punkt ist entfallen und 6 Punkte sind bis zur Abgabe und zum Kolloquium offen. Die Schulung US35 hat nach dem zweiten Review mehr Aufwand erhalten, als die ursprünglichen 3 SP abbilden; den Planwert habe ich nicht neu geschätzt.

### 2.8 Änderungen und Risiken

Technische Entscheide werden im betroffenen Kapitel festgehalten. Änderungen an Zielen oder zugesagten Ergebnissen werden den Experten mit ihren Auswirkungen vorgelegt. Die Risikobewertung unterstützt diese Steuerung: Eintrittswahrscheinlichkeit (EW) und Auswirkung (AW) werden jeweils von 1 bis 5 eingeschätzt. Das Produkt bestimmt die Priorität; Werte ab 12 erhalten besondere Aufmerksamkeit. Die Spalte Stand hält fest, ob ein Risiko beobachtet wird, eingetreten ist oder entschärft wurde.

| ID | Risiko | EW | AW | Wert | Behandlung und Auslöser | Stand |
| --- | --- | ---: | ---: | ---: | --- | --- |
| R01 | Technische Komplexität von Agent, MCP und zwei Plattformen | 4 | 4 | 16 | Frühe Durchstiche und kleine Umsetzungsschritte. Nach zwei blockierten Arbeitseinheiten Alternativweg prüfen; überzogene Schätzungen machen die Blockade sichtbar. | Beobachtet |
| R02 | Cloud-Berechtigungen, Quotas und Kosten | 3 | 3 | 9 | Einzel-VM-Smoke-Test bestanden, Budgetwarnungen bei USD 25 und USD 40 eingerichtet. Ressourcen nach jedem Test abbauen; Quota-Fehler und Kostenstand beobachten. | Beobachtet |
| R03 | Umfang überschreitet die verfügbare Zeit | 4 | 5 | 20 | Kernumfang priorisieren, optionale Ausarbeitung zuerst kürzen. Scope-Freeze am 04.12.2026 umgesetzt; verschobene Zwischenziele früh mit den Experten besprechen. | Eingetreten |
| R04 | Netzwerk und Berechtigungen für den Zugang zu den Zielsystemen | 1 | 3 | 3 | Im Auftragsblatt als mittleres Risiko geführt, in der ersten Bewertung dieser Dokumentation mit dem Wert 8. Fernzugang, Clusterzugang und AWS-Konto wurden vor Sprint 1 verifiziert; ein späterer Ausfall des Zugangs wird unter R11 behandelt. | Entschärft vor Sprint 1 |
| R05 | Restressourcen oder Abweichung zwischen gespeichertem und tatsächlichem Zustand | 3 | 3 | 9 | Ressourcen-IDs nach jedem Erstellungsschritt speichern und Endzustände abfragen. Ein verbliebener Datenträger oder ein unvollständiger Abbau führt zum Fehler. | Beobachtet |
| R06 | Ausfall des lokalen Hosts | 2 | 3 | 6 | Konfiguration sichern. `kvcontrol` ist als Ersatz vorgesehen und wird vor einem tatsächlichen Einsatz mit einem eigenen Referenzlauf geprüft. | Beobachtet |
| R07 | Reviewtermine kommen nicht rechtzeitig zustande oder fallen aus | 2 | 3 | 6 | Die drei Termine liegen vor. Bei einem Ausfall zeitnah einen Ersatz abstimmen und Auswirkungen auf Rückmeldungen und nächste Schritte prüfen. | Beobachtet |
| R08 | Dokumentation läuft der Umsetzung hinterher | 3 | 4 | 12 | Änderungen zusammen mit der betroffenen Story dokumentieren. Vor jedem Review aktuellen Stand, alte Aussagen und Nachweislinks abgleichen. | Beobachtet |
| R09 | Änderungen im MCP-Umfeld | 3 | 3 | 9 | Verwendete Versionen festschreiben und Adaptervertrag klein halten. Inkompatible Änderungen zuerst im isolierten Test prüfen. | Beobachtet |
| R10 | Weniger Zeit durch Krankheit oder berufliche Engpässe | 3 | 4 | 12 | Wochenkapazität prüfen. Wenn zwei Wochen lang wesentliche Sprintaufgaben nicht vorankommen, Planung und optionale Ausarbeitung prüfen und den Firmenexperten informieren. | Beobachtet |
| R11 | Remote-Zugang fällt nach Neustart oder Netzwerkänderung aus | 3 | 4 | 12 | Adressierung und DHCP-Zuordnung abstimmen. Vor Änderungen Konfiguration sichern; anschliessend WireGuard, SSH und Clusterzugang prüfen. | Beobachtet |

Die Werte sind Planungseinschätzungen. Der Ersatzhost wurde in der Arbeit nicht gebraucht; sein eigener Referenzlauf steht aus.

R04 führt das signierte Auftragsblatt ohne Zahlenwert als mittleres Risiko. In der ersten Bewertung dieser Dokumentation hatte ich es mit dem Wert 8 eingestuft. Vor Sprint 1 konnte ich den Zugang zu den Zielsystemen verifizieren, der Fernzugang, der Clusterzugang und das AWS-Konto standen bereit. Das Risiko ist damit entschärft und bleibt mit tiefem Wert in der Tabelle, weil es im Auftragsblatt enthalten ist.

R03 ist eingetreten. Der Umfang hat die verfügbare Zeit überschritten, und die vorgesehene Behandlung wurde angewendet. Der Scope-Freeze gilt seit dem 04.12.2026. Seither sind Agent, Adapter, Modell und Prozessschutz unverändert, die letzte Funktionsänderung ist vom 29.11.2026. Danach kamen nur das Messwerkzeug für die formalen Serien mit seinen Tests und am 11.12.2026 das Aufräumen nicht mehr benötigter Skripte und Tests dazu. Die Vorschläge aus dem Schulungsfeedback, die eine Änderung am Agenten bedeuten würden, sind zurückgestellt. Gekürzt wurden das Wochenjournal US05 und der Netzwerkweg über Multus mit einer Adresse im Labornetz, der für den Proof of Concept verworfen ist und im Ausblick als produktionsnaher Weg behandelt wird. Der Kernumfang und die Abgabe am 18.12.2026 bleiben bestehen.

Die Risikomatrix stellt die aktuelle Bewertung aller elf Risiken dar. R03 ist als eingetreten markiert, der Pfeil bei R04 führt von der ersten Bewertung mit dem Wert 8 zum heutigen Wert 3.

![Risikomatrix mit allen elf Risiken, R03 eingetreten, R04 seit der ersten Bewertung gesunken](bilder/projektmanagement/risikomatrix.png)

<small id="abb-05"><em>Abbildung 5: Risikomatrix mit Stand der elf Risiken</em></small>

### 2.9 Wirtschaftliche Betrachtung

Die wirtschaftliche Betrachtung stellt den Entwicklungsaufwand des Agenten der Zeitersparnis je Bereitstellung gegenüber und leitet daraus ab, nach wie vielen Semestern sich die Entwicklung amortisiert. Gemessene Entwicklungsstunden liegen nicht vor. Der Aufwand beruht deshalb auf meiner rückblickenden Schätzung einer typischen Projektwoche, die Zeitersparnis stammt aus den Messserien, und die Zahl der Bereitstellungen stammt aus den Ereignistabellen der LernMAAS-Anlage. Alle Eingangsgrössen stehen in der folgenden Tabelle und lassen sich einzeln ersetzen.

| Grösse | Wert | Herkunft |
| --- | --- | --- |
| Arbeitszeit je Projektwoche | rund 20 h in den fünf Entwicklungswochen, rund 11 h in den übrigen neun Wochen | Rückblickende Schätzung: der Mittwoch als ganzer Labortag mit 8 h, dazu Abende und Wochenende, in den Entwicklungswochen deutlich mehr als sonst. Die Zeit wurde nicht erfasst. |
| Stundensatz | CHF 100 | Annahme als runder interner Ansatz für Entwicklung und Bedienung. Ein anderer Satz verändert die Frankenbeträge proportional, die Amortisationsdauer in Semestern bleibt gleich. |
| Zeitersparnis je Maschine | 409 s | Median des LernMAAS-Aufbaus von 515,461 s in der Wiederholungsserie b05 bis b07 ohne den Abschnitt von `Ready` bis `Deploying`, abzüglich Median des Agenten auf KubeVirt von 106,058 s. |
| Maschinen je Semester | 200 | Mittel der drei vollen Semester FS 2025 bis FS 2026 aus den [MAAS-Ereignistabellen](nachweise/maas-deployments-20261211.md): 612 Maschinen in 26 Klassenumgebungen, wenn der Juli zum folgenden Herbstsemester zählt; 684 Maschinen in 29 Klassenumgebungen, wenn er wie in der Auswertung zum Frühlingssemester zählt. Ich rechne mit dem tieferen Wert. |
| Klassenumgebungen je Semester | rund 9 | Dieselbe Auswertung, 26 Klassenumgebungen in drei Semestern mit im Mittel 24 Maschinen. |
| Nutzungsdauer | 6 Semester | Annahme von drei Jahren für eine Bereitstellungslösung im Labor. Die geplante Nachfolgeplattform ist mit fünf Jahren Herstellersupport offeriert, also für zehn Semester; die Rechnung bleibt beim kürzeren Horizont. |

**Entwicklungsaufwand**

Die Entwicklung von Agent, KubeVirt-Adapter, AWS-Adapter und MCP-Anbindung fand in den fünf Wochen von Ende Oktober bis Ende November 2026 statt; der Zeitraum ergibt sich aus der Git-Historie mit dem ersten Commit des Agenten am 26.10. und der letzten Funktionsänderung am 29.11.2026. Mit rund 20 h je Woche ergibt das rund 100 h für die vier Bausteine zusammen. Eine Aufteilung nach Baustein ist nicht möglich, weil ich in denselben Wochen an mehreren Bausteinen gearbeitet habe. Das Fachmodell, die Messwerkzeuge und die Schulungsseite entstanden ausserhalb dieser fünf Wochen und zählen nicht zu den 100 h.

Über das ganze Projekt vom 14.09. bis zur Abgabe am 18.12.2026 kommen zu den fünf Entwicklungswochen neun Wochen mit Analyse, Messungen, Dokumentation, Reviews und Schulung. Mit rund 11 h je Woche, also dem Labortag und wenigen Abendstunden, ergeben sie rund 100 h. Der Gesamtaufwand liegt damit bei rund 200 h und entspricht in etwa der geplanten Kapazität von 196 h aus 14 Wochen zu 14 h. Die Verteilung weicht von der Planung ab: In den Entwicklungswochen lag die Zeit über dem Planwert, in den übrigen Wochen darunter. Die Schätzung ist mit einer Unsicherheit von etwa einem Viertel zu lesen; bei 75 h oder 125 h Entwicklungsaufwand verschieben sich die folgenden Amortisationsdauern entsprechend.

**Amortisation**

| Rechenschritt | Wert |
| --- | --- |
| Entwicklungsaufwand der vier Bausteine | rund 100 h, entsprechend CHF 10 000 |
| Ersparnis je Maschine | 409 s, entsprechend 0,114 h oder rund CHF 11 |
| Ersparnis je Semester bei 200 Maschinen | 22,7 h, entsprechend rund CHF 2 270 |
| Amortisation | rund 4,4 Semester |

Mit dem AWS-Median von rund 61 s beträgt die Ersparnis 455 s je Maschine, 25,3 h je Semester und die Amortisation rund 4,0 Semester. Bei 100 Maschinen je Semester verdoppelt sich die Dauer auf rund 9 Semester. Rechnet man den Abbau ein, der mit dem Agenten auf KubeVirt im Median rund 47 s dauert und auf LernMAAS rund 17 s, sinkt die Ersparnis je Maschine auf rund 380 s und die Amortisation steigt auf rund 4,7 Semester. Alle Varianten liegen innerhalb der angenommenen Nutzungsdauer von sechs Semestern.

**Einordnung**

Die 409 s sind die Differenz der Durchlaufzeit einer einzelnen VM, nicht gemessene Arbeitszeit. Während des Commissionings und der Bereitstellung auf LernMAAS kann die Lehrperson anderes tun, und `createvms` erstellt mit einem Aufruf die Maschinen einer ganzen Klasse, die danach gleichzeitig bereitgestellt werden. Auch der Agent erstellt eine Gruppe parallel. Wird die Ersparnis deshalb je Klassenumgebung statt je Maschine gezählt, fällt sie bei rund 9 Klassenumgebungen je Semester nur noch rund 9 Mal an, also rund 1 h je Semester, und die Entwicklung amortisiert sich innerhalb der Nutzungsdauer nicht. Wie stark sich die Durchlaufzeit bei einer ganzen Klasse gegenüber der Einzel-VM verändert, habe ich auf keiner der Plattformen gemessen. Die Rechnung je Maschine ist deshalb eine Obergrenze der Ersparnis an Durchlaufzeit.

Als Untergrenze dient die aktive Bedienzeit: In der LernMAAS-Basisserie dauerte das Auslösen in der Oberfläche im Median rund 17 s, mit dem Agenten lag die aktive Zeit für Aufbau und Abbau zwischen 3 und 15 s. Die Differenz liegt unter einer Minute je Maschine, und auch auf dieser Grundlage amortisiert sich die Entwicklung innerhalb der Nutzungsdauer nicht. Der Nutzen des Agenten liegt nach den Messungen in der kürzeren Durchlaufzeit, in der automatischen Prüfung der Bereitschaft, in der Nachkontrolle des Abbaus und in der Wiederaufnahme nach Fehlern. Die vor der Schulung befragte Lehrperson nannte als heutige Schwierigkeit das fehlerhafte Erstellen von VMs; eine ausgefallene Lektion wegen einer unvollständigen Klassenumgebung kostet mehr Zeit als alle hier gerechneten Ersparnisse eines Semesters, lässt sich aus den vorliegenden Daten aber nicht in einer Häufigkeit ausdrücken. Diese Wirkungen sind in der Rechnung nicht bewertet.

Aus Sicht der TBZ als Betreiberin steht die Rechnung zudem in einem anderen Zusammenhang. Die Ablösung der bestehenden LernMAAS-Anlage wurde im ersten Review als betrieblicher Hintergrund genannt. Auf einer Nachfolgeplattform muss ein Bereitstellungsweg ohnehin neu aufgebaut werden. Die Entwicklungskosten des Agenten wären dann nicht dem heutigen Verfahren gegenüberzustellen, sondern dem Aufwand für einen anderen neuen Bereitstellungsweg.

**Hardware**

Der Proof of Concept lief auf dem vorhandenen Server `dl380-01`, einem HP ProLiant DL380 Gen9 aus dem Jahr 2015, der mir exklusiv zur Verfügung stand. Eine Beschaffung war laut Projektbeschreibung nicht vorgesehen, und der Schule sind durch die Arbeit keine Kosten entstanden. Anschaffungswert und Abschreibung des Servers habe ich nicht erhoben; sie fallen unabhängig von dieser Arbeit an, und der Agent verursacht keine zusätzliche Hardwareinvestition. Dasselbe gilt für die geplante Nachfolgeplattform der TBZ-Cloud: Deren Beschaffung ist ein eigener Entscheid der TBZ mit eigenem Budget, der ohne diese Arbeit ansteht; nach den Offerten vom November 2026 umfasst sie zwei Server mit je 96 Kernen und 768 GB Arbeitsspeicher sowie fünf Jahre Herstellersupport. Der Entwicklungsaufwand des Agenten ist gegenüber dieser Investition klein, und der Agent würde die beschaffte Plattform nutzen, ohne sie zu vergrössern.

Beim Ressourcenbedarf unterscheiden sich die Verfahren nicht in der Menge, sondern im Ort. Die heutige LernMAAS-Anlage verteilt die Maschinen einer Klasse auf fünf Racks mit kleinen Virtualisierungshosts, der Proof of Concept bündelt sie auf einem Server. Ob die Bündelung Strom spart, hängt von der Auslastung der Hosts ab und wurde nicht gemessen; Stromverbrauch und CO₂-Wirkung liegen für beide Verfahren nicht vor. Der Einzel-VM-Versuch liefert zudem keine Daten zur Auslastung bei mehreren gleichzeitigen Lernumgebungen. Eine Aussage zur Nachhaltigkeit ist deshalb erst nach einer Messung mit einer ganzen Klasse auf der Nachfolgeplattform möglich.

**Skalierbarkeit im Betrieb**

Massgebend für die Skalierung ist nicht die Umgebung des Proof of Concept, sondern der Betrieb, den die TBZ auf der Nachfolgeplattform führen würde. Eine Klassenumgebung umfasst im Mittel 24 Maschinen; mit den Modulprofilen von 1 bis 4 Kernen und 2 bis 7,5 GiB Arbeitsspeicher belegt sie zwischen 24 und 96 Kernen und zwischen 48 und 180 GiB Arbeitsspeicher. Zwei Server mit je 96 Kernen und 768 GB tragen damit mehrere Klassen gleichzeitig, bei Kernen mit der üblichen Überbuchung. Die Grenze von 30 Läufen je Zustandsdatenbank ist eine Festlegung des Proof of Concept und keine Eigenschaft der Plattform; für den Betrieb mit mehreren Klassen müsste sie nach einem Lastversuch neu gesetzt werden, der in dieser Arbeit nicht durchgeführt wurde. Auf AWS würde die TBZ ein reguläres Konto verwenden; dort skaliert die Bereitstellung über die Kontingente des Kontos, und die Kosten wachsen linear mit Maschinen und Stunden. Mehr Klassen je Semester verkürzen die Amortisation proportional, weil der Entwicklungsaufwand nicht mit der Zahl der Bereitstellungen wächst.

**Sicht der Beteiligten**

Die Beteiligten bewerten die Rechnung unterschiedlich. Für die Lehrpersonen zählt die Zeit je Lektion, also die kürzere Durchlaufzeit und die Prüfung der Bereitschaft vor dem Unterricht. Für den Informatikdienst als Auftraggeber zählen Pflege, Support und die Frage, wer den Agenten nach der Arbeit betreibt; diese Kosten sind hier nicht bewertet und entscheiden über den Betrieb. Für die HF-Leitung zählt, dass der Agent auf der Nachfolgeplattform ohne zusätzliche Investition läuft und die Bereitstellung über die Lebensdauer der Plattform unabhängig von einzelnen Personen nachvollziehbar bleibt.

**Laufende Kosten im Betrieb**

Im Proof of Concept lief AWS im Academy Learner Lab mit einem Guthaben von USD 50 und höchstens neun gleichzeitigen Instanzen. Das ist eine Randbedingung der Messung und keine Aussage über den Betrieb; dort würde die TBZ ein reguläres Konto zu Listenpreisen verwenden. Auf KubeVirt entstehen je Bereitstellung keine zusätzlichen Kosten, solange Kerne, Arbeitsspeicher und Speicher der Plattform ausreichen; ein grösseres Modulprofil ändert daran nichts.

Auf AWS kostet die Referenz-VM nach der [Preisabschätzung](#364-preisabschatzung-der-referenz-vm) rund USD 0,027 je Stunde, mit der dort verwendeten Umrechnungsbasis rund CHF 0,022. Die Schätzung gilt für die Referenzgrösse des Proof of Concept mit 2 vCPU, 2 GiB Arbeitsspeicher, 12 GiB Datenträger und einem einzelnen HTTP-Dienst. Die 28 Modulprofile der gesicherten LernMAAS-Konfiguration verlangen 1 bis 4 Kerne, 2 bis 7,5 GiB Arbeitsspeicher und 8 bis 32 GB Datenträger; die Hälfte kommt mit 2 GiB aus, zehn Profile brauchen 3,5 GiB und zwei Profile 7,5 GiB. Nach der veröffentlichten Preisliste kostet die nächste Instanzgrösse mit 4 GiB rund das Doppelte und die Grösse mit 8 GiB rund das Vierfache der Referenz, dazu kommt der grössere Datenträger. Die folgende Tabelle rechnet das für eine Klasse mit 24 Maschinen und einen Unterrichtstag von vier Stunden hoch.

| Szenario auf AWS | Rechenansatz | USD je Unterrichtstag | USD je Semester bei rund 9 Klassenumgebungen |
| --- | --- | ---: | ---: |
| Referenzprofil, 2 GiB | 24 Maschinen, 4 h, USD 0,027 je Stunde | rund 2,60 | rund 24 |
| Profil mit 4 GiB | rund doppelter Stundenpreis | rund 5 | rund 45 |
| Profil mit 8 GiB | rund vierfacher Stundenpreis | rund 9 | rund 80 |
| Vergessener Abbau, Referenzprofil | 24 Maschinen laufen eine Woche durch | rund 110 je Woche | |

Die Beträge sind Schätzungen nach Listenpreis und keine abgerechneten Werte; Datenverkehr, Steuern und weitere Dienste sind nicht enthalten. Der grösste Kostentreiber auf AWS ist nicht die Instanzgrösse, sondern der Abbau: Eine Klasse, die nach dem Unterricht eine Woche weiterläuft, kostet mehr als ein ganzes Semester mit diszipliniertem Abbau. Der Agent setzt genau dort an, weil `delete` den Abbau mit einer Nachkontrolle abschliesst und der Status offene Läufe zeigt. Die drei formalen AWS-Läufe ergaben mit demselben Ansatz zusammen rund USD 0,014.

**Nicht bewertete Kosten**

Nicht in Franken bewertet sind die Pflege des Agenten mit Updates von Python-Abhängigkeiten, MicroK8s und KubeVirt, der Betrieb der Plattform selbst, der Support bei Störungen und die Einführung weiterer Lehrpersonen. Die Schulung dauerte 45 Minuten je Lehrperson, ihre Vorbereitung ist in den 200 h enthalten. Für Pflege und Betrieb ist zum Zeitpunkt der Abgabe keine Rolle bestimmt; dieser Punkt wird bei der Übertragbarkeit behandelt. Solange diese Rolle fehlt, fallen die Kosten nicht an, aber die Lösung bleibt ein Versuch.

### 2.10 Sprint 1

#### Sprint 1 Planung

**Zeitraum:** 14.09. bis 18.10.2026. Das zugehörige Review fand in der anschliessenden Reviewwoche statt.

**Sprintziel:** Die Ausgangslage und den bisherigen Bereitstellungsablauf verstehen, eine belastbare Vergleichsgrundlage vorbereiten, die reduzierte Referenzumgebung auf beiden Zielplattformen praktisch prüfen und die Zielarchitektur festlegen.

Die Planungsansicht zeigt den ursprünglichen Umfang von Sprint 1 mit allen 16 User Stories als offen. Die später entfallene US05 ist darin noch enthalten.

![Sprint 1 mit allen User Stories offen](bilder/projektmanagement/sprint1-planung.png)

<small id="abb-06"><em>Abbildung 6: Sprint 1 mit allen User Stories offen</em></small>

Die ursprüngliche Planung umfasst 16 Stories mit 38 Story Points aus dem [Backlog](#24-backlog-und-prioritaten). Der Sprint enthält folgende Arbeitspakete:

| Arbeitspaket | Stories | Erwartetes Ergebnis |
| --- | --- | --- |
| Projektgrundlagen | US01 bis US05 | Repository, Board, Vorlagen, Dokumentationsveröffentlichung und ursprünglich vorgesehene Statusberichte |
| IST-Analyse und Messgrundlage | US07 bis US10 | Bestehendes Verfahren, abgeleitete Referenzdefinition, Messkonzept und Ausgangsmessungen |
| Lokale Plattform | US11 bis US13 und US38 | Verifizierte Hardware und Plattform sowie erfolgreicher KubeVirt-Referenzlauf |
| Public Cloud | US14 und US15 | Begründete AWS-Auswahl, geprüfter Zugang, Kostenkontrolle und erfolgreicher Smoke-Test |
| Architektur und Zwischenpräsentation | US16 | Systemkontext, Komponentensicht, Architekturentscheide und erstes Review mit Rückmeldungen |

US06 ist als entfallenes Kickoff nicht Teil des aktiven Backlogs, und US05 wurde im Verlauf gestrichen, weil die Experten kein Wochenjournal verlangen. Die bereits umgesetzten Stories US17 und US18 gehören weiterhin zur ursprünglichen Sprint-2-Planung.

##### Zeitplan der User Stories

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

<small id="abb-07"><em>Abbildung 7: Zeitplan der User Stories für Sprint 1 mit anschliessendem Review</em></small>

US05 entfällt und erhält keinen Zeitbalken, US17 und US18 sind aus Sprint 2 vorgezogen. US16 ist in Architekturarbeit, Reviewvorbereitung und Nachbereitung aufgeteilt und umfasst im GitHub-Zeitplan deshalb den Zeitraum vom 15.10. bis 25.10.2026.

??? info "Plantermine der User Stories in Sprint 1"

    | User Story | Geplanter Beginn | Geplantes Ende |
    | --- | --- | --- |
    | [US01](https://github.com/Cancani/diplomarbeit/issues/1) | 14.09.2026 | 15.09.2026 |
    | [US02](https://github.com/Cancani/diplomarbeit/issues/2) | 16.09.2026 | 17.09.2026 |
    | [US03](https://github.com/Cancani/diplomarbeit/issues/3) | 18.09.2026 | 18.09.2026 |
    | [US04](https://github.com/Cancani/diplomarbeit/issues/4) | 19.09.2026 | 20.09.2026 |
    | [US05](https://github.com/Cancani/diplomarbeit/issues/5) | Entfallen | Entfallen |
    | [US07](https://github.com/Cancani/diplomarbeit/issues/7) | 21.09.2026 | 23.09.2026 |
    | [US08](https://github.com/Cancani/diplomarbeit/issues/8) | 24.09.2026 | 25.09.2026 |
    | [US09](https://github.com/Cancani/diplomarbeit/issues/9) | 26.09.2026 | 27.09.2026 |
    | [US11](https://github.com/Cancani/diplomarbeit/issues/11) | 28.09.2026 | 29.09.2026 |
    | [US12](https://github.com/Cancani/diplomarbeit/issues/12) | 30.09.2026 | 01.10.2026 |
    | [US13](https://github.com/Cancani/diplomarbeit/issues/13) | 02.10.2026 | 04.10.2026 |
    | [US38](https://github.com/Cancani/diplomarbeit/issues/14) | 05.10.2026 | 06.10.2026 |
    | [US10](https://github.com/Cancani/diplomarbeit/issues/10) | 07.10.2026 | 10.10.2026 |
    | [US14](https://github.com/Cancani/diplomarbeit/issues/15) | 11.10.2026 | 12.10.2026 |
    | [US15](https://github.com/Cancani/diplomarbeit/issues/16) | 13.10.2026 | 14.10.2026 |
    | [US16](https://github.com/Cancani/diplomarbeit/issues/17) | 15.10.2026 | 18.10.2026 |
    | [US17](https://github.com/Cancani/diplomarbeit/issues/18) (aus Sprint 2 vorgezogen) | 16.10.2026 | 17.10.2026 |
    | [US18](https://github.com/Cancani/diplomarbeit/issues/19) (aus Sprint 2 vorgezogen) | 18.10.2026 | 18.10.2026 |
    | [US16](https://github.com/Cancani/diplomarbeit/issues/17) / PM, Reviewvorbereitung | 20.10.2026 | 22.10.2026 |
    | Review 1 mit den Experten | 23.10.2026 | 23.10.2026 |
    | [US16](https://github.com/Cancani/diplomarbeit/issues/17), Rückmeldungen und Abschlussprüfung | 24.10.2026 | 25.10.2026 |

##### Bearbeitungsstand vor dem ersten Review

| Bereich | Erreichtes Ergebnis |
| --- | --- |
| Projektorganisation | Repository, öffentliches Board, Vorlagen und Dokumentationsveröffentlichung eingerichtet |
| Infrastruktur | System- und Netzwerkaufnahme vorhanden; DL380 und Terra stehen exklusiv zur Verfügung |
| KubeVirt-Referenzlauf | VM erstellt, HTTP und SSH erfolgreich geprüft und Testressourcen entfernt; US38 abgeschlossen |
| Vergleichsbasis | Drei LernMAAS-Basisläufe vom 07.10.2026 erfolgreich; Erfassung der Bedienung bei den Ergebnissen beschrieben |
| AWS | Smoke-Test erfolgreich; Budget, Preisabschätzung und Ressourcenabbau dokumentiert |
| Architektur | Systemkontext, Komponentensicht und die vier ADRs aus Erhebung und Cloud-Auswahl (ADR-001 bis ADR-004) vorhanden |
| Vorgezogene Arbeiten | Fachmodell und Modellprüfung mit JSON-Schema aus US17 und US18 umgesetzt |

Vor dem Review waren 14 der ursprünglichen Sprint-1-Stories fachlich abgeschlossen, US05 war entfallen und US16 in Bearbeitung. Die abgebildete Milestone-Detailansicht zeigt entsprechend einen offenen und 15 geschlossene Issues, im Board steht US16 auf In Progress. Die geschlossene US05 zählt nicht als fachlich erbrachte Leistung.

Die damalige Board-Aufnahme zeigt 16 Karten in Done. Dazu gehören 14 Stories aus Sprint 1 sowie US17 und US18 aus Sprint 2.

![Project Board mit Bearbeitungsstand und US16 in Bearbeitung](bilder/projektmanagement/board-bearbeitungsstand.png)

<small id="abb-08"><em>Abbildung 8: Project Board mit Bearbeitungsstand und US16 in Bearbeitung</em></small>

Die Detailansicht zeigt den Stand vor dem Review mit US16 als einzigem offenen Issue.

![Milestone Sprint 1 mit offener US16](bilder/projektmanagement/sprint1-us16-offen.png)

<small id="abb-09"><em>Abbildung 9: Milestone Sprint 1 mit offener US16</em></small>

| Zuordnung | Ursprünglich geplant | Fachlich abgeschlossen | Entfallen | Noch offen |
| --- | --- | --- | --- | --- |
| Sprint 1 | 16 Stories, 38 SP | 14 Stories, 34 SP | US05, 1 SP | US16, 3 SP |
| Sprint 2 | 9 Stories, 35 SP | US17 und US18, zusammen 8 SP, vorgezogen | Keine | 7 Stories, 27 SP |
| Sprint 3 | 13 Stories, 38 SP | Keine | Keine | 13 Stories, 38 SP |

Die Tabelle hält die Zwischenbilanz vor dem Review fest. Das Review ist inzwischen durchgeführt, die Rückmeldungen stehen im folgenden Reviewabschnitt. Mit dem Abschluss von US16 nach der Nachführung dieser Rückmeldungen sind in Sprint 1 insgesamt 15 Stories mit 37 Story Points fachlich abgeschlossen. Für die weitere Umsetzung hat der vollständige lokale Lebenszyklus erste Priorität.

#### Sprint 1 Retrospektive

![Starfish-Retrospektive zu Sprint 1](./bilder/projektmanagement/Sprint1_Retrospektive.png)

<small id="abb-10"><em>Abbildung 10: Starfish-Retrospektive zu Sprint 1</em></small>

##### Was gut funktioniert hat

GitHub und das Project Board haben mir geholfen, die Aufgaben zu organisieren und den Überblick zu behalten. Kleine Commits machen Änderungen nachvollziehbar. Die Planung, Dokumentation und technischen Abklärungen konnte ich selbstständig bearbeiten.

##### Was schwierig war

Nach der ersten Nachricht habe ich Kuno Vogt und Thanam Pangri zu wenig über den Fortschritt informiert. Im Gespräch mit Kuno Vogt wurde deutlich, dass wir die Erwartungen an die Planung und das Review früher hätten abstimmen sollen.

##### Verbesserungen für Sprint 2

Ich möchte Zwischenstände früher zeigen und gezielt Feedback einholen. Vor den Reviews stelle ich den aktuellen Dokumentationsstand und offene Fragen bereit. Grössere Aufgaben teile ich in kleinere, überprüfbare Schritte auf.

Die Prioritäten für Sprint 2 wurden im ersten Review gemeinsam mit den Experten besprochen und im folgenden Abschnitt festgehalten. Die Arbeit mit GitHub und kleinen Commits behalte ich bei.

<span id="sprint-1-review"></span>

#### Sprint 1 Review mit den Experten

**Termin:** Freitag, 23.10.2026, 11:30 bis 12:00 Uhr, vor Ort.

Das erste Review fand gemeinsam mit den Experten statt. Ich stellte die Planung und die Ergebnisse von Sprint 1, meine Retrospektive sowie die vorgesehene Umsetzung für Sprint 2 vor. Die Experten gaben eine positive Rückmeldung zum bisherigen Arbeitsstand und zur Präsentation.

Im Gespräch wurden die Prioritäten für die weitere Umsetzung festgelegt. Bis zum Ende von Sprint 2 muss der Agent die Grundfunktionen ausführen können. Sie sind Voraussetzung für die Messungen und die Auswertung in Sprint 3.

##### Rückmeldungen und Vereinbarungen

| Thema | Ergebnis der Besprechung |
| --- | --- |
| Lokaler Lebenszyklus | Erste Priorität hat ein vollständiger Ablauf auf KubeVirt mit Erstellung, Statusprüfung, Zurücksetzen und vollständigem Löschen. |
| MCP | Die Umsetzung mit MCP wird weiterverfolgt. Die praktische Einbindung und ihre Eigenschaften werden im weiteren Projektverlauf untersucht. |
| Sprachmodell | Im Gespräch wurde eine mögliche Verwendung eines Sprachmodells angesprochen. Wir haben gemeinsam festgehalten, dass daraus keine zusätzliche Anforderung entsteht: Der Agent bleibt regelbasiert, wie es die Projektbeschreibung vorsieht. MCP wird, wie im Auftragsblatt vorgesehen, im weiteren Verlauf daraufhin bewertet, ob es sich gegenüber einer direkten Anbindung lohnt. |
| AWS | Die AWS-Anbindung bleibt Bestandteil des Projekts. Bei der Umsetzung hat zunächst der funktionierende lokale Lebenszyklus Vorrang. |
| Zusammenarbeit | In den bestehenden wöchentlichen 1:1-Sitzungen mit Kuno Vogt werden ungefähr zehn Minuten für den Projektstand und offene Fragen genutzt. Wichtige Ergebnisse, Fragen und Entscheidungen werden zusätzlich im gemeinsamen Teams-Kanal für alle Experten festgehalten. |

Als betrieblicher Hintergrund wurde die angestrebte Ablösung der bestehenden lokalen LernMAAS-Installation besprochen. Dabei wurden die veraltete Hardware sowie der Aufwand für Erweiterung und Pflege der bestehenden Umgebung angesprochen.

### 2.11 Sprint 2

#### Sprint 2 Planung

**Zeitraum:** 19.10. bis 15.11.2026. Das zweite Review fand am 18.11.2026 statt.

**Sprintziel:** Den vollständigen Lebenszyklus auf KubeVirt mit dem Agenten umsetzen und dieselbe Referenzdefinition auf AWS erproben.

US17 und US18 (8 SP) waren bereits in Sprint 1 umgesetzt. Damit verblieben zu Beginn der weiteren Arbeiten sieben ursprünglich Sprint 2 zugeordnete Stories mit 27 SP. Die Milestone-Abbildung zeigt diesen damaligen Stand.

![Milestone Sprint 2 mit sieben offenen und zwei abgeschlossenen Stories](bilder/projektmanagement/sprint2-milestone.png)

<small id="abb-11"><em>Abbildung 11: Milestone Sprint 2 mit offenen und vorgezogenen Stories</em></small>

##### Zeitplan der User Stories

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

<small id="abb-12"><em>Abbildung 12: Ursprüngliche Zeitplanung für Sprint 2 und Review</em></small>

##### Arbeitspakete und Zeitplanung

| Geplanter Zeitraum | Story | Arbeitspaket | Erwartetes Ergebnis | SP |
| --- | --- | --- | --- | --- |
| 26.10. bis 28.10.2026 | US19 | Agent-Grundgerüst und CLI | Aufträge über die Kommandozeile entgegennehmen und den Ablauf starten. | 3 |
| 29.10. bis 01.11.2026 | US20 | Persistente Zustandsführung | Modelldefinition, Laufkennung, Phase und Ressourcen-IDs speichern und Zustandsübergänge verwalten. | 5 |
| 02.11. bis 03.11.2026 | US23 | Einheitliches Funktionsset über MCP | Werkzeugverträge für die Lebenszyklusfunktionen festlegen und die MCP-Anbindung umsetzen. | 3 |
| 04.11. bis 06.11.2026 | US21 | create und status | Erstellung steuern und Ressourcenstatus sowie Dienstbereitschaft unterscheiden. | 5 |
| 07.11. bis 08.11.2026 | US22 | reset und delete | Ressourcen anhand der gespeicherten IDs abbauen und für reset aus derselben Modelldefinition erneut erstellen. | 3 |
| 09.11. bis 12.11.2026 | US24 | KubeVirt-Adapter und erster vollständiger Durchlauf | Agent, Zustandsführung und Adapter auf der lokalen Plattform gemeinsam prüfen. | 5 |
| 13.11. bis 15.11.2026 | US39 | Automatisierter AWS-Durchstich | create, status und delete auf AWS ausführen und den Abbau nachkontrollieren. | 3 |

#### Ergebnisse

| Bereich | Umgesetztes und geprüftes Ergebnis |
| --- | --- |
| US19 bis US24 | Ich habe CLI, SQLite-Zustand und MCP-Adapter verbunden. Auf KubeVirt habe ich Erstellung, Status, Reset und Abbau ausgeführt. Die [Funktionsprüfung](#55-funktionsprufung-des-lokalen-agenten) beschreibt auch die getesteten Abbruch- und Wiederaufnahmefälle. |
| US39 | Der Agent hat dieselbe Referenzumgebung im Learner Lab erstellt, per HTTP geprüft und abgebaut. Die [direkte AWS-Nachkontrolle](#56-funktionsprufung-des-aws-agenten) zeigt die Abfrageergebnisse. |
| US25, aus Sprint 3 vorgezogen | Im Learner Lab habe ich einen regulären Reset und die Fortsetzung eines mit Ctrl+C unterbrochenen Resets geprüft. |
| Statusabfrage | Der zusätzliche MCP-Server bietet eine lesende Abfrage von VM-Zustand und HTTP-Bereitschaft an. |

#### Sprint 2 Retrospektive

![Starfish-Retrospektive zu Sprint 2](bilder/projektmanagement/sprint2-retrospektive.png)

<small id="abb-13"><em>Abbildung 13: Starfish-Retrospektive zu Sprint 2</em></small>

##### Was gut funktioniert hat

Den Projektstand habe ich im wöchentlichen 1:1 mit Kuno Vogt besprochen. Für den gemeinsamen Teams-Kanal gab es in Sprint 2 keine offenen Fragen, eine zusätzliche Zwischenrückmeldung war deshalb nicht nötig.

Für die Funktionsprüfungen auf KubeVirt und AWS habe ich dieselbe Referenzdefinition verwendet.

##### Was schwierig war

Für die Dokumentation musste ich die relevanten Angaben nachträglich aus langen Terminalausgaben heraussuchen.

##### Verbesserungen für Sprint 3

In Sprint 2 habe ich auf beiden Plattformen Funktionsprüfungen durchgeführt. Für die Messläufe in Sprint 3 erstelle ich ein gemeinsames Messprotokoll für KubeVirt und AWS.

#### Sprint 2 Review mit den Experten

**Termin:** Mittwoch, 18.11.2026, 16:00 bis 17:00 Uhr, online, mit Kuno Vogt als Firmenexperte und Thanam Pangri als Schulexperte.

Im zweiten Review stellte ich die Ziele von Sprint 1 und 2, den aktuellen Projektstand und meine Planung für Sprint 3 vor. Anhand einer aufgezeichneten Demonstration zeigte ich die Bereitstellung und Verwaltung der Referenzumgebung auf KubeVirt und AWS. Ergänzend demonstrierte ich die Statusabfrage über den MCP-Statusserver.

Die Experten beurteilten die Präsentation und das strukturierte Vorgehen sehr positiv. Der Rückblick, die Einordnung des aktuellen Stands und der Ausblick machten den Projektfortschritt nachvollziehbar. Die Grundfunktionen waren demonstrierbar. Die formalen Messserien und die abschliessende Bewertung bleiben Aufgaben von Sprint 3.

##### Rückmeldungen und Vereinbarungen

| Thema | Ergebnis der Besprechung |
| --- | --- |
| Bedienung der CLI | Befehle, Parameter und Ausgaben sollen intuitiver und einheitlicher werden. Eine Statusabfrage ohne einzelne VM-Auswahl soll eine Übersicht liefern; eine gezielte Auswahl den Status der entsprechenden VM. |
| Kennungen und VM-Anzahl | Der Zweck von Lauf- und Operationskennung sowie die Erstellung mehrerer VMs mit `--count` müssen verständlicher erklärt werden. Die YAML-Datei beschreibt die gewünschte Konfiguration. |
| Statusausgabe | Die Anzahl beobachteter Infrastrukturressourcen ist für Nutzende nicht unmittelbar verständlich. Die Darstellung soll klarer zwischen VMs und zugehörigen Ressourcen unterscheiden. |
| MCP und Programmaufruf | Die Funktionsweise des MCP-Statusservers und der beteiligten Komponenten soll genauer erläutert werden. Ebenso ist verständlich zu erklären, wie `python -m agent` das eigene Python-Package startet. |
| Schulung | Eine kurze praktische Schulung mit einer Lehrperson und Beteiligung der Experten wird durchgeführt. Schulungsunterlagen, Rückmeldungen und daraus abgeleitete Verbesserungen werden dokumentiert. |
| Zuständigkeiten | Die RASCI-Zuordnung wird mit den beteiligten Personen besprochen und fertiggestellt. |
| Umfang und Abschluss | Der Projektantrag bleibt Grundlage des Umfangs. Der Scope-Freeze am 04.12.2026 bleibt bestehen. Messungen und Auswertung erfolgen gemäss Roadmap. |

### 2.12 Sprint 3

#### Sprint 3 Planung

**Zeitraum:** 16.11. bis 18.12.2026.

**Sprintziel:** Die Referenzumgebung auf beiden Plattformen vollständig prüfen, die Ergebnisse mit dem heutigen Verfahren vergleichen, die MCP-Architektur bewerten und die Abgabe abschliessen. Die Bedienung wird anhand der Reviewrückmeldungen und einer praktischen Schulung verbessert.

Der ursprüngliche Sprint-3-Backlog umfasst 13 Stories mit 38 SP. US25 wurde vorgezogen und ist bei den Ergebnissen von Sprint 2 beschrieben. Nach dem zweiten Review wurde die Planung um die verbindliche Durchführung der Schulung und die Besprechung der schulischen Vorgaben ergänzt. Die folgende Tabelle hält den ursprünglichen Planstand fest; die anschliessenden Arbeitspakete beschreiben die Ergänzungen aus dem Review. Die [Plantermine](https://github.com/users/Cancani/projects/7/views/2) stehen im Projektboard.

| User Story | Aufgabe | SP |
| --- | --- | --- |
| US25 | AWS-Adapter um Reset und Wiederaufnahme vervollständigen | 5 |
| US26 | Readiness auf beiden Plattformen validieren | 2 |
| US27 | Drei vollständige Durchläufe auf der lokalen Plattform | 2 |
| US28 | Drei vollständige Durchläufe in der Public Cloud | 3 |
| US29 | Nachweis des vollständigen Abbaus | 3 |
| US30 | Vorher-Nachher-Vergleich | 3 |
| US31 | Bewertung der MCP-Architektur gegen eine direkte API-Anbindung | 3 |
| US32 | Wirtschaftlichkeitsbetrachtung | 3 |
| US33 | Beurteilung der Übertragbarkeit in den Produktivbetrieb | 3 |
| US34 | Runbook für Aufbau, Bedienung, Fehleranalyse und Abbau | 2 |
| US35 | Schulungsunterlage und Einführung | 3 |
| US36 | Dokumentation finalisieren, Management Summary, Ehrenwort | 3 |
| US37 | Kolloquiumspräsentation und Demo-Skript | 3 |

##### Arbeitspakete und vorgesehene Reihenfolge

| Arbeitspaket | Zuordnung | Erwartetes Ergebnis |
| --- | --- | --- |
| Handbuch und Bewertungskriterien besprechen | Abschlussplanung, US36 | Mit Kuno Vogt und Thanam Pangri klären, welche Unterlagen und Nachweise erforderlich sind. Vereinbarungen dokumentieren. |
| Bedienung verständlicher gestalten | Reviewnacharbeit zu US19 und US21 | Einheitliche Statusübersicht, gezielte Einzelabfrage und verständliche Bezeichnungen und Hilfetexte. |
| Schulung vorbereiten und durchführen | US35 | Zielgruppe und Vorwissen klären, Zugänge und Anleitung vorbereiten sowie die wichtigsten Anwendungsfälle praktisch durchführen lassen. |
| Schulungsfeedback einarbeiten | US35 und US34 | Rückmeldungen auswerten, umgesetzte beziehungsweise zurückgestellte Verbesserungen begründen und Anleitung nachführen. |
| Formale Messserien durchführen | US26 bis US29 | Je drei vollständige Durchläufe auf KubeVirt und AWS mit Readiness- und Abbaunachweisen. |
| Ergebnisse vergleichen und bewerten | US30 bis US33 | Vorher-Nachher-Vergleich, MCP-Bewertung, Wirtschaftlichkeit und Grenzen der Übertragbarkeit dokumentieren. |
| Betriebsunterlagen und Abgabe abschliessen | US34, US36 und US37 | Runbook, Projektdokumentation und Präsentationsunterlagen fertigstellen; RASCI-Abstimmung dokumentieren. |

##### Stand der Reviewnacharbeit

Die Rückmeldungen zur Bedienung aus dem zweiten Review habe ich vor der Schulung umgesetzt. Die Tabelle ordnet jede Rückmeldung der Anpassung und dem Kapitel zu, das sie beschreibt.

| Rückmeldung | Umsetzung | Beschrieben in |
| --- | --- | --- |
| Bedienung der CLI | `status` ohne `--name` listet die vorhandenen Lernumgebungen mit Plattform, gespeichertem Zustand und letzter Änderung. Mit `--name` folgt der aktuelle Status einer einzelnen Lernumgebung. Die Übersicht ist nach Namen geordnet. Die Plattform wird nur beim Erstellen angegeben; die übrigen Befehle lesen sie aus dem gespeicherten Lauf. | [Agent und Kommandozeile](#43-agent-und-kommandozeile), [Bedienung auf der lokalen Plattform](#48-bedienung-auf-der-lokalen-plattform) |
| Kennungen und VM-Anzahl | Die Laufkennung wird in der CLI als frei gewählter Name mit `--name` angegeben. Die Hilfe erklärt Name, Operationskennung und `--count`. Die Beispielbefehle kommen ohne Operationskennung aus; sie wird nur angegeben, um einen unterbrochenen Auftrag fortzusetzen. Mit `--count` gelten `status`, `reset` und `delete` für die ganze Gruppe. Die Aufträge einer Gruppe teilen eine Operationskennung, und beim Grundnamen ohne Nummer nennt die Meldung die vorhandenen Maschinen und die passende Anzahl. | [Agent und Kommandozeile](#43-agent-und-kommandozeile), [Bedienung auf der lokalen Plattform](#48-bedienung-auf-der-lokalen-plattform) |
| Statusausgabe | Die Statusansicht nennt die Zahl der virtuellen Maschinen getrennt von den zugehörigen Ressourcen und gliedert diese nach Ausführung, Speicher und Netzwerk. | [Agent und Kommandozeile](#43-agent-und-kommandozeile) |
| MCP und Programmaufruf | Der Start über `python -m agent`, die Stationen eines Befehls und die beiden MCP-Verbindungen sind beschrieben. Die Hilfe zeigt den Programmnamen und Beispielbefehle. | [Agent und Kommandozeile](#43-agent-und-kommandozeile), [Lesender Statuszugriff](#410-lesender-statuszugriff) |

Die automatisierten Tests decken die Übersicht, die getrennte Zählung, die Gruppenbefehle und die Hilfe ab. Die vollständige JSON-Ausgabe der Statusabfrage einer einzelnen Lernumgebung bleibt unverändert. Nach den Anpassungen habe ich Erstellung, Reset, Abbau, Abbruch und Wiederaufnahme auf KubeVirt und AWS erneut geprüft, für einzelne Lernumgebungen und für Gruppen. Die Ergebnisse stehen in den Funktionsprüfungen [lokal](#55-funktionsprufung-des-lokalen-agenten) und [auf AWS](#56-funktionsprufung-des-aws-agenten). Die Schulung ist durchgeführt, ihr Ergebnis steht im folgenden Abschnitt. Die formalen Messserien folgten am 06.12.2026 und stehen im Kapitel [Formale PoC-Serien](#57-formale-poc-serien).

##### Schulung und Feedbackrückfluss

Die Schulung fand am Donnerstag, 03.12.2026, von 16:30 bis 17:15 Uhr statt. Sie richtete sich an eine Lehrperson der TBZ, die MAAS bis Ende des letzten Schuljahres im Unterricht eingesetzt hat. Auf eine Präsentation zu Programm, Architektur, Aufbau der YAML-Datei, Aufbau eines Befehls und Statusausgabe folgte der praktische Teil mit der [Schulungsseite](schulung/index.html) und ihrem Befehlsbaukasten. Am Ende standen Kontrollfragen. Lernziele, Ablauf und Lernerfolgskontrolle sind in der Instruktionsplanung festgehalten. Die Schulungsunterlagen liegen im Repository: die [Instruktionsplanung](schulung/unterlagen/Benutzerinstruktionsplanung_Schulung_Lernumgebungen_V1.1.docx) mit Zielgruppe, Lernzielen, Ablauf und Lernerfolgskontrolle, die [Lernunterlage](schulung/unterlagen/Lernunterlage_Schulung_Lernumgebungen_V1.1.docx), die die Lehrperson vor der Schulung erhalten hat, die [Präsentation](schulung/unterlagen/Schulung_Lernumgebungen_Efekan_Demirci_V1.3.pptx) mit Sprechernotizen sowie der [Beobachtungsbogen](schulung/unterlagen/Beobachtungsbogen_Schulung_Lernumgebungen_V1.0.docx) und der [Feedbackbogen](schulung/unterlagen/Feedbackbogen_Schulung_Lernumgebungen_V1.0.docx) als leere Vorlagen.

Der Befehlsbaukasten setzt aus Aktion, Plattform, Definition und Name den passenden Befehl zusammen und nennt daneben die Befehle, die nach dem Anmelden zuerst ausgeführt werden.

![Schulungsseite mit dem Befehlsbaukasten: Auswahl von Aktion, Plattform, Definition und Name sowie der zusammengesetzte Befehl](bilder/screenshots/schulung-baukasten.png)

<small id="abb-14"><em>Abbildung 14: Befehlsbaukasten der Schulungsseite</em></small>


Beide Experten waren vor Ort und haben Rückmeldung gegeben, Thanam Pangri schriftlich und Kuno Vogt mündlich. Die schriftlichen Rückmeldungen vermerken positiv das klare Programm, den Aufbau der YAML-Datei und besonders die Kontrollfragen am Ende. Ebenfalls positiv vermerkt ist, dass ich vor der Schulung nach den heutigen Schwierigkeiten der Anwender gefragt hatte. Genannt wurde das aktuell fehlerhafte Erstellen von VMs. Kuno Vogt beurteilte die Theorie als sehr gut und die Präsentation als gut.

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

Die umgesetzten Punkte betreffen Texte der Schulungsseite. Die übernommenen Punkte gelten für künftige Schulungen. Die zurückgestellten Punkte bleiben als Themen für eine spätere Weiterentwicklung festgehalten.

Der ergänzte Abschnitt «Ausgangslage» steht am Anfang der Schulungsseite. Er nennt den eingerichteten Agentenhost, die Voraussetzungen auf dem eigenen Gerät und die drei Orte, an denen gearbeitet wird.

![Schulungsseite mit dem Abschnitt Ausgangslage und der Navigationsleiste](bilder/screenshots/schulung-ausgangslage.png)

<small id="abb-15"><em>Abbildung 15: Abschnitt Ausgangslage der Schulungsseite nach dem Schulungsfeedback</em></small>


US35 ist damit von einer optionalen Einführung zu einer verbindlichen Schulung mit Feedbackauswertung geworden. Die ursprüngliche Schätzung von 3 SP für US35 bleibt als Planstand bestehen; den ergänzten Aufwand habe ich nicht neu bewertet.

##### Stand vor dem dritten Review

Der Milestone enthält die 13 Stories des Sprints und das Review als eigenen Eintrag. Die Ansicht zeigt alle 14 Einträge offen; der Abschluss der Stories wird nach dem dritten Review nachgeführt.

![Milestone Sprint 3 mit allen 14 Einträgen offen](bilder/projektmanagement/sprint3-milestone.png)

<small id="abb-16"><em>Abbildung 16: Milestone Sprint 3 mit allen 14 Einträgen offen</em></small>

#### Sprint 3 Review mit den Experten

**Termin:** Mittwoch, 16.12.2026, 15:00 Uhr, online, gemeinsam mit Kuno Vogt und Thanam Pangri.

## 3 Analyse und Konzept

Dieses Kapitel legt die Grundlagen für die Umsetzung. Es hält den Zustand der vorhandenen Systeme fest, analysiert die heutige Bereitstellung mit LernMAAS, leitet daraus die Test-Lernumgebung und das Messkonzept ab, begründet die Wahl von AWS als zweite Plattform und beschreibt die Zielarchitektur mit ihren Entscheiden.

### 3.1 Ausgangslage der Infrastruktur

Ich habe die beiden vorgesehenen KubeVirt-Systeme lesend untersucht und dabei auf Virtualisierungsunterstützung, erreichbaren Cluster und verfügbaren Speicher geachtet. Die [Systemausgaben](#nachweise-und-aussagegrenzen) halten diesen Ausgangszustand fest. Die getrennte LernMAAS-Anlage ist die Vergleichsbasis. Für die dortigen Messläufe habe ich Konfiguration und installiertes Erstellungsskript gesichert.

#### 3.1.1 Freigegebene Hardware

Der DL380 und alle Terra-Rechner stehen mir für die Diplomarbeit exklusiv zur Verfügung. Es gibt keine parallele Nutzung dieser Geräte durch den Unterricht oder andere Projekte. Für die Versuche auf diesen Geräten ist keine zusätzliche Nutzungsfreigabe nötig. Die gemeinsam genutzte Netzinfrastruktur wird davon getrennt betrachtet.

Die Systemaufnahme ergab folgende Werte:

| System | Hostname | CPU | Arbeitsspeicher | Datenträger | Rolle im Projekt |
| --- | --- | --- | --- | --- | --- |
| HP DL380 | `dl380-01` | Intel Xeon E5-2620 v3, 24 logische Kerne | 125 GB, davon 121 GB frei | 1,7 TB, davon 1,6 TB frei | Zielplattform für die Umsetzung |
| Terra | `kvcontrol` | Intel Core i7-9700T, 8 Kerne | 15 GB, davon 12 GB frei | 238 GB NVMe, davon 184 GB frei | Zweitsystem und Ausweichumgebung |
| Terra, vier weitere | noch nicht in Betrieb genommen | | | | Reserve, im Proof of Concept nicht benötigt |

Beide Systeme liefen bei der Erhebung unter Ubuntu 24.04.4 LTS. Der praktische Einzel-VM-Nachweis erfolgte auf `dl380-01`. Das Auftragsblatt nennt die fünf Terra-Rechner als vorhandene Hardware. Der Proof of Concept ist auf eine VM je Lauf und einen Einzelknoten begrenzt, und ein Mehrknoten-Cluster ist in der Projektbeschreibung dem Ausblick zugeordnet. Der DL380 deckte den Bedarf mit grosser Reserve, die Terra-Rechner wurden für den Auftrag deshalb nicht gebraucht. Ein Terra dient als Ausweichsystem, die vier übrigen bleiben Reserve, ihre Adressierung steht im folgenden Abschnitt zu Zugang und Netzwerk.

#### 3.1.2 Zugang und Netzwerk

Die Geräte stehen im HF-Labor AU70-U069a und sind am Switch `nau-as-u70-01` im VLAN 21 angeschlossen. Das Netz lautet `10.0.21.0/24`, das Gateway `10.0.21.1`. Routing und DHCP liegen auf `nau-as-e014-01` im Serverraum; der Internetzugang führt über die dortige Firewall zum Init7-Anschluss.

| Gerät | LAN-Adresse | Adressvergabe | Verwendung im PoC |
| --- | --- | --- | --- |
| `dl380-01` | `10.0.21.197` | Statisch in Netplan, zusätzlich DHCP-reserviert | Lokale Zielplattform |
| `kvcontrol` | `10.0.21.219` | Statisch in Netplan, zusätzlich DHCP-reserviert | Eigenständiges Zweitsystem |
| `terra-01` | `10.0.21.224` | DHCP mit Reservation | Zusätzlicher Testrechner, Reserve |
| `terra-02` | `10.0.21.225` | DHCP mit Reservation | Zusätzlicher Testrechner, Reserve |
| `terra-03` | `10.0.21.228` | DHCP mit Reservation | Zusätzlicher Testrechner, Reserve |
| `terra-04` | `10.0.21.231` | DHCP mit Reservation | Zusätzlicher Testrechner, Reserve |

Die vier zusätzlichen Terra-Rechner sind im Netzwerkanhang als Worker bezeichnet. Für diese Arbeit habe ich ihre Adressierung erfasst; eine Einbindung in den KubeVirt-Zielcluster wurde nicht verifiziert.

Die DHCP-Reservationen berücksichtigen die Client-ID der Geräte. Die beiden Steuerknoten verwenden zusätzlich statische Adressen, damit ihre lokale Konfiguration nicht von einer abweichenden DHCP-Zuordnung abhängt. DHCP kann ebenfalls stabile Adressen liefern, wenn Client-Kennung und Reservation übereinstimmen. Netplan unterscheidet beim networkd-Backend zwischen der MAC-Adresse und einer aus IAID und DUID gebildeten Kennung; siehe [Netplan-Referenz](https://netplan.readthedocs.io/en/stable/netplan-yaml/).

Der Fernzugriff erfolgt über WireGuard und danach SSH mit Schlüssel. `dl380-01` ist unter `10.1.24.5`, `kvcontrol` unter `10.1.24.8` erreichbar. Die Geräte bauen die Tunnel selbst auf. Dafür benötigen sie weiterhin eine funktionierende lokale Verbindung und Route zum WireGuard-Gateway. Eine Änderung der LAN-Adresse oder ein Neustart kann deshalb auch den Fernzugriff betreffen (R11).

Im VLAN 21 stehen ausserdem mobile HF-Labore mit MAAS beziehungsweise OpenShift. Bei aktiviertem Netzwerkboot besteht dadurch das Risiko einer unbeabsichtigten PXE-Installation. Als separates Netz ist VLAN 22 mit `10.0.22.0/24`, Gateway `10.0.22.1`, eigenem DHCP-Pool und den Switch-Ports 0/44 bis 0/48 vorgesehen. Es ist reserviert, wird aber noch nicht genutzt.

Die Versuche bleiben im bestehenden VLAN 21. Ein späterer Umzug nach VLAN 22 würde eine gesicherte Konfiguration, angepasste Adressen und eine erneute Prüfung von MicroK8s und Fernzugriff erfordern.

#### 3.1.3 Vorgefundener Zustand auf dl380-01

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

Nicht vorhanden sind ein Ingress-Controller und ein Load-Balancer. Die Erreichbarkeit von Diensten muss deshalb über andere Mechanismen gelöst werden, siehe [ADR-002](#adr-002-nodeport-fur-die-erreichbarkeit-des-testdienstes).

#### 3.1.4 Zweitsystem kvcontrol

Auf `kvcontrol` läuft ein eigenständiges MicroK8s derselben Version. KubeVirt und CDI sind vorhanden; cert-manager, Export-Proxy und Vorlagenverwaltung fehlen gegenüber `dl380-01`. Bei der Erhebung liefen dort keine Test-VMs.

`kvcontrol` ist der mögliche Ersatz. Vor seiner Nutzung ist ein eigener Referenzlauf einschliesslich Abbau erforderlich.

#### 3.1.5 Einordnung der übernommenen Vorarbeit

Der Kubernetes-Cluster und die KubeVirt-Installation auf beiden Systemen waren bei Projektbeginn bereits vorhanden und sind nicht Eigenleistung dieser Arbeit. Die Einrichtung erfolgte bereits vor dem bewilligten Projektbeginn und ist im Cluster nachvollziehbar.

Die Eigenleistung dieser Arbeit beginnt oberhalb dieser Plattform und umfasst:

- die Verifikation und Dokumentation des vorgefundenen Zustands
- das plattformneutrale Fachmodell und dessen Validierung
- den Agenten mit Zustandsführung
- die MCP-basierte Adapterschicht für beide Zielplattformen
- die Messung, den Vergleich und die Bewertung

Weil die Plattform bereitstand, verschob sich Aufwand von der Einrichtung zur Verifikation. Der Umfang der Arbeit gegenüber der bewilligten Projektbeschreibung bleibt gleich. US12 und US13 umfassen jeweils zwei Story Points für Verifikation und Dokumentation. US38 deckt den vollständigen Referenzlauf ab.

#### 3.1.6 Architekturentscheide aus der Erhebung

Aus dem vorgefundenen Zustand ergaben sich drei Entscheide, die vor der Umsetzung getroffen werden mussten: `dl380-01` als Zielplattform mit `kvcontrol` als Ausweichumgebung, ein Service vom Typ NodePort für die Erreichbarkeit des Testdienstes und `microk8s-hostpath` als Speicherklasse. Sie sind mit Kontext, geprüften Alternativen und Konsequenzen als ADR-001 bis ADR-003 im Abschnitt [Architekturentscheide](#39-architekturentscheide-adrs) festgehalten.

#### 3.1.7 Umgebung der Ausgangsmessung

LernMAAS läuft auf einer von `dl380-01` getrennten Anlage. Die Betriebsbeschreibung umfasst fünf Racks mit jeweils einem MAAS-Controller und sechs Virtualisierungshosts. Für die Versuche wurde Rack 5 mit Controller `cloud-au-30` und Netz `10.0.45.0/24` verwendet. Die drei Basisläufe liefen auf `cloud-au-32`, MAAS-Pod 7.

Die vier VPN-Umgebungen eines Racks werden in MAAS als Availability Zones geführt. Sie sind keine eigenen MAAS-Subnetze; die VPN-Trennung erfolgt am Gateway. Für die Versuche waren deshalb neben dem freien Maschinenbestand auch die richtige Zone und der erreichbare Endpunkt zu prüfen.

Als Beispiel für die bestehende Hostgeneration wurde `cloud-au-31` aufgenommen: HP ProDesk 600 G1 SFF, Intel Core i7-4790 mit acht logischen Kernen, 32 GiB RAM und einem 1-TB-Datenträger unter Ubuntu 22.04 LTS. Das ist eine andere Hardwareklasse als der DL380. Die Stromsteuerung der physischen Maschinen ist in MAAS als `Manual` erfasst; die virtuellen Maschinen werden über Virsh gesteuert.

Bei der ersten Bestandsaufnahme wich die Reservationsliste vom erfassten Bestand in einer anderen Zone ab. Der vollständige rackübergreifende Auditexport liegt nicht im Nachweisarchiv. Dieser Befund wird deshalb nur als qualitative Beobachtung verwendet. Für die Basisläufe ist der konkrete Bestand vor und nach jedem Versuch dagegen durch gespeicherte MAAS-Abfragen belegt. Bereits vorhandene Maschinen blieben dabei unangetastet.

Private VPN-Konfigurationen können in Zonenbeschreibungen enthalten sein. Die veröffentlichten Inventarauszüge beschränken diese Felder auf ID und Namen. Damit bleiben Ressourcen zuordenbar, ohne private Schlüssel offenzulegen.

### 3.2 IST-Analyse der heutigen Bereitstellung

Die heutige Bereitstellung läuft über LernMAAS. Um den Vergleich fair zu halten, habe ich zuerst festgehalten, welche Komponenten beteiligt sind, wie ein Ablauf heute aussieht und wo die manuellen Schritte liegen.

#### 3.2.1 Beteiligte Komponenten

| Komponente | Aufgabe |
| --- | --- |
| [MAAS](https://canonical.com/maas/docs/stable/) | Verwaltung der Maschinen, DHCP, PXE, Installation des Betriebssystems |
| `config.yaml` | Zentrale Beschreibung aller Modulprofile, Grösse und Dienste der virtuellen Maschinen |
| `createvms` | Legt Resource Pool und virtuelle Maschinen anhand eines Profils an |
| `updateaz` | Erzeugt WireGuard-Schlüssel und legt sie in der Availability Zone ab |
| [cloud-init](https://docs.cloud-init.io/en/latest/) | Erstkonfiguration beim ersten Start, bindet Dienste und Modul-Repositories ein |
| Modul-Repositories | Je Modul ein eigenes Repository mit Installationsskripten und Anleitung |
| Reservationsliste | Tabelle, in der die Belegung der VPN-Umgebungen von Hand geführt wird |

#### 3.2.2 Die zentrale Konfigurationsdatei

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
| Deklarativ | ja | ja |
| Schema-Validierung | Im gesicherten `createvms` keine Schema-Prüfung | JSON Schema, lokal implementiert |
| Plattformneutral | nein, die Felder zielen auf `maas pod compose` | ja |
| Dienste | boolesche Schalter, umgesetzt in Shellskripten | fachlich beschriebener Zielzustand mit prüfbarem Readiness-Kriterium |
| Gemeinsamer Lebenszyklus | Im beobachteten Hilfsskript nicht vollständig enthalten; MAAS besitzt eigene Maschinenzustände | create, status, reset, delete über festgelegte Zustandsübergänge |
| Abbau | nicht Teil der Beschreibung | Teil des Lebenszyklus, mit Nachweis |

#### 3.2.3 Verteilung der Konfiguration

Die Systemaufnahme nennt getrennte Git-Arbeitsverzeichnisse auf fünf Controllern. Der vollständige Vergleichsoutput fehlt. Für die Messungen auf `cloud-au-30` ist der verwendete Stand über den [Repository-Commit](messungen/laeufe/lernmaas-basis-20260930/lernmaas-commit.txt) und die gesicherten Dateien nachvollziehbar. Daraus lässt sich keine Aussage über den damaligen Inhalt aller fünf Controller ableiten.

#### 3.2.4 Das Skript `createvms`

Der Aufruf `createvms <config.yaml> <Modul> <Anzahl> <Suffix> <Offset>` erzeugt einen Resource Pool und legt darin virtuelle Maschinen an. In den beobachteten Läufen folgten Commissioning und ein getrenntes Deployment über die MAAS-Oberfläche.

Die [gesicherte installierte Skriptversion](messungen/laeufe/lernmaas-basis-20260930/createvms-original.sh) liest die VM-Werte aus YAML in Shellvariablen ein. Sie prüft die Mindestzahl der Argumente und das Vorhandensein der Datei; eine Schema-Validierung ist darin nicht enthalten. Weitere Werkzeuge des bestehenden Systems wurden dafür nicht vollständig untersucht.

Die Verteilung verwendet die ganzzahlige Division der angeforderten VM-Zahl durch die Zahl der Hosts, mindestens jedoch eine VM je durchlaufenem Host. Bei einer nicht teilbaren Anzahl kann die Zielzahl unterschritten werden: Bei 20 VMs und sechs Hosts ergibt die Rechnung drei VMs pro Host, insgesamt 18. Dies ist ein Befund aus dem Quellcode, kein zusätzlich durchgeführter Lasttest. Die Ein-VM-Basisläufe sind davon nicht betroffen.

Im Parallelversuch entstanden nach einem I/O-Fehler nur Teile der angeforderten Umgebung. Der Agent speichert deshalb die bekannten Ressourcen nach jedem bestätigten Erstellungsschritt. So bleiben sie bei einem späteren Fehler dem Lauf zugeordnet.

#### 3.2.5 Ablauf und Zählung der manuellen Schritte

Im Lernlauf auf `cloud-au-30` habe ich in der Zone `10-1-45-0` eine VM mit dem Profil m254 erstellt und wieder entfernt. Ich hielt fest, welche Schritte ich bedienen musste und welche automatisch abliefen. Der Versuch diente dazu, den Ablauf zu verstehen. Die Beobachtungen stehen im [Lernlaufprotokoll](nachweise/lernlauf-lernmaas-00-20260916.txt).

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

Die Liste enthält zehn manuelle Schritte für Zugang, Aufbau und Prüfung sowie drei für den Abbau. Zwei technische Wartephasen sind keine Bedienhandlungen. Die Aufstellung umfasst auch VPN und SSH. Im Plattformvergleich gelten diese beiden Schritte als vorbereiteter Zugang und liegen ausserhalb der Messgrenze. Für den Vergleich werden die Bedienhandlungen innerhalb derselben Phasen gezählt.

Im Lernlauf vergingen 569 Sekunden vom Start von `createvms` bis zum MAAS-Zustand `Deployed`. Für die erste erfolgreiche HTTP-Antwort fehlt ein Zeitstempel. Ich habe die aktive Bedienzeit in diesem Lernlauf nicht separat gemessen. Der `createvms`-Prozess lief 21 Sekunden, davon fünf Sekunden bereits während des Commissionings. Die im ursprünglichen Protokoll geschätzte Bedienzeit ist deshalb kein Messwert für den Plattformvergleich.

Das Commissioning läuft nach `createvms` selbsttätig an und dauerte 157 Sekunden. Der Zustand `Ready` wird also nicht unmittelbar erreicht, und die Bereitstellung kann erst danach ausgelöst werden.

Die Adresse der Maschine wechselt. Während des Commissionings lautete sie `10.0.45.250`, nach der Bereitstellung `10.0.45.56`. Eine automatisierte Prüfung darf die Adresse deshalb nicht annehmen, sondern muss sie aus der Plattform auslesen.

Ich habe die Erstkonfiguration im Deployment-Dialog von Hand in das Cloud-init-Textfeld eingefügt. Im beobachteten Ablauf wurde dieser Inhalt separat vom Modulprofil eingegeben. Ein Fehler in der Eingabe kann sich erst beim Start der VM oder bei der Dienstprüfung zeigen.

Über cloud-init lässt sich auf LernMAAS derselbe HTTP-Dienst einrichten wie auf KubeVirt und AWS. Für die Vergleichsläufe wurde deshalb `lernumgebung bereit` auf Gastport 8080 als gemeinsames Endkriterium festgelegt. Der erste KubeVirt-Versuch mit `testvm bereit` bleibt ein eigener Vorversuch.

#### 3.2.6 Abbau

Im beobachteten Ablauf wird der Abbau über drei getrennte Vorgänge ausgeführt:

| Vorgang | Wirkung | Dauer |
| --- | --- | --- |
| Freigeben | Die Maschine wechselt zurück nach `Ready`. Sie bleibt bestehen | 5 s |
| Maschine löschen | Die Maschine verschwindet, die Ressourcen des Hosts werden freigegeben | 6 s |
| Resource Pool löschen | Der beim Aufbau angelegte Pool wird entfernt | eigener Vorgang |

Nach dem Freigeben waren die VM und der Resource Pool `m254-da01` weiterhin vorhanden. Die Gesamtzahl blieb bei 31 Maschinen. Erst das Löschen der Maschine gab die Ressourcen des Virtualisierungshosts zurück, nachweisbar an den Werten von 10 auf 8 Kernen, von 10240 auf 8192 MB und von 60 auf 48 GB. Der Resource Pool blieb auch danach bestehen und musste getrennt entfernt werden.

Die Ereignisabfrage von MAAS löst über den Hostnamen auf und lieferte nach dem Löschen der Maschine keine Daten mehr. Nachweise müssen deshalb erhoben werden, solange die Objekte bestehen. Diese Regel wurde in die Messprotokollvorlage übernommen.

#### 3.2.7 Zusammenfassung der Befunde

| Befund | Grundlage | Konsequenz für den PoC |
| --- | --- | --- |
| Eine deklarative Profilbeschreibung besteht bereits | Gesicherte `config-original.yaml` mit 28 Profilen | Ausgewählte Felder übernehmen und formal validieren |
| Zwischen Maschinenanlage und nutzbarem Dienst liegen weitere Schritte | Lernlauf und mess01 | Lebenszyklus bis zur tatsächlichen Readiness steuern |
| Die IP-Adresse kann sich zwischen Commissioning und Deployment ändern | Lernlauf | Endpunkt von der Plattform auslesen |
| Freigeben, Maschine löschen und Pool löschen sind getrennte Schritte | Lernlauf | Abbau vollständig ausführen und prüfen |
| Eine Umgebung kann teilweise entstehen | parallel01 | Ressourcen sofort erfassen und Teilfehler bereinigbar halten |
| Die manuelle Reservationsliste und der erfasste Bestand wichen voneinander ab | Eigene Aufnahme, vollständiger Auditexport offen | Grenzen der bestehenden Organisation benennen |

Die Aussagen zur Skriptlogik beziehen sich auf den gesicherten Stand; der I/O-Fehler ist davon getrennt zu betrachten.

#### 3.2.8 Quellen und Umgang mit internen Unterlagen

Die Analyse stützt sich auf das öffentliche Repository [LernMAAS](https://github.com/mc-b/lernmaas), das Projekt [Lerncloud](https://github.com/mc-b/lerncloud), die internen Unterlagen zum TBZ-Cloud-Zugang sowie eigene Beobachtungen und Protokolle. Für die untersuchte Skriptlogik sind die gesicherte Konfiguration und die installierte Version von `createvms` massgeblich.

Interne Betriebsunterlagen und Reservationslisten werden in eigenen Worten eingeordnet. Zugangsdaten und private VPN-Konfigurationen werden nicht veröffentlicht. Die Aufbereitung der öffentlichen Inventarauszüge ist im betreffenden Laufordner dokumentiert.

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

Der erste KubeVirt-Versuch verwendete 2 GiB RAM und 10 GiB Datenträger. Der erfolgreiche Referenzlauf verwendete bereits 12 GiB und den gemeinsamen HTTP-Antwortinhalt `lernumgebung bereit`. Die Vergleichsläufe verwenden ebenfalls den festgelegten Systemdatenträger von 12 GiB. Bei EC2 sind CPU und RAM an Instanztypen gebunden. Der AWS-Adapter lässt nur den Instanztyp `t3.small` mit 2 vCPU und 2048 MiB zu und protokolliert dessen tatsächliche Kapazitäten. Diese Begrenzung dient der Kostenkontrolle im Learner Lab: Ein einziger kleiner Instanztyp hält den Preis je Lauf planbar und schliesst aus, dass eine Definition mit grossen Werten eine teure Instanz startet. Die Profile m239 und m254 passen in diese Grenze, m426 mit 3584 MiB Arbeitsspeicher wird auf AWS abgewiesen und ist nur auf KubeVirt vorgesehen. Für MAAS wurden die Einheiten des verwendeten API-Aufrufs vor der Messung geprüft. Ungültige oder nicht unterstützte Anforderungen werden vor der Bereitstellung abgewiesen.

NFS, Samba, Docker, Kubernetes innerhalb der Gast-VM und die Modul-Repositories werden nicht übernommen. Ihre bestehende Einbindung würde zusätzlichen Konfigurationsaufwand erzeugen, der für den Lebenszyklusnachweis nicht nötig ist. Diese Dienste wären grundsätzlich auch in der Cloud möglich.

Die festgelegte Spezifikation bildet die Grundlage der Basis- und PoC-Läufe. Für jede Messserie werden die verwendete Definition und der Abbildstand versioniert und unverändert verwendet.

### 3.4 Messkonzept

Die technische Gesamtdauer und der notwendige Bedienaufwand beantworten unterschiedliche Fragen. Eine schnelle Maschine kann lange manuelle Arbeit nicht ausgleichen; umgekehrt kann ein automatisierter Ablauf trotz längerer Wartezeit weniger Bedienung benötigen. Deshalb werden beide Grössen getrennt betrachtet. Der [Messplan](#51-messplan) setzt diese Regeln in einen Ablauf um.

#### 3.4.1 Vergleich und Messgrenzen

Vor jedem Lauf sind Zugang, Werkzeuge und Basisinfrastruktur vorbereitet, für die konkrete Lernumgebung bestehen aber noch keine Ressourcen. Einmalige Einrichtung und Reservation liegen ausserhalb der Zeitmessung. Abbildversion, Hardware und bekannte Cache- oder Lastbedingungen werden festgehalten.

Die Aufbaudauer beginnt unmittelbar vor der ersten wiederkehrenden Bedienhandlung und endet bei der ersten beobachteten erfolgreichen HTTP-Antwort. Erwartet werden Status 200 und `lernumgebung bereit`; ein abschliessender Zeilenumbruch ist zulässig. Die VM muss zusätzlich laufen. Gastport 8080 und der tatsächlich erreichbare Prüfendpunkt werden getrennt erfasst, beispielsweise bei einem NodePort-Service.

Der HTTP-Beobachter prüft standardmässig alle zwei Sekunden mit begrenzter Anfragezeit. Weil die Bereitschaft zwischen zwei Prüfungen eintreten kann, bezeichnen die angegebenen Zeitstempel den Beobachtungszeitpunkt. Abweichende Intervalle historischer Versuche stehen beim jeweiligen Ergebnis.

#### 3.4.2 Bedienhandlungen und Zeit

Als Bedienhandlung zählt eine bewusste Aktion, etwa ein ausgeführter Befehl, das Öffnen eines Dialogs oder das Setzen zusammengehöriger Eingaben. Automatische API-Aufrufe und Polling zählen nicht dazu. Befehlsblöcke werden nicht in einzelne Tastendrücke zerlegt.

Für Aufbau, Reset und endgültigen Abbau werden aktive Bedienzeit und Handlungszahl getrennt erfasst. Technisches Warten pausiert die aktive Zeitnahme. Zusätzliche Fehlerkorrekturen werden eigens notiert. Die verstrichene Laufzeit eines Befehls ist deshalb keine Messung der aktiven Arbeit.

In der [LernMAAS-Basisserie](#lernmaas-basisserie) habe ich statt einer Stoppuhr den Abschnitt zwischen den MAAS-Zuständen `Ready` und `Deploying` ausgewertet. Er enthält die Schritte in der Oberfläche.

#### 3.4.3 Umfang der Serien

Die Vergleichsbasis umfasst drei abgeschlossene LernMAAS-Läufe. Für den formalen PoC-Nachweis gilt als Zielwert je eine Serie mit drei vollständigen Läufen auf KubeVirt und AWS. Ein PoC-Lauf umfasst create, status und Readiness, danach reset mit erneutem status und Readiness sowie delete und Ressourcenprüfung. Reset verwendet den unveränderten gespeicherten Modell-Snapshot und erstellt erst nach bestätigtem Abbau neu.

Die drei PoC-Läufe je Plattform müssen aufeinanderfolgend ohne manuelle Korrektur bestehen. Nach einem Fehler und seiner Behebung beginnt die Serie dieser Plattform neu; Fehlversuche bleiben dokumentiert. Lern- und Smoke-Tests zählen nicht zu den formalen Serien.

Für den Vorher-Nachher-Vergleich werden Aufbau bis Readiness und endgültiger Abbau gegenübergestellt. Reset wird als zusätzliche Funktion separat ausgewertet. Minimum, Median und Maximum beschreiben die drei Beobachtungen; eine allgemeine Zuverlässigkeit lässt sich daraus nicht ableiten.

#### 3.4.4 Vollständiger Abbau

Vor dem Löschen wird ein Inventar mit Laufkennung, Ressourcentyp, Name oder ID und Abhängigkeiten gesichert. Gemeinsame Basisressourcen sind darin von den erzeugten Testressourcen getrennt.

| Plattform | Prüfung des Endzustands |
| --- | --- |
| KubeVirt | VM, VMI, DataVolume, PVC, Service und zugeordnete Folgeobjekte sind entfernt. Der gebundene PV wird vor dem PVC-Abbau ermittelt und anschliessend clusterweit geprüft. |
| AWS | Die Instanz ist `terminated`; erzeugte Volumes, Interfaces und weitere laufbezogene Ressourcen sind entfernt oder freigegeben. Die Prüfung verwendet gespeicherte IDs und ergänzende Suchabfragen. |
| LernMAAS | Testmaschine und Testpool sind entfernt. Die gemeldete Hostzuteilung und der vorherige Maschinenbestand werden verglichen. |

Ein PV ist clusterweit und wird durch eine Namespace-Abfrage nicht vollständig erfasst. Tags unterstützen in AWS die Suche, erfassen aber nicht alle Ressourcen. Deshalb reichen weder `kubectl get all` noch eine Tag-Abfrage allein aus. Die Grundlagen sind in der [PV-Dokumentation](https://kubernetes.io/docs/concepts/storage/persistent-volumes/) und der [AWS-Referenz zu GetResources](https://docs.aws.amazon.com/resourcegroupstagging/latest/APIReference/API_GetResources.html) beschrieben.

Fehlende Berechtigung, eine fehlgeschlagene Abfrage und ein Timeout werden als Fehler gewertet. Sie gelten nicht als leerer Bestand. Nach Ablauf der vorab festgelegten Zeitgrenze werden bekannte Restressourcen im Ergebnis aufgeführt.

### 3.5 Ausgangsaufnahme des heutigen Verfahrens

Die ersten Versuche dienten dazu, Ablauf und Fehlerfälle zu verstehen. Daraus habe ich die spätere Referenzdefinition und die gemeinsamen Messgrenzen entwickelt.

| Versuch | Beobachtung | Verwendung in der Arbeit |
| --- | --- | --- |
| LernMAAS `lernmaas-00` | 569 s bis `Deployed`; der HTTP-Prüfung fehlt ein Zeitstempel | Grundlage für die beobachteten Bedienhandlungen und den getrennten Abbau |
| LernMAAS `mess01` | 673 s bis `Deployed`, HTTP-Erfolg nach 797 s geprüft | Zeigt, weshalb `Deployed` und Dienstbereitschaft unterschiedliche Endpunkte sind |
| LernMAAS `parallel01` | Eine von zwei Maschinen angelegt, I/O-Fehler auf `cloud-au-36` | Grundlage für die Erfassung und Bereinigung von Teilressourcen |
| KubeVirt `testlauf-01` | Laufende VM und HTTP-Antwort | Erster Machbarkeitsversuch vor dem vollständigen Referenzlauf |

Diese Protokolle enthalten keine vergleichbare Serie mit vollständigen Zeit- und Bedienmessungen. Insbesondere ist die spätere einzelne HTTP-Prüfung bei `mess01` kein genauer Zeitpunkt der ersten Dienstbereitschaft. Der Parallelversuch enthält zudem keinen abschliessenden Bereinigungsnachweis. Die Originalprotokolle bleiben im [Nachweisverzeichnis](#nachweise-und-aussagegrenzen) erreichbar; für die Vergleichsbasis werden die drei LernMAAS-Basisläufe verwendet.

### 3.6 Auswahl der Public-Cloud-Plattform

Der Antrag verlangt genau eine Public Cloud neben der lokalen Plattform. Die Wahl fiel auf AWS. Die folgenden Abschnitte halten den Entscheid, den Zugang über das Learner Lab, die Kostenkontrolle und die Preisabschätzung der Referenz-VM fest.

#### 3.6.1 Entscheid für AWS

Ich verwende AWS, weil der Zugang über das Academy Learner Lab vorhanden ist und ich die Plattform aus dem Lehrgang kenne. EC2 bietet die benötigten Aufrufe zum Erstellen, Abfragen und Beenden einer VM. Der Python-Adapter verwendet Boto3 für die EC2- und STS-Aufrufe.

Der Smoke-Test belegt die praktische Eignung für die Referenzkonfiguration: Die Referenz-VM konnte erstellt, über SSH und HTTP erreicht und mit ihren abhängigen Ressourcen entfernt werden. Damit steht für den PoC eine zweite ausführbare Zielplattform zur Verfügung. Ein zusätzlicher Anbieter würde den Umfang erhöhen, ohne den vorgesehenen Nachweis zu erweitern. Der Entscheid ist als ADR-004 im Abschnitt [Architekturentscheide](#39-architekturentscheide-adrs) festgehalten.

Der bewilligte Antrag nennt einen Student-Account. Tatsächlich wird das AWS Academy Learner Lab als Ausbildungszugang mit temporären Zugangsdaten und eingeschränkten Diensten verwendet. Diese Konkretisierung des Zugangs und seine Bedingungen sind nachfolgend dokumentiert. Das private Kostenlimit von CHF 50 bleibt vom angezeigten Lab-Guthaben von USD 50 getrennt.

#### 3.6.2 Kontobedingungen und Kostenkontrolle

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

Das konkrete Ablaufdatum des Lab-Zugangs beziehungsweise Guthabens ist nicht bekannt. Sitzungstimer und Kostenbudget geben darüber keine Auskunft. Dieser Stand der Prüfung ist in US14 und US15 festgehalten. Beide Stories sind abgeschlossen.

#### 3.6.3 Budgetwarnungen und Kostenstand

Ich habe mit [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) das Budget `diplomarbeit-gesamt` eingerichtet. Der [CSV-Export](nachweise/aws-budget-20261015/budgets.csv) bestätigt Betrag, Zeitraum und Status `HEALTHY`.

| Einstellung | Stand |
| --- | --- |
| Budget | USD 50, Zeitraum 15.10.2026 bis 01.02.2027 gemäss Export |
| Warnschwellen | 50 und 80 Prozent der tatsächlichen Kosten, entsprechend USD 25 und USD 40 |
| Empfänger | Eigene E-Mail-Adresse eingetragen, nicht verifiziert; Warnungen nur in der Konsole sichtbar |
| Automatische Aktionen | Keine automatische Abschaltung eingerichtet |
| Historische Kontokosten | USD 0,92 für 29.06. bis 15.10.2026; keine eindeutige Zuordnung zum einzelnen Smoke-Test |
| Kostenstand am 13.12.2026 | USD 0,07 seit Budgetstart am 15.10.2026; zusammen mit den USD 0,92 davor rund USD 1 für das gesamte Projekt |

Budget und Warnungen sind nur in der AWS-Konsole sichtbar, eine Warnzustellung per E-Mail wurde nicht getestet. Budgetwarnungen sind keine harte Kostensperre. Laut Lab-Anleitung führt dagegen eine Überschreitung des Lab-Guthabens zur Deaktivierung des Kontos.

Die Konsole zeigt die beiden Warnschwellen des Budgets. Keine der beiden Schwellen ist bisher überschritten.

![AWS Budgets mit den zwei Warnungen bei 50 und 80 Prozent der tatsächlichen Kosten, beide nicht überschritten](bilder/screenshots/aws-budget-schwellen.png)

<small id="abb-17"><em>Abbildung 17: Warnschwellen des Budgets in der AWS-Konsole</em></small>


Direkt nach dem Smoke-Test zeigte das Lab noch USD 0 an. Laut Anleitung wird die Verbrauchsanzeige typischerweise erst nach acht bis zwölf Stunden aktualisiert. Für die Bewertung verwende ich deshalb die folgende Preisabschätzung und den separat bezeichneten historischen Kontokostenstand.

Die gespeicherten Kostenfilter sind im CSV-Export nicht auswertbar. Die [Auswertungsnotiz](nachweise/aws-budget-20261015/auswertung.txt) hält den damaligen Erfassungsstand fest.

#### 3.6.4 Preisabschätzung der Referenz-VM

Die folgende Planungsrechnung verwendet die veröffentlichten Preisangaben der angegebenen Quellen. Grundlage ist die getestete Konfiguration in `us-east-1`: Linux auf `t3.small`, 12 GiB `gp3` und eine öffentliche IPv4-Adresse. Die dokumentierten 3000 IOPS und 125 MiB/s des Datenträgers entsprechen der enthaltenen Basisleistung.

| Bestandteil | Rechenansatz | USD je Stunde |
| --- | --- | ---: |
| EC2 `t3.small` | Veröffentlichter Linux/Unix-On-Demand-Preis für Nord-Virginia | 0,0209 |
| 12 GiB EBS `gp3` | 12 × USD 0,08 je GiB-Monat, verteilt auf einen angenommenen Monat mit 720 Stunden | 0,00133 |
| Öffentliche IPv4-Adresse | Eine zugewiesene Adresse | 0,0050 |
| Summe | Eine VM mit diesen Ressourcen | rund 0,02723 |

Quellen: [AWS T3](https://aws.amazon.com/ec2/instance-types/t3/), [AWS gp3-Speicherpreis](https://docs.aws.amazon.com/prescriptive-guidance/latest/optimize-costs-microsoft-workloads/ebs-migrate-gp2-gp3.html), [EBS-Abrechnung](https://aws.amazon.com/ebs/pricing/) und [IPv4-Preis](https://aws.amazon.com/vpc/pricing/). Die EBS-Umrechnung mit 30 Tagen ist eine einheitliche Rechenannahme; abgerechnet werden die tatsächlichen Nutzungszeiträume der einzelnen Ressourcen.

Für die CHF-Einordnung dient das auf dem [SNB-Datenportal](https://data.snb.ch/en) veröffentlichte Monatsmittel August 2026: 1 USD = CHF 0,8078. Die Umrechnung ist damit historisch nachvollziehbar; die tatsächliche Abrechnung kann einen anderen Kurs verwenden.

| Planungsszenario | Angenommene VM-Zeit | Geschätzte USD | CHF mit dieser Umrechnungsbasis |
| --- | ---: | ---: | ---: |
| Eine Bereitstellung für 30 Minuten | 0,5 Stunden | 0,0136 | 0,0110 |
| Drei PoC-Läufe mit je einer Erstellung und einer Neuerstellung nach Reset, jeweils 30 Minuten | 3 Stunden insgesamt | 0,0817 | 0,0660 |
| Beispiel für Entwicklung und weitere Tests | 20 Stunden insgesamt | 0,5447 | 0,4400 |

Die Schätzung umfasst EC2, Basisleistung des Datenträgers und eine öffentliche IPv4-Adresse während der angenommenen Laufzeit. Zusätzliche CPU-Surplus-Credits, IOPS, Durchsatzoptionen, S3, weiterer Datenverkehr, Steuern und andere Dienste sind nicht eingerechnet. Sie setzt einen zeitnahen vollständigen Abbau voraus und wird nicht als gemessener Preis des Smoke-Tests verwendet.

Das Lab-Budget von USD 50 entspricht mit dieser Rechenbasis CHF 40,39. Das private Limit bleibt CHF 50. Den Kostenstand am Ende der Arbeit nennt das Kapitel [Zielerreichung](#budget-aufwand-und-risiken).

### 3.7 Zielarchitektur

Der Agent liest die YAML-Definition, speichert den Lauf in SQLite und ruft für die gewählte Plattform den passenden Adapter auf.

#### 3.7.1 Systemkontext

Die Bedienperson übergibt der CLI eine YAML-Definition und wählt KubeVirt oder AWS. Die gleiche CLI steuert beide Plattformen.

```mermaid
flowchart TD
    Person["Bedienperson: Diplomand oder Dozent"]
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

<small id="abb-18"><em>Abbildung 18: Systemkontext der Bereitstellungslösung</em></small>

Die Systemgrenze umfasst die CLI, den Agenten, SQLite und die Adapter. Der lesende Statusserver greift auf denselben gespeicherten Zustand zu. Kubernetes mit KubeVirt sowie AWS liegen ausserhalb dieser Grenze. Pro Lernumgebung wird eine der beiden Zielplattformen verwendet. Die YAML-Definition beschreibt die fachlichen Anforderungen; die Zuordnung zu konkreten Plattformressourcen übernimmt die Lösung.

Die folgende Übersicht zeigt, wo die Bestandteile laufen. Agent, Adapter und Zustandsdatei liegen auf dem Laborserver, die Bedienperson arbeitet per SSH im Terminal, und AWS wird über das Internet angesprochen.

![Laptop der Bedienperson, Laborserver dl380-01 mit Agent, Adaptern und Zustandsdatei sowie AWS Learner Lab](bilder/diagramme/diagramm-umgebung.png)

<small id="abb-19"><em>Abbildung 19: Verteilung von Agent, Adaptern und Zustandsdatei auf die beteiligten Systeme</em></small>

#### 3.7.2 Komponentensicht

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

<small id="abb-20"><em>Abbildung 20: Aufbau von CLI, Agent und Adaptern</em></small>

Die Kommandozeilenschnittstelle nimmt Definition und Zielplattform entgegen. Der Agent validiert die Eingabe und steuert den Auftrag. Mit Agent ist hier ein Programm mit festen Regeln gemeint: Es entscheidet anhand der Operation und des gespeicherten Zustands über den nächsten Schritt. Eine Sprachmodellentscheidung ist dafür nicht vorgesehen.

SQLite speichert Modell-Snapshot, Laufkennung, Operationskennung, Phase und Ressourcen-UIDs, wie im Kapitel zum [persistenten Zustand](#44-persistenter-zustand-und-kapazitatsgrenze) beschrieben. Der Snapshot bleibt für einen Lauf unverändert, und sein Hash ordnet die Definition den Plattformressourcen zu. Nach jedem bestätigten Erstellungsschritt werden die UIDs gespeichert. Nach einer verlorenen Antwort versucht ein lesender Abgleich, bereits erzeugte Ressourcen über Kennzeichnungen und Zuordnungen wiederzufinden.

| Zustand | Bedeutung | Zulässige nächste Aktion |
| --- | --- | --- |
| Nicht vorhanden | Keine laufbezogenen Ressourcen vorhanden | create |
| Wird erstellt | Aufbau begonnen, Dienst noch nicht bereit | status; laufenden Auftrag abwarten |
| Bereit | VM läuft und Dienstprüfung ist erfolgreich | status, reset oder delete |
| Wird gelöscht | Abbau begonnen, Endkontrolle läuft | status; laufenden Auftrag abwarten |
| Fehler | Aufbau, Dienstprüfung oder Abbau fehlgeschlagen | status; behandelten Reset oder Abbau fortsetzen beziehungsweise bereinigen |

Nur eine schreibende Operation darf gleichzeitig auf derselben Umgebung laufen. Eine wiederholte Erstellung darf keine Dublette erzeugen. Die Operationskennung unterscheidet einen neuen Auftrag von der Wiederaufnahme nach einem Abbruch. Ein erneutes delete einer bereits entfernten Umgebung bleibt ohne zusätzliche Wirkung. Beim Reset wird erst nach bestätigtem Abbau aus dem Snapshot neu erstellt.

Die Adapter kapseln die Übersetzung in Kubernetes- beziehungsweise AWS-Aufrufe. Beispielsweise kann die Mindestanforderung an CPU und RAM auf AWS nur über einen passenden Instanztyp erfüllt werden; auf KubeVirt entstehen daraus VM-Ressourcen im Manifest. Die fachliche Definition enthält diese Unterschiede nicht.

Agent und lokal gestarteter MCP-Adapter kommunizieren über stdio. MCP-Nachrichten laufen über die Standardein- und -ausgabe, Diagnosemeldungen getrennt über stderr. Der Werkzeugvertrag beschreibt Aufrufe, Antworten und Fehler. Grundlage der Anbindung ist das MCP-Python-SDK. SDK, Protokollaushandlung und Werkzeuge sind im Kapitel zum [MCP-Vertrag](#45-mcp-vertrag-und-adapterkommunikation) festgehalten.

Der [lesende Statuszugriff](#410-lesender-statuszugriff) ergänzt diesen Ablauf. Der Statusserver verwendet dieselbe Live-Prüfung für VM und HTTP-Dienst wie der Befehl `status`.

### 3.8 Bewertungskonzept

Die Bewertung beantwortet zwei Fragen getrennt: ob der Agent die Bereitstellung gegenüber dem heutigen Verfahren verbessert, und ob die MCP-Anbindung gegenüber dem direkten Aufruf einen Nutzen bringt.

#### Vorher-Nachher-Vergleich

Verglichen werden die verstrichene Zeit bis zur HTTP-Bereitschaft und die Zeit für den endgültigen Abbau. Reset, Wiederaufnahme und Fehlerbehandlung sind eigene Funktionsprüfungen. Bei der aktiven Bedienzeit gelten die Erfassungsgrenzen der [LernMAAS-Basisserie](#lernmaas-basisserie).

#### Vergleich der MCP-Anbindung

Der Vergleich setzt denselben Provider-Code und dieselben Eingaben voraus. Ein Weg ruft den Provider direkt aus Python auf, der andere über MCP. Mit Provider bezeichne ich den Python-Code eines Adapters, der die Plattformaufrufe ausführt; der Adapter ist der MCP-Prozess um diesen Code. Die folgenden Kriterien bestimmen, welche Unterschiede der Vergleich erfasst.

| Kriterium | Gewicht | Leitfrage |
| --- | ---: | --- |
| Kopplung | 20 % | Welche Abhängigkeiten entstehen zwischen Agent, Vertrag und Provider? |
| Aufwand | 20 % | Welche zusätzlichen Komponenten, Konfigurationen und Aufrufe benötigt MCP? |
| Testbarkeit | 20 % | Wie lassen sich Adapter und Fehlerfälle jeweils isoliert prüfen? |
| Fehlerbehandlung | 20 % | Wie werden Plattformfehler, Timeouts und Prozessabbrüche an den Agenten übermittelt? |
| Erweiterbarkeit | 20 % | Welche Änderungen wären für einen weiteren Adapter erforderlich? |

Beide Wege verwenden dieselbe Adapterlogik. Der Vergleich untersucht damit, was sich durch die zusätzliche Prozess- und Protokollgrenze ändert.

Die Projektbeschreibung nennt die fünf Kriterien ohne Rangfolge, deshalb gewichte ich sie gleich. Jeder Weg erhält pro Kriterium 1 bis 3 Punkte: 3 Punkte für gut erfüllt, 2 Punkte für erfüllt mit Einschränkungen und 1 Punkt für schlecht erfüllt. Die gewichtete Summe liegt damit zwischen 1 und 3 Punkten. Gewichte und Skala habe ich am 07.12.2026 vor dem Vergleich festgelegt, ein Ergebnis zugunsten des direkten Aufrufs ist zulässig.

Die Aufteilung in einen Adapter pro Plattform und das MCP-Protokoll zwischen Agent und Adapter sind zwei Entscheide, die Bewertung beurteilt sie getrennt. Für das Kriterium Aufwand messe ich zusätzlich, wie lange die lesende Abfrage des Plattformstatus auf KubeVirt auf beiden Wegen dauert, mit je zehn Aufrufen.

### 3.9 Architekturentscheide (ADRs)

Wichtige technische Entscheide halte ich als Architectural Decision Records (ADRs) fest. Jeder ADR beschreibt den Kontext, die betrachteten Alternativen, den Entscheid und seine Konsequenzen. Das Format folgt einer verkürzten Variante des [MADR-Schemas](https://adr.github.io/madr/) (Markdown Architectural Decision Records), wie ich es schon in der [Semesterarbeit 5](https://cancani.com/gitops-platform-semesterarbeit5/dokumentation/) verwendet habe. Die Entscheide liegen innerhalb der bewilligten technischen Entscheidungsbefugnisse. ADR-001 bis ADR-004 stammen aus der Erhebung und der Cloud-Auswahl in Sprint 1, ADR-005 bis ADR-008 betreffen den Aufbau des Agenten und sind während der Umsetzung gefallen.

**ADR-Übersicht**

| ADR | Titel |
| --- | --- |
| [ADR-001](#adr-001-dl380-01-als-zielplattform-statt-zweiknoten-cluster) | dl380-01 als Zielplattform statt Zweiknoten-Cluster |
| [ADR-002](#adr-002-nodeport-fur-die-erreichbarkeit-des-testdienstes) | NodePort für die Erreichbarkeit des Testdienstes |
| [ADR-003](#adr-003-microk8s-hostpath-als-speicherklasse) | microk8s-hostpath als Speicherklasse |
| [ADR-004](#adr-004-aws-als-zweite-zielplattform) | AWS als zweite Zielplattform |
| [ADR-005](#adr-005-eigener-regelbasierter-agent-statt-terraform-opentofu-oder-lerncloud) | Eigener regelbasierter Agent statt Terraform, OpenTofu oder lerncloud |
| [ADR-006](#adr-006-kubectl-als-unterprozess-statt-kubernetes-api-bibliothek) | kubectl als Unterprozess statt Kubernetes-API-Bibliothek |
| [ADR-007](#adr-007-sqlite-als-zustandsspeicher-des-agenten) | SQLite als Zustandsspeicher des Agenten |
| [ADR-008](#adr-008-mcp-als-schnittstelle-zwischen-agent-und-adaptern) | MCP als Schnittstelle zwischen Agent und Adaptern |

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

**Links**

- [Freigegebene Hardware](#311-freigegebene-hardware), [Vorgefundener Zustand auf dl380-01](#313-vorgefundener-zustand-auf-dl380-01), [Zweitsystem kvcontrol](#314-zweitsystem-kvcontrol)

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

Der Testdienst wird über einen Service vom Typ NodePort erreichbar gemacht.

**Begründung**

[NodePort](https://kubernetes.io/docs/concepts/services-networking/service/) ist ein Standardmittel von Kubernetes, braucht keine Änderung an der Plattform, ist aus dem Verwaltungsnetz direkt erreichbar und vom Adapter mit wenigen Zeilen erzeugbar. `virtctl port-forward` eignet sich für manuelle Arbeit, für einen automatisierten Check müsste der Agent aber einen Prozess offen halten. Multus mit Netzwerkbrücke liegt am nächsten an einer produktiven Lernumgebung, erfordert aber Eingriffe in die Netzwerkkonfiguration des Systems, das den Fernzugriff trägt. Dieser Weg ist für den Proof of Concept verworfen und wird im Ausblick als produktionsnaher Weg behandelt.

**Konsequenzen**

*Positiv*

- HTTP und SSH sind ohne zusätzliche Netzwerktechnik erreichbar
- Der NodePort-Service gehört zum Inventar des Laufs und wird mit ihm abgebaut

*Negativ*

- Die Maschine hat keine Adresse im Labornetz, eine produktive Netzwerkanbindung bleibt ausserhalb des PoC
- Pro Lauf wird ein Port aus dem NodePort-Bereich belegt

*Neutral*

- Auf AWS übernimmt die Security Group mit öffentlicher Adresse die entsprechende Rolle

**Links**

- [Vorgefundener Zustand auf dl380-01](#313-vorgefundener-zustand-auf-dl380-01), [Netzwerk und Zugriff](#netzwerk-und-zugriff)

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

**Links**

- [Abbau und Speicherabschluss](#abbau-und-speicherabschluss), [Speicher](#speicher) in der Übertragbarkeit

#### ADR-004: AWS als zweite Zielplattform

**Kontext und Problemstellung**

Der Antrag verlangt genau eine Public Cloud neben der lokalen Plattform und lässt Azure oder AWS offen. Der Zugang erfolgt über einen Ausbildungszugang mit privatem Kostenlimit von CHF 50.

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

Der Zugang über das Academy Learner Lab ist vorhanden, und ich kenne die Plattform aus dem Lehrgang. EC2 bietet die benötigten Aufrufe. Der Smoke-Test belegt die praktische Eignung für die Referenzkonfiguration: Die Referenz-VM konnte erstellt, über SSH und HTTP erreicht und mit ihren abhängigen Ressourcen entfernt werden. Der bewilligte Antrag nennt einen Student-Account; tatsächlich wird das Learner Lab als Ausbildungszugang mit temporären Zugangsdaten und eingeschränkten Diensten verwendet.

**Konsequenzen**

*Positiv*

- Zweite ausführbare Zielplattform ohne neuen Anbieterzugang
- Budget und Warnungen im Konto eingerichtet, das private Kostenlimit bleibt vom Lab-Guthaben getrennt

*Negativ*

- Temporäre Zugangsdaten, eingeschränkte Dienste und unbekanntes Ablaufdatum des Labs
- Für den Betrieb wäre ein reguläres AWS-Konto nötig

*Neutral*

- Ein Wechsel auf Azure wäre ein eigener Adapter mit denselben fünf Werkzeugen

**Links**

- [Auswahl der Public-Cloud-Plattform](#36-auswahl-der-public-cloud-plattform), [AWS-Smoke-Test](#aws-smoke-test)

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

- Erstellen und Zerstören sind selbst geschrieben, wofür Terraform eine fertige Lösung gewesen wäre, rund 100 Stunden Entwicklung in fünf Wochen
- Kein Zustandsabgleich im Sinn von `terraform plan`, der Agent kennt nur die Ressourcen seines Inventars
- Ein Vergleich mit einer Terraform-Umsetzung derselben Referenz liegt nicht vor und gehört in den Ausblick

*Neutral*

- Die Definition bleibt plattformneutral, eine spätere Terraform-Umsetzung könnte dieselbe YAML-Datei lesen

**Links**

- [Zielsetzungen und Erfolgskriterien](#14-zielsetzungen-und-erfolgskriterien), [Komponentensicht](#372-komponentensicht), [Quellen und Umgang mit internen Unterlagen](#328-quellen-und-umgang-mit-internen-unterlagen)
- lerncloud: https://github.com/mc-b/lerncloud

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

**Links**

- [KubeVirt-Adapter und Ressourcenverwaltung](#46-kubevirt-adapter-und-ressourcenverwaltung), [Zielumgebung](#zielumgebung) in der Übertragbarkeit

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

**Links**

- [Persistenter Zustand und Kapazitätsgrenze](#44-persistenter-zustand-und-kapazitatsgrenze), [Lesender Statuszugriff](#410-lesender-statuszugriff)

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
- Die Bewertung ergab 2,2 Punkte für MCP gegen 2,4 Punkte für den direkten Aufruf: für die Verbindung auf einem Host zeigt der PoC keinen Vorteil, der den Mehraufwand ausgleicht

*Neutral*

- Die Plattformneutralität trägt die Aufteilung in Adapter mit gemeinsamem Vertrag, nicht das Protokoll

**Links**

- [MCP-Vertrag und Adapterkommunikation](#45-mcp-vertrag-und-adapterkommunikation), [Bewertung der MCP-Anbindung](#58-bewertung-der-mcp-anbindung)
- MCP-Python-SDK: https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0

## 4 Umsetzung

Dieses Kapitel beschreibt, was gebaut wurde, in der Reihenfolge, in der es entstanden ist: zuerst die von Hand erstellte Referenz-VM auf KubeVirt, aus der das Fachmodell abgeleitet wurde, dann der Agent mit Kommandozeile und Zustandsführung, danach die MCP-Anbindung und die beiden Adapter für KubeVirt und AWS, zum Schluss die Bedienung und der lesende Statuszugriff für fremde Clients. Die Begründungen für die Entscheide stehen im Kapitel Analyse und Konzept, die Prüfungen im Kapitel Tests und Messungen.

### 4.1 Referenz-Lernumgebung auf KubeVirt

Als erste Umsetzung habe ich die Referenz-VM auf der vorhandenen KubeVirt-Plattform von Hand bereitgestellt, bevor eine Zeile Agentencode existierte. Das [Referenzmanifest](messungen/laeufe/kv-ref-20260922-01/manifest.yaml) enthält einen eigenen Namespace, die VM mit DataVolume und einen NodePort-Service für SSH und HTTP, cloud-init hinterlegt den öffentlichen Schlüssel und startet den Testdienst.

Der Lauf hat zwei Dinge gezeigt. Erstens funktioniert die Referenz: Ich erreichte die VM über HTTP und SSH. Zweitens reicht die Löschung des Namespace als Abbau nicht aus: Der PV blieb danach zunächst im Zustand `Released`, und erst die Nachkontrolle bestätigte, dass PV und Datenverzeichnis entfernt waren. Der automatisierte Abbau prüft deshalb bis heute beide Endzustände.

Aus dem Manifest habe ich die fachlichen Felder für das gemeinsame Modell abgeleitet: Grösse der VM, Betriebssystem, Zugang und Testdienst. Abbild-URL, Namespace, StorageClass, NodePorts und Ressourcen-IDs bleiben Plattformdetails, die der Adapter kennt und das Modell nicht. Konfiguration, Zeiten und Belege des Versuchs stehen im [Referenzlauf](#kubevirt-referenzlauf).

### 4.2 Plattformneutrales Fachmodell

Das Fachmodell trennt den gewünschten Testfall von seiner technischen Umsetzung: Es beschreibt, was eine Lernumgebung braucht, und sagt nichts darüber, wie KubeVirt oder AWS das bereitstellen. Umgesetzt sind Modellversion `1.0`, das JSON-Schema, Beispiele und die lokale Validierung. US17 und US18 sind nach dem Abgleich von Code und Tests abgeschlossen.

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
| `name` | Name der Lernumgebung aus Kleinbuchstaben, Ziffern und einzelnen Bindestrichen, beginnend mit einem Buchstaben; höchstens 63 Zeichen |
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

Der AWS-Adapter weist m426 ab, weil der festgelegte Instanztyp `t3.small` nur 2048 MiB bietet. Die Definitionen sind mit der Modellprüfung und den automatisierten Tests geprüft. Auf KubeVirt habe ich alle drei Profile erstellt und wieder entfernt, bei m426 waren in der VM 3409 MiB Arbeitsspeicher sichtbar. Auf AWS liegen für die Profile keine Läufe vor.

#### Lokale Validierung

Für die Modellprüfung sind [PyYAML](https://pyyaml.org/wiki/PyYAMLDocumentation) 6.0.3 und jsonschema 4.26.0 in `requirements.txt` festgeschrieben. Die Validierung verwendet ein lokales Schema und benötigt nach der Installation keinen Netzwerkzugriff. Die explizite Auswahl von `Draft202012Validator` und die zusätzliche Formatprüfung folgen der [jsonschema-Dokumentation](https://python-jsonschema.readthedocs.io/en/stable/validate/).

Im aktivierten Python-Umfeld, aus dem Repository-Verzeichnis:

```bash
python -m pip install -r requirements.txt
python scripts/modell-pruefen.py modell/beispiele/referenz.yaml
python scripts/modell-pruefen.py modell/beispiele/ungueltig-ram.yaml
```

Die gültige Definition liefert Exitcode 0 und `Gültig: referenzumgebung (Modellversion 1.0)`. Die ungültige Definition muss Exitcode 1 und `Ungültig: $.vm.resources.minMemoryMiB: Muss mindestens 2048 sein.` liefern. Die Angabe bezeichnet den betroffenen Feldpfad und die verletzte Mindestanforderung.

Auf dem Zielsystem liefern die beiden Aufrufe die folgende Ausgabe.

![Terminal mit gültiger Prüfung der Referenzdefinition und abgewiesener Definition mit zu wenig Arbeitsspeicher](bilder/terminal/terminal-modell-pruefen.png)

<small id="abb-21"><em>Abbildung 21: Modellprüfung einer gültigen und einer ungültigen Definition</em></small>

Neben den Schemaregeln prüft der YAML-Lader mehrdeutige Eingaben: doppelte Feldnamen, Alias-Verweise, mehrere Dokumente und nicht JSON-kompatible Werte werden abgewiesen. Die Ed25519-Prüfung kontrolliert auch den binären Aufbau des öffentlichen Schlüssels. Fehlermeldungen nennen den betroffenen Feldpfad, ohne eingegebene Werte oder YAML-Zeilen auszugeben. Das Werkzeug validiert Dateien und verändert keine Infrastruktur.

Automatisierte Modelltests prüfen Pflichtfelder, Mindestkapazitäten, Datentypen, Versionen, Plattformfelder, öffentliche Schlüssel und fehlerhafte YAML-Eingaben. Befehlsaufrufe aus einem anderen Arbeitsverzeichnis prüfen zusätzlich Ausgabe und Exitcodes. Die vollständigen Prüfbefehle und die Abgrenzung zu echten Infrastrukturtests stehen in der [Funktionsprüfung des lokalen Agenten](#55-funktionsprufung-des-lokalen-agenten).

### 4.3 Agent und Kommandozeile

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

<small id="abb-22"><em>Abbildung 22: Weg eines Erstellungsbefehls von der Eingabe bis zur Bereitschaftsmeldung</em></small>

Die Lösung enthält zwei voneinander unabhängige MCP-Verbindungen. Die erste verbindet den Agenten mit dem KubeVirt- oder AWS-Adapter und wird bei jedem Befehl verwendet. Die zweite ist der [lesende Statusserver](#410-lesender-statuszugriff), über den ein externer MCP-Client den Zustand einer Lernumgebung abfragen kann. Für die Bedienung über die CLI wird der Statusserver nicht gebraucht.

#### Kennungen

Drei Angaben kommen in fast jedem Befehl vor, die Hilfe `python -m agent --help` erklärt sie ebenfalls und zeigt Beispielbefehle:

| Angabe | Bedeutung | Beispiel |
| --- | --- | --- |
| Name, `--name` | Frei gewählter Name der Maschine. Er bleibt für create, status, reset und delete gleich. Intern heisst er Laufkennung; die frühere Schreibweise `--run-id` gilt weiter. | `demo-01` |
| Operationskennung, `--operation-id` | Kennung eines einzelnen Auftrags. Der Agent erzeugt sie selbst. Sie wird nur angegeben, um einen unterbrochenen Auftrag fortzusetzen. | `reset-demo-01` |
| Anzahl, `--count` | Mehrere gleiche Lernumgebungen aus derselben Definition. Die Namen erhalten die Endungen `-1`, `-2` und so weiter. Mit derselben Anzahl gelten status, reset und delete für die ganze Gruppe. | `--name demo --count 2` ergibt `demo-1` und `demo-2` |

Für den normalen Ablauf genügt der Name. Nach einem Fehler nennt die Ausgabe die Operationskennung, mit der sich der Auftrag fortsetzen lässt. Bei falschen Eingaben hilft die CLI weiter: Eine ungültig geschriebene Kennung weist sie mit der Schreibregel und einem Beispiel zurück, bei einer unbekannten Laufkennung nennt die Meldung die Kennung und verweist auf die Übersicht, und ist unter dem Namen eine Gruppe gespeichert, nennt sie deren Maschinen und die passende Anzahl für `--count`.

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

`stateFile` bezeichnet die lokale SQLite-Datei. Relative Pfade beziehen sich auf den Ordner der Konfigurationsdatei und nicht auf das aktuelle Arbeitsverzeichnis, bei dieser Vorlage liegt die Datenbank deshalb unter `agent/beispiele/zustand.sqlite3`. `~` wird als Benutzerverzeichnis aufgelöst. Das Einlesen der Konfiguration erzeugt weder eine Datenbank noch einen Adapterprozess.

`command` und `args` bestimmen den Adapterprozess, `timeoutSeconds` begrenzt einen MCP-Aufruf einschliesslich Verbindungsaufbau. Der Adapter wird mit dem Repository als Arbeitsverzeichnis gestartet, und bei `command: python` verwendet der Agent dafür seinen eigenen Python-Interpreter. Das virtuelle Python-Umfeld muss deshalb nicht aktiviert sein, solange der Agent selbst mit dessen Interpreter läuft.

Der Konfigurationsleser verwendet denselben strikten YAML-Lader wie die Modellprüfung und weist unbekannte Felder, fehlende Pflichtangaben, falsche Datentypen und nicht positive Zeitgrenzen zurück. Fehlerausgaben nennen den Feldpfad, ohne eingegebene Werte auszugeben. Eigene Einstellungen können in `agent.local.yaml` liegen. Diese Datei, die SQLite-Dateien und ihre Journaldateien sind von Git ausgeschlossen, Zugangsdaten und private Schlüssel gehören ausserhalb des Repositorys.

Die Hilfe funktioniert ohne Konfigurationsdatei. Die CLI verwendet folgende Exitcodes:

| Code | Bedeutung |
| --- | --- |
| 0 | Befehl erfolgreich oder Hilfe ausgegeben |
| 1 | Konfigurations-, Modell-, Zustands- oder Adapterfehler |
| 2 | Ungültige oder fehlende Kommandozeilenargumente |
| 130 | Operation mit Ctrl+C unterbrochen |

#### Ausgabe

Standardausgabe und Fehlerausgabe verwenden UTF-8. Die CLI zeigt standardmässig lesbare Meldungen: den Namen in der Zeile `Maschine`, den Auftrag, den aktuellen Fortschritt und eine Ergebnisübersicht. Bei Erstellung und Reset unterscheidet sie ausdrücklich zwischen laufender VM und bestätigtem HTTP-Dienst, weil eine laufende VM allein noch keine nutzbare Lernumgebung ist. Die Statusansicht trennt gespeicherte Phase, VM-Zustand, VM-Bereitschaft und HTTP-Bereitschaft und zeigt den Ressourcenbestand in zwei Zeilen: die Zahl der virtuellen Maschinen und die Zahl der zugehörigen Ressourcen, gegliedert nach Ausführung, Speicher und Netzwerk. Eine Lernumgebung mit einer VM umfasst auf KubeVirt deshalb mehrere Ressourcen, etwa Datenträger und Netzwerkdienst. Der Zustand der VM-Instanz erscheint nur, wenn er vom VM-Zustand abweicht. Verfügbare HTTP- und SSH-Zugangsangaben stehen beim Ergebnis. Beim Abbau zeigt die CLI bestätigte Entfernungen und die verbleibende Anzahl bekannter Ressourcen, unveränderte Abbaumeldungen höchstens alle 30 Sekunden.

Mit `--json` bleibt die vollständige maschinenlesbare Ausgabe verfügbar. Lebenszyklusereignisse erscheinen dann als JSON-Zeilen mit UTC-Zeitstempel, Ereignis, Laufkennung und Operationskennung, einschliesslich Zustandsangaben, Ressourcen-UIDs und Speichermetadaten. `platform-status` liefert in diesem Modus das strukturierte Plattformobjekt einschliesslich MCP-Protokollversion. Die Option kann vor oder nach dem Befehlsnamen stehen. Skripte, die CLI-Ausgaben als JSON lesen, müssen `--json` setzen, direkte Python-Aufrufe der Lebenszyklusfunktionen behalten die JSON-Ereignisse als Voreinstellung.

Fehlermeldungen gehen unabhängig vom Ausgabeformat lesbar an stderr. Ein behandelter Lebenszyklusfehler erscheint im JSON-Modus zusätzlich als strukturiertes Fehlerereignis auf stdout. Die Textansicht nennt den gespeicherten Fehlerzustand, die Zahl bekannter Ressourcen und das Vorgehen zur Wiederaufnahme. Das Ausgabeformat verändert weder Exitcodes noch Zustandsübergänge.

### 4.4 Persistenter Zustand und Kapazitätsgrenze

Der Agent merkt sich alles, was er über eine Lernumgebung weiss, in einer SQLite-Datenbank. SQLite ist eine Datenbank in einer einzelnen Datei, braucht keinen eigenen Server und gehört zur Python-Standardbibliothek. Das passt zu einem Agenten, der lokal auf dem Clusterknoten läuft und keine Serverinfrastruktur voraussetzen soll. Bevor der Agent zum ersten Mal etwas auf der Plattform verändert, speichert er die Definition und den Auftrag. Bricht ein Lauf später ab, ist damit immer noch bekannt, welche Umgebung verwaltet wird und welche Ressourcen schon entstanden sind.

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

<small id="abb-23"><em>Abbildung 23: Zustandsübergänge im Normalablauf</em></small>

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

<small id="abb-24"><em>Abbildung 24: Zustandsübergänge bei Fehler und Wiederaufnahme</em></small>

Die Fehlerpfade gelten für behandelte Adapterfehler, Timeouts und Ctrl+C. In allen drei Fällen bleiben der Auftrag, seine letzte Ablaufphase und das bekannte Inventar gespeichert, damit sich der Auftrag später fortsetzen lässt. Die Rückwege aus `error` sind an folgende Bedingungen gebunden:

| Rückweg | Voraussetzung |
| --- | --- |
| Nach `creating` | Fehlgeschlagenes create oder fehlgeschlagenen Reset mit derselben Operationskennung fortsetzen; die gespeicherte Ablaufphase ist `creating` |
| Nach `deleting` | Fehlgeschlagenen Reset oder delete mit derselben Operationskennung fortsetzen; die gespeicherte Ablaufphase ist `deleting` |
| Zur Bereinigung nach `deleting` | Einen neuen delete-Auftrag für die fehlerhafte Umgebung beginnen, beispielsweise nach einem fehlgeschlagenen create |

Ein harter Prozessabbruch führt nicht automatisch in die Phase `error`, denn in SQLite bleibt der Auftrag zunächst als `running` gespeichert. Beim nächsten Schreibbefehl muss der Agent zuerst die exklusive Prozesssitzung erwerben. Für einen geschützten Auftrag gleicht er danach den Plattformbestand lesend ab, ergänzt das Inventar und markiert den verlassenen Auftrag als `interrupted`, sichtbar am Ereignis `operation_recovered`. Derselbe Auftrag kann anschliessend in seiner gespeicherten Ablaufphase fortfahren. Scheitert der Bestandsabgleich, bleibt der laufende Auftrag erhalten. Freigegeben wird er nie allein aufgrund seines Alters oder einer nicht mehr sichtbaren PID, weil ein von Kubernetes angenommener Auftrag unabhängig vom aufrufenden Prozess weiterlaufen kann.

Neue Beobachtungen ergänzen das Inventar, aber eine reine Statusabfrage trägt nie etwas aus: Erst der Abbau bestätigt die Entfernung einer Ressource. Dadurch bleiben auch früher beobachtete Importer-Pods oder temporäre Datenträger für die Abschlusskontrolle bekannt. Antworten eines inzwischen abgelösten Auftrags weist der Agent über die aktuelle Operationskennung ab.

#### Obergrenze von 30 VMs

Modellversion 1.0 beschreibt genau eine VM pro Lauf, eine Schülerzahl oder eine frei wählbare Anzahl VMs ist kein Eingabefeld des Modells. Begrenzt wird deshalb der verwaltete Bestand:

- Innerhalb einer Zustandsdatenbank reservieren höchstens 30 nicht als `absent` bestätigte Läufe einen Platz. Begonnene, bereite, im Abbau befindliche und fehlgeschlagene Läufe zählen mit.
- Prüfung und Reservierung erfolgen atomar beim Erstellungsauftrag. Zwei gleichzeitige Aufträge können denselben freien Platz nicht beide erhalten.
- Auf KubeVirt begrenzt eine ResourceQuota im verwalteten Namespace zusätzlich die Anzahl der VM- und VMI-Objekte auf jeweils 30.

Die Quota schützt den lokalen Namespace auch bei konkurrierenden API-Aufrufen, und der Adapter prüft ihren beobachteten Zustand, bevor er eine VM erstellt. Gemeinsame Basisressourcen ausserhalb des verwalteten Namespace gehören nicht zu dieser Quota, und ein Reset behält seine bestehende Reservierung. Die Zahl 30 ist eine festgelegte Obergrenze, keine nachgewiesene Kapazität des Hosts: Ein Lastversuch mit 30 gleichzeitig nutzbaren VMs wurde nicht durchgeführt, und die Ressourcenanforderungen einer einzelnen VM prüfen weiterhin Modell und Plattform.

### 4.5 MCP-Vertrag und Adapterkommunikation

Agent und Adapter sind getrennte Programme. Der Agent startet den konfigurierten Adapter als lokalen Unterprozess und spricht mit ihm über [MCP mit stdio](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports), also über Standardein- und Standardausgabe des Prozesses. Für jeden Werkzeugaufruf werden Verbindung und Prozess im SDK-Kontext verwaltet. stdout ist dem Protokoll vorbehalten, Diagnosen werden davon getrennt ausgegeben, sonst würden sie die Protokollnachrichten stören. Der KubeVirt-Adapter führt die Kubernetes-Aufrufe über kubectl aus, der AWS-Adapter ruft EC2 und STS über Boto3 auf, und für beide verwendet der Agent denselben MCP-Client.

Die direkten Abhängigkeiten stehen festgeschrieben in `requirements.txt`: PyYAML 6.0.3, jsonschema 4.26.0, MCP-Python-SDK 2.3.0, AnyIO 4.15.1, httpx2 2.16.0 und Boto3 1.43.123. Grundlage der Client- und Server-Anbindung ist das [MCP-Python-SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0). Client und Server handeln beim Verbindungsaufbau die Protokollversion aus, der lokale Durchstich verwendete `2026-07-28`. Im eigenen Client ist keine Protokollversion fest eingetragen.

Beide Adapter bieten denselben Satz von Werkzeugen an. Für `adapter/kubevirt.py` sind das:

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

### 4.6 KubeVirt-Adapter und Ressourcenverwaltung

Der KubeVirt-Adapter verwendet die vorhandene MicroK8s-Installation über `microk8s kubectl`. Die Projektbeschreibung spricht von Aufrufen der nativen Plattform-APIs; der Aufruf des offiziellen Kommandozeilenwerkzeugs statt einer Client-Bibliothek ist ein bewusster Entscheid, den [ADR-006](#adr-006-kubectl-als-unterprozess-statt-kubernetes-api-bibliothek) begründet. Die Aufrufe erfolgen als Argumentliste ohne Shell-Auswertung, schreibende Objekte gehen als JSON über stdin, lesende Aufrufe liefern JSON zurück. Der Kubernetes-Zugriff setzt die bereits berechtigte lokale Benutzerumgebung voraus, die Agent-Konfiguration enthält deshalb keine Clusterzugangsdaten.

#### Umsetzung des Modells

`adapter/kubevirt_manifest.py` übersetzt Modellversion 1.0 in eine [VM](https://kubevirt.io/user-guide/user_workloads/lifecycle/) mit [DataVolume](https://kubevirt.io/user-guide/storage/containerized_data_importer/) und einen NodePort-Service. Die wesentlichen Zuordnungen sind:

| Fachliche Angabe | KubeVirt-Umsetzung |
| --- | --- |
| CPU, RAM und Datenträger | CPU-Kerne, Gastspeicher und Speicheranforderung des DataVolume |
| Ubuntu 24.04, x86_64 | Festgelegtes [Canonical-Cloud-Abbild für Noble](https://cloud-images.ubuntu.com/noble/) auf amd64 |
| Benutzer und öffentlicher SSH-Schlüssel | cloud-init mit gesperrter Passwortanmeldung |
| HTTP-Testdienst | systemd-Dienst mit Python-HTTP-Server und erwartetem Inhalt auf Gastport 8080 |
| HTTP und SSH | NodePort-Service mit dynamisch vergebenen Ports |

Das verwendete Abbild ist der Canonical-Build `20260911` aus dem manuellen Referenzlauf. Die veröffentlichte Prüfsumme steht als Annotation an der VM, der Agent prüft das heruntergeladene Abbild zur Laufzeit aber nicht nochmals dagegen. Die gemeinsame Funktion in `adapter/cloud_init.py` richtet Benutzer, öffentliche SSH-Schlüssel und HTTP-Testdienst für beide Plattformen ein. Paketaktualisierungen und Distributionsupgrades sind darin deaktiviert, damit der Start reproduzierbar bleibt.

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

### 4.7 Lebenszyklus und Fehlerbehandlung

Dieser Abschnitt beschreibt, was bei den vier Befehlen im Einzelnen passiert und wie der Agent mit Fehlern umgeht. Die Zustandsübergänge dazu stehen im Abschnitt zum persistenten Zustand.

#### create und status

create prüft Modell, Kennungen und Zielplattform und speichert danach Snapshot, Auftrag und Reservierung in SQLite. Erst dann ruft es den Adapter auf. Der MCP-Adapter bestätigt die im jeweiligen Erstellungsschritt angelegten oder beobachteten Ressourcen, bei AWS kann ein einziger EC2-Start zugleich eine Instanz, einen Datenträger und eine Netzwerkschnittstelle erzeugen. Der Agent sichert die zurückgemeldeten Ressourcen-IDs vor dem nächsten Schritt. Ist die Erstellung vollständig, beginnt die Bereitschaftsprüfung.

Eine laufende VM genügt dafür nicht. Zusätzlich muss der HTTP-Test Status 200 und den erwarteten Inhalt liefern, bei KubeVirt wird dazu die VMI-Phase geprüft, bei AWS der entsprechend abgebildete EC2-Instanzzustand. Der HTTP-Client folgt keinen Weiterleitungen, verwendet keine Umgebungs-Proxys und begrenzt Zeit und Antwortgrösse. Eine Antwort über 4096 Byte oder mit falschem Inhalt gilt nicht als bereit.

status liest den gespeicherten Lauf und fragt die Plattform neu ab. Es zeigt `storedPhase`, `vmState`, `vmiPhase`, `vmReady` und `serviceReady` getrennt, weil die gespeicherte Phase und die Wirklichkeit auseinanderliegen können: Ein fehlgeschlagener Auftrag kann `storedPhase: error` haben, obwohl die bisherige VM weiterläuft und der Dienst antwortet, und umgekehrt beweist eine früher gespeicherte Phase `ready` keine aktuelle Nutzbarkeit. Die Statusprüfung ergänzt das Inventar, repariert den Ablauf aber nicht automatisch.

Wird create für eine bereits als bereit gespeicherte Umgebung mit demselben Modell und derselben Plattform wiederholt, prüft der Agent nur den bestehenden Lauf und erstellt keine zweite VM. Ein abweichendes Modell unter derselben Laufkennung weist er zurück.

#### reset und delete

Reset startet für eine bereite Umgebung einen Abbau. Erst wenn der gesamte bekannte Bestand als entfernt bestätigt ist, wechselt die gespeicherte Ablaufphase von `deleting` nach `creating`, danach erstellt der Agent die Umgebung aus dem unveränderten Snapshot neu und wartet erneut auf die HTTP-Bereitschaft. Die neue VM hat auf KubeVirt eine neue UID und auf AWS eine neue Instanz-ID.

Die Wiederholung des zuletzt abgeschlossenen Reset-Auftrags löst nur eine Statusprüfung aus, eine ältere, bereits verwendete Operationskennung wird abgewiesen, und eine neue Reset-Kennung startet einen neuen Reset. Nach einem behandelten Reset-Fehler setzt dieselbe Kennung die gespeicherte Phase fort. Auf AWS bildet diese Kennung zusammen mit der Laufkennung den EC2-ClientToken für die Neuerstellung, sodass ein wiederholter Start keine zweite Instanz erzeugt.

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

Bei einem behandelten Adapterfehler oder Ctrl+C speichert der Agent `error` und behält das bekannte Inventar. Der lesende Abgleich versucht auch Ressourcen zu erfassen, deren API-Aufruf erfolgreich war, deren Antwort aber verloren ging. Ausgetragen wird eine Ressource erst nach bestätigter Entfernung. Für die Wiederaufnahme gilt je nach Situation:

| Situation | Vorgehen im vorhandenen Ablauf |
| --- | --- |
| Reset nach behandeltem Fehler | Dieselbe Reset-Kennung erneut verwenden; die gespeicherte Abbau- oder Erstellungsphase wird fortgesetzt |
| delete nach behandeltem Fehler | Dieselbe Löschkennung erneut verwenden und den Restbestand abgleichen |
| Fehlgeschlagenes create | Dieselbe Erstellungskennung mit unverändertem Modell und unveränderter Plattform fortsetzen oder mit delete bereinigen |
| Hart beendeter Prozess mit geschütztem Auftrag `running` | Dieselbe Kennung verwenden; erst Prozesssitzung erwerben, Bestand lesen und dann die gespeicherte Phase fortsetzen |
| Noch aktiver Agent oder Adapter | Zweiter Schreibbefehl wird abgewiesen; den ursprünglichen Auftrag weiterlaufen lassen |
| Alter laufender Auftrag ohne Prozessschutz | Automatische Übernahme wird abgewiesen; eine fehlende alte Prozesssperre bestätigt kein Prozessende |
| Fremde UID, unpassende Kennzeichnung oder unklare Speicherzuordnung | Fehler prüfen; der Adapter übernimmt oder entfernt das widersprüchliche Objekt nicht ungeprüft |

Die Prozesssperre und die Sitzungsprüfung schützen nur die lokalen Agenten- und Adapterprozesse. Ein bereits von Kubernetes angenommener Auftrag kann unabhängig vom Ende des aufrufenden Prozesses weiterlaufen, deshalb bestätigt erst der anschliessende Ressourcenabgleich den erreichten Plattformzustand. Die auf KubeVirt geprüften Abbruch- und Timeout-Fälle stehen in der [Funktionsprüfung des lokalen Agenten](#55-funktionsprufung-des-lokalen-agenten), der auf AWS ausgeführte Ablauf mit Reset und Wiederaufnahme nach Ctrl+C in der [Funktionsprüfung des AWS-Agenten](#56-funktionsprufung-des-aws-agenten).

### 4.8 Bedienung auf der lokalen Plattform

Der erprobte Betriebsweg führt per SSH auf den lokalen Clusterknoten `dl380-01`. Dort laufen Agent, MCP-Adapter und Speicherprüfung, denn die Speicherprüfung braucht Zugriff auf das lokale Datenverzeichnis. Voraussetzung sind Python 3.12 mit [venv](https://docs.python.org/3/library/venv.html)-Unterstützung, Git, der berechtigte MicroK8s-Zugriff sowie KubeVirt, CDI und die Speicherklasse `microk8s-hostpath`. Für den Betrieb fasst das [Runbook](runbook.md) die Voraussetzungen, die Bedienung beider Plattformen, alle Exit- und Fehlercodes mit Massnahmen, die Wiederaufnahme und den Abbau mit Nachkontrolle auf einer eigenen Seite zusammen.

Eine neue Arbeitskopie wird so eingerichtet:

```bash
git clone https://github.com/Cancani/diplomarbeit.git
cd diplomarbeit
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Fehlt unter Ubuntu das venv-Modul, muss zuerst das zur Python-Version passende Paket installiert werden, auf dem verwendeten System `python3.12-venv`, danach den Befehl für das virtuelle Umfeld nochmals ausführen. Nach jeder neuen SSH-Anmeldung wird im Repository `source .venv/bin/activate` aufgerufen.

Die technische Erreichbarkeit und die Hilfe lassen sich vor einer Erstellung prüfen:

```bash
python -m agent --help
python -m agent reset --help
python -m agent platform-status --platform kubevirt
```

Ohne weitere Angabe gilt die Standardkonfiguration. Eine andere Konfigurationsdatei wird mit `--config` vor dem Befehlsnamen angegeben.

Die Hilfe nennt die fünf Befehle, die Optionen, die Begriffe Name, Operationskennung und Anzahl sowie Beispielbefehle für eine einzelne Maschine und für eine Gruppe.

![Terminal mit der vollständigen Hilfe von python -m agent](bilder/terminal/terminal-agent-help.png)

<small id="abb-25"><em>Abbildung 25: Hilfe der Kommandozeile mit Befehlen, Begriffen und Beispielen</em></small>

`platform-status` liest Knoten, KubeVirt und VM-/VMI-Bestand, erstellt aber keine Lernumgebung und bestätigt keine HTTP-Bereitschaft. Wer im Gast auch SSH verwenden will, braucht vor dem eigenen Lauf den privaten Schlüssel zum öffentlichen Schlüssel aus der fachlichen Definition.

Für eine vollständige maschinenlesbare Statusausgabe wird `--json` ergänzt:

```bash
python -m agent status --name demo-01 --json
```

Dieselbe Option steht bei create, reset, delete und platform-status zur Verfügung. Eine Umleitung von stdout speichert die JSON-Ausgabe, Fehlermeldungen bleiben auf stderr. Die Nachweisauszüge enthalten die Ausgabe des jeweils dort genannten Code-Stands.

Welche Lernumgebungen vorhanden sind, zeigt `status` ohne Laufkennung:

```bash
python -m agent status
```

Die folgenden Befehle verwenden für eine Beispielumgebung durchgehend die Laufkennung `demo-01`:

```bash
python -m agent create modell/beispiele/referenz.yaml --platform kubevirt --name demo-01
python -m agent status --name demo-01
python -m agent reset --name demo-01
python -m agent delete --name demo-01
```

Erwartet wird nach create die Meldung, dass VM und HTTP-Dienst bereit sind, nach reset dieselbe Meldung mit neuen Ports und nach delete die Bestätigung, dass die Lernumgebung vollständig entfernt ist. Im JSON-Modus heissen diese Ereignisse `ready`, `reset_completed` und `deleted`. Zugangsadresse und vergebene Ports stehen in der Statusausgabe und können sich nach einem Reset ändern.

Die folgenden Terminalfenster zeigen diesen Ablauf am 10.12.2026 auf `dl380-01`. Der Agent meldet bei create die bestätigten Ressourcen, die Bereitschaftsprüfung mit verbleibendem Zeitlimit und zum Schluss Adresse und Ports. Die Übersicht ohne Laufkennung listet die vorhandene Lernumgebung, die Einzelabfrage nennt Auftrag, Zustand, Bereitschaft und die Zahl der Ressourcen. Der Reset baut die bekannten Ressourcen ab und erstellt die Umgebung aus dem gespeicherten Modell neu; die Ports ändern sich dabei. Der Abbau bestätigt die Entfernung in zwei Schritten.

![Terminal mit python -m agent create für demo-01 auf KubeVirt: bestätigte Ressourcen, Bereitschaftsprüfung, HTTP-Adresse und SSH-Port](bilder/terminal/terminal-kv-demo-create.png)

<small id="abb-26"><em>Abbildung 26: Erstellung der Lernumgebung demo-01 auf KubeVirt</em></small>

![Terminal mit python -m agent status: Übersicht mit demo-01 auf KubeVirt im Zustand Bereit](bilder/terminal/terminal-kv-demo-status.png)

<small id="abb-27"><em>Abbildung 27: Statusübersicht ohne Laufkennung mit der vorhandenen Lernumgebung</em></small>

![Terminal mit python -m agent status --name demo-01: Auftrag, Zustand Bereit, VM läuft, HTTP-Dienst bereit, sieben Ressourcen, Adresse und Ports](bilder/terminal/terminal-kv-demo-status-name.png)

<small id="abb-28"><em>Abbildung 28: Einzelabfrage der laufenden Lernumgebung demo-01</em></small>

![Terminal mit python -m agent reset --name demo-01: Abbau in zwei Schritten, Neuerstellung, Bereitschaftsprüfung und neue Ports](bilder/terminal/terminal-kv-demo-reset.png)

<small id="abb-29"><em>Abbildung 29: Reset der Lernumgebung demo-01 mit Abbau und Neuerstellung</em></small>

![Terminal mit python -m agent delete --name demo-01: Entfernung von neun und vier Ressourcen bestätigt, Lernumgebung vollständig entfernt](bilder/terminal/terminal-kv-demo-delete.png)

<small id="abb-30"><em>Abbildung 30: Abbau der Lernumgebung demo-01</em></small>


Die Laufkennung bezeichnet die Umgebung, die Operationskennung einen einzelnen Auftrag. Beide bestehen aus Kleinbuchstaben, Ziffern und durch einzelne Bindestriche getrennten Teilen mit höchstens 63 Zeichen. Ohne `--operation-id` erzeugt die CLI eine neue Kennung, für eine gezielte Wiederaufnahme wird die Kennung aus der Ausgabe erneut angegeben. Eine eigene Kennung wie `reset-demo-01` ist ebenfalls zulässig, ein weiterer beabsichtigter Reset erhält dann beispielsweise `reset-demo-02`.

Nach einem behandelten Fehler liest man zuerst den Status und setzt den unterbrochenen Reset dann mit derselben Kennung und einer passenden Zeitgrenze fort. Die Kennung steht in der Fehlermeldung des unterbrochenen Auftrags:

```bash
python -m agent status --name demo-01
python -m agent reset --name demo-01 \
  --operation-id <Operationskennung> --timeout-seconds 1200
```

Für bestehende Läufe müssen Konfiguration und Zustandsdatenbank beibehalten werden, und beim Verschieben einer Konfiguration ist zu beachten, dass relative Zustandspfade sich auf ihren Ordner beziehen. Die Datenbank enthält auch die Ressourcen früherer Fehlversuche und darf deshalb nicht durch einen neuen leeren Zustand ersetzt werden.

Wer den Abbau unabhängig vom Agenten kontrollieren will, sichert vor delete die UIDs und Speichermetadaten aus dem Inventar und prüft danach den laufbezogenen Bestand im Namespace, die bekannten PV-Namen clusterweit und die gesicherten lokalen Datenverzeichnisse. Andere Läufe und gemeinsame Basisressourcen dürfen weiterhin bestehen. Ein leerer Namespace allein ersetzt die PV- und Verzeichniskontrolle nicht.

Die direkte Abfrage mit `kubectl` zeigt den Bestand im Namespace während des Laufs und nach dem Abbau. Bei laufender Maschine stehen VM, VM-Instanz, DataVolume, PersistentVolumeClaim und NodePort-Service mit dem Namen des Laufs im Namespace. Nach delete ist der Namespace leer.

![Terminal mit kubectl get vm,vmi,dv,pvc,svc im Namespace diplomarbeit-agent: VM Running, VMI Running, DataVolume Succeeded, PVC Bound und NodePort-Service](bilder/terminal/terminal-kv-demo-kubectl-laufend.png)

<small id="abb-31"><em>Abbildung 31: Bestand im Namespace bei laufender Lernumgebung</em></small>

![Terminal mit kubectl get vm,vmi,dv,pvc,svc im Namespace diplomarbeit-agent: No resources found](bilder/terminal/terminal-kv-demo-kubectl-nachher.png)

<small id="abb-32"><em>Abbildung 32: Leerer Namespace nach dem Abbau</em></small>


#### Mehrere Lernumgebungen erstellen

Mit `--count` werden mehrere Läufe aus derselben Definition erstellt, und `--parallel` legt auf beiden Plattformen fest, wie viele Starts gleichzeitig laufen. Das folgende Beispiel erstellt `kv-parallel-1` und `kv-parallel-2`:

```bash
python -m agent create modell/beispiele/referenz.yaml --platform kubevirt \
  --name kv-parallel --count 2 --parallel 2
```

Mit derselben Anzahl gelten `status`, `reset` und `delete` für die ganze Gruppe, eine einzelne Maschine wird über ihren Namen mit Nummer angesprochen. Reset und Abbau einer Gruppe laufen nacheinander.

```bash
python -m agent status --name kv-parallel --count 2
python -m agent reset --name kv-parallel-2
python -m agent reset --name kv-parallel --count 2
python -m agent delete --name kv-parallel --count 2
```

Die Aufträge einer Gruppe erhalten eine gemeinsame Operationskennung mit der Nummer der Maschine als Endung. Bei einem Fehler wartet der Agent auf die bereits gestarteten Aufträge und startet keine weiteren. Nach Ctrl+C hält er die laufenden Aufträge an und sichert ihren Zustand, was einige Sekunden dauert, und nennt danach einmal die gemeinsame Kennung. Derselbe Befehl mit dieser Kennung setzt die Gruppe fort: Abgeschlossene Aufträge werden bestätigt, unterbrochene fortgesetzt und noch nicht begonnene ausgeführt.

```bash
python -m agent create modell/beispiele/referenz.yaml --platform kubevirt \
  --name kv-parallel --count 2 --parallel 2 --operation-id <Operationskennung>
```

### 4.9 AWS-Adapter und EC2-Betrieb

Für AWS läuft der Agent ebenfalls auf `dl380-01` und startet `adapter/aws.py` als MCP-Prozess. Der Adapter verwendet Boto3 1.43.123 mit dem lokalen AWS-Profil `diplomarbeit`: EC2 stellt die VM-Ressourcen bereit, STS prüft das erwartete Konto. Die Zugangsdaten des Learner Labs liegen im AWS-Profil ausserhalb des Repositorys.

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

Die unterstützten Anforderungen sind durch `t3.small` begrenzt. Mehr als zwei vCPU, mehr als 2048 MiB RAM, mehr als 100 GiB Datenträger oder mehr als 16 KiB Cloud-init-Daten weist der Adapter ab, bevor er eine Ressource erstellt. Die CLI prüft dieselben Grenzen bereits vor dem Speichern des Laufs, eine unpassende Definition hinterlässt deshalb weder einen Eintrag noch einen belegten VM-Platz. Die Grösse des Systemdatenträgers wird innerhalb dieses Bereichs aus dem Modell abgeleitet, und die gemeinsame SQLite-Datenbank reserviert pro Lauf einen VM-Platz nach der Obergrenze aus dem Abschnitt zum persistenten Zustand.

#### Erstellung und Ressourceninventar

Vor dem ersten Plattformaufruf sichert der Agent das Modell und den Auftrag. Der Adapter prüft dann die Subnetzzuordnung zur konfigurierten VPC, legt eine deterministisch benannte Security Group an und setzt in einem weiteren Schritt die beiden Eingangsregeln für HTTP und SSH in einem Aufruf. Danach startet er genau eine Instanz mit öffentlicher IPv4, Systemdatenträger und Netzwerkschnittstelle. Der Start verlangt IMDSv2 und verwendet die CPU-Credit-Einstellung `standard`.

Ein aus Lauf- und Operationskennung berechneter [`ClientToken`](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/Run_Instance_Idempotency.html) kennzeichnet den EC2-Start, damit ein wiederholter Aufruf keine zweite Instanz erzeugt. Vorhandene Ressourcen werden auf Modell, Auftrag und Startkonfiguration geprüft, und ein bereits sichtbarer passender Instanzbestand wird wiederverwendet. Diesen Wiederholungsfall prüfen die automatisierten Tests über die SDK-Schnittstelle, der Live-Nachweis in der [Funktionsprüfung des AWS-Agenten](#56-funktionsprufung-des-aws-agenten) umfasst einen regulären Start. Alle Ressourcen tragen fünf Tags:

| Kennzeichnung | Zuordnung |
| --- | --- |
| `ManagedBy` | Verwaltung durch `diplomarbeit-agent` |
| `RunId` | Lernumgebung |
| `OperationId` | Erstellungsauftrag |
| `ModelHash` | Unveränderter YAML-Snapshot |
| `LaunchConfig` | Hash aus VPC, Subnetz, HTTP-Quelladresse und AMI |

Die Tags werden beim Anlegen von Security Group, Instanz, EBS-Volume und Netzwerkschnittstelle gesetzt, und der Agent sichert die gemeldeten IDs in SQLite. Die Bestandsabfrage liest alle vier Ressourcentypen mit Seitennavigation und erfasst Datenträger, Netzwerkschnittstelle und Security Group unabhängig davon, ob die Instanz noch aktiv ist. Eine beendete Instanz zählt als entfernt.

#### Status und Abbau

Nach bestätigter Erstellung fragt der Agent den Instanzzustand und den HTTP-Testdienst ab. Erst eine laufende Instanz zusammen mit der erwarteten HTTP-Antwort führt zur gespeicherten Phase `ready`, und ein separater Statusaufruf fragt AWS und den Dienst jedes Mal neu ab. Der dokumentierte Durchstich verwendete nur die HTTP-Freigabe. Seither enthält die Security Group zusätzlich eine SSH-Regel für dieselbe Agentenadresse, der Status nennt bei laufender Instanz die öffentliche Adresse mit Port 22, und die Anmeldung erfolgt wie auf KubeVirt vom Agentenhost aus mit dem Schlüssel der Definition.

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

Die folgenden Befehle laufen im Repository mit aktivierter virtueller Python-Umgebung und lokal befüllter Konfigurationsdatei:

```bash
AWS_CFG="$HOME/.config/diplomarbeit/aws.yaml"
python -m agent --config "$AWS_CFG" create modell/beispiele/referenz.yaml \
  --platform aws --run-id aws-s2-01 --operation-id create-aws-s2-01
python -m agent --config "$AWS_CFG" status --run-id aws-s2-01
python -m agent --config "$AWS_CFG" delete \
  --run-id aws-s2-01 --operation-id delete-aws-s2-01
python -m agent --config "$AWS_CFG" status --run-id aws-s2-01
```

Die Befehle zeigen die im Durchstich verwendeten Kennungen, die Datenbank enthält den zugehörigen abgeschlossenen Lauf. Ein neuer Durchlauf erhält eine eigene Laufkennung.

Die Ausgabe der Erstellung zeigt die bestätigten Ressourcen in der Reihenfolge ihres Entstehens und am Ende die Bereitschaft von VM und HTTP-Dienst. Der abgebildete Aufruf verwendet die kürzere Form ohne `--config`, bei der `--platform aws` die Standardkonfiguration wählt.

![Terminal mit der Erstellung der Lernumgebung aws-s2-01 bis zur Meldung, dass VM und HTTP-Dienst bereit sind](bilder/terminal/terminal-aws-create.png)

<small id="abb-33"><em>Abbildung 33: Erstellung der Lernumgebung aws-s2-01 auf AWS</em></small>

### 4.10 Lesender Statuszugriff

Neben der Verbindung zwischen Agent und Adaptern gibt es eine zweite MCP-Schnittstelle nach aussen. Der MCP-Statusserver `agent.mcp_server` bietet genau ein Werkzeug an: `lernumgebung_status` erhält die Laufkennung und liefert die gespeicherte Phase, den aktuellen VM-Zustand und die HTTP-Bereitschaft zurück. Der Server öffnet die SQLite-Datei im Lesemodus und nutzt für die Live-Abfrage `inspect_status`. Erstellung, Reset und Löschung bleiben der CLI vorbehalten.

Die beiden MCP-Verbindungen haben unterschiedliche Endpunkte: Ein externer Client wie Claude Code ruft den Statusserver auf, für die Plattformabfrage spricht der Agent den KubeVirt- oder AWS-Adapter separat über MCP stdio an. In den automatisierten Tests ruft ein MCP-Client das Statuswerkzeug über stdio auf, ein Test vergleicht dabei die SQLite-Datei vor und nach der Abfrage, ein weiterer prüft die Antwort auf eine unbekannte Laufkennung.

Ich habe den lesenden Zugriff mit Claude Code am KubeVirt-Lauf `s2-kv-01` geprüft. Der aufgeklappte Werkzeugaufruf zeigt die Laufkennung und die Antwort des MCP-Servers. Die VM meldete `Running`, der HTTP-Dienst war bereit (`httpReady: true`).

![Claude Code ruft den MCP-Status für s2-kv-01 auf. Die Antwort zeigt Running und httpReady: true.](bilder/claude-code-mcp-status.png)

<small id="abb-34"><em>Abbildung 34: Lesende MCP-Statusabfrage mit Claude Code</em></small>

Der Statusserver liest die gespeicherten Läufe mit der Funktion `read_runs` aus `agent/zustand.py`. Sie öffnet die SQLite-Datei nur lesend und legt keine Datenbank an.

## 5 Tests und Messungen

Dieses Kapitel belegt, dass das System funktioniert und wie es sich gegenüber LernMAAS verhält. Es beginnt mit dem Messplan und der Protokollvorlage, hält die einzelnen Messläufe fest, prüft den Agenten auf beiden Plattformen und endet mit den formalen Serien und der Bewertung der MCP-Anbindung. Die folgende Tabelle gibt den Überblick über alle Prüfungen:

| Prüfung | Stand und Aussage |
| --- | --- |
| Modell, Agent, Adapter und Hilfswerkzeuge | Automatisierte Codeprüfung ohne bereitgestellte VM; Verfahren und Umfang in der [Funktionsprüfung des lokalen Agenten](#55-funktionsprufung-des-lokalen-agenten) |
| KubeVirt-Referenzlauf | Manuelle Erstellung, HTTP, SSH und Ressourcenabschluss erfolgreich |
| Lokaler Agentenlebenszyklus | create, status, reset und delete sowie Wiederholung und behandelte Fehlerfälle geprüft; Grenzen in der [Funktionsprüfung des lokalen Agenten](#55-funktionsprufung-des-lokalen-agenten) |
| LernMAAS-Basisserie | Drei aufeinanderfolgende Läufe vom 06.12.2026 abgeschlossen; Erfassung der Bedienung bei den Ergebnissen ausgewiesen |
| AWS-Smoke-Test | Manuelle Erstellung, HTTP, SSH und Abbau erfolgreich; manueller Referenzversuch vor der Adapterumsetzung |
| AWS-Agentenlauf | create, status, HTTP-Bereitschaft und delete erfolgreich, direkte AWS-Nachkontrolle ohne Treffer in us-east-1, siehe [Funktionsprüfung des AWS-Agenten](#56-funktionsprufung-des-aws-agenten) |
| AWS-Reset und Wiederaufnahme | Neuerstellung aus demselben Modell, Fortsetzung nach Ctrl+C, Wiederholung derselben Operationskennung und direkter Abbaunachweis anhand der IDs |
| Formale PoC-Serien | Je drei aufeinanderfolgende gültige Läufe auf KubeVirt und AWS mit create, reset und delete; Ergebnisse und Grenzen in den [formalen PoC-Serien](#57-formale-poc-serien) |
| Bewertung der MCP-Anbindung | Lesende Abfrage je zehnmal direkt und über MCP gemessen; nach fünf Kriterien 2,4 Punkte für den direkten Aufruf und 2,2 Punkte für MCP, Einordnung in der [Bewertung der MCP-Anbindung](#58-bewertung-der-mcp-anbindung) |

### 5.1 Messplan

Für die formalen Läufe gelten die Messgrenzen aus dem [Messkonzept](#34-messkonzept). Damit die Läufe vergleichbar bleiben, wird auf beiden Zielplattformen dieselbe Reihenfolge verwendet:

| Phase | Durchführung |
| --- | --- |
| Vorbereitung | Laufkennung vergeben, Codeversion, Definition und Abbild festhalten. Zugang vorbereiten und freien Ausgangsbestand prüfen. |
| create | Zeitnahme vor der ersten Bedienhandlung starten. Erstellung auslösen und den ermittelten HTTP-Endpunkt bis zum erwarteten Inhalt beobachten. |
| status und SSH | Laufenden VM-Zustand, zugeteilte Kapazitäten, Anmeldung und aktiven Testdienst prüfen. |
| reset | Inventar sichern, vollständig abbauen und aus derselben gespeicherten Definition neu erstellen. Neue IDs und zweite Dienstbereitschaft erfassen. |
| delete | Endgültigen Abbau auslösen und Ressourcenabschluss anhand des Inventars prüfen. |
| Auswertung | Verstrichene Zeiten, aktive Arbeit, Bedienhandlungen und Abweichungen je Phase zusammenführen. |

Die Protokolle verwenden UTC. Pollingintervall, Anfrage-Timeout und Gesamtgrenzen werden vor einer Serie festgelegt. `scripts/probe-http.py` prüft standardmässig im Abstand von zwei Sekunden mit zwei Sekunden Anfrage-Timeout. Die eigene Laufzeit des Beobachters ist von der gesamten Aufbaudauer ab Startmarker zu unterscheiden.

Bei einem Fehler bleiben das Protokoll und das Ressourceninventar erhalten. Die Bereinigung wird gezielt abgeschlossen. Für eine erfolgreiche formale Serie gelten danach wieder drei aufeinanderfolgende Läufe ohne manuelle Korrektur.

#### Durchführung der LernMAAS-Basisserie

Die Basisserie habe ich auf `cloud-au-30` mit dem Hilfswerkzeug [`maas-lauf.sh`](messungen/laeufe/lernmaas-basis-20260930/maas-lauf.sh) ausgeführt. Ein Aufruf entspricht einem vollständigen Lauf. Das Werkzeug startet den Beobachter `maas-beobachten.py`, der Eingaben und Ausgangszustand prüft und MAAS sowie den HTTP-Dienst beobachtet, und führt danach das gesicherte `createvms` aus.

Sobald die Maschine den Zustand `Ready` erreicht hatte, habe ich in der MAAS-Oberfläche das Deployment ausgelöst und dabei Betriebssystem und Cloud-init gesetzt. Den Text der Erstkonfiguration hatte ich vor dem Start in der Zwischenablage.

Sobald der Deployment-Endpunkt vorlag, begann das HTTP-Polling. Nach der ersten erfolgreichen HTTP-Antwort prüfte das Werkzeug die Anmeldung per SSH. Nach meiner Bestätigung löschte es die Maschine und den Testpool des Laufs und prüfte, dass beide in Maschinenbestand und Poolliste fehlen. Die Aufbaugrenze lag bei 1800 Sekunden, das HTTP-Polling bei höchstens 900 Sekunden innerhalb dieser Gesamtzeit. Vor der Serie lief ein Probelauf, der nicht zur Serie zählt.

#### Durchführung der formalen PoC-Serien

Die formalen Läufe auf KubeVirt und AWS habe ich auf `dl380-01` mit dem Hilfswerkzeug `scripts/agent-messlauf.py` ausgeführt. Ein Aufruf entspricht einem vollständigen Lauf in der Reihenfolge des Messplans. Das Werkzeug zeigt die Befehle für create, reset und delete an, misst die Zeiten und führt pro Lauf 49 einzelne Prüfungen aus, von den Exitcodes des Agenten über die Anmeldung in der Maschine bis zum Bestand nach dem Abbau. Schlägt eine Prüfung fehl, hält es den Lauf an und wertet ihn als ungültig.

Es galten die Zeitgrenzen des Agenten von 900 s für create, 1200 s für reset und 300 s für delete. Auf AWS habe ich die Grenze für delete vorab auf 600 s gesetzt, weil der Abbau dort in der [Funktionsprüfung](#56-funktionsprufung-des-aws-agenten) rund 200 s pro Maschine dauerte. Die Befehle habe ich aus der Zwischenablage eingefügt; der Regeltext in den Belegen spricht von Eintippen. Vor jeder Serie lief ein Probelauf, der nicht zur Serie zählt.

### 5.2 Messprotokollvorlage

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

### 5.3 Messläufe

Nicht jeder Versuch hat denselben Zweck. Der KubeVirt-Referenzlauf und der AWS-Smoke-Test belegen die technische Machbarkeit, der LernMAAS-Vorversuch bereitete die Messung vor, und die LernMAAS-Basisserie liefert die Vergleichsbasis. Die Ergebnisse werden entsprechend diesem Zweck verwendet und nicht gegeneinander verrechnet.

#### KubeVirt-Referenzlauf

Der Lauf `kv-ref-20260922-01` auf `dl380-01` bestätigte die manuelle Erstellung und Entfernung der Referenzumgebung. VM, HTTP-Dienst und SSH funktionierten. US38 ist abgeschlossen.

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

Die Nachkontrolle bezog sich auf den vorher gesicherten PV `pvc-af106e61-e080-46c8-8b38-4ba46f59b092` und seinen HostPath. Der bestehende PV `rwm-volume` blieb erhalten. Der Speicherabschluss wurde rund 163 Sekunden nach Abbaustart festgestellt. Als Endkriterium hätte die Namespace-Löschung also nicht genügt.

Das HTTP-Polling begann erst nach dem Erstellungsaufruf und lief selbst rund 234 Sekunden. Als beobachtete Aufbaudauer gelten deshalb die rund 303 Sekunden ab Startmarker, weil erst dieser Wert den ganzen Ablauf abdeckt. Bedienzeit, Handlungszahl, Zugriff vom Laptop und Reset wurden in diesem Referenzlauf nicht gemessen.

Belege: [HTTP](messungen/laeufe/kv-ref-20260922-01/http-create.jsonl), [SSH](messungen/laeufe/kv-ref-20260922-01/ssh-pruefung.txt), [Ressourceninventar](messungen/laeufe/kv-ref-20260922-01/inventar-vor-abbau.json), [PV-Zuordnung](messungen/laeufe/kv-ref-20260922-01/pv-vor-abbau.json), [Abbau](messungen/laeufe/kv-ref-20260922-01/abbau.txt) und [Storage-Nachkontrolle](messungen/laeufe/kv-ref-20260922-01/storage-nachkontrolle.txt).

#### LernMAAS-Vorversuch

Mit `lernmaas-20260930-01` habe ich die gemeinsame Referenz auf LernMAAS erprobt. Der Lauf verwendete Controller `cloud-au-30`, KVM-Host `cloud-au-32` und MAAS-Pod 7. Die Maschine `daref-01-da20260930a` hatte die System-ID `rf376m`, der Pool die ID 16. Sie erhielt 2 vCPU, 2048 MiB RAM und 13 GB Datenträger unter Ubuntu 24.04 amd64 mit Kernel `ga-24.04` und MAAS-Abbildsatz `20260223`.

Die im Gast bestätigten 13 000 000 000 Bytes erfüllen die Anforderung von mindestens 12 GiB. Die Definition wurde mit dem gesicherten Erstellungsskript ausgeführt; der LernMAAS-Repository-Stand war `1f105a74cd0684286379fe4dc539d58331bc62e8`.

Der Ablauf umfasste Maschinenanlage, die Zustände `Ready`, `Deploying` und `Deployed`, die externe HTTP-Prüfung sowie die anschliessende Entfernung von Maschine und Pool. Die vollständigen Ereigniszeitstempel stehen in den verlinkten Protokollen.

Bis zur beobachteten HTTP-Bereitschaft vergingen rund 652 Sekunden, also knapp elf Minuten. Die rund 78 Sekunden bis zur bestätigten Poolentfernung enthalten einen längeren Abstand vor dem Pool-Löschaufruf und sind deshalb keine reine technische Löschzeit.

Der Versuch zeigte zwei Probleme für die geplante Serie. Im Deployment-Dialog wurde eine verkürzte Cloud-init-Vorlage verwendet; die ausgelesene systemd-Unit lief dadurch als root. Ausserdem gelang SSH vom Controller mit einem vorhandenen Schlüssel, während der Laptop-Schlüssel abgewiesen wurde. Für die Basisserie wurden deshalb die vollständige Cloud-init-Datei und der passende öffentliche Schlüssel festgeschrieben. Die [nachträglich rekonstruierte Eingabe](messungen/laeufe/lernmaas-basis-20260930/lauf-01/cloud-init-verwendet-rekonstruiert.yaml) bleibt ausdrücklich als Rekonstruktion bezeichnet.

Nach dem Abbau waren Maschine und Pool entfernt, die Hostzuteilung wieder auf dem Ausgangsstand und die zuvor vorhandenen 30 Maschinen weiterhin erfasst. Der Lauf bleibt wegen der abweichenden Eingabe und unvollständigen Bedienzeiterfassung ein Vorversuch.

Belege: [Referenzprofil](messungen/laeufe/lernmaas-basis-20260930/config-referenz.yaml), [Erstellungsskript](messungen/laeufe/lernmaas-basis-20260930/createvms-original.sh), [Abbildstand](messungen/laeufe/lernmaas-basis-20260930/ubuntu-noble-ga24.04.json), [HTTP](messungen/laeufe/lernmaas-basis-20260930/lauf-01/http-create.jsonl), [SSH](messungen/laeufe/lernmaas-basis-20260930/lauf-01/ssh-pruefung-02.txt), [ausgelesener Dienst](messungen/laeufe/lernmaas-basis-20260930/lauf-01/testdienst-tatsaechlich.txt), [Maschinen nach Abbau](messungen/laeufe/lernmaas-basis-20260930/lauf-01/maschinen-abschluss.json) und [Pools nach Abbau](messungen/laeufe/lernmaas-basis-20260930/lauf-01/pools-abschluss.json). Die [Aufbereitung](messungen/laeufe/lernmaas-basis-20260930/aufbereitung.json) dokumentiert das Entfernen privater Zoneninhalte aus den öffentlichen Inventaren.

#### LernMAAS-Basisserie

Die drei Basisläufe auf `cloud-au-30` verwendeten dieselbe reduzierte Referenzdefinition und umfassten jeweils Erstellung, manuelles Deployment, HTTP, SSH und anschliessenden Abbau. Alle drei Läufe waren erfolgreich.

Die erste Serie vom 07.10.2026 ergab 568, 693 und 919 Sekunden bis zur HTTP-Bereitschaft. Die Streuung lag fast vollständig im Abschnitt von `Ready` bis `Deploying`, also in meiner Wartezeit bis zum manuellen Deployment, der zwischen 64 und 419 Sekunden dauerte, und die Bedienung war nur im ersten Lauf erfasst. Die manuellen Schritte waren in dieser Serie nicht in jedem Lauf gleich. Am 06.12.2026 habe ich die Serie deshalb mit einheitlichem Ablauf wiederholt, bei dem das Deployment unmittelbar nach dem Zustand `Ready` ausgelöst und in jedem Lauf vollständig nachgewiesen ist. Ausgewertet wird diese Wiederholungsserie. Die Belege der ersten Serie bleiben im Repository, ihre Dateien sind in der [Prüfsummenliste](messungen/laeufe/lernmaas-basis-20260930/SHA256SUMS-b01-b03) aufgeführt.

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

| Lauf | VM-Name | Maschinen-ID | Pool-ID | Deployment-IP |
| --- | --- | --- | ---: | --- |
| b05 | `daref-01-da20260930b05` | `xecnft` | 21 | `10.0.45.59` |
| b06 | `daref-01-da20260930b06` | `pbed3a` | 22 | `10.0.45.55` |
| b07 | `daref-01-da20260930b07` | `pgkw88` | 23 | `10.0.45.60` |

Die Laufkennungen tragen weiterhin das Datum der Vorbereitung.

**Zeitmessung und Ergebnisse**

Die Aufbaudauer reicht vom Startmarker vor `createvms` bis zum ersten Ereignis `ready_observed` im HTTP-Protokoll. Die Abbaudauer reicht vom Abbaustartmarker bis zur bestätigten Prüfung von Maschinenbestand und Pool.

| Lauf | Aufbau bis HTTP in s | davon `Ready` bis `Deploying` in s | Abbau mit Nachkontrolle in s | Ergebnis |
| --- | ---: | ---: | ---: | --- |
| b05 | 523,764 | 12,892 | 17,058 | HTTP und SSH erfolgreich, Maschine und Pool entfernt |
| b06 | 532,055 | 16,594 | 17,660 | HTTP und SSH erfolgreich, Maschine und Pool entfernt |
| b07 | 540,505 | 22,610 | 17,419 | HTTP und SSH erfolgreich, Maschine und Pool entfernt |

Der Abschnitt von `Ready` bis `Deploying` enthält das Deployment in der Oberfläche und die Zeit bis zu meiner Reaktion auf den Zustandswechsel. Der Beobachter fragte MAAS im Abstand von rund drei Sekunden ab. Die Nachkommastellen in den Tabellen stammen aus der Berechnung mit den gespeicherten Zeitstempeln und bedeuten keine entsprechend hohe Messgenauigkeit.

**Bedienung**

Pro Lauf fielen in der Konsole zwei Bestätigungen an, eine für den Start mit `createvms` und eine für den Abbau. Dazu kam das Deployment in der Oberfläche. Eine Stoppuhr habe ich nicht verwendet. Als Mass für die Arbeit in der Oberfläche dient der Abschnitt von `Ready` bis `Deploying`, der zwischen rund 13 und 23 Sekunden lag. Die einzelnen Handlungen in der Oberfläche habe ich nicht gezählt.

**Ressourcenabschluss und Belege**

Nach jedem Lauf fehlten die gesicherte Maschinen-ID, der VM-Name und der Testpool in MAAS. Alle zuvor erfassten Maschinen blieben vorhanden. Die gesamte gemeldete Hostzuteilung von Pod 7 entsprach jeweils wieder dem Ausgangsstand: acht Kerne, 8192 MiB RAM und 48 000 000 000 Bytes Speicher. Eine direkte Kontrolle der libvirt-Domänen und Datenträgerdateien auf dem KVM-Host erfolgte nicht; der Abschluss ist durch MAAS-Inventare und Hostzuteilung belegt.

Die [zusammengefasste Auswertung](messungen/laeufe/lernmaas-basis-20260930/auswertung-b05-b07-20261206.json) enthält die Zeitstempel und Teilzeiten. Im Repository liegen pro Lauf die Zeitmarken, das Statusprotokoll, das HTTP-Protokoll, die SSH-Prüfung und die Inventare zum Abbau. Die vollständigen Laufordner bewahre ich ausserhalb des Repositorys auf, die [Prüfsummen](messungen/laeufe/lernmaas-basis-20260930/SHA256SUMS-b05-b07) aller ihrer Dateien liegen bei.

| Lauf | Aufbau | HTTP und SSH | Abbau |
| --- | --- | --- | --- |
| b05 | [Start](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/start-utc.txt), [Status](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/statusbeobachtung.jsonl) | [HTTP](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/http-create.jsonl), [SSH](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/ssh-pruefung.txt) | [Beginn](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/abbau-start-utc.txt), [Kontrolle](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/abbau-kontrolle-utc.txt), [Inventar](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/inventar-vor-abbau.json), [Maschinen](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/maschinen-nachher.json), [Pools](messungen/laeufe/lernmaas-basis-20260930/maas-b05-20260930/pools-nachher.json) |
| b06 | [Start](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/start-utc.txt), [Status](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/statusbeobachtung.jsonl) | [HTTP](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/http-create.jsonl), [SSH](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/ssh-pruefung.txt) | [Beginn](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/abbau-start-utc.txt), [Kontrolle](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/abbau-kontrolle-utc.txt), [Inventar](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/inventar-vor-abbau.json), [Maschinen](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/maschinen-nachher.json), [Pools](messungen/laeufe/lernmaas-basis-20260930/maas-b06-20260930/pools-nachher.json) |
| b07 | [Start](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/start-utc.txt), [Status](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/statusbeobachtung.jsonl) | [HTTP](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/http-create.jsonl), [SSH](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/ssh-pruefung.txt) | [Beginn](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/abbau-start-utc.txt), [Kontrolle](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/abbau-kontrolle-utc.txt), [Inventar](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/inventar-vor-abbau.json), [Maschinen](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/maschinen-nachher.json), [Pools](messungen/laeufe/lernmaas-basis-20260930/maas-b07-20260930/pools-nachher.json) |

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

Beim SSH-Zugriff änderte sich nach einem Wechsel des Lab-Terminals dessen öffentliche Quelladresse. Die Security Group erlaubte noch die vorherige Adresse, weshalb die Verbindung scheiterte und die Hostschlüssel-Abfrage leer blieb. Ich ermittelte die neue Quelladresse, passte die Regel an und entfernte die alte Freigabe. Danach war SSH erfolgreich. Die eingehenden Ports 22 und 8080 blieben auf die jeweilige einzelne Quelladresse beschränkt. Für weitere Versuche muss der vorbereitete Zugang deshalb auch nach einem Terminalwechsel stimmen.

**Ressourcenabschluss**

| Ressource | Gespeicherte ID | Nachkontrolle |
| --- | --- | --- |
| EC2-Instanz | `i-0a0774aadaba3d3f8` | Zustand `terminated` |
| EBS-Datenträger | `vol-081d7155d44444f52` | ID-Abfrage ohne Treffer |
| Netzwerkinterface | `eni-0e285a28037829c01` | ID-Abfrage ohne Treffer |
| Eigene Security Group | `sg-0bb906f137fcbca0c` | ID-Abfrage ohne Treffer |

VPC, Subnetz, Internet-Gateway und Schlüsselpaar gehörten zur vorhandenen Lab-Basis und blieben bestehen. Für den Nachweistransfer wurde anschliessend ein privater S3-Bucket verwendet. Nach dem Download wurde der Bucket gelöscht. Diese spätere Bestätigung ergänzt die im Laufarchiv enthaltenen API-Abfragen des VM-Abbaus.

**Einordnung und Nachweise**

Das [HTTP-Protokoll](messungen/laeufe/aws-smoke-20261013/http-create.jsonl), die [SSH-Prüfung](messungen/laeufe/aws-smoke-20261013/ssh-pruefung.txt), das [Instanzinventar](messungen/laeufe/aws-smoke-20261013/instanz-vor-abbau.json), die [Datenträgerprüfung](messungen/laeufe/aws-smoke-20261013/datentraeger-pruefung.json) und das [Abbauergebnis](messungen/laeufe/aws-smoke-20261013/abbau-ergebnis.json) belegen den Ablauf.

HTTP wurde alle fünf Sekunden geprüft, und der Startmarker hat Sekundenauflösung. Bedienzeit und Handlungszahl wurden nicht erfasst. Der Test enthält direkte CLI-Bedienung und einen korrigierenden Eingriff bei SSH, und Reset wurde nicht geprüft. Er bestätigt die Machbarkeit in der Cloud, zählt aber nicht zur formalen PoC-Serie. Die [damalige Budgetaufnahme](messungen/laeufe/aws-smoke-20261013/budget-nach-test.txt) wird durch den späteren Kostenstand bei der [Auswahl der Public-Cloud-Plattform](#36-auswahl-der-public-cloud-plattform) ergänzt.

### 5.4 Ergebnisse der Ausgangsmessung

Die drei LernMAAS-Basisläufe bilden die Ausgangsmessung, an der sich der Agent später messen lassen muss. Sie liefern folgende verstrichene Zeiten:

| Phase | Minimum in s | Median in s | Maximum in s |
| --- | ---: | ---: | ---: |
| Aufbau bis HTTP-Bereitschaft | 523,764 | 532,055 | 540,505 |
| Endgültiger Abbau mit MAAS-Nachkontrolle | 17,058 | 17,419 | 17,660 |

Der Aufbau dauerte damit rund neun Minuten je Maschine. Der Abschnitt zwischen `Ready` und `Deploying`, in dem das Deployment manuell ausgelöst wird, dauerte rund 13 bis 23 Sekunden. Ohne diesen Bedienabschnitt liegt der Median des Aufbaus bei rund 515 Sekunden; dieser Wert dient überall dort als Vergleichsbasis, wo der Agent ohne Bedienanteil gegenübergestellt wird, also in der Gegenüberstellung der Mediane und in der wirtschaftlichen Betrachtung. Die Werte beschreiben den beobachteten Gesamtprozess mit seinen manuellen Schritten und lassen sich nicht als reiner Leistungsvergleich der Infrastruktur lesen.

Der manuelle KubeVirt-Lauf und der AWS-Smoke-Test bestätigen, dass die Referenz auf beiden Zielplattformen funktioniert. Ihre einzelnen Zeiten werden wegen der unterschiedlichen Abläufe nicht mit den Basisläufen zu einer gemeinsamen Leistungsrangfolge verrechnet.

### 5.5 Funktionsprüfung des lokalen Agenten

Die Funktionsprüfung verbindet automatisierte Tests mit Aufrufen auf der lokalen KubeVirt-Plattform. Die automatisierten Tests prüfen Modell und Konfiguration, SQLite-Transaktionen, MCP-Transport, Manifestbildung, Bereitschaft und Abbau. Testbestände und Fake-Provider ersetzen dabei gezielt die Kubernetes-API; sie stellen keine laufende VM bereit. HTTP-Prüfungen verwenden zusätzlich einen lokalen Testserver.

| Testbereich | Abgedecktes Verhalten |
| --- | --- |
| Modell und Konfiguration | Pflichtfelder, Datentypen, unbekannte Felder, YAML-Mehrdeutigkeiten, öffentliche Schlüssel, Pfadauflösung und verständliche Fehler |
| CLI und Ausgabe | Hilfe mit Beispielbefehlen, Argumente, Exitcodes, UTF-8, Aufruf aus einem anderen Arbeitsverzeichnis, lesende und nach Namen geordnete Statusübersicht ohne Laufkennung, Gruppenbefehle mit gemeinsamer Operationskennung, Hinweis beim Grundnamen einer Gruppe, lesbare Zustandsanzeige mit getrennter Zählung von VMs und zugehörigen Ressourcen sowie explizite vollständige JSON-Ausgabe |
| SQLite | Unveränderter Snapshot, Migrationen, konkurrierende Starts, zulässige Übergänge, Kapazitätsreservierung und Inventarerhalt |
| MCP und Prozessschutz | Tatsächlicher stdio-Transport mit Test-Provider, strukturierte Antworten, Fehler, Handshake-Timeout, harter Agentenabbruch, verbliebener Adapter, veraltete Sitzung und erforderliche Sitzungsbestätigung |
| Erstellung und Bereitschaft | Einzelne Erstellungsschritte, Inventarsicherung, Wiederholung ohne Dubletten und HTTP-Prüfung auf Status, Inhalt, Weiterleitung, Grösse und Zeit |
| Reset und Abbau | Bestätigter Abbau vor Neuerstellung, gleiche und neue Operationskennungen, verlorene Antworten, historische UIDs und Prüfung des Speicherabschlusses |
| Hilfswerkzeuge | HTTP-Beobachter und Messwerkzeug der formalen Serien |

Die vollständige automatisierte Prüfung läuft mit [unittest](https://docs.python.org/3/library/unittest.html) unter Python 3.12 ohne Clusterzugriff. Sie ist auch auf dem lokalen Zielsystem erfolgreich ausgeführt worden. Die [Tests im Repository](https://github.com/Cancani/diplomarbeit/tree/main/tests) und der [Dokumentationsworkflow](https://github.com/Cancani/diplomarbeit/actions/workflows/docs.yaml) machen die Codeprüfung wiederholbar. Einen Infrastrukturaufbau belegt ein erfolgreicher Testlauf nicht.

Für die lokale Prüfung aus dem Repository-Verzeichnis:

```bash
python -m pip install -r requirements.txt -r requirements-docs.txt
python -m unittest discover -s tests -q
python scripts/check-repository.py
python -m mkdocs build --strict
```

Am 11.12.2026 habe ich doppelte und nicht mehr benötigte Tests und Skripte aufgeräumt; seither umfasst das Repository 168 Tests in acht Dateien und vier Skripte, die Abdeckung der Tabelle oben bleibt bestehen. Der Testlauf auf dem Zielsystem meldet alle Tests als bestanden.

![Terminal mit dem Ergebnis von python -m unittest discover, alle Tests bestanden](bilder/terminal/terminal-unittest.png)

<small id="abb-35"><em>Abbildung 35: Automatisierte Tests auf dem Zielsystem mit 168 Tests</em></small>

Auf `dl380-01` habe ich eine Lernumgebung aus der Referenz-YAML erstellt, zurückgesetzt und wieder entfernt. Der Testdienst war nach der Erstellung und nach dem Reset erreichbar. Beim Reset entstand eine neue VM aus derselben Definition. Nach dem Abbau fand ich keine Ressourcen des Laufs mehr. Die Nachkontrolle bestätigte auch, dass die vier protokollierten Speichervolumes und ihre Verzeichnisse entfernt waren. Die Details stehen im [Laufauszug](messungen/laeufe/kv-normal-20261113-091803/normalablauf.txt).

Der Auszug aus den JSON-Ereignissen dieses Laufs zeigt die drei Befehle mit ihren Zeitstempeln und das Ergebnis der Nachkontrolle.

![Terminal mit den Ereignissen create_started, ready, reset_completed und deleted sowie der Nachkontrolle](bilder/terminal/terminal-kv-normalablauf.png)

<small id="abb-36"><em>Abbildung 36: Ereignisse des KubeVirt-Normalablaufs mit Erstellung, Reset und Abbau</em></small>

Auf KubeVirt lassen sich mehrere Lernumgebungen gleichzeitig erstellen. Ich habe zwei VMs parallel erstellt, die Testdienste geprüft und den Abbau beider VMs per Statusabfrage bestätigt. In einem weiteren Versuch habe ich 20 Lernumgebungen mit vier gleichzeitigen Starts erstellt, den Status aller 20 geprüft und sie über den Agenten wieder vollständig abgebaut. Abbau und Reset mehrerer Lernumgebungen laufen nacheinander.

Den Abbruch einer Gruppe habe ich mit drei Lernumgebungen und zwei gleichzeitigen Starts geprüft. Nach Ctrl+C standen die beiden begonnenen Lernumgebungen im Zustand `error`, die dritte war noch nicht begonnen. Derselbe Befehl mit der gemeinsamen Operationskennung stellte alle drei bereit. Jede hatte genau eine VM und eine eigene Adresse. Anschliessend habe ich die Gruppe mit `reset --count` zurückgesetzt und mit `delete --count` abgebaut. Der Plattformstatus zeigte danach keine VM mehr.

Weitere Funktionsprüfungen auf KubeVirt:

| Ablauf | Beobachtetes Ergebnis |
| --- | --- |
| Plattformstatus über MCP | Knoten bereit, KubeVirt verfügbar, VM-/VMI-Bestand lesbar |
| Wiederholtes create | Status der bestehenden Umgebung; die direkte Kubernetes-Abfrage zeigt eine VM mit unveränderter UID |
| Wiederholtes delete | `alreadyAbsent: true`, ohne weitere Ressourcenänderung |
| Wiederholung derselben abgeschlossenen Reset-Kennung | Nur eine Statusmeldung; die direkte Kubernetes-Abfrage bestätigt dieselbe VM-UID |
| Ctrl+C während create | Der Abbruch hinterlässt `error` mit bekanntem Inventar. Derselbe Befehl mit derselben Operationskennung stellt die Umgebung fertig; der Status zeigt genau eine VM |
| Neue Reset-Kennung und Ctrl+C während des Abbaus | Neuer Auftrag beginnt. Der Abbruch hinterlässt `error` mit `interrupted` und bekanntem Inventar. Derselbe Auftrag setzt bei `deleting` fort und schliesst erfolgreich ab |
| Timeout bei der Abfrage vor dem Abbau | Die absichtlich kurze Zeitgrenze führt zu `timeout` und erhaltenem Inventar. Mit derselben Kennung und normaler Zeitgrenze gelingt der vollständige Reset |
| Harter Agentenabbruch während des Abbaus | Der Agent wird nach `waiting_for_deletion` mit SIGKILL beendet. Der nächste Start derselben Reset-Kennung meldet `operation_recovered`, bestätigt den Abbau und erreicht erneut HTTP-Bereitschaft |
| Wiederholung des wiederaufgenommenen Resets | Nur `status`; die direkte Kubernetes-Abfrage zeigt genau eine VM mit derselben UID |
| Zweiter Reset während eines laufenden Resets | Derselbe Auftrag wird aus einem zweiten SSH-Terminal gestartet und mit Sperrmeldung und Exitcode 1 abgewiesen. Der erste Reset erreicht weiterhin `ready` und `reset_completed` |
| MCP-Timeout nach bestätigtem VM-Löschaufruf | Ein Testadapter verzögert die Antwort nach dem tatsächlich angenommenen Löschaufruf um 45 Sekunden bei 30 Sekunden MCP-Zeitgrenze. `timeout`, `error` und bekannte Ressourcen bleiben gespeichert. Mit der normalen Konfiguration bestätigt derselbe Auftrag den Restabbau und erstellt aus demselben Modell neu bis zur HTTP-Bereitschaft |

Die Statusausgabe nach dem Abfrage-Timeout zeigte zugleich einen fehlgeschlagenen Auftrag und eine weiterhin bereite bestehende VM. Nach dem verzögerten Löschaufruf blieb die gespeicherte Phase dagegen `error`, während die VM bereits fehlte und noch Service sowie EndpointSlice beobachtet wurden. Der Abbau prüfte anschliessend auch das übrige gespeicherte Inventar auf Abwesenheit. Damit ist die getrennte Darstellung von Auftragsphase, aktuellem Bestand und Dienstbereitschaft im lokalen Ablauf geprüft.

Die [Nachweisauszüge zur Fehlerbehandlung](nachweise/agent-fehlerbehandlung.txt) enthalten die entscheidenden Ereignisse der Prozessabbruch-, Parallel- und Timeout-Prüfung. Zugangsangaben, konkrete Ressourcenkennungen und lokale Speicherpfade sind ausgelassen. Das Verfahren für die gezielte Antwortverzögerung ist dort ebenfalls festgehalten.

Drei dieser Auszüge sind nachfolgend abgebildet: die Wiederaufnahme nach dem harten Abbruch, die Abweisung eines zweiten Schreibbefehls und die Fortsetzung nach dem MCP-Timeout.

![Terminal mit drei Auszügen: operation_recovered nach SIGKILL, Sperrmeldung mit Exitcode 1 und Fortsetzung nach timeout](bilder/terminal/terminal-kv-wiederaufnahme.png)

<small id="abb-37"><em>Abbildung 37: Wiederaufnahme nach hartem Abbruch, Sperrmeldung und Fortsetzung nach Timeout</em></small>

Diese Ergebnisse sind Funktionsprüfungen während der Entwicklung und beruhen auf Konsolenausgaben vom Zielsystem. Sie werden deshalb weder als die drei vorgesehenen PoC-Messläufe gezählt noch zur Berechnung einer Verbesserung gegenüber LernMAAS verwendet. Dafür stehen die [formalen PoC-Serien](#57-formale-poc-serien).

Der Timeout-Nachweis betrifft eine gezielte Antwortverzögerung nach einem bestätigten VM-Löschaufruf. Ein beliebiger Netzwerkausfall oder das harte Ende eines noch laufenden kubectl-Unterprozesses ist damit nicht geprüft. Der harte Agentenabbruch wurde auf dem Cluster in der Abbauphase geprüft, der Schutz bei verloren gegangener Erstellungsantwort und in beiden Reset-Phasen zusätzlich automatisiert mit Testbeständen. Die AWS-Läufe sind in der [Funktionsprüfung des AWS-Agenten](#56-funktionsprufung-des-aws-agenten) dokumentiert. Für 30 gleichzeitig nutzbare VMs und eine automatisierte SSH-Anmeldung im Gast liegt kein Last- beziehungsweise Funktionsnachweis vor.


### 5.6 Funktionsprüfung des AWS-Agenten

Der Lauf `aws-s2-01` wurde vom Agenten auf `dl380-01` gegen das AWS Academy Learner Lab in `us-east-1` ausgeführt. Eingabe war dieselbe `modell/beispiele/referenz.yaml` wie auf KubeVirt. Die Prüfung umfasst die Verbindung über MCP und Boto3, den Aufbau einer einzelnen EC2-VM, die aktuelle HTTP-Bereitschaft und den vollständigen Abbau. Die [Nachweisauszüge](nachweise/aws-agent-durchstich.txt) enthalten die Terminalausgaben dieses Laufs.

| Prüfung | Beobachtetes Ergebnis |
| --- | --- |
| Profil und MCP-Plattformstatus | Profil `diplomarbeit` war verwendbar, MCP erreichbar und die Region `us-east-1` lesbar |
| AMI und Subnetz | AMI verfügbar mit Architektur `x86_64` und Root-Gerät `/dev/sda1`, Standard-Subnetz verfügbar und öffentliche IPv4-Zuweisung aktiviert |
| Startberechtigung | AWS-Dry-Runs für `RunInstances` und `CreateSecurityGroup` lieferten `DryRunOperation` |
| create | Eigene Security Group, EC2-Instanz, Netzwerkschnittstelle und EBS-Datenträger erfasst, anschliessend VM und HTTP-Dienst bereit |
| Separater Statusaufruf | Gespeicherter Zustand `Bereit`, VM läuft, HTTP-Dienst bereit, eine virtuelle Maschine und drei zugehörige Ressourcen |
| delete | Entfernung der vier Ressourcen bestätigt und Lauf vollständig entfernt |
| Status nach delete | Gespeicherter Zustand `Nicht vorhanden`, VM nicht vorhanden, VM-Bereitschaft nein und null aktuell beobachtete Ressourcen |

Die Terminalausgaben des separaten Statusaufrufs sowie des Abbaus mit anschliessender Statusabfrage zeigen die in der Tabelle genannten Werte.

![Terminal mit der Statusabfrage von aws-s2-01: Zustand Bereit, VM läuft, HTTP-Dienst bereit, eine virtuelle Maschine und drei zugehörige Ressourcen](bilder/terminal/terminal-aws-status.png)

<small id="abb-38"><em>Abbildung 38: Statusabfrage der laufenden Lernumgebung aws-s2-01</em></small>

![Terminal mit dem Abbau von aws-s2-01 und der anschliessenden Statusabfrage mit null Ressourcen](bilder/terminal/terminal-aws-delete.png)

<small id="abb-39"><em>Abbildung 39: Abbau von aws-s2-01 und Statusabfrage nach dem Abbau</em></small>

Nach delete habe ich den Bestand zusätzlich direkt mit der [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/cli-chap-welcome.html) abgefragt. Die Abfragen verwendeten das Profil `diplomarbeit` und die Region `us-east-1` und waren unabhängig von den Agent-Tags.

| Direkte AWS-Abfrage | Umfang | Ergebnis |
| --- | --- | --- |
| `describe-instances` | Alle Instanzen in `pending`, `running`, `stopping`, `stopped` und `shutting-down` | `[]` |
| `describe-volumes` | Alle EBS-Datenträger | `[]` |
| `describe-network-interfaces` | Alle Netzwerkschnittstellen | `[]` |
| `describe-security-groups` | Alle Security Groups ausser `default` | `[]` |
| `describe-addresses` | Alle Elastic IPs | `[]` |

Die fünf Abfragen lieferten jeweils eine leere Liste.

![Terminal mit fünf leeren Listen der AWS CLI für Instanzen, Datenträger, Netzwerkschnittstellen, Security Groups und Elastic IPs](bilder/terminal/terminal-aws-nachkontrolle.png)

<small id="abb-40"><em>Abbildung 40: Direkte Nachkontrolle mit der AWS CLI nach dem Abbau</em></small>

Damit sind der automatische Aufbau, die Dienstbereitschaft und der Abbau im geprüften Konto und in der geprüften Region an einem echten Lauf belegt. Die direkte Nachkontrolle bestätigte auch ausserhalb der Agent-Tags den leeren Bestand der abgefragten Ressourcenarten.

Am 10.12.2026 habe ich denselben Ablauf mit der Laufkennung `aws-demo-01` wiederholt und dabei die AWS-Konsole aufgenommen. Der Agent bestätigte Security Group, EC2-Instanz, Netzwerkschnittstelle und EBS-Datenträger und meldete die HTTP-Bereitschaft nach weniger als einer Minute. Die Konsole zeigt die laufende Instanz, die vom Agenten gesetzten Tags und die Security Group mit je einer Regel für TCP 8080 und TCP 22 auf die Agentenadresse. Nach delete steht die Instanz auf `terminated`; Security Group und Datenträger sind entfernt. Öffentliche Adressen und die Konto-ID sind in den Bildern abgedeckt.

![Terminal mit python -m agent create für aws-demo-01 auf AWS: bestätigte Ressourcen und HTTP-Bereitschaft, Adresse abgedeckt](bilder/terminal/terminal-aws-demo-create.png)

<small id="abb-41"><em>Abbildung 41: Erstellung der Lernumgebung aws-demo-01 auf AWS</em></small>

![EC2-Konsole mit der laufenden Instanz aws-demo-01 vom Typ t3.small in us-east-1a, Adressen abgedeckt](bilder/screenshots/aws-konsole-instanz-laufend.png)

<small id="abb-42"><em>Abbildung 42: Laufende Instanz aws-demo-01 in der EC2-Konsole</em></small>

![EC2-Konsole mit den Tags der Instanz: Name, RunId, LaunchConfig, ManagedBy, OperationId und ModelHash](bilder/screenshots/aws-konsole-instanz-tags.png)

<small id="abb-43"><em>Abbildung 43: Vom Agenten gesetzte Tags der Instanz</em></small>

![EC2-Konsole mit der Security Group des Laufs und zwei Eingangsregeln für TCP 8080 und TCP 22, Quelladresse und Konto abgedeckt](bilder/screenshots/aws-konsole-security-group.png)

<small id="abb-44"><em>Abbildung 44: Security Group des Laufs mit den zwei Eingangsregeln</em></small>

![Terminal mit python -m agent delete --name aws-demo-01: schrittweise Bestätigung der Entfernung bis Lernumgebung vollständig entfernt](bilder/terminal/terminal-aws-demo-delete.png)

<small id="abb-45"><em>Abbildung 45: Abbau der Lernumgebung aws-demo-01</em></small>

![EC2-Konsole mit der Instanz aws-demo-01 im Zustand Terminated ohne Adressen](bilder/screenshots/aws-konsole-instanz-terminated.png)

<small id="abb-46"><em>Abbildung 46: Instanz aws-demo-01 nach dem Abbau im Zustand terminated</em></small>


Die AWS-Tests prüfen die erwarteten Boto3-Aufrufe mit [`botocore.stub.Stubber`](https://docs.aws.amazon.com/botocore/latest/reference/stubber.html). Dazu gehören Profil und Region, Ressourceninventar, der Start mit ClientToken und den auf die Agentenadresse eingeschränkten Regeln für HTTP und SSH sowie die Löschreihenfolge und Besitzprüfung. Die Aufrufe gegen das echte Learner Lab sind in den Laufnachweisen dokumentiert.

| Umfang des Nachweises | Einordnung |
| --- | --- |
| Automatisierter Plattformbetrieb | Ein erfolgreicher AWS-Lauf mit create, status, HTTP-Prüfung und delete |
| Direkte Nachkontrolle | Die fünf Abfragen in `us-east-1` lieferten leere Listen. Die Instanzabfrage liess beendete Instanzen aus, die Security-Group-Abfrage die Gruppe `default`. |
| Ressourcen-IDs | Im Agenten verwendet und geprüft, in den abgelegten Textausgaben nicht einzeln enthalten |
| Zeitmessung | Fortschrittsausgaben ohne vollständige Start- und Endzeitstempel, keine daraus berechnete Aufbaudauer |
| SSH | HTTP-Freigabe im Agentenlauf, SSH-Nachweis im manuellen [AWS-Smoke-Test](#aws-smoke-test) |

#### AWS-Reset und Wiederaufnahme

Im Learner Lab habe ich mit derselben Referenz-YAML zwei weitere Funktionsläufe auf `dl380-01` ausgeführt. Die [Nachweisauszüge](nachweise/aws-agent-reset.txt) enthalten die gespeicherten Statuswerte, Ressourcen-IDs und die Ergebnisse der direkten AWS-Abfragen.

| Lauf | Beobachtetes Ergebnis |
| --- | --- |
| `aws-reset-01` | Der Agent bestätigte den Abbau vor der Neuerstellung. EC2-Instanz, EBS-Volume, Netzwerkschnittstelle und Security Group erhielten neue IDs. Modell-Hash und Laufkennung blieben gleich. Der HTTP-Dienst wurde erneut bereit. |
| `aws-reset-abbruch-01` | Ctrl+C während des Abbaus hinterliess den gespeicherten Zustand `error` und vier bekannte Ressourcen. Der Status zeigte eine Instanz im Abbau. Dieselbe Operationskennung setzte den Abbau fort und erreichte nach der Neuerstellung erneut HTTP-Bereitschaft. |
| Wiederholung von `reset-aws-reset-abbruch-01` | Der abgeschlossene Auftrag lieferte den aktuellen Status. Alle vier IDs und der Modell-Hash stimmten mit dem vorherigen Status überein. |

Nach dem abschliessenden delete meldete der Agent für beide Läufe `absent` und null beobachtete Ressourcen. Die direkte AWS-Abfrage nach IDs bestätigte für den regulären Reset beide Instanzgenerationen als `terminated`. Für die jeweiligen EBS-Volumes, Netzwerkschnittstellen und Security Groups gab es keine Treffer. Beim Abbruchlauf bestätigte die direkte Abfrage die IDs der nach der Wiederaufnahme erstellten Umgebung. Der Agent bestätigte den Abbau der ursprünglichen Ressourcen vor der Neuerstellung.

Beide Läufe sind Funktionsnachweise. Ihre Terminalausgaben enthalten keine durchgängigen Messmarker für die vergleichende PoC-Serie.

In weiteren Funktionsläufen habe ich den Abbruch während der Erstellung, den harten Agentenabbruch während eines Resets und die Bedienung einer Gruppe geprüft. Die Maschinen sind vom Agentenhost aus per SSH erreichbar; Adresse und Port stehen in der Statusausgabe.

| Ablauf | Beobachtetes Ergebnis |
| --- | --- |
| Ctrl+C während create | Beim Abbruch bestand erst die Security Group, der gespeicherte Zustand war `error`. Derselbe Befehl mit derselben Operationskennung erstellte die Instanz und erreichte HTTP-Bereitschaft. Der Status zeigte genau eine Instanz. |
| Harter Agentenabbruch während reset | Der Agent wurde während des Abbaus mit SIGKILL beendet. Der nächste Start derselben Reset-Kennung übernahm den Auftrag, bestätigte den Abbau und erreichte nach der Neuerstellung erneut HTTP-Bereitschaft. |
| Gruppe mit zwei Lernumgebungen | Ctrl+C traf die erste Erstellung, die zweite war noch nicht begonnen. Derselbe Befehl mit der gemeinsamen Operationskennung stellte beide bereit. `reset --count` setzte beide nacheinander zurück, `delete --count` baute beide ab. Der Plattformstatus zeigte danach nur beendete Instanzen. |

In einem von zwei Gruppenläufen meldete der Abbau der zweiten Lernumgebung einmal `resource_conflict`. Die anschliessende Statusabfrage zeigte eine laufende Instanz mit den erwarteten Ressourcen, und die Wiederholung von delete entfernte die Lernumgebung vollständig. Dieser Befund bleibt offen. Die Ursache liess sich nicht eingrenzen, weil der Adapter die Fehlertexte von AWS verwirft und `resource_conflict` an mehreren Stellen entsteht, sobald der gefundene Bestand nicht zum gespeicherten Auftrag passt. Meine Vermutung ist eine kurz widersprüchliche Sicht der EC2-API unmittelbar nach dem Reset, bei der eine Ressource der Gruppe noch im alten Zustand gemeldet wurde und der Adapter das ohne Wiederholung als Konflikt gewertet hat. Als Konsequenz soll der Adapter Ausnahme und Ort künftig auf stderr ausgeben, damit sich ein solcher Fall mit einem weiteren Gruppenlauf reproduzieren und einordnen lässt; das ist eine Änderung nach dem Scope-Freeze und gehört in den Ausblick. Für die formalen Serien hat der Befund keine Bedeutung, dort trat er nicht auf.

Die Live-Tests der Wiederaufnahme decken damit Ctrl+C während der Erstellung und des Abbaus sowie den harten Agentenabbruch während des Abbaus ab. Die Fortsetzung nach Timeouts in der Abbau- und Erstellungsphase ist zusätzlich automatisiert geprüft. Auch diese Läufe sind Funktionsprüfungen auf Grundlage der Konsolenausgaben.

Seit Commit `9f27881` lässt die Kommandozeile `--parallel` auch auf AWS zu. Am 29.11.2026 habe ich zwei Gruppen mit je zwei Lernumgebungen und `--parallel 2` erstellt. In beiden Läufen starteten die zwei Erstellungen gleichzeitig, beide Maschinen erreichten VM- und HTTP-Bereitschaft, und der Befehl endete nach 81 s beziehungsweise 50 s. Der Abbau lief nacheinander und dauerte in beiden Läufen 399 s. Danach zeigte der Status für alle vier Maschinen `Nicht vorhanden` und keine zugehörigen Ressourcen. Die direkte AWS-Abfrage lieferte leere Listen für nicht beendete Instanzen, Volumes, Netzwerkschnittstellen und Security Groups ausser `default`. Die Dauer stammt aus den Zeitstempeln vor und nach jedem Befehl. Einen Abbruch während gleichzeitiger Starts habe ich auf AWS nicht geprüft.

#### Bereitschaftsprüfung auf beiden Plattformen

Am 07.12.2026 habe ich die Bereitschaftsprüfung des Agenten auf KubeVirt und AWS an je einer laufenden Maschine aus der Referenz-YAML in vier Fällen geprüft. Ein Prüfwerkzeug störte dafür den Testdienst in der Maschine über SSH, prüfte den Endpunkt mit einer eigenen HTTP-Anfrage, fragte den Status des Agenten ab und stellte den Dienst wieder her. Auf KubeVirt lief die Anfrage über den NodePort 30451 an den Gastport 8080, auf AWS direkt an Port 8080 der öffentlichen Adresse der Instanz.

| Fall | Eingriff in der Maschine | Eigene Anfrage | Statusabfrage des Agenten |
| --- | --- | --- | --- |
| Erfolg | Kein Eingriff | Status 200 und `lernumgebung bereit` | `serviceReady: true` |
| Falscher Inhalt | Ausgelieferte Datei mit `falscher inhalt` überschrieben | Status 200 und `falscher inhalt` | `serviceReady: false` |
| Verbindungsfehler | Testdienst gestoppt | Verbindung abgelehnt | `serviceReady: false` |
| Timeout | Testdienst gestoppt, ein Ersatzprozess nimmt Verbindungen auf Port 8080 an und antwortet nicht | Keine Antwort innerhalb von 3 s | `serviceReady: false` |

Die Ergebnisse waren auf beiden Plattformen gleich. In den drei Störfällen meldete der Agent weiterhin eine laufende VM und die gespeicherte Phase `ready`, nach jeder Wiederherstellung meldete er den Dienst wieder als bereit.

Der erste Durchgang auf AWS brach im dritten Fall ab, weil die SSH-Verbindung des Prüfwerkzeugs zur Maschine nicht zustande kam. Seither verwendet das Prüfwerkzeug für alle Schritte eine einzige SSH-Verbindung. Mit dieser Fassung habe ich die Prüfung auf beiden Plattformen wiederholt, ausgewertet sind diese beiden Durchgänge.

Im Repository liegt pro Plattform das Ergebnis des ausgewerteten Durchgangs: [KubeVirt](messungen/laeufe/bereitschaft-20261207/bereitschaft-rd-kv-20261207-2/ergebnis.json) und [AWS](messungen/laeufe/bereitschaft-20261207/bereitschaft-rd-aws-20261207-2/ergebnis.json). Es enthält auch die Befehle der Eingriffe. Das Prüfwerkzeug und die vollständigen Ordner mit den Statusausgaben des Agenten bewahre ich ausserhalb des Repositorys auf.

### 5.7 Formale PoC-Serien

Die formalen Serien sind der Nachweis für die Ziele Z3 und Z4: je drei aufeinanderfolgende vollständige Läufe auf KubeVirt und AWS, wie sie das [Messkonzept](#34-messkonzept) verlangt. Jeder Lauf besteht aus create, Status- und Gastprüfung, reset mit erneuter Prüfung und delete mit Nachkontrolle. Alle sechs Läufe waren gültig, keine Serie musste neu begonnen werden.

**Gemeinsame Eingaben**

| Merkmal | KubeVirt | AWS |
| --- | --- | --- |
| Serie | `kv-serie-20261205` | `aws-serie-20261206` |
| Zeitraum | 06.12.2026, 11:43 bis 12:02 UTC | 06.12.2026, 12:51 bis 13:26 UTC |
| Ausführung | Agent und Plattform auf `dl380-01` | Agent auf `dl380-01`, AWS Learner Lab in `us-east-1` |
| Abbild | `noble-server-cloudimg-amd64.img` vom 11.09.2026 | `ami-0fa5967347d08d2df` auf `t3.small` |

Beide Serien verwendeten `modell/beispiele/referenz.yaml` mit 2 vCPU, 2048 MiB Arbeitsspeicher und 12 GiB Datenträger sowie den Commit `78d8ecd`. Die Systemuhr des Hosts war vor jedem Lauf synchronisiert. Der Name der KubeVirt-Serie trägt das Datum 05.12., die Läufe fanden am 06.12.2026 statt.

**Zeitmessung und Ergebnisse**

Alle Dauern beginnen mit der Bestätigung unmittelbar vor der Eingabe des Befehls. Der Aufbau endet mit der ersten erfolgreichen Antwort des HTTP-Beobachters, der Reset mit der zweiten Bereitschaft und der Abbau mit der abgeschlossenen Nachkontrolle. Die Werte sind aus den gespeicherten Zeitstempeln berechnet, die Nachkommastellen sagen deshalb nichts über die Messgenauigkeit aus.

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

<small id="abb-47"><em>Abbildung 47: Zeitverlauf der Phasen im ersten Lauf der KubeVirt- und der AWS-Serie</em></small>

**Bedienaufwand**

Pro Lauf waren drei Bedienhandlungen nötig, je ein Befehl für create, reset und delete. Alle Prüfungen dazwischen führte das Messwerkzeug aus.

| Serie | Handlungen je Lauf | Aktive Zeit je Lauf in s | Abgewiesene Fehleingaben |
| --- | ---: | --- | --- |
| KubeVirt | 3 | 4,614; 3,911; 9,038 | keine |
| AWS | 3 | 10,835; 16,011; 13,602 | je eine in Lauf 01 und Lauf 02 |

Die aktive Zeit umfasst das Einfügen und Absenden der drei Befehle eines Laufs. In der AWS-Serie hat das Messwerkzeug zwei leere Eingaben vor dem Absenden abgewiesen und als Fehleingabe gezählt; in den Zeitdateien der Läufe heissen sie `korrekturen`. Sie haben den Agenten nie erreicht, am Lauf und an der Plattform war kein Eingriff nötig. Das Kriterium ohne manuelle Korrektur ist damit in allen sechs Läufen erfüllt.

**Ressourcenabschluss und Belege**

Nach create und nach reset bestätigte die Prüfung in der Maschine jeweils 2 vCPU, 2 GiB Arbeitsspeicher, 12 GiB Datenträger und den aktiven Testdienst. Nach jedem delete waren alle Ressourcen beider Erstellungen entfernt, auf AWS standen die Instanzen im Zustand `terminated`, und gegenüber dem Ausgangsbestand war auf beiden Plattformen nichts Neues übrig. Die drei AWS-Läufe haben mit dem Ansatz aus der [Preisabschätzung](#364-preisabschatzung-der-referenz-vm) zusammen rund 0,014 USD gekostet, geschätzt nach Listenpreis und nicht abgerechnet.

Im Repository liegen pro Lauf das Ergebnis, die Zeiten, die Laufangaben und die Prüfsummen aller Dateien des Laufs. Die vollständigen Laufordner bewahre ich ausserhalb des Repositorys auf.

| Lauf | Ergebnis | Zeiten | Laufangaben | Prüfsummen |
| --- | --- | --- | --- | --- |
| `kv-serie-20261205-01` | [Ergebnis](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-01/ergebnis.json) | [Zeiten](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-01/zeiten.json) | [Laufangaben](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-01/lauf.json) | [SHA256SUMS](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-01/SHA256SUMS) |
| `kv-serie-20261205-02` | [Ergebnis](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-02/ergebnis.json) | [Zeiten](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-02/zeiten.json) | [Laufangaben](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-02/lauf.json) | [SHA256SUMS](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-02/SHA256SUMS) |
| `kv-serie-20261205-03` | [Ergebnis](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-03/ergebnis.json) | [Zeiten](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-03/zeiten.json) | [Laufangaben](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-03/lauf.json) | [SHA256SUMS](messungen/laeufe/kv-serie-20261205/kv-serie-20261205-03/SHA256SUMS) |
| `aws-serie-20261206-01` | [Ergebnis](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-01/ergebnis.json) | [Zeiten](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-01/zeiten.json) | [Laufangaben](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-01/lauf.json) | [SHA256SUMS](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-01/SHA256SUMS) |
| `aws-serie-20261206-02` | [Ergebnis](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-02/ergebnis.json) | [Zeiten](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-02/zeiten.json) | [Laufangaben](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-02/lauf.json) | [SHA256SUMS](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-02/SHA256SUMS) |
| `aws-serie-20261206-03` | [Ergebnis](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-03/ergebnis.json) | [Zeiten](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-03/zeiten.json) | [Laufangaben](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-03/lauf.json) | [SHA256SUMS](messungen/laeufe/aws-serie-20261206/aws-serie-20261206-03/SHA256SUMS) |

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

Mit dem Agenten war die Lernumgebung auf KubeVirt nach rund 106 Sekunden und auf AWS nach rund einer Minute erreichbar, mit LernMAAS nach rund neun Minuten, also etwa sieben Minuten später. Beim Abbau ist es umgekehrt: LernMAAS löscht Maschine und Pool in 17 Sekunden, der Agent braucht auf KubeVirt 47 Sekunden und auf AWS fast vier Minuten. Der Grund dafür ist die Nachkontrolle. Der Agent meldet den Abbau erst, wenn er auf der Plattform selbst geprüft hat, dass Datenträger, Netzwerk und auf AWS auch die Security Group tatsächlich verschwunden sind. Auf AWS wartet er dazu, bis die Instanz den Zustand `terminated` erreicht hat, und das dauert dort mehrere Minuten. Diese Wartezeit ist der Preis dafür, dass nichts stehen bleibt und Kosten verursacht.

Zwei Einschränkungen gehören zu diesem Vergleich. Die drei Verfahren liefen auf unterschiedlicher Hardware, und die Nachkontrolle prüft beim Agenten die Plattform direkt statt über MAAS-Inventare. Die Zahlen beschreiben deshalb den Ablauf aus Sicht der Bedienperson und sind kein Leistungsvergleich der Plattformen. Ausserdem stecken im LernMAAS-Aufbau 13 bis 23 Sekunden, in denen ich das Deployment in der Oberfläche ausgelöst habe. Der Median von 532 Sekunden in der Tabelle enthält diesen Bedienabschnitt, ohne ihn liegt er bei rund 515 Sekunden. Die Gegenüberstellung der Mediane in der folgenden Abbildung und die wirtschaftliche Betrachtung verwenden den Wert ohne Bedienabschnitt, weil sie dem Agenten nur die Zeit der Plattform gegenüberstellen.

Zur Einordnung der Differenz gehört, was die Plattform und was der Agent dazu beitragen. Auf LernMAAS entfällt der grösste Teil der neun Minuten auf die Plattform selbst: MAAS führt vor dem Deployment das Commissioning der virtuellen Maschine durch und installiert danach das Betriebssystem auf einem Host der Generation von 2014. Auf KubeVirt startet die Maschine aus einem importierten Cloud-Abbild auf dem DL380, und auf AWS startet sie aus einem AMI; beides dauert ohne Installation rund eine bis zwei Minuten. Der Agent trägt zur Zeitersparnis nichts bei, was die Plattform nicht auch einem geübten Bediener böte; sein Beitrag liegt beim Bedienaufwand und bei der Sicherheit des Ablaufs: ein Befehl statt mehrerer Schritte in Konsole und Oberfläche, die Bereitschaftsprüfung am Dienst statt einer Sichtkontrolle und die Nachkontrolle des Bestands nach dem Abbau, die beim Abbau Zeit kostet. Ein Anteil der Zeitdifferenz, der allein auf die Hardware entfällt, lässt sich aus den Daten nicht abtrennen.

![Balkendiagramm der Mediane für Aufbau und Abbau mit LernMAAS, Agent auf KubeVirt und Agent auf AWS](bilder/diagramme/diagramm-mediane.png)

<small id="abb-48"><em>Abbildung 48: Mediane von Aufbau und Abbau im Vergleich von LernMAAS und Agent</em></small>

Beim Bedienaufwand ist der Unterschied deutlicher als bei der Zeit. Mit dem Agenten sind Aufbau und Abbau je ein Befehl, Adresse und Testdienst prüft er selbst. Die aktive Zeit dafür lag zwischen 3 und 15 Sekunden, bei eingefügten Befehlen. Bei LernMAAS kam zum Aufruf von `createvms` und zum Abbau das Deployment in der Oberfläche mit Zone, Betriebssystem und Cloud-init-Text dazu. Weil die Basisläufe einen auf eine VM verkürzten Ablauf zeigen und ich die einzelnen Handlungen in der Oberfläche nicht gezählt habe, bleibt es bei dieser qualitativen Aussage. Eine prozentuale Veränderung leite ich daraus nicht ab.

### 5.8 Bewertung der MCP-Anbindung

Dieses Kapitel beantwortet die zweite Forschungsfrage: Was bringt MCP gegenüber dem direkten Aufruf der Plattformadapter aus Python, und was kostet es? Kriterien, Gewichte und Skala stehen im [Bewertungskonzept](#vergleich-der-mcp-anbindung) und waren vor der Messung festgelegt, damit das Ergebnis die Bewertung nicht beeinflusst. Beide Wege verwenden denselben Provider-Code, verglichen wird also nur der Weg dorthin.

#### Messung der lesenden Abfrage

Am 07.12.2026 habe ich auf `dl380-01` die lesende Abfrage `platform_status` des KubeVirt-Adapters je zehnmal auf beiden Wegen ausgeführt. Der direkte Weg ruft den Provider im selben Python-Prozess auf, der Weg über MCP nutzt den Client des Agenten, der für jeden Aufruf einen eigenen Adapterprozess startet und eine Verbindung aufbaut.

| Weg | Minimum in s | Median in s | Maximum in s |
| --- | ---: | ---: | ---: |
| Direkter Aufruf | 1,114 | 1,145 | 1,241 |
| Über MCP | 2,365 | 2,487 | 2,667 |
| Differenz pro Runde | 1,173 | 1,337 | 1,526 |

Beide Wege lieferten in allen zehn Runden dasselbe Ergebnis. Über MCP dauerte die Abfrage im Median rund 1,3 Sekunden länger und damit gut doppelt so lang wie der direkte Aufruf. Diese Differenz ist der Preis für Prozessstart und Verbindungsaufbau, der bei jedem Werkzeugaufruf neu anfällt.

#### Bewertung nach fünf Kriterien

Jeder Weg erhält pro Kriterium 1 bis 3 Punkte, jedes Kriterium zählt 20 %. Weil der Agent selbst nie mit direkten Aufrufen gelaufen ist, stützen sich die Punkte für den direkten Weg auf den vorhandenen Code und die Tests.

| Kriterium | Direkter Aufruf | Über MCP | Begründung |
| --- | ---: | ---: | --- |
| Kopplung | 2 | 3 | Über MCP kennt der Agent nur Werkzeugnamen, Vertrag und Startbefehl des Adapters; drei Hilfsfunktionen importiert er trotzdem direkt aus dem Adapterpaket. Beim direkten Aufruf laufen die Provider und ihre Bibliotheken im Prozess des Agenten. |
| Aufwand | 3 | 1 | MCP braucht das SDK, einen Client im Agenten, einen Server pro Adapter, die Adapterkonfiguration und die Sitzungsprüfung `process_guard`. Jeder Werkzeugaufruf startet einen Prozess, die gemessene Abfrage dauerte gut doppelt so lang. |
| Testbarkeit | 3 | 3 | Die automatisierten Tests prüfen die Provider ohne MCP mit nachgestellter Plattform und den MCP-Transport mit Testadaptern über stdio. Beide Wege lassen sich damit isoliert prüfen. |
| Fehlerbehandlung | 2 | 2 | Über MCP begrenzt der Client jeden Aufruf mit einer äusseren Zeitgrenze, und Fehler des Adapterprozesses erreichen den Agenten als Fehlercode. Dafür kommen Transport- und Protokollfehler dazu, und die Stelle des Fehlers im Adapter bleibt dem Agenten verborgen. Direkt entfallen diese Fehlerquellen, der Agent ist aber allein auf die Fristen im Provider angewiesen. |
| Erweiterbarkeit | 2 | 2 | Auf beiden Wegen sind die Plattformnamen im Agenten an mehreren Stellen fest eingetragen, und der Vertrag enthält ein Statusformat pro Plattform. Für eine weitere Plattform kommt über MCP ein eigenständiges Adapterprogramm dazu, direkt ein Modul im Agenten. |
| Gewichtete Summe | 2,4 | 2,2 | Summe der Punkte mal 20 % |

Der direkte Aufruf erreicht 2,4 Punkte, die MCP-Anbindung 2,2. Den Ausschlag gibt der Aufwand: MCP braucht das SDK, einen Client, einen Server pro Adapter und die Sitzungsprüfung, und jeder Aufruf startet einen Prozess. Bei der Kopplung liegt MCP vorn, bei Testbarkeit, Fehlerbehandlung und Erweiterbarkeit sind beide Wege gleichauf.

#### Einordnung der Bewertung

Zwei Entscheide sind hier auseinanderzuhalten: die Aufteilung in einen Adapter pro Plattform mit gemeinsamem Vertrag und das MCP-Protokoll als Verbindung dazwischen. Die Aufteilung trägt die Plattformneutralität und hängt nicht an MCP, denn in der Messung lief derselbe Provider-Code ohne MCP und lieferte dasselbe Ergebnis. MCP fügt eine Prozess- und Protokollgrenze hinzu. Für die Verbindung zwischen Agent und Adaptern auf einem Host zeigt der Proof of Concept keinen Vorteil dieser Grenze, der den Mehraufwand ausgleicht.

Seinen Nutzen hat MCP dort, wo ein fremder Client zugreift. Der [lesende Statusserver](#410-lesender-statuszugriff) stellt die Statusprüfung einem externen MCP-Client bereit, geprüft mit Claude Code.

Die Messung umfasst eine lesende Abfrage auf KubeVirt auf einem Host. Für AWS und für schreibende Werkzeuge liegt kein Messwert vor. Im Repository liegen das [Ergebnis](messungen/laeufe/mcp-vergleich-20261207/ergebnis.json) mit allen Einzelwerten und das [Messwerkzeug](messungen/laeufe/mcp-vergleich-20261207/mcp-vergleich.py).

## 6 Zielerreichung, Fazit und Ausblick

Dieses Kapitel schliesst die Arbeit ab. Es prüft zuerst die Teilziele, Erfolgskriterien und Lieferobjekte der bewilligten Projektbeschreibung gegen das, was vorliegt, und benennt die Stellen, an denen die Umsetzung vom Auftragsblatt abweicht. Danach beantwortet das Fazit die beiden Forschungsfragen aus der [Problemstellung](#12-problemstellung), die Übertragbarkeit beurteilt, was von der Lösung in einen Betrieb übernommen werden könnte, der Ausblick ordnet die offenen Punkte nach dem, was zuerst zu entscheiden ist, und die Reflexion hält fest, was ich aus dem Vorgehen mitnehme.

Das Hauptziel der Projektbeschreibung war, die technische Machbarkeit einer plattformübergreifenden Bereitstellung von Lernumgebungen in einem begrenzten Proof of Concept zu prüfen und ihren Nutzen gegenüber dem heutigen Vorgehen nach festgelegten Kriterien zu bewerten. Beides liegt vor: Dieselbe Definition wurde auf KubeVirt und AWS in je drei aufeinanderfolgenden Läufen ohne korrigierenden Eingriff erstellt, geprüft, zurückgesetzt und vollständig abgebaut, und der Vergleich mit LernMAAS, die Bewertung der MCP-Anbindung und die wirtschaftliche Betrachtung liefern die Entscheidungsgrundlage, die das Auftragsblatt verlangt. Die Reihenfolge der folgenden Abschnitte folgt dem Auftragsblatt, damit sich die Arbeit mit dem Blatt in der Hand mitlesen lässt.

### 6.1 Zielerreichung

#### Teilziele

Die fünf Teilziele sind im Kapitel [Zielsetzungen und Erfolgskriterien](#14-zielsetzungen-und-erfolgskriterien) mit Messkriterium und Zielwert festgelegt. Die Tabelle hält zu jedem Teilziel fest, ob es erreicht ist, wo der Nachweis steht und welche Einschränkung bewusst bestehen bleibt. Die Einschränkungen gehören zum Ergebnis, weil ein Proof of Concept ohne Produktivanspruch nur dann eine brauchbare Entscheidungsgrundlage ist, wenn seine Grenzen benannt sind.

| Teilziel | Stand | Nachweis | Einschränkung |
| --- | --- | --- | --- |
| Z1 Plattformneutrales Modell für Lernumgebungen | Erreicht | Modellversion 1.0 mit [JSON-Schema](https://github.com/Cancani/diplomarbeit/blob/main/modell/lernumgebung-v1.schema.json), Referenzdefinition, ungültiger Variante und drei Profildefinitionen im [Fachmodell](#42-plattformneutrales-fachmodell); Tests in [`tests/test_modell.py`](https://github.com/Cancani/diplomarbeit/blob/main/tests/test_modell.py) | Das Modell übernimmt aus den Profilen m239, m254 und m426 die Grösse der Maschine; Dienste und Modul-Repositories bleiben ausserhalb der Modellversion 1.0. m426 übersteigt den auf AWS festgelegten Instanztyp und wird dort abgewiesen. |
| Z2 Zentraler Agent mit Zustandsführung | Erreicht | Zustandsübergänge, SQLite-Zustand und Wiederaufnahme im Kapitel [Persistenter Zustand und Kapazitätsgrenze](#44-persistenter-zustand-und-kapazitatsgrenze); Fehlerfälle in den Funktionsprüfungen [lokal](#55-funktionsprufung-des-lokalen-agenten) und [auf AWS](#56-funktionsprufung-des-aws-agenten) | Der Agent entscheidet ausschliesslich anhand von Operation und gespeichertem Zustand. Ein Sprachmodell ist nicht beteiligt; der [lesende Statusserver](#410-lesender-statuszugriff) ist der einzige Berührungspunkt für einen externen Client und trifft keine Entscheidung. |
| Z3 On-Prem-Backend mit Kubernetes und KubeVirt | Erreicht | Serie `kv-serie-20261205` mit drei gültigen Läufen in den [formalen Serien](#57-formale-poc-serien); Speicherabschluss im Kapitel [KubeVirt-Adapter und Ressourcenverwaltung](#46-kubevirt-adapter-und-ressourcenverwaltung) | Einzelknoten mit lokaler Speicherklasse. Der Adapter ruft `microk8s kubectl` auf statt einer API-Bibliothek, begründet in [ADR-006](#adr-006-kubectl-als-unterprozess-statt-kubernetes-api-bibliothek). |
| Z4 Bewertung der MCP-basierten Adapterarchitektur | Erreicht | Serie `aws-serie-20261206` mit drei gültigen Läufen; [Bewertung der MCP-Anbindung](#58-bewertung-der-mcp-anbindung) nach fünf Kriterien mit vorab festgelegter Skala | Das Ergebnis fällt mit 2,2 zu 2,4 Punkten zugunsten des direkten Aufrufs aus. Das Auftragsblatt verlangt die Bewertung, nicht den Nachweis eines Vorteils. Die Punkte für den direkten Weg stützen sich auf Code und Tests, der Agent lief nie mit direkten Aufrufen. |
| Z5 Messbarer Vergleich mit dem heutigen Vorgehen | Erreicht | [Gegenüberstellung mit der Ausgangsmessung](#gegenuberstellung-mit-der-ausgangsmessung) auf Basis der LernMAAS-Basisserie und der formalen Serien | Die Verfahren liefen auf unterschiedlicher Hardware, und die Zahl der Bedienhandlungen auf LernMAAS stammt aus dem Lernlauf, nicht aus der Basisserie. Ein Anteil der Zeitdifferenz, der allein auf die Hardware entfällt, lässt sich aus den Daten nicht abtrennen. |

Für das fünfte Teilziel nennt das Auftragsblatt vier Vergleichsgrössen: Bereitstellungszeit, manuelle Eingriffe, Reproduzierbarkeit und vollständiger Abbau. Die folgende Tabelle stellt sie für die drei Verfahren nebeneinander. Die Mediane stammen aus je drei Läufen mit derselben Referenzumgebung, die Zählung der Bedienhandlungen auf LernMAAS aus dem [Lernlauf](#325-ablauf-und-zahlung-der-manuellen-schritte).

| Vergleichsgrösse | LernMAAS | Agent auf KubeVirt | Agent auf AWS |
| --- | --- | --- | --- |
| Bereitstellungszeit bis zur HTTP-Bereitschaft, Median | rund 532 s, davon rund 17 s Bedienung in der Oberfläche | rund 106 s | rund 61 s |
| Manuelle Eingriffe je Lauf | elf Bedienhandlungen innerhalb der Messgrenze im beobachteten Lernlauf | drei Befehle | drei Befehle |
| Reproduzierbarkeit | drei Basisläufe in Folge mit gleicher Eingabe und gleichem Ablauf | drei gültige Läufe in Folge ohne Korrektur | drei gültige Läufe in Folge ohne Korrektur |
| Vollständiger Abbau, Median | rund 17 s, Maschine und Pool gelöscht | rund 47 s mit Nachkontrolle von PV und Datenverzeichnis | rund 228 s mit Nachkontrolle bis zum Zustand `terminated` |

Der Agent ist bei der Bereitstellungszeit und beim Bedienaufwand im Vorteil, beim Abbau braucht er länger, weil er den Bestand auf der Plattform nachprüft. Den Anteil von Plattform und Agent an der Zeitdifferenz ordnet die [Gegenüberstellung](#gegenuberstellung-mit-der-ausgangsmessung) ein.

#### Abnahmematrix der Erfolgskriterien

Das Auftragsblatt nennt sieben Erfolgskriterien, nach denen der Proof of Concept als erfolgreich gilt. Die Abnahmematrix ordnet jedem Kriterium den Nachweis und das Ergebnis zu. Die Spalte Ergebnis sagt auch, was bewusst als Einschränkung bleibt, damit die Matrix nicht mehr verspricht, als die Nachweise tragen.

| Kriterium laut Auftragsblatt | Nachweis | Ergebnis |
| --- | --- | --- |
| Modell und Schema versioniert; ausgewählte Merkmale der Profile m239, m254 und m426 abgedeckt; gültige Definition akzeptiert, ungültige abgewiesen; Test-Lernumgebung festgelegt | [JSON-Schema](https://github.com/Cancani/diplomarbeit/blob/main/modell/lernumgebung-v1.schema.json) und [Beispiele](https://github.com/Cancani/diplomarbeit/tree/main/modell/beispiele) im Repository, [Ableitung der Test-Lernumgebung](#33-ableitung-der-test-lernumgebung), [Fachmodell](#42-plattformneutrales-fachmodell) | Erfüllt. Übernommen sind Kerne, Arbeitsspeicher und Datenträger; die Auswahl ist im Fachmodell begründet. |
| Agent validiert, speichert den Zustand persistent und führt create, status, reset und delete über festgelegte Übergänge aus; reset löscht und erstellt aus derselben Definition neu | Zustandsdiagramme und Zustandsdatei im Kapitel [Persistenter Zustand und Kapazitätsgrenze](#44-persistenter-zustand-und-kapazitatsgrenze), Abläufe im Kapitel [Lebenszyklus und Fehlerbehandlung](#47-lebenszyklus-und-fehlerbehandlung), Reset in der [Funktionsprüfung des AWS-Agenten](#aws-reset-und-wiederaufnahme) | Erfüllt. Reset baut aus der gespeicherten Definition neu und nicht aus der Datei auf der Festplatte. |
| Gemeinsame Definition über MCP-Adapter lokal mit KubeVirt und auf genau einer Public Cloud bereitgestellt; VM erreicht den festgelegten Zustand, Testdienst besteht die Readiness-Prüfung | [Formale Serien](#57-formale-poc-serien), [Bereitschaftsprüfung](#bereitschaftsprufung-auf-beiden-plattformen) mit vier Störfällen je Plattform | Erfüllt. Die Public Cloud ist AWS EC2 im Academy Learner Lab. |
| Drei aufeinanderfolgende vollständige Durchläufe je Plattform, sechs total, alle ohne manuelle Korrektur | Sechs Ergebnisdateien mit dem Ergebnis `gültig` und leerer Fehlerliste, alle mit Commit `78d8ecd` in den Laufangaben, verlinkt in den formalen Serien | Erfüllt. In der AWS-Serie hat das Messwerkzeug zwei leere Eingaben vor dem Absenden abgewiesen; sie heissen in den Zeitdateien `korrekturen`, haben den Agenten nie erreicht und waren kein Eingriff am Lauf oder an der Plattform. |
| Nach jedem delete keine dem Testlauf zugeordneten Ressourcen | Ressourcenabschluss in den formalen Serien, Speicherabschluss im KubeVirt-Adapter, direkte Nachkontrolle in der [Funktionsprüfung des AWS-Agenten](#56-funktionsprufung-des-aws-agenten) | Erfüllt. Namespace und Quota bleiben als gemeinsame Basis bestehen. In einem Gruppenlauf ausserhalb der Serien meldete ein Abbau einmal `resource_conflict`; die Wiederholung von delete baute vollständig ab, die Ursache ist offen. |
| Bereitstellungszeit und manuelle Eingriffe für das heutige Vorgehen und den Proof of Concept protokolliert; Vorher-Nachher-Vergleich und Bewertung der MCP-Architektur dokumentiert | [Ergebnisse der Ausgangsmessung](#54-ergebnisse-der-ausgangsmessung), [Gegenüberstellung](#gegenuberstellung-mit-der-ausgangsmessung), [Bewertung der MCP-Anbindung](#58-bewertung-der-mcp-anbindung) | Erfüllt mit einer Lücke in der Erfassung. Die Bedienhandlungen auf LernMAAS wurden in der Basisserie nicht einzeln gezählt, die Zahl stammt aus dem Lernlauf. |
| Erkenntnisse und Komponenten hinsichtlich der Übertragbarkeit auf eine künftige produktive Umgebung beurteilt und dokumentiert | [Übertragbarkeit in den Produktivbetrieb](#63-ubertragbarkeit-in-den-produktivbetrieb) | Erfüllt aus meiner Sicht. Die Beurteilung durch die Experten erfolgt am dritten Review und wird dort nachgetragen. |

Ein vollständiger Durchlauf umfasst laut Auftragsblatt create, die Status- und Readiness-Prüfung, reset, eine erneute Prüfung, delete und die abschliessende Ressourcenprüfung. Der [Messplan](#51-messplan) führt genau diese Folge auf beiden Plattformen in derselben Reihenfolge aus, und das Messwerkzeug hält jede Prüfung mit Zeitstempel fest.

#### Lieferobjekte

Die Projektbeschreibung nennt sechs Lieferobjekte. Die Tabelle zeigt, wo jedes steht und was zur Abgabe noch aussteht.

| Lieferobjekt | Stand | Fundstelle |
| --- | --- | --- |
| Projektdokumentation mit Ausgangslage, Anforderungen, Architektur, Entscheidungen, Umsetzung, Tests, Auswertung und Schlussfolgerungen | Vorhanden | Diese Dokumentation, veröffentlicht als GitHub Pages. Das Management Summary mit der ehrenwörtlichen Erklärung folgt nach der Vorlage der TBZ als eigenes Dokument zur Abgabe. |
| Technische Artefakte: Quellcode des Agenten, YAML-Modell, JSON-Schema, MCP-Adapter, Infrastrukturdefinitionen | Vorhanden | [Repository](https://github.com/Cancani/diplomarbeit) mit `agent/`, `adapter/`, `modell/`, `gemeinsam/` und 168 automatisierten Tests in `tests/` |
| Testnachweise: Testkonzept, Protokolle der sechs Durchläufe, Messwerte, Readiness-Nachweise, Nachweis des Abbaus | Vorhanden | [Messkonzept](#34-messkonzept), [Messplan](#51-messplan), sechs Laufordner mit Ergebnis, Zeiten, Laufangaben und Prüfsummen in den formalen Serien; die vollständigen Laufordner bewahre ich ausserhalb des Repositorys auf |
| Vergleich und Bewertung: Vorher-Nachher-Vergleich, MCP-Bewertung, Wirtschaftlichkeitsbetrachtung | Vorhanden | [Gegenüberstellung](#gegenuberstellung-mit-der-ausgangsmessung), [Bewertung der MCP-Anbindung](#58-bewertung-der-mcp-anbindung), [Wirtschaftliche Betrachtung](#29-wirtschaftliche-betrachtung) |
| Betriebsunterlagen: Runbook für Aufbau, Bedienung, Fehleranalyse und vollständigen Abbau | Vorhanden | [Runbook](runbook.md) als eigene Seite mit Voraussetzungen, Aufbau, Bedienung, Exit- und Fehlercodes mit Massnahmen, Wiederaufnahme, Abbau mit Nachkontrolle und Grenzen; die Herleitung steht in den Kapiteln [Lebenszyklus und Fehlerbehandlung](#47-lebenszyklus-und-fehlerbehandlung), [Bedienung auf der lokalen Plattform](#48-bedienung-auf-der-lokalen-plattform) und [AWS-Adapter und EC2-Betrieb](#49-aws-adapter-und-ec2-betrieb) |
| Projektführung: laufend geführtes Projektjournal, Termin- und Risikokontrolle, Eigen- und Fremdleistungen | Vorhanden, Journal bewusst ersetzt | [Projektstand und Berichte](#27-projektstand-und-berichte), [Termine und Meilensteine](#23-termine-und-meilensteine), [Änderungen und Risiken](#28-anderungen-und-risiken), [Einordnung der übernommenen Vorarbeit](#315-einordnung-der-ubernommenen-vorarbeit), [Hilfsmittel](#hilfsmittel) |

#### Abweichungen vom Auftragsblatt

An acht Stellen weicht die Umsetzung vom Wortlaut des Auftragsblatts ab oder konkretisiert ihn. Keine davon verändert den verbindlichen Kernumfang, und alle sind in den Fachkapiteln begründet. Die Tabelle fasst sie zusammen, damit ein Experte sie nicht in der Dokumentation suchen muss.

| Vorgabe im Auftragsblatt | Umsetzung | Begründung und Fundstelle |
| --- | --- | --- |
| Laufend geführtes Projektjournal | Issues mit Abschlussnachweisen, Commit-Historie, CI und Sprintkapitel mit Review und Retrospektive | Nach Rückmeldung des Schulexperten nicht erforderlich; der Firmenexperte erfuhr den Stand im wöchentlichen 1:1. Ein Journal wäre erst bei einer Abweichung vom Plan nötig geworden. [Projektstand und Berichte](#27-projektstand-und-berichte) |
| Fünf Terra-Rechner und der Server DL380-01 | Nur `dl380-01` genutzt, ein Terra als Ausweichsystem, vier als Reserve | Der Proof of Concept ist auf eine VM je Lauf und einen Einzelknoten begrenzt, ein Mehrknoten-Cluster ist dem Ausblick zugeordnet, und der DL380 deckte den Bedarf mit grosser Reserve. [Freigegebene Hardware](#311-freigegebene-hardware), [ADR-001](#adr-001-dl380-01-als-zielplattform-statt-zweiknoten-cluster) |
| Aufbau der lokalen Plattform in Sprint 1 | Verifikation und Dokumentation der vorhandenen Plattform | Cluster und KubeVirt standen bei Projektbeginn bereit; der Aufwand verschob sich zur Verifikation und ist als Fremdleistung ausgewiesen. [Einordnung der übernommenen Vorarbeit](#315-einordnung-der-ubernommenen-vorarbeit) |
| Azure oder AWS über den Student-Account des Diplomanden | AWS EC2 über das Academy Learner Lab | Der Zugang war vorhanden; temporäre Zugangsdaten und Lab-Grenzen sind dokumentiert, das private Limit von CHF 50 bleibt vom Lab-Guthaben getrennt. [Entscheid für AWS](#361-entscheid-fur-aws) |
| Adapter übersetzen in Aufrufe der nativen Plattform-APIs | KubeVirt-Adapter ruft `microk8s kubectl` als Unterprozess auf, AWS-Adapter verwendet Boto3 | Das Kommandozeilenwerkzeug nutzt die berechtigte Benutzerumgebung des Knotens und hält keine Zugangsdaten in der Konfiguration. Für den Nachweis ist das gleichwertig, ein Wechsel auf eine Bibliothek wäre eine Anpassung im Adapter und nicht im Agenten. [ADR-006](#adr-006-kubectl-als-unterprozess-statt-kubernetes-api-bibliothek) |
| Modell deckt ausgewählte Merkmale der drei Profile ab | Kerne, Arbeitsspeicher und Datenträger; Dienste und Modul-Repositories nicht | Der Nachweis gilt dem Lebenszyklus auf zwei Plattformen. Jeder Dienst hätte je Plattform eine eigene Umsetzung gebraucht, ohne dass der Vergleich etwas gewinnt. Unbekannte Felder werden abgewiesen, eine neue Modellversion kann sie aufnehmen. [Ableitung der Test-Lernumgebung](#33-ableitung-der-test-lernumgebung) |
| Agent ohne Sprachmodell | Beibehalten; die im ersten Review angesprochene Verwendung eines Sprachmodells wurde nicht zur Anforderung | Im ersten Review gemeinsam festgehalten, dass daraus keine zusätzliche Anforderung entsteht. MCP wurde wie vorgesehen gegen die direkte Anbindung bewertet. [Erstes Review](#sprint-1-review) |
| Schulung nicht im Auftragsblatt, US35 als optionale Einführung geplant | Verbindliche Schulung mit Feedbackauswertung | Vereinbarung im zweiten Review; den Mehraufwand habe ich ohne Neuschätzung getragen. [Schulung und Feedbackrückfluss](#schulung-und-feedbackruckfluss) |

#### Budget, Aufwand und Risiken

Die Cloud-Kosten blieben innerhalb des Lab-Guthabens von USD 50. Bis zum 15.10.2026 wies das Konto USD 0,92 aus, seit dem Budgetstart am 15.10.2026 kamen bis zum 13.12.2026 USD 0,07 dazu, zusammen rund USD 1 für das gesamte Projekt. Die drei formalen AWS-Läufe kosteten nach Listenpreis zusammen rund USD 0,014, und das Budget `diplomarbeit-gesamt` hat keine der beiden Warnschwellen erreicht. Das private Limit von CHF 50 wurde nicht beansprucht, und der TBZ sind keine Kosten entstanden. Die Einrichtung des Budgets steht im Kapitel [Budgetwarnungen und Kostenstand](#363-budgetwarnungen-und-kostenstand).

Der Aufwand liegt nach der rückblickenden Schätzung in der [wirtschaftlichen Betrachtung](#29-wirtschaftliche-betrachtung) bei rund 200 Stunden und damit nahe an der geplanten Kapazität von 196 Stunden, allerdings anders verteilt: In den fünf Entwicklungswochen lag die Zeit über dem Planwert, in den übrigen Wochen darunter. Von den 111 geplanten Story Points sind nach der [Sprintbilanz](#sprintbilanz) 104 fachlich abgeschlossen, ein Punkt ist entfallen und 6 Punkte für den Abschluss der Dokumentation und das Kolloquium sind bis zur Abgabe und zum Kolloquium offen. Die drei Reviews fanden in den vorgesehenen Wochen statt, der Scope-Freeze galt ab dem 04.12.2026 wie geplant, und die Abgabe bleibt am 18.12.2026.

Von den fünf Risiken des Auftragsblatts ist eines eingetreten. Der Umfang hat die verfügbare Zeit überschritten, und die vorgesehene Behandlung wurde angewendet: Kernumfang zuerst, Wochenjournal und Multus gekürzt, Vorschläge mit Codeänderung zurückgestellt, Scope-Freeze eingehalten. Das Risiko Netzwerk und Berechtigungen war vor Sprint 1 entschärft, weil Fernzugang, Clusterzugang und AWS-Konto bereitstanden. Das Risiko eines unvollständigen Abbaus trat in den Serien nicht ein; der einmalige `resource_conflict` in einem Gruppenlauf wurde mit einer Wiederholung von delete behoben und bleibt als Befund für die Diagnose offen. Technische Komplexität und Cloud-Kosten blieben unter Kontrolle. Der Verlauf aller elf Risiken steht im Kapitel [Änderungen und Risiken](#28-anderungen-und-risiken).

### 6.2 Fazit

Die erste Forschungsfrage, ob sich eine reduzierte Lernumgebung mit derselben Definition auf KubeVirt und AWS bereitstellen lässt, ist für den gewählten Testfall mit Ja beantwortet. Dieselbe YAML-Datei beschreibt eine Ubuntu-VM mit HTTP-Testdienst, und der Agent hat sie auf beiden Plattformen erstellt, geprüft, aus der gespeicherten Definition neu aufgebaut und vollständig entfernt, in je drei Läufen hintereinander ohne Eingriff. Die Antwort gilt für eine VM pro Lauf und den festgelegten Testdienst. Vollständige Unterrichtsmodule und Klassensätze lagen ausserhalb des Versuchs, und die Funktionsprüfungen mit kleinen Gruppen ersetzen keinen Lastversuch.

Die zweite Forschungsfrage nach Nutzen und Aufwand von MCP beantwortet die [Bewertung der MCP-Anbindung](#58-bewertung-der-mcp-anbindung): 2,4 Punkte für den direkten Aufruf, 2,2 für MCP, und eine lesende Abfrage dauert über MCP im Median rund 1,3 Sekunden länger. Für die Verbindung zwischen Agent und Adaptern auf einem Host bringt MCP im Proof of Concept keinen Vorteil, der den Mehraufwand ausgleicht; sein Nutzen liegt beim Zugriff fremder Clients, und über diesen Weg könnte später ein Sprachmodell als Client dazukommen, ohne Teil der Entscheidungslogik zu werden. Dass die Frage mit einer Messung und nicht mit einer Annahme beantwortet wurde, ist aus meiner Sicht der Wert dieses Teils: Ohne die Umsetzung mit MCP hätte die Arbeit die Frage aus ihrem Titel nicht beantworten können.

Für den Vergleich mit dem heutigen Verfahren liefern die LernMAAS-Basisserie und die formalen Serien je drei Aufbaudauern und drei Abbauzeiten für dieselbe Referenzumgebung. Die [Gegenüberstellung](#gegenuberstellung-mit-der-ausgangsmessung) zeigt mit dem Agenten einen rund sieben Minuten kürzeren Aufbau und einen längeren Abbau, weil der Agent den Abbau auf der Plattform nachprüft. Drei Grenzen gehören zu diesem Ergebnis. Die Zeitdifferenz stammt vor allem aus der Plattform und nicht aus dem Agenten; sein Beitrag liegt beim Bedienaufwand, bei der Prüfung der Bereitschaft am Dienst und bei der Nachkontrolle des Abbaus. Die Durchlaufzeit ist keine Arbeitszeit, denn während der Bereitstellung kann die Lehrperson anderes tun; die [wirtschaftliche Betrachtung](#29-wirtschaftliche-betrachtung) kommt deshalb je nach Zählweise auf eine Amortisation von rund vier bis fünf Semestern je Maschine oder auf keine Amortisation innerhalb der Nutzungsdauer, wenn nur die aktive Bedienzeit zählt. Zudem liefen die Verfahren auf unterschiedlicher Hardware, ein Hardwareanteil der Differenz lässt sich nicht abtrennen.

Das Ergebnis ist damit eine Entscheidungsgrundlage und keine Empfehlung zur Ablösung von LernMAAS. Der Proof of Concept belegt die Machbarkeit für die Referenzumgebung und zeigt, wo der Nutzen des Agenten liegt: in einem Befehl statt mehrerer Schritte in Konsole und Oberfläche, in der geprüften Bereitschaft vor dem Unterricht, im nachgewiesenen Abbau und in der Wiederaufnahme nach Fehlern. Der stärkste Einwand gegen diese Schlussfolgerung ist zugleich ihre Grenze: Sechs Läufe mit einer VM an einem Tag und einem Dienst, der eine Zeile ausgibt, sagen nichts über 24 Maschinen mit Docker, Kubernetes und Modul-Repositories, nichts über den Betrieb über Wochen und nichts über Lehrpersonen, die nicht per SSH arbeiten wollen. Ob LernMAAS abgelöst werden soll, hängt deshalb an Erfahrungen mit Klassensätzen auf der Nachfolgeplattform und an den organisatorischen Voraussetzungen, die der folgende Abschnitt benennt.

### 6.3 Übertragbarkeit in den Produktivbetrieb


Die Projektbeschreibung verlangt neben dem Vergleich eine Beurteilung, was vom Proof of Concept in einen produktiven Betrieb übernommen werden könnte. Dieser Abschnitt beurteilt das qualitativ, entlang der Fragen, die ein Betrieb stellen würde: Auf welcher Plattform liefe der Agent, wer wäre zuständig, wie kämen Lernende an ihre Umgebungen, wo lägen die Daten, was wäre für die Sicherheit zu regeln, und welche Betriebsprozesse fehlen noch. Grundlage sind die sechs formalen Läufe, die Funktionsprüfungen, der Entwurf der Zuständigkeiten vom 23.11.2026 und die Planung der TBZ für den Ersatz der heutigen TBZ-Cloud. Eine Einschränkung gilt für alles Folgende: Aus sechs Läufen mit je einer VM lässt sich nichts über Skalierung oder Zuverlässigkeit im Unterrichtsbetrieb ableiten.

#### Zielumgebung

Der PoC lief auf `dl380-01` mit MicroK8s, KubeVirt und CDI auf einem einzelnen Knoten. Parallel dazu plant die TBZ den Ersatz der heutigen MAAS-Hardware. Nach den Offerten vom November 2026 besteht die beantragte Nachfolgeplattform aus zwei Servern mit je 96 Prozessorkernen, 768 GB Arbeitsspeicher, zwei NVMe-Datenträgern mit 3,84 TB und zwei 10/25-GbE-Anschlüssen, ergänzt um drei Arbeitsstationen für KI-Anwendungen. Die Konfiguration hat die HF-Leitung ausgewählt, die Ausgabenbewilligung steht noch aus, und bis zur Freigabe kann sich die Konfiguration ändern. Die Beschaffung selbst ist nicht Teil dieser Arbeit, sie ist aber die Plattform, auf der der Agent nach dem PoC laufen müsste.

Die Tabelle ordnet die Bestandteile des PoC danach, was bei einem Wechsel auf diese Plattform unverändert bleibt und was neu zu prüfen wäre.

| Bestandteil | Übertragbarkeit | Begründung |
| --- | --- | --- |
| Modell und JSON-Schema | Unverändert | Beschreibt die Lernumgebung ohne Bezug auf Hardware oder Cluster |
| Agent mit Zustandsführung | Unverändert | Hängt an SQLite und am Werkzeugvertrag, nicht an der Plattform |
| Werkzeugvertrag und MCP-Anbindung | Unverändert | Plattformunabhängig; die Bewertung der MCP-Anbindung gilt auch dort |
| KubeVirt-Adapter | Mit Anpassung | Setzt MicroK8s, `microk8s kubectl`, die Speicherklasse `microk8s-hostpath` und die Ausführung auf dem Clusterknoten voraus. Eine andere Kubernetes-Distribution oder Speicherklasse verlangt eine Anpassung des Speicherabschlusses |
| AWS-Adapter | Mit Anpassung | Setzt ein Konto mit dauerhaften Zugangsdaten anstelle des Learner Labs voraus; Instanztypen, Quoten und Kosten sind neu zu bewerten |
| Referenz-Lernumgebung und Modulprofile | Teilweise | Modellversion 1.0 bildet Dienste und Modul-Repositories der LernMAAS-Profile nicht ab |
| Runbook und Schulungsunterlagen | Mit Anpassung | Befehle bleiben gleich, Hostnamen, Adressen und Konfigurationsdateien ändern |

Der grösste Teil des Codes ist damit unabhängig von der Hardware: Modell, Agent und Werkzeugvertrag könnten unverändert übernommen werden. Neu zu prüfen wären in erster Linie die Speicherklasse, die Netzwerkanbindung der Gäste und der Betrieb mit mehr als einem Knoten, der im PoC bewusst ausgeschlossen war.

#### Zuständigkeiten

Für Aufbau, Übergabe und Betrieb habe ich am 23.11.2026 einen Entwurf der Zuständigkeiten nach RASCI erstellt und Kuno Vogt und Thanam Pangri zur Abstimmung vorgelegt. Er unterscheidet Informatikdienst, HF-Leitung, IT-Abteilungsleitung, ausführende Personen der Weiterbildung, Rektorat, Mittelschul- und Berufsbildungsamt sowie den Diplomanden. Die Tabelle zeigt den Stand für Aufbau, Übergabe und Betrieb, mit R für die Durchführung und A für die Gesamtverantwortung.

| Nr. | Aufgabe | Durchführung (R) | Gesamtverantwortung (A) |
| --- | --- | --- | --- |
| 6 | Netzwerk und Internetanbindung betreuen | Informatikdienst, vorerst | offen |
| 7 | Hardware installieren und Plattform aufbauen | offen, voraussichtlich HF-Leitung oder Weiterbildung | offen |
| 8 | Infrastruktur technisch prüfen und abnehmen | offen | offen |
| 9 | Über die Verwendung der Projektergebnisse entscheiden | offen | offen |
| 10 | PoC und Betriebsunterlagen übergeben | Diplomand | offen |
| 13 | Lernumgebungen erstellen, zurücksetzen und löschen | offen | offen |
| 14 | Support und Störungsbearbeitung sicherstellen | offen | offen |
| 15 | Plattform warten, aktualisieren und überwachen | offen | offen |
| 16 | Plattformzugänge und Berechtigungen verwalten | offen | offen |
| 17 | Sicherung und Wiederherstellung sicherstellen | offen | offen |
| 18 | Laufende Kosten und Budget verantworten | offen | offen |
| 19 | Hardwaredefekte, Garantie und Ersatz bearbeiten | offen | offen |
| 20 | Weiterentwicklung und Dokumentation pflegen | offen | offen |

Zum Zeitpunkt der Abgabe ist für keine einzige Betriebsaufgabe bestimmt, wer sie durchführt oder verantwortet. Dieselbe Klärung der Aufgaben, Kompetenzen und Verantwortlichkeiten rund um TBZ-Cloud, Netzwerk und Firewall wird auch im Vorhaben zum Ersatz der TBZ-Cloud als offener Punkt geführt. Das ist kein Befund über den PoC, aber die wichtigste organisatorische Voraussetzung für eine Übernahme: Ohne eine benannte Rolle für Bedienung, Support und Pflege des Codes bleibt die Lösung ein Versuch, so gut sie technisch auch funktioniert. Der Entwurf bleibt als Grundlage für diesen Entscheid bestehen.

#### Netzwerk und Zugriff

Die Versuche liefen im VLAN 21 des HF-Labors, VLAN 22 ist für die Diplomarbeit reserviert und noch nicht genutzt. Der Fernzugriff erfolgt über WireGuard und SSH mit Schlüssel, der Testdienst ist über NodePort aus dem Verwaltungsnetz erreichbar. Das reicht für den automatisierten Nachweis, aber nicht für eine Klasse, die von ihren Laptops auf die Lernumgebungen zugreift. Im Vorhaben zum Ersatz der TBZ-Cloud ist vorgesehen, das HF-Labor in getrennte VLANs zu gliedern, die Netzwerkdokumentation nachzuführen, das Netzwerk mit externer Unterstützung neu zu gestalten und je Cloud-Umgebung eine eigene öffentliche IPv4-Adresse zu verwenden, damit Port-Weiterleitungen entfallen.

Für einen produktiven Betrieb sind offen:

- Der Umzug nach VLAN 22 oder in das neu gestaltete Netz mit angepassten Adressen und erneuter Prüfung von MicroK8s und Fernzugriff.
- Die Erreichbarkeit der Lernumgebungen für Lernende. Der produktionsnahe Weg über Multus mit einer Adresse im Labornetz wurde im PoC bewusst nicht umgesetzt, weil er Eingriffe in die Netzwerkkonfiguration des Systems verlangt, das den Fernzugriff trägt.
- Die Abgrenzung zwischen Netzwerkbetrieb durch den Informatikdienst und Plattformbetrieb, einschliesslich der Eskalation bei Störungen.

#### Speicher

Die Speicherklasse `microk8s-hostpath` bindet die Daten einer VM an einen Knoten. Deshalb prüft der Adapter beim Abbau PV, PVC, Reclaim Policy und das lokale Datenverzeichnis und muss dafür auf dem Clusterknoten selbst laufen. Mit zwei Servern wäre entweder ein verteilter Speicher oder eine feste Zuordnung jeder Lernumgebung zu einem Knoten nötig. Beides verändert den Speicherabschluss und müsste neu geprüft werden. Sicherung und Wiederherstellung der Zustandsdatei, der Konfiguration und allfälliger VM-Daten sind im PoC nicht vorgesehen, weil eine Lernumgebung jederzeit aus ihrer Definition neu erstellt werden kann.

#### Sicherheit und Berechtigungen

Der PoC enthält bereits Vorkehrungen, die sich in einen Betrieb übernehmen lassen. Beide Adapter richten die VM mit gesperrter Passwortanmeldung und öffentlichem SSH-Schlüssel ein. Der AWS-Adapter verlangt IMDSv2, öffnet HTTP und SSH nur für die Quelladresse des Agentenhosts als `/32` und prüft über STS, dass er im erwarteten Konto arbeitet. Der KubeVirt-Adapter ruft `kubectl` als Argumentliste ohne Shell-Auswertung auf und hält keine Clusterzugangsdaten in der Konfiguration. Modell und Konfiguration gehen durch einen strikten YAML-Lader, der MCP-Statusserver öffnet die Zustandsdatei nur lesend, und Zugangsdaten, private Schlüssel und lokale Konfigurationen liegen ausserhalb des Repositorys.

Offen für einen Betrieb sind:

- Vergabe, Freigabe und Entzug von Zugängen und Schlüsseln für Bedienpersonen und Lernende. Im PoC gibt es ein Schlüsselpaar und eine berechtigte lokale Benutzerumgebung.
- Rollen und Rechte auf dem Cluster. Der Agent arbeitet mit den Rechten der lokalen Benutzerumgebung; eine eigene Rolle mit minimalen Rechten für den Namespace `diplomarbeit-agent` gibt es nicht.
- Ein AWS-Konto mit dauerhaften, rotierbaren Zugangsdaten anstelle der temporären Learner-Lab-Zugangsdaten.
- Schutz der Zustandsdatei. Sie ist für den lokalen Betrieb vorgesehen und nicht für mehrere gleichzeitig schreibende Hosts.
- Netzwerktrennung der Lernumgebungen untereinander, sobald Klassen gleichzeitig arbeiten.

#### Betriebsprozesse

Monitoring, Updates von MicroK8s, KubeVirt und den Python-Abhängigkeiten, Support, Störungsbearbeitung und Kosten haben im PoC keine Lösung und im Entwurf der Zuständigkeiten keine Rolle. Die Statusabfrage des Agenten und der lesende MCP-Server zeigen den Zustand einzelner Läufe, ein Monitoring der Plattform sind sie nicht. Wer den Code später pflegt, ist nicht bestimmt, und die Pflege wird durch die Komplexität einzelner Funktionen und den fehlenden Linter in der Pipeline erschwert, beides Punkte aus dem Expertenreview vom 01.12.2026.

#### Grenzen des Einzel-VM-Versuchs

Alle Aussagen dieses Abschnitts stützen sich auf Läufe mit einer VM und auf Funktionsprüfungen mit kleinen Gruppen. Die Tabelle nennt die Grenzen des Versuchs und was sie für eine Übernahme bedeuten.

| Grenze | Auswirkung auf eine Übernahme |
| --- | --- |
| Je drei formale Läufe pro Plattform mit einer VM | Keine Aussage über Zuverlässigkeit über Wochen oder über Klassensätze |
| Obergrenze von 30 Läufen je Zustandsdatei, keine nachgewiesene Kapazität | Die tragfähige Zahl gleichzeitiger Lernumgebungen pro Host ist nicht gemessen |
| Reset und Abbau von Gruppen laufen nacheinander | Der Abbau grosser Gruppen dauert entsprechend lange |
| Learner Lab mit höchstens neun laufenden Instanzen | Klassensätze auf AWS wurden nicht geprüft |
| Modellversion 1.0 ohne Dienste und Modul-Repositories | Vollständige Unterrichtsmodule sind nicht abgebildet |
| Ein Knoten, lokaler Speicher, NodePort | Mehrknotenbetrieb, verteilter Speicher und Gastnetz sind nicht erprobt |

Der PoC zeigt, dass eine Lernumgebung aus einer Definition auf zwei Plattformen erstellt, zurückgesetzt und vollständig abgebaut werden kann. Bevor technische Anpassungen sinnvoll sind, müssen aber drei Dinge entschieden sein: wer zuständig ist, in welchem Netz die Plattform steht und wie der Speicher aufgebaut wird.

#### Beurteilung durch die Experten

Diese Beurteilung wird den Experten am dritten Review vorgestellt. Ihre Rückmeldungen und die offenen Entscheide werden hier und im Reviewabschnitt zu Sprint 3 festgehalten.

### 6.4 Ausblick

Die Projektbeschreibung nennt als Ausblick weitere Lernumgebungen, eine zweite Public-Cloud-Plattform, einen Mehrknoten-Cluster, eine benutzerfreundliche Bedienoberfläche und die optionale sprachmodellgestützte Eingabe. Dazu kommen die offenen Punkte aus der Übertragbarkeit, die Befunde aus den Versuchen und die zurückgestellten Vorschläge aus der Schulung. Ich ordne sie nach dem, was zuerst entschieden werden muss, weil eine technische Erweiterung ohne Entscheid über Betrieb und Plattform ins Leere liefe.

**Zuerst zu entscheiden**

Vier Entscheide liegen bei der TBZ und nicht beim Code. Ohne sie bleibt jede der folgenden Erweiterungen ein weiterer Versuch.

1. **Verwendung der Ergebnisse und Zuständigkeiten.** Der Entwurf der [Zuständigkeiten](#zustandigkeiten) nach RASCI weist zum Zeitpunkt der Abgabe für keine Betriebsaufgabe eine Durchführung oder Verantwortung aus. Der erste Schritt ist der Entscheid, ob der Agent überhaupt weiterverfolgt wird, und wenn ja, wer ihn bedient, wer den Support leistet und wer den Code pflegt.
2. **Zielnetz.** Offen ist, ob die Plattform nach VLAN 22 oder in das neu gestaltete Netz des HF-Labors umzieht und wie Lernende ihre Umgebungen erreichen. Der produktionsnahe Weg über Multus mit einer Adresse im Labornetz war im Proof of Concept bewusst ausgeschlossen und setzt Eingriffe in die Netzwerkkonfiguration voraus, die im Kapitel [Netzwerk und Zugriff](#netzwerk-und-zugriff) beschrieben sind.
3. **Speicher.** Mit zwei Servern braucht es entweder einen verteilten Speicher oder eine feste Zuordnung jeder Lernumgebung zu einem Knoten. Beides verändert den Speicherabschluss des KubeVirt-Adapters und muss neu geprüft werden, wie das Kapitel [Speicher](#speicher) ausführt.
4. **Cloud-Konto.** Für einen Betrieb auf AWS ist ein reguläres Konto mit dauerhaften, rotierbaren Zugangsdaten anstelle des Learner Labs nötig, oder die TBZ verzichtet im Betrieb auf die Cloud-Plattform und behält sie als Ausweichplattform für Spitzen oder Fernunterricht. Kostenrahmen und Instanztypen sind in der wirtschaftlichen Betrachtung abgeschätzt.

**Danach auf der Nachfolgeplattform zu prüfen**

Sobald diese Entscheide stehen, lassen sich die Grenzen des Einzel-VM-Versuchs mit Messungen schliessen.

- Ein Lastversuch mit einer ganzen Klasse von rund 24 Maschinen auf der Nachfolgeplattform, mit denselben Start- und Endkriterien wie in dieser Arbeit. Er liefert, was heute fehlt: die Durchlaufzeit bei Gruppen, die Auslastung der Hosts, eine Grundlage für die Obergrenze von 30 Läufen je Zustandsdatei und erste Daten zum Stromverbrauch, ohne die eine Aussage zur Nachhaltigkeit nicht möglich ist.
- Ein Mehrknoten-Cluster, entweder mit den vier adressierten Terra-Rechnern als Vorversuch oder direkt mit den zwei Servern der Nachfolgeplattform, mit einer anderen Speicherklasse, einer eigenen Rolle mit minimalen Rechten für den Namespace des Agenten und einer Netztrennung der Lernumgebungen untereinander.
- Ein Vergleich derselben Referenzumgebung mit einer Umsetzung in Terraform oder OpenTofu, der in dieser Arbeit fehlt und den [ADR-005](#adr-005-eigener-regelbasierter-agent-statt-terraform-opentofu-oder-lerncloud) als offen benennt. Die Definition bleibt plattformneutral, ein solches Werkzeug könnte dieselbe YAML-Datei lesen.

**Am Agenten und am Modell**

Diese Punkte sind kleine bis mittlere Änderungen am Code, die nach dem Scope-Freeze zurückgestellt wurden.

- Eine Diagnoseausgabe für den Befund `resource_conflict`: Der Adapter soll Ausnahme und Ort auf stderr ausgeben, damit sich der Fall aus der [Funktionsprüfung des AWS-Agenten](#aws-reset-und-wiederaufnahme) mit einem weiteren Gruppenlauf reproduzieren und einordnen lässt. Das ist die kleinste und zugleich wichtigste Änderung, weil die Aussage «ohne manuelle Korrektur» für Gruppen auf AWS erst damit vollständig geprüft werden kann.
- Eine Modellversion 2.0, die Dienste wie NFS, Samba, Docker und Kubernetes sowie die Modul-Repositories der LernMAAS-Profile abbildet. Erst damit lassen sich die weiteren Lernumgebungen aus der Projektbeschreibung beschreiben; dazu gehört der zurückgestellte Vorschlag aus der Schulung, die Definitionen der Module zentral bereitzustellen.
- Grössere Instanztypen auf AWS für die Profile über 2 GiB Arbeitsspeicher, mit dem Kostenrahmen aus der wirtschaftlichen Betrachtung, sowie ein paralleler Abbau von Gruppen, der heute nacheinander läuft.
- Die übrigen zurückgestellten Vorschläge aus dem [Schulungsfeedback](#schulung-und-feedbackruckfluss): eine benannte Option für die Definition auf der Kommandozeile, eine Logdatei für unterbrochene Aufträge und der Betriebsort der Schulungsseite.

**Langfristige Erweiterungen aus der Projektbeschreibung**

- Eine zweite Public-Cloud-Plattform kommt als weiterer Adapter mit demselben Werkzeugvertrag hinzu. Die Bewertung der Erweiterbarkeit zeigt, was dafür zuerst zu bereinigen wäre: Die Plattformnamen sind im Agenten an mehreren Stellen fest eingetragen, und der Vertrag enthält ein Statusformat je Plattform.
- Eine Bedienoberfläche kann auf dem Befehlsbaukasten der Schulungsseite aufbauen, der heute Befehle zusammensetzt, aber keinen Agenten bedient. Zustand und Entscheide bleiben beim Agenten, die Oberfläche ruft ihn auf.
- Die sprachmodellgestützte Eingabe hat mit dem lesenden Statusserver bereits einen Ansatzpunkt. Ein Sprachmodell käme als MCP-Client dazu, der Aufträge formuliert und den Zustand abfragt, während der Agent regelbasiert bleibt.

### 6.5 Reflexion

#### Vorgehen

Ich habe die Arbeit in drei Sprints mit Review und Retrospektive geführt, die Aufgaben als Issues mit Akzeptanzkriterien im Projektboard verwaltet und in kleinen Commits gearbeitet, wie in der Semesterarbeit 5. Neu war für mich, dass ein Messkonzept mit gleichen Start- und Endkriterien vor der Umsetzung stand und die Gewichte für die MCP-Bewertung vor der Messung festgelegt waren. Beides hat verhindert, dass ich die Kriterien nach dem Ergebnis zurechtgelegt habe, und beides hat die Auswertung am Schluss einfach gemacht, weil die Messwerkzeuge von Anfang an die richtigen Grössen erfasst haben. Für Code, Tests, Auswertungen und Texte habe ich Claude Code und ChatGPT eingesetzt, wie im Kapitel [Hilfsmittel](#hilfsmittel) beschrieben; die Läufe, die Entscheide und die Prüfung jeder Änderung lagen bei mir.

#### Was gut funktioniert hat

Die Entscheidung, den Lebenszyklus auf KubeVirt zuerst vollständig zu bauen und AWS danach über denselben Vertrag anzubinden, hat sich bewährt, weil der Agent beim zweiten Adapter nicht mehr angefasst werden musste. Die automatisierten Tests mit nachgestellter Plattform haben die Umbauten nach dem zweiten Review abgesichert, als Befehle, Ausgaben und Statusdarstellung geändert wurden. Als sich die erste LernMAAS-Serie wegen uneinheitlicher manueller Schritte als Vergleichsbasis nicht eignete, habe ich sie wiederholt statt die Werte zu rechtfertigen; die Wiederholungsserie mit drei eng beieinander liegenden Läufen ist dadurch belastbar geworden. Der Scope-Freeze am 04.12.2026 hat gehalten, obwohl das Schulungsfeedback und ein offener Befund Anlass zu Änderungen gegeben hätten. Die Schulung mit Kontrollfragen hat mir zudem gezeigt, wie eine Lehrperson die Bedienung tatsächlich erlebt, was keine Funktionsprüfung ersetzt.

#### Was ich anders machen würde

Die wichtigste Lehre betrifft die Priorisierung vor dem Freeze. In den zwei Wochen vor dem 04.12.2026 habe ich einen grossen Teil der Zeit in Gruppen mit `--count`, paralleles Erstellen auf beiden Plattformen und die Fortsetzung unterbrochener Gruppenaufträge gesteckt, während die formalen Serien, der Vergleich und die MCP-Bewertung noch offen waren. An keiner dieser Funktionen hängt ein Erfolgskriterium. Ein Teil davon war Reviewnacharbeit, aber ich hätte die Serien zuerst fahren und die Gruppenfunktionen danach bauen sollen. Dasselbe gilt für die Schulung: Sie wurde nach dem zweiten Review von einer optionalen Einführung zu einem verbindlichen Teil mit Feedbackauswertung, und ich habe den Mehraufwand nicht neu geschätzt, obwohl die Planung genau dafür Story Points vorsieht.

Drei weitere Punkte würde ich früher regeln. Ich habe die Stunden nicht erfasst, deshalb beruht die wirtschaftliche Betrachtung auf einer rückblickenden Schätzung statt auf Messwerten. Die Adapter verwerfen die Fehlertexte der Plattformen, deshalb liess sich der einmalige `resource_conflict` nicht eingrenzen; eine Diagnoseausgabe hätte am Anfang wenig gekostet. Und ich habe die Bedienhandlungen in der LernMAAS-Basisserie nicht einzeln gezählt, sodass der Vergleich der manuellen Eingriffe auf dem Lernlauf beruht. In der Zusammenarbeit mit den Experten habe ich im ersten Sprint zu wenig informiert; die wöchentlichen 1:1-Sitzungen haben das danach aufgefangen, aber der Entwurf der Zuständigkeiten kam mit dem 23.11.2026 spät, und entsprechend offen ist er zur Abgabe geblieben.

#### Was ich mitnehme

Fachlich habe ich gelernt, dass der schwierige Teil einer solchen Bereitstellung nicht der Aufruf der Plattform ist, sondern die Zustandsführung: zu wissen, was schon entstanden ist, einen Abbruch fortsetzen zu können und beim Abbau nachzuprüfen, dass nichts stehen geblieben ist. Methodisch habe ich gelernt, eine Zahl erst dann zu nennen, wenn klar ist, was sie misst; die rund sieben Minuten Differenz zu LernMAAS sind Durchlaufzeit und nicht Arbeitszeit, und der grösste Teil davon gehört der Plattform und nicht meinem Agenten. Das ehrlich zu schreiben war mir wichtiger, als das Ergebnis grösser aussehen zu lassen, und es ist auch der Grund, weshalb die MCP-Bewertung gegen MCP ausfallen durfte.

Zur Arbeit mit KI-Werkzeugen nehme ich mit, dass sie Entwürfe für Code, Tests und Texte schnell liefern, die Verantwortung für jeden Entscheid und jede übernommene Zeile aber bei mir bleibt, und dass ich diese Prüfung gegen Anforderungen und Tests nicht abkürzen darf. Die Frage, wie viel ich ohne diese Werkzeuge so geschrieben hätte, ist berechtigt, und die Antwort ist, dass ich ohne sie weniger gebaut und mehr Zeit mit Syntax als mit Entscheiden verbracht hätte. Zuletzt habe ich gesehen, dass in einem Betrieb wie der TBZ die technische Machbarkeit die kleinere Hürde ist. Der Agent funktioniert; ob er je eine Klasse bedient, entscheidet sich an Zuständigkeiten, Netz und Speicher, und das sind Fragen, die ich mit Code nicht beantworten kann.

## Verzeichnisse

### Glossar

| Begriff | Bedeutung |
| --- | --- |
| ADR | Architectural Decision Record; hält Kontext, Entscheid, Alternativen und Folgen einer Architekturentscheidung fest |
| Agent | In dieser Arbeit ein Programm, das Operationen anhand festgelegter Regeln und gespeicherter Zustände steuert |
| CDI | Containerized Data Importer; unterstützt unter anderem den Import eines VM-Abbilds in den Kubernetes-Speicher |
| cloud-init | Erstkonfiguration einer Maschine beim ersten Start, beispielsweise für SSH-Schlüssel und Dienststart |
| DataVolume | Von CDI verwendetes Objekt zur Verwaltung der Befüllung eines Volumes |
| KubeVirt | Kubernetes-Erweiterung für den Betrieb virtueller Maschinen als Kubernetes-Ressourcen |
| Laufkennung | Name einer Lernumgebung im Agenten; bleibt für Erstellung, Statusprüfung, Reset und Abbau gleich. In der CLI mit `--name` angegeben und in der Zeile `Maschine` angezeigt |
| LernMAAS | TBZ-Umsetzung von Lernumgebungen mit MAAS, Modulprofilen und Hilfsskripten |
| MAAS | Metal as a Service; Grundlage der heutigen Maschinenverwaltung und Bereitstellung |
| MCP | Model Context Protocol; verbindet den Agenten mit dem lokal gestarteten Plattformadapter |
| Modell-Snapshot | Unveränderte Kopie der für einen Lauf verwendeten fachlichen Definition |
| NodePort | Kubernetes-Service, der einen Dienst über einen Port auf dem Knoten erreichbar macht |
| Operationskennung | Kennung eines einzelnen Auftrags; der Agent erzeugt sie selbst, angegeben wird sie nur zur Fortsetzung eines unterbrochenen Auftrags. Die Aufträge einer Gruppe teilen eine Kennung mit der Nummer der Maschine als Endung |
| Provider | Python-Code eines Adapters, der die Plattformaufrufe ausführt; der Adapter ist der MCP-Prozess um diesen Code |
| PV und PVC | PersistentVolume als clusterweite Speicherressource und PersistentVolumeClaim als Speicheranforderung im Namespace |
| Readiness | Geprüfte Nutzbarkeit: VM läuft, HTTP-Status und Antwortinhalt entsprechen der Definition |
| Reset | Vollständiger Abbau und Neuerstellung aus derselben gespeicherten Definition |
| Story Point | Relative Schätzgrösse für Aufwand, Komplexität und Unsicherheit |
| Teardown | Abbau aller laufbezogenen Ressourcen bis zum festgelegten Endzustand |
| Velocity | In einem Sprint tatsächlich abgeschlossene Story Points; keine feste Umrechnung in Stunden |

### Quellenverzeichnis

Alle Quellen habe ich im Verlauf der drei Sprints für die Recherche, für Entscheide oder als Referenz für Umsetzungsdetails verwendet. Der Abruf ist auf den Monat genau angegeben und bezieht sich auf den Sprint, in dem ich die Quelle zuerst herangezogen habe. Bei Quellen, die ich im Text bisher nicht verlinkt hatte, steht der Monat, in dem ich sie für dieses Verzeichnis nachgeprüft habe. Alle Adressen habe ich im Dezember 2026 nochmals aufgerufen. Interne Unterlagen ohne öffentliche Adresse nenne ich mit ihrem Ablageort. Der Einsatz von Werkzeugen ist nicht Teil dieses Verzeichnisses, er ist unter [Hilfsmittel](#hilfsmittel) beschrieben.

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
| Kubernetes Documentation: Service | <https://kubernetes.io/docs/concepts/services-networking/service/> | Service vom Typ NodePort für die Erreichbarkeit des Testdiensts, siehe [ADR-002](#adr-002-nodeport-fur-die-erreichbarkeit-des-testdienstes) | Dezember 2026 |
| Kubernetes Documentation: Command line tool (kubectl) | <https://kubernetes.io/docs/reference/kubectl/> | Aufrufe des KubeVirt-Adapters über `microk8s kubectl`, siehe [ADR-006](#adr-006-kubectl-als-unterprozess-statt-kubernetes-api-bibliothek) | Dezember 2026 |
| Canonical, MicroK8s Documentation: Addon Hostpath Storage | <https://canonical.com/microk8s/docs/addon-hostpath-storage> | Speicherklasse `microk8s-hostpath`, Bindung der Datenträger an den Knoten und Datenpfad, siehe [ADR-003](#adr-003-microk8s-hostpath-als-speicherklasse) | Dezember 2026 |
| Canonical, Hostpath Provisioner, Quelltext `hostpath-provisioner.go` | <https://github.com/canonical/hostpath-provisioner/blob/master/hostpath-provisioner.go> | Bildung der lokalen Datenpfade und Bereinigung beim Löschen, Grundlage der Speicherprüfung des Adapters | Oktober 2026 |
| KubeVirt User Guide: Lifecycle | <https://kubevirt.io/user-guide/user_workloads/lifecycle/> | VirtualMachine und VirtualMachineInstance, Start und Stopp | Dezember 2026 |
| KubeVirt User Guide: virtctl | <https://kubevirt.io/user-guide/user_workloads/virtctl_client_tool/> | Kommandozeilenwerkzeug der Plattform; `virtctl port-forward` als verworfene Alternative in ADR-002 | Dezember 2026 |
| KubeVirt User Guide: Containerized Data Importer | <https://kubevirt.io/user-guide/storage/containerized_data_importer/> | DataVolume als Datenträger der VM und Import des Cloud-Abbilds | Dezember 2026 |
| KubeVirt, Containerized Data Importer, Quelltext `pkg/controller/util.go` | <https://github.com/kubevirt/containerized-data-importer/blob/main/pkg/controller/util.go> | Anlage der Scratch-PVC und Rückgriff auf die Speicherklasse des Ziel-PVC | Oktober 2026 |
| Multus CNI | <https://github.com/k8snetworkplumbingwg/multus-cni> | Verworfene Alternative mit Netzwerkbrücke in ADR-002, im Ausblick als produktionsnaher Weg genannt | Dezember 2026 |
| cloud-init Documentation | <https://docs.cloud-init.io/en/latest/> | Erstkonfiguration mit Benutzer, SSH-Schlüssel, gesperrter Passwortanmeldung und Dienststart auf allen drei Plattformen | Dezember 2026 |
| Canonical, Ubuntu Cloud Images: Noble (24.04 LTS) | <https://cloud-images.ubuntu.com/noble/> | Cloud-Abbild der KubeVirt-Maschinen, Build 20260911 | Dezember 2026 |
| Netplan Documentation: YAML configuration | <https://netplan.readthedocs.io/en/stable/netplan-yaml/> | DHCP-Client-Kennung beim networkd-Backend und statische Adressen der Steuerknoten | Oktober 2026 |
| Canonical, MAAS Documentation | <https://canonical.com/maas/docs/stable/> | Begriffe und Ablauf der Bereitstellung mit MAAS: Resource Pool, Maschinenzustände, Deploy | Dezember 2026 |
| mc-b, LernMAAS | <https://github.com/mc-b/lernmaas> | Profilstruktur, `config.yaml` und Hilfsskripte; Repository-Commit, installiertes `createvms` und Konfigurationsdatei sind gesichert, siehe [LernMAAS-Vorversuch](#lernmaas-vorversuch) | September 2026 |
| mc-b, LernCloud | <https://github.com/mc-b/lerncloud> | Bestehende Erstkonfiguration und Dienste; verworfene Alternative in [ADR-005](#adr-005-eigener-regelbasierter-agent-statt-terraform-opentofu-oder-lerncloud) | September 2026 |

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
| AWS Academy Learner Lab, Readme vom 24.06.2025 | <https://awsacademy.instructure.com/courses/182558/modules/items/18005637>, Zugang nur mit Lab-Konto | Lab-Bedingungen zu Regionen, Instanztypen, Speicher, Sitzungen und Guthaben, siehe [Auswahl der Public-Cloud-Plattform](#36-auswahl-der-public-cloud-plattform) | Oktober 2026 |
| Schweizerische Nationalbank, SNB data portal | <https://data.snb.ch/en> | Monatsmittel August 2026, CHF 0,8078 je USD, als historische Umrechnungsbasis | Oktober 2026 |

**MCP und Python.** Protokollspezifikation, SDK und Bibliotheken, aus denen Agent und Adapter bestehen, sowie die geprüften Alternativen.

| Quelle | URL oder Ablage | Verwendung | Abruf |
| --- | --- | --- | --- |
| Model Context Protocol, Specification 2025-06-18: Transports | <https://modelcontextprotocol.io/specification/2025-06-18/basic/transports> | Transportgrundlage des Architekturentwurfs: stdio, stdout nur für Protokollnachrichten | September 2026 |
| Model Context Protocol, Specification 2026-07-28: Transports | <https://modelcontextprotocol.io/specification/2026-07-28/basic/transports> | Im Durchstich ausgehandelte Protokollversion, stdio-Bindung unverändert | Dezember 2026 |
| MCP Python SDK, Version 2.3.0 | <https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0> | Client- und Server-Anbindung, stdio-Transport und strukturierte Werkzeugantworten | Oktober 2026 |
| PyYAML 6.0.3, Documentation | <https://pyyaml.org/wiki/PyYAMLDocumentation> | YAML-Lader für Modell und Konfiguration, Grundlage der strikten Prüfung mehrdeutiger Eingaben | September 2026 |
| jsonschema 4.26.0: Schema Validation | <https://python-jsonschema.readthedocs.io/en/stable/validate/> | `Draft202012Validator` und explizite Formatprüfung | September 2026 |
| JSON Schema, Draft 2020-12 | <https://json-schema.org/draft/2020-12> | Schemasprache von `lernumgebung-v1.schema.json` | September 2026 |
| AnyIO 4.15.1, Documentation | <https://anyio.readthedocs.io/en/stable/> | Asynchrone Laufzeitbibliothek des MCP-SDK, in `requirements.txt` festgeschrieben | Oktober 2026 |
| Python Documentation: sqlite3 | <https://docs.python.org/3/library/sqlite3.html> | Zustandsspeicher des Agenten mit Transaktionen und `PRAGMA user_version`, siehe [ADR-007](#adr-007-sqlite-als-zustandsspeicher-des-agenten) | Oktober 2026 |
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
| Eigene Netzwerkaufnahme, Efekan Demirci | Zusammenfassung unter [Zugang und Netzwerk](#312-zugang-und-netzwerk) | Zuordnung der Geräte, Adressvergabe, aktuelles VLAN und reserviertes Ausweichnetz | Oktober 2026 |
| Systemaufnahmen von `dl380-01`, `kvcontrol` und Cluster | [Nachweise und Aussagegrenzen](#nachweise-und-aussagegrenzen) | Ausgangszustand der übernommenen Plattform | September 2026 |
| MAAS-Ereignistabellen der fünf Rack-Controller | [Auswertung](nachweise/maas-deployments-20261211.md) | Zahl der Bereitstellungen je Semester für die wirtschaftliche Betrachtung | Dezember 2026 |
| Interne Unterlagen zum TBZ-Cloud-Zugang und Reservationsliste | TBZ, intern, nicht veröffentlicht | IST-Analyse der heutigen Bereitstellung, in eigenen Worten eingeordnet | September 2026 |
| Offerten für die Nachfolgehardware, November 2026 | TBZ, intern, nicht veröffentlicht | Zielumgebung der Übertragbarkeit, ohne Beträge und Lieferanten | Dezember 2026 |
| Eigene Board- und Milestone-Screenshots, Meetingübersicht | Abbildungen im Kapitel Projektmanagement | Statusspalten, Sprintzuordnung, Issue-Zahlen und Reviewtermine | September bis Dezember 2026 |
| Rückmeldungen der Experten und Teilnehmenden zur Schulung | [Schulung und Feedbackrückfluss](#schulung-und-feedbackruckfluss) | Schulungsfeedback und daraus abgeleitete Änderungen | Dezember 2026 |
| Rohprotokolle und Laufordner der Messserien | [Nachweise und Aussagegrenzen](#nachweise-und-aussagegrenzen) | Messwerte, Zeiten und Prüfsummen aller Serien | September bis Dezember 2026 |

Die Rohprotokolle sind eigene Erhebungen. Zugangsdaten, private VPN-Konfigurationen, Beträge und Lieferanten werden nicht veröffentlicht.

### Nachweise und Aussagegrenzen

Die Rohprotokolle und verwendeten Eingaben bleiben in den ursprünglichen Laufordnern erhalten. Die Versuchskapitel verlinken die für ihre Ergebnisse massgeblichen Dateien, die Übersicht ordnet sie zu:

| Nachweis | Inhalt und Verwendung |
| --- | --- |
| [KubeVirt-Referenzlauf](#kubevirt-referenzlauf) | Manifest, HTTP, SSH, Ressourceninventar und Storage-Nachkontrolle für die lokale Machbarkeit |
| [Lokaler Agentenlebenszyklus](#55-funktionsprufung-des-lokalen-agenten) | Automatisierte Codeprüfungen und beobachtete Funktionsabläufe |
| [Formale PoC-Serien](#57-formale-poc-serien) | Je drei Läufe auf KubeVirt und AWS mit Ergebnis, Zeiten, Laufangaben und Prüfsummen; vollständige Laufordner ausserhalb des Repositorys |
| [LernMAAS-Vorversuch](#lernmaas-vorversuch) | Vorbereitung der gemeinsamen Referenz; abweichende Eingabe und Messgrenzen im Versuchskapitel beschrieben |
| [LernMAAS-Basisserie](#lernmaas-basisserie) | Drei Läufe vom 06.12.2026 mit Zeitmarken, Protokollen und MAAS-Inventaren; vollständige Laufordner ausserhalb des Repositorys, Belege der ersten Serie vom 07.10.2026 weiterhin im Repository |
| [AWS-Smoke-Test](#aws-smoke-test) | EC2-Aufbau, HTTP, SSH und API-Abbauprüfung; S3-Transfer-Bucket nach dem Download gelöscht |
| [AWS-Agentenlauf](#56-funktionsprufung-des-aws-agenten), [Terminalauszüge](nachweise/aws-agent-durchstich.txt) | create, status, HTTP-Bereitschaft, delete und direkte regionale AWS-Nachkontrolle |
| [AWS-Reset und Wiederaufnahme](#aws-reset-und-wiederaufnahme), [Terminalauszüge](nachweise/aws-agent-reset.txt) | Reset, Fortsetzung nach Ctrl+C, Wiederholung derselben Operationskennung und Abbauprüfung anhand der IDs |
| [Bereitschaftsprüfung auf beiden Plattformen](#bereitschaftsprufung-auf-beiden-plattformen) | Vier Fälle an je einer laufenden Maschine auf KubeVirt und AWS mit je einer Ergebnisdatei; Prüfwerkzeug und vollständige Ordner der Durchgänge ausserhalb des Repositorys |
| [Bewertung der MCP-Anbindung](#58-bewertung-der-mcp-anbindung), [Ergebnis](messungen/laeufe/mcp-vergleich-20261207/ergebnis.json), [Messwerkzeug](messungen/laeufe/mcp-vergleich-20261207/mcp-vergleich.py) | Zehn lesende Abfragen pro Weg auf `dl380-01` mit allen Einzelwerten; eine Abfrage auf einem Host, kein Betrieb des Agenten mit direkten Aufrufen |
| [AWS-Budget](#363-budgetwarnungen-und-kostenstand) | CSV-Export und Warnschwellen; historische Erfassungsnotiz bleibt unverändert |
| [LernMAAS-Lernlauf](nachweise/lernlauf-lernmaas-00-20260916.txt), [mess01](messungen/messprotokoll-mess01.txt), [parallel01](messungen/messprotokoll-parallel01.txt) | Frühe Ablaufanalyse; Einordnung der unvollständigen Mess- und Abbaudaten in der [Ausgangsaufnahme](#35-ausgangsaufnahme-des-heutigen-verfahrens) |
| [Erster KubeVirt-Versuch](nachweise/nachweis-testvm-20260914.txt), [damaliges Manifest](nachweise/testvm.yaml), [frühe Cloud-init-Vorlage](messungen/cloud-init-messlauf.yaml) | Historische Vorbereitung; das bearbeitete Manifest und die frühe Vorlage sind keine unveränderten Definitionen der späteren Serie |
| [DL380](nachweise/recon-dl380-01-20260914.txt), [kvcontrol](nachweise/recon-kvcontrol-20260914.txt) | Systemaufnahme |
| [Kubernetes](nachweise/recon-k8s-20260914.txt), [Details](nachweise/recon-detail-20260914.txt), [Cluster](nachweise/recon-cluster-20260914.txt) | Ausgangszustand der übernommenen Plattform |

Eine tatsächlich ausgelöste Budgetwarnung wurde nicht getestet. Die später bestätigte Bucket-Löschung wird von den im Smoke-Test gespeicherten API-Prüfungen unterschieden. Die historische Budgetnotiz enthält entsprechend noch den damaligen Stand der Prüfung.

### Abbildungsverzeichnis

| Nr. | Abbildung | Stand |
| --- | --- | --- |
| 1 | [Projektorganisation und Berichtswege](#abb-01) | Vorhanden |
| 2 | [Milestone-Übersicht der drei Sprints](#abb-02) | Sprintgliederung |
| 3 | [Project Board mit Aufgaben im Backlog](#abb-03) | Aufgabenübersicht |
| 4 | [Erfolgreicher Lauf des Dokumentationsworkflows mit den Jobs build und deploy](#abb-04) | Lauf nach dem Commit der Abbildungen |
| 5 | [Risikomatrix mit Stand der elf Risiken](#abb-05) | Bewertung nach der Risikotabelle, R03 eingetreten, R04 seit der ersten Bewertung gesunken |
| 6 | [Sprint 1 mit allen User Stories offen](#abb-06) | Planungsansicht |
| 7 | [Zeitplan der User Stories für Sprint 1 mit anschliessendem Review](#abb-07) | Planung |
| 8 | [Project Board mit Bearbeitungsstand und US16 in Bearbeitung](#abb-08) | Bearbeitungsstand vor dem Review |
| 9 | [Milestone Sprint 1 mit offener US16](#abb-09) | Bearbeitungsstand vor dem Review |
| 10 | [Starfish-Retrospektive zu Sprint 1](#abb-10) | Eigene Rückschau und Verbesserungen |
| 11 | [Milestone Sprint 2 mit offenen und vorgezogenen Stories](#abb-11) | Grundlage für die Sprintplanung |
| 12 | [Ursprüngliche Zeitplanung für Sprint 2 und Review](#abb-12) | Plantermine der verbleibenden Aufgaben |
| 13 | [Starfish-Retrospektive zu Sprint 2](#abb-13) | Rückschau und Anpassungen für Sprint 3 |
| 14 | [Befehlsbaukasten der Schulungsseite](#abb-14) | Öffentliche Seite |
| 15 | [Abschnitt Ausgangslage der Schulungsseite nach dem Schulungsfeedback](#abb-15) | Öffentliche Seite |
| 16 | [Milestone Sprint 3 mit allen 14 Einträgen offen](#abb-16) | Alle Einträge offen |
| 17 | [Warnschwellen des Budgets in der AWS-Konsole](#abb-17) | Konsolenansicht, beide Schwellen nicht überschritten |
| 18 | [Systemkontext der Bereitstellungslösung](#abb-18) | KubeVirt und AWS umgesetzt |
| 19 | [Verteilung von Agent, Adaptern und Zustandsdatei auf die beteiligten Systeme](#abb-19) | Laborserver, Bedienperson und AWS |
| 20 | [Aufbau von CLI, Agent und Adaptern](#abb-20) | CLI, SQLite und beide MCP-Adapter implementiert |
| 21 | [Modellprüfung einer gültigen und einer ungültigen Definition](#abb-21) | Terminalausgabe mit Exitcodes |
| 22 | [Weg eines Erstellungsbefehls von der Eingabe bis zur Bereitschaftsmeldung](#abb-22) | Sequenz über Agent, MCP-Adapter und Plattform |
| 23 | [Zustandsübergänge im Normalablauf](#abb-23) | Phasen des Lebenszyklus |
| 24 | [Zustandsübergänge bei Fehler und Wiederaufnahme](#abb-24) | Rückwege aus der Phase error |
| 25 | [Hilfe der Kommandozeile mit Befehlen, Begriffen und Beispielen](#abb-25) | Ausgabe von python -m agent --help |
| 26 | [Erstellung der Lernumgebung demo-01 auf KubeVirt](#abb-26) | Terminalfenster |
| 27 | [Statusübersicht ohne Laufkennung mit der vorhandenen Lernumgebung](#abb-27) | Terminalfenster |
| 28 | [Einzelabfrage der laufenden Lernumgebung demo-01](#abb-28) | Terminalfenster |
| 29 | [Reset der Lernumgebung demo-01 mit Abbau und Neuerstellung](#abb-29) | Terminalfenster |
| 30 | [Abbau der Lernumgebung demo-01](#abb-30) | Terminalfenster |
| 31 | [Bestand im Namespace bei laufender Lernumgebung](#abb-31) | kubectl auf dl380-01 |
| 32 | [Leerer Namespace nach dem Abbau](#abb-32) | kubectl auf dl380-01 |
| 33 | [Erstellung der Lernumgebung aws-s2-01 auf AWS](#abb-33) | Terminalausgabe des Durchstichs |
| 34 | [Lesende MCP-Statusabfrage mit Claude Code](#abb-34) | Werkzeugaufruf und Statusantwort für einen KubeVirt-Lauf |
| 35 | [Automatisierte Tests auf dem Zielsystem](#abb-35) | Alle 168 Tests bestanden |
| 36 | [Ereignisse des KubeVirt-Normalablaufs mit Erstellung, Reset und Abbau](#abb-36) | Auszug aus den JSON-Ereignissen |
| 37 | [Wiederaufnahme nach hartem Abbruch, Sperrmeldung und Fortsetzung nach Timeout](#abb-37) | Drei Auszüge aus den Nachweisen zur Fehlerbehandlung |
| 38 | [Statusabfrage der laufenden Lernumgebung aws-s2-01](#abb-38) | Terminalausgabe des Durchstichs |
| 39 | [Abbau von aws-s2-01 und Statusabfrage nach dem Abbau](#abb-39) | Terminalausgabe des Durchstichs |
| 40 | [Direkte Nachkontrolle mit der AWS CLI nach dem Abbau](#abb-40) | Fünf leere Listen in us-east-1 |
| 41 | [Erstellung der Lernumgebung aws-demo-01 auf AWS](#abb-41) | Terminalfenster |
| 42 | [Laufende Instanz aws-demo-01 in der EC2-Konsole](#abb-42) | Konsolenansicht |
| 43 | [Vom Agenten gesetzte Tags der Instanz](#abb-43) | Konsolenansicht |
| 44 | [Security Group des Laufs mit den zwei Eingangsregeln](#abb-44) | Konsolenansicht |
| 45 | [Abbau der Lernumgebung aws-demo-01](#abb-45) | Terminalfenster |
| 46 | [Instanz aws-demo-01 nach dem Abbau im Zustand terminated](#abb-46) | Konsolenansicht |
| 47 | [Zeitverlauf der Phasen im ersten Lauf der KubeVirt- und der AWS-Serie](#abb-47) | Formale Serien vom 06.12.2026 |
| 48 | [Mediane von Aufbau und Abbau im Vergleich von LernMAAS und Agent](#abb-48) | LernMAAS b05 bis b07 und formale Serien |

## Hilfsmittel

Für diese Arbeit habe ich zwei KI-Werkzeuge eingesetzt:

- **Claude (Claude Code und Chat):** Entwurf und Überarbeitung von Code und Tests, Prüfung von Änderungen, Aufbereitung meiner Terminalausgaben, Exporte und Bildschirmfotos zu den Nachweisauszügen und Auswertungsnotizen, Formulierung und Überarbeitung der Dokumentation, Schulungsunterlagen und Schulungsseite.
- **ChatGPT:** Textkorrektur und Formulierungshilfe.

Die Läufe auf LernMAAS, KubeVirt und AWS habe ich selbst durchgeführt, und ich entscheide, welche Vorschläge ich übernehme. Jede übernommene Änderung prüfe ich anhand der Anforderungen und der Tests. Wo ein Nachweis von übermittelten oder gemeldeten Angaben spricht, stammen die Angaben von mir und die Aufbereitung vom Werkzeug.

Damit nachvollziehbar bleibt, was mit und was ohne Werkzeug entstanden ist, ordne ich die Bausteine der Arbeit einzeln zu.

**Anforderungen und Architektur.** Die Anforderungen, die Auswahl der Public Cloud, die Zielarchitektur und die Architekturentscheide habe ich getroffen. Claude habe ich dabei als Gesprächspartner für Alternativen verwendet und für die Formulierung der ADRs; die Entscheide und ihre Begründung sind meine.

**Code und Tests.** Grosse Teile des Codes von Agent, Adaptern und Tests hat Claude Code nach meinen Vorgaben entworfen. Von mir stammen die Vorgaben zu Verhalten, Zustandsführung, Fehlerbehandlung und Abbaukontrolle, die Durchsicht der Vorschläge, die Ausführung der Tests auf dem Server und der Entscheid, was übernommen wird. Ohne Werkzeug hätte ich denselben Umfang in der verfügbaren Zeit nicht erreicht; dafür kenne ich jede Funktion, weil ich sie geprüft und auf der Plattform ausgeführt habe.

**Laborarbeit und Läufe.** Die Verifikation der Plattform, die Netzwerkaufnahme, das AWS-Profil mit Budget, der Fernzugang und alle Läufe auf LernMAAS, KubeVirt und AWS sind ohne Werkzeug entstanden, ebenso die Schulung und ihre Durchführung.

**Messungen und Auswertung.** Messkonzept, Messplan, Zählung der Bedienhandlungen und die Auswertung der Serien habe ich selbst gemacht. Claude Code hat meine Terminalausgaben, Exporte und Bildschirmfotos zu den Nachweisdateien aufbereitet und die Diagramme nach meinen Vorgaben gezeichnet; die Zahlen stammen aus meinen Läufen.

**Dokumentation.** Gliederung, Inhalte und Aussagen der Dokumentation sind meine. Claude hat Abschnitte nach meinen Stichworten formuliert und überarbeitet und die Schulungsseite mit mir gebaut, ChatGPT hat Texte korrigiert. Was in der Dokumentation steht, habe ich gelesen und verantworte ich.

## Kontakt

Efekan Demirci, ITCNE24, TBZ Höhere Fachschule
efekan.demirci@tbz.ch
