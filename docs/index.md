# Diplomarbeit ITCNE24

Diese Website gehört zur Diplomarbeit «Agentenbasierte Hybrid-Cloud-Bereitstellung von Lernumgebungen mit Kubernetes, KubeVirt und MCP» an der TBZ Höheren Fachschule, Lehrgang ITCNE24. Die Arbeit baut als Proof of Concept einen Agenten, der eine Lernumgebung aus derselben YAML-Definition auf Kubernetes mit KubeVirt und auf AWS EC2 bereitstellt. Der Agent prüft die Definition gegen ein JSON-Schema, speichert Modell, Auftrag und Ressourcen in SQLite und spricht die Plattformadapter über das Model Context Protocol an.

Auftraggeber ist der Informatikdienst der Technischen Berufsschule Zürich. Die Arbeit beantwortet zwei Fragen: ob sich eine reduzierte Lernumgebung mit derselben Definition auf beiden Plattformen bereitstellen lässt, und welchen Nutzen und welchen zusätzlichen Aufwand MCP gegenüber direkten Aufrufen der Adapter bringt.

## Inhalt der Website

- [Dokumentation](dokumentation.md): das Hauptdokument mit Projektmanagement, Analyse und Konzept, Umsetzung, Ergebnissen, Übertragbarkeit und Wirtschaftlichkeit sowie Fazit und Ausblick.
- [Runbook](runbook.md): Voraussetzungen, Aufbau der Arbeitsumgebung, Bedienung der vier Befehle, Fehleranalyse, Wiederaufnahme nach Abbruch sowie Abbau mit Nachkontrolle.
- [Schulung](schulung/index.html): Einführung für Lehrpersonen mit Befehlsbaukasten, Grundlage der Schulung vom 03.12.2026, mit den Unterlagen zum Herunterladen.
- [Repository](https://github.com/Cancani/diplomarbeit): Agent, Adapter, JSON-Schema, Tests und die Messläufe mit Prüfsummen auf GitHub.

Die Website wird bei jeder Änderung auf dem Hauptzweig des Repositorys neu gebaut und zeigt deshalb immer den Inhalt des Hauptzweigs.
