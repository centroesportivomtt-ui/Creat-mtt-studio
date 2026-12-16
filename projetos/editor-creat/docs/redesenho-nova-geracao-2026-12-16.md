# Redesenho nova geração: Contagem Conferida (16/12/2026, rodada 4)

Especificação da Designer de Interface (Paleta). Parte do Lápis Vermelho e mostra na tela os 9 itens que o editor ganhou entre 15 e 16/12. Vencedor do júri: **Contagem Conferida (15,3)**, com enxertos do Copião de Bolso (14,5) e da Mesa de Montagem (13,2). A rodada 4 fecha as 26 faltas do crítico independente (lista no fim, seção 9).

- Maquete navegável: `/tmp/claude-0/-home-user-Creat-mtt-studio/ad8f0fe1-d4e8-55dc-a48f-0be374d2f17f/scratchpad/redesenho/maquete/index.html` (abre em `#mapa`; cada caso triste tem endereço próprio, por exemplo `#versoes~perdeu`). É do scratchpad: some se a sessão for limpa. Antes de construir, copiar para `projetos/editor-creat/docs/maquetes/` (decisão de quem constrói). A versão anterior ficou em `maquete/index-r3.html`.
- Prints da rodada 4: `.../scratchpad/redesenho/prints/r4/` (172 combinações de tela, tamanho e tema) e as medidas em `.../redesenho/r4/relatorio.json`. Scripts: `r4/medir.cjs` (texto, alvo, contraste, corte, rolagem, âmbar), `r4/claro.cjs` (contraste medido em pixel com filme claro), `r4/contagem.cjs` (contagem quadro a quadro e com movimento reduzido).
- Nada em `apps/web` nem no motor foi alterado. A outra equipe mexe agora em `Projeto.tsx`, `estadoUnico.ts`, no esquema da direção e no resolvedor. Por isso esta tela nasce em pasta própria (`componentes/copia/`) e só é ligada no `Projeto.tsx` depois do merge deles.
- Números de versão nesta especificação são os que o dono vê (`numero_mostrado`): V1 e V2. O número técnico do motor (v11, v12) nunca aparece.

---

## 1. Conceito em 5 linhas

1. Toda versão chega como cópia de cinema: a contagem de ponta (6, 5, 4, 3, 2) passa por cima do primeiro quadro do filme. Cada número é uma conferência **medida no filme pronto**: pedido, gancho, ritmo, novidade, verdade.
2. No 2, o lápis vermelho circula o número e o filme acende. Dura no máximo 2 s, roda uma vez por versão, qualquer toque pula, e com movimento reduzido não roda.
3. Os tiques da contagem viram o veredito embaixo do filme: «5 de 5» circulado, «conferências passaram.» e, na linha de baixo, a comparação com a anterior em palavras («Ficou melhor que a V1.»). Uma fração só na tela, sempre com o nome da coisa.
4. O filme nunca leva texto da tela por cima. Ele fica inteiro, com o próprio quadro desfocado enchendo a tela atrás (luz ambiente) e um véu escuro nas duas margens. Na margem esquerda, a borda da película (linguagem, tempo, play). Na direita, 4 gavetas: Pedido, Ideia, Feito com, Versões.
5. Enquanto confere, a tela mostra o material bruto do dono em negativo, com a contagem parada em «conferindo». Tentativa que falha não muda nada na tela. Se travar depois de 3 tentativas, sobe uma pergunta só, com o material do dono, escrita pelo motor.

Ousadia em um lugar só: a contagem com o lápis. O resto é calmo.

### O que veio de cada conceito

| De onde | O que entrou |
|---|---|
| Contagem Conferida (vencedor) | A contagem como revelação; o veredito de um olhar; o Boletim inteiro dentro da gaveta Pedido; a âmbar que troca de trabalho (Assistir vira Aprovar); o til de ressalva. |
| Copião de Bolso | Filme grande e, ao tocar o play, de borda a borda; 4 gavetas de um toque no trilho direito; «Segure o filme e veja o que fiz»; «Ouvir 3 s» na pergunta; «Me avise» na espera; Marcar com microfone como segunda ação neutra. |
| Mesa de Montagem | A pergunta única inteira (vídeo 3 aos 0:44, lápis na boca, «muito» sublinhado, linha de calma, uma âmbar); as regras duras da espera; numeração só das versões mostradas; «Seu vídeo original» no segurar; a ponta do rolo na gaveta Ideia; a fita com as notas do diretor no computador; o chip «Usado em» no Acervo. |

### O que os jurados criticaram e como foi resolvido

| Crítica | Solução |
|---|---|
| Contagem de 5 s vira pedágio | 1,9 s (5 × 300 ms + 400 ms), uma vez por versão, qualquer toque pula, movimento reduzido mostra pronto. |
| Filme pequeno | O palco mede a si mesmo: o filme é o maior 9:16 que cabe entre as margens no espaço que sobra (254 × 452 no iPhone 390 × 664). De borda a borda ao tocar o play. |
| Interface por cima do filme | Nada de texto em cima do filme parado. |
| Contagem ilegível (rodada 4) | Durante a contagem, uma palavra por número («GANCHO»), em Anton 30. A medida de cada conferência fica na gaveta Pedido, para ler com calma. |
| «ETAPA 5 DE 6 · AJUSTANDO» denuncia tentativa | Não existe «Ajustando». A régua para em «Conferindo» até a versão passar. |
| Dois botões gritando | Uma âmbar por tela, medida em todas as 172 combinações. |

---

## 2. Tokens

Partem de `apps/web/app/globals.css`. Nada muda de cor. Entram tokens novos e o palco passa a medir a si mesmo.

### Cor (sem mudança de valor)

| Token | Escuro | Claro | Trabalho |
|---|---|---|---|
| `--cor-lapis` | `#E8261C` | `#E8261C` | traço do lápis, luz NO AR, Aba 71. Nunca erro. |
| `--cor-vez` / `--cor-sobre-vez` | `#F2A516` / `#17130A` | igual | a única ação principal da tela |
| `--cor-fundo` | `#0E0D0C` | `#F2F1ED` | |
| `--cor-superficie` / `-2` | `#181614` / `#221F1C` | `#FFFFFF` / `#E9E7E2` | gaveta, chip, botão secundário |
| `--cor-linha` | `#34302B` | `#D6D3CC` | divisória de 1 px |
| `--cor-tinta` / `-2` / `-3` | `#F4F1EA` / `#A9A399` / `#8C857A` | `#111111` / `#57534C` / `#6E6A63` | |
| `--cor-lapis-texto` | `#FF4A3D` | `#C81E18` | vermelho em texto |
| `--cor-vez-texto` | `#F6B73C` | `#8A5300` | âmbar em texto, til de ressalva |
| `--cor-ok` / `--cor-sobre-ok` | `#7CC98F` / `#06150C` | `#1F6B35` / `#FFFFFF` | só aprovado e entregue |
| `--cor-pelicula` | `#050505` | `#111111` | |

A tela do projeto é película: fica escura também no tema claro (classe `.pelicula`). A `.pelicula` redefine **todos os pares**, inclusive os «sobre»: sem `--cor-sobre-ok: #06150C` nela, o disco «TR» do aprovado ficava branco sobre verde claro (1,98:1) no tema claro. Acervo e Ferramentas seguem o tema.

Texto claro sobre a película usa `#C9C3B8` quando é apoio na margem (borda, veredito), não `--cor-tinta-2`, porque fica sobre a luz ambiente e não sobre fundo liso.

### Tokens novos

