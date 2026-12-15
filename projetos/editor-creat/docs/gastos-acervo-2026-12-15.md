# Gastos do acervo de música (15/12/2026)

Frente: acervo grande e com ficha (onda 2, item crítico 6 da releitura). Teto desta frente: US$ 6,00.
Modelo: `fal-ai/lyria3/pro` na fal (autorização permanente do dono, 03/12). Preço conferido antes de gerar em
`/v1/models/pricing?endpoint_id=fal-ai/lyria3/pro`.

| quando (UTC) | faixa | modelo | preço (US$) | pedido na fal | resultado |
|---|---|---|---|---|---|
| 2026-12-15 19:59 | pista-acesa | fal-ai/lyria3/pro | 0.00 | - | recusado HTTP 403 (não cobra): {"detail":"User is locked. Reason: Exhausted balance. Top up your balance at fal.ai/dashboard/billing."} |

**Total gasto nesta frente: US$ 0,00.** A fal recusou o primeiro pedido antes de gerar (HTTP 403, conta travada por saldo
esgotado: `current_balance` = -3,07 USD em `/v1/account/billing?expand=credits`, consultado às 19:58 UTC). Pedido recusado
não é cobrado. Nenhuma recarga foi feita: recarga é decisão do dono.

## Conta pronta para quando houver saldo
- Modelo escolhido: `fal-ai/lyria3/pro`, US$ 0,08 por faixa (até ~184 s), conferido em `/v1/models/pricing` às 19:41 UTC.
- Comparados na mesma consulta: `google/lyria-3.5` US$ 0,10/geração; `fal-ai/lyria3` US$ 0,04 (versão menor);
  `minimax/music-3` US$ 0,002/s (US$ 0,15 por 75 s); `sonilo/v1.1/text-to-music` US$ 0,0025/s (US$ 0,19 por 75 s);
  `elevenlabs/music/v2.5` US$ 0,60/min; `fal-ai/stable-audio-3/medium` US$ 0,0376/faixa; `cassetteai/music-generator`
  US$ 0,02/min. O Lyria 3 Pro é o de melhor qualidade instrumental pelo menor preço por faixa inteira.
- 20 pedidos prontos em `motor/ferramentas/acervo_fal.py` (8 climas, com cavaquinho, sanfona, guitarra, orquestra, coro):
  20 × US$ 0,08 = **US$ 1,60** (teto da frente: US$ 6,00).
- Comando, depois da recarga: `python -m motor.ferramentas.acervo_fal --saida /tmp/claude-0/acervo/musica/bruto/fal
  --livro projetos/editor-creat/docs/gastos-acervo-2026-12-15.md` (confere preço e teto antes; anota cada faixa aqui),
  depois `acervo_catalogar` e `acervo_subir`.

## Licença lida (15/12)
- Catálogo da fal (`/v1/models?q=lyria`): `fal-ai/lyria3/pro` com `license_type: commercial`.
- Termos da fal (fal.ai/terms, AI Features): o cliente pode usar o Output Content de forma lícita e sem violar direito de
  terceiros; **a saída pode não ser única** (a fal pode gerar igual ou parecida para outro usuário) e a fal **não garante**
  que a saída seja original nem que não infrinja direito de terceiros; o uso é por conta e risco do cliente.
- Google (Lyria): não reivindica a faixa; toda saída leva marca d'água SynthID.
- Consequência prática: serve para Reel, bastidor, comunicado e anúncio, sem exclusividade. A ficha de cada faixa gerada
  diz isso em `licenca.atribuicao`. Para cliente que exija exclusividade, usar trilha composta por código (licença própria)
  ou trilha humana paga.
- Trilhas compostas por código (34 nesta rodada): licença `propria`, sem amostras de terceiros, uso livre em peça da casa e
  de cliente, inclusive anúncio pago.
