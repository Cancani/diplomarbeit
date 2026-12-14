# Runbook: Aufbau, Bedienung, Fehleranalyse und Abbau

Dieses Runbook fasst zusammen, was für den Betrieb des Agenten nötig ist: die Voraussetzungen, der Aufbau einer Arbeitsumgebung, die Bedienung der vier Befehle, die Fehleranalyse mit allen Exit- und Fehlercodes, die Wiederaufnahme nach einem Abbruch sowie der Abbau mit Nachkontrolle. Es richtet sich an eine Person, die den Agenten auf dem Server bedient, ohne die ganze Dokumentation zu lesen. Die Begründungen und Nachweise stehen in der [Dokumentation](dokumentation.md), vor allem in den Kapiteln zum [Lebenszyklus](dokumentation.md#47-lebenszyklus-und-fehlerbehandlung), zur [Bedienung auf der lokalen Plattform](dokumentation.md#48-bedienung-auf-der-lokalen-plattform) und zum [AWS-Adapter](dokumentation.md#49-aws-adapter-und-ec2-betrieb). Die Befehle in diesem Runbook entsprechen dem abgegebenen Code im Repository.

## Voraussetzungen

Der erprobte Betriebsweg führt per SSH auf den Clusterknoten `dl380-01`. Dort laufen der Agent, die beiden MCP-Adapter und die Speicherprüfung, denn die Speicherprüfung braucht Zugriff auf das lokale Datenverzeichnis des Knotens. Die folgende Tabelle nennt, was vor dem ersten Befehl vorhanden sein muss.

| Bereich | Voraussetzung |
| --- | --- |
| Zugang | WireGuard-Verbindung ins TBZ-Netz, danach SSH mit Schlüssel auf `dl380-01` (`10.1.24.5`). Der Benutzer braucht die berechtigte lokale Umgebung für `microk8s kubectl`; die Agent-Konfiguration enthält keine Clusterzugangsdaten. |
| Software auf dem Knoten | Python 3.12 mit venv-Unterstützung, Git, MicroK8s mit KubeVirt, CDI und der Speicherklasse `microk8s-hostpath`. Der Namespace `diplomarbeit-agent` und die Quota `vm-limit` sind Agent-Infrastruktur und bleiben bestehen. |
| Internetzugang | Der Knoten braucht ausgehenden Zugang zu `cloud-images.ubuntu.com`. Jedes create auf KubeVirt lädt das Ubuntu-Abbild von dort. |
| AWS-Zugang | AWS-Profil `diplomarbeit` mit den Zugangsdaten des Academy Learner Labs. Die Zugangsdaten sind temporär und müssen nach jedem Start der Lab-Sitzung im Profil erneuert werden. Region ist `us-east-1`. |
| AWS-Konfiguration | Lokale Datei `~/.config/diplomarbeit/aws.yaml` ausserhalb des Repositorys mit erwartetem Konto, VPC, Subnetz und öffentlicher Adresse des Agentenhosts als `/32`. Ohne diese vier Angaben sind nur Bestandsabfragen möglich. |
| Schlüssel | Nur wer sich per SSH in der Lernumgebung anmelden will, braucht den privaten Schlüssel zum öffentlichen Schlüssel aus der YAML-Definition. Für create, status, reset und delete ist er nicht nötig. |
| Kostenkontrolle | Das AWS-Budget `diplomarbeit-gesamt` mit zwei Warnschwellen ist eingerichtet; Budget, Warnungen und Kostenstand sind nur in der AWS-Konsole sichtbar, wie im Kapitel [Budgetwarnungen und Kostenstand](dokumentation.md#363-budgetwarnungen-und-kostenstand) beschrieben. |

Der Agent liest seine Einstellungen aus einer Konfigurationsdatei mit der Zustandsdatei und den Adaptern. Ohne `--config` wählt er anhand der Plattform eine Standardkonfiguration.

| Konfiguration | Pfad | Verwendung |
| --- | --- | --- |
| KubeVirt | `agent/beispiele/konfiguration.yaml` im Repository | Standard für `--platform kubevirt` und für alle Befehle ohne Plattformangabe |
| AWS | `~/.config/diplomarbeit/aws.yaml` | Standard für `--platform aws`; wird für gespeicherte AWS-Läufe automatisch gewählt |
| AWS, nur lesend | `agent/beispiele/aws-status.yaml` im Repository | Nur für `platform-status`, ohne Konto- und Netzangaben |

Beide Standardkonfigurationen verwenden dieselbe Zustandsdatei `zustand.sqlite3`. Ein relativer Pfad bezieht sich auf den Ordner der Konfigurationsdatei. Die Zustandsdatei enthält die Definitionen und die Ressourcen aller Läufe, auch die früherer Fehlversuche, und darf deshalb nicht gelöscht oder durch eine leere Datei ersetzt werden.

## Aufbau der Arbeitsumgebung

Eine neue Arbeitskopie wird auf dem Knoten eingerichtet, danach läuft jeder Befehl im Repository mit aktivierter virtueller Umgebung.

```bash
git clone https://github.com/Cancani/diplomarbeit.git
cd diplomarbeit
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Fehlt das venv-Modul, wird zuerst das zur Python-Version passende Paket installiert, auf dem verwendeten System `python3.12-venv`. Nach jeder neuen SSH-Anmeldung wird `source .venv/bin/activate` im Repository erneut aufgerufen.

Vor der ersten Erstellung lohnt sich eine Prüfung, ob Hilfe und Plattformen erreichbar sind. `platform-status` liest Knoten, KubeVirt und den VM-Bestand beziehungsweise Region und Instanzen, erstellt aber nichts und bestätigt keine Bereitschaft einer Lernumgebung.

```bash
python -m agent --help
python -m agent platform-status --platform kubevirt
python -m agent platform-status --platform aws
```

Antwortet `platform-status` für AWS mit `aws_query_failed`, ist in der Regel die Lab-Sitzung abgelaufen oder das Profil nicht befüllt.

## Bedienung

Vier Befehle decken den Lebenszyklus einer Lernumgebung ab. Die Plattform wird nur bei create gewählt, die übrigen Befehle lesen sie aus dem gespeicherten Lauf.

| Befehl | Wirkung | Erwartete Abschlussmeldung |
| --- | --- | --- |
| `create` | Prüft die YAML-Definition, speichert Definition und Auftrag, erstellt die Maschine und wartet, bis der HTTP-Testdienst antwortet | VM und HTTP-Dienst bereit, mit Adresse und Ports; im JSON-Modus `ready` |
| `status` | Ohne Namen die Übersicht aller gespeicherten Lernumgebungen; mit Namen der gespeicherte Zustand, der tatsächliche Zustand auf der Plattform und die HTTP-Bereitschaft | Zustand, VM, HTTP-Dienst, Zahl der Ressourcen, Adresse und Ports |
| `reset` | Baut die Maschine ab und erstellt sie aus der gespeicherten Definition neu | Dieselbe Meldung wie bei create, mit neuen Ports; im JSON-Modus `reset_completed` |
| `delete` | Entfernt alle Ressourcen und prüft danach auf der Plattform, dass nichts stehen geblieben ist | Lernumgebung vollständig entfernt; im JSON-Modus `deleted` |

Die Optionen gelten je nach Befehl. `--config` und `--json` stehen vor dem Befehlsnamen, alle übrigen Optionen danach.

| Option | Befehle | Bedeutung |
| --- | --- | --- |
| `--name` | alle | Frei gewählter Name der Maschine, gleich für alle Befehle. Erlaubt sind Kleinbuchstaben, Ziffern und einzelne Bindestriche, höchstens 63 Zeichen. Die frühere Schreibweise `--run-id` gilt weiter. |
| `--platform` | create: Pflicht; übrige: optional | `kubevirt` oder `aws`. Bei status, reset und delete nur zur Prüfung oder zum Filtern der Übersicht. |
| `--count` | alle | Anzahl gleicher Lernumgebungen zwischen 1 und 30. Ab 2 erhalten die Namen die Endungen `-1`, `-2` und so weiter; mit derselben Anzahl gelten status, reset und delete für die ganze Gruppe. |
| `--parallel` | create | Gleichzeitige Erstellungsaufträge, höchstens so viele wie `--count`. Reset und Abbau einer Gruppe laufen immer nacheinander. |
| `--timeout-seconds` | create, reset, delete | Gesamte Zeitgrenze der Operation. Standard sind 900 Sekunden für create, 1200 für reset und 300 für delete. |
| `--operation-id` | create, reset, delete | Kennung eines Auftrags. Der Agent erzeugt sie selbst; sie wird nur angegeben, um einen unterbrochenen Auftrag fortzusetzen. |
| `--all` | status ohne Namen | Zeigt in der Übersicht auch abgebaute Lernumgebungen. |
| `--config` | alle | Andere Konfigurationsdatei statt der Standardkonfiguration. |
| `--json` | alle | Vollständige maschinenlesbare Ausgabe auf stdout; Fehlermeldungen bleiben auf stderr. |

Eine einzelne Lernumgebung auf KubeVirt wird mit der Referenzdefinition so erstellt, geprüft, zurückgesetzt und abgebaut:

```bash
python -m agent create modell/beispiele/referenz.yaml --platform kubevirt --name demo-01
python -m agent status
python -m agent status --name demo-01
python -m agent reset --name demo-01
python -m agent delete --name demo-01
```

Auf AWS unterscheidet sich nur der erste Befehl. `--platform aws` wählt die AWS-Standardkonfiguration, die übrigen Befehle finden die Plattform im gespeicherten Lauf.

```bash
python -m agent create modell/beispiele/referenz.yaml --platform aws --name demo-aws-01
python -m agent status --name demo-aws-01
python -m agent delete --name demo-aws-01
```

Eine Gruppe entsteht mit `--count`, auf Wunsch mit gleichzeitigen Starts. Eine einzelne Maschine der Gruppe wird über ihren Namen mit Nummer angesprochen.

```bash
python -m agent create modell/beispiele/referenz.yaml --platform kubevirt --name klasse --count 3 --parallel 3
python -m agent status --name klasse --count 3
python -m agent reset --name klasse-2
python -m agent delete --name klasse --count 3
```

Zugangsadresse und Ports stehen in der Statusausgabe und können sich nach einem Reset ändern. Wird create für eine bereits bereite Umgebung mit derselben Definition wiederholt, prüft der Agent nur den bestehenden Lauf und erstellt keine zweite Maschine. Eine andere Definition unter demselben Namen weist er zurück; für eine andere Definition braucht es einen neuen Namen.

## Fehleranalyse

Der Agent meldet Fehler auf stderr und beendet sich mit einem Exitcode. Freie Fehlertexte von Kubernetes oder AWS gibt er nicht aus; die Diagnose stützt sich auf den Exitcode, den Fehlercode und die anschliessende Statusabfrage.

| Exitcode | Bedeutung | Massnahme |
| --- | --- | --- |
| 0 | Befehl erfolgreich abgeschlossen | Keine |
| 1 | Behandelter Fehler: Konfiguration, ungültige Definition oder Kennung, Zustandsfehler oder Adapterfehler mit Fehlercode. In einer Gruppe genügt ein fehlgeschlagener Auftrag. | Meldung lesen, Status abfragen, dann nach der Tabelle der Fehlercodes vorgehen |
| 2 | Aufruffehler der Kommandozeile: unbekannte Option, fehlende Pflichtangabe, Anzahl ausserhalb von 1 bis 30, Zeitgrenze kleiner als 1 oder `--count` ohne Namen | Aufruf mit `--help` prüfen und korrigieren; es wurde nichts verändert |
| 130 | Abbruch mit Ctrl+C. Der Agent hält laufende Aufträge an, sichert den Zustand und nennt die Operationskennung. | Status abfragen und den Auftrag wie unter Wiederaufnahme beschrieben fortsetzen |

Einige Prüfungen scheitern, bevor der Agent die Plattform aufruft. Diese Meldungen tragen keinen Fehlercode, und es wurde nichts erstellt und nichts gespeichert.

| Meldung | Ursache | Massnahme |
| --- | --- | --- |
| `Konfigurationsfehler` | Konfigurationsdatei fehlt, ist nicht lesbar oder verletzt das Schema; bei AWS meist die fehlende lokale Datei | Pfad und Inhalt der genannten Datei prüfen oder mit `--config` eine andere wählen |
| `Für die Zielplattform ... ist kein Adapter konfiguriert` | Die gewählte Konfiguration enthält keinen Adapter für die Plattform | Passende Konfiguration verwenden |
| `Ungültig: ...` | Die YAML-Definition verletzt das Schema oder die Datei fehlt | Jede genannte Verletzung in der Definition beheben |
| `Ungültiger Name` oder `Ungültige Operationskennung` | Zeichen ausserhalb der Regel oder mehr als 63 Zeichen, bei Gruppen inklusive Nummernzusatz | Kürzeren Namen aus Kleinbuchstaben, Ziffern und einzelnen Bindestrichen wählen |
| `--parallel darf höchstens --count sein` | Mehr gleichzeitige Starts als Maschinen | `--parallel` verkleinern |
| `Unter dem Namen ... ist keine Umgebung gespeichert` | Name unbekannt oder Gruppe ohne `--count` angesprochen | Übersicht mit `status` lesen; die Meldung nennt vorhandene Gruppenmitglieder |
| `Die Obergrenze von 30 reservierten oder vorhandenen VMs ist erreicht` | 30 nicht abgebaute Läufe in der Zustandsdatei, fehlgeschlagene zählen mit | Nicht mehr benötigte Läufe mit delete abbauen |
| `Plattform und Modell-Snapshot eines Laufs dürfen nicht verändert werden` | create mit anderer Definition oder Plattform unter einem bestehenden Namen | Neuen Namen verwenden oder den bestehenden Lauf zuerst abbauen |
| `Die Operationskennung wurde bereits verwendet` | Eine ältere, abgeschlossene Kennung wurde erneut angegeben | Ohne `--operation-id` einen neuen Auftrag starten |
| `Für diesen Lauf ist bereits eine schreibende Operation aktiv` | Ein zweiter Agent oder Adapter arbeitet noch an derselben Maschine | Den ursprünglichen Auftrag weiterlaufen lassen; Sperrdateien nicht löschen |
| `Dieser laufende Altauftrag hat keinen Prozessschutz` | Auftrag aus einer alten Schemaversion ohne Prozesssperre | Zustand manuell mit status und Plattformabfrage klären; keine automatische Übernahme |

Die Adapter melden Fehler mit festen Codes, die der Agent als `Fehler (code)` ausgibt. Die Tabelle nennt für jeden Code die Ursache und das Vorgehen. Nach einem Adapterfehler gleicht der Agent den Bestand noch einmal lesend ab, speichert `error` und behält das bekannte Inventar; der Lauf lässt sich danach fortsetzen oder bereinigen.

| Fehlercode | Ursache | Massnahme |
| --- | --- | --- |
| `command_not_found` | `microk8s kubectl` ist auf dem Host nicht vorhanden oder nicht im Pfad | Auf `dl380-01` arbeiten und den MicroK8s-Zugriff des Benutzers prüfen |
| `transport_error` | Der MCP-Adapter konnte nicht gestartet oder erreicht werden, zum Beispiel wegen fehlender Pakete in der virtuellen Umgebung | `source .venv/bin/activate` und `pip install -r requirements.txt` prüfen; Adapterbefehl in der Konfiguration kontrollieren |
| `platform_error` | Ein Kubernetes- oder EC2-Aufruf ist fehlgeschlagen, oder nach einer Wiederholung von create ist die bereits gespeicherte Umgebung nicht bereit | Clusterzugang beziehungsweise AWS-Zugang prüfen, dann status; Auftrag mit derselben Kennung fortsetzen |
| `timeout` | Die Zeitgrenze der Operation oder eines Aufrufs ist überschritten; die Maschine kann weiterlaufen | status abfragen; denselben Auftrag mit grösserer `--timeout-seconds` fortsetzen |
| `invalid_request` | Modell oder Kennungen sind für den Adapter ungültig | Definition und Kennungen prüfen |
| `invalid_response` | Die Adapterantwort verletzt den Vertrag, etwa nach einem Versionswechsel von Agent oder Adapter | Agent und Adapter aus demselben Repository-Stand starten |
| `resource_conflict` | Vorhandene Ressourcen, ihre Kennzeichnungen oder der Modell-Hash widersprechen dem Auftrag; auf AWS auch ein Konto, das nicht der Konfiguration entspricht, oder eine kurz widersprüchliche Sicht der EC2-API nach einem Reset | status abfragen und den Bestand auf der Plattform ansehen; bei delete den Befehl wiederholen, gemäss Testläufen baute die Wiederholung vollständig ab. Fremde Objekte entfernt der Adapter nie ungeprüft. |
| `capacity_limit` | Die Quota von 30 VMs oder VMIs im Namespace ist erreicht | Nicht mehr benötigte Läufe abbauen |
| `storage_unverified` | Beim Abbau auf KubeVirt ist die Zuordnung oder Entfernung des lokalen Datenträgers nicht bestätigt | PV, PVC und Datenverzeichnis wie unter Nachkontrolle prüfen; nichts von Hand löschen, bevor die Zuordnung klar ist |
| `aws_cli_unavailable` | Im Vertrag definiert, vom aktuellen Adapter mit Boto3 nicht mehr ausgelöst | Nicht zu erwarten |
| `aws_query_failed` | Der AWS-Aufruf ist fehlgeschlagen: Lab-Sitzung abgelaufen, Profil leer oder falsch, fehlende Berechtigung oder keine Verbindung | Lab-Sitzung starten, Zugangsdaten im Profil `diplomarbeit` erneuern, `platform-status --platform aws` wiederholen |
| `aws_launch_unconfigured` | In der Konfiguration fehlen Konto, VPC, Subnetz oder Quelladresse | Die lokale AWS-Konfiguration vervollständigen; mit der Lesekonfiguration ist kein Start möglich |
| `aws_model_unsupported` | Die Definition verlangt mehr als `t3.small` bietet: mehr als zwei vCPU, mehr als 2048 MiB RAM, mehr als 100 GiB Datenträger oder mehr als 16 KiB Cloud-init | Kleinere Definition verwenden; das Profil m426 ist auf AWS nicht vorgesehen |
| `aws_image_unavailable` | Das festgelegte AMI ist in der Region nicht verfügbar | Vor einem Reset wird das geprüft, damit kein Abbau ohne Neuerstellung beginnt; AMI-Kennung im Adapter prüfen |

In der Zustandsdatei stehen nur die drei zusammengefassten Fehlercodes `timeout`, `platform_error` und `interrupted`. Die Statusausgabe zeigt die gespeicherte Phase und den tatsächlichen Zustand getrennt: Ein Lauf mit gespeichertem `error` kann eine laufende Maschine mit bereitem Dienst haben, und ein früher gespeichertes `ready` beweist keine aktuelle Nutzbarkeit.

## Wiederaufnahme nach Abbruch

Nach einem behandelten Fehler oder Ctrl+C bleibt der Auftrag mit seiner letzten Phase und dem bekannten Inventar gespeichert. Die Wiederaufnahme folgt immer demselben Muster: zuerst den Status lesen, dann denselben Befehl mit derselben Operationskennung wiederholen. Die Kennung steht in der Ausgabe des unterbrochenen Auftrags.

```bash
python -m agent status --name demo-01
python -m agent reset --name demo-01 --operation-id <Operationskennung> --timeout-seconds 1200
```

Je nach Situation gilt für die Fortsetzung Folgendes.

| Situation | Vorgehen |
| --- | --- |
| create oder reset nach Fehler oder Ctrl+C | Denselben Befehl mit derselben Kennung wiederholen; die gespeicherte Abbau- oder Erstellungsphase wird fortgesetzt |
| delete nach Fehler oder Ctrl+C | delete mit derselben Kennung wiederholen; der Restbestand wird abgeglichen und entfernt |
| Fehlgeschlagenes create, das nicht fortgesetzt werden soll | Neuen delete-Auftrag für den Namen starten; die bereits entstandenen Ressourcen werden entfernt |
| Hart beendeter Prozess, Auftrag steht auf `running` | Nächster Schreibbefehl mit derselben Kennung erwirbt die Prozesssitzung, gleicht den Bestand ab, markiert den alten Auftrag als `interrupted` und setzt die Phase fort |
| Unterbrochene Gruppe | Denselben Befehl mit der gemeinsamen Kennung wiederholen; abgeschlossene Maschinen werden bestätigt, unterbrochene fortgesetzt, noch nicht begonnene erstellt |
| Noch aktiver Agent oder Adapter | Warten; ein zweiter Schreibbefehl wird abgewiesen |

Die Sperrdateien im Ordner `<Zustandsdatei>.agent-locks` dürfen nicht gelöscht werden, um einen Auftrag freizugeben, weil ein neuer Pfad die Sperre noch aktiver Prozesse umgehen würde. Ein von der Plattform bereits angenommener Auftrag kann nach dem Ende des Agentenprozesses weiterlaufen, deshalb bestätigt erst der Bestandsabgleich der Wiederaufnahme den erreichten Zustand.

## Abbau und Nachkontrolle

delete entfernt die Ressourcen einer Lernumgebung schrittweise, bestätigt jede Entfernung mit einer erneuten Plattformabfrage und schliesst den Lauf erst ab, wenn das bekannte Inventar leer ist und die Plattform keine laufbezogenen Ressourcen mehr findet. Auf KubeVirt gehört dazu der Speicherabschluss mit PV, Reclaim Policy und lokalem Datenverzeichnis, auf AWS die Security Group des Laufs.

```bash
python -m agent delete --name demo-01
python -m agent status --name demo-01
```

Erwartet wird nach delete die Meldung, dass die Lernumgebung vollständig entfernt ist, und danach ein Status mit `Nicht vorhanden` und null beobachteten Ressourcen. Eine Wiederholung von delete prüft die Abwesenheit erneut und meldet `alreadyAbsent`.

Wer den Abbau unabhängig vom Agenten prüfen will, sichert vor delete die Ressourcen aus der Statusausgabe und kontrolliert danach direkt auf der Plattform. Auf KubeVirt müssen die Objekte des Laufs im Namespace verschwunden sein, das PV clusterweit und das Datenverzeichnis auf dem Knoten.

```bash
microk8s kubectl get vm,vmi,dv,pvc,svc -n diplomarbeit-agent
microk8s kubectl get pv
```

Ein leerer Namespace allein ersetzt die PV- und Verzeichniskontrolle nicht. Namespace, Quota und vorhandene Basis-PVCs gehören nicht zum Lauf und bleiben bestehen. Auf AWS wird der Bestand mit dem Profil und der Region abgefragt, unabhängig von den Tags des Agenten.

```bash
aws ec2 describe-instances --profile diplomarbeit --region us-east-1 \
  --filters Name=instance-state-name,Values=pending,running,stopping,stopped,shutting-down
aws ec2 describe-volumes --profile diplomarbeit --region us-east-1
aws ec2 describe-network-interfaces --profile diplomarbeit --region us-east-1
aws ec2 describe-security-groups --profile diplomarbeit --region us-east-1
```

Erwartet werden leere Listen; bei den Security Groups bleibt nur `default`. Beendete Instanzen bleiben in der Konsole eine Weile als `terminated` sichtbar und zählen als entfernt. Gemäss Testläufen lieferten diese Abfragen nach jedem Abbau leere Listen.

## Grenzen des Betriebs

Der Agent ist ein Proof of Concept, und einige Grenzen gelten bewusst. Sie sind in der Dokumentation begründet und im Kapitel [Übertragbarkeit in den Produktivbetrieb](dokumentation.md#63-ubertragbarkeit-in-den-produktivbetrieb) eingeordnet.

- Höchstens 30 Läufe je Zustandsdatei sind reserviert oder vorhanden; begonnene, bereite, im Abbau befindliche und fehlgeschlagene Läufe zählen mit. Auf KubeVirt begrenzt die Quota zusätzlich VMs und VMIs auf je 30. Die Zahl ist eine festgelegte Obergrenze und keine gemessene Kapazität des Hosts.
- Auf AWS startet der Adapter ausschliesslich `t3.small` in `us-east-1`. Definitionen mit mehr als zwei vCPU oder 2048 MiB RAM, also auch das Profil m426, werden vor dem Speichern abgewiesen.
- Das Academy Learner Lab liefert temporäre Zugangsdaten, die mit jeder Sitzung erneuert werden müssen. Läuft die Sitzung während eines Auftrags ab, endet er mit `aws_query_failed` und wird nach der Erneuerung mit derselben Kennung fortgesetzt.
- Jeder Lauf beschreibt genau eine Maschine. Die Modellversion 1.0 kennt Kerne, Arbeitsspeicher, Datenträger, Benutzer, Schlüssel und den HTTP-Testdienst; weitere Dienste gehören nicht dazu.
- Der Agent läuft auf dem Clusterknoten und prüft die HTTP-Bereitschaft von dort aus. Die Erreichbarkeit der Maschinen aus dem Schulnetz ist nicht Teil des Proof of Concept.
- Die Adapter geben die Fehlertexte der Plattformen nicht weiter. Für die Ursache eines `resource_conflict` auf AWS, der in einem Gruppenlauf einmal auftrat, ist deshalb die direkte Plattformabfrage nötig; der Befund ist offen.
