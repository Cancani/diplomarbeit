#!/usr/bin/env python3
"""Einen vollständigen Messlauf des Agenten nach dem Messplan ausführen und belegen.

Das Skript ruft den Agenten wie eine Person am Terminal auf, ändert ihn nicht und räumt
nach einem Fehler nichts auf. Jeder Aufruf erzeugt genau einen Laufordner.
"""
EXAMPLES = '''Ablauf eines Laufs:
  Vorbereitung, create mit HTTP-Beobachter, Status und Gastprüfung, Inventar, reset,
  Status und Gastprüfung, Inventar, delete, Nachkontrolle, Auswertung.

Beispiele:
  python scripts/agent-messlauf.py --platform kubevirt --serie kv-probe-JJJJMMTT --lauf 1
  python scripts/agent-messlauf.py --platform kubevirt --serie kv-serie-JJJJMMTT --lauf 1
  python scripts/agent-messlauf.py --platform aws --serie aws-serie-JJJJMMTT --lauf 1 --delete-timeout 600

Eine formale Serie (kv-serie, aws-serie) verlangt ab Lauf 2 ein gültiges Ergebnis des
vorherigen Laufs. Probeläufe (kv-probe, aws-probe) sind davon ausgenommen.

Exitcodes:
  0    Lauf gültig
  1    Lauf ungültig; die Belege und bekannte Restressourcen stehen im Laufordner
  2    Voraussetzung fehlt; es wurde nichts gestartet und nichts geschrieben
  130  mit Ctrl+C unterbrochen
'''
import argparse
from contextlib import closing
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from adapter.cloud_init import cloud_init
from adapter.kubevirt_manifest import IMAGE_SHA256, IMAGE_URL, MANAGER, NAMESPACE, resource_name
from agent.konfiguration import ConfigurationError, default_config_path, load_config
from modell.validierung import ModelValidationError, load_model

PROBE = ROOT/'scripts/probe-http.py'
AGENT_TIMEOUTS = {'create': 900, 'reset': 1200, 'delete': 300}  # Vorgaben des Agenten
QUERY_TIMEOUT = 30
PROBE_LIMIT, PROBE_INTERVAL, PROBE_REQUEST = 60, 2, 2
SSH_CONNECT, SSH_LIMIT = 10, 60
GRACE = 120  # Sekunden über der Zeitgrenze des Agenten, bevor das Messskript ihn mit SIGINT anhält
AWS_USD_PER_HOUR = 0.02723  # Planungswert einer Referenz-VM aus Kapitel 3.6.4 der Dokumentation
MARKERS = {'create': 'startmarker', 'reset': 'resetbeginn', 'delete': 'abbaustart'}
READINESS = {'create': 'erste_readiness', 'reset': 'zweite_readiness'}
EVENT_MARKS = {('create', 'ready'): 'agent_ready_create', ('reset', 'reset_recreating'): 'interner_abbau',
               ('reset', 'ready'): 'agent_ready_reset', ('delete', 'deleted'): 'abbau_gemeldet'}
PREFIXES = {'kubevirt': 'kv', 'aws': 'aws'}
SERIES_RULE = ('Erwartet wird kv-serie-JJJJMMTT oder aws-serie-JJJJMMTT, für Probeläufe '
               'kv-probe-JJJJMMTT oder aws-probe-JJJJMMTT, bei Bedarf mit einem Buchstaben am Schluss.')


def names(platform, series, number):
    """Maschinenname und Operationskennungen eines Laufs bilden."""
    match = re.fullmatch(r'(kv|aws)-(serie|probe)-([0-9]{8})[a-z]?', series)
    if not match or match.group(1) != PREFIXES[platform]:
        raise ValueError(f'Der Serienname "{series}" passt nicht zur Plattform {platform}. {SERIES_RULE}')
    try:
        datetime.strptime(match.group(3), '%Y%m%d')
    except ValueError:
        raise ValueError(f'Der Serienname "{series}" enthält kein gültiges Datum. {SERIES_RULE}') from None
    if not 1 <= number <= 99:
        raise ValueError('Die Laufnummer muss zwischen 1 und 99 liegen.')
    machine = f'{series}-{number:02}'
    return {'machine': machine,
            'operations': {kind: f'{kind}-{machine}' for kind in ('create', 'reset', 'delete')}}


class QueryError(Exception):
    """Eine lesende Abfrage ist fehlgeschlagen; das Ergebnis ist unbekannt und nicht leer."""


class Precondition(Exception):
    """Eine Voraussetzung fehlt. Es wurde nichts gestartet und nichts geschrieben."""


class RunFailure(Exception):
    """Der Lauf ist ungültig. Er hält an und räumt nichts auf."""


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def scrub(text):
    """Zwölfstellige Zahlen ausblenden: Fehlertexte von AWS können die Kontonummer enthalten."""
    return re.sub(r'(?<![0-9])[0-9]{12}(?![0-9])', '(zwölf Ziffern ausgeblendet)', text)


def message(record):
    """Letzte Zeile der Fehlerausgabe eines Befehls, ohne Kontonummer."""
    lines = scrub(record['stderr']).strip().splitlines()
    return lines[-1] if lines else None


def changed_paths(porcelain):
    """Pfade aus der Ausgabe von git status --porcelain."""
    return [line[3:] for line in porcelain.splitlines()]


def run_command(argv, *, timeout, stdin=None, cwd=None):
    """Einen Befehl ausführen und Zeiten, Exitcode und Ausgaben zurückgeben."""
    record = {'befehl': [str(word) for word in argv], 'start_utc': utc_now()}
    began = time.monotonic()
    source = {'stdin': subprocess.DEVNULL} if stdin is None else {'input': stdin}
    try:
        result = subprocess.run(record['befehl'], capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=timeout, cwd=cwd, **source)
        record.update(exitcode=result.returncode, stdout=result.stdout, stderr=result.stderr)
    except subprocess.TimeoutExpired:
        record.update(exitcode=None, stdout='', stderr=f'Zeitgrenze von {timeout} s überschritten')
    except OSError as error:
        record.update(exitcode=None, stdout='', stderr=f'Befehl nicht ausführbar: {error.strerror}')
    record.update(ende_utc=utc_now(), dauer_s=round(time.monotonic() - began, 3))
    return record


def json_query(argv, log=None):
    """Lesende Abfrage mit JSON-Antwort. Fehler und Zeitüberschreitung gelten nie als leerer Bestand."""
    record = run_command(argv, timeout=QUERY_TIMEOUT)
    if log:
        log(record)
    if record['exitcode'] != 0:
        raise QueryError(f'Abfrage fehlgeschlagen ({" ".join(record["befehl"][:4])}): '
                         f'{message(record) or "ohne Meldung"}')
    text = record['stdout'].strip()
    try:
        return json.loads(text) if text else None
    except ValueError:
        raise QueryError(f'Abfrage ohne gültiges JSON ({" ".join(record["befehl"][:4])}).') from None


