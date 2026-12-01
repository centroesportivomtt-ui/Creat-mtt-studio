# Créditos, descontos e ferramentas (registro do Garimpo)

Mantido pelo agente `cacador-de-creditos`. Cada linha tem data da checagem e fonte. Promoção com prazo vem marcada.

## O que mudou desde 29/11 (rodada de 01/12/2026, foco: skill de edição de vídeo)

- A promoção de assinatura da Higgsfield (75% off, até 28/11) e o Market (86% off, até 30/11) **acabaram**. Os pacotes de crédito com até 50% off começaram em 23/11 e a página de 27/11 não trazia data final; **não consegui confirmar hoje se ainda valem** (higgsfield.ai/blog/higgsfield-black-friday-2026, página de 27/11) nem se há oferta de Cyber Monday (nenhuma fonte confirma).
- O preço de lançamento do Gemini 4 Argon acabou em 30/11 (agora US$ 4 / US$ 20): continua "não migrar".
- Gemini 3.8 Flash e 3.6 Flash confirmados na página oficial do AI Studio: US$ 0,75 / US$ 3,75 até 31/12/2026, dobra em 1º/1/2027 (aistudio.google.com/docs/pricing, 01/12). Gemini 3.1 Pro: US$ 2 / US$ 12, sem mudança agendada.
- Adobe Podcast Premium deixou de ser vendido sozinho em 30/08/2026 (vai para o Firefly Pro). A faixa grátis do Enhance Speech continua (1 h por dia).
- Twelve Labs avisa mudança de preço para 4/1/2027 (detalhe não confirmado).

## Rodada de 01/12/2026: ferramentas para a skill de edição de vídeo

Conta de referência: **vídeo de 3 min (180 s) em 9:16**. Preços em US$; câmbio não aplicado. "Estimativa minha" = conta feita por mim em cima de dado de fonte, sem medição real.

### A. Análise de vídeo e emoção