| Token | Valor | Para quê |
|---|---|---|
| `--t-rotulo` | `14px` | substitui `--t-dado` (13) em toda tela nova; piso de 14 |
| `--t-contagem` | `clamp(96px, 30vw, 140px)` | o número da contagem (Anton) |
| `--d-numero` | `300ms` | um número da contagem |
| `--lateral` | `68px` (62 abaixo de 380 de largura, 58 abaixo de 340) | as margens do filme no celular (borda e trilho) |

### O palco mede a si mesmo (rodada 4)

A rodada 3 calculava a altura do filme subtraindo um `--rodape` fixo por estado. Quando o texto quebrava numa linha a mais (360 e 320 de largura, título longo), o rodapé crescia e caía em cima do filme («Entregue» sobre o filme, veredito cortado). Agora:

```css
.projeto { display: flex; flex-direction: column; height: 100dvh; }
.topo, .rodape, .barra { flex: none; }            /* cada um com a altura do próprio conteúdo */
.palco { flex: 1; min-height: 0; container-type: size;
  --fh: min(100cqh, calc((100cqw - 2 * var(--lateral)) * 16 / 9));
  --acima: calc((100cqh - var(--fh)) * .7);       /* a sobra vai 70% para cima: a leitura fica perto do filme */
  --abaixo: calc((100cqh - var(--fh)) * .3); }
.filme { position: absolute; left: 50%; top: var(--acima); height: var(--fh); aspect-ratio: 9/16; transform: translateX(-50%); }
.borda { top: var(--acima); bottom: var(--abaixo); }   .trilho { top: var(--acima); }
```

Unidades de contêiner (`cqh`, `cqw`) funcionam no Safari 16 em diante. Nenhuma conta em JavaScript.

### Tipografia (sem fonte nova)

- Anton: nome do projeto (20, até 2 linhas, a data nunca quebra no hífen), número da contagem, palavra da contagem (30), «BASTIDOR VIVO» na ponta do rolo (44), V2 nas versões (26), marca de borda (14).
- JetBrains Mono: só número, tempo e rótulo em caixa alta, sempre a 14. Nunca frase.
- system-ui: frase do que mudou 17/600, título de gaveta 22/600, item 17/600, apoio 15.
- Montserrat Black (declarada com `font-weight: 900`): Aba 71 a 19 (texto grande: o branco sobre o vermelho da marca passa de 3:1 sem mudar o vermelho) e iniciais do disco a 14.

### Espaço, raio, sombra

Os mesmos: 4/8/12/16/24/32/48; raio 4 (quadro), 10 (botão, cartela), 16 (gaveta), pílula. Sombra só na gaveta e no filme.

### Movimento

Os mesmos tokens (`--d-toque 120`, `--d-troca 240`, `--d-gaveta 360`, `--d-revela 400`, `--d-traco 600`) mais `--d-numero 300`. Com `prefers-reduced-motion`: a contagem **não roda** (o JavaScript confere `matchMedia` antes de começar e mostra o veredito pronto), o lápis aparece desenhado, a luz de mesa para. Medido: com movimento reduzido, aos 300 ms a tela já não está contando.

---

## 3. Telas

Textos exatos entre aspas. Nenhum leva travessão, sigla ou nome técnico.

### 3.1 Projeto no celular, pronto para aprovar (390 × 664, nada rola)

De cima para baixo:

1. **Topo, 56**: voltar de 44 («Voltar para Projetos»), nome em Anton 20 («REEL SUPER KAL 15-12»; se não couber, quebra em duas linhas, com a data inteira na segunda), luz de estado em pílula com uma palavra («PRONTA», ponto verde; o número da versão está na borda), som do filme de 44 (some abaixo de 380 de largura; o som liga no play).
2. **Palco** (o que sobra):
   - Atrás, a **luz ambiente**: o quadro atual desfocado 30 px, brilho 32 %, com véu escuro de 96 px nas duas margens e embaixo. Medido em pixel com filme todo branco: o pior texto da margem fica em 5,17:1.
   - O **filme** 9:16 inteiro, raio 4, sombra; barra de progresso de 4 px na borda de baixo.
   - **Borda da película** (margem esquerda): marca vertical em Anton 14, «BASTIDOR VIVO · V2 · SUPER KAL» (a linguagem em vermelho; em palco baixo, abaixo de 380 px, só «BASTIDOR VIVO»); tempo «0:00», «de 0:44», o bloco atual em vermelho («GANCHO», «CONTEXTO», «VIRADA», «AUGE», «CONVITE») e o play de 44.
   - **Trilho** (margem direita), bola de 44 com rótulo de 14 embaixo (quebra em duas linhas se precisar): «Pedido» (tique vermelho, **sem número**), «Ideia» (as 4 cores da linguagem), «Feito com» (a prova do filtro de cor), «Versões» (a anterior em Anton, «V1»), «Lápis».
3. **Leitura** (logo abaixo do filme, altura do conteúdo):
   - Frase do que mudou, 17/600, até 2 linhas: «Desde a V1: **música mais leve** e o gancho agora pergunta.» Na primeira versão: «Primeira montagem do seu pedido.»
   - Veredito (botão inteiro, abre Pedido): «5 de 5» circulado a lápis, «**conferências passaram.**» e, embaixo, a linha da comparação (3.4, Versões, tabela de casos).
4. **Barra, 64**: âmbar «Assistir a V2» · secundário «Marcar» (microfone) · Conversa (48, só ícone). Abaixo de 380 de largura, «Marcar» vira só o ícone (com `aria-label`).

A âmbar troca de trabalho: no play, o filme abre de borda a borda, o topo flutua por cima, a borda, o trilho e a leitura somem, e a âmbar vira «Aprovar a V2» (claquete).

### 3.2 A cópia chega conferida (momento-assinatura)

Quando: a primeira vez que o dono abre uma versão que acabou de passar. Uma vez por versão, guardado no navegador (`copia-vista-<projeto>-<versão>`; se o armazenamento falhar, não repete na mesma sessão e a tela funciona igual).

**Fonte única (decisão da rodada 4).** Os 5 critérios vêm das checagens **medidas no filme pronto**, nunca das notas que o diretor deu ao plano antes de montar. É a mesma conta dentro e fora do ULTRA:

| Número | Palavra na contagem | Medida que aparece na gaveta Pedido | De onde vem |
|---|---|---|---|
| 6 | PEDIDO | «4 de 4 itens feitos.» | `qa.json`, checagem `pedido_atendido` (itens `atendido` sobre os conferidos) |
| 5 | GANCHO | «A primeira troca de imagem vem aos 0,4 s.» | `qa.json`, checagem `retencao`, `valor.primeiro_estimulo_s` |
| 4 | RITMO | «Nenhum trecho parado por mais de 2,8 s.» | `qa.json`, `retencao`, `valor.maior_trecho` |
| 3 | NOVIDADE | «Nada igual aos 3 últimos filmes do Super Kal.» | `qa.json`, checagem `variedade` |
| 2 | VERDADE | «As 6 conferências de acabamento passaram:» e as 6 promessas | `qa.json`: `fala_cortada`, `voz_externa`, `tom_sala_sem_voz`, `legenda_x_fala`, `estab_borda`, `fatos`; e avisos de `frase_repetida` e `marca_da_peca` |

Regra do tique: conferência que passou sem aviso = tique cheio; passou com aviso (checagem que avisa e não segura) = til âmbar e a frase do aviso no lugar da medida («A trilha Amanhecer também entrou no filme de 02/12.»); medida que não existe nesta versão (checagem ausente ou marcada «pelo EDL») = tique tracejado e «não medido nesta versão», e não conta no «de 5». A tela nunca escreve um número que não está no `qa.json`.

As notas do diretor (`notas_do_juri` em `direcao.py`) ficam só na gaveta Ideia, com a etiqueta «nota do plano, dada antes de montar».

