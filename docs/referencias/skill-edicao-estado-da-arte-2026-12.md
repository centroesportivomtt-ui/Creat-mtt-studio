# Skill de edição de vídeo: estado da arte (pesquisa de 01/12/2026)

Autor: Radar (pesquisador). Escopo: o que a skill `edicao-de-video` e o editor (`projetos/editor-creat`) deveriam adotar, com fonte e data. Nada foi instalado, nenhuma conta criada, nenhum gasto feito.

Como ler a confiança: **[lido]** = abri a página/README/licença na fonte em 01/12/2026. **[snippet]** = só vi o trecho do buscador. **[vendor]** = número que o próprio fabricante mede sobre o produto dele (viés). **[não verificado]** = sem fonte; vale como hipótese.

## Resposta curta

1. A camada emocional que falta custa quase nada: o Gemini que o editor já usa (`visao_vertex.py`) entende fala e rosto no nível do melhor serviço especializado em teste do próprio fabricante deste (Hume), e a Hume só abre acesso por contato, sem preço público. Caminho: vocabulário de afeto fixo no Gemini + prosódia medida em numpy + risada por YAMNet, tudo validado contra rótulos do Marcos.
2. O editor já é, na arquitetura, o que o HyperFrames (Apache-2.0) vende: Chromium, GSAP, quadro a quadro. O ganho é minerar o catálogo de cerca de 450 blocos dele (legenda cinética, transições), não trocar de motor. Remotion fica fora: licença paga acima de 3 pessoas.
3. O que o mercado chama de "retenção" tem pouca fonte primária. Só dá para sustentar: sinais de ranking citados pelo chefe do Instagram (tempo de visualização, curtidas e envios por alcance), a métrica "viewed vs swiped away" do YouTube Studio e "legenda aumentou tempo de visualização em 12%" (Facebook, 2016). Os números de "perde 60% nos 3 primeiros segundos" são de blogs sem fonte.
4. Descartar por licença: madmom (modelos CC BY-NC-SA), openSMILE (uso comercial proibido na versão aberta), Demucs como dependência (repositório arquivado, licença dos pesos "não clara").
5. Antes de qualquer gasto: nenhuma das comparações de emoção foi feita em português falado espontâneo, vídeo vertical de celular e gíria baiana. O único jeito honesto de escolher é um teste de 30 trechos rotulados pelo Marcos.

## 0. O que já temos (não repetir)

Lido no repositório em 01/12/2026:

| Função | Onde está | Observação |
|---|---|---|
| Transcrição pt-BR com tempo | `etapas/escuta.py`, faster-whisper (small na ingestão, large-v3 na escuta fina) | MIT |
| Visão por cena | `provedores/visao_vertex.py`, Gemini, 1 quadro a cada ~6 s, janelas de 6 min | O JSON já tem campos `emocao` e `tipo: emocao`, mas sem vocabulário controlado nem áudio |
| Batida, compasso, virada da música | `musica.py`, `etapas/montagem/trilha.py` (estica na batida) | Implementação própria, sem librosa nem madmom |
| Cor por ambiente, pele protegida | `etapas/cor.py` (looks, LUT 1D, exporta .cube) | |
| HDR do iPhone para SDR | `etapas/ingest.py` linha 144: cadeia zscale + tonemap hable | É a mesma receita publicada (ffmpeg-micro.com, 04/09/2026 [snippet]) |
| Limpeza de voz | `etapas/montagem/dfn3.py`, DeepFilterNet3 ONNX | Já decidido em 21/11 (stack-ferramentas) |
| Recorte de pessoa | Robust Video Matting (GPL-3.0, só servidor) | |
| Render na nuvem | `provedores/render_modal.py`, `render_cpu.py` | Já existe caminho para GPU sob demanda |
| Ducking e loudness | `mix.py` | |

O que não existe: interpretação emocional por trecho; detecção de risada; link entre pico de fala e pico de música; pele tratada em movimento; reenquadramento automático de vídeo horizontal.

## 1. Skills, plugins e servidores MCP que editam vídeo

