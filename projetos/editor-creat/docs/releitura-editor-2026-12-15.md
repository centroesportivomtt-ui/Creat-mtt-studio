# Releitura do editor creat.MTT (15/12/2026)

Pedido do dono, 15/12: «O editor não está legal, tem muita coisa errada, os vídeos não estão sendo editados de uma maneira correta e os ajustes e as edições são sempre no mesmo padrão. É preciso fazer uma releitura do zero pra deixar tudo bom de verdade e corrigir e melhorar tudo.»

Como foi feito: cinco frentes independentes olharam os filmes entregues quadro a quadro, os 108 EDLs do ar, o código da direção, cada ajuste pedido e a conferência. Os achados mais graves foram conferidos de novo no código e nos dados do ar (só leitura), e os repetidos foram juntados em cinco causas. Nada foi mudado no código nem no ar.

Caminhos: `motor/` é `projetos/editor-creat/services/motor/motor/`; os demais são relativos a `projetos/editor-creat/`. EDL é a receita de cada versão (o que entra, quando e como): o diretor escreve a direção e o motor a transforma em EDL.

---

## Em uma tela

**O que está errado.** A base do editor é boa (acha a fala certa no material, palavra por palavra), mas quem decide a cara do filme não é o diretor: é uma receita fixa dentro do motor. Por isso todo filme sai igual, seja anúncio de supermercado, comunicado de loja ou bastidor da casa: a mesma música (a biblioteca tem uma só), o mesmo gancho com "// creat.MTT", o mesmo fecho de 3,6 s com a logo e o @ da creat.MTT, o mesmo rótulo no mesmo canto com o mesmo som, o mesmo zoom que só aproxima, a mesma cor e a fala acelerada. Até filme de cliente sai assinado pela creat.MTT: o comunicado da loja de motos termina mandando os clientes dela seguirem @creat.mtt.

**Por que a edição sai errada.** Texto e grafismo entram no começo de cada trecho, não na palavra que nomeiam: no filme da academia, o nome da máquina aparece até 15 s antes de ser dito, ou some antes da fala. O título do gancho fica numa altura fixa e a cabeça cobre a palavra-chave. Ninguém mede ar morto: passou um "clímax" de 3,5 s sem fala.

**Por que o ajuste não muda nada.** O editor manda o diretor "mudar só o necessário" e, depois, copia de volta da versão anterior música, estilo, letras, fecho, gancho e velocidade, a menos que o seu texto use certas palavras. «Quero um criativo do zero, com tudo diferente» não usa nenhuma: voltaram o mesmo gancho, o mesmo fecho e a mesma música. E cada reprovação sua vira regra para todos os filmes: hoje o diretor lê, no topo das regras, «sem o motivo escrito, pedi-lo antes de alterar qualquer coisa» e «sem imagem de apoio sobre a fala».

**Por que a conferência não ajuda.** Ela barra por régua errada (a transcrição "ouviu" "o que é" 74 vezes num filme de 35 s) e deixa passar o que você mandou cuidar: tremor, ruído de fundo, legenda ilegível e pele só avisam. E o conserto automático só sabe apagar: tira a imagem de apoio, silencia o som do lugar e devolve o @ da creat que tinha saído a seu pedido.

**O que fazer.** Não é ajuste fino: são cinco causas e cinco ondas. (1) O seu pedido passa a mandar e é conferido item por item, e nunca mais vira regra de todos sem você. (2) Formato, marca do cliente e música deixam de ser impossíveis. (3) A conferência passa a medir o certo e a consertar sem apagar. (4) Tudo entra na palavra e no lugar medidos. (5) Cada filme ganha linguagem própria e fica proibido repetir a dos últimos. Quatro destes problemas já estavam escritos em 25/11 e voltaram porque o conserto foi remendo; por isso o plano ataca a causa.

---

## As cinco causas (o resto é sintoma)

1. **C1. A marca da creat.MTT está gravada como constante.** O editor supõe que todo filme é da casa: logo, @, "// creat.MTT", cargo do chip, palavras de destaque, cores e fontes vêm fixos, e regras e crítico mandam "vender a creat.MTT" em qualquer peça. Produz: filme de cliente assinado pela creat; "sem logo" impossível; a conferência recoloca o @.
2. **C2. O diretor escolhe as palavras; uma receita fixa escolhe a forma.** O contrato da direção não tem campo para formato, cor, grafismo, posição, fonte da legenda, volume da música nem fecho sem logo. O que falta sai de 4 "modelos de vídeo" que são cópias um do outro, e o acervo é pobre (1 música; 22 dos 41 grafismos do kit nunca chamados; 3 dos 8 looks em uso). Produz: mesmice.
3. **C3. Tempo e lugar saem de fórmula, não de medida.** Grafismo no começo do trecho, um atrás do outro a cada 2,2 s; título a 30% da altura; destaque sempre vermelho; zoom alternado frase sim, frase não; fala a 1,1x e até 1,2x para caber; música do começo; ninguém mede energia. Produz: edição "errada".
4. **C4. O pedido do dono vai para o lugar errado.** Vira regra para todos os filmes e não vira ordem conferida neste: é lido por lista de palavras, o resto é copiado da versão anterior, a correção automática e o conserto rápido o esquecem, e nada barra versão igual à anterior. Produz: «você não está mudando nada do que eu peço».
5. **C5. A conferência está com a régua invertida e o conserto só apaga.** Barra por medida sem calibragem e por uma anotação que o diretor não tem como escrever; deixa passar as regras do dono; não confere pedido, retenção nem variedade; o laço não tem teto de verdade. Produz: projeto parado, versão queimada e filme "seguro", sem imagem de apoio.