| Opção | Preço oficial | Grátis / desconto e prazo | Limite e risco | Conta para 3 min | Veredito |
|---|---|---|---|---|---|
| **Gemini 3.8 Flash** (Vertex/AI Studio) | Entrada US$ 0,75 por 1M tokens, saída US$ 3,75 até 31/12/2026; de 1º/1/2027 US$ 1,50 / US$ 7,50. Cache US$ 0,075. Batch/Flex metade (US$ 0,375 / US$ 1,875) | Faixa grátis só no AI Studio, **e nela o Google usa o conteúdo**: nunca com material de cliente. No Vertex vale o crédito do dono | Vídeo e áudio entram no mesmo preço de entrada (página oficial). Taxa de tokens: guia do Google diz 263 tokens/s de vídeo e 32/s de áudio (ai.google.dev/gemini-api/docs/tokens, resultado de busca; não abri a página). Liberação do modelo na conta Vertex do dono: não confirmada | ~47 mil tokens de entrada (180 s x 263) + 5 mil de saída = **US$ 0,054** (US$ 0,11 em 2027; Batch US$ 0,03). 1 h de vídeo = ~0,95M tokens = **US$ 0,71** (estimativa minha) | **Recomendo** como olho padrão (emoção, ritmo, onde cortar). Teste lado a lado com o 3.1 Pro |
| **Gemini 3.1 Pro** (Vertex) | US$ 2 / US$ 12; cache US$ 0,20; Batch US$ 1 / US$ 6 | Crédito do dono | Mesma taxa de tokens | 47 mil x 2 + 5 mil x 12 = **US$ 0,155**; 1 h = US$ 1,89 | **Recomendo** só para o corte final ou filme difícil (3x o custo do Flash) |
| Redução de custo no Gemini | Parâmetro de resolução de mídia "baixa": a doc do Gemini 3 lista ~70 tokens por quadro (ai.google.dev/gemini-api/docs/media-resolution, resultado de busca) | Sem prazo | Pode perder detalhe de rosto pequeno | ~95 tokens/s (70 + 25 de áudio) = 17 mil tokens = **US$ 0,013** no 3.8 Flash (estimativa minha) | Usar na primeira passada; alta resolução só nos trechos de close |
| **Twelve Labs** (Marengo busca/indexação + Pegasus análise) | Marengo US$ 0,042/min (US$ 2,50/h) mais US$ 0,09/h de infraestrutura; Pegasus US$ 1,75/h de vídeo (US$ 0,029/min) mais US$ 0,0075 por mil tokens de saída | **Grátis: 10 h de indexação** (plano Free, retenção de 90 dias). Preço novo a partir de **4/1/2027**, detalhe não confirmado | Fonte: twelvelabs.io/pricing e páginas de terceiros (toolradar.com); não consegui abrir a oficial. Vídeo vai para servidor de terceiro | Marengo US$ 0,126 + Pegasus US$ 0,088 = **~US$ 0,21** | **Não recomendo** como padrão: 4x o Gemini 3.8 Flash para a mesma tarefa. Só vale para busca de cena em acervo grande (os 10 h grátis servem de teste) |
| **Hume AI** (emoção na voz e no rosto) | **Hume tirou os preços da página pública**; fala com vendas. Valores em 2 fontes de terceiros (autogpt.net, abr/2026; joinnextdev.com, 11/6/2026): áudio US$ 0,0639/min, vídeo com áudio US$ 0,0828/min; uma terceira (fitgap) diz um terço disso | Créditos grátis: não confirmados | Preço oficial não verificado | Áudio US$ 0,19; vídeo com áudio **US$ 0,25** (por fonte de terceiros) | **Não recomendo** agora: mais caro que o Gemini, preço sem fonte oficial. Reavaliar se o Gemini errar emoção em teste |
| **Modelos abertos de emoção** | emotion2vec+ (base ~90 M de parâmetros): US$ 0 de uso; licença no Hugging Face é "other / model-license", apontando para o FunASR (huggingface.co/emotion2vec) | | **Ler a licença do FunASR antes de uso comercial** (não li). Velocidade em CPU: não achei medição. Modelos abertos de **rosto**: não pesquisei, **não verificado** | US$ 0 de licença mais CPU | **Recomendo só como segundo voto da voz**, depois de ler a licença. Não vale montar antes de o Gemini falhar |

### B. Limpeza de voz

| Opção | Preço oficial | Grátis / prazo | Limite e risco | Conta para 3 min | Veredito |
|---|---|---|---|---|---|
| **DeepFilterNet** (aberto, roda em CPU) | US$ 0; artigo: 0,04 do tempo real em CPU de notebook (DeepFilterNet2, arxiv.org/abs/2205.05474), ou seja ~7 s para 3 min | Sem prazo | Nome da licença não confirmado (artigo diz "open source"); confira no repositório | **US$ 0** | **Recomendo como padrão.** Mantém a regra do dono: limpeza moderada, tom de sala por baixo, sem corte de ruído |
| **ElevenLabs Voice Isolator** | API US$ 0,12/min (elevenlabs.io/pricing/api, 01/12); no app 1.000 créditos/min (help.elevenlabs.io) | Plano Free ~10 min de créditos, sem uso comercial. Crédito do plano Creator do dono zerou em 28/11 e **deveria resetar em 1º/12 (não verifiquei)** | Arquivo de até 1 h ou 500 MB. Isola demais e pode soar "seco": ouvir antes | 3 min = **US$ 0,36** (3.000 créditos) | **Recomendo só para áudio ruim** (vento, rua), depois do DeepFilterNet falhar |
| **Adobe Enhance Speech** | Grátis: 1 h por dia, 30 min por arquivo, 500 MB, só áudio (podcast.adobe.com/en/plans, 01/12). Pago: 4 h por dia, vídeo, em lote; Premium só vendido pelo Firefly Pro desde 30/08/2026 (preço não achei) | Grátis permanente | Faixa grátis: regra de treino e uso comercial **não verificada**; não use com material de cliente até ler | US$ 0 dentro de 1 h por dia | **Recomendo só como comparação manual** do dono (não tem API pública confirmada, então não entra no fluxo automático) |
| **Resemble Enhance** (aberto) | Licença MIT segundo espelho de terceiro (sourceforge.net); confirmar no repositório | | Requisito de GPU e risco de artefato ("restaura" e estende banda, pode soar artificial): **não medi** | US$ 0 de licença mais GPU | **Não recomendo** por enquanto; a regra "voz natural" pesa contra um modelo generativo |