| Tempo | Vê | Ouve (só com o som da ilha ligado, −18 dB) |
|---|---|---|
| 0,0 s | Primeiro quadro em preto e branco, 14 % de brilho, desfocado. Líder de cinema (dois aros, cruz, âmbar varrendo). «6», «PEDIDO». 5 tiques apagados. | tique seco (40 ms) |
| 0,3 s | «5», «GANCHO». O tique do pedido acende (o tique de cada conferência acende quando ela passa, isto é, quando entra o número seguinte). | tique |
| 0,6 s | «4», «RITMO». 2 tiques acesos. | tique |
| 0,9 s | «3», «NOVIDADE». 3 acesos. | tique |
| 1,2 s | «2», «VERDADE». 4 acesos; o lápis circula o 2 (600 ms) e o 5º tique acende aos 1,4 s. | risco de lápis (60 ms) |
| 1,6 s | O líder some, o filme acende em cor (400 ms), a luz ambiente volta. O círculo do veredito se desenha. | silêncio |
| 1,9 s | A dica sobe por 3,5 s acima da leitura: «Segure o filme e veja o que fiz». | |

«Toque para pular» (44) e um toque em qualquer ponto vão direto para 1,6 s.

Com ressalva: o tique daquele número fica âmbar em til, o veredito diz «4 de 5» / «**conferências sem ressalva.**» / «A trilha repete um filme recente.» Não é bloqueio: a versão já passou em tudo que segura.

### 3.3 Segurar o filme (o lápis)

Segurar 450 ms (ou o botão «Lápis» do trilho, acessível por teclado): borda vermelha de 2 px no filme e o lápis desenha, em 600 ms, o que o editor fez naquele segundo (círculo no rosto, «segue o rosto»; traço sob o título, «entrou na palavra 0:01,2», com o tempo em `#A3150F` sobre o papel claro, 6:1). No lugar da leitura, a faixa «NESTE SEGUNDO O título entra na palavra «sacola». A câmera anda junto e para na frase forte.» e os chips «O filme» / «Seu vídeo original». Só oferece o original quando há quadro bruto a até 0,5 s do segundo do plano.

### 3.4 Gavetas (folha de 90 % no celular, coluna fixa no computador)

Cabeça: uma linha de 48 com «DENTRO DA V2», a alça e o fechar de 44 (o fechar nunca fica por cima das abas); embaixo, as abas em grade de 4 colunas iguais, 44 de altura: «Pedido» · «Ideia» · «Feito com» · «Versões». Abaixo de 350 de largura, grade 2 × 2. Nenhuma aba rola de lado.

**Pedido** (o Boletim)
1. «Seu pedido, item a item» e o pedido entre aspas.
2. Um item por linha, com o estado do motor (`qa/pedido_atendido.py`):

| Estado no motor | Na tela | Texto de exemplo |
|---|---|---|
| `atendido` | tique cheio | «Música menos triste» · «Antes: **70 Abas**, pesada. Agora: **Amanhecer**, mais leve.» · ouvir |
| `nao_conferivel` | tique tracejado + «FEITO, SEM RÉGUA» | «Fiz: abre com «O que vai nessa sacola?». Não tenho régua para conferir, porque a V1 abria sem gancho.» |
| `avisado` | círculo vazio + «AVISEI ANTES» | «Avisei antes de montar que não dá: a fala do cliente sozinha tem 46 s. Ficou com 47 s.» |
| `desfeito` | seta de volta âmbar + «VOLTOU AO QUE ERA» | «Feito na V1, mas voltou na V2. Se não foi você quem pediu, toque em Refazer.» · secundário «Refazer» (vira pedido) |
| `nao_atendido` | não aparece em versão mostrada | segura a entrega; se travar 3 vezes, vira a pergunta única (3.5) |

3. «O QUE A CONTAGEM CONFERIU» · «Medido no filme pronto, depois de montar.» · as 5 conferências da tabela de 3.2, com tique, til ou tracejado e a medida; sob Verdade, as 6 promessas.
4. «FICOU MELHOR QUE A V1?» · frase do júri cego e a tabela Ponto | V1 | V2, nota vencedora circulada (casos na tabela de Versões).

**Ideia**
1. «A ideia deste filme».
2. A ponta do rolo: «LINGUAGEM DO FILME · 1 DE 8», «BASTIDOR VIVO», as 4 cores com nome, a ficha em palavras (Letra, Câmera, Corte, Som, Fecho) e «Por que esta: …».
3. «Não usei Oferta de varejo: não há preço para bater no tempo da música.»
4. «3 DIRETORES, 1 ESCOLHIDO» · «Nota que cada um deu ao plano, antes de montar. A contagem do filme pronto é outra conta, medida depois.» · por diretor: nome, média (a vencedora circulada e «VENCEU»), a ideia, as 5 notas. Nas perdedoras: «Fazer a próxima com esta ideia». Fora do ULTRA: título «O diretor deste filme», apoio «Fora do ULTRA, um diretor só. A nota é do plano, dada antes de montar.», sem «venceu» e sem botão.
5. «NÃO REPETI DOS ÚLTIMOS FILMES»: itens riscados com traço fino (1,5 px, para o título continuar legível) e o porquê; «Repeti de propósito: o vermelho do Super Kal. É a marca dele.»

**Feito com**
1. Uma linha por recurso do acervo, miniatura 56 × 70 **diferente por tipo**: filtro de cor mostra a prova (metade original, metade com o filtro); textura mostra o recorte ampliado onde o grão aparece; legenda mostra «Aa» no estilo; trilha mostra a capa; imagem achada mostra o quadro bruto. Itens: «Cinema quente 35%», «Grão fino 6%», «Palavra que acende» (vermelho), «Amanhecer», «cliente com a sacola» («Achei no seu vídeo 2, aos 0:08.»).
2. «QUEM FEZ CADA PARTE»: função e o porquê do roteador, com o nome da ferramenta e uma palavra de apoio («Whisper, programa aberto de transcrição. Grátis, e a melhor nota entre os que funcionam no nosso servidor.»). «Ver todas as ferramentas ›».
3. «LEVAR PARA O SEU PROGRAMA» · «A montagem inteira, editável, para mexer no seu computador.» · duas linhas informativas: «Premiere Pro · Abre a montagem como está» e «DaVinci Resolve e Final Cut · Abre a montagem como está» · «A legenda em texto e um leia-me vão junto. As gravações são as suas, pelos mesmos nomes.» · secundário «Mandar para a pasta 7 do Dropbox» (ícone de pasta, nunca seta de baixar) · depois de mandado: «Já está em «7 - Projeto editável» desde …». **After Effects não aparece**: o motor não gera arquivo para ele (`exportar_editavel.py` grava `.fcpxml`, o xml do Premiere, `.srt` e o leia-me). Volta quando existir arquivo próprio.

**Versões**
1. «Versões» e o júri cego em frase, conforme o caso:

