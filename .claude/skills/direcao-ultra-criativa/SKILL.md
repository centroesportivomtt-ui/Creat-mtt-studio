---
name: direcao-ultra-criativa
description: Padrão de edição creat.MTT para vídeo "ultra criativo": o cérebro (Claude) lê a emoção de cada cena e da fala, escolhe o AUGE de cada trecho e dirige corte, zoom, música, cor, letra e transição pela vibe, usando o editor só como musculatura. Use SEMPRE que for dirigir, montar, revisar ou refazer um vídeo da creat.MTT (bastidor, Reel, anúncio, evento), depois da skill `edicao-de-video` e antes de mandar renderizar. Também quando o dono disser "ultra criativo", "mais dinâmico", "falta vibe", "pegada de cinema".
---

# Direção ultra criativa (padrão creat.MTT)

Ordem do dono (01/12/2026): o Claude é o **cérebro** da edição; o editor (`projetos/editor-creat`, na nuvem) é a **musculatura** (transcrever, enxergar, estabilizar, limpar voz, renderizar, conferir, entregar). O vídeo passa por 3 portas, nesta ordem: **sentir → dirigir → olhar de perto**. Passar na conferência técnica do editor NÃO é "pronto" (o v70 passou e tinha letra apagada).

Complementa `edicao-de-video` (processo do bruto à entrega) e `melhores-ferramentas`. Fonte dos números: `docs/referencias/skill-edicao-estado-da-arte-2026-12.md` e `docs/creditos-e-descontos.md`.

## 1. Sentir: emoção por momento

Cada momento do catálogo traz `♥estado·energia N·detalhe` (visão Gemini do editor). Estados: alegria, humor, empolgação, orgulho, surpresa, tensão, seriedade, cansaço, anúncio, neutro. Energia de 1 (calma) a 5 (explosiva). `AUGE:` marca o ponto mais forte do trecho (no máximo 1 a cada ~20 s).

- Leia o catálogo com a fala do lado: emoção + o que a pessoa DIZ + o que aparece. A fala manda no sentido; a imagem manda na vibe.
- Áudio: energia, pausas e ênfase (RMS, variação de tom, ritmo) e risada (YAMNet) confirmam o que a imagem sugere. Sorriso e olhar vêm dos pontos do rosto, não de "classificador de emoção" (impreciso em vídeo de celular).
- Nenhuma ferramenta mede bem português espontâneo em vídeo vertical: antes de confiar num modelo novo, teste em 30 trechos rotulados pelo Marcos.
- **Verdade antes de efeito:** não inventar fala, fato nem emoção que não aconteceu; riso falso em anúncio não entra.

## 2. Dirigir: a vibe decide a edição

| vibe | corte | câmera/zoom | música | cor e letra | transição |
|---|---|---|---|---|---|
| humor, alegria (energia 4-5) | 1,5 a 2,5 s | push-in rápido no riso (1,08 a 1,18 em 0,4 s) | sobe e acompanha a batida | quente, palavra-chave em âmbar com pop | whip, flash, máscara |
| empolgação, anúncio | no tempo da batida | zoom na frase-chave, ângulo diferente a cada take | cheia, corte no compasso | saturada, letra grande e inteira | impacto, flash, match cut |
| tensão | 3 a 5 s, silêncio antes do impacto | push-in lento | grave, filtrada, some antes do golpe | fria, contraste alto, letra branca seca | corte seco |
| seriedade, explicação | 3 a 5 s, plano médio estável | zoom suave de 3% | ducking forte sob a fala | neutra, legenda sóbria | corte, dissolve curta |
| surpresa | smash cut | corte para o rosto | pausa e golpe | contraste sobe | corte seco + efeito |
| calma, cansaço | longos, respiro | parado | ambiente | suave | dissolve |

Regras fixas:
0. **Estrutura de storytelling, nunca de relato** (estudo de 01/12, `docs/referencias/formato-storytelling-conflito-williamvmaia.md`): **conflito → contexto → mensagem → chamada**. Abra pelo momento de maior tensão, pelo problema ou pelo resultado; a ordem em que o dia aconteceu só vale dentro do contexto.
1. **Gancho em 3 s** com a frase mais forte do material. Nunca abrir com fala de aquecimento.
2. **Estímulo novo a cada 3 a 4 s** (enquadre, zoom, ângulo, texto, efeito). Rosto falando sem momento forte vira b-roll.
3. **AUGE de cada bloco** = zoom + efeito sonoro + música sobe + corte na batida. Música baixa sob a fala (ducking) e cresce nas pausas e viradas; troca de bloco no compasso.
4. **Produto, marca ou lugar citado na fala aparece na tela** (cobertura com a imagem do catálogo).
5. **Causa antes do efeito:** pergunta antes da resposta, preparação antes da piada, cronologia do dia coerente.
6. **Transições variadas** entre blocos; nunca a mesma duas vezes seguidas. Letra: grande, no meio (fora das faixas do app), palavra falada em destaque, contraste alto em cena clara.
7. **Final com convite claro** para a creat.MTT.
8. Use o MELHOR de todos os vídeos enviados, não só dos primeiros; olhe o catálogo inteiro antes de escolher.
9. Nome de marca, lugar ou pessoa: **pesquisar na internet** e, se a web não confirmar, **perguntar ao Marcos**. A grafia dele vale (ex.: marca de máquinas **Cimerian**). Nunca corrigir pelo ouvido.
10. Fala que ele mesmo corrige na sequência, erro de verbo ou fato errado: sai.

