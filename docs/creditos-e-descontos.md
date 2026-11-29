# Créditos, descontos e ferramentas (registro do Garimpo)

Mantido pelo agente `cacador-de-creditos`. Cada linha tem data da checagem e fonte. Promoção com prazo vem marcada.

## Em uso hoje (verificado em 29/11/2026)

| Função | O que a casa usa | Estado | Observação |
|---|---|---|---|
| Cérebro de direção (principal) | Claude (API da Anthropic) | **Sem crédito** em 28/11; recarga em console.anthropic.com, Billing | O dono não quer mais recarregar para o editor. |
| Cérebro de direção (reserva e futuro principal) | Gemini 3.1 Pro pelo Google Vertex (`EDITOR_VERTEX_KEY`, crédito do dono) | **Funciona**: teste real de 29/11 no material do Bastidor, 154 s, ~US$ 0,40, direção válida e resolvida | Mais curto que o Claude no 1o teste (139 s para alvo de 180): prompt ajustado. |
| Visão | Local (YuNet) + folha de contato | Ligado | Gemini Flash disponível pela mesma chave. |
| Transcrição | faster-whisper local | Ligado, sem custo | |
| Música | Trilha original composta por código (`70 Abas`, 96 BPM) | Ligada em 29/11, licença própria | ElevenLabs Music recusou por saldo (conta Creator sem overage). |
| Voz TTS / Scribe | ElevenLabs (plano Creator) | **Crédito do mês zerado** (124.077 de 124.100) | Reseta em 1º/12 (ciclo mensal). |
| Imagem e vídeo por IA | Higgsfield (API) | Autorização permanente do dono | Sempre `POST /estimate` antes. |
| Hospedagem | Railway Pro (100 GB, 24 vCPU) | Ligado | |

## Fazer agora (rodada de 29/11/2026, em ordem)

Base de conta: uma direção de filme = ~84 mil tokens de entrada + ~19 mil de saída (a saída inclui o raciocínio).

1. **Higgsfield: confirmar HOJE se o pacote de créditos com desconto vale para a API (prazo: Market termina 30/11).** Pacotes de crédito até 50% off (desde 23/11, sem data final publicada) e o Black Friday Market até 86% off até 30/11. A assinatura com 75% off já acabou (28/11 00:00 UTC). Conta: pacote de US$ 100 pelo preço cheio rende o mesmo que ~US$ 50 pagos com 50% off, ou seja, US$ 50 de economia a cada US$ 100 de crédito. Passo: (1) no console da API Higgsfield (não no app) veja se o saldo da API aceita "Top-up Credits" ou se o pacote só cai na carteira do app, que é outra; (2) só compre se cair na carteira da API e se o `/estimate` do próximo trabalho mostrar que vai gastar; "Unlimited" e "Bonus Seconds" do Market valem só no site higgsfield.ai, não em MCP, CLI nem API. Eu não consegui confirmar essa regra para a API.
2. **Testar Gemini 3.8 Flash como cérebro de direção no Vertex (mesma chave, mesmo crédito).** Conta: 3.1 Pro hoje = 84k x US$ 2 + 19k x US$ 12 = **US$ 0,40**. 3.8 Flash = 84k x US$ 0,75 + 19k x US$ 3,75 = **US$ 0,13** até 31/12 (−67%), e **US$ 0,27** de 1º/1/2027 (US$ 1,50 e US$ 7,50), ainda −33%. Em lote (Batch, 50%): US$ 0,07 agora. Passo: (1) no Vertex confira que o modelo `gemini-3.8-flash` aparece no Model Garden da sua conta (a página oficial de preço do Vertex não o listou; a fonte é a documentação do promptfoo); (2) rode o mesmo material do Bastidor com 3.8 Flash e compare a direção com a do 3.1 Pro lado a lado. Risco: é modelo Flash; para filme difícil, mantenha o 3.1 Pro. Reserva barata se o Claude voltar: Sonnet 5.5 = US$ 0,36 por direção (Opus 5.5 = US$ 0,72), metade disso em Batch.
3. **Trilha: trocar o plano de música paga por Lyria 3.5 ou Stable Audio 3, e ler a licença do ElevenLabs antes de gastar os créditos de 1º/12.** Conta: Lyria 3.5 = US$ 0,08 por música de ~2 min (sem faixa grátis); ElevenLabs Music API = US$ 0,15 por minuto, só em plano pago, e a tabela de licença lista Creator ($22) como uso de "indivíduos" e Scale ($299) para empresa com menos de 10 pessoas; Stable Audio 3 (pesos abertos, só instrumental, licença comunitária grátis abaixo de US$ 1 milhão de receita anual) = US$ 0 de licença mais o tempo de máquina. Passo: (1) no Vertex Model Garden procure Lyria 3.5 (a fonte diz que está no Gemini API; no Vertex só vi Lyria 3 em prévia) e gere 3 faixas de teste de 60 s para um Reel; (2) em paralelo, o dono decide: se a creat.MTT faz vídeo de cliente com trilha do ElevenLabs, vale pedir ao suporte do ElevenLabs a confirmação por escrito de que o plano Creator cobre uso comercial por estúdio.
4. **Modal: abrir a conta Starter e usar os US$ 30 grátis por mês para render com GPU e para rodar o Stable Audio.** Conta: US$ 30/mês de crédito, sem mensalidade. Referência de preço (outra fonte, 5/11): H100 a ~US$ 3,95/h, então US$ 30 = ~7,6 h de H100; RunPod serve de comparação: RTX 4090 serverless US$ 1,34/h (US$ 30 = ~22 h) e 48 GB (L40S) US$ 1,89/h, sem crédito grátis. Passo: (1) crie a conta em modal.com (plano Starter, o dono se cadastra; eu não); (2) ligue só o render que hoje está lento na CPU e deixe o teto de gasto em US$ 30. Não confirmei se pede cartão no cadastro.
5. **Verificar se a creat.MTT entra no Google for Startups Cloud Program.** Conta: faixa de IA = até US$ 250 mil em crédito no ano 1 (100% do uso) e mais até US$ 100 mil no ano 2 (20%), cobre Gemini no Vertex; as faixas de financiamento pedem startup com investimento (pré-seed a série A). Um relato de 24/11 cita uma faixa "Ecosystem" com US$ 25 mil de crédito, sem os critérios. Passo: (1) abra cloud.google.com/startup e veja qual faixa aceita uma empresa sem investimento; (2) o dono decide se aplica. Não conte com o teste grátis de US$ 300: desde 16/11/2026 ele não cobre mais o Gemini no Vertex.

