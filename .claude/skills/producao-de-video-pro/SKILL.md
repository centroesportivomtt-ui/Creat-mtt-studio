---
name: producao-de-video-pro
description: Regras de produção e de movimento que os editores mais usados de 2026 seguem (video-use, 31 mil estrelas; doutrina de movimento do HyperFrames, 79 mil), adaptadas ao Editor creat.MTT. Use junto com `edicao-de-video` e `direcao-ultra-criativa` sempre que for cortar, montar, animar letra/grafismo, mixar ou conferir um vídeo, e antes de mudar código de montagem, mix, legenda, overlay ou QA do editor.
---

# Produção de vídeo pro (regras de correção + doutrina de movimento)

Esta skill não troca o processo da casa (`edicao-de-video`) nem a direção (`direcao-ultra-criativa`). Ela soma as regras que
evitam **falha silenciosa** e as leis de movimento que fazem o filme parecer **um movimento só de câmera**, e não slides empilhados.
Origem, licenças e o que ficou de fora: `ORIGEM.md`.

## Parte 1 · Regras duras de correção (não são gosto; quebrar = defeito)

1. **Legenda por último** na cadeia, depois de todo overlay. Senão o grafismo cobre a legenda.
2. **Extrair por trecho e juntar sem recodificar** (`-c copy`), não um filtro único gigante: senão cada trecho é codificado duas vezes.
3. **Fade de áudio em toda emenda** (25 a 30 ms; o editor usa 25 ms e crossfade de 28 ms). Sem isso, estalo em cada corte.
4. **Overlay deslocado no tempo** (`setpts=PTS-STARTPTS+T/TB`): o quadro 0 da animação cai no começo da janela dela.
5. **Tempos da legenda na linha do tempo de saída**: `t_saida = palavra.inicio - inicio_trecho + offset_trecho`.
6. **Nunca cortar dentro de palavra**: toda borda vai para limite de palavra da transcrição palavra a palavra.
7. **Folga em toda borda de corte**: janela de 30 a 200 ms (curto para ritmo, longo para cinema). Exemplo que funcionou: 50 ms antes da 1ª palavra, 80 ms depois da última.
8. **Transcrição palavra a palavra e literal**: nunca SRT por frase (perde as pausas) nem com "éé/hum" normalizados (perde o sinal de edição).
9. **Transcrição em cache por fonte**: só transcreve de novo se o arquivo mudou.
10. **Animações em paralelo**: um subagente por animação, nunca em fila.
11. **Plano aprovado antes de cortar** (no editor: o pedido do dono + pré-voo `POST /projetos/{pid}/prevoo` antes de montar).
12. **Saídas fora da pasta da ferramenta** (no editor: `/dados/...` e entrega no R2/Dropbox, nunca no repositório).
13. **Fonte que não carregou falha calada**: o texto sai em "quase Arial" sem erro. Depois de carregar, **conferir** (`document.fonts.check('700 76px "Inter"')`) e parar se falhar.

## Parte 2 · Ofício do corte

- **Áudio manda, imagem acompanha.** Corte candidato vem de limite de palavra e de silêncio; imagem só nos pontos de decisão.
- Silêncio ≥ 400 ms é o corte mais limpo; 150 a 400 ms serve com conferência visual; < 150 ms é meio de frase (inseguro).
- **Preservar o auge**: risada, punchline, ênfase. Estender depois da punchline para pegar a reação: a risada É a batida.
- Troca de quem fala pede ar: 400 a 600 ms.
- Eventos de áudio (`(risos)`, `(aplausos)`, suspiro) marcam batidas.
- Todo corte precisa funcionar nas duas trilhas. Nunca raciocinar áudio e imagem separados.

## Parte 3 · Doutrina de movimento (letras, grafismo, transições do kit)

