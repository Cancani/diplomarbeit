from datetime import datetime
import getpass
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))




SCRIPT = ROOT/'scripts/agent-messlauf.py'
PLATFORM = ROOT/'tests/fixtures/messlauf_plattform.py'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


messlauf = load('agent_messlauf', SCRIPT)
plattform = load('messlauf_plattform', PLATFORM)
probe = load('probe_http', ROOT/'scripts/probe-http.py')


class NameTests(unittest.TestCase):
    def test_machine_and_operations_are_derived_from_series_and_number(self):
        self.assertEqual(messlauf.names('kubevirt', 'kv-serie-20261207', 1), {
            'machine': 'kv-serie-20261207-01',
            'operations': {'create': 'create-kv-serie-20261207-01', 'reset': 'reset-kv-serie-20261207-01',
                           'delete': 'delete-kv-serie-20261207-01'}})
        self.assertEqual(messlauf.names('aws', 'aws-probe-20261208b', 12)['machine'], 'aws-probe-20261208b-12')

    def test_series_must_follow_the_agreed_pattern_and_match_the_platform(self):
        for platform, series, number in [
                ('kubevirt', 'aws-serie-20261207', 1), ('aws', 'kv-serie-20261207', 1),
                ('kubevirt', 'kv-s1', 1), ('kubevirt', 'kv-serie-2026127', 1),
                ('kubevirt', 'KV-serie-20261207', 1), ('kubevirt', 'kv-serie-20261307', 1),
                ('kubevirt', 'kv-serie-20261207', 0), ('kubevirt', 'kv-serie-20261207', 100)]:
            with self.subTest(platform=platform, series=series, number=number):
                with self.assertRaises(ValueError):
                    messlauf.names(platform, series, number)

    def test_only_a_formal_series_depends_on_the_previous_result(self):
        with tempfile.TemporaryDirectory() as folder:
            previous = Path(folder)/'kv-serie-20261207/kv-serie-20261207-01'
            previous.mkdir(parents=True)
            self.assertIn('kv-serie-20261207-01', messlauf.previous_run_problem(folder, 'kv-serie-20261207', 2))
            (previous/'ergebnis.json').write_text(json.dumps({'ergebnis': 'gültig'}), encoding='utf-8')
            self.assertIsNone(messlauf.previous_run_problem(folder, 'kv-serie-20261207', 2))
            self.assertIsNotNone(messlauf.previous_run_problem(folder, 'kv-serie-20261207', 3))
            self.assertIsNone(messlauf.previous_run_problem(folder, 'kv-serie-20261207', 1))
            self.assertIsNone(messlauf.previous_run_problem(folder, 'kv-probe-20261207', 2))

    def test_changed_paths_keep_their_first_character(self):
        self.assertEqual(messlauf.changed_paths(' M .gitattributes\nM  scripts/probe-http.py\n'),
                         ['.gitattributes', 'scripts/probe-http.py'])
        self.assertEqual(messlauf.changed_paths(''), [])

    def test_last_error_line_hides_account_numbers(self):
        self.assertEqual(messlauf.message({'stderr': 'Hinweis\n\nFehler für arn:aws:sts::123456789012:x\n'}),
                         'Fehler für arn:aws:sts::(zwölf Ziffern ausgeblendet):x')
        self.assertIsNone(messlauf.message({'stderr': ' \n'}))

    def test_help_names_the_required_arguments(self):
        result = subprocess.run([sys.executable, str(SCRIPT), '--help'], capture_output=True,
                                text=True, encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 0)
        for expected in ('--platform', '--serie', '--lauf', '--bedienung', 'Beispiele:', 'Exitcodes:',
                         '--serie kv-probe-JJJJMMTT --lauf 1'):
            self.assertIn(expected, result.stdout)
        self.assertEqual(result.stderr, '')


GUEST_OUTPUT = """## zeit
2026-12-07T09:05:00Z
## hostname
da-8beb7eb5d7b33216b28273f3
## benutzer
ubuntu
## vcpu
2
## speicher
MemTotal:        1992836 kB
Total online memory:         2147483648
## disk
NAME    TYPE        SIZE MOUNTPOINT
vda     disk 12884901888 
├─vda1  part 11810094592 /
├─vda14 part     4194304 
├─vda15 part   111149056 /boot/efi
└─vda16 part   957350400 /boot
vdb     disk     1048576 
NAME="vda" TYPE="disk" SIZE="12884901888" PKNAME="" MOUNTPOINT=""
NAME="vda1" TYPE="part" SIZE="11810094592" PKNAME="vda" MOUNTPOINT="/"
NAME="vda14" TYPE="part" SIZE="4194304" PKNAME="vda" MOUNTPOINT=""
NAME="vda15" TYPE="part" SIZE="111149056" PKNAME="vda" MOUNTPOINT="/boot/efi"
NAME="vda16" TYPE="part" SIZE="957350400" PKNAME="vda" MOUNTPOINT="/boot"
NAME="vdb" TYPE="disk" SIZE="1048576" PKNAME="" MOUNTPOINT=""
## dienst
active
## http
200
lernumgebung bereit
## ende
"""


class GuestCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT))
        from modell.validierung import load_model
        cls.model = load_model(ROOT/'modell/beispiele/referenz.yaml')

    def states(self, text):
        values, checks = messlauf.guest_checks(text, self.model)
        return values, {check['kontrolle']: check['zustand'] for check in checks}

    def test_reference_output_passes_all_checks(self):
        values, states = self.states(GUEST_OUTPUT)
        self.assertEqual(values, {
            'ende_erreicht': True, 'hostname': 'da-8beb7eb5d7b33216b28273f3', 'benutzer': 'ubuntu',
            'vcpu': 2, 'speicher_bytes': 2147483648, 'mem_total_kib': 1992836,
            'disk': 'vda', 'disk_bytes': 12884901888, 'dienst': 'active',
            'http_status': 200, 'http_inhalt': 'lernumgebung bereit'})
        self.assertEqual(set(states.values()), {'bestanden'})
        self.assertEqual(len(states), 7)

    def test_root_on_another_disk_name_is_found_through_the_mount_point(self):
        text = GUEST_OUTPUT.replace('vda', 'nvme0n1').replace('nvme0n11', 'nvme0n1p1')
        values, states = self.states(text)
        self.assertEqual((values['disk'], values['disk_bytes']), ('nvme0n1', 12884901888))
        self.assertEqual(states['Datenträger der Maschine'], 'bestanden')

    def test_a_missing_value_is_marked_as_missing_and_not_as_passed(self):
        text = GUEST_OUTPUT.replace('Total online memory:         2147483648\n', '')
        values, states = self.states(text)
        self.assertIsNone(values['speicher_bytes'])
        self.assertEqual(states['Arbeitsspeicher der Maschine'], 'fehlt')
        self.assertEqual(states['Virtuelle Prozessoren der Maschine'], 'bestanden')

    def test_values_below_the_definition_and_a_stopped_service_fail(self):
        for old, new, check in [
                ('## vcpu\n2', '## vcpu\n1', 'Virtuelle Prozessoren der Maschine'),
                ('2147483648', '1073741824', 'Arbeitsspeicher der Maschine'),
                ('12884901888', '8589934592', 'Datenträger der Maschine'),
                ('## dienst\nactive', '## dienst\ninactive', 'Testdienst aktiv'),
                ('200\nlernumgebung bereit', '200\nfalscher inhalt', 'HTTP-Antwort im Gast'),
                ('## benutzer\nubuntu', '## benutzer\nroot', 'Anmeldung als Benutzer der Definition')]:
            with self.subTest(check=check):
                _, states = self.states(GUEST_OUTPUT.replace(old, new))
                self.assertEqual(states[check], 'fehler')

    @unittest.skipUnless(shutil.which('bash') and shutil.which('nproc'), 'braucht bash und nproc')
    def test_guest_script_runs_in_a_shell_and_reaches_its_end_marker(self):
        result = subprocess.run(['bash', '-s'], input=messlauf.guest_script(self.model), capture_output=True,
                                text=True, encoding='utf-8', timeout=30)
        values, _ = messlauf.guest_checks(result.stdout, self.model)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(values['ende_erreicht'])
        self.assertGreaterEqual(values['vcpu'], 1)
        self.assertNotIn('Traceback', result.stdout)

    def test_truncated_output_fails(self):
        _, states = self.states(GUEST_OUTPUT.split('## dienst')[0])
        self.assertEqual(states['Ausgabe der Gastprüfung vollständig'], 'fehler')


class WorldCase(unittest.TestCase):
    """Gemeinsame Testplattform: Weltdatei und Ersatzbefehle in einem eigenen Ordner."""
    platform = 'kubevirt'

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.world = self.folder/'welt.json'
        plattform.new_world(self.world, self.platform, 'http://127.0.0.1:9/')
        sys.path.insert(0, str(ROOT))
        from modell.validierung import load_model
        self.model = load_model(ROOT/'modell/beispiele/referenz.yaml')

    def tool(self, role):
        return [sys.executable, str(PLATFORM), role, str(self.world)]

    def disturb(self, value):
        world = plattform.load(self.world)
        world['stoerung'] = value
        plattform.save(self.world, world)

    def create(self, run_id='kv-probe-20261205-01'):
        plattform.create_run(self.world, run_id, 'create-' + run_id, self.model)
        return plattform.run_status(plattform.load(self.world), run_id)['resources']


