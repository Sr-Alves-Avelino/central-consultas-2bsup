"""Compare two official ARP CSV exports by their rows, including duplicates."""

import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
from zipfile import ZipFile


def fingerprint(archive, member):
    with ZipFile(archive) as zipped, zipped.open(member) as source:
        if zipped.getinfo(member).file_size > 1_000_000_000:
            raise ValueError(f'CSV excede o limite de 1 GB: {member}')
        rows = csv.reader(io.TextIOWrapper(source, encoding='utf-8-sig', newline=''),
                          delimiter=';', strict=True)
        header = next(rows, [])
        required = ('numero_controle_pncp_ata', 'data_assinatura', 'data_hora_atualizacao')
        if len(header) != len(set(header)) or not all(field in header for field in required):
            raise ValueError(f'Cabeçalho inesperado: {member}')
        signature_index = header.index('data_assinatura')
        updated_index = header.index('data_hora_atualizacao')
        latest_signature = latest_update = ''
        hashes = []
        for row in rows:
            if len(row) != len(header):
                raise ValueError(f'Linha com colunas inconsistentes: {member}:{rows.line_num}')
            latest_signature = max(latest_signature, row[signature_index][:10])
            latest_update = max(latest_update, row[updated_index][:10])
            hashes.append(hashlib.sha256(json.dumps(row, ensure_ascii=False).encode()).digest())
    if not hashes:
        raise ValueError(f'CSV sem registros: {member}')
    digest = hashlib.sha256(json.dumps(header, ensure_ascii=False).encode())
    for row_hash in sorted(hashes):
        digest.update(row_hash)
    return dict(rows=len(hashes), sha256=digest.hexdigest(),
                latestSignature=latest_signature, latestUpdate=latest_update)


def report(year, directory, previous):
    result = {'year': year, 'files': {}}
    lines = [f'## Repositório oficial de atas de {year}', '',
             '| CSV | Resultado | Linhas anteriores | Linhas atuais | Assinatura mais recente | Atualização mais recente |',
             '| --- | --- | ---: | ---: | --- | --- |']
    for stem in ('atas', 'atas_itens'):
        name = f'{stem}_{year}.csv'
        current = fingerprint(directory / f'{name}.zip', name)
        old = previous['files'].get(stem) if previous and previous.get('year') == year else None
        result['files'][stem] = current
        status = 'Referência inicial'
        if old:
            status = 'Mesmo conteúdo' if old['sha256'] == current['sha256'] else 'Conteúdo alterado'
        lines.append(f"| {name} | {status} | {old['rows'] if old else '—'} | {current['rows']} | "
                     f"{current['latestSignature'] or '—'} | {current['latestUpdate'] or '—'} |")
    lines += ['', 'A comparação ignora a ordem das linhas e mantém registros repetidos.']
    return result, '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--year', required=True, type=int)
    parser.add_argument('--directory', required=True, type=Path)
    parser.add_argument('--previous', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    previous = json.loads(args.previous.read_text()) if args.previous.is_file() else None
    state, summary = report(args.year, args.directory, previous)
    args.output.write_text(json.dumps(state, indent=2) + '\n')
    print(summary, end='')
    if summary_path := os.getenv('GITHUB_STEP_SUMMARY'):
        with open(summary_path, 'a') as destination:
            destination.write(summary)


if __name__ == '__main__':
    main()