| Caso (`juri_cego.json`) | Linha do veredito na tela pronta | Frase na gaveta | Extra |
|---|---|---|---|
| nova ganhou | «Ficou melhor que a V1.» | «Julguei a V2 e a V1 sem saber qual era qual. A V2 ficou melhor no gancho, no ritmo, no pedido e na novidade. Empate na verdade.» | «Comparar no mesmo segundo» |
| empate | «Empatou com a V1.» | «Julguei as duas sem saber qual era qual: empate. A V2 ganhou no gancho e perdeu no ritmo.» | idem |
| nova perdeu (o júri só avisa, nunca segura) | til âmbar + «A V1 foi melhor no ritmo.» | «… A V1 ficou melhor no ritmo e na novidade.» + caixa com til: «Mostro a V2 porque ela passou em todas as conferências e faz o que você pediu. A V1 continua aqui, se você preferir.» | «Comparar no mesmo segundo» em destaque; a V1 ganha o selo «MELHOR NO RITMO» na lista |
| critério fora da comparação (`fora_da_comparacao`) | como ganhou ou empate | a frase cita só os pontos comparados + «Comparei 3 pontos de 5. Pedido e novidade ficam de fora: a V1 é de antes dessas conferências.» | na tabela, a linha diz «não deu para comparar» |
| primeira versão (sem anterior) | «Primeira versão do seu pedido.» | «V2 é a primeira. Ainda não há com o que comparar.» / no Pedido: «É a primeira versão. Da próxima em diante, comparo cada versão nova com a anterior sem saber qual é qual.» | sem tabela |

2. «TODAS»: miniatura 52 × 92, «V2» com selo «PRONTA», a origem em frase, «Ver ›»; «V1» «Primeira montagem. Abria com «Um alô pro Super Kal».»
3. «Só ganha número a versão que passou em tudo. Tentativa que não passou não aparece.»

**Conversa** (folha própria, aberta pelo ícone da barra em qualquer estado): rodadas agrupadas por versão («Rodada da V1 · Seu pedido · montada e conferida», recolhida; «Rodada da V2», aberta), falas do dono à direita com a origem («VOCÊ · ÁUDIO DE 9 S», «VOCÊ · MARCOU 0:25») e do editor à esquerda; embaixo, campo «Escreva ou segure o microfone» e microfone de 48.

### 3.5 Estados do projeto (celular)

| Estado | Luz do topo | Palco | Rodapé | Barra |
|---|---|---|---|---|
| **Trabalhando** | «NO AR 06:40» vermelho piscando | sem palco: a tela toda vira a mesa | régua de 6 etapas, «ETAPA 4 DE 6 · MONTANDO», «Linguagem escolhida: Bastidor vivo», a frase da linguagem; «DO SEU MATERIAL» · «Circulei o que abre o filme. Risquei o que ficou fraco.» · folha de contato 4 × 2 só com **quadros brutos** do dono (3:4, com «Vídeo 1», «Vídeo 3»); «JÁ DECIDIDO»: Linguagem, Gancho, Trilha, Tamanho com tique, «Montar o filme» e «Conferir antes de te mostrar» com círculo vazio. Em tela baixa a mesa rola por dentro. | disco «FA» girando, «Faísca montando» / «HÁ 6 MIN», «Me avise», Conversa |
| **Conferindo antes de te mostrar** | «NO AR 04:12» | o primeiro quadro **do material bruto** em negativo, luz de mesa âmbar, líder parado «conferindo» (nunca quadro da tentativa, que tem título e legenda) | régua parada em «Conferindo»; «Conferindo antes de te mostrar»; «A nova versão só aparece quando passar em tudo.»; as 6 promessas em círculos vazios. Depois de 10 min, uma linha com filete âmbar: «Ainda conferindo. Prefiro demorar a te mostrar com erro.» | disco «LU», «Lupa conferindo» / «HÁ 4 MIN», «Me avise», Conversa |
| **Pronto para aprovar** | «PRONTA» verde | 3.1 | 3.1 | 3.1 |
| **Precisa de você** | «SUA VEZ» âmbar | o material do dono, nunca a tentativa: o quadro de «SEU VÍDEO 3 · 0:44» recortado com a **boca no centro** e o lápis circulando a boca | folha (sem alça: não fecha arrastando): «O QUE ELE DIZ» / «uma pessoa que eu estimo **muito**» + «Ouvir 3 s»; «UMA PERGUNTA»; a pergunta; «SE TIRAR O filme perde 3 s dessa fala. O resto fica igual.»; linha de calma (some em tela abaixo de 620 de altura); âmbar «Pode tirar a frase»; secundário «Prefiro outra saída» (microfone) | some (a folha é a ação) |
| **Precisa de você, sem quadro** (som de fundo, por exemplo) | «SUA VEZ» | a onda do som do trecho, com «SOM DE FUNDO · 0:12 A 0:19» | «O QUE SE OUVE ATRÁS» / «gente conversando, longe» + «Ouvir 3 s»; «O fundo da sala ainda parece gente conversando. Posso tirar esse fundo e deixar só o barulho do lugar?»; «SE TIRAR O fundo fica mais limpo de 0:12 a 0:19. A fala não muda.»; âmbar «Pode tirar o fundo» | some |
| **Aprovado** | «APROVADO» verde | o filme no quadro do auge, filete verde | carimbo «Aprovado»; «Levando para a sua pasta do Dropbox»; o caminho; barra de progresso verde | disco verde «TR» (texto escuro), «Trilho entregando» / «FALTA 1 MIN», Conversa |
| **Entregue** | «ENTREGUE» verde | o filme | carimbo «Entregue»; «Está na sua pasta, com a capa»; «O cliente pode aprovar pelo link, sem baixar nada.»; linha «Abrir a pasta no Dropbox · Vídeo, capa e a montagem editável (pasta 7)» | âmbar «Mandar o link ao cliente» · Conversa |
| **Parou** (erro do motor) | «PAROU», ponto cinza | o quadro bruto em cinza | cartela invertida (papel claro, sem vermelho): «PAROU NA MONTAGEM» / «O servidor ficou sem espaço por um momento.» / «Nada do seu material se perdeu. Tentando de novo, ele recomeça da montagem.» | âmbar «Tentar de novo» (ou «Ver o que falta» sem crédito, como hoje em `estadoUnico.ts`) · Conversa |

Regras do «nada sai errado» na tela:
1. Tentativa que falha não muda um pixel. Nenhum círculo fica vermelho; eles só viram tique quando a versão passa inteira.
2. Não existe «Ajustando», contador de tentativas, segurada para assistir nem a gaveta Tentativas. Isso vai para Sistema (engenharia).
3. A frase não promete número («a nova versão»).
4. A tela numera só as versões mostradas (`numero_mostrado`). O dono vê V1, V2, V3, nunca V8 depois de nada.
5. Depois de 3 tentativas internas: a pergunta única. Nunca lista de erros. A frase «Parei antes de gastar mais (…)» do motor e o «(e mais N pontos)» **nunca** chegam à tela.
6. Quadro de tentativa nunca aparece fora de versão aprovada pela conferência: Conferindo e Trabalhando usam só o material bruto.

### 3.6 Projeto no computador (1440 × 900)

Topo de 56. Grade `360px | 1fr | 440px`, linhas `56 | minmax(0, 1fr) | auto | auto`.

- **Pronta:** esquerda com «BASTIDOR VIVO», a frase do que mudou em 22/600, o veredito, «NOTAS DO DIRETOR» e, no pé, âmbar «Aprovar a V2», «Marcar» e Conversa; centro com a luz ambiente, o filme até 640 de altura e a fita com blocos e notas; direita com as gavetas abertas (Conversa abre por cima da coluna direita).
- **Estados sem versão para aprovar** (trabalhando, conferindo, pergunta, aprovado, entregue, parou): as colunas laterais somem, o palco vai para a largura toda (linha 2) e **o mesmo rodapé e a mesma barra do celular** descem para as linhas 3 e 4, centrados em 640 px. As ações nunca somem: Entregue tem «Mandar o link ao cliente», a pasta e Conversa; Conferindo tem «Me avise» e Conversa; Trabalhando e Aprovado têm Conversa.
- **Trabalhando:** sem palco; a mesa ocupa as linhas 2 e 3 em duas colunas (folha de contato 4 × 2 grande à esquerda, «Já decidido» com as frases de apoio à direita), até 1180 px.
- **Pergunta:** o recorte do quadro em 560 × 340, a folha embaixo.
- Atalhos: espaço toca e pausa, setas andam 1 s, N e P vão para a próxima e a anterior nota, A aprova, M marca.