class KubevirtQueryTests(WorldCase):
    def setUp(self):
        super().setUp()
        self.kubevirt = messlauf.Kubevirt(self.tool('kubectl'))

    def test_inventory_separates_base_resources_own_objects_and_foreign_volumes(self):
        empty = self.kubevirt.inventory()
        self.assertEqual(empty['eigene'], [])
        self.assertEqual([item['art'] for item in empty['basis']], ['Namespace', 'ResourceQuota'])
        self.assertEqual(empty['kennungen'], ['PersistentVolume/fremd-pv-uid'])
        resources = self.create()
        filled = self.kubevirt.inventory()
        self.assertEqual(sorted(item['art'] for item in filled['eigene']), sorted(
            kind for kind in messlauf.Kubevirt.kinds if kind != 'PersistentVolume'))
        self.assertEqual(len(filled['kennungen']), 1 + len(resources))
        self.assertTrue(all(query['befehl'].endswith(' -o json --request-timeout=30s')
                            for query in filled['abfragen']))
        self.assertNotIn('managedFields', json.dumps(filled))

    def test_inventory_names_what_each_object_depends_on(self):
        self.create()
        objects = {item['art']: item for item in self.kubevirt.inventory()['objekte']}
        self.assertEqual(objects['Pod']['besitzer'][0]['art'], 'VirtualMachineInstance')
        self.assertEqual(objects['PersistentVolume']['anspruch']['uid'],
                         objects['PersistentVolumeClaim']['uid'])
        self.assertTrue(Path(objects['PersistentVolume']['host_pfad']).is_dir())
        self.assertEqual([port['name'] for port in objects['Service']['ports']], ['ssh', 'http'])

    def test_control_reports_every_known_object_that_still_exists(self):
        resources = self.create()
        control = self.kubevirt.control(resources, run='kv-probe-20261205-01')
        self.assertEqual({hit['kennung'] for hit in control['treffer'] if hit['grund'] == 'Kennung vorhanden'},
                         {resource['resource_id'] for resource in resources})
        reasons = {hit['grund'] for hit in control['treffer']}
        self.assertEqual(reasons, {'Kennung vorhanden', 'Name des Volumes vorhanden',
                                   'Datenverzeichnis vorhanden', 'Kennzeichnung des Laufs vorhanden'})

    def test_control_is_empty_after_removal_and_finds_a_forgotten_volume(self):
        resources = self.create()
        plattform.delete_run(self.world, 'kv-probe-20261205-01', resources)
        self.assertEqual(self.kubevirt.control(resources, run='kv-probe-20261205-01')['treffer'], [])
        resources = self.create('kv-probe-20261205-02')
        self.disturb('rest')
        plattform.delete_run(self.world, 'kv-probe-20261205-02', resources)
        hits = self.kubevirt.control(resources, run='kv-probe-20261205-02')['treffer']
        self.assertEqual({hit['art'] for hit in hits}, {'PersistentVolume'})
        self.assertEqual(len(hits), 3)

    def test_a_failed_query_is_an_error_and_never_an_empty_inventory(self):
        resources = self.create()
        self.disturb('kubectl')
        for action in (self.kubevirt.inventory, lambda: self.kubevirt.control(resources)):
            with self.assertRaises(messlauf.QueryError):
                action()

    def test_a_data_directory_on_another_node_cannot_be_confirmed(self):
        resources = self.create()
        plattform.delete_run(self.world, 'kv-probe-20261205-01', resources)
        for resource in resources:
            if resource['kind'] == 'PersistentVolume':
                resource['details']['nodeName'] = 'anderer-knoten'
        with self.assertRaises(messlauf.QueryError):
            self.kubevirt.control(resources)


class AwsQueryTests(WorldCase):
    platform = 'aws'
    run_id = 'aws-probe-20261205-01'

    def setUp(self):
        super().setUp()
        self.aws = messlauf.Aws(self.tool('aws'), 'diplomarbeit', 'us-east-1')

    def test_inventory_lists_agent_resources_without_account_or_addresses(self):
        empty = self.aws.inventory()
        self.assertEqual((empty['eigene'], empty['kennungen']), ([], []))
        resources = self.create(self.run_id)
        filled = self.aws.inventory()
        self.assertEqual(sorted(item['art'] for item in filled['eigene']), sorted(messlauf.Aws.kinds))
        self.assertEqual(filled['kennungen'],
                         sorted(f'{resource["kind"]}/{resource["resource_id"]}' for resource in resources))
        text = json.dumps(filled)
        for private in ('123456789012', '203.0.113.7', '203.0.113.10', '172.31.5.9'):
            self.assertNotIn(private, text)
        for query in filled['abfragen']:
            self.assertIn(' --profile diplomarbeit --region us-east-1 --output json ', query['befehl'])
        self.assertEqual(len(filled['abfragen']), 5)

    def test_inventory_names_what_each_resource_depends_on(self):
        self.create(self.run_id)
        objects = {item['art']: item for item in self.aws.inventory()['objekte']}
        instance = objects['EC2Instance']['id']
        self.assertEqual(objects['EBSVolume']['instanzen'], [instance])
        self.assertEqual(objects['NetworkInterface']['instanz'], instance)
        self.assertEqual(objects['NetworkInterface']['gruppen'], [objects['SecurityGroup']['id']])
        self.assertEqual(objects['SecurityGroup']['ports'], [22, 8080])
        self.assertEqual(objects['EC2Instance']['lauf'], self.run_id)

    def test_control_accepts_a_terminated_instance_and_reports_what_remains(self):
        resources = self.create(self.run_id)
        running = self.aws.control(resources, run=self.run_id)
        self.assertEqual({hit['kennung'] for hit in running['treffer'] if hit['grund'] == 'Kennung vorhanden'},
                         {resource['resource_id'] for resource in resources})
        self.assertEqual(sum(hit['grund'] == 'Kennzeichnung des Laufs vorhanden' for hit in running['treffer']), 4)
        plattform.delete_run(self.world, self.run_id, resources)
        removed = self.aws.control(resources, run=self.run_id)
        self.assertEqual(removed['treffer'], [])
        self.assertEqual([instance['zustand'] for instance in removed['instanzen']], ['terminated'])
        second = self.create(self.run_id)
        self.disturb('rest')
        plattform.delete_run(self.world, self.run_id, second)
        hits = self.aws.control([*resources, *second], run=self.run_id)['treffer']
        self.assertEqual({(hit['art'], hit['grund']) for hit in hits}, {
            ('EBSVolume', 'Kennung vorhanden'), ('EBSVolume', 'Kennzeichnung des Laufs vorhanden')})

    def test_a_failed_query_is_an_error_and_hides_the_account_number(self):
        self.disturb('aws')
        with self.assertRaises(messlauf.QueryError) as caught:
            self.aws.inventory()
        self.assertIn('UnauthorizedOperation', str(caught.exception))
        self.assertNotIn('123456789012', str(caught.exception))


