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
- [Projektboard](https://github.com/users/Cancani/projects/7): Backlog mit User Stories, Sprints und Status der Arbeit auf GitHub.

## Schnelleinstieg

Wer nicht die ganze Dokumentation lesen will, findet hier die wichtigsten Stellen:

- [Ergebnis im Überblick](dokumentation.md#51-ergebnis-im-uberblick): was der Proof of Concept auf beiden Plattformen erreicht hat.
- [Vergleich mit LernMAAS](dokumentation.md#54-vergleich-mit-lernmaas): Aufbau- und Abbauzeiten gegenüber dem heutigen Verfahren.
- [Bewertung der MCP-Anbindung](dokumentation.md#55-bewertung-der-mcp-anbindung): Nutzen und Aufwand von MCP gegenüber direkten Aufrufen.
- [Übertragbarkeit in den Produktivbetrieb](dokumentation.md#61-ubertragbarkeit-in-den-produktivbetrieb): was für einen Einsatz an der TBZ bleibt und was angepasst werden muss.
- [Wirtschaftliche Betrachtung](dokumentation.md#62-wirtschaftliche-betrachtung): Kosten und Nutzen, Ressourcen, Skalierbarkeit und Nachhaltigkeit.
- [Zielerreichung](dokumentation.md#72-zielerreichung): Erfolgskriterien mit Nachweis, ergänzt durch die [Abnahmematrix der Erfolgskriterien](dokumentation.md#abnahmematrix-der-erfolgskriterien).
- [Fazit und Ausblick](dokumentation.md#7-fazit-und-ausblick): Antworten auf die zwei Fragen und Empfehlungen für die Weiterentwicklung.
- [Architekturentscheide (ADRs)](dokumentation.md#architekturentscheide-adrs): die wichtigsten technischen Entscheide mit Begründung.
- [Bedienung im Runbook](runbook.md#bedienung): die vier Befehle create, status, reset und delete im Betrieb.

Die Website wird bei jeder Änderung auf dem Hauptzweig des Repositorys neu gebaut und zeigt deshalb immer den Inhalt des Hauptzweigs.
