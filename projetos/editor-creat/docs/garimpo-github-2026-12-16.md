# Garimpo no GitHub: ferramentas abertas para o Editor creat.MTT

16/12/2026. Os agentes procuraram em duas frentes: grafismo e edição automática por IA. Nove ferramentas foram instaladas e testadas de verdade, aqui na nuvem, com material real do Super Kal. Neste relatório, "funciona" quer dizer que a prova rodou. O que não rodou está marcado como **não provado**.

---

## 1. Resumo

1. **HyperFrames** (da HeyGen, aberto) substitui o After Effects, o Remotion e os modelos do Submagic. A pilha é a mesma do nosso kit e traz 448 blocos prontos: 44 transições, 16 estilos de legenda, 29 de tipografia e 13 movimentos de câmera. No filme: acaba a mesmice de grafismo.
2. **Detector de voz Silero** (já vem no motor, só falta ligar) e **Parakeet** como segunda opinião da transcrição. No filme: acabam as frases inventadas por cima da música e o corte de silêncio para de confundir música alta com fala.
3. **SigLIP 2**, busca de imagem por frase em português. Acertou 8 de 8 nos quadros do Super Kal. No filme: b-roll escolhido sozinho, a partir do próprio material e de bancos gratuitos, sem pagar geração.
4. **beat_this** lê batida e compasso. Acertou o andamento de 11 de 12 faixas, contra 6 de 12 do nosso detector atual. No filme: corte e grafismo caem no tempo forte da música.
5. **BiRefNet** faz recorte de pessoa sem halo e **sherpa-onnx** diz quem fala em cada trecho. No filme: título atrás da pessoa com recorte limpo, e legenda e enquadre que seguem quem está falando.
6. **ACE-Step 1.5** gera música pela API da fal por US$ 0,018 a faixa de 60 s (a Lyria custa US$ 0,08). Entra depois de uma escuta às cegas. Todo o resto roda em CPU, sem custo novo. Hoje não precisamos de máquina com GPU.

---

## 2. Tabela por função