Já estava escrito em 25/11 (`docs/lacunas-25-11.md`, lacunas 3, 5, 9 e 10): formato que não existe no motor, reprovação que vira regra eterna, apoio com gente que nunca passa e vídeo de cliente com a cara da creat. O conserto de então ficou perto do sintoma: a logo do cliente entrou ao lado da logo da creat (não no lugar dela), a opção "vira regra da casa" nasceu já marcada, o formato continua fixo no motor e a anotação que destravaria o apoio nunca foi escrita por ninguém.

---

## Diagnóstico por gravidade

Tipo: **defeito** (sai errado), **mesmice** (sai sempre igual), **limite** (falta ferramenta), **processo** (o fluxo trabalha contra o filme). Números marcados "frente de …" vêm das contagens dessas frentes; os outros foram recontados nesta releitura.

### Crítico

**1. O ajuste não muda o filme, e "do zero" devolve o mesmo** · processo · C4
- Prova: no bastidor do set (p_d1f2c2dceb), a v10 respondeu a «quero um criativo do zero, com tudo diferente, algo mais viral» com o mesmo gancho da v9 ("BASTIDOR CALMO" riscado para "NO TALO", sobrelinha "// creat.MTT"), o mesmo fecho («SIGA / A creat.MTT», logo e @), a mesma trilha a −13 dB, a mesma legenda (modelo `legenda`, altura 0,62) e os mesmos 4 tipos de grafismo; a v11 repetiu tudo. No comunicado da loja de motos (p_374baca961), a v5 («Vídeo errado») é idêntica à v4, fora a origem. Frente de EDLs: em 35 de 100 pares de versões seguidas, nada mudou na assinatura do filme.
- Onde: `motor/etapas/direcao.py:279-302` (copia da versão anterior trilha, estilo, letras, fecho, velocidade e gancho quando o texto não tem certas palavras; "do zero", "tudo diferente", "refaça tudo" e "viral" não estão na lista), `:345-346` e `:429-430` (a cópia roda depois do diretor e depois do crítico), `:66-68` («mantenha IGUAL todo o resto»), `:88-89` («mude só o necessário»), `:340` (os 3 diretores do ULTRA nunca rodam num ajuste), `:574` (a versão é gravada sem comparar com a anterior).

**2. Cada reprovação vira regra para todos os filmes, e entra no topo** · processo · C4
- Prova: a memória no ar tem 8 regras nascidas de reprovação, as 8 sem tipo, ou seja, valem em qualquer filme. Entre elas: «Perto de 1:28, troque 'a rota do outro' por 'vizinho'» (de um filme só), «Corrigir somente os erros apontados… sem o motivo escrito, pedi-lo antes de alterar qualquer coisa», «Motivo da reprovação não foi informado…» e «Quem fala aparece falando… sem imagem de apoio sobre a fala». Efeito medido: a v5 do comunicado anotou nos riscos «Regra da casa: sem o motivo escrito nada muda. Direção mantida igual à v4» e saiu cópia da v4.
- Onde: `motor/memoria/loja.py:331` (`"tipos": None`), `:407` (pedido que a regra automática não entende vira «Ajuste do dono: <texto inteiro>»), `:109` (projeto em "auto" recebe todas as regras, inclusive as de outro tipo), `:272-280` (as nascidas de reprovação abrem a lista do diretor); `motor/api/direcao.py:95` e `apps/web/componentes/Projeto.tsx:1508` ("vira regra" já vem marcado).

**3. A correção automática desfaz o que você pediu** · processo · C4 e C1
- Prova: em "marcos 71" (p_8a22b50f89), a v8 atendeu «Insta pessoal, documentário cru: tirar logo…» e saiu sem o @ no fecho; a conferência barrou por `c_arroba_fecho` («fecho sem @creat.mtt», bloqueia); a v9, dirigida sozinha e sem o texto do pedido, devolveu `@creat.mtt` ao fecho. A logo da creat nunca saiu (v8 a v16) e o «Manter 4:5» virou 9:16. Em "A LINHA QUE VIRA FILME" (p_03f1398673), a v19 desfez a "versão maior" pedida na v17 para contornar um defeito de montagem (frente de ajustes).
- Onde: `motor/pipeline.py:113` (a nova direção recebe só o relatório da conferência), `motor/etapas/direcao.py:481`, `memoria/checagens.json` (`c_arroba_fecho`, vale para todo filme), `motor/etapas/direcao.py:731` (o conserto rápido apaga o pedido da origem da versão).

**4. Filme de cliente sai assinado pela creat.MTT** · defeito · C1
- Prova: nos 108 EDLs do ar, a logo do fecho é a da creat.MTT em 108, o @ é `@creat.mtt` em 101 e o gancho traz "// creat.MTT" em 90 de 95. No comunicado da loja de motos (v5, recado da loja para os clientes dela), o gancho abre com "// CREAT.MTT" e o fecho termina com a logo "creat.MTT studio" e "@creat.mtt" (quadros de 0,5 s e 27,5 s conferidos). O destaque da legenda só conhece palavras da casa ("creat", "mtt", "abas"…): a v6 do mesmo filme tem 79 palavras e nenhuma destacada.
- Onde: `memoria/modelos/*.json` (`gancho.sobrelinha`, `fecho.logo`, `chip.cargo`, `legenda.enfase`), `memoria/regras.json:65` (`r_marca`, sem tipo: «o fecho termina com a logo da creat.MTT»), `motor/cerebro/prompts/critico.md` (confere «arroba e logo do fecho» e pede que o a mais «venda a creat.MTT» em qualquer peça), `motor/etapas/resolvedor.py:1330` e `:1399`.