def kubernetes_brief(item):
    """Nur die Felder eines Kubernetes-Objekts behalten, die der Nachweis braucht."""
    metadata, spec, status = item.get('metadata', {}), item.get('spec', {}), item.get('status', {})
    kind = item.get('kind')
    brief = {'art': kind, 'name': metadata.get('name'), 'uid': metadata.get('uid'),
             'namespace': metadata.get('namespace', ''), 'erstellt': metadata.get('creationTimestamp'),
             'lauf': metadata.get('labels', {}).get('diplomarbeit/run'),
             'besitzer': [{'art': owner.get('kind'), 'name': owner.get('name'), 'uid': owner.get('uid')}
                          for owner in metadata.get('ownerReferences', [])],
             'zustand': status.get('printableStatus') or status.get('phase')}
    if metadata.get('deletionTimestamp'):
        brief['entfernung_seit'] = metadata['deletionTimestamp']
    if kind == 'PersistentVolumeClaim':
        brief['volume'] = spec.get('volumeName')
    if kind == 'PersistentVolume':
        claim = spec.get('claimRef') or {}
        brief.update(anspruch={key: claim.get(key) for key in ('namespace', 'name', 'uid')},
                     host_pfad=spec.get('hostPath', {}).get('path'), klasse=spec.get('storageClassName'),
                     freigabe=spec.get('persistentVolumeReclaimPolicy'))
    if kind == 'Service':
        brief['ports'] = [{'name': port.get('name'), 'port': port.get('port'), 'node_port': port.get('nodePort')}
                          for port in spec.get('ports', [])]
    if kind in ('VirtualMachineInstance', 'Pod'):
        brief['knoten'] = status.get('nodeName') or spec.get('nodeName')
    return brief


class Kubevirt:
    """Direkte, lesende Abfragen des Clusters mit kubectl, unabhängig vom Agenten."""
    kinds = ('VirtualMachine', 'VirtualMachineInstance', 'Pod', 'DataVolume', 'PersistentVolumeClaim',
             'PersistentVolume', 'Service', 'EndpointSlice')
    namespaced = ('virtualmachines,virtualmachineinstances,datavolumes,persistentvolumeclaims,'
                  'services,pods,endpointslices')

    def __init__(self, command, ask=json_query):
        self.command, self.ask = list(command), ask

    def _get(self, queries, *arguments):
        argv = [*self.command, 'get', *arguments, '-o', 'json', f'--request-timeout={QUERY_TIMEOUT}s']
        data = self.ask(argv)
        if data is not None and not isinstance(data, dict):
            raise QueryError('kubectl lieferte kein Kubernetes-Objekt.')
        items = [] if data is None else data['items'] if isinstance(data.get('items'), list) else [data]
        result = [kubernetes_brief(item) for item in items]
        queries.append({'befehl': shlex.join(argv), 'ergebnis': result})
        return result

    def inventory(self):
        """Bestand lesen: Basisressourcen, Objekte im Namespace des Agenten, alle PVs, alle VMs."""
        queries = []
        base = (self._get(queries, 'namespace', NAMESPACE, '--ignore-not-found')
                + self._get(queries, 'resourcequota', 'vm-limit', '-n', NAMESPACE, '--ignore-not-found'))
        own = self._get(queries, self.namespaced, '-n', NAMESPACE)
        volumes = self._get(queries, 'persistentvolumes')
        machines = self._get(queries, 'virtualmachines,virtualmachineinstances', '-A')
        return {'abfragen': queries, 'basis': base, 'eigene': own, 'objekte': [*own, *volumes],
                'kennungen': sorted({f'{item["art"]}/{item["uid"]}' for item in [*own, *volumes, *machines]})}

    def control(self, resources, run=None):
        """Prüfen, ob bekannte Ressourcen noch bestehen.

        Geprüft werden die gespeicherten Kennungen, die Namen der PVs clusterweit, die lokalen
        Datenverzeichnisse und, mit run, die Kennzeichnung des Laufs in allen Namespaces.
        """
        queries, hits, folders = [], [], []
        present = [*self._get(queries, self.namespaced, '-n', NAMESPACE),
                   *self._get(queries, 'persistentvolumes')]
        uids = {item['uid'] for item in present}
        volume_names = {item['name'] for item in present if item['art'] == 'PersistentVolume'}
        for resource in resources:
            hit = {'art': resource['kind'], 'kennung': resource['resource_id'], 'name': resource['name']}
            if resource['resource_id'] in uids:
                hits.append({**hit, 'grund': 'Kennung vorhanden'})
            if resource['kind'] != 'PersistentVolume':
                continue
            if resource['name'] in volume_names:
                hits.append({**hit, 'grund': 'Name des Volumes vorhanden'})
            details = resource.get('details', {})
            if not details.get('hostPath'):
                folders.append({'volume': resource['name'], 'pfad': None, 'zustand': 'Pfad nicht bekannt'})
                continue
            if details.get('nodeName') != socket.gethostname():
                raise QueryError(f'Das Datenverzeichnis von {resource["name"]} liegt auf dem Knoten '
                                 f'{details.get("nodeName")} und ist von hier aus nicht prüfbar.')
            try:
                os.lstat(details['hostPath'])
                state = 'vorhanden'
                hits.append({**hit, 'grund': 'Datenverzeichnis vorhanden'})
            except FileNotFoundError:
                state = 'entfernt'
            except OSError as error:
                raise QueryError(f'Das Datenverzeichnis von {resource["name"]} ist nicht prüfbar: '
                                 f'{error.strerror}') from error
            folders.append({'volume': resource['name'], 'pfad': details['hostPath'], 'zustand': state})
        if run:
            for item in self._get(queries, self.namespaced, '-A', '-l', f'diplomarbeit/run={run}'):
                hits.append({'art': item['art'], 'kennung': item['uid'], 'name': item['name'],
                             'grund': 'Kennzeichnung des Laufs vorhanden'})
        return {'abfragen': queries, 'treffer': hits, 'verzeichnisse': folders}


def _aws_tags(field):
    return (f'lauf: {field}[?Key==`"RunId"`] | [0].Value, '
            f'verwaltet: {field}[?Key==`"ManagedBy"`] | [0].Value')


class Aws:
    """Direkte, lesende Abfragen mit der AWS CLI.

    Die Abfragen wählen nur die benötigten Felder. Kontonummer, Adressen und die Quelladresse
    der Security Group gelangen so nicht in die Belege.
    """
    kinds = ('EC2Instance', 'EBSVolume', 'NetworkInterface', 'SecurityGroup')
    active = 'Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped'
    queries = {
        'EC2Instance': ('describe-instances', 'instance-id',
                        'Reservations[].Instances[].{id: InstanceId, zustand: State.Name, typ: InstanceType, '
                        'abbild: ImageId, gruppen: SecurityGroups[].GroupId, ' + _aws_tags('Tags') + '}'),
        'EBSVolume': ('describe-volumes', 'volume-id',
                      'Volumes[].{id: VolumeId, zustand: State, gib: Size, typ: VolumeType, '
                      'instanzen: Attachments[].InstanceId, ' + _aws_tags('Tags') + '}'),
        'NetworkInterface': ('describe-network-interfaces', 'network-interface-id',
                             'NetworkInterfaces[].{id: NetworkInterfaceId, zustand: Status, '
                             'instanz: Attachment.InstanceId, gruppen: Groups[].GroupId, '
                             + _aws_tags('TagSet') + '}'),
        'SecurityGroup': ('describe-security-groups', 'group-id',
                          'SecurityGroups[?GroupName!=`"default"`].{id: GroupId, name: GroupName, '
                          'ports: IpPermissions[].FromPort, ' + _aws_tags('Tags') + '}'),
        'ElasticIP': ('describe-addresses', 'allocation-id', 'Addresses[].{id: AllocationId, instanz: InstanceId}'),
    }

    def __init__(self, command, profile, region, ask=json_query):
        self.command, self.profile, self.region, self.ask = list(command), profile, region, ask

    def _describe(self, queries, kind, *filters):
        operation, _, query = self.queries[kind]
        argv = [*self.command, 'ec2', operation, '--profile', self.profile, '--region', self.region,
                '--output', 'json', *(['--filters', *filters] if filters else []), '--query', query]
        data = self.ask(argv)
        if not isinstance(data, list):
            raise QueryError('Die AWS CLI lieferte keine Liste.')
        result = [{'art': kind, **item} for item in data]
        queries.append({'befehl': shlex.join(argv), 'ergebnis': result})
        return result

    def inventory(self):
        """Bestand der Region lesen: nicht beendete Instanzen, Volumes, Schnittstellen, Gruppen, Elastic IPs."""
        queries = []
        items = self._describe(queries, 'EC2Instance', self.active)
        for kind in (*self.kinds[1:], 'ElasticIP'):
            items += self._describe(queries, kind)
        return {'abfragen': queries, 'basis': [], 'objekte': items,
                'eigene': [item for item in items if item.get('verwaltet') == MANAGER],
                'kennungen': sorted(f'{item["art"]}/{item["id"]}' for item in items)}

    def control(self, resources, run=None):
        """Prüfen, ob bekannte Ressourcen noch bestehen: nach Kennung und, mit run, nach dem Tag RunId.

        Eine Instanz im Zustand terminated gilt als entfernt.
        """
        queries, hits, instances = [], [], []
        for kind in self.kinds:
            known = sorted({resource['resource_id'] for resource in resources if resource['kind'] == kind})
            if not known:
                continue
            for item in self._describe(queries, kind, f'Name={self.queries[kind][1]},Values={",".join(known)}'):
                if kind == 'EC2Instance':
                    instances.append({'id': item['id'], 'zustand': item['zustand']})
                    if item['zustand'] == 'terminated':
                        continue
                hits.append({'art': kind, 'kennung': item['id'], 'name': item['id'], 'grund': 'Kennung vorhanden'})
        for kind in self.kinds if run else ():
            filters = [f'Name=tag:RunId,Values={run}', *([self.active] if kind == 'EC2Instance' else [])]
            for item in self._describe(queries, kind, *filters):
                hits.append({'art': kind, 'kennung': item['id'], 'name': item['id'],
                             'grund': 'Kennzeichnung des Laufs vorhanden'})
        return {'abfragen': queries, 'treffer': hits, 'instanzen': instances}


