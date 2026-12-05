"""Testplattform für das Messskript: MCP-Adapter, kubectl, aws und ssh ohne Cluster und ohne Cloud.

Aufruf: messlauf_plattform.py <rolle> <weltdatei> [Argumente]
Die Weltdatei hält den Bestand der gespielten Plattform. Alle Rollen lesen und ändern dieselbe Datei.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import time


ROOT = Path(__file__).resolve().parents[2]
NAMESPACE = 'diplomarbeit-agent'
MANAGER = 'diplomarbeit-agent'
REGION = 'us-east-1'
KINDS = {'virtualmachines': 'VirtualMachine', 'virtualmachineinstances': 'VirtualMachineInstance',
         'datavolumes': 'DataVolume', 'persistentvolumeclaims': 'PersistentVolumeClaim',
         'services': 'Service', 'pods': 'Pod', 'endpointslices': 'EndpointSlice',
         'persistentvolumes': 'PersistentVolume', 'persistentvolume': 'PersistentVolume',
         'namespace': 'Namespace', 'resourcequota': 'ResourceQuota'}
GUEST = {'vcpu': 2, 'speicher': 2147483648, 'disk': 12884901888, 'dienst': 'active',
         'inhalt': 'lernumgebung bereit'}


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(path, world):
    Path(path).write_text(json.dumps(world, ensure_ascii=False, indent=1), encoding='utf-8')


def new_world(path, platform, url):
    """Leere Plattform mit den gemeinsamen Basisressourcen anlegen."""
    world = {'plattform': platform, 'url': url, 'zaehler': 0, 'objekte': [], 'zugang': {},
             'stoerung': None, 'gast': dict(GUEST)}
    if platform == 'kubevirt':
        labels = {'app.kubernetes.io/managed-by': MANAGER}
        world['objekte'] = [
            {'kind': 'Namespace', 'metadata': {'name': NAMESPACE, 'uid': 'ns-uid', 'labels': labels}},
            {'kind': 'ResourceQuota', 'metadata': {'name': 'vm-limit', 'namespace': NAMESPACE,
                                                   'uid': 'quota-uid', 'labels': labels}},
            {'kind': 'PersistentVolume', 'metadata': {'name': 'rwm-volume', 'uid': 'fremd-pv-uid'},
             'spec': {'hostPath': {'path': '/srv/fremd'}}, 'status': {'phase': 'Available'}},
        ]
    else:
        # Fremder Bestand des Kontos, der nicht zum Agenten gehört.
        world['objekte'] = [{'_art': 'SecurityGroup', 'GroupId': 'sg-0fremd', 'GroupName': 'default',
                             'OwnerId': '123456789012', 'IpPermissions': []}]
    save(path, world)
    return world


def _digest(model):
    sys.path.insert(0, str(ROOT))
    from modell.snapshot import encode_snapshot
    return encode_snapshot(model)[1]


def _name(run_id):
    return 'da-' + hashlib.sha256(run_id.encode('utf-8')).hexdigest()[:24]


def _own(world, run_id):
    return [item for item in world['objekte'] if item.get('_lauf') == run_id and not item.get('_vergessen')]


def _create_kubevirt(world, folder, run_id, operation_id, digest):
    def uid():
        world['zaehler'] += 1
        return f'00000000-0000-4000-8000-{world["zaehler"]:012d}'

    name, node = _name(run_id), socket.gethostname()
    labels = {'app.kubernetes.io/managed-by': MANAGER, 'diplomarbeit/run': run_id,
              'diplomarbeit/operation': operation_id}

    def item(kind, item_name, owner=None, labelled=True, **fields):
        metadata = {'name': item_name, 'namespace': NAMESPACE, 'uid': uid(),
                    'creationTimestamp': '2026-12-05T10:00:00Z', 'managedFields': [{'manager': 'unwichtig'}]}
        if labelled:
            metadata['labels'] = dict(labels)
        if owner:
            metadata['ownerReferences'] = [{'kind': owner['kind'], 'name': owner['metadata']['name'],
                                            'uid': owner['metadata']['uid']}]
        return {'kind': kind, 'metadata': metadata, '_lauf': run_id, **fields}

    port = 30000 + world['zaehler']
    machine = item('VirtualMachine', name, status={'printableStatus': 'Running', 'ready': True})
    machine['metadata']['annotations'] = {'diplomarbeit/model-sha256': digest}
    instance = item('VirtualMachineInstance', name, machine, status={'phase': 'Running', 'nodeName': node})
    pod = item('Pod', f'virt-launcher-{name}-x7k2p', instance, spec={'nodeName': node},
               status={'phase': 'Running'})
    volume = item('DataVolume', name + '-disk', machine, status={'phase': 'Succeeded'})
    claim = item('PersistentVolumeClaim', name + '-disk', volume, labelled=False,
                 spec={'storageClassName': 'microk8s-hostpath'}, status={'phase': 'Bound'})
    pv_name = 'pvc-' + claim['metadata']['uid']
    claim['spec']['volumeName'] = pv_name
    host_path = Path(folder)/'pv'/f'{NAMESPACE}-{name}-disk-{pv_name}'
    host_path.mkdir(parents=True)
    pv = {'kind': 'PersistentVolume', '_lauf': run_id,
          'metadata': {'name': pv_name, 'uid': uid(), 'creationTimestamp': '2026-12-05T10:00:05Z'},
          'spec': {'claimRef': {'namespace': NAMESPACE, 'name': claim['metadata']['name'],
                                'uid': claim['metadata']['uid']},
                   'hostPath': {'path': str(host_path)}, 'persistentVolumeReclaimPolicy': 'Delete',
                   'storageClassName': 'microk8s-hostpath'},
          'status': {'phase': 'Bound'}}
    service = item('Service', name, spec={'type': 'NodePort', 'ports': [
        {'name': 'ssh', 'port': 22, 'nodePort': port}, {'name': 'http', 'port': 8080, 'nodePort': port + 1}]})
    endpoints = item('EndpointSlice', name + '-q4z8m', service)
    world['objekte'] += [machine, instance, pod, volume, claim, pv, service, endpoints]
    world['zugang'][run_id] = ['127.0.0.1', port]


def _create_aws(world, run_id, operation_id, digest):
    world['zaehler'] += 1
    suffix = f'{world["zaehler"]:017x}'
    tags = [{'Key': key, 'Value': value} for key, value in (
        ('ManagedBy', MANAGER), ('RunId', run_id), ('ModelHash', digest), ('OperationId', operation_id),
        ('LaunchConfig', 'f' * 64), ('Name', run_id))]
    group = {'_art': 'SecurityGroup', 'GroupId': 'sg-' + suffix, 'GroupName': _name(run_id),
             'OwnerId': '123456789012', 'Tags': tags, 'IpPermissions': [
                 {'IpProtocol': 'tcp', 'FromPort': port, 'ToPort': port,
                  'IpRanges': [{'CidrIp': '203.0.113.7/32'}]} for port in (22, 8080)]}
    instance = {'_art': 'EC2Instance', 'InstanceId': 'i-' + suffix, 'State': {'Name': 'running'},
                'InstanceType': 't3.small', 'ImageId': 'ami-0fa5967347d08d2df', 'Tags': tags,
                'PublicIpAddress': '203.0.113.10', 'SecurityGroups': [{'GroupId': group['GroupId']}]}
    volume = {'_art': 'EBSVolume', 'VolumeId': 'vol-' + suffix, 'State': 'in-use', 'Size': 12,
              'VolumeType': 'gp3', 'Tags': tags, 'Attachments': [{'InstanceId': instance['InstanceId']}]}
    interface = {'_art': 'NetworkInterface', 'NetworkInterfaceId': 'eni-' + suffix, 'Status': 'in-use',
                 'TagSet': tags, 'Attachment': {'InstanceId': instance['InstanceId']},
                 'Groups': [{'GroupId': group['GroupId']}], 'PrivateIpAddress': '172.31.5.9'}
    for item in (group, instance, volume, interface):
        item['_lauf'] = run_id
    world['objekte'] += [group, instance, volume, interface]
    world['zugang'][run_id] = ['127.0.0.1', 22000 + world['zaehler']]


AWS_IDS = {'EC2Instance': 'InstanceId', 'EBSVolume': 'VolumeId',
           'NetworkInterface': 'NetworkInterfaceId', 'SecurityGroup': 'GroupId'}


def _resources(world, run_id):
    resources = []
    for item in _own(world, run_id):
        if world['plattform'] == 'aws':
            if item['_art'] == 'EC2Instance' and item['State']['Name'] == 'terminated':
                continue
            identifier = item[AWS_IDS[item['_art']]]
            resources.append({'kind': item['_art'], 'name': identifier, 'resource_id': identifier,
                              'scope': REGION})
            continue
        metadata = item['metadata']
        resource = {'kind': item['kind'], 'name': metadata['name'], 'resource_id': metadata['uid'],
                    'scope': metadata.get('namespace', '')}
        if item['kind'] == 'PersistentVolume':
            claim = item['spec']['claimRef']
            resource['details'] = {'claimUid': claim['uid'], 'claimName': claim['name'],
                                   'hostPath': item['spec']['hostPath']['path'],
                                   'nodeName': socket.gethostname(), 'pathSource': 'api'}
        resources.append(resource)
    return resources


def create_run(path, run_id, operation_id, model):
    from adapter.vertrag import AdapterError
    world = load(path)
    if world['stoerung'] == 'create':
        raise AdapterError('platform_error')
    if world['stoerung'] == 'langsam':
        time.sleep(30)
    if not _resources(world, run_id):
        if world['plattform'] == 'aws':
            _create_aws(world, run_id, operation_id, _digest(model))
        else:
            _create_kubevirt(world, Path(path).parent, run_id, operation_id, _digest(model))
        save(path, world)
    return {'complete': True, 'resources': [r for r in _resources(world, run_id)
                                           if r['kind'] in ('VirtualMachine', 'Service', 'EC2Instance')]}


def run_status(world, run_id):
    resources = _resources(world, run_id)
    running = any(r['kind'] in ('VirtualMachine', 'EC2Instance') for r in resources)
    digest = None
    for item in _own(world, run_id):
        if world['plattform'] == 'aws':
            if resources:
                digest = next(tag['Value'] for tag in item.get('Tags', item.get('TagSet'))
                              if tag['Key'] == 'ModelHash')
        elif item['kind'] == 'VirtualMachine':
            digest = item['metadata']['annotations']['diplomarbeit/model-sha256']
    host, port = world['zugang'].get(run_id, (None, None)) if running else (None, None)
    state = 'Running' if running else 'Absent'
    return {'resources': resources, 'vmState': state, 'vmiPhase': state, 'vmReady': running,
            'modelHash': digest, 'httpUrl': world['url'] if running else None,
            'sshHost': host, 'sshPort': port}


def delete_run(path, run_id, resources, operation_id=''):
    world = load(path)
    forget = world['stoerung'] == 'rest' or (world['stoerung'] == 'rest-am-ende'
                                             and operation_id.startswith('delete-'))
    kept = []
    for item in world['objekte']:
        if item.get('_lauf') != run_id or item.get('_vergessen'):
            kept.append(item)
        elif item.get('_art') == 'EC2Instance':
            item['State'] = {'Name': 'terminated'}
            item.pop('PublicIpAddress', None)
            kept.append(item)
        elif forget and item.get('kind', item.get('_art')) in ('PersistentVolume', 'EBSVolume'):
            # Der Adapter meldet den Abbau als vollständig, die Plattform behält aber einen Rest.
            item['_vergessen'] = True
            if '_art' in item:
                item.update(State='available', Attachments=[])
            kept.append(item)
        elif item.get('kind') == 'PersistentVolume':
            shutil.rmtree(item['spec']['hostPath']['path'])
    world['objekte'] = kept
    world['zugang'].pop(run_id, None)
    save(path, world)
    return {'complete': True, 'resources': [], 'removed': resources}


def overview(world):
    if world['plattform'] == 'aws':
        return {'platform': 'aws', 'region': REGION, 'instances': [
            {'id': item['InstanceId'], 'state': item['State']['Name']}
            for item in world['objekte'] if item.get('_art') == 'EC2Instance']}
    machines = {kind: [{'name': item['metadata']['name'], 'namespace': item['metadata']['namespace'],
                        'id': item['metadata']['uid'], 'state': 'Running'}
                       for item in world['objekte'] if item.get('kind') == kind]
                for kind in ('VirtualMachine', 'VirtualMachineInstance')}
    return {'platform': 'kubevirt', 'nodes': [{'name': socket.gethostname(), 'ready': True}],
            'kubevirtPhase': 'Deployed', 'virtualMachines': machines['VirtualMachine'],
            'virtualMachineInstances': machines['VirtualMachineInstance']}


def serve(path):
    sys.path.insert(0, str(ROOT))
    from mcp.server import MCPServer
    from mcp.types import CallToolResult

    from adapter.vertrag import AdapterError
    from gemeinsam.prozessschutz import GUARD_TOKEN, adapter_guard

    server = MCPServer('test-messlauf', log_level='WARNING')

    def result(action):
        try:
            with adapter_guard():
                response = {'ok': True, 'data': action()}
        except AdapterError as error:
            response = {'ok': False, 'error': error.code}
        return CallToolResult(content=[], structured_content=response)

    @server.tool()
    def process_guard() -> CallToolResult:
        return CallToolResult(content=[], structured_content={'session': os.environ.get(GUARD_TOKEN)})

    @server.tool()
    def platform_status() -> CallToolResult:
        return CallToolResult(content=[], structured_content={'ok': True, 'status': overview(load(path))})

    @server.tool()
    def check_reset() -> CallToolResult:
        return result(dict)

    @server.tool()
    def create(run_id: str, operation_id: str, model: dict) -> CallToolResult:
        return result(lambda: create_run(path, run_id, operation_id, model))

    @server.tool()
    def status(run_id: str) -> CallToolResult:
        return result(lambda: run_status(load(path), run_id))

    @server.tool()
    def delete(run_id: str, operation_id: str, resources: list[dict], model_hash: str = '') -> CallToolResult:
        return result(lambda: delete_run(path, run_id, resources, operation_id))

    server.run(transport='stdio')


def _public(item):
    return {key: value for key, value in item.items() if not key.startswith('_')}


def kubectl(path, arguments):
    world = load(path)
    if world['stoerung'] == 'kubectl':
        sys.exit('Error from server (Forbidden): Zugriff verweigert')
    if arguments[0] != 'get':
        sys.exit(f'Die Testplattform kennt nur get, nicht {arguments[0]}.')
    options, flags, words = {}, set(), []
    rest = iter(arguments[1:])
    for word in rest:
        if word in ('-n', '-l', '-o'):
            options[word] = next(rest)
        elif word.startswith('-'):
            flags.add(word.split('=')[0])
        else:
            words.append(word)
    namespace, selector = options.get('-n'), options.get('-l')
    everywhere, quiet = '-A' in flags, '--ignore-not-found' in flags
    kinds = {KINDS[word] for word in words[0].split(',')}
    name = words[1] if len(words) > 1 else None
    items = []
    for item in world['objekte']:
        metadata = item['metadata']
        if item['kind'] not in kinds or (name and metadata['name'] != name):
            continue
        if namespace and not everywhere and metadata.get('namespace', namespace) != namespace:
            continue
        if selector:
            key, value = selector.split('=', 1)
            if metadata.get('labels', {}).get(key) != value:
                continue
        items.append(_public(item))
    if name:
        if items:
            print(json.dumps(items[0]))
        elif not quiet:
            sys.exit('Error from server (NotFound)')
        return
    print(json.dumps({'apiVersion': 'v1', 'kind': 'List', 'items': items}))


def aws(path, arguments):
    import jmespath

    world = load(path)
    if world['stoerung'] == 'aws':
        print('An error occurred (UnauthorizedOperation) when calling the operation: User: '
              'arn:aws:sts::123456789012:assumed-role/voclabs/user is not authorized', file=sys.stderr)
        sys.exit(254)
    if arguments[0] != 'ec2':
        sys.exit('Die Testplattform kennt nur ec2.')
    operation, filters, query = arguments[1], [], None
    position = 2
    while position < len(arguments):
        word = arguments[position]
        if word == '--query':
            query = arguments[position + 1]
            position += 1
        elif word in ('--profile', '--region', '--output'):
            position += 1
        elif word == '--filters':
            while position + 1 < len(arguments) and not arguments[position + 1].startswith('--'):
                position += 1
                name, values = arguments[position].split(',', 1)
                filters.append((name.removeprefix('Name='), values.removeprefix('Values=').split(',')))
        else:
            sys.exit(f'Unbekanntes Argument: {word}')
        position += 1
    kind, identifier, envelope = {
        'describe-instances': ('EC2Instance', 'InstanceId', None),
        'describe-volumes': ('EBSVolume', 'VolumeId', 'Volumes'),
        'describe-network-interfaces': ('NetworkInterface', 'NetworkInterfaceId', 'NetworkInterfaces'),
        'describe-security-groups': ('SecurityGroup', 'GroupId', 'SecurityGroups'),
        'describe-addresses': ('Address', 'AllocationId', 'Addresses'),
    }[operation]
    id_filters = {'instance-id', 'volume-id', 'network-interface-id', 'group-id'}
    items = []
    for item in world['objekte']:
        if item.get('_art') != kind:
            continue
        tags = {tag['Key']: tag['Value'] for tag in item.get('Tags', item.get('TagSet', []))}
        for name, values in filters:
            if name == 'instance-state-name':
                matches = item['State']['Name'] in values
            elif name in id_filters:
                matches = item[identifier] in values
            elif name.startswith('tag:'):
                matches = tags.get(name[4:]) in values
            else:
                sys.exit(f'Unbekannter Filter: {name}')
            if not matches:
                break
        else:
            items.append(_public(item))
    response = {'Reservations': [{'OwnerId': '123456789012', 'Instances': items}]} if envelope is None \
        else {envelope: items}
    print(json.dumps(jmespath.search(query, response) if query else response))


def ssh(path, arguments):
    world = load(path)
    sys.stdin.read()
    target = next(word for word in arguments if '@' in word).split('@', 1)[1]
    port = int(arguments[arguments.index('-p') + 1])
    if world['stoerung'] == 'ssh' or [target, port] not in world['zugang'].values():
        print(f'ssh: connect to host {target} port {port}: Connection refused', file=sys.stderr)
        sys.exit(255)
    for word in arguments:
        if word.startswith('UserKnownHostsFile='):
            Path(word.split('=', 1)[1]).write_text(f'[{target}]:{port} ssh-ed25519 AAAATESTSCHLUESSEL\n')
    guest = world['gast']
    print('\n'.join([
        '## zeit', '2026-12-05T10:05:00Z', '## hostname', 'da-test', '## benutzer', 'ubuntu',
        '## vcpu', str(guest['vcpu']),
        '## speicher', 'MemTotal:        1992836 kB', f'Total online memory:         {guest["speicher"]}',
        '## disk', 'NAME    TYPE        SIZE MOUNTPOINT', f'vda     disk {guest["disk"]} ',
        '├─vda1  part 11810094592 /', 'vdb     disk     1048576 ',
        f'NAME="vda" TYPE="disk" SIZE="{guest["disk"]}" PKNAME="" MOUNTPOINT=""',
        'NAME="vda1" TYPE="part" SIZE="11810094592" PKNAME="vda" MOUNTPOINT="/"',
        'NAME="vdb" TYPE="disk" SIZE="1048576" PKNAME="" MOUNTPOINT=""',
        '## dienst', guest['dienst'], '## http', '200', guest['inhalt'], '## ende']))


if __name__ == '__main__':
    role, world_file, *rest = sys.argv[1:]
    {'adapter': lambda: serve(world_file), 'kubectl': lambda: kubectl(world_file, rest),
     'aws': lambda: aws(world_file, rest), 'ssh': lambda: ssh(world_file, rest)}[role]()