Não fazer: migrar para Gemini 4 Argon. O preço de lançamento (US$ 2 e US$ 10) acaba **amanhã, 30/11**; de 1º/12 vira US$ 4 e US$ 20, ou seja, **US$ 0,72 por direção**, mais caro que o 3.1 Pro de hoje (US$ 0,40). Hoje ainda custa US$ 0,36 por direção, mas não há razão para correr.

## Achados por função

### 1. Cérebro de direção (checado em 29/11/2026)

Preços por 1 milhão de tokens. Custo da direção = 84k entrada + 19k saída.

| Modelo | Entrada / saída | Cache (leitura) | Batch | Custo por direção | Fonte e data |
|---|---|---|---|---|---|
| Gemini 3.1 Pro (Vertex) | US$ 2 / US$ 12 (até 200k de entrada) | US$ 0,20; armazenar US$ 4,50 por 1M por hora | Flex/Batch US$ 1 / US$ 6 | **US$ 0,40** (Batch US$ 0,20) | cloud.google.com/vertex-ai/generative-ai/pricing, 29/11 |
| Gemini 3.5 Flash (Vertex) | US$ 1,50 / US$ 9 (global; não-global +10%) | US$ 0,15 | Batch US$ 0,75 / US$ 4,50 (fonte: mesma página) | US$ 0,30 | Vertex pricing, 29/11 |
| **Gemini 3.8 Flash** (AI Studio e, segundo o promptfoo, Vertex) | US$ 0,75 / US$ 3,75 até 31/12/2026; depois US$ 1,50 / US$ 7,50 | US$ 0,075 | US$ 0,375 / US$ 1,875 | **US$ 0,13** (depois US$ 0,27) | ai.google.dev/gemini-api/docs/pricing, 29/11; promptfoo.dev/docs/providers/vertex, 21/11 |
| Gemini 4 Argon | US$ 2 / US$ 10 até 30/11; depois US$ 4 / US$ 20 | US$ 0,10, depois 0,20 (só cache implícito) | metade do padrão | US$ 0,36 hoje; **US$ 0,72 de 1º/12** | ai.google.dev (29/11), digitalmatters.me (23/11) |
| Claude Opus 5.5 | US$ 4 / US$ 20 | 0,1x da entrada (US$ 0,40); escrita 1,25x (5 min) ou 2x (1 h) | 50%: US$ 2 / US$ 10 | US$ 0,72 (Batch US$ 0,36) | platform.claude.com/docs/en/about-claude/pricing, 29/11 |
| Claude Sonnet 5.5 | US$ 2 / US$ 10 | US$ 0,20 | US$ 1 / US$ 5 | US$ 0,36 (Batch US$ 0,18) | idem |
| Claude Haiku 5.5 | US$ 0,10 / US$ 0,50 (prompts até 100k; acima US$ 0,50 / US$ 2,50) | US$ 0,01 | US$ 0,05 / US$ 0,25 | US$ 0,018 (só triagem; não dirige filme) | idem |

