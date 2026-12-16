# packages/schemas — contratos

| schema | quem escreve | quem lê |
|---|---|---|
| `pedido.schema.json` | site / API (`POST .../pedido`) | catálogo, direção |
| `analise.schema.json` | etapas ingest + analise (frente A) | catálogo, resolvedor, montagem |
| `catalogo.schema.json` | etapa catalogo (B) | resolvedor; o cérebro lê a forma texto |
| `direcao.schema.json` | cérebro (Claude, structured outputs) | resolvedor (B) |
| `edl.schema.json` | resolvedor (B) | montagem e QA (C) |
| `qa.schema.json` | etapa qa (C) | pipeline, site, memória |
| `evento.schema.json` | motor (banco.emitir) | site (SSE) |
| `editavel.schema.json` | API (`GET .../versoes/{v}/editavel`, onda 8) | site (botão "Abrir no Premiere/Resolve") |
| `ferramentas.schema.json` | API (`GET /v1/ferramentas`, onda 8) | site (painel das ferramentas) |
| `fila-geracao.schema.json` | API (`GET /v1/geracao/fila`, `GET /v1/projetos/{pid}/geracao`, onda 8) | site (fila de geração) |
| `acervo.schema.json` | API (`GET /v1/acervo`, onda 8) | site (tela Acervo) |

Validar tudo: `python3 py/validar.py` · um arquivo: `python3 py/validar.py edl caminho.json`.
Os quatro contratos de rota (onda 8) são respostas de leitura: quem valida é `services/motor/tests/test_onda8_api.py`, com a
resposta real de cada rota (não têm exemplo em `exemplos/`).
Mudança de contrato é da frente B: manter `exemplos/` válidos e rodar `services/motor/tests/test_contratos.py`.
A API HTTP está em `ARQUITETURA.md` §4.6.