| Opção | O que é | Licença | Manutenção / tração | Veredito |
|---|---|---|---|---|
| **HyperFrames (HeyGen)** | HTML + CSS + JS para MP4, determinístico, CLI, 9 skills, registro com cerca de 450 blocos (transições, overlays, títulos, tipografia cinética, legendas, gráficos, 3D, câmera) | Apache-2.0, "sem taxa por render nem limite comercial" [lido: github.com/heygen-com/hyperframes] | App Studio com plano grátis; Pro US$ 25/mês (modelos de geração, não necessário). Um agregador de terceiros mostra ★ 92,5k (agentskillshub.top, 01/12/2026 [não verificado]) | **Melhor fonte de blocos.** Mesma arquitetura do nosso editor (Chrome headless + FFmpeg). Copiar blocos como código editável, com aviso de licença |
| **Remotion** | Vídeo em React, renderização Chrome + FFmpeg | Licença da Remotion: grátis para indivíduos e empresas de até 3 pessoas, sem diferença de função; acima disso US$ 25/mês por pessoa que faça vídeo (Creators) ou US$ 0,01 por render com mínimo de US$ 100/mês (Automators) [lido: remotion.dev/docs/license/faq, 27/11/2026; valores de Automators: claude-motion.com, 11/10/2026, snippet] | Skills oficiais (`npx skills add remotion-dev/skills`) | **Não adotar.** A creat.MTT hoje cabe nos 3, mas o limite trava crescimento e não traz nada que o HyperFrames e o editor próprio não tenham |
| **ffmpeg-skill (kajisho5)** | 42 ferramentas FFmpeg locais (legenda `--animate pop --karaoke`, silêncio, loudness, reenquadrar 9:16, página de revisão com zona segura da plataforma), "sem nuvem, só biblioteca padrão do Python" | MIT [lido: README; licença e ★ 4.400 pela lista do ChatCut, 04/11/2026, que é concorrente e autor da lista] | Lançamentos "várias vezes por semana" [lido] | **Ler, não instalar.** Roubar ideias: página de revisão com moldura de celular e zona segura; verificação automática da própria saída. Instalação passa pela `find-skills` |
| **video-use (browser-use)** | Corta vícios e ar morto, cor automática, fade de 30 ms em cada corte, legenda, animações via HyperFrames/Remotion, autoavaliação de cada corte | MIT [lido] | 23 commits [lido]; depende de chave ElevenLabs Scribe | Padrão de processo útil (inventário, estratégia, OK, render, autoavaliação). O nosso `ingerir.py` + Whisper já cobre a entrada |
| **EditAtlas/skills** | Skills de som (`beat_grid.py`, `moments.py`), corte de fala, análise de vídeo-referência plano a plano | Apache-2.0 [lido] | ★ 53, "4 dias atrás" [lido] | Pequeno, mas o desenho "um passo da edição por skill, com medição" é bom. Candidata a `estudar-referencia` |
| Prateekiiitg56/video-editing-skills | 17 "estilos" (reel, cinema, velocity), beat sync, 14 scripts | MIT [lido] | **0 estrelas, 0 forks** [lido] | Recém-nascida, sem prova. Só ler |
| Vibe-Editing-Agent-Skill (alexey1312) | Lista de decisão de corte (EDL) aprovada, corte quadro exato, legenda reajustada | MIT [lido] | ★ 1 [lido] | Ignorar |
| gl-transitions (skill própria) | Coleção aberta de transições GLSL, com skill para agentes | MIT, duas em BSD [lido] | Padrão da indústria aberta | **Adotar** (item 6) |
| DaVinci Resolve Studio 21.1 | Integração oficial com Claude e Claude Code anunciada pela Blackmagic em 08/09/2026 | Studio US$ 295 uma vez (ChatCut, 04/11/2026 [snippet]) | Oficial | Só se algum dia houver edição humana em Resolve. Não serve ao fluxo na nuvem sem interface |
| Premiere Pro (pontes da comunidade) | Controlam a linha do tempo por painel | MIT, ★ 810 e ★ 480 (ChatCut, 04/11/2026 [snippet]) | Podem quebrar a cada atualização da Adobe | Fora: exige Premiere aberto na máquina; vai contra a regra "nada no computador do Marcos" |

Já conectados nesta sessão (existem como ferramentas; **não chamei nenhuma, custo e qualidade não verificados**): Picsart (`picsart_media_reframe_video`, `track_motion`, `analyze_audio`, `describe_video`), Higgsfield (`upscale_video`, `separate_stems`, `video_analysis_create`, `virality_predictor`, `reframe`), Adobe (`video_create_quick_cut`, `video_resize`). A pergunta aberta é se algum faz melhor que o nosso código; só um teste A/B com crédito autorizado responde.

Conclusão da categoria: não existe skill pública que traga sensibilidade emocional ou "pulo do gato". Todas as vistas fazem corte, legenda e organização. O diferencial da creat.MTT segue sendo o que o editor já tem mais o que vem no item 2.

## 2. Interpretação emocional (o coração do "ultra criativo")

### 2.1 O que cada opção entrega