**5. O esqueleto é o mesmo em todo filme** · mesmice · C2
- Prova: os 4 modelos de vídeo têm gancho (2,3 s, "// creat.MTT"), fecho (3,6 s, logo da creat), rótulo (x 60, y 330, 2,2 s), chip, legenda, transições, trilha, efeitos sonoros e tabela de zoom idênticos; só os números de ritmo mudam. Nos 108 EDLs: gancho de 2,3 s em 95 de 95; fecho de 3,6 s em 91; os 996 rótulos no mesmo ponto da tela, 939 deles com 2,2 s; o som "embaralha" é 1.026 dos 2.221 efeitos (16 vezes só no filme da academia).
- Onde: `memoria/modelos/{anuncio-produto,daily-vlog,empresa-institucional,evento-reel}.json`; `motor/etapas/resolvedor.py:1330-1339`, `:1370-1374`, `:1393-1402`.

**6. Uma música só, para tudo** · limite · C2
- Prova: a biblioteca no ar tem 1 trilha ("70 Abas", 96 bpm), e ela está nos 108 EDLs: supermercado, loja de motos, academia, loja de informática, bastidor. «Mude a música também» ("marcos 71", v11) saiu com a mesma trilha, no mesmo volume, sem aviso.
- Onde: `motor/etapas/resolvedor.py:561-567` (trilha pedida que não existe vira a primeira da lista, em silêncio).

**7. Grafismo entra no começo do trecho, não na palavra** · defeito · C3
- Prova: no filme da academia (p_2455ef3278, v14), o pedido era «toda vez que eu cito uma máquina, ela tem que aparecer na tela naquele instante». Os 16 rótulos têm 2,2 s e vêm colados desde o começo de cada trecho: "STIFF" fica de 2,6 a 4,8 s e é dito aos 17,8 s; "HACK SENTADO" sai aos 20,4 s e "sentado" é dito aos 24,6 s; "AGACHAMENTO PÊNDULO" sai aos 38,8 s e é dito aos 40,0 s; "SUPINO" sai aos 41,0 s e é dito aos 42,5 s. Em "A LINHA" (v11), "CREDIBILIDADE" entra aos 35,6 s, no começo do trecho. Nos 108 EDLs, 4 camadas terminam antes de começar (rótulo que nunca aparece).
- Onde: `motor/etapas/resolvedor.py:1370-1374` (começo do bloco + 0,2 s + 2,2 s por item); `packages/schemas/direcao.schema.json` (`texto_tela` é só uma lista de textos: o diretor não tem como dizer "na palavra X").

**8. A conferência deixa passar as suas regras e barra por régua sem calibragem** · processo · C5
- Prova: a v14 da academia foi aprovada e entregue com 5 itens que só avisam: "borda preta em 5 planos" e ondulação de 25,9 px aos 32,9 s, legenda com contraste de 1,6:1 em 11 de 20 amostras, 5 legendas sobre rosto e "o ruído some entre os trechos" em 6 pontos. Já a v1 do set foi barrada por «"o que e" 74x no mix (roteiro tem 0x)»: 74 repetições não cabem em 35 s de filme; é a transcrição alucinando em cima da música. Frente de conferência: 8 aprovações em 102 versões conferidas, e cerca de 83 das 162 reprovações eram régua errada.
- Onde: `BLOQUEIA = False` em `motor/etapas/qa/estab_borda.py:34`, `voz_natural.py:24`, `legenda_contraste.py:21`, `legenda_sobre_rosto.py:16` e `cor_medida.py:8`; `True` em `frase_repetida.py:17`, `voz_externa.py:47` e `cobertura_sintonia.py:32`.

**9. Imagem de apoio com gente é proibida na prática, e o filme vira cabeça falando** · mesmice · C5 e C4
- Prova: a regra global «Quem fala aparece falando… sem imagem de apoio sobre a fala» (nascida de um bastidor em 28/11) está no prompt de todo diretor; a checagem `cobertura_sintonia` barra apoio com pessoa que não traga a anotação `cobertura.olhar`, e o contrato da direção não deixa o diretor escrever esse campo (a cobertura só aceita `dur`, `efeito`, `m` e `sobre`). Frente de conferência: 39 reprovações por essa checagem, 34 falsas; 20 de 57 direções já nascem com "quem fala aparece falando o tempo todo". No filme da academia você pediu apoio em vídeo (v6), a v7 trouxe, foi barrada, e a v10 tirou de novo.
- Onde: `motor/etapas/qa/cobertura_sintonia.py:132` e `:272`; `packages/schemas/direcao.schema.json` (cobertura com `additionalProperties: false`); `motor/etapas/conserto_local.py:36` (troca o apoio pelo plano de quem fala) e `:361` (silencia o som do lugar).

### Alto

