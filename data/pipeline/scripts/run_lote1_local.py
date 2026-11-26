"""Run the existing Colab lote 1 notebook locally, using local Parquet files.

Example: python data/pipeline/scripts/run_lote1_local.py --processed data/local_2000/processed --metrics data/local_2000/metrics --years 2000 --sensors modis

Use a separate metrics directory for subsets. Do not treat a subset as a full run.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--processed', required=True, type=Path)
    parser.add_argument('--metrics', required=True, type=Path)
    parser.add_argument('--years', nargs='+', type=int)
    parser.add_argument('--sensors', nargs='+', choices=['modis', 'viirs-jpss1'], default=['modis', 'viirs-jpss1'])
    parser.add_argument('--diagnostic-year', type=int)
    parser.add_argument('--memory-limit', default='768MB', help='limite DuckDB para consolidacao (predefinicao: 768MB)')
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--finish-existing', type=Path, help='validar tabelas consolidadas contra o log indicado e concluir o registo')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[3]
    processed = args.processed.resolve()
    metrics = args.metrics.resolve()
    if not processed.is_dir():
        parser.error(f'diretorio inexistente: {processed}')
    if metrics == processed or processed in metrics.parents or metrics in processed.parents:
        parser.error('processed e metrics devem ser pastas independentes')
    metrics.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(repo / 'data' / 'pipeline'))
    notebook = json.loads((repo / 'data/pipeline/notebooks/02_metrics_lote1.ipynb').read_text(encoding='utf-8'))
    cells = notebook['cells']
    env = {'__name__': '__main__', 'PROCESSED': processed, 'METRICS': metrics, 'REPO': repo,
           'display': print}
    indexes = (2, 3, 6) if args.finish_existing else (2, 3, 5, 6, 7, 9)
    for index in indexes:
        source = ''.join(cells[index]['source'])
        if index == 2:
            exec(compile(source, f'notebook 02 cell {index}', 'exec'), env)
            env['SENSORS'] = set(args.sensors)
            env['YEARS'] = args.years
            if args.diagnostic_year is not None:
                env['RUN_DIAGNOSTIC'] = True
                env['DIAG_YEAR'] = args.diagnostic_year
        else:
            print(f'\n--- notebook 02, célula {index} ---', flush=True)
            exec(compile(source, f'notebook 02 cell {index}', 'exec'), env)
            if index == 3:
                original_connect = env['duckdb_connect']
                def bounded_connect():
                    con = original_connect()
                    con.execute('SET memory_limit = ?', [args.memory_limit])
                    con.execute('SET threads = ?', [args.threads])
                    con.execute('SET preserve_insertion_order = false')
                    return con
                env['duckdb_connect'] = bounded_connect

    if args.finish_existing:
        from metrics.calendar_metrics import month_validity, year_validity
        pattern = re.compile(r'^(l1_[a-z0-9_]+): (\d+) linhas\r?$', re.MULTILINE)
        log_bytes = args.finish_existing.read_bytes()
        try:
            log_text = log_bytes.decode('utf-8')
        except UnicodeDecodeError:
            log_text = log_bytes.decode('cp1252')
        expected = {name: int(count) for name, count in pattern.findall(log_text)}
        names = set(env['NAMES'].values()) | set(env['CAL_TABLES'].values()) | {
            'l1_cal_coverage', 'l1_meta_month_validity', 'l1_meta_year_validity'}
        if set(expected) != names:
            raise ValueError('log incompleto: não existem contagens para todas as tabelas esperadas')
        if any(p.name.endswith(('.tmp', '.old')) for p in metrics.iterdir()):
            raise ValueError('há tabelas temporárias; verificar antes de concluir')
        for name in sorted(names):
            actual = env['scalar'](name, 'count(*)')
            print(f'{name}: {actual} linhas (esperadas {expected[name]})', flush=True)
            if actual != expected[name]:
                raise ValueError(f'tabela incompleta: {name}')
        env['validity'] = month_validity(env['cov'])
        env['year_val'] = year_validity(env['validity'])
        env['published'] = expected
        verify = ''.join(cells[9]['source'])
        print('--- notebook 02, verificações finais ---', flush=True)
        exec(compile(verify, 'notebook 02 cell 9', 'exec'), env)
        publish = ''.join(cells[7]['source'])
        commit_start = publish.index('try:\n    commit = subprocess.run')
        print('--- a registar execução concluída ---', flush=True)
        exec(compile(publish[commit_start:], 'notebook 02 completion', 'exec'), env)


if __name__ == '__main__':
    main()
