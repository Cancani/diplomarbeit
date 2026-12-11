from base64 import b64decode
import boto3
from botocore.stub import ANY, Stubber
from contextlib import redirect_stdout
import hashlib
import io
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from adapter.aws import _create_step, run_status, _delete_step
from adapter.vertrag import AdapterError
from agent.cli import build_parser, run as run_command
from agent.zustand import StateStore
from modell.snapshot import encode_snapshot
from modell.validierung import load_model


class AwsCreateTests(unittest.TestCase):
    def test_cli_resumes_aws_reset_from_saved_phases(self):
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

    def test_profile_above_the_instance_type_is_rejected_before_any_aws_call(self):
        model = load_model(Path(__file__).resolve().parents[1] / 'modell/beispiele/m426.yaml')
        client = boto3.client('ec2', region_name='us-east-1', aws_access_key_id='test',
                              aws_secret_access_key='test')
        with Stubber(client) as stub, self.assertRaises(AdapterError) as caught:
            _create_step(client, 'us-east-1', ('vpc-0123', 'subnet-0123', '8.8.8.8/32'),
                         'aws-test-01', 'create-test-01', model)
        self.assertEqual(caught.exception.code, 'aws_model_unsupported')
        self.assertIn('2048 MiB', str(caught.exception))
        stub.assert_no_pending_responses()

    def test_status_reports_ssh_only_for_a_running_instance_with_public_address(self):
        run, region, digest = 'aws-test-01', 'us-east-1', 'a' * 64
        tags = [{'Key': 'ManagedBy', 'Value': 'diplomarbeit-agent'}, {'Key': 'RunId', 'Value': run},
                {'Key': 'ModelHash', 'Value': digest}]
        filters = {'Filters': [{'Name': 'tag:ManagedBy', 'Values': ['diplomarbeit-agent']},
                               {'Name': 'tag:RunId', 'Values': [run]}]}
        client = boto3.client('ec2', region_name=region,
                              aws_access_key_id='test', aws_secret_access_key='test')
        for state, address, expected in [('running', '192.0.2.10', ('192.0.2.10', 22)),
                                         ('pending', '192.0.2.10', (None, None)),
                                         ('running', None, (None, None))]:
            instance = {'InstanceId': 'i-0123', 'State': {'Name': state}, 'Tags': tags}
            if address:
                instance['PublicIpAddress'] = address
            with self.subTest(state=state, address=address), Stubber(client) as stub:
                stub.add_response('describe_instances',
                                  {'Reservations': [{'Instances': [instance]}]}, filters)
                stub.add_response('describe_volumes', {'Volumes': []}, filters)
                stub.add_response('describe_network_interfaces', {'NetworkInterfaces': []}, filters)
                stub.add_response('describe_security_groups', {'SecurityGroups': []}, filters)
                status = run_status(client, region, run)
                self.assertEqual((status['sshHost'], status['sshPort']), expected)
                self.assertEqual(status['httpUrl'],
                                 'http://192.0.2.10:8080/' if expected[0] else None)

    def test_group_with_only_the_http_rule_is_a_conflict(self):
        model = load_model(Path(__file__).resolve().parents[1] / 'modell/beispiele/referenz.yaml')
        _, digest = encode_snapshot(model)
        run, operation, region = 'aws-test-01', 'create-test-01', 'us-east-1'
        vpc, subnet, cidr = 'vpc-0123', 'subnet-0123', '8.8.8.8/32'
        name = 'da-' + hashlib.sha256(run.encode()).hexdigest()[:24]
        tags = [{'Key': key, 'Value': value} for key, value in {
            'ManagedBy': 'diplomarbeit-agent', 'RunId': run, 'ModelHash': digest,
            'OperationId': operation,
            'LaunchConfig': hashlib.sha256(
                f'{vpc}/{subnet}/{cidr}/ami-0fa5967347d08d2df'.encode()).hexdigest(),
        }.items()]
        filters = {'Filters': [{'Name': 'tag:ManagedBy', 'Values': ['diplomarbeit-agent']},
                               {'Name': 'tag:RunId', 'Values': [run]}]}
        group = {'GroupId': 'sg-0123', 'GroupName': name, 'VpcId': vpc, 'Tags': tags,
                 'IpPermissions': [{'IpProtocol': 'tcp', 'FromPort': 8080, 'ToPort': 8080,
                                    'IpRanges': [{'CidrIp': cidr}]}]}
        client = boto3.client('ec2', region_name=region,
                              aws_access_key_id='test', aws_secret_access_key='test')
        with Stubber(client) as stub:
            stub.add_response('describe_instances', {'Reservations': []}, filters)
            stub.add_response('describe_volumes', {'Volumes': []}, filters)
            stub.add_response('describe_network_interfaces', {'NetworkInterfaces': []}, filters)
            stub.add_response('describe_security_groups', {'SecurityGroups': [group]}, filters)
            with self.assertRaises(AdapterError) as caught:
                _create_step(client, region, (vpc, subnet, cidr), run, operation, model)
            self.assertEqual(caught.exception.code, 'resource_conflict')
            stub.assert_no_pending_responses()

    def test_launch_saves_ids_and_reuses_one_instance_with_restricted_http(self):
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

    def test_delete_waits_for_confirmation_and_removes_only_saved_resources(self):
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

    def test_known_resource_without_ownership_tags_is_a_conflict(self):
        with Stubber(self.client) as stub:
            stub.add_response('describe_instances', {'Reservations': []}, FILTERS)
            stub.add_response('describe_volumes', {'Volumes': []}, FILTERS)
            stub.add_response('describe_volumes', {'Volumes': [{'VolumeId': 'vol-0123'}]},
                              {'Filters': [{'Name': 'volume-id', 'Values': ['vol-0123']}]})
            with self.assertRaises(AdapterError) as error:
                _delete_step(self.client, REGION, RUN, MODEL_HASH, [resource('EBSVolume', 'vol-0123')])
            self.assertEqual(error.exception.code, 'resource_conflict')
            stub.assert_no_pending_responses()

    def inventory(self, stub, instances=(), disks=(), interfaces=(), groups=()):
        reservations = [{'Instances': list(instances)}] if instances else []
        stub.add_response('describe_instances', {'Reservations': reservations}, FILTERS)
        stub.add_response('describe_volumes', {'Volumes': list(disks)}, FILTERS)
        stub.add_response('describe_network_interfaces', {'NetworkInterfaces': list(interfaces)}, FILTERS)
        stub.add_response('describe_security_groups', {'SecurityGroups': list(groups)}, FILTERS)

    def absent_by_id(self, stub, operation, field, name, value):
        stub.add_response(operation, {field: []}, {'Filters': [{'Name': name, 'Values': [value]}]})
