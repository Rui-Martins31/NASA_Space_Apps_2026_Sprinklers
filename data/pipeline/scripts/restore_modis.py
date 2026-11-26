"""Restore the MODIS metrics archive from verified parts downloaded from Drive.

    python data/pipeline/scripts/restore_modis.py CAMINHO_DAS_PARTES data/metrics
"""
import hashlib
import json
import sys
import tempfile
import zipfile
from pathlib import Path


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    parts_dir = Path(sys.argv[1]).resolve()
    target = Path(sys.argv[2]).resolve()
    if target.exists():
        raise SystemExit(f'O destino já existe: {target}. Escolha uma pasta nova.')
    manifest = json.loads((parts_dir / 'manifest.json').read_text(encoding='utf-8'))
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='modis_restore_', dir=target.parent) as work:
        archive = Path(work) / 'metrics.zip'
        with archive.open('wb') as out:
            for part in manifest['parts']:
                name = part['name']
                if Path(name).name != name:
                    raise ValueError('Nome de parte inválido')
                path = parts_dir / name
                digest = hashlib.sha256()
                size = 0
                with path.open('rb') as stream:
                    while block := stream.read(8 * 1024 * 1024):
                        digest.update(block)
                        size += len(block)
                        out.write(block)
                if size != part['size'] or digest.hexdigest() != part['sha256']:
                    raise ValueError(f'Parte incompleta ou alterada: {name}')
                print(f'Verificada: {name}', flush=True)
        stage = Path(work) / 'metrics'
        stage.mkdir()
        with zipfile.ZipFile(archive) as source:
            for item in source.infolist():
                destination = (stage / item.filename).resolve()
                if not destination.is_relative_to(stage):
                    raise ValueError('Caminho inválido no arquivo')
            source.extractall(stage)
        stage.rename(target)
    print(f'Métricas restauradas em {target}')


if __name__ == '__main__':
    main()