- **Faixa grátis Gemini (AI Studio):** 3.8 Flash e 3.6 Flash têm faixa grátis ("Free of charge"), mas nela o conteúdo é usado para melhorar os produtos do Google. **Não use com material de cliente nem do Marcos.** 3.1 Pro e 3.5 Flash não apareciam na página de preço do AI Studio em 29/11 (só no Vertex). Gemini 4 Argon: sem faixa grátis.
- **Cache de contexto:** o preço de leitura é 10% da entrada (Gemini 3.1 Pro: US$ 0,20; Claude: 0,1x). Só compensa se o mesmo prefixo grande se repete em vários pedidos; uma direção com material novo a cada vez quase não reaproveita. O cache explícito do 3.1 Pro cobra armazenamento por hora, então não vale para uso esporádico.
- **Batch:** 50% em todos. Serve para direção que pode esperar horas, não para o teste ao vivo com o dono.
- **Teste grátis do Google Cloud:** US$ 300 por 90 dias; desde 16/11/2026 **não cobre mais o Gemini no Vertex** (programscape.com, checado em 27/11, que cita fonte oficial; não abri a página oficial). Ainda cobre os outros serviços.
- **Google for Startups Cloud:** faixa IA até US$ 350 mil em 2 anos (US$ 250 mil ano 1 a 100%, US$ 100 mil ano 2 a 20%), cobre Gemini e Gemma (cloud.google.com/startup/ai e /startup/early-stage, 29/11). Financiadas pedem investimento verificável; faixa "Ecosystem" com US$ 25 mil citada em fórum (discuss.ai.google.dev, 24/11), sem critério oficial lido. Risco: processo de aprovação, pode exigir CNPJ e site.
- **Anthropic:** programa de startups expandido em 6/10/2026 com 1 ano de Claude Team e US$ 1.000 em crédito de API (TechCrunch, 6/10), mas fontes de 11/11 e 16/10 dizem que **o programa não está aceitando novas inscrições**; crédito vale 6 meses e só na API direta (qz.com, 6/10). Até US$ 100 mil via fundo de VC parceiro. Nada a fazer agora para a creat.MTT sem VC.
- **Extra:** o rodapé do Vertex diz que a promoção do Argon vem como "50% de crédito de volta sobre o gasto líquido"; não entendi como aparece na fatura. Ignore.

### 2. Música com licença comercial (checado em 29/11/2026)

| Opção | Preço | Licença comercial | Risco |
|---|---|---|---|
| Google Lyria 3.5 (Gemini API) | US$ 0,08 por música de ~2 min; Lyria 3 Clip US$ 0,04 por 30 s | Google "não reivindica propriedade"; plano pago não treina com seus dados; pode gerar faixa igual ou parecida para outros | Marca d'água SynthID; sem faixa grátis; vi só como Gemini API e prévia no Vertex |
| ElevenLabs Music v2.5 | API US$ 0,15/min, só plano pago (no app, ~900 créditos/min) | Uso comercial em todos os planos, exceto filme, TV, rádio e jogo de estúdio; tabela de licença lista Creator como "indivíduos", empresa pequena = Scale (US$ 299) | **Ler com cuidado se estúdio com cliente cabe no Creator.** Music v1 sai da API em 31/1/2027 (use `music_v2_5`) |
| Stable Audio 3 | Pesos abertos Small, Small SFX, Medium: US$ 0 de licença; app Solo US$ 12/mês | Você é dono da saída; sem limite de download; licença comunitária abaixo de US$ 1 milhão/ano | Só instrumental, sem voz. Precisa de máquina (roda em CPU/Mac M4 em segundos, segundo a fonte) |
| Suno v6 (Pro US$ 10/mês) | 2.500 créditos, **20 downloads por mês** | Pro e Premier atribuem a saída ao usuário; só valem faixas baixadas | **Sem API oficial**; limite de download; processos da Sony e UMG abertos |
| Udio | n/d | **Downloads desligados** desde out/2025 | Não serve |
| MiniMax Music 3.0 | US$ 0,15/faixa | API **fechada para novos clientes** desde 20/8/2026 | Não serve; pesos abertos exigem mostrar "MiniMax-Music3" |
| Mureka V9.5 | preço por faixa **não confirmado** | "uso total e autorização comercial" na API paga | Preço não verificado |

Fontes: teamday.ai (10/11), stork.ai/blog/elevenlabs-music-2026 (1/11, termos de 9/10), stability.ai (9/9). Crédito grátis: ElevenLabs Free = 10.000 créditos (~11 min), **sem uso comercial nem download**; Suno Free: sem download e sem uso comercial. Não há faixa grátis útil comercialmente.

### 3. Transcrição

