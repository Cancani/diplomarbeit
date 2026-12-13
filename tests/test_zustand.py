from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapter.kubevirt_manifest import NAMESPACE, infrastructure, manifests, resource_name
from adapter.vertrag import AdapterError
from agent.lebenszyklus import reset
from agent.zustand import StateError, StateStore
from modell.validierung import load_model
from test_adapter import DeletingCluster, http_endpoint

class StateStoreTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'state'/'zustand.sqlite3'
        self.store = StateStore(self.path)
        self.model = load_model(ROOT/'modell/beispiele/referenz.yaml')

    def create(self, run='lokal-01', operation='create-01'):
        self.store.start_create(run, operation, 'kubevirt', self.model)

    def ready(self):
        self.create()
        self.store.record_resource('lokal-01', 'create-01', 'VirtualMachine', 'vm-uid', 'default')
        self.store.advance('lokal-01', 'create-01', 'ready')

    def test_snapshot_is_immutable(self):
        self.create()
        record = StateStore(self.path).get('lokal-01')
        snapshot = json.dumps(self.model, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        self.assertEqual(record['model_snapshot'], self.model)
        self.assertEqual(record['model_hash'], hashlib.sha256(snapshot.encode('utf-8')).hexdigest())
        self.assertEqual(record['platform'], 'kubevirt')
        self.assertEqual(record['phase'], 'creating')
        self.assertEqual(record['operation']['operation_id'], 'create-01')
        changed = deepcopy(self.model)
        changed['vm']['resources']['minMemoryMiB'] += 1024
        for model, platform in [(changed, 'kubevirt'), (self.model, 'aws')]:
            with self.subTest(platform=platform), self.assertRaises(StateError):
                self.store.start_create('lokal-01', 'replacement', platform, model)
        record['model_snapshot']['vm']['resources']['minMemoryMiB'] = 0
        self.assertEqual(self.store.get('lokal-01')['model_snapshot'], self.model)

    def test_concurrent_start_one_winner(self):
        barrier = Barrier(2)

        def start(operation):
            barrier.wait(timeout=5)
            try:
                self.create(operation=operation)
                return 'started'
            except StateError:
                return 'blocked'

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(start, ['writer-1', 'writer-2']))
        self.assertCountEqual(results, ['started', 'blocked'])
        active = self.store.get('lokal-01')['operation']['operation_id']
        with self.assertRaises(StateError):
            self.create(operation=active)  # Gleiche Kennung ist keine zweite Schreibberechtigung.
        self.create('lokal-02', 'other-run')
        self.assertEqual(self.store.get('lokal-02')['phase'], 'creating')
        with self.assertRaises(StateError):
            self.create('lokal-03', active)
        with self.assertRaises(StateError):
            self.store.get('lokal-03')  # Auch der neue Lauf wurde zurückgerollt.

    def test_reset_requires_confirmed_removal(self):
        self.ready()
        for phase in ['absent', 'deleting']:
            with self.subTest(phase=phase), self.assertRaises(StateError):
                self.store.advance('lokal-01', 'create-01', phase)
        self.store.start_operation('lokal-01', 'reset-01', 'reset')
        with self.assertRaises(StateError):
            self.store.advance('lokal-01', 'reset-01', 'ready')
        with self.assertRaises(StateError):
            self.store.advance('lokal-01', 'reset-01', 'creating')
        self.store.confirm_removed('lokal-01', 'reset-01', 'VirtualMachine', 'vm-uid', 'default')
        self.store.advance('lokal-01', 'reset-01', 'creating')
        with self.assertRaises(StateError):
            self.store.advance('lokal-01', 'reset-01', 'ready')
        self.store.record_resource('lokal-01', 'reset-01', 'VirtualMachine', 'new-uid', 'default')
        self.store.advance('lokal-01', 'reset-01', 'ready')
        record = self.store.get('lokal-01')
        self.assertEqual(record['phase'], 'ready')
        self.assertEqual(record['operation']['status'], 'succeeded')
        self.assertEqual(record['model_snapshot'], self.model)
        self.assertEqual([r['resource_id'] for r in record['resources']], ['new-uid'])
        with self.assertRaises(StateError):
            self.store.confirm_removed('lokal-01', 'reset-01', 'VirtualMachine', 'new-uid', 'default')

    def test_failed_operations_keep_inventory(self):
        self.create()
        for _ in range(2):
            self.store.record_resource('lokal-01', 'create-01', 'PersistentVolume', 'pv-uid')
        self.store.fail('lokal-01', 'create-01', 'timeout')
        record = StateStore(self.path).get('lokal-01')
        self.assertEqual(record['phase'], 'error')
        self.assertEqual(record['operation']['error_code'], 'timeout')
        self.assertEqual(len(record['resources']), 1)
        self.store.start_operation('lokal-01', 'delete-01', 'delete')
        with self.assertRaises(StateError):
            self.store.advance('lokal-01', 'delete-01', 'absent')
        self.store.fail('lokal-01', 'delete-01', 'platform_error')
        self.assertEqual(len(self.store.get('lokal-01')['resources']), 1)
        self.store.start_operation('lokal-01', 'delete-02', 'delete')
        self.store.confirm_removed('lokal-01', 'delete-02', 'PersistentVolume', 'pv-uid')
        self.store.advance('lokal-01', 'delete-02', 'absent')
        self.store.start_operation('lokal-01', 'delete-03', 'delete')
        record = self.store.get('lokal-01')
        self.assertEqual((record['phase'], record['resources']), ('absent', []))
        self.assertEqual(record['operation']['status'], 'succeeded')
        # Eine neue Erstellung desselben Laufs verwendet denselben Snapshot und Hash.
        reordered = dict(reversed(list(self.model.items())))
        self.store.start_create('lokal-01', 'create-02', 'kubevirt', reordered)
        self.assertEqual(self.store.get('lokal-01')['model_hash'], record['model_hash'])

    def test_process_abort_keeps_operation(self):
        script = '''
import os
from agent.zustand import StateStore
from modell.validierung import load_model
store = StateStore(__import__('sys').argv[1])
store.start_create('crash-run', 'crash-operation', 'kubevirt', load_model(__import__('sys').argv[2]))
store.record_resource('crash-run', 'crash-operation', 'VirtualMachine', 'known-uid', 'default')
os._exit(23)
'''
        result = subprocess.run(
            [sys.executable, '-c', script, str(self.path), str(ROOT/'modell/beispiele/referenz.yaml')],
            cwd=self.path.parent, env=dict(os.environ, PYTHONPATH=str(ROOT)),
            capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 23, result.stderr)
        record = StateStore(self.path).get('crash-run')
        self.assertEqual(record['operation']['status'], 'running')
        self.assertEqual(record['resources'][0]['resource_id'], 'known-uid')
        with self.assertRaises(StateError):
            self.store.start_operation('crash-run', 'unsafe-delete', 'delete')
        with self.assertRaises(StateError):
            self.store.start_create('crash-run', 'unsafe-create', 'kubevirt', self.model)

    def test_failed_delete_resumes_once(self):
        self.ready()
        self.store.start_operation('lokal-01', 'delete-01', 'delete')
        started = self.store.get('lokal-01')['operation']['started_at']
        self.store.fail('lokal-01', 'delete-01', 'platform_error')
        barrier = Barrier(2)

        def resume(_):
            barrier.wait(timeout=5)
            try:
                self.store.start_operation('lokal-01', 'delete-01', 'delete')
                return 'started'
            except StateError:
                return 'blocked'

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(resume, range(2))), ['started', 'blocked'])
        record = self.store.get('lokal-01')
        self.assertEqual(record['phase'], 'deleting')
        self.assertEqual(record['operation']['operation_id'], 'delete-01')
        self.assertEqual(record['operation']['started_at'], started)
        self.assertEqual(record['operation']['status'], 'running')
        self.assertIsNone(record['operation']['error_code'])
        self.assertEqual(len(record['resources']), 1)