## 2b. Formatos estudados (01/12/2026), para variar o recurso a cada 3 a 4 s

- **Tipografia cinética em cena** (`docs/referencias/formato-tipografia-cinetica-chamadegui.md`): palavras pequenas em volta de quem fala, palavra-chave gigante em vermelho, preto e branco na ênfase, cartão tipográfico com a tese, moldura de cartão. Na direção: `estilo: "cinetico"` e, por bloco, `tese`, `pb`, `moldura`.
- **Vida real com interface de jogo** (`docs/referencias/formato-vida-em-jogo-matcreates.md`): um conceito visual único em todos os planos (missão, minimapa da rota, contador). Marca de jogo de terceiro nunca entra.
- **Podcast dentro do cinema** (`docs/referencias/formato-cinema-podcast-deepstory.md`): quem fala é recortado e composto numa cena que ilustra a ideia (gerada por IA ou da própria gravação), uma cena por ideia, ritmo de 3 a 5 s por plano, tipografia de duas vozes (caixa alta fina espaçada + palavra forte em serifa itálica dourada), chip de série com a tese, trilha orquestral original. Na direção: `estilo: "cinema"`. Nunca trecho de filme nem música de terceiro.
- **Problema que é dom** (`docs/referencias/formato-criativo-demais-guilhermeleal.md`): conflito em 5 passos (problema → exemplos visuais → dúvida → virada → convite) em 25 a 40 s, UM recurso tipográfico novo por frase, nunca repetido (`cartao_numero`, `cartao_relogio`, `palavra_tela`, `palavra_contorno`, `palavra_cores`, `fx pixelado`, recorte em fundo creme com arrasto), som em cada corte. É o molde do "70 abas".
- **Storytelling pelo conflito** (regra 0 acima).
- Nunca o mesmo recurso duas vezes seguidas; um conceito só por vídeo.

## 2c. Conferência dos 5 elementos antes de montar (`docs/referencias/formato-cinco-elementos-daniel-srocha.md`)

1. **Narrativa** definida em uma frase (conflito → contexto → mensagem → chamada).
2. **Música escolhida primeiro**: o clima e a batida decidem o ritmo do corte.
3. **Corte com motivo**: cada corte muda ritmo ou informação; nada de corte por hábito.
4. **Som em 3 camadas em todo bloco**: ambiente, ação e impacto (campo `sons` da direção + sfx).
5. **Cor que atrai e não distrai**: nada de saturação exagerada nem imagem escura demais.

## 3. Olhar de perto (antes de dizer "pronto")

Passar na conferência do editor só prova que não há erro técnico. Antes de mandar o link:
1. Folha de quadros do vídeo inteiro (1 a cada 5 s) e **quadros em tamanho real** em pelo menos 3 pontos de legenda, em cena clara, escura e de rosto fechado. Procure letra cortada ou "transparente" (já aconteceu: a detecção de mão por cor de pele apagava a legenda em plano fechado).
2. Ler o texto das legendas do EDL (`legendas.palavras`): nomes, marcas, erro de transcrição.
3. Conferir gancho (0 a 3 s), cada auge e o final.
4. Dizer ao dono **o que está bom, o que falta e o que não foi conferido**. Nunca "pronto" sem isso.
5. Entrega: Dropbox, `0 - Para aprovar` até ele aprovar; versão antiga vai para `9 - Versões antigas`.

## 4. Ferramentas (ordem de adoção, do estudo de 12/2026)

1. **Já temos e vale usar:** Gemini no Vertex (visão e emoção, ~US$ 0,05 por vídeo de 3 min, crédito grátis do dono; o preço do 3.8 Flash dobra em 01/01/2027), faster-whisper, DeepFilterNet3 (voz, CPU, grátis), Robust Video Matting, `musica.py` (batida e estiramento na batida), `cor.py` (cor por ambiente), motor Chromium+GSAP.
2. **Minerar, grátis:** blocos do HyperFrames (Apache-2.0) e transições do gl-transitions (MIT) para o kit de transições e tipografia.
3. **Fora:** openSMILE (uso comercial proibido), madmom (modelo CC BY-NC-SA), Remotion (licença paga acima de 3 pessoas), Hume e Twelve Labs como padrão (mais caros que o Gemini; Hume só por contato).
4. **Exige o "pode" do Marcos:** abrir conta Modal (US$ 30/mês grátis, para render mais rápido), música licenciada paga, qualquer pacote Higgsfield (antes: `POST /estimate`).

## 5. Lições com prova (não repetir)

- Conferência verde não é qualidade: v49 e v70 passaram e o dono reprovou.
- Legenda "sumindo e voltando": palavras nascendo invisíveis e borradas (corrigido: a frase inteira aparece de uma vez) e mão-por-cima-da-legenda apagando letras (desligado por padrão).
- Letras e nomes: nunca descartar nome próprio por confiança baixa da transcrição.
- Cortes mexidos à mão: validar voz sem sobreposição, planos sem buraco e duração; a conferência do editor segue sendo a régua final.
- Dinheiro: o crédito do Claude é só da conversa do dono; tarefas agendadas ficam pausadas; trabalho pesado vai para o editor (crédito grátis do Google).
