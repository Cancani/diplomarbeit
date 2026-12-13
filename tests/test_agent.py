from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.ausgabe import emit, group_mode, output_mode
from agent.cli import build_parser, run
from agent.konfiguration import ConfigurationError, load_config
from agent.zustand import StateError, StateStore
from gemeinsam import MAX_VMS
from modell.validierung import load_model

class ConfigurationTests(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name).resolve()
        self.source = self.root/'agent.yaml'
        self.reference = {
            'stateFile': 'state/zustand.sqlite3',
            'adapters': {'kubevirt': {
                'command': 'python', 'args': ['-m', 'adapter.kubevirt'], 'timeoutSeconds': 30}},
        }

    def write(self, document):
        self.source.write_text(yaml.safe_dump(document), encoding='utf-8')
        return load_config(self.source)

    def test_relative_state_path(self):
        config = self.write(self.reference)
        self.assertEqual(config['stateFile'], self.root/'state/zustand.sqlite3')
        self.assertEqual(config['adapters'], self.reference['adapters'])
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_unreadable_file_and_invalid_yaml(self):
        for source in [self.root/'missing.yaml', self.root]:
            with self.subTest(source=source), self.assertRaises(ConfigurationError) as caught:
                load_config(source)
            self.assertIn('nicht gelesen', str(caught.exception))
        self.source.write_bytes(b'stateFile: \xff')
        with self.assertRaises(ConfigurationError) as caught:
            load_config(self.source)
        self.assertIn('UTF-8', str(caught.exception))
        for content in ['stateFile: a\nstateFile: b\n', 'a: &a [*a]\n',
                        'true: value\n', '---\na: 1\n---\nb: 2\n', 'a: [PRIVATE-CONTENT']:
            with self.subTest(content=content), self.assertRaises(ConfigurationError) as caught:
                self.source.write_text(content, encoding='utf-8')
                load_config(self.source)
            self.assertNotIn('PRIVATE-CONTENT', str(caught.exception))

    def test_required_and_unknown_fields(self):
        documents = [None, [], {}, {**self.reference, 'unknown': 'PRIVATE-CONTENT'}]
        for field in ['stateFile', 'adapters']:
            document = deepcopy(self.reference)
            del document[field]
            documents.append(document)
        for field in ['command', 'args', 'timeoutSeconds']:
            document = deepcopy(self.reference)
            del document['adapters']['kubevirt'][field]
            documents.append(document)
        document = deepcopy(self.reference)
        document['adapters']['kubevirt']['secret'] = 'PRIVATE-CONTENT'
        documents.append(document)
        for document in documents:
            with self.subTest(document=document), self.assertRaises(ConfigurationError) as caught:
                self.write(document)
            self.assertNotIn('PRIVATE-CONTENT', str(caught.exception))

    def test_adapter_values_and_platforms(self):
        for field, values in [('command', ['', ' ', None, ['PRIVATE-CONTENT']]),
                              ('args', ['PRIVATE-CONTENT', [None], [1]]),
                              ('timeoutSeconds', [0, -1, True, 1.5, '30'])]:
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ConfigurationError) as caught:
                    document = deepcopy(self.reference)
                    document['adapters']['kubevirt'][field] = value
                    self.write(document)
                self.assertNotIn('PRIVATE-CONTENT', str(caught.exception))
        for adapters in [{}, {'unknown': self.reference['adapters']['kubevirt']}]:
            with self.subTest(adapters=adapters), self.assertRaises(ConfigurationError):
                self.write({**self.reference, 'adapters': adapters})
        document = deepcopy(self.reference)
        document['adapters']['aws'] = document['adapters'].pop('kubevirt')
        self.assertIn('aws', self.write(document)['adapters'])

    def test_example_config_loads(self):
        config = load_config(ROOT/'agent/beispiele/konfiguration.yaml')
        self.assertEqual(config['adapters']['kubevirt']['timeoutSeconds'], 30)


class DefaultConfigTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root/'config.yaml'
        self.state = self.root/'state.sqlite3'
        adapter = {'command': sys.executable, 'args': [], 'timeoutSeconds': 5}
        self.source.write_text(yaml.safe_dump({
            'stateFile': str(self.state),
            'adapters': {'kubevirt': adapter, 'aws': {**adapter, 'args': []}},
        }), encoding='utf-8')
        self.model_path = ROOT/'modell/beispiele/referenz.yaml'

    def invoke(self, arguments):
        stderr = StringIO()
        with redirect_stdout(StringIO()), redirect_stderr(stderr):
            result = run(build_parser().parse_args(arguments))
        return result, stderr.getvalue()

    def test_create_uses_platform_default(self):
        for platform in ('kubevirt', 'aws'):
            with self.subTest(platform=platform), \
                    patch('agent.cli.default_config_path', return_value=self.source) as select, \
                    patch('agent.lebenszyklus.create') as create:
                result, error = self.invoke([
                    'create', str(self.model_path), '--platform', platform,
                    '--run-id', 'default-01', '--operation-id', 'create-default-01',
                ])
                self.assertEqual((result, error), (0, ''))
                select.assert_called_once_with(platform)
                self.assertEqual(create.call_args.args[0]['stateFile'], self.state)
                self.assertEqual(create.call_args.args[3], platform)
                self.assertFalse(self.state.exists())

    def test_explicit_config_wins(self):
        with patch('agent.cli.default_config_path') as select, \
                patch('agent.lebenszyklus.create') as create:
            result, error = self.invoke([
                '--config', str(self.source), 'create', str(self.model_path),
                '--platform', 'aws', '--run-id', 'explicit-01',
            ])
        self.assertEqual((result, error), (0, ''))
        select.assert_not_called()
        self.assertEqual(create.call_args.args[0]['stateFile'], self.state)

    def test_stored_platform_selects_default(self):
        store = StateStore(self.state)
        model = load_model(self.model_path)
        for platform in ('kubevirt', 'aws'):
            run_id = f'{platform}-01'
            store.start_create(run_id, f'create-{run_id}', platform, model)
            for operation in ('status', 'reset', 'delete'):
                with self.subTest(platform=platform, operation=operation), \
                        patch('agent.cli.default_config_path', return_value=self.source) as select, \
                        patch(f'agent.lebenszyklus.{operation}') as command:
                    result, error = self.invoke([operation, '--run-id', run_id])
                    self.assertEqual((result, error), (0, ''))
                    expected = ['kubevirt'] if platform == 'kubevirt' else ['kubevirt', 'aws']
                    self.assertEqual([call.args[0] for call in select.call_args_list], expected)
                    command.assert_called_once()
                    self.assertEqual(command.call_args.args[1], run_id)