class StoredInventoryTests(unittest.TestCase):
    def test_new_and_vanished_identifiers_are_reported_separately(self):
        self.assertEqual(messlauf.compare(['PersistentVolume/a', 'Service/b'], ['Pod/c', 'PersistentVolume/a']),
                         {'neu': ['Pod/c'], 'verschwunden': ['Service/b']})

    def test_state_file_is_read_without_changing_or_creating_it(self):
        sys.path.insert(0, str(ROOT))
        from agent.zustand import StateStore
        from modell.validierung import load_model
        run_id, operation = 'kv-probe-20261205-01', 'create-kv-probe-20261205-01'
        resources = [
            {'kind': 'PersistentVolume', 'name': 'pvc-1', 'resource_id': 'uid-1', 'scope': '',
             'details': {'claimUid': 'uid-0', 'hostPath': '/daten/pvc-1', 'nodeName': 'knoten'}},
            {'kind': 'VirtualMachine', 'name': 'da-1', 'resource_id': 'uid-2', 'scope': 'diplomarbeit-agent'}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'state.sqlite3'
            store = StateStore(path)
            store.start_create(run_id, operation, 'kubevirt', load_model(ROOT/'modell/beispiele/referenz.yaml'))
            store.observe_resources(run_id, operation, resources)
            before = path.read_bytes()
            stored = messlauf.stored_inventory(path, run_id)
            self.assertEqual((stored['lauf'], stored['plattform'], stored['phase']), (run_id, 'kubevirt', 'creating'))
            self.assertEqual(stored['modell_hash'], store.get(run_id)['model_hash'])
            self.assertEqual([(item['kennung'], item['art'], item['zustand']) for item in stored['operationen']],
                             [(operation, 'create', 'running')])
            self.assertEqual(stored['ressourcen'], resources)
            self.assertEqual(path.read_bytes(), before)
            self.assertIsNone(messlauf.stored_inventory(path, 'kv-probe-20261205-02'))
            self.assertIsNone(messlauf.stored_inventory(Path(folder)/'fehlt.sqlite3', run_id))
            self.assertEqual([entry.name for entry in Path(folder).iterdir()], ['state.sqlite3'])


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'lernumgebung bereit\n')

    def log_message(self, *arguments):
        pass


class MesslaufCase(WorldCase):
    """Das Messskript als Unterprozess mit echtem Agenten gegen die Testplattform ausführen."""
    series = 'kv-probe-20261205'

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        super().setUp()
        world = plattform.load(self.world)
        world['url'] = f'http://127.0.0.1:{self.server.server_port}/'
        plattform.save(self.world, world)
        self.config = self.folder/'config.yaml'
        self.config.write_text(yaml.safe_dump({'stateFile': 'state.sqlite3', 'adapters': {self.platform: {
            'command': sys.executable, 'args': [str(PLATFORM), 'adapter', str(self.world)],
            'timeoutSeconds': 10}}}), encoding='utf-8')
        self.key = self.folder/'schluessel'
        self.key.write_text('kein echter Schlüssel\n', encoding='utf-8')
        self.target = self.folder/'laeufe'
        self.machine = f'{self.series}-01'
        self.run_folder = self.target/self.series/self.machine

    def invoke(self, *extra, number=1, series=None, stdin=None, mode='automatisch', env=None):
        result = subprocess.run([
            sys.executable, str(SCRIPT), '--platform', self.platform, '--serie', series or self.series,
            '--lauf', str(number), '--bedienung', mode, '--config', str(self.config),
            '--ziel', str(self.target), '--ssh-key', str(self.key),
            '--kubectl-command', *self.tool('kubectl'), '--aws-command', *self.tool('aws'),
            '--ssh-command', *self.tool('ssh'), *extra,
        ], input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL, capture_output=True,
            text=True, encoding='utf-8', timeout=240, cwd=self.folder, env=env)
        self.assertNotIn('Traceback', result.stderr)
        return result

    def store(self):
        from agent.zustand import StateStore
        return StateStore(self.folder/'state.sqlite3')

    def refused(self, result, *expected):
        self.assertEqual(result.returncode, 2, result.stderr)
        for text in expected:
            self.assertIn(text, result.stderr)
        self.assertIn('Es wurde nichts gestartet und nichts geschrieben.', result.stderr)