| Opção | O que detecta | Custo por hora de vídeo | Licença / acesso | Evidência de precisão | Português e vídeo vertical |
|---|---|---|---|---|---|
| **Gemini 3.8 Flash (vídeo ou quadros + áudio)** | Rótulo livre ou de vocabulário fixo: emoção, energia, humor, tom; também descreve a cena | Vídeo = 263 tokens por segundo [lido: ai.google.dev tokens, snippet] = 946.800 tokens por hora. A US$ 0,75 por milhão até 31/12/2026 dá cerca de **US$ 0,71 por hora**; a partir de 01/01/2027 (US$ 1,50) cerca de **US$ 1,42**; lote (Batch) pela metade [lido: ai.google.dev/gemini-api/docs/pricing, 01/12/2026]. Saída é à parte. O editor já manda só 1 quadro a cada 6 s, então custa menos | API paga, dados não usados para treino no nível pago [lido] | Na bateria da Hume (vendor): voz AUC 73,0 contra 77,1 da Hume; rosto 68,0 (3.8 Flash) e 71,3 (3.5 Flash) contra 76,9. Em **avaliação humana interna da Hume, 16 idiomas**, voz: Hume 58,9 contra Gemini 59,6, ou seja, empate [lido: hume.ai/blog, 06/10/2026] | Português: 1 conjunto de dados na bateria, Gemini 83,9 contra Hume 85,3 (vendor). Nenhum teste em vídeo vertical de celular |
| **Gemini 3.5 Flash-Lite** | O mesmo, mais raso | US$ 0,30 por milhão de entrada = cerca de **US$ 0,28 por hora** [lido, 01/12/2026] | Idem | Sem benchmark de emoção achado [não verificado] | Idem |
| **Hume Expression API** | Voz: 414 tags (23 emoções-base e 391 finas, inclui "nervous laughter"); rosto: 48 categorias e 27 descrições visíveis (Smile, Frown, Jaw drop); 190 descritores de voz | **Sem preço público.** Documentação de cobrança só diz "por segundo de mídia, mínimo de 10 s por execução" [lido: dev.hume.ai/.../billing.md]. Números de blogs (US$ 0,0828 por minuto de vídeo com áudio; US$ 0,0276 por outro) são contraditórios e anteriores ao relançamento [snippet, não verificado] | **Lançamento limitado desde 06/10/2026, acesso por contato**; "processamento em lote chega em breve"; rosto exige mandar quadros JPEG (3 por segundo, 2 rostos por imagem) [lido: hume.ai/blog e dev.hume.ai/.../limits.md]. A API de voz EVI/Octave foi encerrada em 13/11/2026 (cozzo.io, exploreai.directory, snippet) | Só números da própria Hume (AUC por ranking, não acerto de rótulo): voz 77,1; rosto 76,9 em rostos **sintéticos** (EmoNet-Face HQ) [vendor] | Voz: lista português entre 16 idiomas; 1 conjunto avaliado [vendor]. Sem teste vertical |
| **TwelveLabs Pegasus 1.6 / Marengo 3.x** | Entende cena e fala, busca semântica; **não prometem rótulo emocional** | Pegasus 1.6: US$ 1,75 por hora de vídeo + saída US$ 7,50 por milhão de tokens; Marengo (indexação) US$ 2,50 por hora [snippet: twelvelabs.io/list-price e toolradar.com, 20/11/2026] | API paga | Sem benchmark de emoção achado. Pegasus: 12 idiomas (twelvelabs.io/pegasus, snippet); inclusão do português **não verificada**; Marengo 3.0: 36 idiomas para busca (docs, 14/10/2025, snippet) | Não vale como camada emocional; valeria como busca de "momento" em arquivo enorme |
| **emotion2vec+ large (aberto)** | Voz, 9 classes: raiva, nojo, medo, alegria, neutro, outro, tristeza, surpresa, desconhecido; 300 milhões de parâmetros, 42.526 h de ajuste | US$ 0 (rodar na CPU; tempo **não medido**) | Código no GitHub; a ficha do modelo base diz `license: other` e aponta para a licença de modelo do FunASR [lido: HF, 15/05/2024]; **ler MODEL_LICENSE antes de produção** | Artigo ACL 2024; alegação de vantagem entre idiomas questionada em artigo de reexame (openreview, snippet, sem português nos cinco corpora) | Treino majoritariamente chinês e inglês; sem prova em pt-BR espontâneo |
| **wav2vec2 XLS-R pt-BR (alefiury)** | Voz, **3 classes**: neutro, não neutro feminino, não neutro masculino. Ou seja, mede "tem emoção ou não", não alegria contra tristeza | US$ 0 | Licença **não aparece** na ficha lida [não verificado] | 1º lugar na trilha de emoção do SE&R 2022; acerto 0,909 e F1 macro 0,819 no conjunto CORAA SER [lido: HF] | **Único modelo aberto achado treinado em português espontâneo.** Útil como medidor de energia emocional da fala |
| **HSEmotion / EmotiEffLib (aberto)** | Rosto, 8 expressões básicas + valência/ativação; EfficientNet-B0 | US$ 0 | Código Apache-2.0 [lido: GitHub e HF]. Os pesos foram ajustados em AffectNet, cujo termo costuma ser só pesquisa: **não verificado** | Perde para a Hume nas 6 emoções em comum, 70,9 contra 81,1 (vendor) | Treinado em fotos; vídeo vertical e luz de mercado sem teste |
| **ElevenLabs Scribe v2** | Transcrição com tempo por palavra, falantes e **eventos de áudio: risada, aplauso, suspiro** (`(laughter)`) | **US$ 0,20 por hora** em lote, US$ 0,22 em tempo real, desde 17/11/2026 [lido: elevenlabs.io/docs/changelog/2026/11/17] | API paga, chave nova | "Menos de 5% de erro de palavra em 36 idiomas" é número do fabricante (vendor, 31/07/2026) | Português entra no grupo de 36 idiomas, mas **sem teste nosso em baiano** |
| **YAMNet (Google)** | 521 classes de som, inclui Laughter, Giggle, Belly laugh, Chuckle | US$ 0, modelo leve (3,7 milhões de pesos) | Código Apache-2.0 [lido: cabeçalho do yamnet.py]; licença dos pesos separada **não verificada** | Treinado em AudioSet (clipes do YouTube); sem medida em fala de loja ou palco | Independe do idioma (som, não palavra) |
| openSMILE (eGeMAPS) | Características de voz de pesquisa | US$ 0 | **Proibido uso comercial na versão aberta**; exige licença da audEERING [lido: audeering.github.io/opensmile/about.html] | n/a | **Descartar** |