class AgentCliTests(unittest.TestCase):

    def invoke(self, arguments, config=ROOT/'agent/beispiele/konfiguration.yaml'):
        env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING='cp1252')
        config_args = [] if config is None else ['--config', str(config)]
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, '-m', 'agent', *config_args, *arguments],
                                    cwd=folder, env=env, capture_output=True,
                                    text=True, encoding='utf-8', timeout=15)
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertNotIn('Traceback', result.stderr)
        return result

    def test_help(self):
        for command in [[], ['create'], ['status'], ['reset'], ['delete'], ['platform-status']]:
            with self.subTest(command=command):
                result = self.invoke([*command, '--help'], config=None)
                self.assertEqual(result.returncode, 0)
                self.assertIn('usage: python -m agent', result.stdout)
                self.assertNotIn('__main__', result.stdout)
                self.assertEqual(result.stderr, '')
        result = self.invoke(['--help'], config=None)
        for expected in ['Name (--name)', '--run-id', 'Operationskennung (--operation-id)', 'Beispiele:']:
            self.assertIn(expected, result.stdout)

    def test_bad_arguments_and_invalid_model(self):
        for arguments in [[], ['unknown'], ['status', '--count', '2'], ['platform-status'],
                          ['reset', '--run-id', 'lokal-01', '--timeout-seconds', '0'],
                          ['create', 'definition.yaml', '--run-id', 'lokal-01',
                           '--platform', 'unknown']]:
            with self.subTest(arguments=arguments):
                result = self.invoke(arguments)
                self.assertEqual(result.returncode, 2)
                self.assertTrue(result.stderr)
        for name, message in [('ungueltig-ram.yaml', '$.vm.resources.minMemoryMiB'),
                              ('missing.yaml', 'missing.yaml wurde nicht gefunden')]:
            with self.subTest(name=name):
                result = self.invoke(['create', str(ROOT/'modell/beispiele'/name),
                                      '--platform', 'kubevirt', '--run-id', 'lokal-01'])
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertNotIn('noch nicht implementiert', result.stderr)


    def test_group_numbers_names(self):
        config = ROOT/'agent/beispiele/konfiguration.yaml'
        common = ['--run-id', 'gruppe', '--count', '5']
        model = str(ROOT/'modell/beispiele/referenz.yaml')
        counts = [f'gruppe-{index}' for index in range(1, 6)]
        for operation, extra in (
            ('create', [model, '--platform', 'kubevirt', '--operation-id', 'auftrag']),
            ('status', []),
            ('delete', ['--operation-id', 'abbau']),
        ):
            with self.subTest(operation=operation), patch(f'agent.lebenszyklus.{operation}') as command:
                args = build_parser().parse_args(['--config', str(config), operation, *common, *extra])
                self.assertEqual(run(args), 0)
                self.assertEqual([call.args[1] for call in command.call_args_list], counts)
                if operation != 'status':
                    prefix = 'auftrag' if operation == 'create' else 'abbau'
                    self.assertEqual([call.args[2] for call in command.call_args_list],
                                     [f'{prefix}-{index}' for index in range(1, 6)])

    def test_group_shares_operation_id(self):
        config = ROOT/'agent/beispiele/konfiguration.yaml'
        model = str(ROOT/'modell/beispiele/referenz.yaml')
        for operation, extra in (
            ('create', [model, '--platform', 'kubevirt']),
            ('create', [model, '--platform', 'kubevirt', '--parallel', '3']),
            ('reset', []),
            ('delete', []),
        ):
            with self.subTest(operation=operation, extra=extra[2:]), \
                    patch(f'agent.lebenszyklus.{operation}') as command, redirect_stdout(StringIO()):
                args = build_parser().parse_args([
                    '--config', str(config), operation, '--name', 'klasse', '--count', '3', *extra])
                self.assertEqual(run(args), 0)
                operations = sorted(call.args[2] for call in command.call_args_list)
                prefix = operations[0][:-2]
                self.assertRegex(prefix, '^[0-9a-f]{32}$')
                self.assertEqual(operations, [f'{prefix}-{index}' for index in range(1, 4)])

    def test_capacity_limit(self):
        model_path = ROOT/'modell/beispiele/referenz.yaml'
        model = load_model(model_path)
        config = ROOT/'agent/beispiele/konfiguration.yaml'
        args = build_parser().parse_args([
            '--config', str(config), 'create', str(model_path), '--platform', 'kubevirt',
            '--run-id', 'gruppe', '--count', '5', '--operation-id', 'auftrag',
        ])
        with tempfile.TemporaryDirectory() as folder:
            store = StateStore(Path(folder)/'state.sqlite3')
            for index in range(MAX_VMS - 1):
                store.start_create(f'belegt-{index}', f'create-belegt-{index}', 'kubevirt', model)

            def reserve_vm(config, run_id, operation_id, platform, definition, timeout):
                store.start_create(run_id, operation_id, platform, definition)

            stderr = StringIO()
            with patch('agent.lebenszyklus.create', side_effect=reserve_vm) as create, redirect_stderr(stderr):
                self.assertEqual(run(args), 1)
            self.assertEqual([call.args[1] for call in create.call_args_list], ['gruppe-1', 'gruppe-2'])
            self.assertIn('gruppe-2', stderr.getvalue())
            self.assertIn(f'Obergrenze von {MAX_VMS}', stderr.getvalue())
            self.assertEqual(store.get('gruppe-1')['phase'], 'creating')
            with self.assertRaises(StateError):
                store.get('gruppe-2')

        result = self.invoke(['status', '--run-id', 'gruppe', '--count', str(MAX_VMS + 1)])
        self.assertEqual(result.returncode, 2)
        self.assertIn(f'zwischen 1 und {MAX_VMS}', result.stderr)

    def test_parallel_create_overlaps(self):
        config = ROOT/'agent/beispiele/konfiguration.yaml'
        args = build_parser().parse_args([
            '--config', str(config), 'create', str(ROOT/'modell/beispiele/referenz.yaml'),
            '--platform', 'kubevirt', '--run-id', 'gruppe', '--count', '3', '--parallel', '2',
        ])
        first_pair = Barrier(2, timeout=5)

        def create(config, run_id, operation_id, platform, model, timeout, *, cancel):
            if run_id in ('gruppe-1', 'gruppe-2'):
                first_pair.wait()
            emit('create_started', run_id, operation_id)

        output = StringIO()
        with patch('agent.lebenszyklus.create', side_effect=create), redirect_stdout(output):
            self.assertEqual(run(args), 0)
        for run_id in ('gruppe-1', 'gruppe-2', 'gruppe-3'):
            self.assertIn(f'[{run_id}] Lernumgebung wird erstellt.', output.getvalue())

    def test_interrupted_parallel_create_waits(self):
        config = ROOT/'agent/beispiele/konfiguration.yaml'
        args = build_parser().parse_args([
            '--config', str(config), 'create', str(ROOT/'modell/beispiele/referenz.yaml'),
            '--platform', 'kubevirt', '--name', 'gruppe', '--count', '4', '--parallel', '2',
        ])
        started = Barrier(3, timeout=5)
        stopped = []

        def create(config, run_id, operation_id, platform, model, timeout, *, cancel):
            started.wait()
            # Ein laufender Auftrag endet erst, wenn der Abbruch bei ihm angekommen ist.
            self.assertTrue(cancel.wait(5))
            stopped.append(run_id)
            raise KeyboardInterrupt

        def interrupt(*arguments, **options):
            started.wait()
            raise KeyboardInterrupt

        stderr = StringIO()
        with patch('agent.lebenszyklus.create', side_effect=create), \
                patch('agent.cli.wait', side_effect=interrupt), \
                redirect_stdout(StringIO()), redirect_stderr(stderr):
            self.assertEqual(run(args), 130)
        self.assertEqual(sorted(stopped), ['gruppe-1', 'gruppe-2'])
        self.assertIn('werden angehalten', stderr.getvalue())
        self.assertIn('Bitte warten', stderr.getvalue())
        self.assertIn('Zustand mit status prüfen', stderr.getvalue())

    def test_json_option(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root/'config.yaml'
            config.write_text(yaml.safe_dump({
                'stateFile': 'state.sqlite3', 'adapters': {'kubevirt': {
                    'command': str(root/'missing-adapter'), 'args': [], 'timeoutSeconds': 1}},
            }), encoding='utf-8')
            for index, before in enumerate((True, False)):
                arguments = ['create', str(ROOT/'modell/beispiele/referenz.yaml'),
                             '--platform', 'kubevirt', '--run-id', f'json-{index}',
                             '--operation-id', f'create-json-{index}']
                arguments = ['--json', *arguments] if before else [*arguments, '--json']
                with self.subTest(before_command=before):
                    result = self.invoke(arguments, config=config)
                    self.assertEqual(result.returncode, 1)
                    events = [json.loads(line) for line in result.stdout.splitlines()]
                    self.assertEqual([e['event'] for e in events], ['create_started', 'error'])
                    self.assertEqual(events[-1]['operationId'], f'create-json-{index}')
                    self.assertIn('timeUtc', events[-1])
                    self.assertEqual(events[-1]['resources'], [])

    def test_overview_reads_only(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root/'config.yaml'
            config.write_text(yaml.safe_dump({
                'stateFile': 'state.sqlite3', 'adapters': {'kubevirt': {
                    'command': sys.executable, 'timeoutSeconds': 10,
                    'args': [str(ROOT/'tests/fixtures/mcp_adapter.py'), 'success']}},
            }), encoding='utf-8')
            result = self.invoke(['status'], config=config)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('keine Lernumgebungen gespeichert', result.stdout)
            self.assertFalse((root/'state.sqlite3').exists())

            model = load_model(ROOT/'modell/beispiele/referenz.yaml')
            store = StateStore(root/'state.sqlite3')
            store.start_create('lokal-01', 'create-lokal-01', 'kubevirt', model)
            store.start_create('cloud-01', 'create-cloud-01', 'aws', model)
            before = (root/'state.sqlite3').read_bytes()

            result = self.invoke(['status'], config=config)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Vorhandene Lernumgebungen: 2', result.stdout)
            for expected in ['lokal-01', 'KubeVirt', 'cloud-01', 'AWS EC2', 'Wird erstellt']:
                self.assertIn(expected, result.stdout)
            result = self.invoke(['status', '--all'], config=config)
            self.assertIn('Gespeicherte Lernumgebungen: 2', result.stdout)
            result = self.invoke(['status', '--run-id', 'lokal-01', '--all'], config=config)
            self.assertEqual(result.returncode, 2)
            self.assertIn('--all', result.stderr)
            result = self.invoke(['status', '--platform', 'aws'], config=config)
            self.assertIn('cloud-01', result.stdout)
            self.assertNotIn('lokal-01', result.stdout)
            result = self.invoke(['status', '--json'], config=config)
            data = json.loads(result.stdout)
            self.assertEqual(data['event'], 'overview')
            self.assertEqual({run['runId'] for run in data['runs']}, {'lokal-01', 'cloud-01'})
            self.assertEqual(set(data['runs'][0]), {'runId', 'platform', 'storedPhase', 'updatedAt'})
            # Die Übersicht darf weder den Zustand noch das Inventar verändern.
            self.assertEqual((root/'state.sqlite3').read_bytes(), before)

    def temporary_config(self, folder):
        # Schreibende Befehle dürfen in Tests nie die echte Zustandsdatenbank erreichen.
        config = Path(folder)/'config.yaml'
        config.write_text(yaml.safe_dump({
            'stateFile': 'state.sqlite3', 'adapters': {'kubevirt': {
                'command': sys.executable, 'timeoutSeconds': 10,
                'args': [str(ROOT/'tests/fixtures/mcp_adapter.py'), 'success']}},
        }), encoding='utf-8')
        return config


class OutputTests(unittest.TestCase):

    def test_status_output(self):
        for phase, vm_ready, service_ready in [('error', True, True), ('ready', True, False)]:
            out = io.StringIO()
            with self.subTest(phase=phase), redirect_stdout(out), output_mode():
                emit('status', 'run-01', 'operation-01', storedPhase=phase,
                     vmState='Running', vmiPhase='Running', vmReady=vm_ready,
                     serviceReady=service_ready, httpUrl='http://test.invalid/',
                     sshHost='test.invalid', sshPort=2222,
                     resources=[{'kind': 'VirtualMachine', 'resource_id': 'internal-uid'}])
            text = out.getvalue()
            self.assertIn('Gespeicherter Zustand: ' + ('Fehler' if phase == 'error' else 'Bereit'), text)
            self.assertIn('HTTP-Dienst: ' + ('Bereit' if service_ready else 'Nicht bestätigt'), text)
            self.assertIn('Virtuelle Maschinen: 1', text)
            self.assertIn('Zugehörige Ressourcen: 0', text)
            self.assertNotIn('VM-Instanz:', text)
            self.assertIn('SSH: test.invalid, Port 2222', text)
            self.assertNotIn('internal-uid', text)

    def test_error_names_operation_id(self):
        out = io.StringIO()
        with redirect_stdout(out), output_mode():
            emit('error', 'run-01', 'operation-01', code='interrupted', resources=[])
        self.assertIn('denselben Befehl mit --operation-id operation-01 ausführen.', out.getvalue())

    def test_group_names_operation_id_once(self):
        out = io.StringIO()
        with redirect_stdout(out), output_mode(), group_mode('gruppe-01'):
            emit('error', 'klasse-1', 'gruppe-01-1', code='interrupted', resources=[])
            emit('error', 'klasse-2', 'gruppe-01-2', code='interrupted', resources=[])
        text = out.getvalue()
        self.assertEqual(text.count('--operation-id'), 1)
        self.assertTrue(text.rstrip().endswith(
            'Zum Fortsetzen der ganzen Gruppe denselben Befehl mit --operation-id gruppe-01 ausführen.'))
        out = io.StringIO()
        with redirect_stdout(out), output_mode(), group_mode('gruppe-02'):
            emit('deleted', 'klasse-1', 'gruppe-02-1', alreadyAbsent=False)
        self.assertNotIn('--operation-id', out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out), output_mode():
            emit('error', 'run-01', 'operation-01', code='interrupted', resources=[])
        self.assertIn('--operation-id operation-01 ausführen.', out.getvalue())


if __name__ == '__main__':
    unittest.main()