class PreconditionTests(MesslaufCase):
    def test_wrong_series_name_is_refused_with_the_rule(self):
        self.refused(self.invoke(series='kv-s3'), 'kv-serie-JJJJMMTT')
        self.assertFalse(self.target.exists())

    def test_an_existing_run_folder_is_never_overwritten(self):
        self.run_folder.mkdir(parents=True)
        (self.run_folder/'lauf.json').write_text('alt', encoding='utf-8')
        self.refused(self.invoke(), 'besteht bereits')
        self.assertEqual([(entry.name, entry.read_text(encoding='utf-8')) for entry in self.run_folder.iterdir()],
                         [('lauf.json', 'alt')])

    def test_a_formal_series_continues_only_after_a_valid_previous_run(self):
        series = 'kv-serie-20261205'
        self.refused(self.invoke(series=series, number=2), 'kv-serie-20261205-01', 'kein gültiges Ergebnis')
        previous = self.target/series/f'{series}-01'
        previous.mkdir(parents=True)
        (previous/'ergebnis.json').write_text(json.dumps({'ergebnis': 'ungültig'}), encoding='utf-8')
        self.refused(self.invoke(series=series, number=2), 'kein gültiges Ergebnis')
        self.assertFalse((self.target/series/f'{series}-02').exists())

    def test_missing_key_and_missing_definition_are_refused(self):
        self.refused(self.invoke('--ssh-key', str(self.folder/'fehlt')), 'SSH-Schlüssel')
        self.refused(self.invoke('--definition', str(self.folder/'fehlt.yaml')), 'Definition')
        self.assertFalse(self.target.exists())

    def test_a_used_name_and_another_existing_machine_are_refused(self):
        store = self.store()
        store.start_create('demo-1', 'create-demo-1', self.platform, self.model)
        self.refused(self.invoke(), 'demo-1', 'Zuerst abbauen')
        self.assertFalse(self.target.exists())

    def test_a_name_that_was_used_before_is_refused_even_after_removal(self):
        store = self.store()
        store.start_create(self.machine, 'create-alt', self.platform, self.model)
        store.fail(self.machine, 'create-alt', 'timeout')
        store.start_operation(self.machine, 'delete-alt', 'delete')
        store.advance(self.machine, 'delete-alt', 'absent')
        self.refused(self.invoke(), self.machine, 'wurde schon verwendet')
        self.assertFalse(self.target.exists())

    def test_objects_left_on_the_platform_are_refused(self):
        self.create('rest-01')
        self.refused(self.invoke(), 'VirtualMachine', 'Ausgangsbestand ist nicht frei')
        self.assertFalse(self.target.exists())

    def test_a_failed_platform_query_is_refused(self):
        self.disturb('kubectl')
        self.refused(self.invoke(), 'Abfrage fehlgeschlagen')
        self.assertFalse(self.target.exists())


RUN_FILES = """SHA256SUMS ausgangsbestand/agent-status.json ausgangsbestand/plattform.json
ausgangsbestand/plattformstatus.json befehle.jsonl cloud-init.yaml create.jsonl delete.jsonl ergebnis.json
http-create.jsonl http-reset.jsonl inventar-vor-delete/gespeichert.json inventar-vor-delete/plattform.json
inventar-vor-delete/status.jsonl inventar-vor-reset/gespeichert.json inventar-vor-reset/plattform.json
inventar-vor-reset/status.jsonl known_hosts-nach-create known_hosts-nach-reset lauf.json
nach-reset/plattform.json nach-reset/vergleich.json nachkontrolle/plattform.json nachkontrolle/vergleich.json
reset.jsonl ssh-nach-create.txt ssh-nach-reset.txt status-nach-create.jsonl status-nach-delete.jsonl
status-nach-reset.jsonl zeiten.json""".split()


class RunCase(MesslaufCase):
    def files(self):
        return sorted(path.relative_to(self.run_folder).as_posix()
                      for path in self.run_folder.rglob('*') if path.is_file())

    def read(self, name):
        text = (self.run_folder/name).read_text(encoding='utf-8')
        if name.endswith('.jsonl'):
            return [json.loads(line) for line in text.splitlines()]
        return json.loads(text) if name.endswith('.json') else text

    def typed(self, *words):
        return shlex.join(['python', '-m', 'agent', '--config', str(self.config), *words])

    def assert_checksums_cover_every_file(self):
        lines = self.read('SHA256SUMS').splitlines()
        self.assertEqual(sorted(line.split('  ', 1)[1] for line in lines),
                         [name for name in self.files() if name != 'SHA256SUMS'])
        for line in lines:
            digest, name = line.split('  ', 1)
            self.assertEqual(hashlib.sha256((self.run_folder/name).read_bytes()).hexdigest(), digest, name)


