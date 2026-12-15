# Ferramentas para incrementar o editor: pesquisa do Radar (15/12/2026)

Fonte: relatório do pesquisador da sessão de produção, com preços de 15/12 (fal.ai/pricing, os llms.txt de cada modelo, conectores Higgsfield e DaVinci). Ordem aprovada pelo dono: estabilizar antes de acrescentar. Entra no plano da releitura (`releitura-editor-2026-12-15.md`).

## Regra de GPU
Fal sob demanda (paga por tarefa). L40S no Higgsfield (71 créditos/h, ~US$ 1,7 a 2,7/h, conversão estimada) só compensa em lote grande e contínuo; empate em ~35 s de vídeo por hora de GPU (vazão não medida). Lá não há upscaler, interpolador nem matting pronto.

## Por função
1. **Voz:** DFN3 local como piso. ElevenLabs Voice Isolator só no áudio ruim (US$ 0,12/min).
2. **Matting:** RVM local no dia a dia. Reserva: fal `veed/video-background-removal/fast`, US$ 0,008 por 30 quadros (US$ 0,0225 com borda refinada), ~US$ 0,24 a 0,68/min. Usar `X-Fal-Store-IO: 0`.
3. **Upscale:** `fal-ai/topaz/upscale/video`: US$ 0,01/s até 720p, 0,02/s até 1080p, 0,08/s acima (dobra em 60 fps), com os modelos Proteus, Artemis e Nyx. Alternativa: SeedVR2 (`fal-ai/seedvr/upscale/video`), US$ 0,001/MP, ~0,062/s em 1080x1920 30 fps. Licença de anúncio a conferir.
4. **Câmera lenta:** `fal-ai/film/video` ou `fal-ai/rife/video`, US$ 0,0013/s de computação. Alternativa: Topaz Interpolate (`topaz/interpolate/video`), Apollo/Chronos US$ 0,30 por 10 s e Aion US$ 0,50, com slowdown de 1 a 8 e target_fps de 16 a 120. Etapa "lento": o diretor marca o gesto, o motor manda só o trecho e conforma a 30 fps. O `minterpolate` não serve.
5. **Reenquadre:** recorte por rosto com suavização EMA e keyframes por plano (zoom no AUGE), mais vidstab. Picsart reframe só como segunda opinião (cobrança não confirmada).
6. **Relight:** só em plano herói de 2 a 4 s. Opções: `fal-ai/id-v2v/relight` US$ 0,20/s, `lightx/recamera` US$ 0,10/s, Kling O3 Edit Pro US$ 0,336/s, DaVinci change_video_lighting (créditos). Nunca em Marcos, Xande ou Ruan sem aprovação.
7. **Legendas:** kit GSAP mais o tempo por palavra do Scribe. Preço e oferta sempre grandes, na cor da marca.
8. **Vídeo IA (US$/s na fal):** PixVerse V6 0,005; Grok Imagine 1.5 I2V 0,01; H3 Max Turbo 0,025; Wan 3.0 0,05; Kling 2.5 turbo 0,07; Kling v3/O3 0,14; Veo 3.1 Fast 0,15. Uso: foto do produto vira 3 a 5 s. Sempre `/estimate` antes e conferência de mão e rótulo deformados.
9. **Música:** Lyria 3 Pro na fal, US$ 0,08 por faixa (contorna o bloqueio do Vertex). Sonilo: música US$ 0,0025/s, efeitos US$ 0,0018/s. Stems: Higgsfield separate_stems ou vidIQ. Licença não lida.

## Pulo do gato de custo baixo
- Título atrás da pessoa com a máscara RVM.
- Produto que nasce da prateleira (I2V com match cut).
- 120 fps só no gesto-chave, com rampa e whoosh.
- Preço disparado pela palavra do Scribe.
- Recamera só em plano herói.
- virality_predictor do Higgsfield como segundo olho de retenção.

## Não confirmado
- Preço do lightx/relight, do Topaz Starlight e do SeedVR2 por segundo real.
- Créditos do DaVinci e do Higgsfield convertidos em dólar.
- Vazão numa L40S.
- Licenças de Lyria, Sonilo e Topaz.
- Cobrança do reframe do Picsart.

## Ordem proposta pela engenharia (aprovada pela produção em 15/12)
1. Estabilidade: o editor para de travar e de repetir erro.
2. Custo zero: título atrás da pessoa e reenquadre por rosto.
3. Upscale e câmera lenta, com teto por versão e gasto no /gastos.
4. Planos gerados e música/efeitos, com conferência de licença, mão e rótulo.