### 3.7 Acervo (a Biblioteca vira Acervo, em Mais)

1. Topo «ACERVO».
2. «61 filtros de cor, 79 texturas, 40 legendas e as trilhas da casa.» (números de `/v1/biblioteca`, nunca fixos) · «Tudo liberado para usar. Cada item diz em que filme entrou.»
3. Abas em chips que **quebram em duas linhas** no celular (nenhuma escondida, a marcada sempre visível): «Filtros de cor» · «Texturas» · «Legendas» · «Trilhas» · «Achar imagem».
4. Filtros de cor: ladrilhos 4:5 em 2 colunas no celular (4 no computador), todos sobre o mesmo rosto, **metade esquerda original e metade direita com o filtro**, com um fio branco no meio: «Todos sobre o mesmo rosto. A metade esquerda de cada quadro é o original; a direita, com o filtro.» Nome, frase e o chip «Usado em › / Super Kal · V2 · 0:00» (duas linhas, 44 de altura), «Ainda não usado» ou «Evitada: repetia os últimos filmes».
5. Texturas: ladrilhos com o recorte ampliado: «De perto, para dar para ver o grão. No filme vai sempre fraquinha: a porcentagem é a força usada.»
6. Legendas: ladrilhos com «Aa» no estilo sobre um quadro real. Trilhas: lista com capa, batidas por minuto e viradas.
7. Achar imagem: «Descreva o que você procura. Eu acho no seu próprio material.», campo e «Achar», resultados 3 por linha só com quadros brutos («Vídeo 2 · 0:08»).
8. Nomes do acervo passam pela tabela de vocabulário (6.1).

### 3.8 Ferramentas da equipe (em Mais e em Sistema)

1. «Para cada função, a melhor que funciona agora.» · «Qualidade primeiro, preço depois. Nota com tique foi medida por nós. Nota em cinza, com «estimada», ainda não foi medida aqui.» (na tela as duas são de fato diferentes: medida em tinta cheia com tique; estimada em `--cor-tinta-2`, sem tique).
2. A única âmbar da página, só quando há pedido esperando: caixa «2 pedidos esperam o seu pode · US$ 0,95 no total, nas suas contas da ElevenLabs e da DaVinci AI.» + âmbar «Ver e autorizar» (leva à fila).
3. «SALDO DE CADA PLATAFORMA» · «Sem gastar nada para ler. Nunca mostra saldo de conta de anúncio.» · um cartão por plataforma, com valor, unidade e **de onde e quando foi lido**:

| Plataforma | Como lê (registro `saldo.como`) | Na tela |
|---|---|---|
| fal | API de cobrança da conta, pelo motor | «US$ 18,40 · lido pela conta agora há 2 min» |
| Higgsfield | a API não devolve saldo; custo conferido em `POST /estimate` | «Não mostra saldo pela conta. O custo e o desconto são conferidos antes de cada geração.» |
| ElevenLabs | `account_get_usage`, pela sessão que atende a fila | «41.200 caracteres · lido pela equipe há 3 h» |
| DaVinci AI | `balance` | «1.250 créditos · lido pela equipe há 3 h» |
| ImagineArt | `get_balance` | «380 créditos · lido pela equipe há 3 h» |
| Picsart | `picsart_balance` | «120 créditos · lido pela equipe ontem» |
| vidIQ | `vidiq_balance` | «64 créditos · lido pela equipe ontem» |
| Adobe | assinatura | «Plano mensal. Não cobra por uso.» |

4. «A ESCOLHIDA DE CADA FUNÇÃO»: as **14 funções do registro** (`ferramentas_registro.json`), cada uma com função, ferramenta e uma palavra de apoio, nota com «medida» ou «estimada» e o porquê do roteador. Ouvir a fala (Whisper, programa aberto de transcrição) · Voz de locução (ElevenLabs, sua conta) · Música (Acervo da casa) · Efeito sonoro (Acervo da casa) · Achar imagem pela frase (SigLIP 2, entende imagem e frase) · Recorte da pessoa (BiRefNet, recortador de pessoa) · Aumentar a qualidade (Topaz, pela fal) · Câmera lenta (FILM, pela fal, cria os quadros do meio) · Grafismo (HyperFrames, animações prontas) · Legenda (HyperFrames, 16 estilos) · Cor (Filtros do acervo; o DaVinci Resolve do computador entra quando ele está ligado) · Batida da música (Beat This, medidor de batida) · Quem fala (Separador de vozes) · Detectar a voz (Silero, separa fala de barulho).
5. «PEDIDOS PARA AS SUAS PLATAFORMAS» · «Quando a melhor ferramenta é uma conta sua, o pedido entra nesta fila e a equipe gera lá. fal e Higgsfield já têm o seu pode permanente; as outras esperam você.» · por pedido: ícone, o que é («Voz do fecho, 6 s»), **de qual filme** («Super Kal · V2 · fecho»), plataforma e situação («ElevenLabs · custa uns US$ 0,40 · espera o seu pode», «Higgsfield · custo conferido: US$ 0,28 · gerando», «ImagineArt · feito, já está no acervo»). Nos que esperam: «Pode gastar» e «Agora não» (secundários).

---

## 4. Movimento e som

Movimento:
- Contagem: 300 ms por número; o âmbar do líder varre 360° em cada número; o lápis circula o 2 em 600 ms; o filme acende em 400 ms. Não roda com movimento reduzido (conferido em JavaScript antes de começar).
- Veredito: o círculo a lápis se desenha em 600 ms quando a contagem termina.
- Play: o filme vai do 9:16 para a tela cheia em 240 ms (FLIP, só `transform`).
- Gaveta e Conversa: 360 ms com `--curva-gaveta`; véu a 50 %.
- Conferindo: luz de mesa descendo em 4,8 s e varredura do líder em 3,2 s, em laço, sem número e sem porcentagem inventada.

Som (só com o som da ilha ligado em Sistema, −18 dB, `lib/som.ts`, Web Audio): tique de contador em cada número; risco de lápis no 2; silêncio quando o filme acende; a claquete continua só no Aprovar; nenhum som na espera.

---

## 5. Dado → de onde vem

Citações por **nome de função**, nunca por número de linha: a outra equipe está editando esses arquivos agora e as linhas andam.

«Serve hoje» = a rota existe e o proxy (`apps/web/app/api/motor/[...rota]/route.ts`, lista `PERMITIDAS`) já deixa passar. Atenção: o proxy recusa qualquer trecho de caminho com espaço, `%`, barra invertida ou que comece com ponto. `GET /v1/arquivos/saidas/<p>/<v>/<arquivo>` (`motor/api/projetos.py`, `PREFIXOS_SERVIDOS`) serve `edl.json`, `qa.json` e `juri_cego.json`; **não** serve arquivo com espaço no nome.