class KubevirtRunTests(RunCase):
    def test_complete_run_with_typed_commands_leaves_valid_evidence(self):
        commands = [
            self.typed('create', 'modell/beispiele/referenz.yaml', '--platform', 'kubevirt', '--name', self.machine),
            self.typed('reset', '--name', self.machine), self.typed('delete', '--name', self.machine)]
        wrong = 'python -m agent reset --name falsche-maschine'
        result = self.invoke(mode='hand', stdin='\n'.join([
            '', commands[0], '', wrong, commands[1], 'zu früh getippt', '', commands[2], '']))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Ergebnis: gültig', result.stdout)
        self.assertEqual(self.files(), sorted(RUN_FILES))
        self.assert_checksums_cover_every_file()

        run = self.read('lauf.json')
        self.assertEqual((run['lauf'], run['serie'], run['nummer'], run['plattform'], run['bedienung']),
                         (self.machine, self.series, 1, 'kubevirt', 'hand'))
        self.assertEqual(run['definition'], {'pfad': 'modell/beispiele/referenz.yaml', 'sha256': hashlib.sha256(
            (ROOT/'modell/beispiele/referenz.yaml').read_bytes()).hexdigest()})
        self.assertEqual(run['namen']['operationen']['reset'], 'reset-' + self.machine)
        self.assertEqual(run['zeitgrenzen_s']['create'], 900)
        self.assertEqual(run['cloud_init']['sha256'],
                         hashlib.sha256((self.run_folder/'cloud-init.yaml').read_bytes()).hexdigest())

        result = self.read('ergebnis.json')
        self.assertEqual((result['ergebnis'], result['fehler'], result['kosten']), ('gültig', [], None))
        self.assertEqual({check['zustand'] for check in result['kontrollen']}, {'bestanden'})
        phases = {entry['phase']: entry for entry in result['bedienung']['phasen']}
        self.assertEqual([phases[kind]['handlungen'] for kind in ('create', 'reset', 'delete')], [1, 1, 1])
        self.assertEqual([phases[kind]['korrekturen'] for kind in ('create', 'reset', 'delete')], [0, 1, 0])
        for entry in phases.values():
            self.assertGreaterEqual(entry['aktive_zeit_s'], 0)
            self.assertGreaterEqual(entry['warten_s'], 0)
        first = {item['kennung'] for item in result['ressourcen'] if item['erstellung'] == 1}
        second = {item['kennung'] for item in result['ressourcen'] if item['erstellung'] == 2}
        self.assertEqual((len(first), len(second), first & second), (8, 8, set()))
        self.assertEqual({item['endzustand'] for item in result['ressourcen']}, {'entfernt'})
        volume = next(item for item in result['ressourcen'] if item['art'] == 'PersistentVolume')
        self.assertEqual(volume['bezug'][0]['art'], 'PersistentVolumeClaim')
        self.assertEqual(result['kapazitaet']['nach-create']['vcpu'], 2)

        times = self.read('zeiten.json')
        order = ['startmarker', 'agent_ready_create', 'erste_readiness', 'resetbeginn', 'interner_abbau',
                 'agent_ready_reset', 'zweite_readiness', 'abbaustart', 'abbau_gemeldet', 'nachkontrolle_fertig']
        stamps = [datetime.fromisoformat(times['marken'][name]) for name in order]
        self.assertEqual(stamps, sorted(stamps))
        self.assertEqual(list(times['marken'].values()),
                         sorted(times['marken'].values(), key=datetime.fromisoformat))
        self.assertAlmostEqual(times['dauern_s']['aufbau'], (stamps[2] - stamps[0]).total_seconds(), places=3)
        self.assertGreater(times['dauern_s']['aufbau'], phases['create']['aktive_zeit_s'])
        for name in ('reset', 'abbau', 'abbau_mit_nachkontrolle', 'gesamt'):
            self.assertGreater(times['dauern_s'][name], 0)
        commands_log = self.read('befehle.jsonl')
        actions = [entry for entry in commands_log if entry['art'] == 'Bedienhandlung']
        for kind, entry in zip(('create', 'reset', 'delete'), actions):
            self.assertAlmostEqual(times['dauern_s'][f'{kind}_befehl'], entry['dauer_s'], delta=0.5)

        self.assertEqual([entry['eingabe'] for entry in actions], commands)
        self.assertEqual(actions[1]['befehl'][-5:], ['--operation-id', 'reset-' + self.machine,
                                                     '--timeout-seconds', '1200', '--json'])
        # Git und timedatectl beschreiben nur die Umgebung; ihr Exitcode hängt vom Rechner ab.
        self.assertEqual([entry['befehl'][:3] for entry in commands_log
                          if entry['exitcode'] != 0 and entry['befehl'][0] not in ('git', 'timedatectl')], [])
        self.assertNotIn(wrong, (self.run_folder/'befehle.jsonl').read_text(encoding='utf-8'))

        self.assertEqual(self.read('create.jsonl')[-1]['event'], 'ready')
        self.assertEqual([event['event'] for event in self.read('reset.jsonl')][-1], 'reset_completed')
        self.assertEqual(self.read('delete.jsonl')[-1], {**self.read('delete.jsonl')[-1], 'event': 'deleted',
                                                         'alreadyAbsent': False})
        for name in ('http-create.jsonl', 'http-reset.jsonl'):
            self.assertEqual(self.read(name)[-1]['event'], 'ready_observed')
        self.assertIn('## ende', self.read('ssh-nach-reset.txt'))

        proof = self.read('nach-reset/vergleich.json')
        self.assertEqual((proof['gemeinsame_kennungen'], proof['treffer']), ([], []))
        self.assertEqual(proof['modell_hash_vor_reset'], proof['modell_hash_nach_reset'])
        self.assertEqual(len(proof['kennungen_vor_reset']), 8)
        final = self.read('nachkontrolle/vergleich.json')
        self.assertEqual((final['treffer'], final['neu'], final['verschwunden']), ([], [], []))
        self.assertEqual([item['art'] for item in final['basisressourcen']], ['Namespace', 'ResourceQuota'])

        self.assertEqual(messlauf.stored_inventory(self.folder/'state.sqlite3', self.machine)['phase'], 'absent')
        self.assertEqual([item['kind'] for item in plattform.load(self.world)['objekte']],
                         ['Namespace', 'ResourceQuota', 'PersistentVolume'])
        everything = ''.join(path.read_text(encoding='utf-8') for path in self.run_folder.rglob('*') if path.is_file())
        self.assertNotIn('kein echter Schlüssel', everything)