### C. Música com licença comercial

| Opção | Preço oficial | Grátis / desconto | Licença para anúncio e cliente | Conta | Veredito |
|---|---|---|---|---|---|
| **Trilha por código** (já na casa) | US$ 0 | | Própria | US$ 0 | **Manter** como padrão |
| **Lyria 3.5** | US$ 0,08 por música de ~2 min (doc de 29/11) | Sem faixa grátis | Google não reivindica; pode gerar faixa parecida para outros; SynthID | 3 min = **~US$ 0,12** | Recomendo para trilha extra (já recomendado em 29/11) |
| **ElevenLabs Music** | API US$ 0,15/min; "licença comercial nos planos Starter ou acima", **não** no Free nem Pay-as-you-go (elevenlabs.io/pricing/api, 01/12) | Crédito do mês zerado | Dúvida aberta: Creator vale para estúdio com cliente? (ver 29/11) | 3 min = **US$ 0,45** | Só depois da confirmação por escrito do suporte |
| **Epidemic Sound Pro** | US$ 16,99/mês no anual (US$ 203,88/ano); só Pro e Enterprise cobrem **anúncio**; Pro inclui trabalho de cliente freelancer, 3 canais por plataforma; empresa acima de US$ 10 milhões por ano exige Enterprise (epidemicsound.com e guias, 01/12). Creator **não** cobre anúncio | Uma fonte de set/2026 cita 50% off no anual; **vencida ou não, não verificado** | Cobre anúncio e cliente (termos exatos: ler) | US$ 203,88/ano = US$ 17/mês; com 8 vídeos por mês, **US$ 2,12 por vídeo** (estimativa minha) | **Recomendo se o dono quiser faixa feita por humano** em anúncio de cliente. Precisa do "pode" dele |
| **Artlist** | Planos "AI" (músicas geradas): Starter US$ 11,99/mês no anual (US$ 19,99 mensal), Core US$ 23,99, Pro US$ 59,99. Página fala "licença cobre uso comercial" sem citar anúncio pago nem cliente (artlist.io/pricing, 01/12) | "40% off no anual", promoção de fim de ano sem data | Preço do plano de música de acervo **não achei** | n/d | **Não recomendo** sem ler a licença de cliente |
| **Soundstripe Pro** | US$ 19,99/mês no anual, US$ 39,99 mensal (só fontes de terceiros; a página oficial não carregou) | | Pro = freelancer com cliente e anúncio digital (segundo terceiros) | US$ 240/ano | Alternativa à Epidemic; **não verificado em fonte oficial** |
| **Uppbeat** | Preço **não verificado**. Termos: cobrem plataformas online; TV, rádio e cinema exigem licença à parte (uppbeat.io/blog) | Plano grátis existe; limite e uso comercial **não verificados** | Ler a licença antes | n/d | Não entra até ler os termos |
| **Pixabay Music** | Grátis; sem exigir crédito; **a página-resumo não fala de música nem anúncio nem Content ID** (pixabay.com/service/license-summary, 01/12) | | Ler os Termos de Serviço antes de usar em anúncio; sem isso não use em cliente | US$ 0 | **Não recomendo para anúncio de cliente** até a leitura |
| **YouTube Audio Library** | Grátis; licença padrão pensada para vídeos do próprio YouTube (comparativos de terceiros) | | **Não serve para anúncio de cliente nem fora do YouTube** | US$ 0 | Não recomendo |
| Suno, Udio | Sem mudança desde 29/11 (não re-pesquisei): Suno sem API oficial, 20 downloads/mês; Udio com download desligado | | | | Não recomendo |