class ResetCluster(DeletingCluster):
    def __init__(self):
        super().__init__()
        self.serial = 0

    def put(self, resource):
        resource = deepcopy(resource)
        self.serial += 1
        resource['metadata'].setdefault('uid', f'uid-{self.serial}')
        return super().put(resource)


class AgentResetTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'state.sqlite3'
        self.config = {'stateFile': self.path, 'adapters': {'kubevirt': {
            'command': 'unused', 'args': [], 'timeoutSeconds': 30}}}
        self.model = load_model(ROOT/'modell/beispiele/referenz.yaml')
        self.store = StateStore(self.path)
        self.store.start_create('run-01', 'create-01', 'kubevirt', self.model)
        self.cluster = ResetCluster()
        for resource in infrastructure():
            self.cluster._request('create', [], time.monotonic() + 15, resource)
        for resource in manifests('run-01', 'create-01', self.model):
            self.cluster.put(resource)
        self.store.observe_resources('run-01', 'create-01', self.cluster.status('run-01')['resources'])
        self.store.advance('run-01', 'create-01', 'ready')
        self.original = self.store.get('run-01')
        self.calls = []
        self.url = None

    def call(self, adapter, tool, arguments, schema):
        self.calls.append(tool)
        record = StateStore(self.path).get('run-01')
        self.assertEqual(record['model_hash'], self.original['model_hash'])
        self.assertEqual(record['model_snapshot'], self.original['model_snapshot'])
        if tool == 'delete':
            self.assertEqual(record['phase'], 'deleting')
            return self.cluster.delete(**arguments)
        if tool == 'create':
            self.assertEqual(record['phase'], 'creating')
            self.assertEqual(record['operation']['stage'], 'creating')
            old_ids = {r['resource_id'] for r in self.original['resources']}
            self.assertFalse(old_ids & {r['resource_id'] for r in record['resources']})
            self.assertEqual(arguments['model'], self.original['model_snapshot'])
            result = self.cluster.create(**arguments)
            self.assertLessEqual(sum(r['kind'] == 'VirtualMachine' for r in self.cluster.objects.values()), 1)
            return result
        self.assertEqual(tool, 'status')
        actual = self.cluster.status(arguments['run_id'])
        if {r['kind'] for r in actual['resources']} >= {'VirtualMachine', 'Service'}:
            actual.update(vmReady=True, vmState='Running', vmiPhase='Running', httpUrl=self.url)
        return actual

    def vm_uid(self):
        return self.cluster.objects[('virtualmachine', NAMESPACE, resource_name('run-01'))]['metadata']['uid']

    def test_reset_uses_snapshot(self):
        old_uid = self.vm_uid()
        with http_endpoint() as self.url, patch('agent.lebenszyklus.call_tool', side_effect=self.call), \
                patch('agent.lebenszyklus.time.sleep'), redirect_stdout(io.StringIO()):
            reset(self.config, 'run-01', 'reset-01')
            first_uid = self.vm_uid()
            self.assertNotEqual(first_uid, old_uid)
            calls = len(self.calls)
            reset(self.config, 'run-01', 'reset-01')
            self.assertEqual(self.calls[calls:], ['status'])
            self.assertEqual(self.vm_uid(), first_uid)
            reset(self.config, 'run-01', 'reset-02')
            self.assertNotEqual(self.vm_uid(), first_uid)
        record = self.store.get('run-01')
        self.assertEqual(record['phase'], 'ready')
        self.assertEqual(record['operation']['operation_id'], 'reset-02')
        self.assertEqual(record['operation']['status'], 'succeeded')

    def test_failed_cleanup_resumes(self):
        def failed_cleanup(adapter, tool, arguments, schema):
            if tool == 'delete':
                raise AdapterError('timeout')
            return self.call(adapter, tool, arguments, schema)

        with patch('agent.lebenszyklus.call_tool', side_effect=failed_cleanup), \
                redirect_stdout(io.StringIO()), self.assertRaises(AdapterError):
            reset(self.config, 'run-01', 'reset-01')
        record = self.store.get('run-01')
        self.assertEqual((record['phase'], record['operation']['stage']), ('error', 'deleting'))
        self.assertEqual(record['resources'], self.original['resources'])
        self.assertNotIn('create', self.calls)
        with self.assertRaises(StateError), redirect_stdout(io.StringIO()):
            reset(self.config, 'run-01', 'other-reset')
        with http_endpoint() as self.url, patch('agent.lebenszyklus.call_tool', side_effect=self.call), \
                patch('agent.lebenszyklus.time.sleep'), redirect_stdout(io.StringIO()):
            reset(self.config, 'run-01', 'reset-01')
        self.assertEqual(self.store.get('run-01')['phase'], 'ready')

    def test_abandoned_reset_resumes(self):
        class ProcessGone(BaseException):
            pass

        for stage in ('deleting', 'creating'):
            operation_id = 'reset-' + stage

            def abandoned(adapter, tool, arguments, schema):
                if stage == 'deleting' and tool == 'delete':
                    raise ProcessGone()
                result = self.call(adapter, tool, arguments, schema)
                if stage == 'creating' and tool == 'create':
                    raise ProcessGone()  # Plattformänderung ohne gespeicherte Antwort.
                return result

            with self.subTest(stage=stage), patch('agent.lebenszyklus.call_tool', side_effect=abandoned), \
                    patch('agent.lebenszyklus.time.sleep'), redirect_stdout(io.StringIO()):
                with self.assertRaises(ProcessGone):
                    reset(self.config, 'run-01', operation_id)
            record = self.store.get('run-01')
            self.assertEqual(record['operation']['status'], 'running')
            self.assertEqual(record['operation']['stage'], stage)
            self.assertEqual(record['operation']['guarded'], 1)
            self.calls.clear()

            def reconcile_first(adapter, tool, arguments, schema):
                if not self.calls:
                    self.assertEqual(tool, 'status')
                    self.assertEqual(self.store.get('run-01')['operation']['status'], 'running')
                return self.call(adapter, tool, arguments, schema)

            with http_endpoint() as self.url, patch('agent.lebenszyklus.call_tool', side_effect=reconcile_first), \
                    patch('agent.lebenszyklus.time.sleep'), redirect_stdout(io.StringIO()):
                reset(self.config, 'run-01', operation_id)
            self.assertEqual(self.store.get('run-01')['phase'], 'ready')
            if stage == 'creating':
                self.assertNotIn('delete', self.calls)


if __name__ == '__main__':
    unittest.main()
