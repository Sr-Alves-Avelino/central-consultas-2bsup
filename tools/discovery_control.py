"""Explicit user control of discovery; does not pause read-only case analysis."""
import json
from d1_import import ROOT

def discovery_control(path=None):
    path=path or ROOT/'config/federal-discovery.json'
    if not path.exists():return dict(paused=False)
    value=json.loads(path.read_text())
    if type(value.get('paused')) is not bool:
        raise ValueError('Controle de varredura inválido; não iniciar carga.')
    return value
