# viagens

Monitor de diárias de fins de semana de 2027 em hotéis escolhidos (uso pessoal).

- `config.json` — hotéis, ocupação, estadias, tamanho do lote. Série principal = 2 adultos; a família (com crianças) é cotada como teto, porque o Google cobra criança como adulto. Campo opcional por hotel `criancas`: {"gratis_ate": 5, "desconto_ate": 11, "pct_ate_desconto": 50, "texto": "..."} para estimar o preço da família.
- `collector/collect.py` — coleta um lote no Google Hotels (Playwright), priorizando datas nunca coletadas, próximas ou de feriado. Anexa em `data/observacoes.csv`.
- `collector/build_site.py` — gera `site/data.json`.
- `collector/alerts.py` — e-mail com quedas ≥ `alerta_queda_pct`. Precisa dos secrets `SMTP_USER`, `SMTP_PASS` (senha de app do Gmail) e `ALERTA_PARA`.
- `site/index.html` — calendário por hotel; publicado via GitHub Pages (Settings → Pages → Source: GitHub Actions).
- `.github/workflows/coletar.yml` — roda 4×/dia (60 cotações por lote ⇒ varredura completa de ~730 cotações a cada ~3 dias).
- `probe/` — sondagens de viabilidade (histórico).

Limitações: o Google mostra a tarifa mais barata (muitas vezes só com café), não necessariamente pensão completa; o preço exibido é por noite com taxas.