class FailureTests(RunCase):
    def failed(self, result, phase, *expected):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('Ergebnis: ungültig', result.stdout)
        self.assertIn('Es wurde nichts aufgeräumt.', result.stdout)
        self.assertIn(f'python -m agent status --name {self.machine}', result.stdout)
        outcome = self.read('ergebnis.json')
        self.assertEqual((outcome['ergebnis'], outcome['fehler'][0]['phase']), ('ungültig', phase))
        for text in expected:
            self.assertIn(text, outcome['fehler'][0]['meldung'])
        self.assertEqual(outcome['kontrollen'][-1]['zustand'], 'fehler')
        self.assert_checksums_cover_every_file()
        return outcome

    def test_input_ending_before_the_first_command_creates_nothing(self):
        result = self.invoke(mode='hand', stdin='')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('Es wurde noch nichts erstellt.', result.stdout)
        self.assertNotIn('Zustand ansehen', result.stdout)
        outcome = self.read('ergebnis.json')
        self.assertEqual((outcome['ergebnis'], outcome['fehler'][0]['phase'], outcome['restressourcen']),
                         ('ungültig', 'create', None))
        self.assertIn('Eingabe wurde beendet', outcome['fehler'][0]['meldung'])
        self.assertNotIn('create.jsonl', self.files())
        self.assertIsNone(messlauf.stored_inventory(self.folder/'state.sqlite3', self.machine))
        self.assert_checksums_cover_every_file()

    def test_without_a_git_name_the_login_name_is_recorded_and_no_command_fails(self):
        empty = self.folder/'gitconfig'
        empty.write_text('', encoding='utf-8')
        env = {**os.environ, 'GIT_CONFIG_GLOBAL': str(empty), 'GIT_CONFIG_SYSTEM': str(empty)}
        local = subprocess.run(['git', '-C', str(ROOT), 'config', '--local', '--default', '', '--get', 'user.name'],
                               capture_output=True, text=True, encoding='utf-8', env=env).stdout.strip()
        self.assertEqual(self.invoke(mode='hand', stdin='', env=env).returncode, 1)
        lookups = [entry for entry in self.read('befehle.jsonl')
                   if entry['befehl'][0] == 'git' and 'user.name' in entry['befehl']]
        self.assertEqual([entry['exitcode'] for entry in lookups], [0])
        self.assertEqual(self.read('lauf.json')['person'], local or getpass.getuser())

    def test_a_failed_guest_login_stops_the_run_and_cleans_up_nothing(self):
        self.disturb('ssh')
        outcome = self.failed(self.invoke(), 'status und SSH', 'SSH-Anmeldung', 'Connection refused')
        self.assertEqual((outcome['restressourcen']['phase'], len(outcome['restressourcen']['ressourcen'])),
                         ('ready', 8))
        self.assertEqual(outcome['bedienung'], {'art': 'automatisch', 'phasen': [
            {'phase': 'create', 'handlungen': 1, 'korrekturen': 0, 'warten_s': None, 'aktive_zeit_s': None}]})
        self.assertFalse({'reset.jsonl', 'delete.jsonl', 'inventar-vor-reset/status.jsonl'} & set(self.files()))
        self.assertIn('aufbau', self.read('zeiten.json')['dauern_s'])
        self.assertEqual(messlauf.stored_inventory(self.folder/'state.sqlite3', self.machine)['phase'], 'ready')
        self.assertEqual(len(plattform.load(self.world)['objekte']), 3 + 8)

    def test_a_failing_agent_command_is_recorded_with_its_message(self):
        self.disturb('create')
        outcome = self.failed(self.invoke(), 'create', 'Exitcode 0', 'platform_error')
        self.assertEqual(outcome['restressourcen'], {'phase': 'error', 'ressourcen': []})
        self.assertEqual(self.read('create.jsonl')[-1]['event'], 'error')
        self.assertNotIn('http-create.jsonl', self.files())

    def test_guest_values_below_the_definition_invalidate_the_run(self):
        world = plattform.load(self.world)
        world['gast']['vcpu'] = 1
        plattform.save(self.world, world)
        outcome = self.failed(self.invoke(), 'status und SSH', 'Virtuelle Prozessoren der Maschine')
        self.assertEqual(outcome['kapazitaet']['nach-create']['vcpu'], 1)

    def test_a_volume_left_by_the_reset_is_found_before_the_run_continues(self):
        self.disturb('rest')
        outcome = self.failed(self.invoke(), 'reset', 'Ressourcen der ersten Erstellung sind entfernt')
        hits = self.read('nach-reset/vergleich.json')['treffer']
        self.assertEqual({hit['grund'] for hit in hits}, {
            'Kennung vorhanden', 'Name des Volumes vorhanden', 'Datenverzeichnis vorhanden'})
        self.assertNotIn('delete.jsonl', self.files())
        self.assertEqual({item['endzustand'] for item in outcome['ressourcen']}, {'nicht geprüft'})

    def test_a_volume_left_by_the_final_delete_is_found_by_the_final_control(self):
        self.disturb('rest-am-ende')
        outcome = self.failed(self.invoke(), 'delete', 'Keine bekannte Ressource des Laufs ist mehr vorhanden')
        states = {(item['erstellung'], item['art']): item['endzustand'] for item in outcome['ressourcen']}
        self.assertEqual(states[2, 'PersistentVolume'], 'vorhanden')
        self.assertEqual({state for key, state in states.items() if key != (2, 'PersistentVolume')}, {'entfernt'})
        final = self.read('nachkontrolle/vergleich.json')
        self.assertEqual(len(final['neu']), 1)
        self.assertTrue(final['neu'][0].startswith('PersistentVolume/'))
        self.assertEqual(self.read('status-nach-delete.jsonl')[-1]['storedPhase'], 'absent')

    @unittest.skipUnless(hasattr(os, 'killpg'), 'braucht Prozessgruppen')
    def test_ctrl_c_lets_the_agent_save_its_state_and_ends_with_130(self):
        self.disturb('langsam')
        process = subprocess.Popen([
            sys.executable, str(SCRIPT), '--platform', 'kubevirt', '--serie', self.series, '--lauf', '1',
            '--bedienung', 'automatisch', '--config', str(self.config), '--ziel', str(self.target),
            '--ssh-key', str(self.key), '--kubectl-command', *self.tool('kubectl'),
            '--ssh-command', *self.tool('ssh'),
        ], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding='utf-8', cwd=self.folder, start_new_session=True)
        try:
            deadline = time.monotonic() + 60
            while 'create_started' not in ((self.run_folder/'create.jsonl').read_text(encoding='utf-8')
                                           if (self.run_folder/'create.jsonl').is_file() else ''):
                self.assertLess(time.monotonic(), deadline, 'create hat nicht begonnen')
                time.sleep(0.1)
            os.killpg(process.pid, signal.SIGINT)
            stdout, stderr = process.communicate(timeout=60)
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
        self.assertEqual(process.returncode, 130, stdout + stderr)
        self.assertNotIn('Traceback', stderr)
        self.assertIn(f'Zustand ansehen: python -m agent status --name {self.machine}', stdout)
        outcome = self.read('ergebnis.json')
        self.assertEqual(outcome['ergebnis'], 'ungültig')
        self.assertIn('Ctrl+C', outcome['fehler'][0]['meldung'])
        self.assertEqual(outcome['restressourcen']['phase'], 'error')
        self.assertEqual(self.read('befehle.jsonl')[-1]['exitcode'], 130)
        self.assert_checksums_cover_every_file()