### 2.2 Prosódia (energia, tensão, ritmo, pausas), grátis e determinística

Não precisa de modelo. Com numpy/scipy, que o editor já usa (`mix.py`, `falante.py`), medir por janela de 0,5 s: nível RMS em dB (energia), variação de afinação por autocorrelação ou pyin (entonação viva contra monótona), palavras por minuto a partir dos tempos do Whisper, duração e posição das pausas, e "pico de ênfase" (RMS acima do percentil 90 da própria fala, para valer por pessoa e por microfone). Não achei estudo que dê limiar universal; os limiares têm de ser calibrados nos 30 trechos rotulados (item 2.4). A biblioteca librosa não está no editor; não confirmei a licença dela nesta rodada [não verificado]; scipy dispensa a dependência.

### 2.3 Desenho recomendado (mantém o que já funciona)

1. **Camada A, medida (US$ 0):** prosódia acima + YAMNet para risada + sorriso medido por pontos do rosto (MediaPipe, Apache-2.0 segundo o README do LocalCutVideo, [snippet]; a licença do pacote não foi relida) em vez de classificador de emoção. Sorriso e risada são os dois sinais que mais pesam na edição e os mais mensuráveis.
2. **Camada B, semântica (Gemini, já integrado):** trocar `emocao: ""` livre por vocabulário fechado (alegria, humor, orgulho, tensão, calma, urgência, tristeza) mais três números (energia 1 a 5, tom de anúncio sim/não, "momento que o espectador conta a um amigo" 1 a 5), e **mandar também o áudio do trecho** (32 tokens por segundo = 115.200 por hora, sem custo de preço comprovado nesta leitura, [snippet]) para o Gemini ouvir o tom e não só ler a transcrição. A Hume reconhece que o Gemini 3.8 Flash empata com ela em avaliação humana de voz (06/10/2026).
3. **Camada C, só como teste:** emotion2vec+ e alefiury locais como terceiro voto; Hume só se o acesso for liberado e o preço, publicado.
4. **Regra de honestidade:** a emoção entra no roteiro de corte como **hipótese com confiança**, nunca como fato para o cliente. Onde A e B discordam, vale o rótulo do Marcos.

### 2.4 O teste que decide (custo: horas do Marcos, ~US$ 1)

30 trechos de 5 a 10 s de gravações reais verticais (risada, fala empolgada, fala cansada, tensão, anúncio), rotulados pelo Marcos em 5 minutos. Rodar A, B (Gemini 3.8 Flash e 3.5 Flash-Lite), C. Medir concordância por rótulo. Quem não passar de 70% de concordância com o Marcos não entra. Não existe benchmark público de pt-BR espontâneo em vídeo vertical de celular; qualquer afirmação de "melhor em português" que alguém trouxer sem esse teste é modismo.

Observação legal [não verificado, levar à Muralha]: voz e rosto de funcionários e clientes são dado pessoal (LGPD); inferir emoção deles pede cuidado extra quando o resultado vai ao cliente.

## 3. Ritmo e música

