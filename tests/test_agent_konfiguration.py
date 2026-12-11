from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent.konfiguration import ConfigurationError, load_config, default_config_path
from agent.cli import build_parser, run
from agent.zustand import StateStore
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

    def test_valid_config_resolves_relative_state_path_without_creating_it(self):
        config = self.write(self.reference)
        self.assertEqual(config['stateFile'], self.root/'state/zustand.sqlite3')
        self.assertEqual(config['adapters'], self.reference['adapters'])
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_absolute_and_home_state_paths(self):
        for value, expected in [(str(self.root/'absolute.sqlite3'), self.root/'absolute.sqlite3'),
                                ('~/diplomarbeit/zustand.sqlite3',
                                 Path.home()/'diplomarbeit/zustand.sqlite3')]:
            with self.subTest(value=value):
                document = deepcopy(self.reference)
                document['stateFile'] = value
                self.assertEqual(self.write(document)['stateFile'], expected.resolve())

    def test_missing_or_unreadable_file(self):
        for source in [self.root/'missing.yaml', self.root]:
            with self.subTest(source=source), self.assertRaises(ConfigurationError) as caught:
                load_config(source)
            self.assertIn('nicht gelesen', str(caught.exception))

    def test_invalid_encoding_and_yaml(self):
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

    def test_missing_and_unknown_adapter_fields(self):
        for field in ['command', 'args', 'timeoutSeconds']:
            with self.subTest(field=field), self.assertRaises(ConfigurationError):
                document = deepcopy(self.reference)
                del document['adapters']['kubevirt'][field]
                self.write(document)
        document = deepcopy(self.reference)
        document['adapters']['kubevirt']['secret'] = 'PRIVATE-CONTENT'
        with self.assertRaises(ConfigurationError) as caught:
            self.write(document)
        self.assertNotIn('PRIVATE-CONTENT', str(caught.exception))

    def test_versioned_example(self):
        config = load_config(ROOT/'agent/beispiele/konfiguration.yaml')
        self.assertEqual(config['adapters']['kubevirt']['timeoutSeconds'], 30)


