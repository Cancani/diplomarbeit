from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SCRIPT = ROOT/'scripts/agent-messlauf.py'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


messlauf = load('agent_messlauf', SCRIPT)
probe = load('probe_http', ROOT/'scripts/probe-http.py')


class NameTests(unittest.TestCase):

    def test_names_and_series_rule(self):
        self.assertEqual(messlauf.names('kubevirt', 'kv-serie-20261207', 1), {
            'machine': 'kv-serie-20261207-01',
            'operations': {'create': 'create-kv-serie-20261207-01', 'reset': 'reset-kv-serie-20261207-01',
                           'delete': 'delete-kv-serie-20261207-01'}})
        self.assertEqual(messlauf.names('aws', 'aws-probe-20261208b', 12)['machine'], 'aws-probe-20261208b-12')
        for platform, series, number in [
                ('kubevirt', 'aws-serie-20261207', 1), ('aws', 'kv-serie-20261207', 1),
                ('kubevirt', 'kv-s1', 1), ('kubevirt', 'kv-serie-2026127', 1),
                ('kubevirt', 'KV-serie-20261207', 1), ('kubevirt', 'kv-serie-20261307', 1),
                ('kubevirt', 'kv-serie-20261207', 0), ('kubevirt', 'kv-serie-20261207', 100)]:
            with self.subTest(platform=platform, series=series, number=number):
                with self.assertRaises(ValueError):
                    messlauf.names(platform, series, number)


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

    def test_guest_reference_passes(self):
        values, states = self.states(GUEST_OUTPUT)
        self.assertEqual(values, {
            'ende_erreicht': True, 'hostname': 'da-8beb7eb5d7b33216b28273f3', 'benutzer': 'ubuntu',
            'vcpu': 2, 'speicher_bytes': 2147483648, 'mem_total_kib': 1992836,
            'disk': 'vda', 'disk_bytes': 12884901888, 'dienst': 'active',
            'http_status': 200, 'http_inhalt': 'lernumgebung bereit'})
        self.assertEqual(set(states.values()), {'bestanden'})
        self.assertEqual(len(states), 7)

    def test_guest_values_below_definition_fail(self):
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


class PreconditionTests(unittest.TestCase):
    def test_wrong_series_name_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/'laeufe'
            result = subprocess.run([sys.executable, str(SCRIPT), '--platform', 'kubevirt', '--serie', 'kv-s3',
                                     '--lauf', '1', '--ziel', str(target)], capture_output=True,
                                    text=True, encoding='utf-8', timeout=30)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn('kv-serie-JJJJMMTT', result.stderr)
            self.assertIn('Es wurde nichts gestartet und nichts geschrieben.', result.stderr)
            self.assertNotIn('Traceback', result.stderr)
            self.assertFalse(target.exists())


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

    def test_probe_content_and_timeout(self):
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


if __name__ == '__main__':
    unittest.main()