| Opção | Função | Licença | Custo | Veredito |
|---|---|---|---|---|
| **Beat This! (CPJKU)** | Batida e tempo forte (compasso) sem pós-processamento DBN | **Código e pesos MIT**; aviso do autor: parte dos arquivos de treino tem direitos autorais ou CC limitada, "cabe ao usuário avaliar" [lido: github.com/CPJKU/beat_this, ★ 505, 01/12/2026] | US$ 0 | Melhor candidata a substituir ou conferir o `musica.py` **se** ele errar a grade em alguma trilha. Medir antes: hoje o `musica.py` casa batida e estica na batida, e funcionou |
| madmom | Batida clássica (RNN + DBN) | Código BSD, mas **modelos CC BY-NC-SA 4.0: uso não comercial** [lido: madmom_models/LICENSE] | US$ 0 | **Descartar** para entrega comercial |
| librosa `beat_track` | Batida clássica por energia | Licença não relida [não verificado] | US$ 0 | Pior que modelo neural em música com voz; não adotar só por isso |
| Demucs (htdemucs) | Separar voz e música | Código MIT; **"a licença dos pesos não é clara"** (README); repositório arquivado em 01/01/2025 (arXiv MSST, snippet) | US$ 0 | Não precisamos separar voz de gravação nossa; para trilha licenciada há `separate_stems` do Higgsfield (custo **não verificado**) |
| Ducking | Voz sempre à frente | `sidechaincompress` do ffmpeg, já na skill | US$ 0 | Manter |

**Pico da fala com pico da música** (ideia nova, ninguém entrega pronta): marcar os picos de ênfase da fala (item 2.2) e os tempos fortes da música (Beat This! ou `musica.py`), e deslocar o corte ou o zoom até o tempo forte mais próximo dentro de ±150 ms (limite de percepção que **não verifiquei em fonte**; testar). O `musica.py` já calcula a "virada" da música; falta ligar à fala.

Música com licença (fatos para o roteiro):
- **Meta Sound Collection**: mais de 14.000 faixas e sons "royalty-free e seguras para Reels e Stories" [lido: facebook.com/business/help/402084904469945]; segundo um comentário de terceiros (lilachbullock.com, 25/10/2026 [snippet]) a licença cobre uso comercial **só dentro dos produtos da Meta**.
- Conta de empresa em geral **não pode usar a música comercial popular** do Instagram (mubert.com, 2022, antigo [snippet]; reconfirmar na Central de Ajuda). Implicação: o "áudio em alta" do Reel não serve para anúncio da creat.MTT.
- Geração: Lyria 3.5 a US$ 0,08 por faixa (já no `stack-ferramentas`, 09/11/2026); ElevenLabs Music. Nenhum teste de qualidade lido.

## 4. Imagem premium

| Função | Melhor escolha | Alternativa | Custo / licença | Integra ao editor | Risco |
|---|---|---|---|---|---|
| **Estabilização** | Manter a medida por plano + ffmpeg (já existe). **Testar Gyroflow em CLI** nos 5 planos mais trêmulos | `vidstab` (ffmpeg, dois passes, GPL) | Gyroflow GPL-3.0 [lido], uso interno no servidor sem distribuir o programa = sem obrigação de publicar. US$ 0 | Chamar `Gyroflow arquivo.mp4 --optical-correction 100` como processo separado; documentação diz que "arquivos sem dado de movimento têm todo o movimento medido do vídeo" e que tem `--no-gpu-decoding` (docs.gyroflow.xyz, 24/10/2026 [lido]) | **Não confirmei se roda sem GPU em container Linux**; a documentação mostra seleção de GPU para renderizar. Medir tempo e borda antes de decidir |
| **Cor / look** | Manter `cor.py` + exportar .cube | LUTs prontas | US$ 0; LUT paga só se a licença permitir uso em vídeo de cliente | `cor.py` já exporta .cube | Evitar LUT "baixada de qualquer lugar": ler licença de cada uma |
| **HDR do celular** | Já resolvido no `ingest.py` | | | | Exige ffmpeg com zimg (checar a cada imagem de container) |
| **Pele** | **Construir**: separação de frequências com máscara de pele (a máscara de pele do `cor.py` já existe), força 30 a 40%, filtro guiado ou bilateral só na faixa de baixa frequência, mesma máscara quadro a quadro | VanityFilter (produto, máscara de pele automática para até 5 rostos, vendor, 14/11/2026 [snippet]); Boris FX Continuum Face ML (plugin de edição, não roda em servidor) | US$ 0 contra pago não verificado | Passo opcional na montagem com `--pele 0.35` | **Não achei ferramenta aberta madura para vídeo** (só pesquisa: VRetouchEr, CVPR 2024, licença não verificada). Pele "de plástico" é o erro clássico: teste cego com o Marcos |
| **Aumentar resolução** | **Quase nunca precisa**: fonte 4K HEVC virando 1080x1920 permite zoom de 2x sem perda (a conta é geométrica). Zoom é "pulo do gato" gratuito | Real-ESRGAN na GPU; Higgsfield `upscale_video` | Modal T4 US$ 0,000164 por segundo (cerca de US$ 0,59 por hora) e L4 US$ 0,000222 por segundo (cerca de US$ 0,80 por hora) [snippet: modal.com/pricing citada em modal.com/resources]; um teste de terceiro mediu 0,65 quadro por segundo em modelo de vídeo "rápido" na GPU, 8 minutos para 10 s de clipe (linuxgpu.eu, 06/11/2026 [snippet]) | Só em arquivo antigo ou zoom acima de 2x, via `render_modal.py` | Caro em tempo; risco de redesenhar rostos |
| **Desfoque de fundo** | Robust Video Matting (já em uso) | MediaPipe segmentação (Apache-2.0, [não verificado agora]) | RVM é GPL-3.0: só servidor | Já integrado | Troca só se o editor virar produto distribuído |
| **Reenquadrar horizontal para vertical** | MediaPipe com seguimento de rosto (AutoFlip do Google, 2020) mais Gemini marcando o rosto de quem fala | Picsart `reframe_video`; vários repositórios abertos de 9:16 (OpenShorts, AutoFrame com identificação de quem fala por LR-ASD [snippet]) | US$ 0 | A maior parte do material já nasce vertical; só entra para material de câmera horizontal | Qualidade dos repositórios abertos **não testada** |
| **Cinematic look** | O pacote já presente: cor por ambiente, grão leve, zoom, desfoque de profundidade com RVM | | | | "Look de cinema" sem câmera de cinema é cor + ritmo + som; não existe botão |

