"""Select absent atas with cross-checked items for documentary review."""
import argparse
import json
import os
from pathlib import Path

from d1_import import D1, ROOT
from d1_progressive import Meter
from inspect_pending_atas import ReadOnly
from refresh_own import ID


def select(client, cases, limit):
    candidates = {}
    for case in cases:
        if case['status'] not in ('cross_checked_candidate', 'cross_checked_without_document_total'):
            continue
        ident = case['pncp']
        if not ID.fullmatch(ident):
            raise ValueError('Identificador inválido no relatório de triagem.')
        items = case.get('matchedItems') or ([case] if 'item' in case else [])
        if not items or not case.get('documentSHA256'):
            continue
        items = [dict(number=item['item'], page=item['itemPage']) for item in items]
        if ident in candidates:
            raise ValueError(f'Ata repetida no relatório: {ident}')
        candidates[ident] = dict(pncp=ident, items=items, documentSHA256=case['documentSHA256'],
                                 clausePages=case.get('adhesionPages', []),
                                 queue=case.get('queue','historical'),
                                 documentTotal=case.get('documentTotal'),
                                 documentAta=case.get('documentAta'),
                                 status='document_review_required')

    existing = {row['pncp'] for row in client.rows("""
        SELECT a.pncp
        FROM atas a
        JOIN json_each(?) wanted ON wanted.value=a.pncp
        WHERE EXISTS (SELECT 1 FROM items i WHERE i.ata_id=a.id)
    """, json.dumps(list(candidates)))} if candidates else set()
    absent = [case for ident, case in candidates.items() if ident not in existing]
    absent.sort(key=lambda case: (case['documentTotal'] is None, len(case['items']), case['pncp']))
    recent = [case for case in absent if case['queue'] == 'recent']
    reserved = recent[:min(5, limit)]
    reserved_ids = {case['pncp'] for case in reserved}
    chosen = reserved + [case for case in absent if case['pncp'] not in reserved_ids][:limit-len(reserved)]
    return dict(crossChecked=len(candidates), alreadyInCatalogue=len(existing), absent=len(absent),
                selected=len(chosen), selectedRecent=sum(case['queue']=='recent' for case in chosen),
                recognizedItems=sum(len(case['items']) for case in chosen),
                remaining=len(absent) - len(chosen), cases=chosen)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--triage', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--limit', type=int, choices=range(1, 51), default=20, metavar='1-50')
    args = parser.parse_args()

    triage = json.loads(args.triage.read_text())
    config = json.loads((ROOT / 'wrangler.json').read_text())
    binding = next(entry for entry in config['d1_databases'] if entry['binding'] == 'DB')
    meter = Meter(D1(config['account_id'], binding['database_id'], os.environ['CLOUDFLARE_API_TOKEN']))
    report = dict(**select(ReadOnly(meter), triage['cases'], args.limit),
                  triageExamined=triage['examined'], triageUnexamined=triage['pendingRun'],
                  d1RowsRead=meter.reads, remoteWrites=0)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    summary = {key: value for key, value in report.items() if key != 'cases'}
    print(json.dumps(summary, ensure_ascii=False))
    if summary_path := os.getenv('GITHUB_STEP_SUMMARY'):
        with open(summary_path, 'a') as out:
            out.write('\n## Próximo lote para revisão documental\n\n')
            out.write(f"- Atas com itens cruzados e PDF identificado: {report['crossChecked']}\n")
            out.write(f"- Atas já presentes no D1: {report['alreadyInCatalogue']}\n")
            out.write(f"- Atas selecionadas: {report['selected']} de {report['absent']} ausentes\n")
            out.write(f"- Selecionadas da fila recente: {report['selectedRecent']}\n")
            out.write(f"- Itens reconhecidos nas selecionadas: {report['recognizedItems']}\n")
            out.write('\nOs casos continuam sujeitos à revisão da lista completa, da adesão e dos valores antes da simulação de inclusão.\n')
            for case in report['cases']:
                ident = case['pncp']
                numbers = ', '.join(str(int(item['number'])) for item in case['items'])
                out.write(f'- `{ident}` · Itens {numbers}\n')


if __name__ == '__main__':
    main()