if __name__ == '__main__':
    unittest.main()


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

    def test_platform_defaults_are_independent_of_the_working_directory(self):
        self.assertEqual(default_config_path('kubevirt'),
                         ROOT/'agent/beispiele/konfiguration.yaml')
        self.assertEqual(default_config_path('aws'),
                         Path.home()/'.config/diplomarbeit/aws.yaml')
        with self.assertRaises(ConfigurationError):
            default_config_path(None)

    def test_create_uses_the_selected_platform_default(self):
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

    def test_explicit_config_has_priority(self):
        with patch('agent.cli.default_config_path') as select, \
                patch('agent.lebenszyklus.create') as create:
            result, error = self.invoke([
                '--config', str(self.source), 'create', str(self.model_path),
                '--platform', 'aws', '--run-id', 'explicit-01',
            ])
        self.assertEqual((result, error), (0, ''))
        select.assert_not_called()
        self.assertEqual(create.call_args.args[0]['stateFile'], self.state)

    def test_platform_status_uses_the_selected_default(self):
        for platform in ('kubevirt', 'aws'):
            response = {'status': {'platform': platform}}
            with self.subTest(platform=platform), \
                    patch('agent.cli.default_config_path', return_value=self.source) as select, \
                    patch('agent.mcp_client.platform_status', return_value=response) as status, \
                    patch('agent.cli.platform_result') as output:
                result, error = self.invoke(['platform-status', '--platform', platform])
                self.assertEqual((result, error), (0, ''))
                select.assert_called_once_with(platform)
                status.assert_called_once()
                output.assert_called_once_with(response, False)
        self.assertFalse(self.state.exists())

    def test_missing_default_reports_the_path_without_creating_a_database(self):
        missing = self.root/'not-configured/aws.yaml'
        with patch('agent.cli.default_config_path', return_value=missing):
            result, error = self.invoke([
                'create', str(self.model_path), '--platform', 'aws', '--run-id', 'missing-01',
            ])
        self.assertEqual(result, 1)
        self.assertIn(str(missing), error)
        self.assertIn('--config', error)
        self.assertFalse(missing.parent.exists())
        self.assertFalse(self.state.exists())

    def test_existing_run_operations_accept_a_matching_platform(self):
        store = StateStore(self.state)
        model = load_model(self.model_path)
        for platform in ('kubevirt', 'aws'):
            run_id = f'{platform}-01'
            store.start_create(run_id, f'create-{run_id}', platform, model)
            for operation in ('status', 'reset', 'delete'):
                with self.subTest(platform=platform, operation=operation), \
                        patch('agent.cli.default_config_path', return_value=self.source) as select, \
                        patch(f'agent.lebenszyklus.{operation}') as command:
                    result, error = self.invoke([
                        operation, '--platform', platform, '--run-id', run_id,
                    ])
                    self.assertEqual((result, error), (0, ''))
                    select.assert_called_once_with(platform)
                    command.assert_called_once()
                    self.assertEqual(command.call_args.args[1], run_id)

    def test_definition_above_the_aws_limit_is_rejected_before_anything_is_stored(self):
        with patch('agent.cli.default_config_path', return_value=self.source), \
                patch('agent.lebenszyklus.create') as create:
            result, error = self.invoke(['create', str(ROOT/'modell/beispiele/m426.yaml'),
                                         '--platform', 'aws', '--name', 'cloud-m426'])
            self.assertEqual(result, 1)
            self.assertIn('aws_model_unsupported', error)
            self.assertIn('2048 MiB', error)
            self.assertIn('nichts gespeichert', error)
            create.assert_not_called()
            self.assertFalse(self.state.exists())
            # Auf KubeVirt bleibt dieselbe Definition zulässig.
            result, error = self.invoke(['create', str(ROOT/'modell/beispiele/m426.yaml'),
                                         '--platform', 'kubevirt', '--name', 'lokal-m426'])
            self.assertEqual((result, error), (0, ''))
            create.assert_called_once()

    def test_without_platform_the_stored_platform_selects_the_default(self):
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

    def test_missing_default_of_the_stored_platform_is_reported(self):
        StateStore(self.state).start_create('cloud-01', 'create-cloud-01', 'aws',
                                            load_model(self.model_path))
        missing = self.root/'missing-aws.yaml'
        with patch('agent.cli.default_config_path',
                   side_effect=lambda platform: self.source if platform == 'kubevirt' else missing), \
                patch('agent.lebenszyklus.status') as command:
            result, error = self.invoke(['status', '--run-id', 'cloud-01'])
        self.assertEqual(result, 1)
        self.assertIn('Konfigurationsfehler:', error)
        self.assertIn(str(missing), error)
        command.assert_not_called()

    def test_wrong_platform_stops_before_the_lifecycle_operation(self):
        store = StateStore(self.state)
        store.start_create('cloud-01', 'create-cloud-01', 'aws', load_model(self.model_path))
        for operation in ('status', 'reset', 'delete'):
            with self.subTest(operation=operation), \
                    patch(f'agent.lebenszyklus.{operation}') as command:
                result, error = self.invoke([
                    '--config', str(self.source), operation, '--platform', 'kubevirt',
                    '--run-id', 'cloud-01',
                ])
                self.assertEqual(result, 1)
                self.assertIn('Plattform passt nicht', error)
                command.assert_not_called()
        self.assertEqual(store.get('cloud-01')['phase'], 'creating')

    def test_reading_an_unknown_run_does_not_create_a_database(self):
        with patch('agent.cli.default_config_path', return_value=self.source):
            result, error = self.invoke(['status', '--platform', 'aws', '--run-id', 'missing-01'])
        self.assertEqual(result, 1)
        self.assertIn('keine Umgebung gespeichert', error)
        self.assertFalse(self.state.exists())


if __name__ == '__main__':
    unittest.main()