## 5. Voz: limpeza sem artefato

| Opção | Tipo | Licença / custo | Evidência | Risco |
|---|---|---|---|---|
| **DeepFilterNet3 (ONNX, já em uso)** | Máscara espectral não generativa, 48 kHz | MIT / Apache-2.0 [lido: audo.ai, 18/11/2026; já no estudo de 21/11] | Em teste do **audo.ai (concorrente, vendor)** liderou levemente numa métrica sem referência a 48 kHz, mas a taxa de erro de palavra subiu 0,9 ponto (não limpou a ponto de ajudar a transcrição); em sala com eco não resolve | Sala reverberante e microfone ruim |
| Adobe Podcast Enhance Speech | Generativo | Pago (Firefly Pro US$ 19,99 por mês para vídeo, com teto de 2 h e 1 GB, segundo o audo.ai, **vendor, não confirmado**) | No mesmo teste, taxa de erro de palavra ficou "estável" (17,1%, +0,1 ponto) em vez de melhorar [vendor] | Reescreve a voz: pode soar "outra pessoa"; sem API clara |
| Resemble Enhance | Generativo (reconstrói detalhe que não existia) | Já descartado em 21/11 por exigir torch 2.1.1 fixo | forgepc.co.uk, 01/12/2026 [snippet] confirma que "tenta deixar a voz mais cheia" | Pode inventar sons; alucinação em fala curta |
| ElevenLabs Voice Isolator | Isolamento | Pago; teto de 500 MB e 1 h, devolve só áudio (audo.ai, vendor) | | Não confirmado |
| RNNoise `arnndn` (ffmpeg) | Reserva | Grátis | | Mais fraco que DFN3 |

Veredito: **manter DFN3** com medidor DNSMOS (já decidido) e a regra do Marcos "tom de sala constante, sem corte de ruído entre trechos". Os benchmarks que comparam com a Adobe são de uma empresa que vende produto concorrente; ninguém independente foi achado. Para reverberação, o caminho é microfone melhor na gravação, não modelo.

## 6. Motion, tipografia, transições

| Item | Melhor escolha | Por quê | Licença / custo | Como integra | Risco |
|---|---|---|---|---|---|
| Motor de animação | **GSAP (já em uso)** | "100% grátis para todos, todos os plugins inclusive SplitText e MorphSVG, uso comercial" [lido: gsap.com/pricing e gsap.com/community/standard-license, ©2026; Webflow anunciou em 30/04/2025] | Grátis, Standard "No Charge" License | Já no kit | A licença proíbe usar o GSAP para **construir uma ferramenta em que outras pessoas criam animações visuais** (fórum oficial, 22/09/2026 [snippet]). Se o editor virar produto para terceiros, reler |
| Blocos de legenda cinética, títulos, transições | **Catálogo HyperFrames** (cerca de 450 blocos, `npx hyperframes add ...`) | Código HTML/CSS/JS editável que roda no mesmo Chrome do editor | Apache-2.0 [lido] | Copiar o bloco para `packages/kit` com cabeçalho de licença e aviso | Qualidade desigual; revisão visual de cada bloco |
| Transições | **gl-transitions** (GLSL) | Roda direto em WebGL no Chromium/Three.js do editor; a coleção é aberta e mantém um skill para agentes | MIT, duas em BSD [lido: LICENSE e README] | Shader de transição entre dois quadros no render | Dar crédito do autor de cada uma |
| Transições em ffmpeg | `xfade` (nativo) + xfade-easing | Sem Chrome, para casos simples | Nativo / ver repositório | Já disponível | Menos variedade |
| Lottie | Só para ícones animados | Licença da biblioteca **não verificada** | | Não é prioridade | |
| Fontes | **Google Fonts**: "todas são de código aberto, grátis e podem ser usadas comercialmente, inclusive em logotipos, impressão, sites e apps" [lido: developers.google.com/fonts/faq]; licença mais comum é a SIL OFL 1.1, algumas Apache 2.0 e uma Ubuntu | Cinema e anúncio: condensadas pesadas para impacto (Anton, Bebas Neue, League Gothic, Oswald), serifas de título editorial (Playfair Display, Fraunces, Cormorant Garamond), geométricas para apoio (Montserrat, Inter). O README do EditAtlas confirma Montserrat, Inter, Playfair Display e Caveat como OFL [lido]. Os demais nomes **conferir família a família** (`OFL.txt` no pacote) | Grátis | Embutir o arquivo da fonte no kit, nunca carregar de CDN no render | Não vender o arquivo da fonte sozinho (condição da OFL) |