### D. Render e GPU (vídeo 4K 9:16)

Não achei medição publicada de render 4K vertical com a cadeia da casa. As contas de hora de render abaixo são **estimativas minhas** com premissas declaradas; medir antes de decidir.

| Opção | Preço oficial | Grátis / prazo | Limite | Conta para 3 min | Veredito |
|---|---|---|---|---|---|
| **Modal Starter** | US$ 0 de mensalidade mais **US$ 30/mês grátis de computação**; CPU US$ 0,0000131 por núcleo físico por segundo (US$ 0,047 por núcleo-hora); T4 US$ 0,59/h, L4 US$ 0,80/h, A10 US$ 1,10/h, L40S US$ 1,95/h, A100 80 GB US$ 2,50/h, H100 US$ 3,95/h (modal.com/pricing, 01/12; convertido de preço por segundo) | Crédito mensal sem prazo final. **Crédito de startup**: só para empresa que levantou capital de VC parceiro ou mais de US$ 1 milhão; **a creat.MTT não se enquadra** (modal.com/startups, 01/12) | Cadastro com cartão: **não confirmado** no Starter; o crédito não cobre tokens de modelo | Premissa: 8 núcleos, 0,25x do tempo real: 12 min x 8 = 1,6 núcleo-h = **~US$ 0,08** por vídeo. Os US$ 30 cobrem ~400 vídeos assim. Com L4 em vez de CPU: 0,2 h = US$ 0,16 (se o ffmpeg usar a placa; não verificado) | **Recomendo** (já em 29/11). Não deixar teto acima de US$ 30 sem o "pode" do dono |
| **RunPod** | RTX 4090: US$ 0,34/h Community e US$ 0,69/h Secure; L40S US$ 0,79 a 0,86/h (páginas runpod.io, valores divergem entre páginas; a de 24/11 lista 4090 serverless a US$ 1,34/h) | Sem crédito grátis | Preço oscila; em alta demanda pode faltar | 15 min de 4090 Community = **~US$ 0,09** | Reserva. Não vale conta nova com Modal grátis |
| **Railway GPU** | **Não achei preço de GPU** em nenhuma fonte; só CPU US$ 0,0278 por vCPU-hora e memória US$ 0,0139 por GB-hora (terceiro) | | O plano Pro da casa já está pago | n/d | **Não recomendo** para render: sem preço de GPU, sem prova |

### E. Higgsfield (conferência exigida pela autorização permanente)

| Item | Valor | Estado em 01/12 | Fonte |
|---|---|---|---|
| Assinatura anual (preço de tabela) | Plus 1.200 créditos US$ 45/mês; Ultra 3.000 créditos US$ 90/mês; Ultra 6.000 US$ 162/mês; Ultra 9.000 US$ 220/mês (cobrança anual) | Preço vigente, sem data final | higgsfield.ai/pricing.md, 01/12 |
| Promo "365 Unlimited" (1 ano de gerações ilimitadas nos modelos listados) | | Sem data final publicada; **vale só no site** (não em MCP, CLI nem API) | idem |
| Pacotes de crédito (top-up) | Até 50% off, 100 a 100.000 créditos; exigem assinatura ativa | Começou 23/11; **hoje: não confirmado** | blog de 27/11 |
| Assinatura 75% off, Secret Plan, Market 86% | | **Encerrados** (28/11 e 30/11) | blog de 27/11 |
| Cyber Monday 2026 | | **Nenhuma fonte confirma**; a de 2025 foi anunciada em 1º/12 por 72 h (terceiros, sem consenso) | busca de 01/12 |

Regra do dono: antes de cada geração, `POST /estimate/<modelo>` (grátis) e usar o modelo bom com desconto na API. **Não comprar pacote** sem confirmar no console da API que o desconto cai na carteira da API.

### Conta da pipeline de análise e acabamento de um vídeo de 3 min (primeira versão)