**10. O diretor não tem onde escolher a forma, e metade do kit está parada** · limite · C2
- Prova: o contrato não tem campo para formato, cor, modelo de grafismo, posição, fonte, cor e peso da legenda, volume da música nem fecho sem logo; as saídas de bloco se limitam a 14 nomes (das 447 transições do índice, 5 aparecem nos filmes, frente de EDLs). 22 dos 41 modelos do kit nem são chamados pelo motor (entre eles gancho2, fecho2, fecho_logo, legenda_adesivo, legenda_letra, legenda_revelada, selo, pilha, revelacao, stats e vitrine). Só 3 dos 8 looks aparecem. A curva de intensidade da trilha que o diretor escreve (`trilha.curva`) não é lida por nenhum código.
- Onde: `packages/schemas/direcao.schema.json`; `packages/kit/kit/modelos/`; `motor/etapas/resolvedor.py` e `motor/etapas/montagem/` (nenhuma leitura de `curva`).

**11. Formato preso no vertical** · limite · C2
- Prova: 108 de 108 EDLs em 1080x1920; o pedido da v8 de "marcos 71" dizia «Manter 4:5». Já era a lacuna 3 de 25/11.
- Onde: `motor/etapas/resolvedor.py:282`; `motor/etapas/direcao.py:53` (o formato do pedido só vira texto no prompt).

**12. O conceito promete o que o motor não faz** · limite · C2 e C4
- Prova: na academia, depois do pedido de criação animada da v13, o conceito prometia «um cartão 3D salta da folha» e o EDL só tem rótulos de texto (frente de filmes); o PDF com as máquinas foi descartado na entrada como vídeo ilegível (frente de conferência). Os modos "ultra" e "com IA" prometem ao diretor «personagens e mascotes da marca» e «cenas geradas por IA», que nenhum código monta. Você só descobre na versão pronta.
- Onde: `motor/etapas/direcao.py:24-33`; `motor/cerebro/prompts/diretor.md:3-9` (não há lista do que existe e do que não existe).

**13. Câmera mecânica: todo plano aproxima, alternando por frase** · mesmice · C2 e C3
- Prova: 3.371 planos nos 108 EDLs: nenhum afasta, e 80% aproximam exatamente 1,02 ou 1,06. O zoom alterna 1,0 e o valor da tabela frase sim, frase não, sem olhar a emoção: o AUGE não mexe no enquadre.
- Onde: `motor/etapas/resolvedor.py:995-997` (alternância), `:966` e `:1031` (aproximação de 1,02 em todo plano), `:777-785` (enquadre de dois pontos, sempre no rosto maior), `:49`.

**14. O título do gancho fica atrás da cabeça** · defeito · C3
- Prova: no comunicado da loja de motos (v5), aos 0,5 s, a cabeça cobre o meio do nome da loja e o "A SE" de "SEGUNDA A SEXTA" (quadro conferido); o mesmo acontece em "A LINHA" e na academia (frente de filmes). O olho de IA viu na loja de motos e anotou só como observação.
- Onde: `motor/etapas/resolvedor.py:28` (`Y_ATRAS = 0.30`) e `:1335-1337` (altura fixa; ninguém mede onde está a cabeça).

**15. Fala acelerada por padrão** · defeito · C3
- Prova: 91 de 108 EDLs com fala a 1,1x ou mais. A v5 do comunicado tinha todas as peças de voz a 1,2x, e você escreveu «Vídeo todo acelerado, fora de tempo». A regra da casa diz "quando ajudar"; o código fez disso o padrão e acelera para caber no tempo.
- Onde: `motor/etapas/resolvedor.py:673-682` (`vel_fala or 1.1`; sobe até 1,2 se o filme passa do alvo); `motor/cerebro/prompts/diretor.md:22` («padrão 1,1 a 1,2»).

**16. Laço de correção sem teto de verdade, e projeto parado no fim** · processo · C5
- Prova: o teto de 2 correções automáticas é devolvido a cada conserto rápido, que pode rodar 8 vezes seguidas: o filme das 3 lojas do supermercado (p_aa0beb1a6e) chegou a 32 versões e "A LINHA" a 19. Dos 5 projetos parados, 3 travaram em régua duvidosa: 0,46 s de som direto (duas vezes) e «"o que e" 2x no ambiente» (frente de conferência).
- Onde: `motor/pipeline.py:14`; `motor/etapas/direcao.py:664` (8 seguidos) e `:757` (devolve o contador).

**17. Ar morto e "clímax" mudo** · defeito · C3
- Prova: em "A LINHA" (v11), o bloco "clímax" de intensidade 5 vai de 30,2 a 33,7 s dentro de um buraco de 4,2 s sem fala (conferido no EDL). O set (v11) abre com 6,5 s perto de −30 LUFS, 16 dB abaixo do resto (frente de filmes). O fecho fica 3,6 s parado e desfocado nos 7 filmes olhados: 12% a 14% de um Reel de 30 s.
- Onde: não existe checagem de energia; `memoria/modelos/*.json` (`fecho.dur` 3,6).

### Médio