Padrões de legenda que mais retêm: **não achei estudo controlado** (A/B de legenda animada contra estática). O que existe: legenda sobe o tempo de visualização em 12% em anúncio de vídeo do Facebook (testes internos do Facebook de 2016, citados pela Kantar em 2017 [lido: kantar.com]; **mais de 1 ano, sinalizo**) e a ideia de que 85% do vídeo do Facebook rodava sem som (Digiday, 2016, citada por Kapwing e Rev, [snippet], também antiga). Palavra a palavra com 1 a 3 palavras, como já está na skill, é prática de mercado, **não achado de pesquisa**. Tratar como hipótese a medir nos próprios anúncios.

## 7. Retenção: o que a pesquisa pública realmente diz

| Afirmação | Fonte | Confiança |
|---|---|---|
| Os três sinais que o chefe do Instagram, Adam Mosseri, nomeia para ranquear Reels: **tempo de visualização, curtidas por alcance e envios por alcance**; envio pesa mais para não seguidores, curtida para seguidores | Mosseri, 21/01/2025 e outra declaração de 26/10 (ano não confirmado), reunidas por getkeyframes.com (03/11/2026) e buffer.com (26/11/2026) [snippet] | Média: fonte primária é a fala dele, não lida direto |
| O YouTube Studio mede nos Shorts "Viewed vs swiped away", ou seja, quantos ficaram em vez de passar | Vários guias (viewmade.com 17/10/2026, hookspring.com), citando a ajuda do YouTube [snippet]; **ajuda oficial não aberta** | Média |
| "Perde 60% nos 3 primeiros segundos", "71% decide em 3 s" | blogs de agência (terramarketgroup.com, 7 dias atrás; grow-it.se, 12/09/2026). A própria página da Fastlane (03/09/2026 [snippet]) diz que "o número de retenção do gancho que ninguém consegue fonte" | **Baixa: modismo** |
| Alvo de retenção acima de 60% (Shorts, TikTok) e 55% (Reels) em vídeos de até 15 s | blog.mean.ceo, 23/10/2026 [snippet], sem metodologia | Baixa |
| Gancho em 2 a 3 segundos | Dizem TikTok For Business ("Creative Codes", ads.tiktok.com), Mosseri e Hootsuite (15/07/2026) | Média como prática; **sem número que se possa citar** |
| Legenda aumenta tempo de visualização em 12% | Facebook/Kantar 2016 e 2017 | Antiga, mas é a única medida direta achada |

Consequência para a skill: a regra do Marcos ("retenção sempre: gancho, nada de ar morto, novidade a cada poucos segundos") fica **como princípio e não como número**. Quem manda no número é o painel de retenção real de cada plataforma depois de publicar (Instagram Insights, YouTube Studio), e o `painel-de-objecoes` continua só como hipótese. Sugestão: registrar, a cada Reel entregue, a curva real de retenção na nota de lição, e só então formular limiar próprio.

## Modismos derrubados

- "Hume é o melhor para emoção": só há bateria do próprio fabricante; a avaliação humana dele mostra empate com o Gemini; o produto está em lançamento limitado, sem preço público, e a linha de voz conversacional dele foi encerrada em 13/11/2026.
- "Remotion é o padrão do vídeo por IA": licença paga acima de 3 pessoas; o HyperFrames dá o mesmo modelo de trabalho sob Apache-2.0.
- "15 repositórios grátis viram Claude em editor": listas do Instagram e Medium; vários têm 0 a 53 estrelas e semanas de vida.
- "Estrelas mostram qualidade": o único repositório com número alto que li foi por agregador de terceiros (não verificado).
- "Aumentar resolução com IA": desnecessário em fonte 4K para saída 1080x1920.
- "madmom é o padrão de batida": os modelos são não comerciais.
- "Música em alta do Reel": conta de empresa não usa o catálogo comercial.
- Números de AUC da Hume e da audo.ai não são "precisão"; são medidas de ranking escolhidas pelo fabricante.