| Dado na tela | De onde vem | Situação |
|---|---|---|
| Lista de versões, origem, «o que mudou desde a V1» | `GET /v1/projetos/{pid}/versoes`, campo `origem {de, pedido, cerebro, modelo, quem, mudancas}` | serve hoje; a frase curta sai de `mudancas` passada pelo vocabulário |
| Esconder tentativa interna | `motor/api/versoes.py`: `ESTADO_TENTATIVA` e `interna()` | existe (onda 7); a tela só confia no que a lista devolve |
| Número mostrado (sem buraco) | campo novo `numero_mostrado` em cada versão da lista | rota existente, campo novo |
| Etapa atual, NO AR, quem está trabalhando | `GET /v1/projetos/{pid}/eventos` (SSE) e `lib/estados.ts` | serve hoje |
| Linguagem (id, fecho, legenda) | `edl.json`, `origem.linguagem` (gravado pelo resolvedor) | serve hoje |
| Ficha da linguagem | `motor/etapas/linguagens.json` | rota nova `GET /v1/linguagens` (8 fichas já traduzidas, entrar em `PERMITIDAS`) |
| Porquê da linguagem e a segunda colocada | não existe | campo novo na direção (`linguagem_porque`, `linguagem_segunda {id, porque}`), copiado para `edl.origem.linguagem` |
| Júri ULTRA (3 diretores, notas do plano, vencedor, ideia) | `projetos/<p>/uso_<n>.json`, campo `juri` (montado em `direcao.py` com `notas_do_juri()`) | não servido: rota nova `GET /v1/projetos/{pid}/versoes/{v}/por-dentro` → `{linguagem, juri, memoria, contagem, feito_com, ferramentas, pedido}` (passa no proxy pelo padrão `projetos/p_…`) |
| **Os 5 critérios da contagem e o «5 de 5»** | **só checagens medidas do filme pronto** (tabela de 3.2): `qa.json` de `pedido_atendido`, `retencao`, `variedade` e as 6 de acabamento. A mesma régua de `juri_cego.notas()` aplicada só à versão atual. | campo `contagem` no `por-dentro`: `[{criterio, estado: "ok"|"ressalva"|"nao_medido", medida, frase}]`. A tela nunca calcula, só mostra |
| Não repeti | `uso_<n>.json`, campo `memoria`; checagem `variedade` em `qa.json` | via `por-dentro` |
| Feito com: filtro, textura, legenda, trilha e força | o EDL da versão e as fichas de `GET /v1/biblioteca` | serve hoje; o `por-dentro` junta e traduz |
| Imagem achada pela frase | `motor/etapas/broll_busca.py` (SigLIP 2) e o EDL | rota nova `POST /v1/projetos/{pid}/buscar-imagem {frase}` → `[{fonte, segundo, quadro}]` |
| Quem fez cada parte | `ferramentas_registro.escolher()` (`porque`) e `ferramentas_usos.jsonl` (`registrar_uso()`) | dentro do `por-dentro` (usos desta versão) |
| Pedido item a item | `qa.json`, checagem `pedido_atendido`, `valor.itens[].estado` ∈ `atendido`, `nao_atendido`, `avisado`, `nao_conferivel`, `desfeito` | serve hoje; o antes e depois vem do EDL das duas versões |
| Júri cego | `saidas/<p>/<v>/juri_cego.json` (`juri_cego.julgar_versao()`): `vencedor`, `nova_ganhou`, `por_criterio`, `fora_da_comparacao`, `aviso` | serve hoje. **Correção necessária no motor:** `julgar_versao` usa `anterior()`, que pega a versão anterior com EDL, e essa pode ser uma tentativa interna escondida. Tem de comparar com a última versão **mostrada** (`contra=`). Sem anterior mostrada, a tela usa o caso «primeira versão». Os rótulos `v11`, `v12` viram `numero_mostrado` antes da tela. |
| As 6 promessas | `qa.json`: `fala_cortada`, `voz_externa`, `tom_sala_sem_voz`, `legenda_x_fala`, `estab_borda`, `fatos` | serve hoje |
| **Pergunta única** | `projetos.dados.precisa_de_voce` (gravado em `pipeline.py` por `_precisa_de_voce()` e no ramo `sem_versao` de `depois()`): `{frase, falta, versao_tecnica, em, barram | motivo}`, lido em `GET /v1/projetos/{pid}`. Hoje `frase` é «Parei antes de gastar mais (…): …» e `falta` sai de `motivos_qa.frase_do_que_falta()`, com o «(e mais N pontos)». **Isso é aviso, não pergunta, e não vai para a tela.** | campo novo **`precisa_de_voce.pergunta`**, escrito pelo **motor** (função nova `motivos_qa.pergunta_do_que_falta(checagens)`, ao lado da atual, a partir do mesmo `valor` da checagem): `{tipo: "tirar_trecho"|"apoio_mudo"|"fundo"|"tela_preta"|"legenda"|"outro", fonte: "C03", segundo: 44.0, de, ate, palavra: "muito", fala: "uma pessoa que eu estimo muito", rotulo_fala: "O que ele diz", pergunta: "Aqui não há pausa…", perde: "O filme perde 3 s dessa fala. O resto fica igual.", sim: "Pode tirar a frase", acao_sim: {…}}`. A tela traduz `C03` em «seu vídeo 3». Sem `pergunta` (projeto antigo): mostra `falta` com a primeira letra maiúscula, sem o «(e mais N pontos)», sem quadro, com «Pode tentar outro caminho» e «Prefiro explicar». |
| Resposta da pergunta | não existe rota (a `conversa/responder` exige `tool_use_id` de um turno do chat, que esta pergunta não tem) | rota nova `POST /v1/projetos/{pid}/precisa-de-voce {resposta: "sim"}` → o motor aplica `acao_sim` como ajuste (mesmo caminho do conserto), limpa `precisa_de_voce` e o estado vira Conferindo; `{resposta: "outra", texto | audio_chave}` → o texto do dono entra como ajuste da rodada (o áudio passa pela transcrição que `conversa/audio` já faz). Passa no proxy pelo padrão `projetos/p_…`. |
| Quadro da pergunta com a boca no centro | o vídeo bruto e a caixa do rosto | rota nova `GET /v1/projetos/{pid}/quadro?fonte=&t=&rosto=1` → imagem + `{boca: {x, y, w, h}}` em % da imagem. A tela posiciona o recorte e o lápis por essas coordenadas (maquete: boca em 61 % × 79,5 % do quadro). |
| «Ouvir 3 s» | o vídeo bruto em `arquivos/` | rota nova `GET /v1/projetos/{pid}/trecho?fonte=&de=&ate=` → áudio de até 5 s |
| Quadros brutos (Conferindo, Trabalhando, Achar imagem) | o catálogo do material do dono | rota nova `GET /v1/projetos/{pid}/brutos?n=8` → 1 quadro por trecho escolhido, nunca de versão |
| Quadros da fita (computador) | o vídeo da versão | rota nova `GET /v1/projetos/{pid}/versoes/{v}/tira` (só depois que a versão passa) |
| Original do mesmo segundo (segurar) | o EDL e o vídeo bruto | rota nova `GET /v1/projetos/{pid}/versoes/{v}/quadro?t=&original=1` |
| Aprovar | `POST /v1/projetos/{pid}/versoes/{v}/aprovar` | serve hoje |
| Entrega no Dropbox | `POST /v1/projetos/{pid}/versoes/{v}/dropbox` e a entrega automática | serve hoje |
| Mandar o link ao cliente | `POST /v1/projetos/{pid}/versoes/{v}/link-cliente` | serve hoje |
| **Levar para o seu programa** | `motor/exportar_editavel.py` `exportar()` grava `<nome>.fcpxml`, `<nome> - premiere.xml`, `<nome> - legenda.srt` e `LEIA - projeto editavel.txt`: **nomes com espaço, que o proxy recusa**. | a tela **não baixa nada** (regra da casa: nada pesado no aparelho do dono). Rota nova `POST /v1/projetos/{pid}/versoes/{v}/exportar` → o motor gera e manda para `7 - Projeto editável` no Dropbox; devolve `{pasta_dropbox, enviado_em, arquivos: [{tipo: "premiere"|"resolve"|"srt"|"leia_me", nome_exibido}]}`. Nada passa por `/v1/arquivos`. Se um dia precisar servir o arquivo, rota `GET …/editavel/{tipo}` com o nome humano no `Content-Disposition`. After Effects não existe na resposta. |
| Acervo (itens, licença, contagens) | `GET /v1/biblioteca` | serve hoje |
| «Usado em: filme · segundo» | não existe índice reverso | rota nova `GET /v1/biblioteca/usos` (entrar em `PERMITIDAS`) |
| Prova de filtro (metade original) e recorte de textura | não existe | o motor gera uma vez por item ao catalogar, sobre o mesmo rosto, e grava na ficha |
| Ferramentas, notas e saldos | `ferramentas_registro.painel()` devolve `{funcao, nome, vai, fila, porque, avisos}`: **sem nota e sem «medida»** | rota nova `GET /v1/ferramentas` → `painel()` estendido com `qualidade`, `medida` e `fonte_qualidade` da ferramenta escolhida (campos que já existem no registro) + `saldos: [{plataforma, valor, unidade, lido_em, como: "api"|"equipe"|"sem_saldo", frase}]` |
| Saldos lidos pela equipe | as sessões que atendem a fila leem pelos conectores (ElevenLabs, DaVinci AI, ImagineArt, Picsart, vidIQ) | rota nova `POST /v1/ferramentas/saldos` (só a equipe) grava a leitura com hora; a fal é lida pelo motor (`conferir_saldo`) |
| Fila de pedidos e o «pode» | `escolher()` devolve `fila` e `pedido_para` | rotas novas `GET /v1/ferramentas/fila` (cada pedido com `projeto`, `versao`, `trecho`, `custo_estimado`, `precisa_pode`) e `POST /v1/ferramentas/fila/{id}/autorizar {sim}` |