18. **Camadas brigam** (legenda por cima do cartão de tela cheia; rótulo com outro número junto do gancho) · defeito · C3 · `motor/etapas/resolvedor.py:1362` (só o chip desvia do gancho).
19. **Cor por palpite:** "loja" em 2.714 de 3.371 planos (80%), inclusive no filme de natureza (frente de EDLs); o diretor não escolhe cor · mesmice · C2 · `motor/etapas/cor.py:159-168`; `motor/etapas/resolvedor.py:815-820`.
20. **Música toca do começo e a virada não cai no auge:** o motor desiste em 54 de 108 EDLs · defeito · C3 · `motor/etapas/resolvedor.py:1758-1797`.
21. **Destaque vermelho fixo sem medir o fundo, e legenda que muda de altura a cada trecho** (contraste de 1,0:1 em "A LINHA" aos 27,4 s, frente de filmes) · defeito · C3 · `packages/kit/kit/modelos/legenda_cinetica.js`; `y_trechos` no resolvedor.
22. **O ULTRA escolhe a direção com menos avisos, não a melhor; o crítico confere regras, não vê quadros e roda em esforço médio** · processo · C2 e C5 · `motor/etapas/direcao.py:399-404`; `motor/cerebro/prompts/critico.md`; `motor/config.py:156`.
23. **O Gemini (e o Claude, quando o contrato vai por texto) não recebe a explicação de cada recurso** · defeito · C2 · `motor/cerebro/anthropic_api.py:44-60`; `motor/cerebro/gemini_vertex.py:289-292`.
24. **Exemplos aprovados escolhidos por ordem alfabética; regra de um tipo vaza para projeto em "auto"** (a assinatura aba71 em 79 de 103 EDLs, inclusive em anúncio de supermercado, frente de direção) · mesmice · C2 e C4 · `motor/memoria/loja.py:263-270` e `:109`.
25. **Ajuste pequeno refaz a direção inteira:** o caminho direto fica desligado com o Claude · processo · C4 · `motor/etapas/ajuste_direto.py:123-124`.
26. **O motor repete 3 vezes erro de código e de cobrança** (TypeError, 400, 401, 402), e a mensagem não separa "erro do editor" de "filme pesado" · processo · `motor/worker.py:181`.
27. **Duas direções na mesma versão** ("A LINHA", v1 e v8): já em conserto na blindagem do motor; falta a conferência recusar EDL diferente do que foi montado · processo · `motor/etapas/qa/__init__.py:650-656`.

---

## O que manter

- **Corte pela palavra.** O diretor cita as palavras exatas de começo e fim, e o motor acha o tempo e o vale de energia. O catálogo traz a fala palavra a palavra, emoção por momento (estado, energia, AUGE), assinatura de voz e ditado. É a base certa: falta usar o mesmo tempo de palavra para grafismo, zoom e som.
- **O cérebro varia quando pode.** As 8 sequências de blocos dos 8 filmes são todas diferentes (frente de EDLs). A mesmice nasce depois do diretor; não é preciso trocar de cérebro.
- **O músculo é bom e está subusado:** kit de 41 modelos em Chromium com GSAP, 447 transições do gl-transitions, máscara de pessoa (título atrás de quem fala), reenquadre pelo rosto, estabilização.
- **Áudio:** voz limpa (DeepFilterNet), ducking, master em −14 LUFS com pico de −1, banco de sons reais com variação nas transições (`SFXV.variar`).
- **Réguas que acertam** (frente de conferência): logo a 100% (6 de 6 reais), olho de IA (16 de 17), zona segura (3 de 3), fala cortada (24 de 32). As 5 medidas das suas regras já existem: falta calibrar e dar conserto.
- **Fluxo:** fila e versões, pré-voo de EDL, conserto rápido sem custo com a guarda de 15/12 (EDL igual não vira versão), "V6 responde a: «…»", livro de gastos, entrega automática no Dropbox.
- **ULTRA com cabeças diferentes** (rivais em outro modelo desde 10/12): manter a ideia, trocar o júri.
- **O padrão da casa** (skills `direcao-ultra-criativa` e `edicao-de-video`) está certo. O problema é que a tabela de vibe existe só como texto de regra; o motor não a executa.

---

## Plano de reconstrução em ondas

Ordem: as ondas 1 e 2 param o estrago e são curtas. A 3 vem antes da 4 e da 5 para que a criatividade nova não seja apagada pelo conserto automático. A 4 vem antes da 5 porque grafismo novo no instante errado continua errado. A 3 pode correr junto da 2 (arquivos diferentes; a lista de checagens em `motor/etapas/qa/__init__.py` fica com a 3). Dentro de cada onda, um escritor por arquivo; o resolvedor (ondas 2, 4 e 5) vai em série. Toda onda fecha com a prova em filme real e o relatório ao dono: o que está bom, o que falta e o que não foi conferido.

Base de custo: cerca de US$ 1 por direção (média das 57 direções medidas pela frente de conferência), ULTRA ≈ 3 a 4 direções, olho de IA US$ 0,09 a 0,22 por versão, música gerada ≈ US$ 0,08 por faixa (Lyria 3 Pro pela fal, `docs/ferramentas-pesquisa-2026-12-15.md`; o mesmo preço do Lyria 3.5 em `docs/creditos-e-descontos.md` da raiz, 29/11).

### Onda 1. O seu pedido manda (C4)

**Objetivo:** todo pedido vira mudança conferida no filme ou recusa dita antes de montar. Nenhuma versão igual à anterior; nenhuma regra para todos sem você.