| Função | Paga ou fechada que substitui | Ferramenta aberta escolhida | Prova (rodou? tempo em CPU? o que se viu) | Licença | Custo | Veredito |
|---|---|---|---|---|---|---|
| Grafismo, títulos, transições, legenda animada | After Effects, Remotion, modelos do Submagic e do CapCut | **HyperFrames** (heygen-com/hyperframes, 107 mil estrelas, commit hoje) | **Rodou.** Filme de 10 s em 1080x1920 a 30 qps renderizado em 29,8 s, uns 2,3 s por segundo de vídeo, numa CPU de 4 núcleos dividida com outros processos. Texto nítido, duração exata. A transição WebGL (clarão branco) rodou em CPU. A fonte variável muda de peso palavra por palavra. Contei os 448 blocos do catálogo. | Apache-2.0 | Grátis, CPU, 126 MB | **INSTALAR** |
| Detectar voz e cortar silêncio pela voz | "Remove silences" do Descript e do CapCut | **Silero VAD**, que já vem dentro do faster-whisper do motor | **Rodou.** 25 s de áudio analisados em 0,03 a 0,07 s. Fala misturada com música do acervo: achou exatamente os trechos de fala. Música sozinha: nenhum falso positivo. Com percussão muito alta, perde parte da fala. | MIT | Grátis, não instala nada | **INSTALAR (só ligar)** |
| Transcrição: segunda opinião onde há música | Transcrição do Descript, Scribe da ElevenLabs | **Parakeet TDT 0.6B v3**, via onnx-asr | **Rodou.** De 7 a 11 vezes mais rápido que o tempo real. Fala limpa: praticamente igual ao Whisper. No trecho com música alta, onde o Whisper inventou frases em inglês ("Oography class"), o Parakeet não inventou nada. Ponto fraco: não dá para travar no português. | MIT (código) e CC-BY-4.0 (pesos, uso comercial com crédito) | Grátis, 640 MB, 1,5 GB de RAM | **INSTALAR** |
| Busca de b-roll por frase | B-roll automático do Submagic, do Opus Clip e do CapCut, br_search do Filmit | **open_clip com SigLIP 2** | **Rodou.** 8 de 8 acertos em primeiro lugar nos quadros do Super Kal, 7 deles com frase em português ("pote de cacau em pó com etiqueta de preço", "funcionário de camisa vermelha comemorando"). 0,14 s por quadro. | MIT e Apache-2.0 | Grátis. Exportar para ONNX para não carregar 1 GB de torch | **INSTALAR** (a exportação para ONNX ainda não foi provada) |
| Quem fala em cada trecho | Rótulo de falante do Descript e do Premiere | **sherpa-onnx** (segmentação pyannote mais o CAM++ que já usamos) | **Rodou.** 25 s em 2 a 3 s, com 200 MB de RAM. Vozes diferentes: bordas com erro menor que 0,3 s, e reconheceu a mesma pessoa quando ela voltou a falar. Dois rapazes com voz parecida, gravados no celular, viraram uma pessoa só. | Apache-2.0 e MIT | Grátis, 36 MB | **INSTALAR**, como pista e não como verdade |
| Batida e compasso da música | Sincronia de batida do CapCut e Remix do Premiere | **beat_this** (CPJKU) | **Rodou.** Acertou o andamento de 11 de 12 faixas, contra 6 de 12 do detector atual. As viradas de seção caíram a 0 a 26 ms de um tempo forte. Uns 8 vezes o tempo real. | MIT | Grátis. Usa torch (880 MB) em processo separado | **INSTALAR** na entrada do acervo, fora do render |
| Recorte de pessoa premium (título atrás) | Remover fundo do Photoshop e do Firefly, CapCut | **BiRefNet general-lite** | **Rodou.** Ombro, orelha, gola e mão recortados limpos, sem halo. Mas cada quadro leva de 14 a 19 s e usa 6,4 GB de RAM. | MIT | Grátis, lento, 214 MB | **INSTALAR** só para quadro-chave, um trabalho por vez |
| Trilha gerada | Lyria (fal), Suno | **ACE-Step 1.5** | **Rodou em CPU, com um ajuste.** 30 s de música em 96 s, a 96,02 BPM (o pedido era 96), -14,7 LUFS, sem clipar, com introdução e entrada da banda. Ficaram 2,8 s de silêncio no fim. **A qualidade de ouvido não foi provada:** falta escuta às cegas contra a Lyria. | MIT. O autor declara uso comercial liberado | API fal: US$ 0,0003 por segundo, US$ 0,018 por faixa de 60 s | **USAR VIA API**, depois da escuta |
| Legenda palavra por palavra estilizada em CSS | Submagic | **pycaps** | **Rodou.** Usou a nossa transcrição e ficou sincronizado com erro de 1 quadro. O visual é de modelo pronto, sem pulo do gato. | MIT | Grátis | **SÓ REFERÊNCIA:** copiar a ideia de estado por palavra para o kit ou o HyperFrames |

### Promissores, ainda não provados

| Função | Ferramenta | Por que vale testar | Licença |
|---|---|---|---|
| Primeiro corte de silêncio e projeto editável para Premiere ou Resolve | auto-editor | Binário maduro, zero issue aberta, exporta timeline XML para a pasta "7 - Projeto editável" | Domínio público |
| Detecção de cena e quadros-chave | PySceneDetect | Alimenta o b-roll por SigLIP e reduz o custo do olho de IA | BSD-3 |
| Enquadre que não pula de rosto | roboflow/trackers | Mantém o mesmo número para cada pessoa entre os quadros, por cima do YuNet que já temos | Apache-2.0 |
| Grafismo no tempo exato da palavra | stable-ts | Alinha o texto corrigido ao áudio | MIT |
| Layouts de corte vertical (rosto, tela dividida, fundo desfocado) | lógica do OpenShorts | Copiar só a regra de escolha de layout. O detector YOLO que ele usa é AGPL e fica de fora | MIT |
| Animações de After Effects prontas (emoji, ícones, lower-third) | dotLottie (ThorVG) | Abre o acervo Lottie dentro do Chromium do kit | MIT |
| Tipografia cinética sem plugin | Google Fonts variáveis e Noto Emoji | Peso e largura da fonte animados por GSAP | OFL e Apache |
| Grão de filme e mais variedade de transições | glsl-film-grain e curadoria das 447 gl-transitions que já temos (só 5 em uso) | Textura sem pagar banco de efeitos | MIT, conferir arquivo por arquivo |
| QA de movimento | `motlab check` | Acusa cena parada, movimento sem easing e texto curto demais para ler | MIT/Apache |
| Kit mais rápido | Mediabunny | Codifica o vídeo dentro da página, sem tirar uma captura PNG por quadro | MPL-2.0 |
| Transcrição robusta a música | Qwen3-ASR 0.6B | Teste A/B contra Whisper e Parakeet | Apache-2.0 |

