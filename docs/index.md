# Diplomarbeit ITCNE24

Diese Website gehört zur Diplomarbeit «Agentenbasierte Hybrid-Cloud-Bereitstellung von Lernumgebungen mit Kubernetes, KubeVirt und MCP» an der TBZ Höheren Fachschule, Lehrgang ITCNE24. Die Arbeit baut als Proof of Concept einen Agenten, der eine Lernumgebung aus derselben YAML-Definition auf Kubernetes mit KubeVirt und auf AWS EC2 bereitstellt. Der Agent prüft die Definition gegen ein JSON-Schema, speichert Modell, Auftrag und Ressourcen in SQLite und spricht die Plattformadapter über das Model Context Protocol an.

Auftraggeber ist der Informatikdienst der Technischen Berufsschule Zürich. Die Arbeit beantwortet zwei Fragen: ob sich eine reduzierte Lernumgebung mit derselben Definition auf beiden Plattformen bereitstellen lässt, und welchen Nutzen und welchen zusätzlichen Aufwand MCP gegenüber direkten Aufrufen der Adapter bringt.

## Unterlagen

- [Management Summary](F_DA_Management%20Summary%20Efekan%20Demirci%20ITCNE24.pdf): Kurzfassung für die Geschäftsleitung mit Ausgangslage, Ergebnissen und Empfehlungen (PDF).
- [Dokumentation](dokumentation.md): Hauptdokument mit Projektmanagement, Analyse und Konzept, Umsetzung, Ergebnissen, Übertragbarkeit, Wirtschaftlichkeit, Fazit und Ausblick.
- [Runbook](runbook.md): Betriebsunterlage mit Voraussetzungen, Bedienung, Fehleranalyse, Wiederaufnahme und Abbau.
- [Schulung](schulung/index.html): Einführung für Lehrpersonen mit Befehlsbaukasten.
- [Schulungsunterlagen](schulung/index.html#unterlagen): Benutzerinstruktionsplanung, Lernunterlage und Präsentation der Schulung zum Herunterladen.
- [Repository](https://github.com/Cancani/diplomarbeit): Agent, Adapter, JSON-Schema, Tests sowie Messläufe und Nachweise mit Prüfsummen.

Die Website wird bei jeder Änderung auf dem Hauptzweig des Repositorys neu gebaut und zeigt deshalb immer den Inhalt des Hauptzweigs.