class AwsRunTests(RunCase):
    platform = 'aws'
    series = 'aws-probe-20261205'

    def test_complete_automatic_run_estimates_cost_and_accepts_terminated_instances(self):
        result = self.invoke('--delete-timeout', '600', '--person', 'Testperson')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.files(), sorted(RUN_FILES))
        self.assert_checksums_cover_every_file()

        run = self.read('lauf.json')
        self.assertEqual(run['abbild'], {'ami': 'ami-0fa5967347d08d2df', 'instanztyp': 't3.small',
                                         'region': 'us-east-1'})
        self.assertEqual((run['zeitgrenzen_s']['delete'], run['werkzeuge']['aws_profil'], run['person']),
                         (600, 'diplomarbeit', 'Testperson'))
        self.assertIn('0.02723', run['regeln']['kosten'])

        outcome = self.read('ergebnis.json')
        self.assertEqual((outcome['ergebnis'], outcome['bedienung']['art']), ('gültig', 'automatisch'))
        self.assertEqual({(entry['aktive_zeit_s'], entry['warten_s'], entry['handlungen'])
                          for entry in outcome['bedienung']['phasen']}, {(None, None, 1)})
        times = self.read('zeiten.json')
        runtime = (datetime.fromisoformat(times['marken']['abbau_gemeldet'])
                   - datetime.fromisoformat(times['marken']['startmarker'])).total_seconds()
        self.assertAlmostEqual(outcome['kosten']['laufzeit_s'], runtime, places=3)
        self.assertEqual(outcome['kosten']['usd'], round(outcome['kosten']['laufzeit_s'] / 3600 * 0.02723, 5))
        states = sorted((item['erstellung'], item['art'], item['endzustand']) for item in outcome['ressourcen'])
        self.assertEqual(states, [(number, kind, 'terminated' if kind == 'EC2Instance' else 'entfernt')
                                  for number in (1, 2) for kind in sorted(messlauf.Aws.kinds)])
        interface = next(item for item in outcome['ressourcen'] if item['art'] == 'NetworkInterface')
        self.assertEqual([link['art'] for link in interface['bezug']], ['EC2Instance', 'SecurityGroup'])

        delete = [entry for entry in self.read('befehle.jsonl') if entry['art'] == 'Bedienhandlung'][-1]
        self.assertTrue(delete['eingabe'].endswith(f'delete --name {self.machine} --timeout-seconds 600'))
        self.assertEqual(delete['befehl'][-3:], ['--timeout-seconds', '600', '--json'])
        final = self.read('nachkontrolle/plattform.json')
        self.assertEqual([item['zustand'] for item in final['kontrolle']['instanzen']], ['terminated'] * 2)
        self.assertEqual(self.read('nachkontrolle/vergleich.json')['treffer'], [])
        self.assertEqual(len(self.read('nach-reset/vergleich.json')['kennungen_nach_reset']), 4)
        everything = ''.join(path.read_text(encoding='utf-8') for path in self.run_folder.rglob('*') if path.is_file())
        for private in ('123456789012', '203.0.113.7', '172.31.5.9'):
            self.assertNotIn(private, everything)


if __name__ == '__main__':
    unittest.main()


class ProbeHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/redirect':
            self.send_response(302); self.send_header('Location','/ok'); self.end_headers(); return
        self.send_response(200); self.end_headers()
        self.wfile.write(b'lernumgebung bereit\n' if self.path == '/ok' else b'falscher Inhalt')
    def log_message(self, *args): pass


class ProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), ProbeHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True); cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()

    def test_content_and_timeout_and_no_redirect(self):
        for path, expected in [('/ok',0),('/wrong',1),('/redirect',1)]:
            with self.subTest(path=path), tempfile.TemporaryDirectory() as temp:
                output = Path(temp)/'log.jsonl'
                result = probe.observe(self.base+path, 'local-test', output, timeout=.12, interval=.02, request_timeout=.04)
                self.assertEqual(result, expected)
                rows = [json.loads(x) for x in output.read_text().splitlines()]
                self.assertEqual(rows[-1]['event'], 'ready_observed' if expected == 0 else 'timeout')
                self.assertTrue(all(x['time_utc'].endswith('+00:00') for x in rows))
                with self.assertRaises(FileExistsError):
                    probe.observe(self.base+path, 'repeat', output)

    def test_invalid_timing(self):
        with self.assertRaises(ValueError):
            probe.observe(self.base, 'x', 'unused.jsonl', interval=0)
