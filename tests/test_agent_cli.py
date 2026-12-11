from contextlib import redirect_stderr, redirect_stdout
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

from agent.cli import build_parser, run
from agent.ausgabe import emit, group_mode, output_mode, platform_result, run_overview
from agent.zustand import StateError, StateStore
from gemeinsam import MAX_VMS
from modell.validierung import load_model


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

    def test_help_for_all_commands(self):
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

    def test_missing_and_unknown_arguments(self):
        for arguments in [[], ['unknown'], ['status', '--count', '2'], ['platform-status'],
                          ['reset', '--run-id', 'lokal-01', '--timeout-seconds', '0'],
                          ['create', 'definition.yaml', '--run-id', 'lokal-01',
                           '--platform', 'unknown']]:
            with self.subTest(arguments=arguments):
                result = self.invoke(arguments)
                self.assertEqual(result.returncode, 2)
                self.assertTrue(result.stderr)

    def test_invalid_model_rejected(self):
        for name, message in [('ungueltig-ram.yaml', '$.vm.resources.minMemoryMiB'),
                              ('missing.yaml', 'missing.yaml wurde nicht gefunden')]:
            with self.subTest(name=name):
                result = self.invoke(['create', str(ROOT/'modell/beispiele'/name),
                                      '--platform', 'kubevirt', '--run-id', 'lokal-01'])
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertNotIn('noch nicht implementiert', result.stderr)

    def test_platform_selects_default_config_outside_the_repository(self):
        result = self.invoke([
            'create', str(ROOT/'modell/beispiele/ungueltig-ram.yaml'),
            '--platform', 'kubevirt', '--run-id', 'default-01',
        ], config=None)
        self.assertEqual(result.returncode, 1)
        self.assertIn('$.vm.resources.minMemoryMiB', result.stderr)
        self.assertNotIn('Konfigurationsfehler', result.stderr)

    def test_batch_uses_numbered_run_ids_for_create_status_and_delete(self):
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

    def test_group_without_operation_id_shares_one_generated_prefix(self):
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

    def test_base_name_of_a_group_names_its_machines_and_the_count(self):
        model = load_model(ROOT/'modell/beispiele/referenz.yaml')
        with tempfile.TemporaryDirectory() as folder:
            config = self.temporary_config(folder)
            store = StateStore(Path(folder)/'state.sqlite3')
            for name in ('klasse-1', 'klasse-2', 'klasse-3', 'klasse-b', 'einzel-7'):
                store.start_create(name, f'create-{name}', 'kubevirt', model)
            for operation, name, expected in (
                ('status', 'klasse', 'Gruppe klasse-1 bis klasse-3. Für die ganze Gruppe --count 3 anhängen'),
                ('reset', 'klasse', '--count 3 anhängen'),
                ('delete', 'klasse', '--count 3 anhängen'),
                ('status', 'einzel', 'Vorhanden ist einzel-7; diesen Namen angeben.'),
                ('status', 'andere', 'status ohne --name'),
            ):
                with self.subTest(operation=operation, name=name):
                    result = self.invoke([operation, '--name', name], config=config)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(f'Unter dem Namen "{name}" ist keine Umgebung gespeichert.', result.stderr)
                    self.assertIn(expected, result.stderr)

    def test_create_batch_stops_at_existing_vm_capacity_limit(self):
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

    def test_count_above_limit_is_rejected(self):
        result = self.invoke(['status', '--run-id', 'gruppe', '--count', str(MAX_VMS + 1)])
        self.assertEqual(result.returncode, 2)
        self.assertIn(f'zwischen 1 und {MAX_VMS}', result.stderr)

    def test_parallel_create_overlaps_and_keeps_run_ids_in_output(self):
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

    def test_interrupted_parallel_create_waits_for_running_orders_and_says_so(self):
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

    def test_parallel_create_cannot_exceed_remaining_capacity(self):
        config = ROOT/'agent/beispiele/konfiguration.yaml'
        model_path = ROOT/'modell/beispiele/referenz.yaml'
        model = load_model(model_path)
        args = build_parser().parse_args([
            '--config', str(config), 'create', str(model_path), '--platform', 'kubevirt',
            '--run-id', 'gruppe', '--count', '2', '--parallel', '2',
        ])
        with tempfile.TemporaryDirectory() as folder:
            store = StateStore(Path(folder)/'state.sqlite3')
            for index in range(MAX_VMS - 1):
                store.start_create(f'belegt-{index}', f'create-belegt-{index}', 'kubevirt', model)
            ready = Barrier(2, timeout=5)

            def reserve_vm(config, run_id, operation_id, platform, definition, timeout, *, cancel):
                ready.wait()
                store.start_create(run_id, operation_id, platform, definition)

            stderr = StringIO()
            with patch('agent.lebenszyklus.create', side_effect=reserve_vm), redirect_stderr(stderr):
                self.assertEqual(run(args), 1)
            self.assertEqual(stderr.getvalue().count(f'Obergrenze von {MAX_VMS}'), 1)
            with store.connection() as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM runs').fetchone()[0], MAX_VMS)

    def test_parallel_create_also_overlaps_on_aws(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder)/'aws.yaml'
            config.write_text(yaml.safe_dump({
                'stateFile': 'state.sqlite3',
                'adapters': {'aws': {'command': 'unused', 'args': [], 'timeoutSeconds': 30}},
            }), encoding='utf-8')
            args = build_parser().parse_args([
                '--config', str(config), 'create', str(ROOT/'modell/beispiele/referenz.yaml'),
                '--platform', 'aws', '--name', 'gruppe', '--count', '3', '--parallel', '2',
            ])
            first_pair = Barrier(2, timeout=5)
            platforms = []

            def create(config, run_id, operation_id, platform, model, timeout, *, cancel):
                platforms.append(platform)
                if run_id in ('gruppe-1', 'gruppe-2'):
                    first_pair.wait()
                emit('create_started', run_id, operation_id)

            output = StringIO()
            with patch('agent.lebenszyklus.create', side_effect=create), redirect_stdout(output):
                self.assertEqual(run(args), 0)
        self.assertEqual(platforms, ['aws'] * 3)
        for run_id in ('gruppe-1', 'gruppe-2', 'gruppe-3'):
            self.assertIn(f'[{run_id}] Lernumgebung wird erstellt.', output.getvalue())

    def test_parallel_above_count_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder)/'config.yaml'
            config.write_text(yaml.safe_dump({'stateFile': 'state.sqlite3', 'adapters': {
                platform: {'command': 'unused', 'args': [], 'timeoutSeconds': 30}
                for platform in ('kubevirt', 'aws')}}), encoding='utf-8')
            for platform in ('kubevirt', 'aws'):
                with self.subTest(platform=platform), patch('agent.lebenszyklus.create') as create, \
                        redirect_stderr(StringIO()) as stderr:
                    args = build_parser().parse_args([
                        '--config', str(config), 'create', str(ROOT/'modell/beispiele/referenz.yaml'),
                        '--platform', platform, '--name', 'gruppe', '--count', '2', '--parallel', '3',
                    ])
                    self.assertEqual(run(args), 1)
                    self.assertIn('--parallel darf höchstens --count sein.', stderr.getvalue())
                    create.assert_not_called()

    def test_valid_create_reports_adapter_start_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder)/'config.yaml'
            config.write_text(yaml.safe_dump({
                'stateFile': 'zustand.sqlite3', 'adapters': {'kubevirt': {
                    'command': str(Path(folder)/'missing-adapter'), 'args': [], 'timeoutSeconds': 1}},
            }), encoding='utf-8')
            result = self.invoke(['create', str(ROOT/'modell/beispiele/referenz.yaml'),
                                  '--platform', 'kubevirt', '--run-id', 'lokal-01'], config=config)
        self.assertEqual(result.returncode, 1)
        self.assertIn('MCP-Adapter', result.stderr)
        self.assertIn('Lernumgebung wird erstellt.', result.stdout)
        self.assertIn('Bekannte Ressourcen zur weiteren Prüfung:', result.stdout)
        self.assertNotIn('resource_id', result.stdout)

    def test_json_option_works_before_and_after_the_command_and_keeps_error_events(self):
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

    def test_status_is_readable_by_default_and_json_is_explicit_over_real_stdio(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root/'config.yaml'
            config.write_text(yaml.safe_dump({
                'stateFile': 'state.sqlite3', 'adapters': {'kubevirt': {
                    'command': sys.executable, 'timeoutSeconds': 10,
                    'args': [str(ROOT/'tests/fixtures/mcp_adapter.py'), 'success']}},
            }), encoding='utf-8')
            store = StateStore(root/'state.sqlite3')
            store.start_create('readable-01', 'create-readable-01', 'kubevirt',
                               load_model(ROOT/'modell/beispiele/referenz.yaml'))
            store.record_resource('readable-01', 'create-readable-01', 'VirtualMachine', 'known-uid')
            store.fail('readable-01', 'create-readable-01', 'timeout')
            result = self.invoke(['status', '--run-id', 'readable-01'], config=config)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Gespeicherter Zustand: Fehler', result.stdout)
            self.assertIn('VM: Nicht vorhanden', result.stdout)
            self.assertIn('HTTP-Dienst: Nicht bestätigt', result.stdout)
            self.assertIn('Virtuelle Maschinen: 0', result.stdout)
            self.assertIn('Zugehörige Ressourcen: 0', result.stdout)
            self.assertNotIn('known-uid', result.stdout)
            result = self.invoke(['status', '--run-id', 'readable-01', '--json'], config=config)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertEqual(data['event'], 'status')
            self.assertEqual(data['storedPhase'], 'error')
            self.assertFalse(data['serviceReady'])
            self.assertEqual(data['resources'], [])
            self.assertEqual(store.get('readable-01')['resources'][0]['resource_id'], 'known-uid')

    def test_status_without_run_id_lists_stored_runs_read_only(self):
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

    def test_existing_run_operations_require_a_stored_environment(self):
        for operation in ['status', 'reset', 'delete']:
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as folder:
                arguments = [operation, '--run-id', 'lokal-01']
                if operation == 'reset':
                    arguments += ['--operation-id', 'reset-01', '--timeout-seconds', '1200']
                result = self.invoke(arguments, config=self.temporary_config(folder))
                self.assertEqual(result.returncode, 1)
                self.assertIn('keine Umgebung gespeichert', result.stderr)
                self.assertIn('"lokal-01"', result.stderr)
                self.assertIn('status ohne --name', result.stderr)
                self.assertEqual(result.stdout, '')

    def test_text_output_ends_with_one_blank_line(self):
        with tempfile.TemporaryDirectory() as folder:
            config = self.temporary_config(folder)
            overview = self.invoke(['status'], config=config)
            self.assertEqual(overview.returncode, 0, overview.stderr)
            self.assertTrue(overview.stdout.endswith('gespeichert.\n\n'))
            # JSON bleibt ohne Zusatzzeile, und eine reine Fehlermeldung erzeugt keine Ausgabe.
            data = self.invoke(['status', '--json'], config=config)
            self.assertEqual(json.loads(data.stdout)['event'], 'overview')
            self.assertFalse(data.stdout.endswith('\n\n'))
            missing = self.invoke(['status', '--name', 'fehlt-01'], config=config)
            self.assertEqual((missing.returncode, missing.stdout), (1, ''))

    def test_invalid_ids_name_the_rule_before_any_state_access(self):
        model = str(ROOT/'modell/beispiele/referenz.yaml')
        state = ROOT/'agent/beispiele/zustand.sqlite3'
        existed = state.exists()
        for arguments, expected in [
                (['create', model, '--platform', 'kubevirt', '--run-id', 'Demo_01'],
                 'Ungültiger Name "Demo_01"'),
                (['status', '--name', 'Demo_01'], 'Ungültiger Name "Demo_01"'),
                (['reset', '--run-id', 'demo-01', '--operation-id', 'Reset 1'],
                 'Ungültige Operationskennung "Reset 1"'),
                (['delete', '--run-id', 'a' * 62, '--count', '2'],
                 'Ungültiger Name mit Nummernzusatz')]:
            with self.subTest(arguments=arguments):
                result = self.invoke(arguments)
                self.assertEqual(result.returncode, 1)
                self.assertIn(expected, result.stderr)
                self.assertIn('Beispiel: demo-01', result.stderr)
                self.assertEqual(result.stdout, '')
        self.assertEqual(state.exists(), existed)

    def test_overview_works_without_config_and_platform(self):
        # Nur die lesende Übersicht läuft gegen die Standardkonfiguration; sie legt keine
        # Datenbank an. Die Wahl nach gespeicherter Plattform prüft test_agent_default_config.
        state = ROOT/'agent/beispiele/zustand.sqlite3'
        existed = state.exists()
        result = self.invoke(['status'], config=None)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(state.exists(), existed)

    @unittest.skipIf(os.name == 'nt', 'Geschlossene Pipes verhalten sich unter Windows anders.')
    def test_closed_output_ends_without_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            config = self.temporary_config(folder)
            process = subprocess.Popen(
                [sys.executable, '-m', 'agent', '--config', str(config), 'status', '--all'],
                cwd=folder, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8')
            process.stdout.close()
            error = process.stderr.read()
            process.stderr.close()
            self.assertEqual(process.wait(timeout=15), 1)
        self.assertNotIn('Traceback', error)
        self.assertIn('Ausgabe wurde geschlossen', error)

    def test_missing_config_file(self):
        with tempfile.TemporaryDirectory() as folder:
            result = self.invoke(['status', '--run-id', 'lokal-01'],
                                 config=Path(folder)/'missing.yaml')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Konfigurationsfehler:', result.stderr)
        self.assertIn('nicht gelesen', result.stderr)

    def test_invalid_config_does_not_echo_values(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'invalid.yaml'
            path.write_text('stateFile: PRIVATE-CONTENT\nadapters: []\n', encoding='utf-8')
            result = self.invoke(['status', '--run-id', 'lokal-01'], config=path)
        self.assertEqual(result.returncode, 1)
        self.assertIn('Konfigurationsfehler:', result.stderr)
        self.assertNotIn('PRIVATE-CONTENT', result.stderr)

    def test_unconfigured_platform_rejected(self):
        result = self.invoke(['create', str(ROOT/'modell/beispiele/referenz.yaml'),
                              '--platform', 'aws', '--run-id', 'cloud-01'])
        self.assertEqual(result.returncode, 1)
        self.assertIn('kein Adapter konfiguriert', result.stderr)


if __name__ == '__main__':
    unittest.main()


class OutputTests(unittest.TestCase):
    def test_status_separates_stored_phase_vm_and_http_readiness_without_uid_dump(self):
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

    def test_status_counts_machines_separately_from_related_resources(self):
        kubevirt = ['VirtualMachine', 'VirtualMachineInstance', 'Pod', 'DataVolume',
                    'PersistentVolumeClaim', 'PersistentVolume', 'Service', 'EndpointSlice']
        aws = ['EC2Instance', 'EBSVolume', 'NetworkInterface', 'SecurityGroup']
        for kinds, vmi_phase, expected in [
                (kubevirt, 'Scheduling', 'Zugehörige Ressourcen: 7 (Ausführung 2, Speicher 3, Netzwerk 2)'),
                (aws, 'Running', 'Zugehörige Ressourcen: 3 (Speicher 1, Netzwerk 2)'),
                (['VirtualMachine', 'Unbekannt'], 'Running', 'Zugehörige Ressourcen: 1 (Weitere 1)')]:
            out = io.StringIO()
            with self.subTest(kinds=kinds), redirect_stdout(out), output_mode():
                emit('status', 'run-01', 'operation-01', storedPhase='ready', vmState='Running',
                     vmiPhase=vmi_phase, vmReady=True, serviceReady=True, httpUrl=None,
                     sshHost=None, sshPort=None,
                     resources=[{'kind': kind, 'resource_id': 'uid'} for kind in kinds])
            text = out.getvalue()
            self.assertIn('Virtuelle Maschinen: 1', text)
            self.assertIn(expected, text)
            # Die VM-Instanz erscheint nur bei abweichendem Zustand.
            self.assertEqual('VM-Instanz: Wird eingeplant' in text, vmi_phase == 'Scheduling')

    def test_overview_hides_removed_runs_unless_all_are_requested(self):
        runs = [{'run_id': 'demo-01', 'platform': 'kubevirt', 'phase': 'ready',
                 'updated_at': '2026-11-25T19:30:00+00:00'},
                {'run_id': 'alt-01', 'platform': 'kubevirt', 'phase': 'absent',
                 'updated_at': '2026-11-18T00:29:00+00:00'}]
        out = io.StringIO()
        with redirect_stdout(out):
            run_overview(runs)
        text = out.getvalue()
        self.assertIn('Vorhandene Lernumgebungen: 1', text)
        self.assertIn('demo-01', text)
        self.assertNotIn('alt-01', text)
        self.assertIn('Abgebaute Lernumgebungen: 1 (Anzeige mit status --all)', text)
        out = io.StringIO()
        with redirect_stdout(out):
            run_overview(runs, show_all=True)
        self.assertIn('Gespeicherte Lernumgebungen: 2', out.getvalue())
        self.assertIn('alt-01', out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            run_overview(runs[1:])
        self.assertIn('Es sind keine Lernumgebungen vorhanden.', out.getvalue())
        self.assertNotIn('Live-Zustand', out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            run_overview(runs, json_output=True)
        self.assertEqual(len(json.loads(out.getvalue())['runs']), 2)

    def test_overview_is_ordered_by_name_with_numbers_by_value(self):
        runs = [{'run_id': name, 'platform': 'kubevirt', 'phase': phase,
                 'updated_at': '2026-11-27T09:00:00+00:00'}
                for name, phase in (('klasse-10', 'ready'), ('alt-1', 'absent'), ('klasse-2', 'ready'),
                                    ('demo-01', 'ready'), ('klasse-1', 'error'))]
        out = io.StringIO()
        with redirect_stdout(out):
            run_overview(runs, show_all=True)
        names = [line.split()[0] for line in out.getvalue().splitlines()[2:7]]
        self.assertEqual(names, ['demo-01', 'klasse-1', 'klasse-2', 'klasse-10', 'alt-1'])
        out = io.StringIO()
        with redirect_stdout(out):
            run_overview(runs, json_output=True)
        self.assertEqual([run['runId'] for run in json.loads(out.getvalue())['runs']],
                         [run['run_id'] for run in runs])

    def test_consecutive_machines_are_separated_by_a_blank_line(self):
        fields = dict(storedPhase='ready', vmState='Running', vmiPhase='Running', vmReady=True,
                      serviceReady=True, httpUrl=None, sshHost=None, sshPort=None, resources=[])
        out = io.StringIO()
        with redirect_stdout(out), output_mode():
            emit('status', 'paar-1', 'op-1', **fields)
            emit('status', 'paar-2', 'op-2', **fields)
        text = out.getvalue()
        self.assertTrue(text.startswith('Maschine: paar-1\n'))
        self.assertIn('\n\nMaschine: paar-2\n', text)
        self.assertEqual(text.count('\n\n'), 1)
        out = io.StringIO()
        with redirect_stdout(out), output_mode(prefix='paar-1'):
            emit('status', 'paar-1', 'op-1', **fields)
        self.assertNotIn('\n\n', out.getvalue())

    def test_intermediate_kubevirt_state_is_translated(self):
        out = io.StringIO()
        with redirect_stdout(out), output_mode():
            emit('waiting', 'run-01', 'create-01', vmReady=False, vmState='WaitingForVolumeBinding',
                 vmiPhase='Absent', remainingSeconds=890)
        self.assertIn('VM: Wartet auf Datenträger.', out.getvalue())
        self.assertNotIn('Unbekannt', out.getvalue())

    def test_progress_does_not_claim_http_readiness_early_and_reduces_unchanged_delete_reports(self):
        out = io.StringIO()
        with redirect_stdout(out), output_mode(), patch('agent.ausgabe.time.monotonic', side_effect=[0, 5, 31, 32]):
            emit('reset_started', 'run-01', 'reset-01', stage='deleting')
            for count in (13, 13, 13, 4):
                emit('waiting_for_deletion', 'run-01', 'reset-01', knownResources=count)
            emit('reset_recreating', 'run-01', 'reset-01', modelHash='hash')
            emit('waiting', 'run-01', 'reset-01', vmReady=True, vmState='Running',
                 vmiPhase='Running', remainingSeconds=65)
        text = out.getvalue()
        self.assertEqual(text.count('Noch 13 bekannte Ressourcen'), 2)
        self.assertIn('Noch 4 bekannte Ressourcen', text)
        self.assertIn('HTTP-Dienst noch nicht bestätigt.', text)
        self.assertIn('Zeitlimit in 1 min 05 s.', text)
        self.assertNotIn('erfolgreich zurückgesetzt', text)

    def test_error_names_operation_id_for_resume(self):
        out = io.StringIO()
        with redirect_stdout(out), output_mode():
            emit('error', 'run-01', 'operation-01', code='interrupted', resources=[])
        self.assertIn('denselben Befehl mit --operation-id operation-01 ausführen.', out.getvalue())

    def test_group_names_its_shared_operation_id_once_after_all_machines(self):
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

    def test_json_retains_full_events_and_output_context_is_restored_after_exception(self):
        out = io.StringIO()
        with redirect_stdout(out):
            with self.assertRaises(RuntimeError), output_mode():
                raise RuntimeError('Ende des Ausgabe-Kontexts')
            with output_mode(json_output=True):
                emit('error', 'run-01', 'operation-01', code='timeout',
                     resources=[{'kind': 'VirtualMachine', 'resource_id': 'known-uid'}])
            emit('deleted', 'run-01', 'operation-01', alreadyAbsent=True)
        events = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(events[0]['resources'][0]['resource_id'], 'known-uid')
        self.assertEqual(events[0]['code'], 'timeout')
        self.assertIn('timeUtc', events[0])
        self.assertEqual(events[1]['event'], 'deleted')

    def test_platform_summary_distinguishes_unready_nodes_and_lists_machines(self):
        result = {'protocolVersion': 'test-version', 'status': {
            'platform': 'kubevirt', 'kubevirtPhase': 'Deployed',
            'nodes': [{'name': 'test-node', 'ready': False}],
            'virtualMachines': [{'namespace': 'test', 'name': 'vm', 'state': 'Stopped'}],
            'virtualMachineInstances': [],
        }}
        out = io.StringIO()
        with redirect_stdout(out):
            platform_result(result)
        text = out.getvalue()
        self.assertIn('test-node: Nicht bereit', text)
        self.assertIn('test/vm: Gestoppt', text)
        self.assertIn('VM-Instanzen: 0', text)
        out = io.StringIO()
        with redirect_stdout(out):
            platform_result(result, json_output=True)
        self.assertEqual(json.loads(out.getvalue()), result)


if __name__ == '__main__':
    unittest.main()