Ilustrativo na maquete (não é dado real): as notas do júri e as ideias rivais, as notas do júri cego, as medidas da contagem, os saldos, os itens da fila, os usos «Tmp Car · V3», as batidas por minuto, as provas de filtro (geradas para a maquete) e os textos do pedido.

---

## 6. Componentes em `apps/web`

Criar (pasta nova, prefixo de CSS `.cp-`, sem tocar no que a outra equipe edita):

| Caminho | O que é |
|---|---|
| `componentes/copia/Copia.tsx` | a coluna do celular: topo, palco (container), rodapé, barra; troca para tela cheia no play |
| `componentes/copia/Contagem.tsx` | o momento-assinatura (líder, palavras, tiques, lápis, pular, movimento reduzido, «visto» por versão) |
| `componentes/copia/Veredito.tsx` | «N de 5» circulado, a linha da comparação nos 5 casos, ressalva com til |
| `componentes/copia/Borda.tsx` · `Trilho.tsx` · `Lapis.tsx` · `Raiox.tsx` | borda, gavetas, primitivas SVG (círculo, tique, tracejado, til, volta, risco, sublinhado), o segurar |
| `componentes/copia/GavetaPorDentro.tsx` | folha no celular, coluna no computador, abas em grade |
| `componentes/copia/PainelPedido.tsx` | itens nos 4 estados, o que a contagem conferiu, júri cego |
| `componentes/copia/PainelIdeia.tsx` · `PainelFeitoCom.tsx` · `PainelVersoes.tsx` | ponta do rolo e diretores; acervo usado, ferramentas, levar para o programa; júri cego e lista |
| `componentes/copia/Conversa.tsx` | conversa por rodada |
| `componentes/copia/Conferindo.tsx` · `Mesa.tsx` · `PerguntaUnica.tsx` · `Parou.tsx` | os estados de 3.5 |
| `componentes/copia/FitaNotas.tsx` | a fita e as notas do diretor (só computador) |
| `componentes/copia/copia.css` | estilos `.cp-` |
| `lib/porDentro.ts` | busca e junta `por-dentro`, `juri_cego.json`, `qa.json`, EDL |
| `lib/vocabulario.ts` + `lib/vocabulario.test.ts` | a tabela 6.1; o teste falha se a tela renderizar EDL, LUT, QA, fps, ducking, bpm, render, pipeline, upscale, `_`, `gl-`, After Effects, ids de peça ou de fonte |
| `app/acervo/page.tsx` + `componentes/Acervo.tsx` | o Acervo; `/biblioteca` redireciona para `/acervo` |
| `app/ferramentas/page.tsx` + `componentes/paginas/Ferramentas.tsx` | roteador, saldos, fila e autorização |

Mudar (depois do merge da outra equipe):

| Caminho | Mudança |
|---|---|
| `componentes/Projeto.tsx` | monta `Copia` em todos os estados; tira a gaveta Tentativas e a segurada da tela do dono |
| `lib/estadoUnico.ts` | estado `conferindo` separado de `editando`; `precisa` lê `precisa_de_voce.pergunta` |
| `app/globals.css` | tokens de 2; `.aba71` a 19/900, disco a 14/900, `.pelicula` com todos os pares |
| `app/api/motor/[...rota]/route.ts` | `linguagens`, `ferramentas`, `ferramentas/fila`, `ferramentas/fila/<id>/autorizar`, `biblioteca/usos` em `PERMITIDAS` |
| `componentes/MenuMais.tsx` · `lib/som.ts` · `componentes/paginas/AjustesSistema.tsx` | «Acervo» e «Ferramentas da equipe»; tique e risco de lápis; seção «Tentativas internas» (engenharia) |

### 6.1 Tabela de vocabulário (primeira versão, para `lib/vocabulario.ts`)

| Termo do motor | Na tela |
|---|---|
| EDL | a montagem |
| LUT, look | filtro de cor |
| QA, conferência, checagem | conferência (para o dono: «conferido») |
| render, renderizar | montar, montagem |
| pipeline | (nunca aparece) |
| upscale | aumentar a qualidade |
| b-roll | imagem de apoio |
| ducking | a música baixa quando alguém fala |
| bpm | batidas por minuto |
| fps, qps | (nunca aparece) |
| transição (nome de efeito, `DirectionalWarp`, `gl-…`) | passagem; o nome do efeito nunca aparece |
| cinética (estilo de legenda) | palavra que acende |
| teal e laranja | azul e laranja suave |
| bleach bypass | prata lavada |
| grain | grão |
| overlay | textura |
| matte, matting, recorte de fundo | recorte da pessoa |
| VAD | detectar a voz |
| diarização | quem fala |
| interpolação de quadros | câmera lenta, cria os quadros do meio |
| beat_this | Beat This, medidor de batida |
| faster-whisper, Whisper | Whisper, programa aberto de transcrição |
| SigLIP 2 | SigLIP 2, entende imagem e frase |
| BiRefNet, RVM | BiRefNet, recortador de pessoa |
| RIFE, FILM | RIFE / FILM, cria os quadros do meio |
| HyperFrames | HyperFrames, animações prontas |
| Silero | Silero, separa fala de barulho |
| sherpa-onnx, pyannote, CAM++ | Separador de vozes |
| roda local, roda aqui | funciona no nosso servidor |
| API paga | pela fal, pela Higgsfield (nome da plataforma) |
| conector do dono | sua conta |
| tentativa interna, `tentativa_reprovada` | (nunca aparece) |
| `reprovado_qa` | Precisa de você |
| `fala_cortada` | Fala sem corte |
| `voz_externa` | Sem voz de fora |
| `tom_sala_sem_voz` | Fundo natural |
| `legenda_x_fala` | Legenda fiel à fala |
| `estab_borda` | Imagem firme |
| `fatos` | Nada inventado |
| `C03` (id de fonte) | seu vídeo 3 |
| `v12` (id técnico) | o `numero_mostrado` (V2) |
| aderência | seu pedido |
| retenção | ritmo |
| fcpxml, xmeml | DaVinci Resolve e Final Cut / Premiere Pro |
| srt | a legenda em texto |
| 448 blocos | centenas de animações prontas |