- **Lei do vetor**: como a cena A sai decide como a B entra. Mesmo eixo, mesma direção, mesma velocidade, corte **no meio do movimento** dos dois lados. No eixo Z a direção é o sinal da escala: crescer = empurrar, encolher = recuar. Saída que recua respondida por entrada que cresce do pequeno é vetor espelhado (o erro mais comum).
- **A corrente**: cada filme escolhe UMA direção dominante e usa em toda emenda comum. As outras são reservadas e significam algo: para cima = conclusão/revelação; Z para frente = aprofundar a mesma ideia; Z para trás = chegada de algo maior; explosão para fora = sair de um mundo. Nunca duas emendas seguidas em direções opostas (pingue-pongue parece erro); troca de direção pede causa visível (impacto, toque) ou troca de capítulo.
- **Portador**: o olho segue objetos. A emenda forte passa um objeto pela emenda na mesma posição e velocidade (palavra, cartão que encolhe e encaixa, marca que voa para o lugar). Dissolver (crossfade) não tem portador: evitar entre cenas.
- **Movimento causal**: cada movimento é lançado pelo anterior (toque → amassa → solta → voa → impacto → recua → revela). Efeito começa NO quadro da causa, nunca "logo depois". Reação proporcional à massa.
- **Sem balanço parado**: respirar, flutuar, pulsar em loop são proibidos como movimento contínuo ("o vídeo está esperando"). Cena que terminou de entrar e ainda tem segundos é falha de plano: adicionar história (revelação por etapas, câmera com intenção, sequência que acontece), não balanço. Teste: pause em qualquer segundo; algo com sentido precisa estar no meio do caminho.
- **Silêncio antes do auge**: 0,3 a 0,75 s de pausa entre a ação principal e o resultado.
- **Tempos**: entrada ≤ ~800 ms; saída ≈ 75% da entrada; escalonamento total ≤ 500 ms. Proibido `bounce`/`elastic`; overshoot leve `back.out(1.4 a 1.7)` pode. Nunca `linear` (robótico): `ease_out_cubic` para revelação, `ease_in_out_cubic` para traço contínuo. Elementos parecidos usam o mesmo par de ease e duração.
- **Vocabulário curto**: 2 ou 3 transições entre cenas por filme, repetidas. Variedade aleatória parece amador.
- **Animação sincronizada com a fala**: o quadro de pouso cai na palavra-chave (começar `duração_da_revelação` antes dela). Segurar o último quadro ≥ 1 s antes do corte. Nunca revelar duas coisas novas ao mesmo tempo.
- **Texto digitando**: centralizar pela largura da frase INTEIRA, senão o texto escorrega para a esquerda enquanto cresce.

## Parte 4 · Som

- Menos efeitos: cada um preso a algo visível. ~8 efeitos em 18 s soa desenhado; ~20 soa genérico.
- **Bater no quadro**: medir o ataque do efeito (1ª amostra acima de ~-30 dBFS do pico) e começar o arquivo esse tanto antes do quadro de contato.
- Música 12 a 15 dB abaixo sob a fala; sai em rampa antes do cartão final (não deixar a cauda decair sob o convite).
- Masterizar uma vez: mix em PCM, loudnorm em duas passadas (-14 LUFS, pico real ≤ -1 dBTP) no mix final.

## Parte 5 · Autoavaliação antes de mostrar ao dono

1. Olhar o **arquivo renderizado** (não as fontes) em toda emenda (±1,5 s): salto, clarão, pico na onda (estalo), legenda escondida sob overlay, overlay com quadro errado.
2. Amostrar 2 s iniciais, 2 s finais e 2 ou 3 pontos do meio: cor consistente, legenda legível no celular.
3. `ffprobe`: duração bate com o EDL.
4. **Medir o som, não supor**: `ffmpeg -i out.mp4 -af ebur128=peak=true -f null -` (integrado e pico real) e o nível por seção (fala, só música, cartão final). Cartão final 15 dB abaixo da fala, ou efeito mais alto que a voz, é defeito. Não dá para ouvir: dizer isso e mostrar os números.
5. Peça que vai ao ar (lançamento, anúncio, promo): **um subagente crítico** recebe o render, o EDL e as referências do dono, com a ordem de "detonar, não elogiar": veredito, problemas em ordem com minutagem e prova (quadro, nível), e as 5 correções primeiro.
6. **Teto de 3 passadas** de conserto→render→conferência pelo cérebro. Sobrou problema: avisar o dono com a lista, não girar para sempre (cada rodada custa montagem e crédito).

## Ferramentas de movimento (quando o kit da casa não basta)

- **HyperFrames** (HTML/CSS/GSAP, render determinístico, WebM com transparência, `lint`/`validate`): tipografia cinética, UI e mockups em movimento. Apache-2.0.
- **Remotion** (React): quando já existe componente React ou sistema de marca em React. Licença própria (não é MIT): conferir https://www.remotion.dev/docs/license antes de usar em trabalho de cliente.
- **PIL + sequência de PNG + ffmpeg**: cartões simples (contador, digitação, barra). Rápido de iterar.
- Instalar só na pasta da animação, com versão exata (porteiro da casa), nunca `@latest` na raiz.