def seconds(start, end):
    return round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds(), 3)


def related(item):
    """Wovon ein direkt abgefragtes Objekt abhängt: Besitzer, gebundener Anspruch, Instanz, Gruppen."""
    links = [{'art': owner['art'], 'kennung': owner['uid']} for owner in item.get('besitzer') or []]
    if (item.get('anspruch') or {}).get('uid'):
        links.append({'art': 'PersistentVolumeClaim', 'kennung': item['anspruch']['uid']})
    links += [{'art': 'EC2Instance', 'kennung': value}
              for value in [*(item.get('instanzen') or []), item.get('instanz')] if value]
    links += [{'art': 'SecurityGroup', 'kennung': value} for value in item.get('gruppen') or []]
    return links


def compare(before, after):
    """Kennungen des Bestands nach dem Lauf mit dem Ausgangsbestand vergleichen."""
    return {'neu': sorted(set(after) - set(before)), 'verschwunden': sorted(set(before) - set(after))}


def stored_inventory(state_file, run_id):
    """Gespeichertes Inventar eines Laufs nur lesend aus der Zustandsdatei des Agenten holen."""
    path = Path(state_file)
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as connection:
            connection.row_factory = sqlite3.Row
            run = connection.execute('SELECT platform, phase, model_hash, updated_at FROM runs WHERE run_id = ?',
                                     (run_id,)).fetchone()
            if run is None:
                return None
            operations = [dict(row) for row in connection.execute(
                'SELECT operation_id AS kennung, kind AS art, status AS zustand, error_code AS fehlercode, '
                'stage AS stufe, started_at AS begonnen_utc, updated_at AS stand_utc FROM operations '
                'WHERE run_id = ? ORDER BY started_at, operation_id', (run_id,))]
            resources = []
            for row in connection.execute(
                    'SELECT kind, name, resource_id, scope, details FROM resources WHERE run_id = ? '
                    'ORDER BY kind, resource_id, scope', (run_id,)):
                resource = dict(row)
                details = json.loads(resource.pop('details'))
                if details:
                    resource['details'] = details
                resources.append(resource)
    except (sqlite3.Error, ValueError) as error:
        raise QueryError('Die Zustandsdatei des Agenten ist nicht lesbar.') from error
    return {'lauf': run_id, 'plattform': run['platform'], 'phase': run['phase'],
            'modell_hash': run['model_hash'], 'stand_utc': run['updated_at'],
            'operationen': operations, 'ressourcen': resources}


def guest_script(model):
    """Befehle der Gastprüfung; sie laufen über SSH in der Maschine und ändern dort nichts."""
    service = model['vm']['testService']
    url = f'http://127.0.0.1:{int(service["port"])}{service["path"]}'
    return f"""echo '## zeit'; date -u +%Y-%m-%dT%H:%M:%SZ
echo '## hostname'; hostname
echo '## benutzer'; id -un
echo '## vcpu'; nproc
echo '## speicher'; grep MemTotal /proc/meminfo; lsmem -b --summary=only 2>/dev/null | grep -i 'online memory'
echo '## disk'; lsblk -b -o NAME,TYPE,SIZE,MOUNTPOINT; lsblk -b -P -o NAME,TYPE,SIZE,PKNAME,MOUNTPOINT
echo '## dienst'; systemctl is-active testdienst.service
echo '## http'; python3 -c '
import urllib.request
try:
    response = urllib.request.urlopen("{url}", timeout=5)
    print(response.status)
    print(response.read(4096).decode("utf-8", "replace").rstrip())
except Exception as error:
    print("fehler", type(error).__name__)
'
echo '## ende'
"""


def guest_checks(text, model):
    """Ausgabe der Gastprüfung lesen und mit der Definition vergleichen.

    Ein nicht ermittelter Wert gilt als fehlend, nicht als bestanden.
    """
    sections, current = {}, None
    for line in text.splitlines():
        if line.startswith('## '):
            current = sections.setdefault(line[3:].strip(), [])
        elif current is not None and line.strip():
            current.append(line.strip())

    def first(name):
        return next(iter(sections.get(name, [])), None)

    def number(name, pattern):
        found = (re.search(pattern, line) for line in sections.get(name, []))
        return next((int(match.group(1)) for match in found if match), None)

    devices = [dict(re.findall(r'(\w+)="([^"]*)"', line)) for line in sections.get('disk', []) if 'NAME="' in line]
    root = next((device for device in devices if device.get('MOUNTPOINT') == '/'), None)
    disk = root and next((device for device in devices if device.get('TYPE') == 'disk'
                          and device['NAME'] == (root.get('PKNAME') or root['NAME'])
                          and device.get('SIZE', '').isdigit()), None)
    http = sections.get('http', [])
    values = {
        'ende_erreicht': 'ende' in sections, 'hostname': first('hostname'), 'benutzer': first('benutzer'),
        'vcpu': number('vcpu', r'^(\d+)$'),
        'speicher_bytes': number('speicher', r'online memory:\s*(\d+)'),
        'mem_total_kib': number('speicher', r'MemTotal:\s*(\d+)\s*kB'),
        'disk': disk['NAME'] if disk else None, 'disk_bytes': int(disk['SIZE']) if disk else None,
        'dienst': first('dienst'),
        'http_status': int(http[0]) if http and http[0].isdigit() else None,
        'http_inhalt': '\n'.join(http[1:]) if len(http) > 1 else None,
    }
    limits, service = model['vm']['resources'], model['vm']['testService']

    def exact(name, value, expected):
        return {'kontrolle': name, 'zustand': 'bestanden' if value == expected else 'fehler',
                'wert': value, 'erwartet': expected}

    def minimum(name, value, required, unit):
        state = 'fehlt' if value is None else 'bestanden' if value >= required else 'fehler'
        return {'kontrolle': name, 'zustand': state, 'wert': value, 'erwartet': f'mindestens {required} {unit}'}

    return values, [
        exact('Ausgabe der Gastprüfung vollständig', values['ende_erreicht'], True),
        exact('Anmeldung als Benutzer der Definition', values['benutzer'], model['vm']['ssh']['username']),
        minimum('Virtuelle Prozessoren der Maschine', values['vcpu'], int(limits['minVcpus']), 'vCPU'),
        minimum('Arbeitsspeicher der Maschine', values['speicher_bytes'],
                int(limits['minMemoryMiB']) * 2**20, 'Bytes'),
        minimum('Datenträger der Maschine', values['disk_bytes'], int(limits['minDiskGiB']) * 2**30, 'Bytes'),
        exact('Testdienst aktiv', values['dienst'], 'active'),
        exact('HTTP-Antwort im Gast', [values['http_status'], values['http_inhalt']],
              [service['expectedStatus'], service['expectedBody']]),
    ]