---

## 7. Critérios de aceite (verificáveis)

1. Nenhum texto visível abaixo de 14 px em 320 × 568, 360 × 640, 390 × 664, 390 × 844 e 1440 × 900 (`r4/medir.cjs`).
2. Todo botão e link com pelo menos 44 × 44.
3. Contraste: texto normal 4,5:1 e grande 3:1 nos dois temas, **medido também em pixel com filme todo branco** (`r4/claro.cjs`); o texto da tela nunca fica em cima do filme parado.
4. Sem rolagem horizontal em 320, 360 e 390; a tela do projeto não rola (exceto a mesa do Trabalhando em tela baixa, por dentro).
5. Uma âmbar por tela, em todos os estados e casos.
6. Aprovar continua igual: `POST …/aprovar`, claquete, Dropbox automático, link do cliente.
7. Pedir ajuste continua igual: Marcar e a Conversa, com o pino no segundo certo.
8. Contagem dura ≤ 2 s, roda uma vez por versão, pula com um toque, não roda com movimento reduzido.
9. Tentativa interna nunca aparece: nem versão, nem número, nem estado «Ajustando», nem quadro, nem círculo vermelho.
10. A pergunta única só aparece depois de 3 tentativas, usa `precisa_de_voce.pergunta` (nunca a `frase` «Parei antes…»), mostra o material do dono e tem uma âmbar com rota de resposta.
11. O teste de palavras proibidas passa.
12. Cada estado do pedido do motor tem desenho próprio; nada de «Não consegui» para item que nunca chega à tela.
13. Os 5 casos do júri cego têm texto; a comparação é sempre com a última versão mostrada.
14. Todo estado tem ação e Conversa no celular e no computador.
15. Fluxo percorrido no `navegador` da casa e prints da `verificacao-visual` olhados, celular e computador, claro e escuro.

---

## 8. Rodadas da maquete

- **Rodada 1** (`prints/r1`): filme de borda a borda com tudo por cima; o título do filme brigava com a frase da tela; selo a 12 px; carimbo em cima do título; no computador, a gaveta empurrava o filme para fora.
- **Rodada 2** (`prints/r2`): filme inteiro com luz ambiente, borda e trilho; leitura embaixo; notas do diretor no computador.
- **Rodada 3** (`prints/r3`): abas cabendo em 390; pergunta recortada; estados no computador sem coluna de aprovar.
- **Rodada 4** (`prints/r4`, 172 combinações, zero problema medido): palco que mede a si mesmo (fim das sobreposições em 360 e 320); contraste com filme claro; contagem de uma palavra e com movimento reduzido de verdade; V1 e V2; fonte única da contagem; pergunta com texto do motor, boca no centro e o que o filme perde; After Effects fora; exportação direto para o Dropbox; 5 casos do júri cego; 4 estados do pedido; Conversa, Parou, Conferindo demorado, pergunta sem quadro; mesa no Trabalhando; ações no computador em todos os estados; acervo com abas visíveis e provas comparáveis; ferramentas com 14 funções, 8 saldos com origem e autorização; vocabulário.

O que ainda é fraco (honesto):
- A contagem foi fotografada quadro a quadro, não medida no iPhone. Falta provar 60 quadros por segundo no Safari e a sensação dos 1,9 s na décima versão.
- O recorte da boca depende de uma rota nova com a caixa do rosto; sem ela, a tela cai no quadro inteiro, sem lápis.
- A pergunta limpa depende da função nova no motor (`pergunta_do_que_falta`); até lá, só o caso genérico.
- Os saldos «lidos pela equipe» envelhecem entre uma leitura e outra; a tela mostra a idade, mas não força nova leitura.
- A mesa do Trabalhando rola por dentro em tela de 664 de altura ou menos.
- As provas de filtro da maquete foram feitas para ela; as reais saem do motor ao catalogar e podem ser mais sutis.

---

## 9. As 26 faltas do crítico (rodada 4)

| # | Falta | O que foi feito |
|---|---|---|
| 1 | Resumo (informativo) | Mantido o que passou. Rodada 4 reconferida em 172 combinações. |
| 2 | Pergunta única sem fonte real nem rota de resposta | Seção 5: `precisa_de_voce.pergunta` escrita pelo motor, fallback sem quadro, rota `POST …/precisa-de-voce`. Estado próprio para pergunta sem quadro. |
| 3 | Contagem afirma o que a fonte não mede | Fonte única: checagens medidas do filme pronto (3.2); notas do plano só em Ideia, com etiqueta. |
| 4 | After Effects sem arquivo | Removido da tela e da resposta da rota. |
| 5 | Arquivos com espaço não passam no proxy | A tela não baixa; o motor manda para a pasta 7 do Dropbox; rota própria se um dia servir arquivo. |
| 6 | Júri cego só no caso feliz | 5 casos desenhados e escritos; comparação com a última versão mostrada. |
| 7 | Contraste com filme claro | Luz ambiente a 32 % e véu nas margens; pior caso medido em pixel 5,17:1. |
| 8 | 360 e 320 quebram | Palco por contêiner; barra encolhe; abas em grade; nome em 2 linhas. Zero corte medido. |
| 9 | Computador sem ações | Rodapé e barra do celular descem para o palco em todos os estados. |
| 10 | Quadro de tentativa em Conferindo e Trabalhando | Só material bruto; regra 6 do «nada sai errado». |
| 11 | V8 e V9 | V1 e V2 em toda a maquete e no documento. |
| 12 | Lápis fora da boca | Recorte com a boca no centro e lápis nas coordenadas do rosto; «Se tirar…»; sem alça. |
| 13 | Abas do Acervo escondidas | Quebram em duas linhas; «Achar imagem» sempre visível. |
| 14 | Miniaturas de filtro iguais | Ladrilhos 4:5 com metade original; textura em recorte ampliado; miniaturas diferentes em Feito com. |
| 15 | Três frações | Uma só: «5 de 5 conferências passaram.»; selo do trilho sem número; comparação em palavras. |
| 16 | Contagem ilegível e movimento reduzido | Uma palavra por número; tique acende ao passar; não roda com movimento reduzido (medido). |
| 17 | Ferramentas incompletas | 8 saldos com origem e idade; fila com o filme e autorização; Picsart e vidIQ; 14 funções. |
| 18 | Jargão | Textos trocados; tabela 6.1. |
| 19 | Estados do pedido | Os 4 estados do motor desenhados; `nao_atendido` explicado. |
| 20 | Casos tristes sem maquete | Parou, ressalva, primeira, perdeu, empate, comparação parcial, pedido difícil, fora do ULTRA, conferindo demorado, pergunta sem quadro, conversa, filme claro. |
| 21 | Números de linha | Citação por nome de função; `painel()` estendido. |
| 22 | Topo e margens | Nome em 2 linhas com a data inteira; selo removido; rótulos do trilho quebram. |
| 23 | Contrastes em detalhe | Aba 71 a 19/900; disco do aprovado com texto escuro; tempo do lápis a 6:1; risco fino. |
| 24 | Frase de nota medida falsa | A diferença agora existe (tique e tinta cheia contra cinza). |
| 25 | Ícone de baixar | Pasta; o texto diz Dropbox. |
| 26 | Espaço vazio | Trabalhando vira a mesa (material e decisões); no computador em duas colunas; a sobra do palco vai 70 % para cima. O fim desta falta chegou cortado; o resto da frase não foi lido. |
