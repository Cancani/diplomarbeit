import asyncio
from base64 import b64decode
import boto3
from botocore.stub import ANY, Stubber
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from mcp import Client, StdioServerParameters
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapter.aws import _create_step, _delete_step, run_status
from adapter.kubevirt_lifecycle import KubeVirtLifecycle
from adapter.kubevirt_manifest import NAMESPACE, infrastructure, manifests, resource_name
from adapter.vertrag import AdapterError, CREATE_SCHEMA, DELETE_SCHEMA, RUN_STATUS_SCHEMA
from agent.cli import build_parser, run as run_command
from agent.lebenszyklus import create, delete, service_ready
from agent.mcp_client import call_tool, platform_status
from agent.zustand import StateStore
from gemeinsam.prozessschutz import adapter_guard, run_guard, ProcessGuardError
from modell.snapshot import encode_snapshot
from modell.validierung import load_model

class MemoryCluster(KubeVirtLifecycle):
    """Nur ein API-Testbestand, keine Simulation einer laufenden VM."""
    def __init__(self):
        super().__init__(['unused'], 15)
        self.objects = {}
        self.writes = []

    def put(self, resource):
        item = deepcopy(resource)
        metadata = item['metadata']
        metadata.setdefault('uid', 'uid-' + str(len(self.objects)))
        self.objects[(item['kind'].lower(), metadata.get('namespace'), metadata['name'])] = item
        return item

    def _object(self, kind, name, deadline, namespace=None):
        return self.objects.get((kind.lower(), namespace, name))

    def _get(self, arguments, deadline):
        types = {'virtualmachines': 'VirtualMachine', 'virtualmachineinstances': 'VirtualMachineInstance',
                 'datavolumes': 'DataVolume', 'persistentvolumeclaims': 'PersistentVolumeClaim',
                 'services': 'Service', 'pods': 'Pod', 'endpointslices': 'EndpointSlice'}
        requested = {types[name] for name in arguments[0].split(',')}
        return [v for v in self.objects.values()
                if v['kind'] in requested and v['metadata'].get('namespace') == NAMESPACE]

    def _request(self, verb, arguments, deadline, document=None, allow_empty=False):
        if verb != 'create':
            raise AssertionError(verb)
        self.writes.append(deepcopy(document))
        item = self.put(document)
        if item['kind'] == 'ResourceQuota':
            item['status'] = {'hard': item['spec']['hard'],
                              'used': {k: '0' for k in item['spec']['hard']}}
        return item