**O que muda:**
- Leitor do pedido em todo pedido (botão e conversa): classifica em pontual, revisão ou recriação; quebra o texto em itens conferíveis no EDL (formato, sem logo, trilha diferente, volume da música, gancho novo, grafismo na palavra X, velocidade); diz o que não dá ("não existe 3D no kit") antes de rodar. Pedido vago ("vídeo errado") vira uma pergunta de um toque com 3 ou 4 opções ancoradas no filme.
- Sai a cópia por lista de palavras (`preservar_no_ajuste`) e sai o «mantenha IGUAL todo o resto»: o que fica igual é a lista que o leitor devolve e você vê. Recriação ("do zero", "tudo diferente", "refaça tudo", "nada mudou") dirige sem a direção anterior, com os 3 diretores do ULTRA e com a lista do que não pode repetir (gancho, trilha, legenda, transições, conceito).
- Lista viva dos pedidos do projeto, cada um com estado (atendido, em aberto, revogado por você), enviada em toda rodada: correção automática, conserto rápido e remontagem. Defeito técnico nunca vira "simplifique o filme".
- Diferença medida entre a versão nova e a anterior: diferença zero, ou item pedido sem mudança, não monta; volta a você com o porquê.
- Versão que responde a pedido seu não passa por direção automática: falha vira conserto local ou volta a você com a lista.
- Memória: "Pedir ajuste" vale só para o filme; regra da casa só pelo botão "Ensinar à casa", com o texto que você lê e aprova; limpeza das 8 regras (pergunta 3); projeto em "auto" só recebe regra sem tipo; o @ da creat deixa de ser exigido contra pedido seu.

**Prova (refazer 4 pedidos reais no mesmo material):** set «criativo do zero» (v9), comunicado «Vídeo errado» (v4), "marcos 71" v8 e v11. Passa se: (a) 100% dos itens de cada pedido aparecem no cartão como "faço" ou "não consigo porque…" antes de montar; (b) "do zero" muda pelo menos 5 dos 7 campos da assinatura (gancho, fecho, trilha, família de legenda, transições, cor, conceito), hoje 0; (c) 0 versão idêntica à anterior, hoje a v5 do comunicado; (d) 0 regra nova sem o seu toque; (e) nenhuma versão da linhagem perde item já atendido, hoje o @ voltou na v9.

**Risco:** o leitor entender errado (o cartão mostra a lista e você corrige com um toque); uma pergunta a mais antes de rodar.

**Custo de API:** leitor ≈ US$ 0,01 por pedido; prova ≈ 3 direções e 1 recriação em ULTRA ≈ US$ 6 a 8. Economiza a rodada de ajuste que hoje não muda nada (1 em cada 3) e custa uma direção e uma montagem.

### Onda 2. Marca, formato e música deixam de ser impossíveis (C1 e limites)

**Objetivo:** filme de cliente com a cara do cliente; formato e música como você pediu.

**O que muda:**
- Perfil de marca por peça (de quem é o filme: creat.MTT ou cliente), com logo vetorial, @, cores, fontes, palavras de destaque e quem fala. Gancho, fecho, chip, destaque da legenda e paleta saem do perfil, não do modelo de vídeo. Regras e crítico da casa (`r_marca`, `r_alem` "vender a creat", `r_chips_equipe`, `r_fala_base`, `c_arroba_fecho`) só valem em peça da creat. Peça de cliente sem logo para e pede o arquivo. Nova checagem que segura: marca do filme = marca do perfil.
- Formato como campo do pedido (9:16, 4:5, 1:1, 16:9), com o reenquadre pelo rosto que já existe, zona segura e legenda por formato.
- Acervo de 20 a 30 trilhas com ficha (clima, bpm, partes e viradas medidas): metade composta por código, metade gerada (pergunta 2). Trilha pedida que não existe vira aviso, nunca troca silenciosa; pedido de troca sem alternativa vira recusa explicada.

**Prova:** remontar o comunicado (p_374baca961) e o anúncio de produto do supermercado (p_af3f545b3a) com o perfil do cliente: 0 ocorrência de creat.MTT em gancho, fecho, chip, @ e destaque; logo do cliente aprovada na conferência de logo a 100%. "marcos 71" em 4:5: final em 1080x1350 com o rosto dentro da zona segura em 100% dos quadros de amostra (1 por segundo). «Mude a música»: trilha diferente da anterior e das 3 últimas do mesmo cliente.

**Risco:** cliente sem logo vetorial trava o fluxo (é o comportamento certo; pedir no cadastro); trilha gerada por IA não tem exclusividade (o Google não reivindica a faixa, mas pode gerar parecida para outro) e a licença para anúncio pago de cliente ainda não foi lida.

**Custo de API:** código sem custo; acervo ≈ US$ 4 (cerca de 45 faixas geradas no Lyria 3 Pro pela fal para ficar com 15; a fal já tem a sua autorização permanente: preço conferido antes, gasto registrado e informado); remontagens ≈ US$ 1 (olho de IA).

### Onda 3. Conferência a favor do filme (C5)

**Objetivo:** o que você mandou cuidar segura a entrega e é consertado; alarme falso para de travar; conserto corrige sem apagar.

**O que muda:**
- Gabarito de 40 casos marcados no olho, tirados das 162 reprovações e dos 8 filmes entregues. Nenhuma checagem segura a entrega sem precisão medida nele.
- As 5 regras do dono (estabilização, voz natural, contraste da legenda, legenda sobre rosto, pele) passam a segurar, cada uma com conserto automático: reestabilizar com recorte mínimo, tom de sala contínuo sob a fala, contorno ou caixa na legenda, legenda fora do rosto, correção de pele.
- `cobertura_sintonia` vira medida de sincronia da boca só quando o rosto em quadro é o de quem fala (apoio com gente volta a valer); `frase_repetida` e `sons_reais` só acusam o que se confirma no som (forma de onda repetida, mesma janela da fonte), não na transcrição; `voz_externa` pede pelo menos 1 s e palavras fora da fala escolhida.
- Checagens novas: pedido atendido (item por item, com quadros da versão anterior e da nova), retenção (tempo até o primeiro estímulo, maior trecho sem novidade, convite no fim), taxa de fala, gaguejo curto e variedade contra os últimos filmes.
- Olho de IA cedo e junto das outras; todos os achados numa correção só.
- Conserto nunca reduz camadas criativas; se a única saída é apagar, vai ao diretor ou a você.
- Teto real: 2 voltas no total, contando o conserto rápido; a mesma checagem no mesmo ponto duas vezes para o laço. Depois disso, a melhor versão vai para "0 - Para aprovar" com a lista e o quadro de cada item, e você libera item por item.
- Erro de código e de cobrança não repete; a mensagem diz "erro do editor, não do seu filme".