| Etapa | Escolha | Custo |
|---|---|---|
| Transcrição | faster-whisper local | US$ 0 |
| Olho e emoção | Gemini 3.8 Flash, resolução baixa, depois alta nos close (Vertex) | ~US$ 0,01 a 0,05 |
| Voz | DeepFilterNet em CPU | US$ 0 |
| Música | Trilha por código (ou Lyria 3.5) | US$ 0 (ou ~US$ 0,12) |
| Render | Modal Starter, CPU | ~US$ 0,08 (estimativa minha; dentro dos US$ 30 grátis) |
| **Total** | | **~US$ 0,10 a 0,25 por vídeo** |
| Se trocar o olho por Twelve Labs | | + US$ 0,16 |
| Se trocar a voz por Voice Isolator em todo vídeo | | + US$ 0,36 |

## Fazer agora (rodada de 01/12/2026, em ordem)

1. **Sem "pode" do dono, já dá para fazer (custo zero):** montar a skill de edição com Gemini 3.8 Flash no Vertex (mesmo crédito), DeepFilterNet para a voz e trilha por código. Antes, o time confirma se `gemini-3.8-flash` aparece no Model Garden da conta e roda o teste lado a lado com o 3.1 Pro no material do Bastidor. Tem pressa: o preço do 3.8 Flash dobra em **1º/1/2027** (ainda fica em US$ 0,11 por vídeo analisado).
2. **Precisa do "pode" do dono (gasto ou cadastro):** (a) abrir a Modal Starter (US$ 30 grátis por mês, sem mensalidade; ele se cadastra) e travar o teto em US$ 30; (b) decidir entre Epidemic Sound Pro (US$ 203,88 por ano, só se quiser faixa feita por humano em anúncio de cliente) e ficar com trilha por código mais Lyria; (c) qualquer pacote de crédito Higgsfield, só depois de confirmar o desconto no console da API.
3. **Ler antes de usar:** licença do emotion2vec+ (FunASR) e do DeepFilterNet; Termos do Pixabay para anúncio; termos do plano grátis do Adobe Enhance Speech. Eu não li esses textos.
4. **Não fazer:** Twelve Labs ou Hume como padrão (4 a 5x o custo do Gemini sem ganho provado); Voice Isolator em todo vídeo; Railway para GPU; YouTube Audio Library e Pixabay em anúncio de cliente.

## Rodada anterior (29/11/2026): "Fazer agora"

Estado hoje: o item 1 (Higgsfield) tinha prazo de 30/11 para o Market, que acabou. O aviso "Gemini 4 Argon acaba amanhã" já passou: de 1º/12 o preço é US$ 4 / US$ 20. Os demais itens continuam abertos.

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

### Não confirmado na rodada de 01/12/2026

- Se `gemini-3.8-flash` está liberado no Vertex da conta do dono; página de preço do Vertex veio truncada, os preços do 3.8 e do 3.1 Pro vêm do AI Studio.
- Tokens por segundo de vídeo nos modelos 3.x (guia diz 263/s; doc de resolução diz ~70 por quadro no Gemini 3; não abri as páginas).
- Preço oficial atual da Twelve Labs e o detalhe da mudança de 4/1/2027; preço oficial do Hume e créditos grátis.
- Licença do emotion2vec+ (FunASR) e nome da licença do DeepFilterNet; modelos abertos de emoção no rosto (não pesquisados); velocidade em CPU do emotion2vec.
- Uso comercial e treino de dados na faixa grátis do Adobe Enhance Speech; preço do Firefly Pro.
- Preços oficiais de Uppbeat, Soundstripe (página não carregou), plano de acervo da Artlist e desconto atual da Epidemic; música do Pixabay em anúncio.
- Se o crédito do ElevenLabs Creator resetou em 1º/12; se o Starter da Modal pede cartão; se o ffmpeg usa GPU na Modal; preço de GPU da Railway.
- Se o pacote de crédito Higgsfield ainda está com desconto hoje e se vale na carteira da API; qualquer oferta de Cyber Monday.
- Tempo real de render 4K 9:16 da cadeia da casa (as contas de render são estimativa minha).
