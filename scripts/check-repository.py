#!/usr/bin/env python3
"""Lokale Konsistenz von Dokumentation und Links prüfen."""
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
errors = []
def require(ok, message):
    if not ok: errors.append(message)

main = (ROOT/'docs/dokumentation.md').read_text(encoding='utf-8-sig')
for path in [ROOT/'README.md', *ROOT.joinpath('docs').rglob('*.md')]:
    content = path.read_text(encoding='utf-8-sig')
    # Inline local links, excluding fenced code and external URLs; anchors checked by MkDocs.
    content = re.sub(r'```.*?```', '', content, flags=re.S)
    for target in re.findall(r'\]\(([^)]+)\)', content):
        target = target.split(' "',1)[0]
        parsed = urlsplit(target)
        if parsed.scheme or target.startswith(('#','/')): continue
        if parsed.path:
            require((path.parent/unquote(parsed.path)).exists(), f'Broken link in {path.relative_to(ROOT)}: {target}')
require('Platzhalter Abbildung' not in main, 'Obsolete figure placeholder')
require(not re.search(r'(?m)^- \[[ xX]\]',main), 'Main document contains checkboxes')
require(not re.search('[ß–—]',main), 'Main document contains excluded typography')
mermaids = re.findall(r'^```mermaid\n(.+?)^```', main, re.M | re.S)
require(len(mermaids) >= 2, 'Mermaid diagrams missing')
require('<svg' not in main, 'Inline SVG diagram found')
require(not list(ROOT.joinpath('docs').rglob('*.svg')), 'Separate SVG diagram found')
require((ROOT/'.github/pull_request_template.md').is_file(), 'PR template missing')
if errors:
    print('\n'.join(errors),file=sys.stderr);sys.exit(1)
print('OK: lokale Links, Typografie und Mermaid-Blöcke geprüft.')