**Prova:** no gabarito, cada checagem que segura com precisão de pelo menos 90% e pelo menos 80% dos defeitos reais achados; nos 8 filmes entregues remontados, contraste de pelo menos 3:1 em 90% das amostras e nenhum "ruído some" depois do conserto; no máximo 2 versões por pedido (hoje "marcos 71" fez 9 versões para 3 pedidos e nenhuma foi entregue); 0 projeto parado sem versão para aprovar.

**Risco:** segurar antes de calibrar cria laço novo (a frente que assistiu não viu nos quadros a "borda preta" que a checagem acusou: medir antes de confiar); a medida de boca em CPU pode ser lenta.

**Custo de API:** olho de IA cedo em toda versão, US$ 0,09 a 0,22; conferência do pedido ≈ US$ 0,10 a 0,20 por versão; prova nos 8 filmes ≈ US$ 3. O gabarito é trabalho da sessão, sem API.

### Onda 4. Tudo no instante e no lugar medidos (C3)

**Objetivo:** cada grafismo, apoio, zoom e som entra na palavra que nomeia; nada se sobrepõe; título legível; nenhum ar morto.

**O que muda:**
- Âncora obrigatória no contrato (`na_palavra`: as palavras exatas, como já é feito no corte) para texto de tela, apoio, zoom de impacto, efeito sonoro e palavra em tela. O resolvedor posiciona em palavra − 0,1 s pelo tempo da legenda. Sem âncora é erro da direção, não posição padrão; palavra não achada vira aviso.
- Grade única de camadas com colisão por tempo e caixa (o medidor de caixas de texto já existe): legenda sai de baixo de cartão opaco; rótulo respeita a janela do gancho; validador recusa camada que termina antes de começar.
- Gancho: altura e escala escolhidas pela máscara da pessoa (pelo menos 90% das letras visíveis em todo quadro) ou sem o efeito "atrás".
- Destaque com cor escolhida pelo contraste medido no fundo; altura da legenda fixa dentro do plano e trocada só no corte.
- Energia por segundo (volume e movimento): buraco de mais de 1 s sem fala, som desenhado ou movimento reprova, salvo pausa declarada. Fecho de no máximo 2 s, com movimento.
- Música entra pela parte que casa com o auge (emenda por compasso ou entrada atrasada), e a curva da trilha vira automação de volume.
- Fala a 1,0 por padrão; acelerar só por decisão do diretor, trecho a trecho, nunca para caber no tempo (para caber, corta fala).

**Prova:** no material da academia (pedido da v13), diferença entre a entrada do grafismo e a palavra de no máximo 0,4 s em 100% das máquinas citadas (hoje 6 de cerca de 10 erram de 1,6 a 15 s); 0 camada que termina antes de começar e 0 caixa de texto sobreposta nos 8 filmes remontados (hoje 4 camadas negativas nos 108 EDLs); título do gancho pelo menos 90% visível de 0 a 2,3 s em 3 filmes com fala; nenhum trecho de mais de 1 s sem som nem movimento fora de pausa declarada; virada da música a menos de meia batida do auge em pelo menos 80% dos filmes (hoje o motor desiste em metade).

**Risco:** nome próprio mal transcrito impede achar a âncora (cai no começo da frase com aviso; o vocabulário confirmado ajuda); direção maior, mais tokens.

**Custo de API:** código; refazer a direção da academia em 1 a 2 direções ≈ US$ 2; olho de IA ≈ US$ 0,50.

### Onda 5. Cada filme com a sua cara (C2)

**Objetivo:** fim da mesmice. Dois filmes de nichos diferentes não dividem gancho, fecho, legenda, música, cor nem rótulo; o diretor escolhe a forma pela emoção.

**O que muda:**
- Os "modelos de vídeo" viram linguagens de verdade (6 a 8), cada uma com tipografia, paleta, grafismos permitidos, banco de transições, curva de câmera, densidade de texto e mixagem próprios.
- O contrato abre: cor por bloco, modelo de grafismo do kit, transição de uma lista curada por linguagem (das 447), família, cor e peso da legenda, volume da música, fecho com logo, só texto ou nenhum, e câmera por momento (parado, afastar, punch no AUGE, deriva lateral, troca de eixo). Sai a alternância automática de zoom e a aproximação padrão.
- Caixa de ferramentas escrita no prompt (o que cada recurso faz, quando usar e quando não usar), igual para Claude e Gemini; o diretor só promete o que existe, e o crítico reprova conceito que depende de recurso inexistente.
- Memória contra repetição: o motor recusa a mesma família de gancho, fecho, legenda e trilha dos últimos 3 filmes do mesmo cliente e dos últimos 5 no geral; exemplos aprovados escolhidos por semelhança e diversidade, guardando a ideia, não a receita de transições.
- Júri do ULTRA com nota por critério (gancho, retenção, aderência ao pedido, novidade, verdade); aviso técnico só desempata. Crítico adversarial que vê quadros-chave.
- Grafismo de produto citado na fala (imagem ou PDF do cliente animado na palavra), com o kit e o `toon-3d`.