## O que não deu para confirmar

- Preço oficial da Hume Expression API; se o acesso por contato sai para empresa brasileira.
- Se o Gyroflow renderiza sem GPU em container Linux, e quanto leva.
- Licença dos pesos do emotion2vec+ large, do alefiury (pt-BR), do HSEmotion (AffectNet) e do YAMNet.
- Licença da librosa, do MediaPipe, do Lottie e do Real-ESRGAN (não relidas hoje).
- Preço do áudio no Gemini 3.8 Flash (a página mostra tarifas diferentes por modelo; li a de vídeo e imagem).
- Se Picsart, Higgsfield e Adobe (já conectados) têm função de reenquadrar, estabilizar, separar ou analisar melhor que o nosso código, e a que custo.
- Página oficial de ajuda do YouTube sobre "viewed vs swiped away" e fala original do Mosseri.
- Nenhuma avaliação independente de emoção em português falado espontâneo ou vídeo vertical de celular.
- Estrelas de ffmpeg-skill e Remotion (API do GitHub não liberada nesta sessão; não adicionei repositório só para isso).
- Preço do Pegasus com saída real (depende do tamanho da resposta); suporte de português no Pegasus.

## ORDEM DE ADOÇÃO

**Fase 1: grátis, dentro do que já temos (dias)**
1. Vocabulário fechado de afeto no `visao_vertex.py` (energia 1 a 5, tom de anúncio, humor, tensão) e envio do áudio do trecho ao Gemini. Custo marginal: centavos por hora (item 2.1).
2. Prosódia em numpy/scipy (energia por 0,5 s, variação de tom, palavras por minuto, pausas, picos de ênfase) gravada no catálogo.
3. YAMNet em ONNX para risada (conferir licença dos pesos antes) e sorriso por pontos do rosto (MediaPipe) em vez de classificador de emoção.
4. Minerar o catálogo HyperFrames (Apache-2.0) para legenda cinética e transições; trazer `gl-transitions` (MIT) para o render do Chromium. Aviso de licença por bloco.
5. Ligar pico de ênfase da fala ao tempo forte da música (já calculado no `musica.py`).
6. Teste dos 30 trechos rotulados pelo Marcos (item 2.4) para medir o que está acima.

**Fase 2: grátis, mas com medição antes de aceitar**
7. Gyroflow `--optical-correction` em 5 planos trêmulos, medindo tempo e borda contra a estabilização atual.
8. Pele tratada própria com máscara de pele existente, força 35%, com teste cego do Marcos.
9. Beat This! (MIT) contra `musica.py` em 20 trilhas; só troca se errar menos.
10. Ler (não instalar) ffmpeg-skill e EditAtlas pela `find-skills` para a página de revisão com zona segura e as checagens automáticas da saída.

**Fase 3: pago barato, só com "pode" do Marcos**
11. Scribe v2 (US$ 0,20 por hora) em A/B com o Whisper para risada e falantes, em 10 vídeos reais.
12. Gemini 3.8 Flash em lote (metade do preço) para catalogar arquivos grandes de noite. Atenção: tarifa dobra em 01/01/2027, rever a decisão em janeiro.

**Esperar**
13. Hume: só se o acesso abrir, o preço for público e o teste de 30 trechos mostrar ganho real sobre o Gemini.
14. TwelveLabs: só para busca em arquivo de centenas de horas.
15. Remotion: não. Upscale por IA: só sob demanda, na GPU, em Modal.

Fontes principais (lidas em 01/12/2026 salvo indicação): github.com/heygen-com/hyperframes; remotion.dev/docs/license/faq; github.com/CPJKU/beat_this; github.com/CPJKU/madmom_models; audeering.github.io/opensmile/about.html; ai.google.dev/gemini-api/docs/pricing; hume.ai/blog/behind-hume-s-expression-measurement-models-for-face-and-voice (06/10/2026); hume.ai/blog/introducing-expression-apis-give-your-ai-more-of-what-people-mean (06/10/2026); dev.hume.ai/expression-measurement/docs/billing.md e limits.md; huggingface.co/emotion2vec/emotion2vec_plus_large; huggingface.co/alefiury/wav2vec2-xls-r-300m-pt-br-spontaneous-speech-emotion-recognition; docs.gyroflow.xyz/app/advanced-usage/command-line-cli; github.com/gyroflow/gyroflow (GPL-3.0); gsap.com/pricing; developers.google.com/fonts/faq; github.com/gl-transitions/gl-transitions; elevenlabs.io/docs/changelog/2026/11/17; chatcut.io/blog/best-video-editing-mcp-servers (04/11/2026); audo.ai/guides/ai-speech-enhancement-benchmark (18/11/2026); cn-en.kantar.com/business/brands/2017/making-your-video-work-without-sound; facebook.com/business/help/402084904469945.