Não troca. O faster-whisper local custa zero. Referência de comparação: ElevenLabs Scribe v3 = US$ 0,20 por hora de áudio (elevenlabs.io/pricing/api, 29/11). Não pesquisei Whisper API, Deepgram nem AssemblyAI porque nenhuma pode ficar abaixo de zero.

### 4. GPU de render e vídeo por IA

| Item | Valor | Condição | Fonte, data |
|---|---|---|---|
| Modal Starter | US$ 0 + US$ 30/mês de crédito grátis, 3 usuários, 10 GPUs ao mesmo tempo | Cadastro (cartão não confirmado) | modal.com/pricing (snippet), 29/11; devshot.co 17/11 |
| RunPod | Sem crédito grátis. Serverless: RTX 4090 US$ 1,34/h, 48 GB (L40S) US$ 1,89/h, H100 SXM ~US$ 5,9/h. Pod: RTX 4090 US$ 0,34 a 0,89/h | Cobra por segundo | runpod.io, 18/11 e 24/11 |
| fal.ai | Seedance 2.5 e MAGI-2 disponíveis; **crédito grátis para novos usuários não confirmado** | | fal.ai/seedance-2.5, 20/11 |
| Replicate | Preço por GPU-segundo; **sem crédito grátis confirmado** | | checkthat.ai 13/5 (fonte fraca) |
| Higgsfield (assinatura) | Até 75% off terminou em 28/11 00:00 UTC. Secret Plan (20.000 créditos/mês, US$ 258/mês, só anual) também terminou | Plano cobra o preço cheio na renovação | higgsfield.ai/blog/higgsfield-black-friday-2026, 27/11 |
| Higgsfield (pacotes) | Até 50% off, de 100 a 100.000 créditos, valem 90 dias; **exigem assinatura ativa** | Sem data final publicada | idem |
| Higgsfield Market | Até 86% off até 30/11; "Unlimited" só no site, **não em MCP, CLI nem API** | | idem |

Risco Higgsfield: pacote comprado na assinatura do app pode cair na carteira do app (diferente da API, como já anotado em `CLAUDE.md`).

### 5. Novidades de IA de vídeo e áudio nos últimos 30 dias (30/10 a 29/11/2026)

- **Gemini Omni 1.2 Flash** (GA no Google Cloud em 5 a 6/11): geração e **edição** de vídeo de até 15 s, mais barato e com cenas mais estáveis (cloud.google.com/blog, x.com/GoogleAI). Roda no mesmo Vertex do dono, então pode usar o crédito dele. Preço por segundo **não confirmado**; vale um `estimate` antes.
- **Seedance 2.5 (ByteDance)** no fal.ai em 20/11: vídeo nativo de 30 s até 4K, com até 50 referências. Preço **não confirmado**.
- **MAGI-2 (Sand.ai)** em 24 a 25/11: 480 bilhões de parâmetros, 30 s em 1080p com áudio, aceita 20 referências; US$ 0,08 por segundo na API da Sand.ai (recarga ainda desligada) e a Higgsfield já oferece, em média 2,5 créditos por segundo (digintoai.com, 25/11). Qualidade ainda sem teste da casa.
- **LTX-2.5** (pesos abertos) lidera como opção de contar história em código aberto (ltx.io, 8/11); sem custo de licença, precisa de GPU.
- **Música:** Suno v6, ElevenLabs Music v2.5 e Lyria 3.5 saíram em setembro (fora da janela), mas o ranking de blind-test foi atualizado em 10/11 (Suno v6 em 1o, Mureka V9.5 em 3o, Lyria 3.5 em 5o, ElevenLabs em 7o).

## O que NÃO consegui confirmar

- Se Gemini 3.8 Flash está liberado na conta Vertex do dono (a página oficial de preço do Vertex só mostrou 3.1 Pro e 3.5 Flash; a fonte para o 3.8 Flash é o promptfoo e páginas de terceiros).
- Se Lyria 3.5 roda no Vertex (só vi Gemini API; Lyria 3 em prévia no Vertex).
- Se o pacote de créditos ou o Market da Higgsfield valem para a carteira da API.
- Critérios de elegibilidade do Google for Startups para uma empresa sem investimento; a faixa "Ecosystem".
- Preços por segundo de Gemini Omni 1.2 Flash, Seedance 2.5 na fal.ai e crédito grátis de fal.ai e Replicate.
- Preço por faixa do Mureka V9.5.
- Preço de GPU e se pede cartão no cadastro da Modal; só vi o crédito de US$ 30.
- Whisper API, Deepgram e AssemblyAI (não pesquisados).
- Qualidade do 3.8 Flash contra o 3.1 Pro para direção de vídeo: não há comparação direta publicada que eu tenha achado (só 3.8 Flash contra Argon). Precisa do teste do item 2.
- Teste grátis de US$ 300 do Google: fonte secundária citando a oficial; não abri a página oficial.