**Prova:** 5 filmes de nichos diferentes (comunicado, supermercado, academia, bastidor, loja de informática) dirigidos de novo: semelhança da assinatura visual entre pares de no máximo 30% (hoje cerca de 100% em gancho, fecho e trilha); pelo menos 20% dos planos parados ou afastando (hoje 0 afastando); punch só no AUGE marcado; nenhum grafismo, transição ou som igual duas vezes seguidas; teste cego com você: a versão nova vence em pelo menos 4 de 5 pares.

**Risco:** mais liberdade, mais chance de erro visual (por isso as ondas 3 e 4 vêm antes); modelos do kit nunca usados podem ter defeito (cada um entra com prova em quadros); prompt maior.

**Custo de API:** 5 filmes em ULTRA ≈ US$ 15 a 20; depois, por filme, o mesmo de hoje.

**Total das provas:** cerca de US$ 30 a 40 de API nas cinco ondas, mais US$ 0,20 a 0,40 por versão daqui em diante (olho de IA cedo e conferência do pedido), cobertos pela rodada de ajuste inútil que deixa de existir.

---

## O que depende de você (3 perguntas)

1. **Em filme de cliente, a creat.MTT aparece?** Recomendo: não aparece dentro da peça (nem logo, nem @, nem "// creat.MTT"); o crédito vai no texto do post, e só se o cliente aceitar. Sem a logo vetorial do cliente, o editor para e pede o arquivo. (Pergunta já feita em 25/11, lacuna 10, ainda sem efeito no motor.)
2. **Trilha feita por IA serve para anúncio pago de cliente, ou a casa assina trilha humana?** Recomendo: o acervo de 20 a 30 trilhas sai já (metade composta por código, grátis; metade no Lyria 3 Pro pela fal, que tem a sua autorização permanente, cerca de US$ 4 com o descarte) e vale para Reel, bastidor e comunicado. Para anúncio pago de cliente, a casa lê a licença antes; trilha humana paga (Epidemic Sound Pro, US$ 203,88 por ano, preço de 29/11) só se a licença não cobrir ou se o cliente exigir.
3. **Posso apagar as 8 regras que nasceram de reprovação e fazer o "Pedir ajuste" valer só para o filme?** Recomendo: sim. A grafia confirmada da marca das máquinas fica como vocabulário. Regra para todos os filmes passa a nascer só no botão "Ensinar à casa", com o texto que você lê e aprova.

---

## Como este diagnóstico foi conferido

- Cinco frentes: filmes assistidos quadro a quadro (4 entregues; os reprovados só pelo EDL), 108 EDLs medidos em 8 projetos, código da direção, ajustes (37 EDLs antes e depois de cada pedido) e conferência (109 versões). Os achados repetidos foram juntados nas cinco causas.
- Os mais graves foram conferidos de novo no código e nos dados do ar, e todos se sustentaram: (1) grafismo fora da palavra: `motor/etapas/resolvedor.py:1370-1374` e os 16 rótulos da academia v14 contra o tempo de cada palavra; (2) "do zero" sai igual: `motor/etapas/direcao.py:279-302`, `:345`, `:429` e o set v9, v10 e v11 comparados campo a campo; (3) uma música só: biblioteca do ar com 1 trilha, `resolvedor.py:561-567`, 108 de 108 EDLs; (4) marca da casa em peça de cliente e @ devolvido pela conferência: modelos, `r_marca`, `c_arroba_fecho`, "marcos 71" v8 para v9, quadros de 0,5 s e 27,5 s do comunicado; (5) regras do dono que só avisam: `BLOQUEIA` nos arquivos e os qa.json da academia v14 e do set v1. Também conferidos: as 8 regras globais na memória do ar, o campo `olhar` que o contrato não aceita, o comunicado v4 igual à v5, o clímax mudo de "A LINHA" v11, o destaque vazio da v6 do comunicado e a recontagem dos 108 EDLs (formato, logo, @, rótulos, zoom, cor, velocidade, fecho, gancho).
- Descartado ou corrigido:
  - "O crítico usa o mesmo modelo do diretor": desatualizado; desde 10/12 usa outro modelo (`motor/config.py:150`, `motor/cerebro/anthropic_api.py:473`). Fica de pé só que ele não vê quadros, roda em esforço médio e confere regras em vez de julgar (item 22).
  - "Erro de código derrubou 17 montagens de 'A LINHA'": já corrigido (commit 2fced6a). Fica a lição do item 26.
  - "Borda preta em 5 planos" na academia entregue: o número é da própria checagem, e a frente que assistiu não viu a borda nos quadros de amostra. Não entra como defeito visto; entra como motivo para calibrar antes de segurar (onda 3).
  - Chip com cargo de dono do cliente no filme do supermercado: não foi confirmado quem fala; fora do diagnóstico.
  - "23 grafismos nem citados no motor": a recontagem deu 22 de 41.
  - "Ajuste direto morto": é verdade, mas é escolha escrita no código para quando o Claude dirige; entra como médio (item 25), não como defeito.
  - "Duas direções em corrida": real e já em conserto na blindagem do motor; fica só o que falta (item 27).