def previous_run_problem(target, series, number):
    """Eine formale Serie besteht aus aufeinanderfolgenden gültigen Läufen. Probeläufe sind frei."""
    if '-serie-' not in series or number == 1:
        return None
    previous = f'{series}-{number - 1:02}'
    try:
        result = json.loads((Path(target)/series/previous/'ergebnis.json').read_text(encoding='utf-8'))
        valid = result.get('ergebnis') == 'gültig'
    except (OSError, ValueError, AttributeError):
        valid = False
    return None if valid else (
        f'Für den vorherigen Lauf {previous} liegt kein gültiges Ergebnis vor. '
        'Nach einem Fehler beginnt die Serie mit einem neuen Seriennamen wieder bei Lauf 1.')


class Run:
    """Ein Messlauf: Voraussetzungen, Ablauf nach Messplan, Belege und Auswertung."""

    def __init__(self, args):
        self.args = args
        self.names = names(args.platform, args.serie, args.lauf)
        self.machine = self.names['machine']
        self.folder = args.ziel.resolve()/args.serie/self.machine
        self.phase = 'Vorbereitung'
        self.started = False
        self.records, self.written = [], 0
        self.checks, self.deviations, self.operations, self.generations = [], [], [], []
        self.marks, self.events, self.capacity = {}, {}, {}
        self.final = None
        self.shown = (None, 0.0)
        self.platform = (Kubevirt(args.kubectl_command, self.ask) if args.platform == 'kubevirt'
                         else Aws(args.aws_command, args.aws_profile, args.aws_region, self.ask))

    # Protokoll und Belege

    def log(self, record, kind='Messung', output=None, **extra):
        """Einen ausgeführten Befehl für befehle.jsonl festhalten, ohne seine Standardausgabe."""
        entry = {'phase': self.phase, 'art': kind, 'befehl': record['befehl'], **extra,
                 **{key: record[key] for key in ('start_utc', 'ende_utc', 'dauer_s', 'exitcode')},
                 'ausgabe': output, 'stderr': scrub(record['stderr'])[-2000:]}
        self.records.append(entry)
        if self.started:
            self.flush()
        return entry

    def flush(self):
        with (self.folder/'befehle.jsonl').open('a', encoding='utf-8', newline='') as stream:
            for entry in self.records[self.written:]:
                stream.write(json.dumps(entry, ensure_ascii=False) + '\n')
        self.written = len(self.records)

    def write(self, name, text):
        """Eine Belegdatei anlegen. Bestehende Dateien werden nie überschrieben."""
        target = self.folder/name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('x', encoding='utf-8', newline='') as stream:
            stream.write(text)

    def write_json(self, name, value):
        self.write(name, json.dumps(value, ensure_ascii=False, indent=2) + '\n')

    def check(self, name, passed, value=None):
        """Eine Kontrolle festhalten. Die erste nicht bestandene Kontrolle hält den Lauf an."""
        self.checks.append({'phase': self.phase, 'kontrolle': name,
                            'zustand': 'bestanden' if passed else 'fehler', 'wert': value})
        if not passed:
            detail = '' if value is None else f' (Wert: {json.dumps(value, ensure_ascii=False)})'
            raise RunFailure(f'{name}: nicht erfüllt{detail}')

    # Aufrufe

    def ask(self, argv):
        return json_query(argv, log=self.log)

    def agent(self, *arguments):
        config = ['--config', str(self.args.config.resolve())] if self.args.config else []
        return [sys.executable, '-m', 'agent', *config, *arguments]

    def agent_json(self, *arguments):
        record = run_command(self.agent(*arguments), timeout=120, cwd=ROOT)
        self.log(record)
        if record['exitcode'] != 0:
            raise Precondition(f'Der Agent meldet bei {arguments[0]} einen Fehler: '
                               f'{message(record) or "ohne Meldung"}')
        try:
            return record['stdout'], json.loads(record['stdout'])
        except ValueError:
            raise Precondition(f'Der Agent lieferte bei {arguments[0]} kein JSON.') from None

    def git(self, *arguments):
        record = run_command(['git', '-C', str(ROOT), *arguments], timeout=30)
        self.log(record)
        return record['stdout'].rstrip() if record['exitcode'] == 0 else None

    def read_line(self, prompt):
        try:
            return input(prompt)
        except EOFError:
            raise RunFailure('Die Eingabe wurde beendet, bevor der Befehl eingetippt war.') from None

    # Vorbereitung

    def check_preconditions(self):
        """Alles prüfen, was vor dem Start gelten muss. Diese Prüfungen schreiben nichts."""
        args = self.args
        if self.folder.exists():
            raise Precondition(f'Der Laufordner {self.folder} besteht bereits. Er wird nicht überschrieben.')
        problem = previous_run_problem(args.ziel, args.serie, args.lauf)
        if problem:
            raise Precondition(problem)
        if not args.definition.is_file():
            raise Precondition(f'Die Definition {args.definition} wurde nicht gefunden.')
        try:
            self.model = load_model(args.definition)
        except ModelValidationError as error:
            raise Precondition('Die Definition ist ungültig: ' + '; '.join(error.errors)) from None
        if not args.ssh_key.is_file():
            raise Precondition(f'Der SSH-Schlüssel {args.ssh_key} wurde nicht gefunden.')
        try:
            self.state_file = load_config(args.config or default_config_path(args.platform))['stateFile']
        except ConfigurationError as error:
            raise Precondition(f'Die Agent-Konfiguration ist nicht verwendbar: {error}') from None
        self.overview_text, overview = self.agent_json('status', '--json')
        runs = overview.get('runs', [])
        if any(run['runId'] == self.machine for run in runs):
            raise Precondition(f'Der Name {self.machine} wurde schon verwendet. '
                               'Ein Messlauf braucht einen neuen Namen: nächste Laufnummer oder neuer Serienname.')
        present = [f'{run["runId"]} ({run["platform"]}, {run["storedPhase"]})'
                   for run in runs if run['storedPhase'] != 'absent']
        if present:
            raise Precondition('Es bestehen noch Lernumgebungen: ' + ', '.join(present)
                               + '. Zuerst abbauen, zum Beispiel mit python -m agent delete --name <Name>.')
        self.platform_text, status = self.agent_json('platform-status', '--platform', args.platform, '--json')
        status = status['status']
        if args.platform == 'kubevirt':
            if status['kubevirtPhase'] != 'Deployed' or not status['nodes'] \
                    or not all(node['ready'] for node in status['nodes']):
                raise Precondition('Die lokale Plattform ist nicht bereit: Knoten und KubeVirt prüfen.')
        else:
            active = [f'{item["id"]} ({item["state"]})' for item in status['instances']
                      if item['state'] != 'terminated']
            if active:
                raise Precondition('Es bestehen noch gekennzeichnete EC2-Instanzen: ' + ', '.join(active))
        try:
            self.baseline = self.platform.inventory()
        except QueryError as error:
            raise Precondition(str(error)) from None
        if self.baseline['eigene']:
            found = [f'{item["art"]} {item.get("name") or item["id"]}' for item in self.baseline['eigene']]
            raise Precondition('Der Ausgangsbestand ist nicht frei. Auf der Plattform bestehen noch '
                               f'{len(found)} Objekte des Agenten: ' + ', '.join(found[:8]))

    def start(self):
        """Laufordner anlegen und festhalten, womit der Lauf arbeitet."""
        args = self.args
        try:
            self.folder.mkdir(parents=True)
        except OSError as error:
            raise Precondition(f'Der Laufordner {self.folder} konnte nicht angelegt werden: '
                               f'{error.strerror}') from None
        self.started = True
        self.flush()
        try:
            self.definition_shown = args.definition.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            self.definition_shown = str(args.definition)
        cloud = cloud_init(resource_name(self.machine), self.model['vm'])
        self.write('cloud-init.yaml', cloud)
        commit = self.git('rev-parse', 'HEAD')
        changed = self.git('status', '--porcelain', '--untracked-files=no')
        if commit is None or changed is None:
            self.deviations.append('Der Git-Stand des Repositorys wurde nicht ermittelt.')
        elif changed:
            self.deviations.append('Das Repository enthält nicht committete Änderungen an versionierten Dateien.')
        sync = run_command(['timedatectl', 'show', '--property=NTPSynchronized'], timeout=10)
        self.log(sync)
        sync = sync['stdout'].strip() if sync['exitcode'] == 0 else None
        if sync != 'NTPSynchronized=yes':
            self.deviations.append('Die Zeitsynchronisation des Hosts ist nicht bestätigt.')
        if args.platform == 'kubevirt':
            image = {'url': IMAGE_URL, 'sha256_herausgeber': IMAGE_SHA256}
            tools = {'direkte_abfragen': args.kubectl_command}
        else:
            from adapter.aws import IMAGE_ID, INSTANCE_TYPE
            image = {'ami': IMAGE_ID, 'instanztyp': INSTANCE_TYPE, 'region': args.aws_region}
            tools = {'direkte_abfragen': args.aws_command, 'aws_profil': args.aws_profile,
                     'aws_region': args.aws_region}
        hand = args.bedienung == 'hand'
        self.write_json('lauf.json', {
            'lauf': self.machine, 'serie': args.serie, 'nummer': args.lauf, 'plattform': args.platform,
            'vorbereitet_utc': utc_now(), 'host': socket.gethostname(), 'bedienung': args.bedienung,
            # --default: Ohne gesetzten Git-Namen liefert die Abfrage leer statt eines Fehlercodes.
            'person': (args.person or self.git('config', '--default', '', '--get', 'user.name')
                       or getpass.getuser()),
            'code': {'commit': commit, 'arbeitsverzeichnis_sauber': changed == '' if changed is not None else None,
                     'abweichende_dateien': changed_paths(changed or ''),
                     'messskript_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                     'beobachter_sha256': hashlib.sha256(PROBE.read_bytes()).hexdigest()},
            'definition': {'pfad': self.definition_shown,
                           'sha256': hashlib.sha256(args.definition.read_bytes()).hexdigest()},
            'cloud_init': {'datei': 'cloud-init.yaml', 'sha256': hashlib.sha256(cloud.encode('utf-8')).hexdigest()},
            'abbild': image,
            'konfiguration': str(args.config) if args.config else 'Standardkonfiguration der Plattform',
            'python': sys.version.split()[0], 'zeitabgleich': sync or 'nicht ermittelt',
            'systemlast': list(os.getloadavg()) if hasattr(os, 'getloadavg') else None,
            'namen': {'maschine': self.machine, 'operationen': self.names['operations']},
            'zeitgrenzen_s': {**{kind: getattr(args, f'{kind}_timeout') for kind in AGENT_TIMEOUTS},
                              'beobachter_nach_ready': PROBE_LIMIT, 'plattformabfrage': QUERY_TIMEOUT,
                              'ssh_verbindung': SSH_CONNECT, 'ssh_gesamt': SSH_LIMIT},
            'beobachter': {'skript': 'scripts/probe-http.py', 'intervall_s': PROBE_INTERVAL,
                           'anfrage_s': PROBE_REQUEST},
            'werkzeuge': {**tools, 'ssh': args.ssh_command, 'ssh_schluessel': str(args.ssh_key)},
            'regeln': {
                'aufbaudauer': 'Startmarker bis zur ersten erfolgreichen Antwort des unabhängigen Beobachters. '
                               'Der Beobachter startet, sobald der Agent ready meldet und den Endpunkt nennt.',
                'bedienhandlungen': 'Gezählt werden create, reset und delete. Statusabfragen, Gastprüfung, '
                                    'Inventar und Nachkontrolle führt das Messskript selbst aus.',
                'bedienzeit': ('Die Person tippt den gezeigten Befehl im Messskript ein. Die aktive Zeit läuft '
                               'von der Bestätigung mit Enter bis zum Absenden des richtigen Befehls. Die Eingabe '
                               'hat keine Tab-Vervollständigung und keinen Befehlsverlauf.') if hand else
                              'Nicht gemessen: Das Messskript startet die Befehle selbst.',
                'befehle': 'Ausgeführt wird der gezeigte Befehl, ergänzt um --operation-id, --timeout-seconds '
                           'und --json für das Protokoll.',
                'kosten': None if args.platform == 'kubevirt' else
                          f'Schätzung: Zeit vom Startmarker bis zum gemeldeten Abbau mal {AWS_USD_PER_HOUR} USD '
                          'je Stunde nach Kapitel 3.6.4 der Dokumentation. Kein abgerechneter Betrag.'}})
        self.write('ausgangsbestand/agent-status.json', self.overview_text)
        self.write('ausgangsbestand/plattformstatus.json', self.platform_text)
        self.write_json('ausgangsbestand/plattform.json', {
            'abfragen': self.baseline['abfragen'], 'basis': self.baseline['basis']})
        print(f'Messlauf {self.machine} auf {args.platform}. Voraussetzungen erfüllt.\n'
              f'Belege: {self.folder}', flush=True)

    # Bedienhandlungen

    def show(self, event):
        """Fortschritt des Agenten knapp am Terminal zeigen; gleiche Meldungen höchstens alle 30 s."""
        name = event.get('event')
        detail = {'waiting': f': {event.get("vmState")}, Zeitlimit in {event.get("remainingSeconds")} s',
                  'waiting_for_deletion': f': noch {event.get("knownResources")} Ressourcen',
                  'error': f': {event.get("code")}'}.get(name, '')
        key = (name, event.get('vmState'), event.get('knownResources'))
        if key == self.shown[0] and time.monotonic() - self.shown[1] < 30:
            return
        self.shown = (key, time.monotonic())
        print(f'  {str(event.get("timeUtc", ""))[11:19]} {name}{detail}', flush=True)

    def start_probe(self, url, output):
        argv = [sys.executable, str(PROBE), url, '--run-id', self.machine, '--output', str(self.folder/output),
                '--timeout', str(PROBE_LIMIT), '--interval', str(PROBE_INTERVAL),
                '--request-timeout', str(PROBE_REQUEST)]
        record = {'befehl': argv, 'start_utc': utc_now()}
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
        return process, record, time.monotonic()

    def finish_probe(self, probe, output):
        """Auf den Beobachter warten und den Zeitpunkt der ersten erfolgreichen Antwort liefern."""
        if probe is None:
            return None
        process, record, began = probe
        try:
            _, stderr = process.communicate(timeout=PROBE_LIMIT + 30)
        except subprocess.TimeoutExpired:
            process.kill()
            _, stderr = process.communicate()
        record.update(exitcode=process.returncode, stderr=stderr or '', ende_utc=utc_now(),
                      dauer_s=round(time.monotonic() - began, 3))
        self.log(record, 'Messung', output)
        if process.returncode != 0:
            return None
        rows = [json.loads(line) for line in (self.folder/output).read_text(encoding='utf-8').splitlines()]
        return next((row['time_utc'] for row in rows if row.get('event') == 'ready_observed'), None)

    def stream(self, kind, argv, timeout, typed):
        """Agentenbefehl ausführen, seine JSON-Zeilen unverändert ablegen und bei ready den Beobachter starten."""
        events, probe, stopped, interrupted = [], None, [], False
        record = {'befehl': argv, 'start_utc': utc_now()}
        self.marks[f'{kind}_gestartet'] = record['start_utc']
        began = time.monotonic()
        with (self.folder/f'{kind}.jsonl').open('x', encoding='utf-8', newline='') as log, \
                tempfile.TemporaryFile('w+', encoding='utf-8') as errors:
            process = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=errors, text=True, encoding='utf-8', errors='replace')

            def stop():
                stopped.append(True)
                process.send_signal(signal.SIGINT)

            guard = threading.Timer(timeout + GRACE, stop)
            guard.daemon = True
            guard.start()
            try:
                for line in process.stdout:
                    log.write(line)
                    log.flush()
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    events.append(event)
                    self.show(event)
                    if event.get('event') == 'ready' and event.get('httpUrl') and kind in READINESS and not probe:
                        probe = self.start_probe(event['httpUrl'], f'http-{kind}.jsonl')
                process.wait()
            except KeyboardInterrupt:
                # Das Terminal stellt Ctrl+C auch dem Agenten zu. Er sichert seinen Zustand selbst.
                interrupted = True
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    process.send_signal(signal.SIGINT)
                    process.wait()
            finally:
                guard.cancel()
            errors.seek(0)
            record.update(exitcode=process.returncode, stderr=errors.read(), ende_utc=utc_now(),
                          dauer_s=round(time.monotonic() - began, 3))
        self.marks[f'{kind}_beendet'] = record['ende_utc']
        extra = {'vom_messskript_angehalten': True} if stopped else {}
        self.log(record, 'Bedienhandlung', f'{kind}.jsonl', eingabe=typed, **extra)
        if interrupted:
            if probe:
                probe[0].kill()
            raise KeyboardInterrupt
        return events, record, probe

    def operate(self, kind, shown_words, real_words):
        """Eine Bedienhandlung zeigen, bei Handbedienung eintippen lassen, ausführen und beobachten."""
        self.phase = kind
        timeout = getattr(self.args, f'{kind}_timeout')
        shown = ['python', '-m', 'agent', *(['--config', str(self.args.config)] if self.args.config else []),
                 *shown_words, *(['--timeout-seconds', str(timeout)] if timeout != AGENT_TIMEOUTS[kind] else [])]
        entry = {'phase': kind, 'handlungen': 1, 'korrekturen': 0, 'warten_s': None, 'aktive_zeit_s': None}
        self.operations.append(entry)
        print(f'\nBedienhandlung {len(self.operations)} von 3: {kind}', flush=True)
        if self.args.bedienung == 'hand':
            print(f'Diesen Befehl selbst eintippen:\n  {shlex.join(shown)}', flush=True)
            waiting = time.monotonic()
            while self.read_line('Bereit? Nur Enter drücken, dann läuft die Zeit. ').strip():
                print('Bitte nur Enter drücken. Der Befehl wird erst danach eingetippt.', flush=True)
            marker, active = utc_now(), time.monotonic()
            entry['warten_s'] = round(active - waiting, 3)
            while True:
                try:
                    matches = shlex.split(self.read_line('$ ')) == shown
                except ValueError:
                    matches = False
                if matches:
                    break
                entry['korrekturen'] += 1
                print('Die Eingabe weicht vom gezeigten Befehl ab. Bitte noch einmal eintippen.', flush=True)
            entry['aktive_zeit_s'] = round(time.monotonic() - active, 3)
        else:
            marker = utc_now()
        self.marks[MARKERS[kind]] = marker
        argv = self.agent(*real_words, '--operation-id', self.names['operations'][kind],
                          '--timeout-seconds', str(timeout), '--json')
        events, record, probe = self.stream(kind, argv, timeout, shlex.join(shown))
        try:
            first = self.events[kind] = {}
            for event in events:
                first.setdefault(event.get('event'), event.get('timeUtc'))
            for (operation, name), mark in EVENT_MARKS.items():
                if operation == kind and first.get(name):
                    self.marks[mark] = first[name]
            self.check(f'Agent beendet {kind} mit Exitcode 0', record['exitcode'] == 0,
                       {'exitcode': record['exitcode'], 'meldung': message(record)})
            if kind in READINESS:
                self.check('Agent meldet ready', bool(first.get('ready')))
                observed = self.finish_probe(probe, f'http-{kind}.jsonl')
                probe = None
                self.check(f'Unabhängiger Beobachter sieht den Dienst innerhalb von {PROBE_LIMIT} s nach ready',
                           observed is not None)
                self.marks[READINESS[kind]] = observed
        finally:
            if probe:
                probe[0].kill()
        return events

    # Prüfungen und Inventar

    def status(self, output, kind):
        record = run_command(self.agent('status', '--name', self.machine, '--json'), timeout=180, cwd=ROOT)
        self.write(output, record['stdout'])
        self.log(record, kind, output)
        found = []
        for line in record['stdout'].splitlines():
            try:
                found.append(json.loads(line))
            except ValueError:
                pass
        status = next((event for event in reversed(found)
                       if isinstance(event, dict) and event.get('event') == 'status'), None)
        self.check('Statusabfrage des Agenten', record['exitcode'] == 0 and status is not None,
                   {'exitcode': record['exitcode'], 'meldung': message(record)})
        return status

    def machine_check(self, label):
        """Laufenden Zustand, Anmeldung, Kapazität und Testdienst prüfen."""
        status = self.status(f'status-{label}.jsonl', 'Prüfung')
        self.check('Gespeicherter Zustand ready', status.get('storedPhase') == 'ready', status.get('storedPhase'))
        self.check('VM läuft und ist bereit', status.get('vmReady') is True and status.get('vmiPhase') == 'Running',
                   [status.get('vmState'), status.get('vmiPhase'), status.get('vmReady')])
        self.check('Agent bestätigt den HTTP-Dienst', status.get('serviceReady') is True)
        self.check('Status nennt den SSH-Zugang', bool(status.get('sshHost') and status.get('sshPort')))
        argv = [*self.args.ssh_command, '-i', str(self.args.ssh_key), '-o', 'BatchMode=yes',
                '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=accept-new',
                '-o', f'UserKnownHostsFile={self.folder/("known_hosts-" + label)}',
                '-o', f'ConnectTimeout={SSH_CONNECT}', '-p', str(status['sshPort']),
                f'{self.model["vm"]["ssh"]["username"]}@{status["sshHost"]}', 'bash -s']
        record = run_command(argv, timeout=SSH_LIMIT, stdin=guest_script(self.model))
        self.write(f'ssh-{label}.txt', record['stdout'])
        self.log(record, 'Prüfung', f'ssh-{label}.txt')
        self.check('SSH-Anmeldung', record['exitcode'] == 0,
                   {'exitcode': record['exitcode'], 'meldung': message(record)})
        self.capacity[label], checks = guest_checks(record['stdout'], self.model)
        for check in checks:
            if check['zustand'] == 'fehlt':
                self.checks.append({'phase': self.phase, **check})
                self.deviations.append(f'{check["kontrolle"]} ({label}): Wert nicht ermittelt.')
            else:
                self.check(check['kontrolle'], check['zustand'] == 'bestanden', check['wert'])
        return status

    def inventory(self, name):
        """Inventar in drei Teilen sichern: Status des Agenten, gespeichertes Inventar, direkte Abfrage."""
        status = self.status(f'{name}/status.jsonl', 'Messung')
        stored = stored_inventory(self.state_file, self.machine)
        self.write_json(f'{name}/gespeichert.json', stored)
        direct = self.platform.inventory()
        self.write_json(f'{name}/plattform.json', {'abfragen': direct['abfragen'], 'basis': direct['basis']})
        resources = {}
        for resource in [*(stored or {}).get('ressourcen', []), *status['resources']]:
            known = resources.setdefault(resource['resource_id'], {'details': {}})
            known.update({**resource, 'details': {**known['details'], **resource.get('details', {})}})
        own = {item['uid'] for item in direct['eigene'] if 'uid' in item}
        visible = [*direct['eigene'], *(item for item in direct['objekte'] if item['art'] == 'PersistentVolume'
                                        and (item.get('anspruch') or {}).get('uid') in own)]
        unknown = [item for item in visible if (item.get('uid') or item['id']) not in resources]
        for item in unknown:
            identifier = item.get('uid') or item['id']
            resources[identifier] = {'kind': item['art'], 'name': item.get('name') or identifier,
                                     'resource_id': identifier, 'scope': item.get('namespace', ''), 'details': {}}
        if unknown:
            self.deviations.append(f'{name}: Die direkte Abfrage zeigt {len(unknown)} Objekte, die im Inventar '
                                   'des Agenten fehlen: ' + ', '.join(f'{item["art"]} {item.get("name") or item["id"]}'
                                                                      for item in unknown))
        missing = [kind for kind in self.platform.kinds
                   if kind not in {resource['kind'] for resource in status['resources']}]
        if missing:
            self.deviations.append(f'{name}: Im Status des Agenten fehlen erwartete Ressourcenarten: '
                                   + ', '.join(missing))
        self.check('Gespeichertes Inventar vorhanden', bool(stored and stored['ressourcen']))
        generation = {'ressourcen': list(resources.values()), 'objekte': direct['objekte'],
                      'modell_hash': status.get('modelHash')}
        self.generations.append(generation)
        print(f'Inventar gesichert: {name} ({len(generation["ressourcen"])} Ressourcen)', flush=True)
        return generation

    def note_folders(self, control):
        for folder in control.get('verzeichnisse', []):
            if folder['zustand'] == 'Pfad nicht bekannt':
                self.deviations.append(f'Für das Volume {folder["volume"]} ist kein Datenverzeichnis bekannt; '
                                       'geprüft wurden Kennung und Name.')

    def reset_proof(self, before, status):
        """Belegen, dass der Reset alles Alte entfernt und aus derselben Definition neu erstellt hat."""
        control = self.platform.control(before['ressourcen'])
        self.note_folders(control)
        self.write_json('nach-reset/plattform.json', control)
        old = sorted(resource['resource_id'] for resource in before['ressourcen'])
        new = sorted(resource['resource_id'] for resource in status['resources'])
        common = sorted(set(old) & set(new))
        self.write_json('nach-reset/vergleich.json', {
            'kennungen_vor_reset': old, 'kennungen_nach_reset': new, 'gemeinsame_kennungen': common,
            'modell_hash_vor_reset': before['modell_hash'], 'modell_hash_nach_reset': status.get('modelHash'),
            'treffer': control['treffer']})
        self.check('Ressourcen der ersten Erstellung sind entfernt', not control['treffer'], control['treffer'])
        self.check('Nach dem Reset bestehen nur neue Kennungen', bool(new) and not common, common)
        self.check('Modell-Hash vor und nach dem Reset gleich',
                   bool(before['modell_hash']) and before['modell_hash'] == status.get('modelHash'))

    def final_control(self):
        """Ressourcenabschluss: Status des Agenten, bekannte Kennungen beider Erstellungen, Bestandsvergleich."""
        status = self.status('status-nach-delete.jsonl', 'Prüfung')
        self.check('Gespeicherter Zustand absent', status.get('storedPhase') == 'absent', status.get('storedPhase'))
        self.check('Agent meldet keine Ressourcen mehr',
                   status.get('resources') == [] and status.get('vmState') == 'Absent',
                   [status.get('vmState'), len(status.get('resources') or [])])
        resources = [resource for generation in self.generations for resource in generation['ressourcen']]
        control = self.platform.control(resources, run=self.machine)
        self.note_folders(control)
        after = self.platform.inventory()
        difference = compare(self.baseline['kennungen'], after['kennungen'])
        self.marks['nachkontrolle_fertig'] = utc_now()
        self.final = control
        self.write_json('nachkontrolle/plattform.json', {
            'kontrolle': control, 'bestand': {'abfragen': after['abfragen'], 'basis': after['basis']}})
        self.write_json('nachkontrolle/vergleich.json', {
            'treffer': control['treffer'], **difference, 'basisressourcen': after['basis']})
        if difference['verschwunden']:
            self.deviations.append('Gegenüber dem Ausgangsbestand fehlen Objekte, die nicht zum Lauf gehören: '
                                   + ', '.join(difference['verschwunden']))
        self.check('Keine bekannte Ressource des Laufs ist mehr vorhanden', not control['treffer'], control['treffer'])
        self.check('Kein neuer Bestand gegenüber dem Ausgangsbestand', not difference['neu'], difference['neu'])

    # Ablauf und Auswertung

    def phases(self):
        name = ['--name', self.machine]
        create = ['--platform', self.args.platform, *name]
        events = self.operate('create', ['create', self.definition_shown, *create],
                              ['create', str(self.args.definition.resolve()), *create])
        self.check('Agent bestätigt VM und HTTP-Dienst',
                   any(event.get('event') == 'ready' and event.get('serviceReady') is True for event in events))
        self.phase = 'status und SSH'
        self.machine_check('nach-create')
        self.phase = 'reset'
        first = self.inventory('inventar-vor-reset')
        events = [event.get('event') for event in self.operate('reset', ['reset', *name], ['reset', *name])]
        self.check('Agent bestätigt den Abbau vor der Neuerstellung', 'reset_recreating' in events)
        self.check('Agent meldet den Reset als abgeschlossen', 'reset_completed' in events)
        self.reset_proof(first, self.machine_check('nach-reset'))
        self.phase = 'delete'
        self.inventory('inventar-vor-delete')
        events = self.operate('delete', ['delete', *name], ['delete', *name])
        self.check('Agent meldet den vollständigen Abbau',
                   any(event.get('event') == 'deleted' and event.get('alreadyAbsent') is False for event in events))
        self.final_control()

    def execute(self):
        failure = interrupted = None
        try:
            self.phases()
        except (RunFailure, QueryError) as error:
            failure = str(error)
        except KeyboardInterrupt:
            failure, interrupted = 'Der Lauf wurde mit Ctrl+C unterbrochen.', True
        return self.evaluate(failure, interrupted)

    def evaluate(self, failure, interrupted):
        """Zeiten, Bedienaufwand, Ressourcenabschluss und Ergebnis zusammenführen."""
        failed_phase, self.phase = self.phase, 'Auswertung'
        marks = self.marks
        durations = {name: seconds(marks[start], marks[end]) for name, start, end in (
            ('aufbau', 'startmarker', 'erste_readiness'),
            ('aufbau_bis_agent_ready', 'startmarker', 'agent_ready_create'),
            ('reset', 'resetbeginn', 'zweite_readiness'),
            ('reset_abbau', 'resetbeginn', 'interner_abbau'),
            ('reset_neuaufbau', 'interner_abbau', 'zweite_readiness'),
            ('abbau', 'abbaustart', 'abbau_gemeldet'),
            ('abbau_mit_nachkontrolle', 'abbaustart', 'nachkontrolle_fertig'),
            ('gesamt', 'startmarker', 'nachkontrolle_fertig'),
            *((f'{kind}_befehl', f'{kind}_gestartet', f'{kind}_beendet') for kind in AGENT_TIMEOUTS),
        ) if start in marks and end in marks}
        self.write_json('zeiten.json', {
            'zeitquelle': f'Systemuhr von {socket.gethostname()} in UTC; Dauern aus den Zeitstempeln',
            'marken': dict(sorted(marks.items(), key=lambda item: datetime.fromisoformat(item[1]))),
            'dauern_s': durations, 'bedienung': self.operations, 'ereignisse': self.events})
        hits = {hit['kennung'] for hit in self.final['treffer']} if self.final else set()
        terminated = {item['id'] for item in (self.final or {}).get('instanzen', [])
                      if item['zustand'] == 'terminated'}
        resources = []
        for number, generation in enumerate(self.generations, 1):
            objects = {item.get('uid') or item['id']: item for item in generation['objekte']}
            for resource in generation['ressourcen']:
                identifier = resource['resource_id']
                state = ('nicht geprüft' if self.final is None else 'vorhanden' if identifier in hits
                         else 'terminated' if identifier in terminated else 'entfernt')
                resources.append({'erstellung': number, 'art': resource['kind'], 'kennung': identifier,
                                  'name': resource['name'], 'bezug': related(objects.get(identifier, {})),
                                  'endzustand': state})
        rest = None
        if failure:
            try:
                rest = stored_inventory(self.state_file, self.machine)
            except QueryError:
                self.deviations.append('Die Restressourcen konnten nicht aus der Zustandsdatei gelesen werden.')
        cost = None
        if self.args.platform == 'aws' and 'startmarker' in marks and 'abbau_gemeldet' in marks:
            runtime = seconds(marks['startmarker'], marks['abbau_gemeldet'])
            cost = {'laufzeit_s': runtime, 'usd_je_stunde': AWS_USD_PER_HOUR,
                    'usd': round(runtime / 3600 * AWS_USD_PER_HOUR, 5), 'art': 'Schätzung, kein abgerechneter Betrag'}
        valid = failure is None
        files = sorted(path.relative_to(self.folder).as_posix() for path in self.folder.rglob('*') if path.is_file())
        self.write_json('ergebnis.json', {
            'lauf': self.machine, 'plattform': self.args.platform, 'ergebnis': 'gültig' if valid else 'ungültig',
            'abgeschlossen_utc': utc_now(),
            'fehler': [] if valid else [{'phase': failed_phase, 'meldung': failure}],
            'abweichungen': self.deviations, 'kontrollen': self.checks,
            'bedienung': {'art': self.args.bedienung, 'phasen': self.operations},
            'dauern_s': durations, 'kapazitaet': self.capacity, 'ressourcen': resources,
            'restressourcen': rest and {'phase': rest['phase'], 'ressourcen': rest['ressourcen']},
            'kosten': cost, 'belege': files})
        self.write('SHA256SUMS', ''.join(
            f'{hashlib.sha256((self.folder/name).read_bytes()).hexdigest()}  {name}\n'
            for name in sorted([*files, 'ergebnis.json'])))
        print(f'\nErgebnis: {"gültig" if valid else "ungültig"}', flush=True)
        for label, name in (('Aufbau', 'aufbau'), ('Reset', 'reset'), ('Abbau', 'abbau'),
                            ('Abbau mit Nachkontrolle', 'abbau_mit_nachkontrolle')):
            if name in durations:
                print(f'{label}: {durations[name]} s', flush=True)
        active = [f'{entry["phase"]} {entry["aktive_zeit_s"]} s' for entry in self.operations
                  if entry['aktive_zeit_s'] is not None]
        if active:
            print('Aktive Bedienzeit: ' + ', '.join(active), flush=True)
        for text in self.deviations:
            print(f'Abweichung: {text}', flush=True)
        if not valid:
            print(f'Fehler in Phase {failed_phase}: {failure}', flush=True)
            if 'create_gestartet' not in marks:
                print('Der Lauf wurde angehalten. Es wurde noch nichts erstellt.', flush=True)
            else:
                print('Der Lauf wurde angehalten. Es wurde nichts aufgeräumt.\n'
                      f'Zustand ansehen: python -m agent status --name {self.machine}', flush=True)
            if rest and rest['ressourcen']:
                print(f'Bekannte Restressourcen: {len(rest["ressourcen"])}, siehe ergebnis.json', flush=True)
        print(f'Belege: {self.folder}', flush=True)
        return 0 if valid else 130 if interrupted else 1


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('Die Zeitgrenze muss positiv sein.')
    return number


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, epilog=EXAMPLES,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--platform', required=True, choices=tuple(PREFIXES), help='Zielplattform')
    parser.add_argument('--serie', required=True, help='Name der Serie, zum Beispiel kv-serie-20261207')
    parser.add_argument('--lauf', required=True, type=int, help='Nummer des Laufs in der Serie, ab 1')
    parser.add_argument('--bedienung', choices=('hand', 'automatisch'), default='hand',
                        help='hand: Die Person tippt create, reset und delete selbst, die aktive Zeit '
                             'wird gemessen. automatisch: ohne Eingabe, aktive Zeit nicht gemessen')
    parser.add_argument('--definition', type=Path, default=ROOT/'modell/beispiele/referenz.yaml',
                        help='YAML-Definition der Lernumgebung (Standard: modell/beispiele/referenz.yaml)')
    parser.add_argument('--config', type=Path,
                        help='Agent-Konfiguration; ohne Angabe gilt die Standardkonfiguration der Plattform')
    parser.add_argument('--ziel', type=Path, default=ROOT/'docs/messungen/laeufe',
                        help='Ordner, in dem der Laufordner entsteht (Standard: docs/messungen/laeufe)')
    parser.add_argument('--person', help='Name der ausführenden Person für das Protokoll')
    for name, default in (('create', 900), ('reset', 1200), ('delete', 300)):
        parser.add_argument(f'--{name}-timeout', type=positive, default=default,
                            help=f'Zeitgrenze des Agenten für {name} in Sekunden (Standard: {default})')
    parser.add_argument('--ssh-key', type=Path, default=Path.home()/'.ssh/diplomarbeit-referenz',
                        help='Privater Schlüssel für die Gastprüfung; protokolliert wird nur der Pfad')
    parser.add_argument('--ssh-command', nargs='+', default=['ssh'], help='Programm und feste Argumente für ssh')
    parser.add_argument('--kubectl-command', nargs='+', default=['microk8s', 'kubectl'],
                        help='Programm und feste Argumente für kubectl')
    parser.add_argument('--aws-command', nargs='+', default=['aws'],
                        help='Programm und feste Argumente für die AWS CLI')
    parser.add_argument('--aws-profile', default='diplomarbeit', help='AWS-Profil der direkten Abfragen')
    parser.add_argument('--aws-region', default='us-east-1', help='AWS-Region der direkten Abfragen')
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding='utf-8')
    args = build_parser().parse_args(argv)
    try:
        try:
            run = Run(args)
        except ValueError as error:
            raise Precondition(str(error)) from None
        run.check_preconditions()
        run.start()
    except Precondition as error:
        print(f'Voraussetzung fehlt: {error}\nEs wurde nichts gestartet und nichts geschrieben.', file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print('Vor dem Start abgebrochen. Es wurde nichts gestartet.', file=sys.stderr)
        return 130
    return run.execute()


if __name__ == '__main__':
    raise SystemExit(main())
