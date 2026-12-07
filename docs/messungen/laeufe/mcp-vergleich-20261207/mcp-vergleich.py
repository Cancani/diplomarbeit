#!/usr/bin/env python3
"""Lesende Abfrage des Plattformstatus auf zwei Wegen messen: direkt und über MCP.

Beide Wege verwenden denselben Provider-Code: KubeVirtLifecycle.platform_status.
Direkt: Aufruf im selben Python-Prozess.
MCP: Aufruf wie im Agenten über agent.mcp_client.platform_status. Der Agent startet
dabei pro Aufruf einen Adapterprozess und spricht mit ihm über stdio.

Das Werkzeug liest nur. Es erstellt, ändert und löscht nichts auf der Plattform.

Aufruf im Repository-Ordner mit aktivem venv:
    python mcp-vergleich.py
"""
import argparse
from datetime import datetime, timezone
import hashlib
from importlib import metadata
import json
from pathlib import Path
import platform
import socket
import statistics
import subprocess
import sys
import time

DIREKT = 'adapter.kubevirt_lifecycle.KubeVirtLifecycle.platform_status im selben Prozess'
MCP = ('agent.mcp_client.platform_status: neuer Adapterprozess (adapter.kubevirt) über stdio, '
       'darin KubeVirtLifecycle.platform_status')


def jetzt():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def statistik(werte):
    return {'minimum_s': round(min(werte), 3), 'median_s': round(statistics.median(werte), 3),
            'maximum_s': round(max(werte), 3)}


def provider_angaben(adapter):
    """Dieselben Angaben lesen, mit denen der Agent den Adapterprozess startet."""
    if adapter['args'][:2] != ['-m', 'adapter.kubevirt']:
        raise SystemExit('Die Konfiguration startet nicht den KubeVirt-Adapter des Repositorys.')
    leser = argparse.ArgumentParser(add_help=False)
    leser.add_argument('--kubectl-command', nargs='+', default=['microk8s', 'kubectl'])
    leser.add_argument('--timeout-seconds', type=int, default=15)
    angaben = leser.parse_args(adapter['args'][2:])
    return angaben.kubectl_command, angaben.timeout_seconds


def freier_ordner(ordner):
    nummer, ziel = 1, ordner
    while ziel.exists():
        nummer += 1
        ziel = ordner.with_name(f'{ordner.name}-{nummer}')
    return ziel