---

## 3. Plano de instalação em ondas

### Onda 1: entra já no motor, em CPU, sem custo
1. **Pré-requisito: recolocar a máscara de pessoa.** O RVM não está no disco, e por isso hoje o filme sai sem texto atrás da pessoa e sem fundo desfocado. Consertar o download no boot.
2. **Ligar o detector de voz Silero** que já vem no faster-whisper (limiar 0,5, silêncio mínimo de 300 ms, folga de 100 ms) no lugar do corte por volume, na transcrição e no corte de silêncio. Quando a trilha estiver alta, rodar o detector só sobre a voz separada. Não instalar o pacote silero-vad, que puxa 950 MB à toa.
3. **Parakeet como segunda opinião** em `provedores/`, em janelas de 20 a 25 s, sem detector de voz. Onde ele e o Whisper discordarem, ou houver música, fica o Parakeet ou o trecho vai para revisão.
4. **sherpa-onnx para diarização**, usando o número de pessoas que o diretor informar. A troca de cor da legenda e do enquadre passa por conferência visual.
5. **HyperFrames** como renderizador de grafismo e legenda, chamado pelo motor. Começar pelos 16 estilos de legenda e pelas transições WebGL, e portar os 41 modelos do kit aos poucos. Antes de ligar: Node 22.19 ou mais na imagem, chrome-headless-shell instalado, versão fixada e telemetria desligada (`HYPERFRAMES_NO_TELEMETRY=1`).

### Onda 2: em CPU, com cuidado de memória
1. **beat_this na entrada do acervo:** roda uma vez por faixa, em processo separado, e grava batidas e tempos fortes no JSON da trilha.
2. **B-roll por frase:** PySceneDetect tira os quadros-chave, o SigLIP 2 exportado para ONNX gera o índice e o banco cobre o material do dono, o acervo e o Pexels e o Pixabay (API grátis).
3. **BiRefNet** como "modo qualidade" do título atrás da pessoa: só em quadro-chave, com fila de um trabalho por vez.
4. Provar os candidatos da lista de não provados: auto-editor, PySceneDetect, trackers e stable-ts primeiro.

### Onda 3: via API
| O quê | Preço | Por filme |
|---|---|---|
| ACE-Step 1.5 pela fal, no lugar da Lyria | US$ 0,0003 por segundo | US$ 0,018 por faixa de 60 s, contra US$ 0,08 hoje. Economiza uns US$ 0,06 por filme |
| Acervo próprio de 100 faixas de 60 s | — | Uns US$ 1,80 no total, gasto uma vez |
| Pexels e Pixabay para b-roll | Grátis | US$ 0 |

A fal tem autorização permanente do dono. Mesmo assim, antes de gerar: conferir o saldo, fazer a escuta às cegas de 3 faixas contra a Lyria e registrar o gasto. O preço veio da página do modelo, porque o endpoint de preços da fal não respondeu para esse id.

### Onda 4: GPU, só se for preciso
Hoje **nada do que escolhemos exige GPU**. A GPU só entra se quisermos:
- os 37 blocos WebGPU do HyperFrames (os outros 411 rodam em CPU);
- recorte BiRefNet em todos os quadros do vídeo, e não só em quadro-chave;
- ACE-Step rodando em casa, para um acervo grande e de graça;
- render NVENC mais rápido (já existe `render_modal.py`, desligado).

Custo estimado, a partir de preços de mercado, **sem medição nesta rodada:**
- Worker de GPU L4 ligado o mês inteiro (730 h × US$ 0,70 a 0,80 por hora): **uns US$ 510 a 585 por mês.** Não compensa.
- GPU por uso (serverless, como o Modal que já está no código): uns 8 a 10 minutos de L4 por filme, **uns US$ 0,10 a 0,15 por filme.** Se um dia precisarmos, vamos por aqui.