@contextmanager
def http_endpoint(code=200, body=b'lernumgebung bereit\n', delay=None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(code)
            if code == 302:
                self.send_header('Location', '/redirected')
            self.end_headers()
            try:
                if delay is None:
                    self.wfile.write(body)
                else:
                    for value in body:
                        self.wfile.write(bytes([value]))
                        self.wfile.flush()
                        time.sleep(delay)
            except OSError:
                pass  # Ein abgelehnter oder abgebrochener Check darf die Verbindung schliessen.

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=lambda: server.serve_forever(poll_interval=0.05), daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class KubeVirtLifecycleTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'zustand.sqlite3'
        self.model = load_model(ROOT/'modell/beispiele/referenz.yaml')
        self.config = {'stateFile': self.path, 'adapters': {'kubevirt': {
            'command': 'unused', 'args': [], 'timeoutSeconds': 30}}}

    def test_manifest_from_model(self):
        self.model['vm']['resources'] = {'minVcpus': 4, 'minMemoryMiB': 4096, 'minDiskGiB': 20}
        vm, service = manifests('run-01', 'operation-01', self.model)
        spec = vm['spec']
        domain = spec['template']['spec']['domain']
        self.assertEqual(domain['cpu']['cores'], 4)
        self.assertEqual(domain['memory']['guest'], '4096Mi')
        self.assertEqual(spec['dataVolumeTemplates'][0]['spec']['storage']['resources']['requests']['storage'], '20Gi')
        cloud = yaml.safe_load(spec['template']['spec']['volumes'][1]['cloudInitNoCloud']['userData'])
        self.assertFalse(cloud['ssh_pwauth'])
        self.assertEqual(cloud['users'][0]['ssh_authorized_keys'], self.model['vm']['ssh']['publicKeys'])
        self.assertIn('User=nobody', cloud['write_files'][1]['content'])
        self.assertEqual(service['spec']['selector'], spec['template']['metadata']['labels'])
        self.assertTrue(all('nodePort' not in port for port in service['spec']['ports']))
        self.assertEqual(infrastructure()[1]['spec']['hard'], {
            'count/virtualmachines.kubevirt.io': '30', 'count/virtualmachineinstances.kubevirt.io': '30'})
        with self.assertRaises(AdapterError):
            manifests('../foreign', 'operation-01', self.model)

    def test_create_steps_idempotent(self):
        cluster = MemoryCluster()
        results = []
        for _ in range(4):
            before = len(cluster.writes)
            results.append(cluster.create('run-01', 'operation-01', self.model))
            self.assertEqual(len(cluster.writes) - before, 1)
        self.assertEqual([r['complete'] for r in results], [False, False, False, True])
        self.assertEqual([r['kind'] for r in results[2]['resources']], ['VirtualMachine'])
        self.assertEqual([r['kind'] for r in results[3]['resources']], ['VirtualMachine', 'Service'])
        self.assertTrue(cluster.create('run-01', 'operation-01', self.model)['complete'])
        self.assertEqual(len(cluster.writes), 4)

    def test_capacity_and_conflicts(self):
        cluster = MemoryCluster()
        for _ in range(2):
            cluster.create('run-01', 'operation-01', self.model)
        for index in range(30):
            cluster.put({'kind': 'VirtualMachine', 'metadata': {
                'name': f'existing-{index}', 'namespace': NAMESPACE}})
        with self.assertRaises(AdapterError) as caught:
            cluster.create('run-01', 'operation-01', self.model)
        self.assertEqual(caught.exception.code, 'capacity_limit')
        self.assertEqual(len(cluster.writes), 2)
        foreign = MemoryCluster()
        foreign.put({'kind': 'Namespace', 'metadata': {'name': NAMESPACE}})
        with self.assertRaises(AdapterError) as caught:
            foreign.create('run-01', 'operation-01', self.model)
        self.assertEqual(caught.exception.code, 'resource_conflict')
        self.assertEqual(foreign.writes, [])

    def test_inventory_follows_owners(self):
        cluster = MemoryCluster()
        cluster.put(infrastructure()[0])
        vm, service = manifests('run-01', 'operation-01', self.model)
        vm['metadata']['uid'] = 'vm-id'
        vm['status'] = {'ready': True, 'printableStatus': 'Running'}
        cluster.put(vm)
        service['metadata']['uid'] = 'service-id'
        service['spec']['ports'][0]['nodePort'] = 30022
        service['spec']['ports'][1]['nodePort'] = 30080
        cluster.put(service)
        cluster.put({'kind': 'EndpointSlice', 'metadata': {
            'name': 'service-endpoints', 'namespace': NAMESPACE, 'uid': 'endpoints-id',
            'ownerReferences': [{'uid': 'service-id'}]}})
        for kind, uid, parent in [('VirtualMachineInstance', 'vmi-id', 'vm-id'),
                                  ('DataVolume', 'dv-id', 'vm-id'),
                                  ('PersistentVolumeClaim', 'pvc-id', 'dv-id'),
                                  ('Pod', 'pod-id', 'vmi-id')]:
            item = {'kind': kind, 'metadata': {'name': resource_name('run-01'), 'namespace': NAMESPACE,
                    'uid': uid, 'ownerReferences': [{'uid': parent}]}}
            if kind == 'VirtualMachineInstance':
                item['status'] = {'phase': 'Running', 'nodeName': 'node-01'}
            if kind == 'PersistentVolumeClaim':
                item['spec'] = {'volumeName': 'run-pv'}
            cluster.put(item)
        cluster.put({'kind': 'PersistentVolume', 'metadata': {'name': 'run-pv', 'uid': 'pv-id'},
                     'spec': {'claimRef': {'uid': 'pvc-id', 'namespace': NAMESPACE, 'name': resource_name('run-01')}}})
        cluster.put({'kind': 'PersistentVolumeClaim', 'metadata': {
            'name': 'data-claim', 'namespace': NAMESPACE, 'uid': 'base-pvc'}})
        cluster.put({'kind': 'Node', 'metadata': {'name': 'node-01'},
                     'status': {'addresses': [{'type': 'InternalIP', 'address': '10.0.21.197'}]}})
        actual = cluster.status('run-01')
        self.assertEqual({r['resource_id'] for r in actual['resources']},
                         {'vm-id', 'service-id', 'endpoints-id', 'vmi-id', 'dv-id', 'pvc-id', 'pod-id', 'pv-id'})
        self.assertEqual(actual['httpUrl'], 'http://10.0.21.197:30080/')
        self.assertEqual(actual['sshPort'], 30022)
        self.assertTrue(actual['vmReady'])

    def test_agent_persists_each_step(self):
        vm = {'kind': 'VirtualMachine', 'name': 'vm', 'scope': NAMESPACE, 'resource_id': 'vm-id'}
        service = {'kind': 'Service', 'name': 'vm', 'scope': NAMESPACE, 'resource_id': 'service-id'}
        calls = []
        with http_endpoint() as url:
            def call(adapter, tool, arguments, schema):
                record = StateStore(self.path).get('run-01')
                self.assertEqual(record['model_snapshot'], self.model)
                calls.append(tool)
                if tool == 'create':
                    if calls.count('create') == 1:
                        self.assertEqual(record['resources'], [])
                        return {'complete': False, 'resources': [vm]}
                    self.assertEqual(record['resources'][0]['resource_id'], 'vm-id')
                    return {'complete': True, 'resources': [vm, service]}
                return {'resources': [vm, service], 'vmState': 'Running', 'vmiPhase': 'Running',
                        'vmReady': True, 'modelHash': record['model_hash'], 'httpUrl': url,
                        'sshHost': '127.0.0.1', 'sshPort': 30022}

            with patch('agent.lebenszyklus.call_tool', side_effect=call), redirect_stdout(io.StringIO()):
                self.assertTrue(create(self.config, 'run-01', 'operation-01', 'kubevirt', self.model)[1])
                self.assertTrue(create(self.config, 'run-01', 'new-operation', 'kubevirt', self.model)[1])
        record = StateStore(self.path).get('run-01')
        self.assertEqual(record['phase'], 'ready')
        self.assertEqual(record['operation']['operation_id'], 'operation-01')
        self.assertEqual(calls, ['create', 'create', 'status', 'status'])

    def test_timeout_reconciles_resources(self):
        vm = {'kind': 'VirtualMachine', 'name': 'vm', 'scope': NAMESPACE, 'resource_id': 'vm-id'}

        def call(adapter, tool, arguments, schema):
            if tool == 'create':
                raise AdapterError('timeout')
            return {'resources': [vm], 'vmState': 'Starting', 'vmiPhase': 'Pending',
                    'vmReady': False, 'modelHash': StateStore(self.path).get('run-01')['model_hash'],
                    'httpUrl': None, 'sshHost': None, 'sshPort': None}

        with patch('agent.lebenszyklus.call_tool', side_effect=call), redirect_stdout(io.StringIO()):
            with self.assertRaises(AdapterError):
                create(self.config, 'run-01', 'operation-01', 'kubevirt', self.model)
        record = StateStore(self.path).get('run-01')
        self.assertEqual(record['phase'], 'error')
        self.assertEqual(record['operation']['error_code'], 'timeout')
        self.assertEqual(record['resources'], [vm])

    def test_http_readiness(self):
        for code, body, expected in [(200, b'lernumgebung bereit\n', True), (200, b'wrong', False),
                                     (302, b'', False), (200, b'x' * 4097, False)]:
            with self.subTest(code=code, body_length=len(body)), http_endpoint(code, body) as url:
                self.assertEqual(service_ready(url, self.model), expected)
        with http_endpoint(delay=0.05) as url:
            started = time.monotonic()
            self.assertFalse(service_ready(url, self.model, timeout=0.15))
            self.assertLess(time.monotonic() - started, 1)


class DeletingCluster(MemoryCluster):
    def __init__(self):
        super().__init__()
        self.deletes = []

    def _request(self, verb, arguments, deadline, document=None, allow_empty=False, output_json=True):
        if verb != 'delete':
            return super()._request(verb, arguments, deadline, document, allow_empty)
        uid = document['preconditions']['uid']
        matches = [(key, value) for key, value in self.objects.items() if value['metadata']['uid'] == uid]
        if len(matches) != 1:
            raise AssertionError('Die UID-Bedingung muss genau ein bestehendes Objekt treffen.')
        key, item = matches[0]
        if not arguments[1].endswith('/' + item['metadata']['name']):
            raise AssertionError('API-Pfad und UID müssen dasselbe Objekt bezeichnen.')
        self.deletes.append(item['kind'])
        self.objects.pop(key)
        return {'kind': 'Status', 'status': 'Success'}


class KubeVirtDeleteTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root/'state.sqlite3'
        self.data = self.root/'volume'
        self.data.mkdir()
        self.model = load_model(ROOT/'modell/beispiele/referenz.yaml')
        self.config = {'stateFile': self.path, 'adapters': {'kubevirt': {
            'command': 'unused', 'args': [], 'timeoutSeconds': 30}}}

    def cluster(self):
        cluster = DeletingCluster()
        for control in infrastructure():
            cluster.put(control)
        vm, service = manifests('run-01', 'create-operation', self.model)
        vm['metadata']['uid'] = 'vm-id'
        service['metadata']['uid'] = 'service-id'
        cluster.put(vm)
        cluster.put(service)
        name = resource_name('run-01')
        cluster.put({'kind': 'DataVolume', 'metadata': {
            'name': name + '-disk', 'namespace': NAMESPACE, 'uid': 'dv-id',
            'ownerReferences': [{'uid': 'vm-id'}]}})
        cluster.put({'kind': 'PersistentVolumeClaim', 'metadata': {
            'name': name + '-disk', 'namespace': NAMESPACE, 'uid': 'pvc-id',
            'ownerReferences': [{'uid': 'dv-id'}]},
            'spec': {'volumeName': 'pvc-pvc-id', 'storageClassName': 'microk8s-hostpath'},
            'status': {'phase': 'Bound'}})
        cluster.put({'kind': 'EndpointSlice', 'metadata': {
            'name': name + '-endpoint', 'namespace': NAMESPACE, 'uid': 'endpoint-id',
            'ownerReferences': [{'uid': 'service-id'}]}})
        cluster.put({'kind': 'PersistentVolume', 'metadata': {'name': 'pvc-pvc-id', 'uid': 'pv-id'},
            'spec': {'claimRef': {'name': name + '-disk', 'uid': 'pvc-id', 'namespace': NAMESPACE},
                     'storageClassName': 'microk8s-hostpath', 'persistentVolumeReclaimPolicy': 'Delete',
                     'hostPath': {'path': str(self.data)}, 'nodeAffinity': {'required': {'nodeSelectorTerms': [
                         {'matchExpressions': [{'key': 'kubernetes.io/hostname', 'operator': 'In',
                                                 'values': [socket.gethostname()]}]}]}}}})
        return cluster

    def test_delete_waits_for_storage(self):
        cluster = self.cluster()
        known = {r['resource_id']: r for r in cluster.status('run-01')['resources']}
        for _ in range(10):
            step = cluster.delete('run-01', 'delete-operation', list(known.values()))
            for resource in step['resources']:
                known[resource['resource_id']] = resource
            for resource in step['removed']:
                known.pop(resource['resource_id'])
            if set(known) == {'pv-id'}:
                break
        self.assertEqual(set(known), {'pv-id'})
        self.assertNotIn('PersistentVolume', cluster.deletes)
        self.assertLess(cluster.deletes.index('VirtualMachine'), cluster.deletes.index('PersistentVolumeClaim'))
        self.assertFalse(cluster.delete('run-01', 'delete-operation', list(known.values()))['complete'])
        # Der Test übernimmt hier die Wirkung des Storage-Provisioners, nicht der Adapter.
        cluster.objects.pop(('persistentvolume', None, 'pvc-pvc-id'))
        self.assertFalse(cluster.delete('run-01', 'delete-operation', list(known.values()))['complete'])
        self.data.rmdir()
        step = cluster.delete('run-01', 'delete-operation', list(known.values()))
        self.assertTrue(step['complete'])
        self.assertEqual([r['resource_id'] for r in step['removed']], ['pv-id'])
        self.assertEqual({v['kind'] for v in cluster.objects.values()}, {'Namespace', 'ResourceQuota'})

    def test_conflicts_block_deletion(self):
        cluster = self.cluster()
        resources = cluster.status('run-01')['resources']
        foreign = deepcopy(resources)
        foreign[0]['scope'] = 'default'
        with self.assertRaises(AdapterError):
            cluster.delete('run-01', 'delete-operation', foreign)
        old_status = cluster.status('run-01')
        cluster.objects[('virtualmachine', NAMESPACE, resource_name('run-01'))]['metadata']['uid'] = 'replacement'
        with patch.object(cluster, 'status', return_value=old_status), self.assertRaises(AdapterError) as caught:
            cluster.delete('run-01', 'delete-operation', resources)
        self.assertEqual(caught.exception.code, 'resource_conflict')
        self.assertEqual(cluster.deletes, [])
        cluster = self.cluster()
        cluster.objects[('persistentvolume', None, 'pvc-pvc-id')]['spec']['persistentVolumeReclaimPolicy'] = 'Retain'
        with self.assertRaises(AdapterError) as caught:
            cluster.delete('run-01', 'delete-operation', cluster.status('run-01')['resources'])
        self.assertEqual(caught.exception.code, 'storage_unverified')
        self.assertEqual(cluster.deletes, [])

    def prepared_store(self):
        store = StateStore(self.path)
        store.start_create('run-01', 'create-operation', 'kubevirt', self.model)
        resources = self.cluster().status('run-01')['resources']
        store.observe_resources('run-01', 'create-operation', resources)
        store.advance('run-01', 'create-operation', 'ready')
        return store

    def test_repeated_delete_only_checks_absence(self):
        store = self.prepared_store()
        store.start_operation('run-01', 'delete-operation', 'delete')
        store.fail('run-01', 'delete-operation', 'platform_error')
        state = {'deleted': False, 'delete_calls': 0}

        def call(adapter, tool, arguments, schema):
            record = store.get('run-01')
            if tool == 'status':
                return {'resources': [] if state['deleted'] else record['resources'],
                        'vmState': 'Absent', 'vmiPhase': 'Absent', 'vmReady': False, 'modelHash': None,
                        'httpUrl': None, 'sshHost': None, 'sshPort': None}
            self.assertEqual(tool, 'delete')
            self.assertEqual(next(r for r in record['resources'] if r['kind'] == 'PersistentVolume')['details']['claimUid'], 'pvc-id')
            state['deleted'] = True
            state['delete_calls'] += 1
            return {'complete': True, 'resources': [], 'removed': arguments['resources']}

        with patch('agent.lebenszyklus.call_tool', side_effect=call), redirect_stdout(io.StringIO()):
            delete(self.config, 'run-01', 'delete-operation')
            delete(self.config, 'run-01', 'delete-operation')
            delete(self.config, 'run-01', 'new-delete-operation')
        self.assertEqual(state['delete_calls'], 1)
        self.assertEqual(store.get('run-01')['phase'], 'absent')
        self.assertEqual(store.get('run-01')['resources'], [])


class AwsCreateTests(unittest.TestCase):

    def test_reset_resumes_from_saved_phases(self):
        definition = Path(__file__).resolve().parents[1] / 'modell/beispiele/referenz.yaml'
        model = load_model(definition)
        _, digest = encode_snapshot(model)
        resource = {'kind': 'EC2Instance', 'name': 'i-0123', 'resource_id': 'i-0123', 'scope': 'us-east-1'}
        replacement = {**resource, 'name': 'i-0124', 'resource_id': 'i-0124'}
        inventory = []
        calls = []
        failures = {'check_reset': 'aws_image_unavailable', 'delete': 'timeout', 'create': 'timeout'}

        def call(adapter, tool, arguments, schema):
            calls.append(tool)
            if tool == 'check_reset':
                if error := failures.pop(tool, None):
                    raise AdapterError(error)
                return {}
            self.assertEqual(arguments['run_id'], 'aws-test-01')
            if tool == 'create':
                self.assertEqual(arguments['model'], model)
                if arguments['operation_id'] == 'create-01':
                    inventory.append(resource)
                else:
                    self.assertEqual(arguments['operation_id'], 'reset-01')
                    self.assertNotIn(resource, inventory)
                    if not inventory:
                        inventory.append(replacement)
                    if error := failures.pop(tool, None):
                        raise AdapterError(error)
                return {'complete': True, 'resources': inventory.copy()}
            if tool == 'delete':
                self.assertEqual(arguments['model_hash'], digest)
                self.assertEqual(arguments['resources'], inventory)
                if error := failures.pop(tool, None):
                    raise AdapterError(error)
                removed = inventory.copy()
                inventory.clear()
                return {'complete': True, 'resources': [], 'removed': removed}
            phase = 'Running' if inventory else 'Absent'
            return {'resources': inventory.copy(), 'vmState': phase, 'vmiPhase': phase,
                    'vmReady': bool(inventory), 'modelHash': digest if inventory else None,
                    'httpUrl': 'http://192.0.2.10:8080/' if inventory else None,
                    'sshHost': None, 'sshPort': None}

        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / 'state.sqlite3'
            config = Path(folder) / 'agent.yaml'
            config.write_text(yaml.safe_dump({'stateFile': state.name, 'adapters': {
                'aws': {'command': 'unused', 'args': [], 'timeoutSeconds': 30},
            }}), encoding='utf-8')
            parser = build_parser()

            def invoke(command, *arguments):
                return run_command(parser.parse_args([
                    '--config', str(config), command, '--run-id', 'aws-test-01', *arguments,
                ]))

            with patch('agent.lebenszyklus.call_tool', side_effect=call), \
                    patch('agent.lebenszyklus.service_ready', return_value=True), \
                    patch('sys.stderr', new=io.StringIO()), redirect_stdout(io.StringIO()):
                self.assertEqual(invoke('create', str(definition), '--platform', 'aws',
                                        '--operation-id', 'create-01'), 0)
                self.assertEqual(invoke('status'), 0)
                store = StateStore(state)
                calls.clear()
                self.assertEqual(invoke('reset', '--operation-id', 'reset-01'), 1)
                self.assertEqual(calls, ['check_reset'])
                self.assertEqual(store.get('aws-test-01')['phase'], 'ready')

                self.assertEqual(invoke('reset', '--operation-id', 'reset-01'), 1)
                record = store.get('aws-test-01')
                self.assertEqual((record['phase'], record['operation']['stage']), ('error', 'deleting'))
                self.assertEqual(record['resources'], [resource])

                self.assertEqual(invoke('reset', '--operation-id', 'reset-01'), 1)
                record = store.get('aws-test-01')
                self.assertEqual((record['phase'], record['operation']['stage']), ('error', 'creating'))
                self.assertEqual(record['resources'], [replacement])

                calls.clear()
                self.assertEqual(invoke('reset', '--operation-id', 'reset-01'), 0)
                self.assertEqual(calls, ['check_reset', 'create', 'status'])
                record = store.get('aws-test-01')
                self.assertEqual((record['phase'], record['model_hash']), ('ready', digest))
                self.assertEqual(record['resources'], [replacement])

                calls.clear()
                self.assertEqual(invoke('reset', '--operation-id', 'reset-01'), 0)
                self.assertEqual(calls, ['status'])
                self.assertEqual(invoke('delete', '--operation-id', 'delete-01'), 0)
                self.assertEqual(store.get('aws-test-01')['phase'], 'absent')

    def test_model_above_instance_type_rejected(self):
        model = load_model(Path(__file__).resolve().parents[1] / 'modell/beispiele/m426.yaml')
        client = boto3.client('ec2', region_name='us-east-1', aws_access_key_id='test',
                              aws_secret_access_key='test')
        with Stubber(client) as stub, self.assertRaises(AdapterError) as caught:
            _create_step(client, 'us-east-1', ('vpc-0123', 'subnet-0123', '8.8.8.8/32'),
                         'aws-test-01', 'create-test-01', model)
        self.assertEqual(caught.exception.code, 'aws_model_unsupported')
        self.assertIn('2048 MiB', str(caught.exception))
        stub.assert_no_pending_responses()

    def test_launch_saves_ids(self):
        region = 'us-east-1'
        run, operation = 'aws-test-01', 'create-test-01'
        vpc, subnet, cidr = 'vpc-0123', 'subnet-0123', '8.8.8.8/32'
        network = (vpc, subnet, cidr)
        model = load_model(Path(__file__).resolve().parents[1] / 'modell/beispiele/referenz.yaml')
        _, digest = encode_snapshot(model)
        name = 'da-' + hashlib.sha256(run.encode()).hexdigest()[:24]
        image = 'ami-0fa5967347d08d2df'
        tags = [{'Key': key, 'Value': value} for key, value in {
            'ManagedBy': 'diplomarbeit-agent', 'RunId': run, 'ModelHash': digest,
            'OperationId': operation,
            'LaunchConfig': hashlib.sha256(f'{vpc}/{subnet}/{cidr}/{image}'.encode()).hexdigest(),
        }.items()]
        tags.append({'Key': 'Name', 'Value': run})
        filters = {'Filters': [{'Name': 'tag:ManagedBy', 'Values': ['diplomarbeit-agent']},
                               {'Name': 'tag:RunId', 'Values': [run]}]}
        group = {'GroupId': 'sg-0123', 'GroupName': name, 'VpcId': vpc, 'Tags': tags, 'IpPermissions': []}
        permissions = [{'IpProtocol': 'tcp', 'FromPort': port, 'ToPort': port,
                        'IpRanges': [{'CidrIp': cidr}]} for port in (22, 8080)]
        instance = {'InstanceId': 'i-0123', 'SubnetId': subnet, 'VpcId': vpc, 'ImageId': image,
                    'InstanceType': 't3.small', 'State': {'Name': 'pending'}, 'Tags': tags,
                    'SecurityGroups': [{'GroupId': 'sg-0123'}],
                    'BlockDeviceMappings': [{'DeviceName': '/dev/sda1', 'Ebs': {'VolumeId': 'vol-0123'}}],
                    'NetworkInterfaces': [{'NetworkInterfaceId': 'eni-0123'}]}
        client = boto3.client('ec2', region_name=region,
                              aws_access_key_id='test', aws_secret_access_key='test')

        def describe(stub, groups=(), instances=(), disks=(), interfaces=()):
            reservations = [{'Instances': list(instances)}] if instances else []
            stub.add_response('describe_instances', {'Reservations': reservations}, filters)
            stub.add_response('describe_volumes', {'Volumes': list(disks)}, filters)
            stub.add_response('describe_network_interfaces', {'NetworkInterfaces': list(interfaces)}, filters)
            stub.add_response('describe_security_groups', {'SecurityGroups': list(groups)}, filters)

        # Das SDK kodiert die Cloud-init-Daten für die AWS-Anfrage.
        user_data = []
        client.meta.events.register('before-parameter-build.ec2.RunInstances',
                                    lambda params, **_: user_data.append(params['UserData']),
                                    unique_id='capture-cloud-init')
        with Stubber(client) as stub:
            describe(stub)
            stub.add_response('describe_subnets', {'Subnets': [{'SubnetId': subnet, 'VpcId': vpc,
                                                                'State': 'available'}]},
                              {'SubnetIds': [subnet]})
            stub.add_response('create_security_group', {'GroupId': 'sg-0123'}, {
                'GroupName': name, 'Description': 'Diplomarbeit HTTP and SSH test', 'VpcId': vpc,
                'TagSpecifications': [{'ResourceType': 'security-group', 'Tags': tags}],
            })
            result = _create_step(client, region, network, run, operation, model)
            self.assertEqual([item['resource_id'] for item in result['resources']], ['sg-0123'])
            self.assertFalse(result['complete'])

            describe(stub, groups=[group])
            stub.add_response('authorize_security_group_ingress', {},
                              {'GroupId': 'sg-0123', 'IpPermissions': permissions})
            self.assertFalse(_create_step(client, region, network, run, operation, model)['complete'])

            # AWS liefert die Regeln ohne feste Reihenfolge und mit leeren Zusatzlisten.
            group = {**group, 'IpPermissions': [{**rule, 'Ipv6Ranges': [], 'PrefixListIds': []}
                                                for rule in reversed(permissions)]}
            describe(stub, groups=[group])
            stub.add_response('run_instances', {'Instances': [instance]}, {
                'ImageId': image, 'InstanceType': 't3.small', 'MinCount': 1, 'MaxCount': 1,
                'ClientToken': hashlib.sha256(f'{run}/{operation}'.encode()).hexdigest(),
                'UserData': ANY, 'MetadataOptions': {'HttpTokens': 'required'},
                'CreditSpecification': {'CpuCredits': 'standard'},
                'BlockDeviceMappings': [{'DeviceName': '/dev/sda1', 'Ebs': {
                    'VolumeSize': 12, 'VolumeType': 'gp3', 'DeleteOnTermination': True,
                }}],
                'NetworkInterfaces': [{'DeviceIndex': 0, 'SubnetId': subnet, 'Groups': ['sg-0123'],
                                       'AssociatePublicIpAddress': True, 'DeleteOnTermination': True}],
                'TagSpecifications': [{'ResourceType': kind, 'Tags': tags}
                                      for kind in ('instance', 'volume', 'network-interface')],
            })
            result = _create_step(client, region, network, run, operation, model)
            self.assertEqual({item['resource_id'] for item in result['resources']},
                             {'sg-0123', 'i-0123', 'vol-0123', 'eni-0123'})
            self.assertFalse(result['complete'])

            describe(stub, groups=[group], instances=[instance],
                     disks=[{'VolumeId': 'vol-0123', 'Tags': tags}],
                     interfaces=[{'NetworkInterfaceId': 'eni-0123', 'TagSet': tags}])
            self.assertTrue(_create_step(client, region, network, run, operation, model)['complete'])
            stub.assert_no_pending_responses()

        self.assertEqual(len(user_data), 1)
        cloud = yaml.safe_load(b64decode(user_data[0]))
        self.assertEqual(cloud['users'][0]['ssh_authorized_keys'], model['vm']['ssh']['publicKeys'])
        self.assertEqual(cloud['write_files'][0]['content'], 'lernumgebung bereit\n')

    def test_status_after_termination(self):
        region = 'us-east-1'
        run_id = 'aws-test-01'
        digest = 'a' * 64
        client = boto3.client('ec2', region_name=region,
                              aws_access_key_id='test', aws_secret_access_key='test')
        filters = {'Filters': [{'Name': 'tag:ManagedBy', 'Values': ['diplomarbeit-agent']},
                               {'Name': 'tag:RunId', 'Values': [run_id]}]}
        tags = [{'Key': 'ManagedBy', 'Value': 'diplomarbeit-agent'},
                {'Key': 'RunId', 'Value': run_id}, {'Key': 'ModelHash', 'Value': digest}]
        for state in ('running', 'terminated'):
            with self.subTest(state=state), Stubber(client) as ec2:
                instance = {'InstanceId': 'i-0123456789abcdef0', 'State': {'Name': state},
                            'PublicIpAddress': '192.0.2.10', 'Tags': tags}
                ec2.add_response('describe_instances', {'Reservations': [{'Instances': [instance]}]}, filters)
                ec2.add_response('describe_volumes', {'Volumes': [{'VolumeId': 'vol-0123', 'Tags': tags}]}, filters)
                ec2.add_response('describe_network_interfaces', {'NetworkInterfaces': [
                    {'NetworkInterfaceId': 'eni-0123', 'TagSet': tags}]}, filters)
                ec2.add_response('describe_security_groups', {'SecurityGroups': [
                    {'GroupId': 'sg-0123', 'Tags': tags}]}, filters)

                result = run_status(client, region, run_id)
                ec2.assert_no_pending_responses()
                expected = ['EBSVolume', 'NetworkInterface', 'SecurityGroup']
                if state == 'running':
                    expected.insert(0, 'EC2Instance')
                self.assertEqual([item['kind'] for item in result['resources']], expected)
                self.assertEqual(result['modelHash'], digest)
                self.assertEqual(result['vmReady'], state == 'running')
                self.assertEqual(result['httpUrl'], 'http://192.0.2.10:8080/' if state == 'running' else None)


REGION = 'us-east-1'
RUN = 'aws-test-01'
MODEL_HASH = 'a' * 64
TAGS = [{'Key': 'ManagedBy', 'Value': 'diplomarbeit-agent'},
        {'Key': 'RunId', 'Value': RUN}, {'Key': 'ModelHash', 'Value': MODEL_HASH}]
FILTERS = {'Filters': [{'Name': 'tag:ManagedBy', 'Values': ['diplomarbeit-agent']},
                       {'Name': 'tag:RunId', 'Values': [RUN]}]}


def resource(kind, resource_id):
    return {'kind': kind, 'name': resource_id, 'resource_id': resource_id, 'scope': REGION}


class AwsDeleteTests(unittest.TestCase):

    def setUp(self):
        self.client = boto3.client('ec2', region_name=REGION,
                                   aws_access_key_id='test', aws_secret_access_key='test')

    def test_delete_removes_only_saved(self):
        vm = resource('EC2Instance', 'i-0123')
        volume = resource('EBSVolume', 'vol-0123')
        interface = resource('NetworkInterface', 'eni-0123')
        group = resource('SecurityGroup', 'sg-0123')
        all_resources = [vm, volume, interface, group]
        instance = {'InstanceId': 'i-0123', 'State': {'Name': 'running'}, 'Tags': TAGS}
        disk = {'VolumeId': 'vol-0123', 'State': 'available', 'Tags': TAGS}
        nic = {'NetworkInterfaceId': 'eni-0123', 'Status': 'available', 'TagSet': TAGS}
        security_group = {'GroupId': 'sg-0123', 'Tags': TAGS}

        with Stubber(self.client) as stub:
            self.inventory(stub, [instance], [disk], [nic], [security_group])
            self.assertEqual(_delete_step(self.client, REGION, RUN, MODEL_HASH, [vm]), {
                'complete': False, 'resources': all_resources, 'removed': [],
            })

            self.inventory(stub, [instance], [disk], [nic], [security_group])
            stub.add_response('terminate_instances', {}, {'InstanceIds': ['i-0123']})
            self.assertEqual(_delete_step(self.client, REGION, RUN, MODEL_HASH, all_resources), {
                'complete': False, 'resources': all_resources, 'removed': [],
            })

            stub.add_response('describe_instances', {'Reservations': []}, FILTERS)
            self.absent_by_id(stub, 'describe_instances', 'Reservations', 'instance-id', 'i-0123')
            stub.add_response('describe_volumes', {'Volumes': [disk]}, FILTERS)
            stub.add_response('describe_network_interfaces', {'NetworkInterfaces': [nic]}, FILTERS)
            stub.add_response('describe_security_groups', {'SecurityGroups': [security_group]}, FILTERS)
            stub.add_response('delete_volume', {}, {'VolumeId': 'vol-0123'})
            stub.add_response('delete_network_interface', {}, {'NetworkInterfaceId': 'eni-0123'})
            self.assertEqual(_delete_step(self.client, REGION, RUN, MODEL_HASH, all_resources), {
                'complete': False, 'resources': [volume, interface, group], 'removed': [vm],
            })

            stub.add_response('describe_instances', {'Reservations': []}, FILTERS)
            stub.add_response('describe_volumes', {'Volumes': []}, FILTERS)
            self.absent_by_id(stub, 'describe_volumes', 'Volumes', 'volume-id', 'vol-0123')
            stub.add_response('describe_network_interfaces', {'NetworkInterfaces': []}, FILTERS)
            self.absent_by_id(stub, 'describe_network_interfaces', 'NetworkInterfaces',
                              'network-interface-id', 'eni-0123')
            stub.add_response('describe_security_groups', {'SecurityGroups': [security_group]}, FILTERS)
            stub.add_response('delete_security_group', {}, {'GroupId': 'sg-0123'})
            self.assertEqual(_delete_step(self.client, REGION, RUN, MODEL_HASH, [volume, interface, group]), {
                'complete': False, 'resources': [group], 'removed': [volume, interface],
            })

            self.inventory(stub)
            self.absent_by_id(stub, 'describe_security_groups', 'SecurityGroups', 'group-id', 'sg-0123')
            self.assertEqual(_delete_step(self.client, REGION, RUN, MODEL_HASH, [group]), {
                'complete': True, 'resources': [], 'removed': [group],
            })
            stub.assert_no_pending_responses()

    def inventory(self, stub, instances=(), disks=(), interfaces=(), groups=()):
        reservations = [{'Instances': list(instances)}] if instances else []
        stub.add_response('describe_instances', {'Reservations': reservations}, FILTERS)
        stub.add_response('describe_volumes', {'Volumes': list(disks)}, FILTERS)
        stub.add_response('describe_network_interfaces', {'NetworkInterfaces': list(interfaces)}, FILTERS)
        stub.add_response('describe_security_groups', {'SecurityGroups': list(groups)}, FILTERS)

    def absent_by_id(self, stub, operation, field, name, value):
        stub.add_response(operation, {field: []}, {'Filters': [{'Name': name, 'Values': [value]}]})


class McpTests(unittest.TestCase):

    def config(self, mode, *arguments, timeout=10):
        return {'command': sys.executable,
                'args': [str(ROOT/'tests/fixtures/mcp_adapter.py'), mode, *map(str, arguments)],
                'timeoutSeconds': timeout}

    def test_stdio_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root/'config.yaml'
            config.write_text(yaml.safe_dump({
                'stateFile': 'must-not-exist.sqlite3',
                'adapters': {'kubevirt': self.config('success')},
            }), encoding='utf-8')
            result = subprocess.run(
                [sys.executable, '-m', 'agent', '--config', str(config),
                 'platform-status', '--platform', 'kubevirt', '--json'],
                cwd=root, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONIOENCODING='cp1252'),
                capture_output=True, text=True, encoding='utf-8', timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertTrue(data['protocolVersion'])
            self.assertEqual(data['status']['nodes'], [{'name': 'test-node', 'ready': True}])
            self.assertEqual(set(root.iterdir()), {config})
            created = call_tool(self.config('success'), 'create', {
                'run_id': 'test-run', 'operation_id': 'test-operation',
                'model': load_model(ROOT/'modell/beispiele/referenz.yaml')}, CREATE_SCHEMA)
            self.assertTrue(created['complete'])
            self.assertEqual(created['resources'][0]['resource_id'], 'test-uid')
            actual = call_tool(self.config('success'), 'status', {'run_id': 'test-run'}, RUN_STATUS_SCHEMA)
            self.assertFalse(actual['vmReady'])
            self.assertIsNone(actual['httpUrl'])
            removed = call_tool(self.config('success'), 'delete', {
                'run_id': 'test-run', 'operation_id': 'delete-operation',
                'resources': created['resources']}, DELETE_SCHEMA)
            self.assertTrue(removed['complete'])
            self.assertEqual(removed['removed'], created['resources'])

    def test_errors_are_not_success(self):
        for mode, code in [('invalid', 'invalid_response'), ('error', 'platform_error')]:
            with self.subTest(mode=mode), self.assertRaises(AdapterError) as caught:
                platform_status(self.config(mode))
            self.assertEqual(caught.exception.code, code)
            self.assertNotIn('PRIVATE-CONTENT', str(caught.exception))
        with self.assertRaises(AdapterError) as caught:
            platform_status({'command': str(ROOT/'missing-program'), 'args': [], 'timeoutSeconds': 2})
        self.assertEqual(caught.exception.code, 'transport_error')

    def test_guard_required(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with run_guard(root/'state.sqlite3', 'test-run') as session:
                result = platform_status({**self.config('success'), '_processGuard': session})
                self.assertEqual(result['status']['kubevirtPhase'], 'Deployed')
                for mode in ('missing-guard', 'wrong-guard'):
                    marker = root/mode
                    with self.subTest(mode=mode), self.assertRaises(AdapterError):
                        platform_status({**self.config(mode, marker), '_processGuard': session})
                    self.assertFalse(marker.exists(), 'Ohne passende Sitzung darf das Zielwerkzeug nicht laufen.')


class McpServerTests(unittest.TestCase):

    def call(self, folder, run_id):
        """Server als eigenen Prozess starten und über echtes stdio abfragen."""
        async def session():
            parameters = StdioServerParameters(
                command=sys.executable,
                args=['-m', 'agent.mcp_server', '--config', str(Path(folder)/'config.yaml')],
                cwd=ROOT, env={'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'})
            async with Client(parameters, read_timeout_seconds=30) as client:
                tools = (await client.list_tools()).tools
                return tools, await client.call_tool('lernumgebung_status', {'run_id': run_id})
        return asyncio.run(asyncio.wait_for(session(), 60))

    def prepare(self, folder):
        (Path(folder)/'config.yaml').write_text(yaml.safe_dump({
            'stateFile': 'zustand.sqlite3', 'adapters': {'kubevirt': {
                'command': sys.executable,
                'args': [str(ROOT/'tests/fixtures/mcp_adapter.py'), 'ok'], 'timeoutSeconds': 10}},
        }), encoding='utf-8')
        state = Path(folder)/'zustand.sqlite3'
        StateStore(state).start_create('lokal-01', 'op-01', 'kubevirt',
                                       load_model(ROOT/'modell/beispiele/referenz.yaml'))
        return state

    def test_status_server(self):
        with tempfile.TemporaryDirectory() as folder:
            state = self.prepare(folder)
            before = state.read_bytes()
            tools, result = self.call(folder, 'lokal-01')
            self.assertEqual(state.read_bytes(), before)
        self.assertEqual([tool.name for tool in tools], ['lernumgebung_status'])
        self.assertTrue(tools[0].annotations.read_only_hint)
        self.assertFalse(result.is_error)
        self.assertEqual(result.structured_content, {
            'ok': True, 'runId': 'lokal-01', 'platform': 'kubevirt', 'storedPhase': 'creating',
            'vmState': 'Absent', 'vmiPhase': 'Absent', 'vmReady': False,
            'httpReady': False, 'httpUrl': None})
        self.assertIn('"httpReady": false', result.content[0].text)


def wait_for(path, process):
    deadline = time.monotonic() + 10
    while not path.exists():
        if process.poll() is not None or time.monotonic() > deadline:
            raise AssertionError('Der Testprozess hat keine Bereitschaft gemeldet.')
        time.sleep(0.02)


class ProcessGuardTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root/'state.sqlite3'

    def process(self, mode, ready, **env):
        process = subprocess.Popen(
            [sys.executable, str(ROOT/'tests/fixtures/process_guard.py'), mode, str(ready), str(self.state)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env=dict(os.environ, **env))

        def stop():
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)
            process.stdin.close()

        self.addCleanup(stop)
        return process

    def test_adapter_blocks_takeover(self):
        ready = self.root/'agent.json'
        agent = self.process('agent', ready)
        wait_for(ready, agent)
        session = json.loads(ready.read_text(encoding='utf-8'))
        adapter_ready = self.root/'adapter.json'
        adapter = self.process('adapter', adapter_ready, **session)
        wait_for(adapter_ready, adapter)
        agent.kill()
        agent.wait(timeout=10)
        with self.assertRaises(ProcessGuardError):
            with run_guard(self.state, 'test-run'):
                self.fail('Der noch aktive Adapter muss eine Übernahme verhindern.')
        # Ein anderer Lauf bleibt unabhängig ausführbar.
        with run_guard(self.state, 'other-run'):
            pass
        adapter.stdin.close()
        self.assertEqual(adapter.wait(timeout=10), 0)
        with run_guard(self.state, 'test-run') as new_session:
            self.assertNotEqual(session, new_session)
            with patch.dict(os.environ, session), self.assertRaises(ProcessGuardError):
                with adapter_guard():
                    self.fail('Die alte Sitzung darf keine Werkzeugausführung mehr beginnen.')
            with patch.dict(os.environ, new_session), adapter_guard():
                pass

    def test_killed_agent_recovers_create(self):
        actual = self.root/'platform.json'
        with http_endpoint() as url:
            settings = {'command': sys.executable, 'args': [str(ROOT/'tests/fixtures/crash_adapter.py'),
                        str(actual), str(self.state), url], 'timeoutSeconds': 10}
            config_path = self.root/'config.yaml'
            config_path.write_text(yaml.safe_dump({'stateFile': str(self.state),
                                  'adapters': {'kubevirt': settings}}), encoding='utf-8')
            with (self.root/'agent.log').open('w') as log:
                agent = subprocess.Popen([sys.executable, '-m', 'agent', '--config', str(config_path),
                        'create', str(ROOT/'modell/beispiele/referenz.yaml'), '--platform', 'kubevirt',
                        '--run-id', 'test-run', '--operation-id', 'create-01'],
                        cwd=ROOT, stdout=log, stderr=log)
                try:
                    wait_for(actual.with_suffix('.ready'), agent)
                    record = StateStore(self.state).get('test-run')
                    self.assertEqual(record['operation']['status'], 'running')
                    self.assertEqual(record['operation']['guarded'], 1)
                    self.assertEqual(record['resources'], [])
                    agent.kill()
                    agent.wait(timeout=10)
                finally:
                    if agent.poll() is None:
                        agent.kill()
                        agent.wait(timeout=10)
                    actual.with_suffix('.release').touch()
            # Das Ende des Agenten allein gibt eine noch aktive Adapterarbeit
            # nicht frei. Erst nach deren Ende wird die Sperre erhältlich.
            deadline = time.monotonic() + 15
            while True:
                try:
                    with run_guard(self.state, 'test-run'):
                        break
                except ProcessGuardError:
                    if time.monotonic() > deadline:
                        self.fail('Der alte Adapter hat seine Sperre nicht freigegeben.')
                    time.sleep(0.02)
            config = {'stateFile': self.state, 'adapters': {'kubevirt': settings}}
            output = io.StringIO()
            with redirect_stdout(output):
                create(config, 'test-run', 'create-01', 'kubevirt',
                       load_model(ROOT/'modell/beispiele/referenz.yaml'))
            events = [json.loads(line)['event'] for line in output.getvalue().splitlines()]
            self.assertEqual(events[0], 'operation_recovered')
            self.assertEqual(events[-1], 'ready')
            record = StateStore(self.state).get('test-run')
            self.assertEqual(record['phase'], 'ready')
            self.assertEqual(record['operation']['status'], 'succeeded')
            self.assertEqual([r['resource_id'] for r in record['resources']], ['unchanged-uid'])


if __name__ == '__main__':
    unittest.main()
