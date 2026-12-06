# viagens

Monitor de diárias de fins de semana de 2027 em hotéis escolhidos (uso pessoal).

- `config.json` — hotéis, ocupação (2 adultos + crianças de 2 e 5), estadias (sex→dom, sáb→dom), tamanho do lote.
- `collector/collect.py` — coleta um lote no Google Hotels (Playwright), priorizando datas nunca coletadas, próximas ou de feriado. Anexa em `data/observacoes.csv`.
- `collector/build_site.py` — gera `site/data.json`.
- `collector/alerts.py` — e-mail com quedas ≥ `alerta_queda_pct`. Precisa dos secrets `SMTP_USER`, `SMTP_PASS` (senha de app do Gmail) e `ALERTA_PARA`.
- `site/index.html` — calendário por hotel; publicado via GitHub Pages (Settings → Pages → Source: GitHub Actions).
- `.github/workflows/coletar.yml` — roda 4×/dia (60 cotações por lote ⇒ varredura completa de ~730 cotações a cada ~3 dias).
- `probe/` — sondagens de viabilidade (histórico).

Limitações: o Google mostra a tarifa mais barata (muitas vezes só com café), não necessariamente pensão completa; o preço exibido é por noite com taxas.