---

## 4. O que foi descartado e por quê

**Licença que não serve para um editor vendido a clientes**
- ultralytics (YOLOv8/11), usado pelo OpenShorts e por clonadores do Opus Clip: AGPL-3.0.
- whisper-timestamped, VideoHighlighter, tscaps (app irmão do pycaps), Concat (alternativa ao CapCut, 27 mil estrelas), python-lottie, hyperframes-motion-director e Raw-Alchemy: AGPL-3.0.
- Filmimic: GPL-2.0 e só para Unreal.
- CrisperWhisper: pesos de uso não comercial.
- lemo-opuscar: sem licença declarada.
- Remotion como base: licença própria, grátis só até 3 funcionários e proíbe vender derivado. O HyperFrames cobre o mesmo uso.
- MobileCLIP (Apple): licença de amostra. Fica de fora até alguém ler.

**Parados há mais de 12 meses**
- theatre.js (desde 08/2024), lottie-web (09/2025), ClipsAI (01/2024), ShortGPT (02/2025) e captacity (06/2024).
- Light-ASD, para detectar quem fala pela imagem: está parado há 21 meses. A diarização mais o rastreador resolvem.

**Redundante, pesado ou de pouco encaixe**
- whisperX e pyannote com torch: já temos o mesmo em ONNX, sem torch e sem token.
- Pacote silero-vad: o mesmo modelo já está no faster-whisper.
- ComfyUI-Darkroom: exige ComfyUI e torch. Fica como referência de looks de filme para recriar em LUT.
- MoviePy: mais lento que o ffmpeg que já usamos.
- openmotion: depende de nuvem e de modelos pagos.
- AI-Youtube-Shorts-Generator: scripts simples, e o OpenShorts cobre melhor.
- rlottie: licença mista. O ThorVG é o sucessor.
- Revideo, Motion Canvas e fframes: outra pilha. Só voltam se o HyperFrames falhar.
- pycaps como motor: duplica o kit. Fica como referência.

---

## 5. Riscos

1. **Memória com 6 workers.** O BiRefNet pediu 6,4 GB e estourou a memória duas vezes pelo rembg. O Parakeet usa 1,5 GB. Precisa de fila de um BiRefNet por vez e de conferir a RAM do plano no Railway antes de ligar tudo.
2. **Torch fora do motor.** beat_this, ACE-Step e open_clip puxam de 0,9 a 1 GB de torch cada. Regra: processo separado ou exportação para ONNX. Torch nunca entra no venv do motor.
3. **O HyperFrames muda rápido** (versão 0.10.x, 325 issues abertas). Fixar a versão exata, desligar a telemetria, conferir o Node da imagem e filtrar os blocos WebGPU.
4. **O Parakeet não trava no português.** Em trecho curto e ruidoso ele pode trocar para o inglês. Usar janelas longas, sem detector de voz, e descartar segmento que não sair em português.
5. **A diarização confunde vozes parecidas** gravadas no celular. Usar como pista e confirmar pelo rosto ativo antes de decidir corte ou cor.
6. **ACE-Step:** a qualidade de ouvido ainda não foi provada. A afirmação de que o treino usou música licenciada é do autor, sem auditoria pública. Risco jurídico baixo a médio.
7. **RVM (máscara atual) é GPL-3.0.** Usar só dentro do servidor, nunca distribuir. O BiRefNet (MIT) é a saída limpa para quadro-chave.
8. **Crédito obrigatório:** os pesos do Parakeet (CC-BY-4.0) e os emoji animados Noto (CC BY 4.0) pedem uma linha de crédito nos termos.
9. **Downloads do Hugging Face limitados** para quem não se identifica. Baixar os modelos no build da imagem, com token.
10. **Armadilha de nome:** `pip install pycaps` instala outro projeto. Só instalar pelo git, fixado no commit.
11. **Ficaram sem prova nesta rodada** as frentes de cor por IA e casamento de cor entre planos, de estabilização melhor que o vidstab (a v14 saiu com borda preta e ondulação de 25,9 px), de voz sintética (alternativa à ElevenLabs), de geração de vídeo (alternativa ao Runway) e de upscale. Precisam de uma próxima rodada.
