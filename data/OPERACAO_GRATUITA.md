# Operação sem subscrições pagas

O processamento continua nos notebooks Colab. O backend lê uma cópia local das tabelas finais Parquet com DuckDB. Não ativar serviços com faturação por consumo ou associar um meio de pagamento para este projeto.

## Capacidade e piloto

Em 26/11/2026 a pasta partilhada continha aproximadamente 8,70 GB decimais de ZIPs em `raw` e 8,76 GB em `processed`, antes das métricas. Não são a quota da conta proprietária nem uma estimativa do projeto completo. Em `metrics` existem tabelas antigas e pastas `.tmp`; não considerar essa execução concluída. Não apagar estes ficheiros sem verificar o seu estado.

Na conta que paga a quota dos ficheiros, consultar o espaço disponível em Google Drive/Google One. Uma montagem da Drive no Colab não revela essa quota. No Colab, depois de montar a Drive e clonar o repositório, medir as pastas (o valor de disco livre é o da montagem, não a quota da Drive):

```python
!python data/pipeline/scripts/storage_report.py /content/drive/MyDrive/Sprinklers
```

No notebook 02, configurar `RUN_DIAGNOSTIC = True` e executar a célula de diagnóstico para 2018. A estimativa cobre a tabela mensal, não todo o pipeline. Anotar tempo decorrido, memória máxima exibida pelo Colab, espaço temporário em `/content` e tamanhos das três pastas antes e depois de um piloto. Usar uma pasta de saída separada para um subconjunto; não publicar o piloto como histórico completo. Repetir medições para os restantes lotes e prever espaço para uma cópia adicional durante a publicação. A duração e os recursos do Colab gratuito não são garantidos.

Os ZIPs e os dados processados já ultrapassam os 15 GB habituais de uma conta gratuita. Se não couberem na quota efetiva, guardar cópias verificadas num disco da equipa e planear a transferência por sensor/ano. Não apagar a única cópia. **Os notebooks atuais exigem acesso aos seus ficheiros de entrada durante a execução:** não há ainda uma transferência automática por partes nem garantia de que todos os lotes corram com apenas 15 GB; validar isso antes de iniciar uma execução completa.

O notebook 01 salta saídas existentes; o 02 guarda parciais. Ao substituir as tabelas base, o 02 invalida os registos de execução anteriores: correr novamente os lotes dependentes. Não correr os notebooks e publicar ao mesmo tempo.

## Publicar a cópia local

### Levar os resultados MODIS validados para outro computador

As métricas MODIS 2000–2025 do lote 1 estão a ser disponibilizadas em partes na
[pasta de transferência na Drive](https://drive.google.com/drive/folders/139slkeSbz3gwf96w_gXTGVqHrbZ_3Ohl).
Descarregue todos os ficheiros `modis_lote1.zip.blocoNNN` e o `manifest.json` para
uma mesma pasta, por exemplo `C:\modis_partes`. A partir da raiz do repositório:

```powershell
python data/pipeline/scripts/restore_modis.py C:\modis_partes data\metrics
```

O comando valida cada parte e recusa substituir uma pasta `data/metrics` existente.
São necessários aproximadamente 12 GB livres durante a restauração (partes, ZIP
temporário e dados extraídos). Estes dados são MODIS, não a série MODIS + VIIRS.

Copiar a pasta `metrics` da Drive para uma pasta temporária local preservando os seus subdiretórios. Só depois de terminarem os notebooks:

```powershell
python -m pip install -r requirements.txt
python data/pipeline/scripts/publish_metrics.py C:\caminho\metrics data\metrics
```

O script exige `_runs` com `lote1`, recusa pastas `.tmp`/`.old`, valida os números de linhas das tabelas registadas e copia tudo para uma pasta temporária antes de trocar o destino. São necessárias capacidade para origem, destino e cópia temporária. Se uma interrupção do sistema deixar `metrics.backup` ou `metrics.staging`, parar o backend, verificar qual é a cópia completa e recuperar manualmente; o script não apaga estas pastas automaticamente. A contagem de linhas não prova que dois ficheiros com o mesmo número de linhas tenham o mesmo conteúdo. Guardar cópias de segurança.

## Servir e partilhar

Instalar Python e Node.js LTS no computador da equipa. A partir da raiz do projeto:

```powershell
python -m pip install -r backend/requirements.txt
cd frontend
npm ci
npm run build
cd ../backend
$env:BACKEND_DATA = 'database'
$env:METRICS_DIR = (Resolve-Path ../data/metrics).Path
python -m waitress --listen=127.0.0.1:8080 deploy.wsgi:app
```

Abrir `http://127.0.0.1:8080` e testar antes de partilhar. Com `cloudflared` instalado, noutro terminal executar `cloudflared tunnel --url http://127.0.0.1:8080` e partilhar o endereço HTTPS temporário apresentado. O [Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) é para testes, não garante disponibilidade e o endereço muda. O computador tem de permanecer ligado. Confirmar sempre as condições atuais do serviço antes de o usar; não ativar subscrições pagas. Dados e API ficam publicamente acessíveis enquanto o túnel estiver ativo.

O backend real oferece atualmente calendário e algumas métricas aditivas, apenas para meses completos com cobertura conhecida da série `combined`. Outros pedidos, incluindo anomalias e hotspots/CSV, devolvem 503 com explicação; as tabelas métricas agregadas não contêm observações individuais. Os cálculos históricos e de harmonização de uma área precisam de implementação e validação próprios. O frontend usa o calendário quando a resposta combinada não está disponível. Fora da cobertura, escolher datas suportadas; não se preenche com zeros.

Para atualizar, parar o backend e o túnel, concluir o pipeline, copiar e publicar uma nova versão, e reiniciar. Para testes sem dados reais, iniciar com `BACKEND_DATA=mock`.