def commit():
    try:
        lauf = subprocess.run(['git', '--no-optional-locks', 'rev-parse', 'HEAD'],
                              capture_output=True, text=True, timeout=20, check=False)
        return lauf.stdout.strip() if lauf.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def main():
    leser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    leser.add_argument('--config', type=Path, help='Konfiguration des Agenten (Standard: die des Repositorys)')
    leser.add_argument('--aufrufe', type=int, default=10, help='Aufrufe pro Weg (Standard: 10)')
    leser.add_argument('--ausgabe', type=Path, help='Ordner für den Beleg')
    args = leser.parse_args()
    if args.aufrufe < 1:
        leser.error('--aufrufe muss positiv sein')

    wurzel = Path.cwd()
    if not (wurzel / 'agent/mcp_client.py').is_file() or not (wurzel / 'adapter/kubevirt_lifecycle.py').is_file():
        print('Bitte im Ordner des Repository starten: cd ~/diplomarbeit', file=sys.stderr)
        return 2
    sys.path.insert(0, str(wurzel))
    from adapter.kubevirt_lifecycle import KubeVirtLifecycle
    from adapter.vertrag import AdapterError, read_status_response
    from agent.konfiguration import ConfigurationError, default_config_path, load_config
    from agent.mcp_client import platform_status

    quelle = args.config or default_config_path('kubevirt')
    try:
        adapter = load_config(quelle)['adapters']['kubevirt']
    except (ConfigurationError, KeyError) as fehler:
        print(f'Konfiguration nicht verwendbar: {fehler}', file=sys.stderr)
        return 2
    kubectl, zeitgrenze = provider_angaben(adapter)

    def direkt():
        antwort = {'ok': True, 'status': KubeVirtLifecycle(kubectl, zeitgrenze).platform_status()}
        return read_status_response(antwort)

    def ueber_mcp():
        return platform_status(adapter)['status']

    wege = {'direkt': direkt, 'mcp': ueber_mcp}
    beginn = datetime.now(timezone.utc)
    ordner = freier_ordner(args.ausgabe or Path.home() / f'mcp-vergleich-{beginn:%Y%m%d}')
    ergebnis = {
        'zweck': 'Dauer der lesenden Abfrage platform_status auf KubeVirt, direkt und über MCP',
        'beginn_utc': jetzt(), 'ende_utc': None,
        'host': socket.gethostname(), 'python': platform.python_version(),
        'mcp_sdk': metadata.version('mcp'), 'commit': commit(),
        'werkzeug_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'konfiguration': str(quelle),
        'wege': {'direkt': DIREKT, 'mcp': MCP},
        'provider': {'kubectl_befehl': kubectl, 'zeitgrenze_s': zeitgrenze},
        'adapter': {'command': adapter['command'], 'args': adapter['args'],
                    'timeoutSeconds': adapter['timeoutSeconds']},
        'aufrufe_pro_weg': args.aufrufe, 'plattform': None,
        'messungen': [], 'statistik': None, 'abbruch': None,
    }
    print(f'Messe {args.aufrufe} Aufrufe pro Weg. Es wird nur gelesen.')
    try:
        for runde in range(1, args.aufrufe + 1):
            reihenfolge = ['direkt', 'mcp'] if runde % 2 else ['mcp', 'direkt']
            dauer, antwort = {}, {}
            for weg in reihenfolge:
                start = time.perf_counter()
                antwort[weg] = wege[weg]()
                dauer[weg] = time.perf_counter() - start
            status = antwort['direkt']
            ergebnis['plattform'] = {
                'knoten': len(status['nodes']), 'kubevirt_phase': status['kubevirtPhase'],
                'vms': len(status['virtualMachines']), 'vm_instanzen': len(status['virtualMachineInstances'])}
            ergebnis['messungen'].append({
                'runde': runde, 'zuerst': reihenfolge[0],
                'direkt_s': round(dauer['direkt'], 3), 'mcp_s': round(dauer['mcp'], 3),
                'ergebnis_gleich': antwort['direkt'] == antwort['mcp']})
            print(f'  Runde {runde:2d}: direkt {dauer["direkt"]:.3f} s, über MCP {dauer["mcp"]:.3f} s')
    except AdapterError as fehler:
        ergebnis['abbruch'] = f'Aufruf «{weg}» in Runde {runde} ist fehlgeschlagen: {fehler.code}'
        ergebnis['messungen'] = []
    if ergebnis['abbruch'] is None:
        messungen = ergebnis['messungen']
        ergebnis['statistik'] = {
            'direkt': statistik([m['direkt_s'] for m in messungen]),
            'mcp': statistik([m['mcp_s'] for m in messungen]),
            'differenz': statistik([m['mcp_s'] - m['direkt_s'] for m in messungen]),
            'alle_ergebnisse_gleich': all(m['ergebnis_gleich'] for m in messungen)}
    ergebnis['ende_utc'] = jetzt()
    ordner.mkdir(parents=True)
    (ordner / 'ergebnis.json').write_text(json.dumps(ergebnis, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    if ergebnis['abbruch']:
        print(f'ABBRUCH: {ergebnis["abbruch"]}')
        print(f'Beleg: {ordner / "ergebnis.json"}')
        return 1
    werte = ergebnis['statistik']
    print()
    print(f'Ergebnis: alle {args.aufrufe} Aufrufe pro Weg ausgeführt')
    for name, schluessel in (('Direkt', 'direkt'), ('Über MCP', 'mcp'), ('Differenz', 'differenz')):
        print(f'  {name:10s} Minimum {werte[schluessel]["minimum_s"]:.3f} s, '
              f'Median {werte[schluessel]["median_s"]:.3f} s, Maximum {werte[schluessel]["maximum_s"]:.3f} s')
    print(f'  Gleiches Ergebnis auf beiden Wegen: {"ja" if werte["alle_ergebnisse_gleich"] else "nein"}')
    print(f'Beleg: {ordner / "ergebnis.json"}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
