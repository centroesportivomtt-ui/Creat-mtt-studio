# Editor creat.MTT · Especificação do redesenho (Paleta, 10/12/2026)

## 0. Decisão

**Conceito escolhido: Lápis Vermelho**, o recomendado pelo Faísca (23 pontos de 25). Três motivos:
1. É o único dos três que mostra **o que o cérebro decide** (gancho circulado, quadros riscados, planos numerados) e não só quem trabalha. Era o pedido do dono: "ver o cérebro funcionando".
2. Foi provado com os dados reais do projeto no ar (56 vídeos, V25, 27 planos, 19 de 21). Os quatro estados couberam numa tela de 390 px sem rolar.
3. Só usa arquivos que o motor já gera (folha de contato, quadros-chave, EDL, conferência). Não precisa de 3D nem de render novo.

**O que entra dos outros:**
- Do **Ação e Corta**: o gesto **Marque e fale** (pausar, circular com o dedo, segurar para falar) e a **claquete** do Aprovar, que já existe.
- Do **Bastidor em Story**: a **régua de 6 etapas** que enche com o progresso real, só que fina, debaixo do nome e não em tela cheia. O making-of em Reel fica para a fase 2.
- Do **diagnóstico**: o vocabulário fixo de 5 estados, o fim do log na tela principal, as tentativas virando um contador e as telas de consulta virando resumo de uma tela.
- Das **referências**: estado atual com uma ação só (padrão resumo + histórico), checklist de agentes no lugar do log (Smashing 2026), versões empilhadas com a atual em destaque (Frame.io V4), "Voltar à V24" colado na versão (Descript) e "Precisa de você" sempre no topo do início (Linear Priority).

**Onde fica a ousadia (uma só):** o lápis vermelho na folha de contato e na tira do filme. Todo o resto é calmo: grafite quente, uma ação âmbar por tela, listas sem caixa.

**Duas correções em relação ao mock do Faísca, e por quê:**
1. **"Aprovar" fica âmbar, não verde.** Âmbar é sempre "toque aqui agora", em todas as telas, então o dedo aprende um lugar e uma cor. Verde passa a ser só um estado: aprovado.
2. **Dentro do projeto, a navegação inferior some.** A barra de ação toma o lugar dela. Assim, a parte fixa da tela cai de 33% para 17% da altura.

**Pergunta de corte (casa):** um dono de salão de outra cidade abre o link e, em 5 segundos, entende o que está pronto e o que fazer? Cada tela abaixo foi desenhada para responder que sim.

---

## 1. Tokens

A ficha de direção vai no topo de `app/globals.css` e substitui a ficha "Mesa de corte":

```css
/* Conceito: Lápis Vermelho — a tela é a folha de contato que o cérebro lê; a equipe marca o seu material
   com o vermelho do "MTT" da logo, como um montador de cinema com lápis de cera.
   Momento-assinatura: "O lápis passa" — quando a direção termina, o lápis circula o gancho, numera os escolhidos,
   risca os fracos e os planos descem para a tira do filme. Uma vez por versão.
   Layout: celular = topo 48 + nome + palco (folha, tira, lata) + barra de ação de 64 no polegar; no projeto não há navegação.
   Desktop = palco à esquerda, filme fixo à direita (mínimo 400 px de largura).
   Cada cor tem um trabalho: âmbar = a ação da tela (uma por tela); vermelho lápis = marcas, luz NO AR, Aba 71 (nunca erro);
   verde = aprovado; parou = cartela invertida, sem cor. */
```

### 1.1 Cores

Seis papéis com nome. Os neutros puxam para o âmbar do grafite quente. Os dois temas foram desenhados separadamente: a película e a folha de contato **continuam escuras no tema claro**, porque são objetos físicos (negativo sobre a mesa de luz).

| token | papel | escuro "Laboratório" | claro "Papel fotográfico" |
|---|---|---|---|
| `--cor-fundo` | fundo da página | `#0E0D0C` | `#F2F1ED` |
| `--cor-superficie` | gaveta, campo, barra | `#181614` | `#FFFFFF` |
| `--cor-superficie-2` | chip, botão secundário, linha tocada | `#221F1C` | `#E9E7E2` |
| `--cor-linha` | divisória de 1 px, contorno de campo | `#34302B` | `#D6D3CC` |
| `--cor-tinta` | texto principal | `#F4F1EA` | `#111111` |
| `--cor-tinta-2` | texto de apoio (≥ 6,8:1) | `#A9A399` | `#57534C` |
| `--cor-tinta-3` | desabilitado e placeholder (≥ 4,5:1) | `#8C857A` | `#6E6A63` |
| `--cor-lapis` | traços do lápis, luz NO AR, etiqueta Aba 71, pino do dono | `#E8261C` | `#E8261C` |
| `--cor-lapis-texto` | vermelho em texto pequeno | `#FF4A3D` (5,8:1) | `#C81E18` (5,1:1) |
| `--cor-vez` | fundo do único botão principal | `#F2A516` | `#F2A516` |
| `--cor-sobre-vez` | texto sobre o âmbar (9:1) | `#17130A` | `#17130A` |
| `--cor-vez-texto` | âmbar como texto ("2 pedem seu olho ›") | `#F6B73C` | `#8A5300` |
| `--cor-ok` | aprovado, pino resolvido | `#7CC98F` | `#1F6B35` |
| `--cor-sobre-ok` | texto sobre o verde | `#06150C` | `#FFFFFF` |
| `--cor-pelicula` | folha, tira, fundo do player | `#050505` | `#111111` |
| `--cor-furo` | furos da película | `#2A2622` | `#F2F1ED` |
| `--cor-borda-pelicula` | código de borda da película (texto 8 a 11 px mono) | `#8B7E6A` | `#8B7E6A` |

Regras:
- **O vermelho nunca é erro.** Parada, falha e campo inválido aparecem como **cartela invertida** (fundo `--cor-tinta`, texto `--cor-fundo`, ícone `octagon-pause` ou `circle-alert` do lucide). Somem `--cor-alerta`, `--cor-erro` e `--cor-sobre-alerta`. Os apelidos antigos passam a apontar para a cartela, para nada quebrar durante a migração.
- **O âmbar aparece uma vez por tela**, só no botão principal. O "Novo" da navegação, os chips de filtro e as abas de mês deixam de ser âmbar.
- **O verde só aparece depois de aprovado.** O botão de aprovar não é verde.
- O vermelho do tema claro (`#C81E18`) só é usado em texto. A etiqueta Aba 71 usa `#E8261C` com texto branco.

### 1.2 Tipografia

Fontes que já estão em `/public/fontes`: nenhuma nova, nenhuma chamada externa.

| token | fonte | uso (e só esse) |
|---|---|---|
| `--fonte-display` | Anton | nome do projeto (cabeça e cartões do início), número da versão ("V25"), rótulos do lápis (GANCHO, VIRADA), timecode da tela Entrar |
| `--fonte-dado` | JetBrains Mono Bold | números, tempo, dinheiro e códigos de borda: "NO AR 06:48", "34 / 56", "US$ 9,13", "0:19 / 0:47". **Nunca frase.** |
| `--fonte-marca` | Montserrat Black | etiqueta Aba 71 e iniciais (discos de agente, logo ausente de cliente) |
| `--fonte-texto` | system-ui (SF Pro no iPhone) | toda frase, botão, rótulo e lista |

**Escala com seis passos.** É proibido tamanho fora da tabela; o engenheiro troca cada `font-size` solto pelo token.

| token | tamanho / altura de linha | peso | onde |
|---|---|---|---|
| `--t-dado` | 13 / 1.3, mono, caixa alta, `letter-spacing: .06em` | 700 | selos, contadores, meta da cabeça, régua |
| `--t-apoio` | 15 / 1.45 | 400 | texto de apoio, origem de regra, legenda de lista |
| `--t-corpo` | 17 / 1.4 | 400 · 600 nos botões | frase principal, item de lista, botões |
| `--t-titulo` | 22 / 1.2 | 700 | título de página fora do projeto, título de gaveta, nome do projeto nos cartões (Anton 22) |
| `--t-nome` | 32 / 0.95, Anton, caixa alta | 400 | nome do projeto na cabeça |
| `--t-display` | `clamp(48px, 15vw, 64px)` / 0.9, Anton | 400 | "V25" na lata, timecode do Entrar, total do mês em Gastos (mono) |

- Frase nunca abaixo de 15 px. O 13 é só para mono em caixa alta.
- `text-wrap: balance` em títulos e `text-wrap: pretty` em parágrafos. No máximo 65 caracteres por linha (`max-width: 34em` no corpo).
- Números com `font-variant-numeric: tabular-nums`.
- Os títulos gigantes em Anton nas páginas de consulta ("PROJETOS", "SISTEMA", "GASTOS DE DEZEMBRO") **saem**. Viram `--t-titulo` em system-ui 700, na caixa normal.

### 1.3 Espaço, raio, sombra, camadas

```css
--e1: 4px; --e2: 8px; --e3: 12px; --e4: 16px; --e5: 24px; --e6: 32px; --e7: 48px;
--margem: 16px;            /* celular; 24px de 600 a 1023; 32px a partir de 1024 */
--largura: 1180px;

--raio-1: 4px;     /* miniatura, quadro da folha, película, chip de dado */
--raio-2: 10px;    /* botão, campo, cartela */
--raio-3: 16px;    /* gaveta (só nos cantos de cima no celular) */
--raio-pilula: 999px;  /* selo NO AR, chips de versão do rolo, disco */

--sombra-gaveta: 0 -12px 40px rgb(0 0 0 / .45);          /* claro: rgb(17 17 17 / .14) */
--sombra-ergue: 0 10px 24px rgb(0 0 0 / .6);             /* só o quadro do gancho que sobe e o pino arrastado */

--z-topo: 30; --z-barra: 40; --z-gaveta: 50; --z-aviso: 60;

--altura-topo: 48px;
--altura-nav: 56px;       /* + env(safe-area-inset-bottom) */
--altura-barra: 64px;     /* barra de ação do projeto, + safe-area */
--alvo: 44px;             /* menor alvo de toque */
```

- **Um nível de caixa só.** Item de lista não tem borda nem fundo; tem divisória de 1 px `--cor-linha` entre um item e outro e padding vertical de 12 px. Fundo `--cor-superficie` só em gaveta, campo e barra fixa. Fica proibido cartão dentro de cartão.
- Não há sombra em cartão nem em botão. No tema escuro, a elevação vem do tom (fundo → superfície → superfície 2); no claro, de borda de 1 px.
- Dos 10 raios de hoje ficam 4. Os 94 estilos inline dos componentes viram classes; se o valor depende de dado, entra como variável CSS (`style={{'--largura': x}}`) e nunca como cor ou tamanho fixo.

### 1.4 Movimento

```css
--curva-entrada: cubic-bezier(.22, 1, .36, 1);
--curva-saida:   cubic-bezier(.55, 0, 1, .45);
--curva-gaveta:  cubic-bezier(.32, .72, 0, 1);
--d-toque: 120ms;    /* resposta de toque, troca de cor */
--d-troca: 240ms;    /* troca de estado do palco, entrada de linha */
--d-gaveta: 360ms;   /* gaveta abrindo e fechando */
--d-revela: 400ms;   /* quadro do negativo virando positivo */
--d-traco: 600ms;    /* um traço do lápis */
```

- **Só se mexe o que está trabalhando.** Pulso, preenchimento da régua e spinner só aparecem se o motor mandou sinal há menos de 20 s. Passo sem sinal fica parado; passado de 10 min, vira "parou".
- Com `prefers-reduced-motion: reduce`: nada voa, nada é desenhado aos poucos e nada pulsa. As marcas aparecem prontas, num cross-fade de 120 ms.
- Ícones: lucide-react (já instalado), traço 1,75, 20 px; 24 px na barra de ação.

### 1.5 Tema

- O padrão segue o sistema (`prefers-color-scheme`), com escuro quando não há preferência. Os tokens do claro ficam em `@media (prefers-color-scheme: light) { :root:not([data-tema="escuro"]) {…} }` e repetidos em `:root[data-tema="claro"]`. Os do escuro ficam em `:root` e em `:root[data-tema="escuro"]`.
- `app/layout.tsx` ganha um script inline curto antes da pintura, que lê `localStorage['tema']` dentro de try/catch e põe `data-tema` no `<html>`. A tela Sistema tem a linha "Aparência: Automático · Escuro · Claro".
- `themeColor`: escuro `#0E0D0C`, claro `#F2F1ED`.

---

## 2. Vocabulário e estado único

Um estado só, lido do motor, com o mesmo nome e a mesma forma no início, na cabeça do projeto, na barra, no título da aba (`document.title`) e no aviso do celular.

| chave | selo (mono 13) | forma além da cor | quando | frase-modelo (até 6 palavras) | ação âmbar |
|---|---|---|---|---|---|
| `editando` | `EDITANDO` | ponto `--cor-lapis` (pulsa só com sinal < 20 s) | lendo, dirigindo, montando, conferindo, ou reprovado com refazer automático em curso | "Radar lendo 34 de 56" | nenhuma (ver a seção 3.5) |
| `precisa` | `PRECISA DE VOCÊ` | mão (`hand`) em `--cor-vez-texto` | envio aberto, pergunta pendente, conferência segurou e espera decisão | "Feche o envio para começar" · "1 pergunta da equipe" | "Fechar envio e começar" · "Responder" · "Ver o que segurou" |
| `pronta` | `PRONTA PARA APROVAR` | ponto `--cor-ok` | versão entregue e não aprovada | "V25 pronta · 47 s" | "Aprovar a V25" |
| `aprovado` | `APROVADO` | check `--cor-ok` | dono aprovou | "V25 aprovada · publicada" ou "· só aqui" | "Baixar" |
| `parou` | `PAROU` | quadrado cheio, cartela invertida | erro sem nova tentativa, falta de crédito, passo sem sinal há mais de 10 min | "Parou na montagem · sem crédito" | "Tentar de novo" |

- Saem da tela, e não podem voltar: "Pronto para ver", "Segurada na conferência", "conferência reprovou", "Parou com erro", "feita", "Precisa de você · parou", "Ilha ao vivo", "Mesa ao vivo", "Ninguém trabalhando agora", "Rodada", "Bastidores", "Fio", "Taxímetro", "Fixas da casa".
- Glossário fixo do dono: **versão** (V25), **antes** (versões anteriores), **tentativas** (paradas automáticas do motor), **equipe** (agentes), **conversa** (chat), **marca** (o círculo do dono no quadro), **ficha** (pedido, material, cliente, custo).
- **Implementação (Parte A):** `lib/estadoUnico.ts` exporta `estadoDoProjeto(projeto, eventos?, agora) → { chave, selo, frase, acao, etapa: 0..5, agente?, desdeISO, vivo: boolean }`. Essa função é a única fonte. `seloDoProjeto` em `lib/estados.ts` passa a chamá-la. Regras:
  - `vivo = true` só se o último evento de passo chegou há menos de 20 s.
  - Passo aberto sem evento há mais de 10 min dá `parou`, com a frase "sem notícia há N min".
  - Versão que o motor marca como reprovada **nunca** aparece como "feita".
  - Fase `entregue` nunca mostra relógio correndo.
- **Dependência fora das partes A, B e C (Forja, motor):** corrigir no motor a v1 presa em "montando", "V2 a V7 feitas" que na verdade são reprovadas, e o passo "interrompido" com relógio aberto. Até a correção, a regra dos 10 min no cliente impede a tela de mentir.

---

## 3. Casca (Parte A)

### 3.1 Celular (até 1023 px)

**Topo, 48 px + `safe-area-inset-top`**, fixo, fundo `--cor-fundo` com 92% de opacidade e `backdrop-filter: blur(12px)`, sem borda:
- Fora do projeto: logo creat.MTT (SVG, 19 px de altura) à esquerda. À direita, o **ponto de saúde** (8 px; verde = tudo certo, cartela = problema), que leva a /sistema com alvo de 44 px.
- Dentro do projeto: à esquerda, a seta `chevron-left` com o texto "Projetos" (alvo de 44, texto 15). A logo sai. À direita, a **luz NO AR** (detalhada abaixo).

**Luz NO AR** (pílula de 30 px, raio pílula, fundo `--cor-lapis` a 13%, texto `--cor-lapis-texto` em mono 13):
- `editando` com sinal vivo: ponto de 8 px `--cor-lapis` com halo `0 0 0 4px` a 28% + "NO AR" + o tempo real da edição em `--cor-tinta` ("06:48", desde o início desta rodada de edição, nunca acumulado de dias).
- `editando` sem sinal há mais de 20 s: ponto sem halo e "NO AR" em `--cor-tinta-2` (parada curta, ainda não é "parou").
- `pronta`: sem pílula; texto mono 13 `--cor-ok` "● PRONTA PARA VOCÊ".
- `precisa`: texto `--cor-vez-texto` "✋ SUA VEZ" (ícone `hand`).
- `parou`: pílula invertida "■ PAROU".
- `aprovado`: "✓ APROVADO" em `--cor-ok`.
- Marcando (gesto da seção 3.7): "● MARCANDO 0:19", com o tempo do vídeo.

**Navegação inferior, 56 px + safe-area**, fundo `--cor-superficie` e divisória de cima de 1 px:
- Quatro itens iguais: Projetos (`clapperboard`), Novo (`plus`), Caderno (`notebook`), Mais (`ellipsis`). Ícone de 24 com rótulo de 13 em system-ui 600 (não mono). Alvo mínimo de 44 por 44.
- Item ativo: ícone e rótulo em `--cor-tinta` e traço de 2 px `--cor-lapis` de 16 px de largura acima do ícone. Inativo: `--cor-tinta-2`. **Nenhum item é âmbar.**
- "Mais" abre a gaveta (seção 3.3) com: Gastos do mês, Clientes e marcas, Trilhas e efeitos, Atualizações, Sistema e backup, Sair. Cada linha tem 56 px e ícone de 20.
- **Em `/projetos/[id]` a navegação não aparece.** O Topo recebe a rota e, em `noProjeto`, não a renderiza. A barra de ação do projeto ocupa o lugar dela.

**Orçamento de tela no projeto (iPhone 13 no Safari, 390 × 664 visíveis):** topo 48 + barra 64 = 112 px (17%). Com o app instalado (390 × 763 úteis): 112 + 34 de safe-area = 146 (17%).

### 3.2 Computador (1024 px ou mais)

- **Topo de 56 px**, sem navegação inferior. À esquerda a logo; no centro os links Projetos · Caderno · Mais (menu suspenso com os mesmos itens da gaveta), em texto 15 600, com o ativo sublinhado por 2 px `--cor-lapis`; à direita o ponto de saúde e o botão secundário "+ Novo projeto" (contorno de 1 px `--cor-linha`, raio 10, altura 40).
- Dentro do projeto, o topo mostra "‹ Projetos", o nome do projeto em Anton 22 e a luz NO AR à direita.
- Conteúdo centrado com no máximo 1180 px e margem de 32.

### 3.3 Gaveta (componente `Gaveta.tsx`, Parte A)

- No celular é uma folha inferior: fundo `--cor-superficie`, raio 16 só em cima, `--sombra-gaveta`, alça de 36 × 4 px `--cor-linha` centrada a 8 px do topo. Altura `auto` até `85svh`, com rolagem interna.
- No computador é um painel lateral direito de 440 px na altura toda, com raio 0 e borda esquerda de 1 px.
- Cabeçalho de 56 px: título em `--t-titulo` e botão fechar `x` de 44.
- Fecha pelo X, pelo véu (`rgb(0 0 0 / .5)`), por Esc e arrastando para baixo (limite de 80 px ou velocidade acima de 0,5 px/ms).
- Foco preso dentro, `aria-modal`, e o foco volta ao gatilho ao fechar.
- Entra em `--d-gaveta` com `--curva-gaveta`; sem animação em movimento reduzido.
- A API não muda (`aberta`, `aoFechar`, `titulo`, `children`). Entra a prop `lado?: 'baixo' | 'auto'`.

### 3.4 Primitivas de CSS (Parte A, em `globals.css`)

| classe | o que é |
|---|---|
| `.botao` | altura 48 (44 no mínimo), raio 10, texto 17 600, ícone de 20 com 8 de gap |
| `.botao--vez` | fundo `--cor-vez`, texto `--cor-sobre-vez`. **Uma por tela.** Ao tocar, `transform: scale(.97)` em 120 ms |
| `.botao--sec` | fundo `--cor-superficie-2`, texto `--cor-tinta` |
| `.botao--fantasma` | sem fundo, texto `--cor-tinta-2`, sublinhado ao passar o mouse |
| `.botao[disabled]` | fundo `--cor-superficie-2`, texto `--cor-tinta-3`, `cursor: not-allowed`. **Nunca âmbar pálido** |
| `.selo` | mono 13, ícone de 12 com 6 de gap, sem fundo. Variantes `--editando`, `--precisa`, `--pronta`, `--aprovado`, `--parou` (a de parou é cartela invertida com 2 × 6 de padding e raio 4) |
| `.lista` / `.linha` | linha com mínimo de 56 px, grid `[ícone 40] [texto 1fr] [valor auto] [chevron 20]`, divisória entre itens, sem borda externa |
| `.resumo` | o bloco de topo de cada página de consulta: número em `--t-display` mono, ou frase em `--t-titulo`, e uma linha `--t-apoio` |
| `.chip` | altura 36, raio pílula, fundo `--cor-superficie-2`, texto 15 600. Ativo: fundo `--cor-tinta`, texto `--cor-fundo` |
| `.segmentos` | fileira de `.chip` com rolagem horizontal e `scroll-snap`, sem quebrar linha |
| `.cartela` | parada ou falha: fundo `--cor-tinta`, texto `--cor-fundo`, raio 10, padding 16, ícone de 20 e uma frase 17 600 + uma linha 15 |
| `.campo` | altura 48, fundo `--cor-superficie`, borda 1 px `--cor-linha`, raio 10. No foco, borda 2 px `--cor-tinta`. Inválido: cartela pequena embaixo, nunca borda vermelha |
| `.disco` | avatar do agente, 32 px (24 nas listas), círculo com a inicial em Montserrat Black 13 sobre `--cor-superficie-2` e anel de 2 px na cor do agente (`equipe.json`). Se existir `/public/agentes/<slug>.png`, mostra o boneco aprovado recortado em círculo, **nunca redesenhado** |
| `.menu-mais` | botão `ellipsis` de 44 que abre um menu por item (Apagar, Editar, Desfazer). Tira o "Apagar" vermelho das listas |
| `.so-leitor` | mantém |

Componentes React da Parte A: `SeloEstado.tsx` (`{estado}` → selo com ícone e texto), `Disco.tsx` (`{agente, tamanho, vivo}`), `MenuMais.tsx` (`{itens: {rotulo, icone, aoTocar, destrutivo?}[]}`; um item destrutivo pede confirmação com uma cartela dentro do próprio menu).

### 3.5 Avisos (toast)

- Pílula escura `--cor-tinta` com texto `--cor-fundo`, 15, no rodapé, acima da barra.
- Some em 4 s, com no máximo uma linha e meia, e pode ter uma ação ("Desfazer").
- Em erro, ganha o ícone de alerta. Continua sem vermelho.

---

## 4. A página do projeto, no celular (Parte B)

### 4.1 Esqueleto (390 × 664, nunca rola no estado principal)

```
┌──────────────────────────────────────┐
│ ‹ Projetos              ● NO AR 06:48│  topo 48
├──────────────────────────────────────┤
│ KAL EM 3 LOJAS                        │  cabeça 56: nome Anton 32 (toque = ficha)
│ SUPER KAL · 56 VÍDEOS · O EDITOR DECIDE│  meta mono 13 tinta-2
│ ▬▬▬▬▬▬▬▬▬▬▬▬▬▬▭▭▭▭▭▭  ETAPA 3 DE 6 · DIRIGINDO│  régua 20 (some em pronta e aprovado)
├──────────────────────────────────────┤
│                                      │
│        PALCO (muda com o estado)      │  sobra (≈ 432 a 452)
│                                      │
├──────────────────────────────────────┤
│ (● V25) (24 antes) (30 tentativas)    │  rolo 44 (chips de pílula)
├──────────────────────────────────────┤
│ [ação do estado]                [💬]  │  barra de ação 64 + safe-area
└──────────────────────────────────────┘
```

- Altura do contêiner: `100svh`. O palco é `flex: 1; min-height: 0` e calcula os próprios tamanhos pela altura disponível (ResizeObserver), não pela sobra de um `max-height` fixo.
- Da sobra de hoje **saem**: os cartões de versão empilhados, a "Mesa ao vivo" e as rodadas, o relógio "Ilha ao vivo 00:00", "Este filme: US$ 3,64…" e o cartão tracejado "Apagar projeto". Cada um ganha lugar fixo (seções 4.4 a 4.6).
- **Abaixo da dobra, opcional:** rolando, aparece "Suas notas" (as 3 últimas, com "Ver todas" levando à gaveta) e mais nada. A página inteira tem no máximo 1,5 tela.

### 4.2 Cabeça

- Nome: Anton 32, caixa alta, uma linha com reticências. Tocar abre a **Ficha** (seção 4.6). Há um `chevron-down` de 16 em `--cor-tinta-2` ao lado, para mostrar que dá para tocar.
- Meta em mono 13, `--cor-tinta-2`: `CLIENTE · N VÍDEOS · MODO`. É só dado: sem data, sem custo, sem id.
- **Régua de etapas (a faixa viva):** 6 segmentos de 4 px de altura com 3 px de intervalo, na largura toda, para Receber, Ler, Dirigir, Montar, Conferir e Entregar.
  - Feito: `--cor-tinta`. Atual: `--cor-lapis`, preenchendo pela fração real (por exemplo, 34 de 56 na leitura), com transição de largura de 240 ms. Futuro: `--cor-linha`.
  - À direita, em mono 13: `ETAPA 3 DE 6 · DIRIGINDO`.
  - Em `parou`, o segmento atual vira um bloco hachurado `--cor-tinta` com o texto "PAROU NA MONTAGEM".
  - Em `pronta` e `aprovado` a régua some e o palco ganha os 20 px.

### 4.3 Palco, estado por estado

Fontes de dado: a folha de contato de cada vídeo (ou um quadro do meio), os quadros-chave, o `edl.json` da versão (blocos com função e planos com origem, início e duração) e a conferência (`qa.checagens`). Cada estado tem um **plano B** para quando o dado falta: a tela nunca fica vazia nem quebra.

**a) Recebendo (`precisa`: envio aberto)**
- Película vazia: grade de 8 colunas com 1 célula por vídeo enviado e mais 1 célula tracejada com "+", que abre o seletor. Cada célula enche de baixo para cima com o progresso do upload e mostra o primeiro quadro quando termina (o `<video>` local gera uma miniatura em canvas, sem servidor).
- Acima da grade, em mono 13: `12 DE 56 ENVIADOS · 3,2 GB`.
- Abaixo, o campo **"O que você quer deste vídeo?"**: texto de 17, 3 linhas, que cresce até 6, com microfone (`Microfone.tsx`) dentro do campo, à direita. Os chips de modo (`MODOS`) ficam numa fileira `.segmentos`.
- Barra: botão âmbar "Fechar envio e começar". Fica desabilitado, com a dica "Envie ao menos 1 vídeo e diga o que quer", até haver arquivo e pedido.
- Componentes: `Envio.tsx` (mantém o tus/R2 e muda só a apresentação), `projeto/Recebendo.tsx`.

**b) Revelando (`editando`, etapa Ler)**
- **Folha de contato:** grade de 8 colunas, gap de 3, padding de 6, fundo `--cor-pelicula`, raio 4, quadros 4:5 com `object-fit: cover` e `object-position: 50% 32%`. Em cima e embaixo, o código de borda em mono 8 `--cor-borda-pelicula`, só com o número do rolo e do quadro (`ROLO 56 · 14A`), sem marca de fabricante.
- Cada vídeo ainda não lido aparece **em negativo** (`filter: invert(1) sepia(.6) saturate(2.4) hue-rotate(-14deg) brightness(.62) contrast(.92)`).
- O vídeo em leitura recebe borda interna de 2 px `--cor-lapis` e uma linha de varredura que desce com a fração lida.
- Quando a leitura daquele vídeo termina (evento do motor), o quadro vira positivo: o filtro passa a `none` em `--d-revela`.
- Abaixo da folha, a tira vazia (altura 56) com os furos e o texto mono 11 centralizado `A TIRA ESPERA A DIREÇÃO`.
- Plano B, sem quadros: as células mostram o número do vídeo em mono sobre `--cor-pelicula` e são preenchidas pelo progresso. Nunca aparece letra de monograma.
- Barra: disco do Radar, "Radar lendo o material" e `34 / 56`.

**c) Dirigindo (`editando`, etapa Dirigir)**
- A mesma folha, toda positiva.
- Enquanto a direção roda, um traço de lápis (sublinhado ondulado) passa devagar sob os quadros em que a direção está "olhando". Isso só acontece se o evento traz o índice do vídeo; sem o índice, a folha fica parada.
- Quando o EDL chega, toca o **momento-assinatura** (seção 7). Depois dele, as marcas ficam fixas na folha e a tira mostra os planos.
- Barra: disco do Faísca, "Faísca escolhendo o gancho".

**d) Montando (`editando`, etapa Montar)**
- A folha encolhe para mostrar só os vídeos usados no EDL (em geral 6 a 10), numa grade de 4 colunas, com os números a lápis mantidos.
- A tira cresce para 96 px e divide-se em planos com largura proporcional à duração.
- Cada agente pinta a sua camada **conforme o evento real**:
  - Eco: onda do som de 16 px por baixo, em `--cor-tinta-2`;
  - Paleta: a cor, plano a plano, num filtro que passa de cinza para cor;
  - Órbita: blocos de legenda em barras de 6 px por cima;
  - Verbo: o texto dos fatos.
- Contador mono: `18 DE 27 PLANOS`.
- Plano B, sem evento por camada: os planos acendem da esquerda para a direita pela fração da etapa.
- Barra: disco do agente ativo e a frase do evento.

**e) Conferindo (`editando`, etapa Conferir)**
- A tira em 96 px, com o filme em miniatura.
- Os carimbos da Lupa (21, um por checagem) entram numa grade de 7 × 3 quadradinhos de 10 px, à direita da tira (ou embaixo, se não couber): verde quando passa, X a lápis quando reprova.
- Cada falha com tempo (`quando`) ganha um X a lápis no ponto exato da tira.
- Barra: disco da Lupa, "Lupa conferindo 14 de 21".

**f) Pronta (`pronta`) — a primeira dobra mais importante**
```
┌────────────────┬───────────────┐
│                │ V25           │  Anton display
│    FILME       │ 47 S · 9:16   │  mono 13
│   9:16 exato   │ 27 PLANOS     │
│   212 × 376    │ 5 BLOCOS      │
│   ▶ toque =    │ ▪▪▪▪▪▪▪       │  selo de 21 quadradinhos (7×3)
│   modo cinema  │ ▪▪▪▪▪▪▪       │
│                │ Passou em 19 de 21. │ 15
│ 0:00 / 0:47    │ 2 pedem seu olho ›  │ 15, --cor-vez-texto (abre a gaveta Conferência)
│                │ [Aba 71]      │  etiqueta
│                │ 2 MARCAS SUAS RESOLVIDAS │ mono 13 --cor-ok (só se houver)
├────────────────┴───────────────┤
│  GANCHO      VIRADA     CONVITE │  colchetes a lápis por cima (Anton 13)
│ ▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮●│  tira = régua do player, 56 px
│   CONTEXTO      PROVA           │  colchetes por baixo
└────────────────────────────────┘
```
- **Filme:** contêiner com a proporção real do arquivo (lida em `loadedmetadata`; enquanto não chega, 9:16). A altura é `palco − tira (76) − 0`, e a largura vem dela. **Nunca há tarja:** o contêiner tem exatamente a proporção do vídeo. Fundo `--cor-pelicula`, raio 4, `playsInline`, `preload="metadata"`, pôster = quadro do gancho.
- Controles próprios por cima: botão play de 56 centralizado (círculo `rgb(0 0 0 / .45)`), tempo `0:00 / 0:47` em mono 11 no canto de baixo à esquerda. Ao tocar o play, abre o **modo cinema**.
- **Modo cinema:** o vídeo ocupa a largura toda (390 × 693 em 9:16), o topo e a barra somem, a tira fica embaixo como régua e o play/pause é tocar no vídeo. Arrastar para baixo, ou o `x` de 44 no canto, fecha. O botão "Marcar" continua flutuando no canto de baixo à direita. Usa a Fullscreen API onde existe; no iPhone, um overlay fixo de `100svh` (o player nativo de tela cheia não deixa desenhar por cima).
- **Lata (coluna direita, largura que sobra, mínimo 120):** V25 em `--t-display`; três linhas de dado em mono; o selo de 21 quadradinhos (10 px, gap de 3, verde `--cor-ok` ou âmbar `--cor-vez` nos avisos que não seguram); "Passou em 19 de 21." em 15; "2 pedem seu olho ›" em `--cor-vez-texto` (abre a gaveta Conferência, com cada falha numa linha, o tempo em mono e o toque levando o player àquele segundo); a etiqueta Aba 71 (Montserrat Black 11, fundo `--cor-lapis`, texto branco, padding 3 × 6, rotação de −2°). É a assinatura de toda peça e aparece só aqui na página.
- **Tira = régua do player:** os planos do EDL em miniatura (um quadro por plano), com furos em cima e embaixo, em `--cor-pelicula`. Colchetes a lápis marcam os 5 blocos (funções do EDL: gancho, contexto, virada, prova, convite), alternando em cima e embaixo para não colidirem, com rótulo em Anton 13 `--cor-lapis-texto`.
  - Cabeça de leitura: linha de 2 px `--cor-tinta` que segue o `currentTime`. Tocar ou arrastar na tira busca o ponto.
  - **Pinos do dono:** círculo de 10 px `--cor-lapis` com o ponto na base; verde `--cor-ok` com check quando a versão seguinte resolveu. Tocar no pino abre a marca: o quadro com o círculo desenhado e a fala transcrita.
  - Plano B, sem EDL: a tira mostra 12 quadros igualmente espaçados (do pôster e dos quadros-chave) sem colchetes.
- Barra: **"Aprovar a V25"** âmbar com o ícone `clapperboard`, depois "Marcar" (secundário, ícone `pencil`) e o botão Conversa de 44.

**g) Precisa de você (pergunta ou conferência que segurou)**
- O palco é o mesmo do estado anterior (pronta ou montando), com uma **folha de decisão** subindo por cima da metade de baixo: uma gaveta não modal de 50% de altura, que não fecha arrastando.
- Ela traz a pergunta em 17 600, no máximo 2 frases, as opções como `.botao--sec` de largura total (a recomendada primeiro, com o selo "a equipe sugere") e o campo "outra resposta" com microfone.
- Reaproveita `CartaoPergunta`, `CartaoDecisao` e `CartaoConfirma`, com a nova pele.
- Conferência que segurou: "A Lupa segurou a V24: 2 pontos" e duas linhas com tempo; ações "Assistir mesmo assim" (sec) e "Refazer os 2 pontos" (âmbar). Isso substitui `Segurada.tsx` na tela; o componente passa a renderizar dentro da folha.
- Barra: "Responder" em âmbar (reabre a folha se o dono a fechou).

**h) Parou (`parou`)**
- No palco, a última imagem válida (folha ou filme) escurecida a 40%, com a **cartela invertida** centralizada por cima:
  - ícone `octagon-pause`;
  - "Parou na montagem." (17 600);
  - a causa em uma linha, traduzida por `traduzirMensagem` ("Acabou o crédito da IA de voz.", "Sem notícia há 14 min.");
  - o que ficou salvo: "Seus 56 vídeos e a V24 estão guardados."
- Barra: "Tentar de novo" em âmbar e Conversa. Com falta de crédito, o botão vira "Ver o que falta" e abre Sistema.

**i) Aprovado**
- Igual a Pronta, com a lata trocando "Passou em 19 de 21" por "✓ Aprovada em 10/12 · 14:20" e, se publicada, "Na página de entregas do Super Kal ›" (abre o link público).
- Barra: "Baixar" em âmbar (o MP4 do master), depois "Compartilhar" (sec, Web Share API com o link de entregas ou o arquivo) e Conversa.

### 4.4 Barra de ação (64 + safe-area, sempre visível)

- Fundo `--cor-superficie`, divisória de cima de 1 px, padding 8 × 16.
- Layout: `[ação principal 1fr] [secundária auto] [Conversa 44]`.
- Em `editando`, a barra não tem botão principal. Mostra **a frase viva**:
  - disco de 32 do agente ativo (anel âmbar girando 1 volta em 2 s só se `vivo`);
  - nome do agente em 15 600 e o verbo em 15 400 `--cor-tinta-2` ("**Radar** lendo o material");
  - à direita, o contador em mono 13 (`34 / 56`).
  - Tocar abre a gaveta **Equipe agora** (seção 4.5).
- Frases vindas de `lib/equipe.json`, no máximo 6 palavras, sem nome de arquivo e sem "ouvindo e olhando o vídeo 20".
- A troca de frase é um cross-fade de 240 ms com deslocamento de 4 px para cima. Se a nova frase chega em menos de 1,5 s, a anterior fica até completar 1,5 s, para não piscar.

### 4.5 Gavetas do projeto (tudo o que saiu da tela principal)

| gaveta | aberta por | conteúdo |
|---|---|---|
| **Equipe agora** | toque na frase da barra (`editando`) | **Checklist das 6 etapas** (Receber … Entregar), com check, a atual destacada com o disco e a fração, e as futuras em `--cor-tinta-3`. Embaixo, "Na mesa agora": até 4 linhas `[disco] Nome · frase de 6 palavras · 00:42` (tempo desde o início do passo, só para passo vivo). Rodapé: "Ver o registro completo ›" |
| **Versões** | chip "V25" ou "24 antes" do rolo | **Película horizontal** com `scroll-snap`: uma miniatura 9:16 de 96 × 170 por versão (pôster), da mais nova para a mais antiga. Sob cada uma, "V24" em Anton 17 e o selo curto (`PRONTA`, `APROVADA`, `SEGURADA 17/21`, `NÃO SAIU`). A atual tem borda de 2 px `--cor-tinta`. Tocar numa versão mostra, abaixo, as ações dela: "Assistir", "Comparar com a V25" e "Voltar para esta" (em `.menu-mais`). **Comparar:** tocar em duas e ver as duas lado a lado (195 px cada) com play sincronizado. Versão que não gerou vídeo aparece como película vazia hachurada, sem miniatura |
| **Tentativas** | chip "30 tentativas" | **Uma linha por causa, nunca uma por tentativa:** "16 vezes a direção parou e tentou de novo · resolvido", "8 paradas sem nova tentativa", "6 sem crédito da IA", "2 montagens que não fecharam (V22, V23)". Cada uma com o número em mono e um `chevron` que abre a lista das tentativas daquela causa (data, duração, motivo traduzido), recolhida. Rodapé: "Ver o registro completo ›" |
| **Registro completo** | rodapé das duas anteriores | O `Fio` e a `MesaAoVivo` atuais **com a pele nova**: linhas sem borda, mono só nos tempos, passo interrompido com ícone parado (nunca girando) e o tempo congelado no último evento. É o único lugar onde aparece "Rodada". Título: "Como foi feito" |
| **Conferência** | "2 pedem seu olho ›" ou o selo de 21 | As 21 checagens agrupadas em "Precisam do seu olho" (abertas) e "Passaram" (recolhida, "19 ›"). Falha com tempo é tocável e leva o player ao ponto |
| **Ficha** | toque no nome | Abas `.segmentos`: **Pedido** (o texto do dono e "Editar pedido"), **Material** (a grade dos vídeos, "+ Enviar mais", espaço usado), **Cliente** (logo, nome, link de entregas, `LinkCliente`), **Custo** ("Este filme: US$ 3,64", a única tela onde aparece custo no projeto, com a quebra por etapa em lista mono), **Avisos** (`AvisosNoCelular`). No rodapé da ficha, `.botao--fantasma` "Apagar projeto…", que abre confirmação em cartela ("Apagar KAL EM 3 LOJAS e os 56 vídeos? Não dá para desfazer." · "Apagar" sec + "Cancelar") |
| **Conversa** | botão 💬 da barra (`message-circle`) | Gaveta alta (85svh) com o `Fio` da conversa (mensagens do dono e da equipe), campo com microfone fixo embaixo, chips de ações rápidas ("Deixa mais curto", "Troca a música", "Voltar para a V24") em `.segmentos`. Cada resposta da equipe que mudou algo traz "Desfazer" (padrão Descript). Mensagem com tempo do vídeo mostra o chip `0:19` (toque = player no ponto) |
| **Aprovar** | "Aprovar a V25" | Ver a seção 4.7 |

**Rolo (44 px, entre o palco e a barra):** `.segmentos` com três chips de pílula, todos com alvo de 44:
- `● V25`: fundo `--cor-tinta`, texto `--cor-fundo`, ponto do estado;
- `24 antes`;
- `30 tentativas`: só aparece se houver; em mono 13 caixa alta, igual ao mock.

Chip com zero não aparece.

### 4.6 O que acontece com cada coisa que está hoje na página

| hoje | depois |
|---|---|
| Cartões V25, V24, V23 e "22 versões antigas" | Lata (só a atual) e a gaveta Versões |
| "Mesa ao vivo", rodadas, "Radar ouvindo e olhando…" com 7480:49 | Palco, frase da barra e Equipe agora; o detalhe vai para Registro completo |
| 30 linhas "Rodada · parou com erro" e 14 "conferência reprovou" | Chip "30 tentativas" e a gaveta Tentativas, agrupada por causa |
| "Ilha ao vivo 00:00" | Luz NO AR com o tempo real, ou nada |
| Checkbox "Mandar para a página de entregas ao aprovar" já marcado | Escolha explícita na gaveta Aprovar |
| "Pedir ajuste" 3 vezes | "Marcar" na barra e a Conversa; nenhum botão de ajuste em versão antiga |
| "Este filme: US$ 3,64 · mesa · conversa" | Ficha › Custo |
| Cartão tracejado "Apagar projeto" | Ficha › rodapé, fantasma |
| "Suas notas" | Abaixo da dobra (3 últimas) e "Ver todas" na gaveta |
| Cor do vídeo (`Cor.tsx`) | Ficha › Material (ou ação da Conversa) |

### 4.7 Aprovar (o risco de publicar sem querer acaba aqui)

1. Tocar "Aprovar a V25" abre a gaveta **Aprovar a V25**, com a miniatura de 64 px, "47 s · passou em 19 de 21" e a pergunta **"Para onde vai?"**:
   - opção A: `.linha` com rádio, "**Só aprovar** · fica aqui no editor";
   - opção B: "**Aprovar e publicar** · vai para a página de entregas do **Super Kal**. Quem tiver o link vê."
2. Nenhuma opção vem marcada na primeira vez. Depois, vem marcada a última usada **para aquele cliente** (`localStorage`, try/catch).
3. O botão âmbar fica no rodapé da gaveta e muda o texto conforme a escolha: "Aprovar" ou "Aprovar e publicar". Fica desabilitado até escolher.
4. Ao confirmar: o som da claquete (`baterClaquete`, se ligado em Sistema), a gaveta fecha, a lata ganha "✓ Aprovada" com o check desenhado em 300 ms e o topo vira "✓ APROVADO". O aviso "V25 aprovada" tem "Desfazer" por 8 s; se publicou, o desfazer retira da página.

### 4.8 Marque e fale (o gesto do dono)

1. "Marcar" na barra, ou o botão flutuante no modo cinema, **pausa o filme** e põe uma camada SVG por cima do quadro. O topo vira "● MARCANDO 0:19" e a barra vira "Circule o que quer mudar" em 15 `--cor-tinta-2`.
2. **Circular:** arrastar o dedo desenha o traço com o mesmo lápis (`stroke --cor-lapis`, largura 3, filtro cera da seção 7.4). Ao soltar, o traço fecha num laço suavizado (Catmull-Rom). **Alternativa por toque:** um toque simples põe um círculo de 64 px centrado no ponto. Um segundo traço substitui o primeiro.
3. Com o círculo feito, a barra vira o botão **"Segure para falar"**, em `--cor-lapis` com texto branco (é a mão do dono, não uma ação de sistema):
   - segurar grava (`Microfone.tsx`) e mostra a onda ao vivo e o tempo em mono;
   - soltar envia;
   - arrastar para a esquerda cancela;
   - **alternativa sem segurar:** tocar uma vez começa a gravar e tocar de novo termina; o ícone de teclado ao lado troca para texto.
4. Enviado: o pino cai na tira no segundo exato (200 ms, `--curva-entrada`), o filme volta a tocar e o aviso diz "Marca enviada · a equipe vai ajustar".
5. A marca guarda **versão + segundo + região (x, y, raio, em fração do quadro) + áudio/texto**. Na versão seguinte, se o motor diz que resolveu, o pino fica verde e a lata mostra "2 MARCAS SUAS RESOLVIDAS". Pino de versão antiga **nunca** aparece na tira de outra versão (lição do Frame.io).
6. Dependência da Forja: a rota de comentário no tempo, que já existe, precisa aceitar a região. Até lá, a região vai na mensagem como texto ("região: centro-esquerda") e o pino funciona igual.

### 4.9 Computador (1024 px ou mais)

```
┌ topo 56: ‹ Projetos · KAL EM 3 LOJAS (Anton 22) ───────────── ● NO AR 06:48 ┐
├──────────────────────────────────────────────┬──────────────────────────────┤
│ meta mono · régua de 6 etapas                 │  FILME 9:16                  │
│                                              │  largura = clamp(400px,      │
│  PALCO GRANDE                                │   (100svh−200px)·9/16, 480px)│
│  folha de contato 12 colunas / lata          │  sticky top 72               │
│  (em Pronta: lata + conferência aberta +     │  tira = régua sob o filme    │
│   "Suas notas")                              │  [Aprovar a V25] [Marcar]    │
│                                              │  [Conversa]                  │
│  rolo: ● V25 · 24 antes · 30 tentativas      │                              │
└──────────────────────────────────────────────┴──────────────────────────────┘
```
- Grid `minmax(0, 1fr) clamp(400px, 34vw, 480px)` com gap de 32. A coluna da direita é `position: sticky; top: 72px`.
- A barra de ação não é fixa no rodapé: fica sob o filme, na coluna da direita, com a mesma ordem.
- As gavetas abrem como painel lateral direito de 440 por cima.
- A Conversa abre no painel lateral e **pode ficar aberta** enquanto se assiste (empurra o grid em vez de cobrir quando a janela tem 1440 px ou mais).
- Atalhos: espaço = play/pause, M = marcar, ← → = 1 s, A = abrir Aprovar.

---

## 5. Demais páginas (Parte C)

Padrão de toda página de consulta: **`.resumo` em cima (a resposta numa linha), detalhe recolhido, uma tela.** Título em `--t-titulo` 700, sem Anton gigante.

### 5.1 Início (`/projetos`)

**Celular:**
1. Título "Projetos" (22 700) e, à direita, o contador em mono 13 (`3 PROJETOS`).
2. **"Precisa de você"** (só se houver; seção primeiro, padrão Linear Priority). Projetos em `precisa`, `pronta` ou `parou`, do que espera há mais tempo para o mais recente.
3. **"Editando agora"**.
4. **"Aprovados"**: os 6 últimos e "Ver todos (N)".

**Cartão de projeto** (`.linha` alta, 152 px, sem borda; divisória entre cartões):
- À esquerda, a **miniatura real 9:16 de 72 × 128**, raio 4, nesta ordem de preferência:
  1. pôster da última versão (quadro do gancho);
  2. mosaico 2 × 2 dos primeiros quadros da folha;
  3. película vazia com o número de vídeos em mono.
  **Nunca a letra do monograma.** `monograma()` sai de uso.
- Em `editando`, a miniatura mostra a folha em mosaico com o disco do agente de 24 no canto.
- À direita:
  - nome em Anton 22, caixa alta, 2 linhas no máximo;
  - cliente em 15 `--cor-tinta-2`;
  - `SeloEstado`;
  - a frase do estado em 15: "V25 · 47 s · espera há 2 h", "Radar lendo 34 de 56", "Parou na montagem · sem crédito".
- O cartão inteiro é tocável. **Só o primeiro cartão de "Precisa de você"** ganha um botão âmbar embaixo da frase: "Assistir a V25", "Responder" ou "Tentar de novo". É o único âmbar da tela.
- Ordem e frase vêm de `estadoDoProjeto`. Some a meta "O editor decide · 56 vídeos · 05/12".

**Vazio:** a película vazia de 3 quadros, "Nenhum projeto ainda." e o botão âmbar "Criar o primeiro".

**Computador:** grid `repeat(auto-fill, minmax(220px, 1fr))` com gap de 24. Cartão vertical: miniatura 9:16 com largura de 100% (raio 4), nome em Anton 22 e cliente, selo e frase. O primeiro item do grid é o tile "+ Novo projeto": película vazia hachurada, com "+" de 32 e "Novo projeto" em 17 600, na mesma altura dos cartões e sem borda tracejada. As seções continuam ("Precisa de você" primeiro).

### 5.2 Novo projeto (`/projetos/novo`) e a rota `/novo`

Recapturar o print antes de construir: o `02` atual é a página 404.

Uma tela, sem rolar no celular:
1. "Novo projeto" (22 700).
2. **Nome do vídeo**: `.campo` com placeholder "Ex.: Kal em 3 lojas".
3. **Cliente**: `.segmentos` com os clientes de `/marcas` (logo de 20 + nome) e "+ Outro" (campo inline).
4. **Tipo**: `.segmentos` com `TIPOS_VIDEO` ("O editor decide" primeiro).
5. **Como editar**: três `.linha` com rádio, uma por `MODOS`, com o rótulo em 17 600 e a dica em 15 `--cor-tinta-2`, de uma linha. A escolha de cérebro (`EscolhaCerebro`) **não** aparece aqui; fica em Sistema.
6. Botão âmbar fixo no rodapé, acima da navegação: "Criar e enviar os vídeos". Ele leva ao projeto já no estado Recebendo (seção 4.3a).
- `app/novo/page.tsx` (novo) redireciona com `redirect('/projetos/novo')`.

### 5.3 404 (`app/not-found.tsx`)

- Bloco centrado verticalmente, alinhado à esquerda, com no máximo 34em.
- Película vazia com um quadro riscado a lápis (o traço X da seção 7.4, estático), "Corte perdido" em 22 700, "Essa página não existe." em 15 e o botão âmbar "Voltar aos projetos", todos juntos e sem meia tela vazia no meio.

### 5.4 Entrar (`/entrar`)

- Celular, de cima para baixo, com o bloco centrado verticalmente: a logo creat.MTT com 120 px de largura; o **timecode correndo** em Anton `--t-display` (`00:00:12:08`), contando em tempo real desde a abertura da página (24 quadros/s no último par), em `--cor-tinta` (no claro também). É a única ousadia da página. Com movimento reduzido, fica parado em `00:00:00:00`.
- Abaixo, uma linha em 15 `--cor-tinta-2`: "Seus vídeos, editados pela equipe creat.MTT." Sai a promessa "em até 30 minutos", que o próprio produto contradiz. Sai também o "/ 30:00".
- Campos Usuário e Senha (`.campo`, `autocomplete` certo, olho para mostrar a senha) e o botão "Entrar" **âmbar só quando pronto**. Desabilitado, usa o estilo da primitiva, com a dica embaixo: "Preencha usuário e senha".
- Erro de senha: cartela pequena, "Usuário ou senha não conferem."
- Computador: o mesmo bloco, com no máximo 400 px de largura, centrado. A folha de contato fica de fundo em `--cor-pelicula` a 6% de opacidade, só se houver imagem estática no `/public`; se não houver, nada.

### 5.5 Sistema (`/sistema`)

1. `.resumo`: "**Tudo certo**" em 22 700 (ou a cartela "Backup parado há 3 dias") e "Último backup ontem às 17:16 · cérebro: Fable" em 15.
2. `.lista` com uma linha por ajuste, cada uma mostrando o valor atual à direita e abrindo uma gaveta:
   - **Aparência**: Automático · Escuro · Claro (`.segmentos` dentro da gaveta; grava `localStorage['tema']`).
   - **Cérebro da equipe**: o valor atual; a gaveta tem `EscolhaCerebro` com uma `.linha` com rádio por opção, **no lugar do select nativo**.
   - **Som da ilha**: toggle na própria linha (`SomClaquete`), com o rótulo "Claquete e sons do lápis".
   - **Avisos no celular**: toggle na linha; a gaveta tem `AvisosNoCelular`.
   - **Backup**: "ontem 17:16"; a gaveta tem `Backup` (agora, histórico, botão "Fazer backup agora", e o link do Dropbox como botão "Abrir no Dropbox", **não** em campo aberto).
   - **Guardar arquivos por**: "30 dias"; a gaveta tem a política de retenção em 3 frases curtas e as opções.
   - **Sair**: linha fantasma no fim.

### 5.6 Caderno (`/caderno`)

1. `.resumo`: "**44 regras e 21 conferências** que a equipe segue" e, embaixo, "3 novas esta semana".
2. `.segmentos` de **filtros apenas**: Regras · Conferências · Palavras · Modos · Cor · Estudos. Os 3 chips que hoje navegam para outra tela saem e viram linhas em "Também no caderno", no fim da página (`.lista` com chevron).
3. Lista: o texto da regra em 17, com 2 linhas e reticências (`line-clamp`). Tocar expande ali mesmo.
   - Origem em 15 `--cor-tinta-2`, em linguagem natural: "do Kal em 3 lojas · 28/11", ou "de um projeto antigo · 28/11" quando o projeto foi apagado. **Sem mono.**
   - À direita, `MenuMais` (Editar, Apagar com confirmação).
   - **Duplicatas idênticas aparecem uma vez**, com "2×" em mono 13 `--cor-tinta-2`. A deduplicação é só na tela (normaliza espaço, pontuação e caixa); o arquivo do motor não muda.
   - Texto vindo do motor com vírgula dupla (", ,") ou espaço duplo é limpo na exibição.
4. Mais de 15 itens no filtro: mostra 15 e "Ver mais (29)".

### 5.7 Atualizações (`/atualizacoes`)

1. `.resumo`: "**3 novidades** instaladas esta semana".
2. Grupos por semana ("Esta semana", "Semana passada" abertos; os anteriores em "Ver anteriores (N)", recolhido).
3. Cada novidade numa `.linha`: o **ganho numa frase** em 17 (o primeiro período de "Ganho:", sem o rótulo), a data em mono 13 e `MenuMais` com "Desfazer". Tocar expande "O que muda" e "Custo", em 15, sem o ".." duplicado.
4. Nomes de tendência em inglês ganham o rótulo em português antes e o termo original entre parênteses só no detalhe. O texto fica em `lib/atualizacoes.ts`; a revisão do texto é do Verbo, e a Parte C aplica.

### 5.8 Clientes (`/clientes`)

1. `.resumo`: "**4 clientes** · 2 com página de entregas no ar".
2. `.lista`, uma linha por cliente:
   - logo de 40 × 40 num quadro `--cor-superficie-2` com raio 4 e `object-fit: contain` (**o xadrez de transparência sai da lista**; só aparece dentro da gaveta da marca, onde serve para conferir o fundo);
   - sem logo, as iniciais em Montserrat Black 15 `--cor-tinta-2` e a etiqueta "sem logo";
   - nome em 17 600 e "3 projetos · entregas no ar" em 15;
   - chevron.
   A linha inteira é tocável, o que acaba com o "ve / r" quebrado.
3. A gaveta do cliente tem a logo (com o xadrez), "Trocar logo", poses do mascote (`Marcas.tsx`), pedidos (`PedidosCliente`) e o link de entregas.

### 5.9 Biblioteca (`/biblioteca`)

1. `.resumo`: "**32 trilhas e 58 efeitos**, todos liberados para usar".
2. `.segmentos`: Trilhas · Efeitos.
3. `.linha` com o botão **ouvir** de 44 (círculo `--cor-superficie-2`, ícone `play`/`pause`; um único `<audio>` para a página toda, e tocar outro pausa o anterior), o nome em 17, a duração em mono 13 (`0:42`) e o selo curto da licença em 13 600 ("livre", "CC0", "com crédito"). Um ⓘ de 44 abre a gaveta com o texto completo da licença. **As 3 ou 4 linhas de licença em mono saem da lista.**

### 5.10 Gastos (`/gastos`)

1. `.segmentos` de meses (dezembro ativo em tinta invertida, **não âmbar**).
2. `.resumo`: "**US$ 9,13**" em mono `--t-display` e "em dezembro · maior gasto: Kal em 3 lojas (US$ 3,64)" em 15.
3. **Por projeto:** `.lista` com o **nome do projeto** (nunca o hash; projeto apagado vira "Projeto apagado"), uma barra horizontal de 4 px `--cor-tinta-2` proporcional ao maior e o valor em mono à direita. Do maior para o menor.
4. **Por tipo de serviço** (Visão, Voz, Direção…): no máximo 5 linhas, no mesmo formato.
5. "Ver as 54 chamadas ›" abre a gaveta com a lista técnica (data, modelo, valor), que é o único lugar com nome de modelo.

### 5.11 Fora de escopo agora

`app/c/[token]` (página pública de aprovação do cliente) herda os tokens novos da Parte A e não muda de estrutura nesta rodada. Pode ter um ajuste visual depois.

---

## 6. Regras de texto (para o Verbo e para quem constrói)

- Frase de agente na barra: no máximo **6 palavras**, com o nome do agente + verbo no gerúndio + objeto. Nunca nome de arquivo, número de passo interno ou "ouvindo e olhando".
- Nenhum id técnico na tela do dono (`p_f26008b970`, `job_…`).
- Datas: "há 2 h", "ontem 17:16" e "28/11". Hora em 24 h. Dinheiro sempre "US$ 9,13" em mono.
- Botões começam com verbo e dizem o objeto: "Aprovar a V25", "Tentar de novo", "Fechar envio e começar".
- `metadata.description` em `layout.tsx`: "Editor de vídeo da creat.MTT: você envia, a equipe edita e você aprova."

---

## 7. Momento-assinatura: "O lápis passa"

### 7.1 Quando

- **Gatilho:** o projeto está aberto e o estado passa de `dirigindo` para `montando` (ou chega o `edl.json` de uma versão nova) **enquanto a página está visível** (`document.visibilityState === 'visible'`).
- **Uma vez por versão:** a chave `lapis-visto-<projeto>-<versao>` fica em `localStorage`, dentro de try/catch. Abrir o projeto depois mostra as marcas já paradas.
- No palco de Pronta, um toque longo no rótulo "GANCHO" da tira repete a cena, para quem quiser ver de novo.

### 7.2 Roteiro (5 s)

| tempo | vê | ouve (só se o som da ilha estiver ligado em Sistema) | faz |
|---|---|---|---|
| 0,0–1,0 | A folha com os vídeos revelados e a luz NO AR correndo. Na barra, o disco do Faísca ganha o anel âmbar: "**Faísca** dirigindo". | silêncio | nada |
| 1,0–2,0 | Corte seco (sem fade): os quadros não usados no EDL caem para `brightness(.38) saturate(.5)` em 1 quadro. A célula do vídeo do gancho troca para o quadro-chave exato do início do gancho e **sobe** (`scale(1.14)`, `--sombra-ergue`, z-index 3) em 240 ms `--curva-entrada`. | tic seco de mesa de corte (40 ms) | o olho vai ao quadro |
| 2,0–2,6 | O lápis desenha o **círculo** em volta do quadro (600 ms, `stroke-dashoffset` de 100% a 0, com `linear` nos primeiros 80% e desaceleração no fim) e escreve "GANCHO" e "0:00–0:10" em Anton 17 `--cor-lapis-texto` (o texto aparece com um recorte que corre da esquerda para a direita em 200 ms). | risco de lápis no papel, 300 ms, baixo (−18 dB) | — |
| 2,6–4,0 | Os outros escolhidos ganham **números no círculo** (2, 3, 4, 5…), um a cada 200 ms, na ordem do filme. Os quadros que a visão mediu como escuros ou tremidos levam **X** (150 ms cada). A tira se divide nos planos com largura de tempo, e cada plano **voa** da sua célula na folha para o lugar na tira (FLIP em 320 ms, com escalonamento de 40 ms; os 6 primeiros planos, do gancho, primeiro). | um tic por plano que encaixa, com intervalo caindo de 120 para 50 ms | — |
| 4,0–5,0 | O **colchete GANCHO** fecha sobre os primeiros 10 s da tira (traço de 300 ms). A barra muda para "**Faísca** marcou o gancho" com o botão "Ver" (sec). | o último tic | tocar no círculo ou em "Ver" faz o quadro virar vídeo ali mesmo e o gancho tocar em loop, mudo, por 3 s |

Depois de 5 s, o palco entra em Montando (a folha encolhe para os vídeos usados em 360 ms `--curva-gaveta`), com as marcas mantidas.

### 7.3 Base de dados (e plano B)

| marca | vem de | sem o dado |
|---|---|---|
| círculo + GANCHO | EDL: bloco de função `gancho` → o vídeo de origem do 1º plano e o tempo `0:00–t1` | sem a origem explícita: o vídeo com mais planos no bloco; sem bloco, não desenha o círculo |
| números | ordem do primeiro uso de cada vídeo no EDL | sem EDL, não há números |
| X | o vídeo **não usado** e com a medida da visão (escuro ou tremido) na leitura | sem a medida, **nunca** desenha X |
| voo para a tira | planos do EDL (`origem`, `inicio`, `duracao`) | sem planos, a tira acende igual, sem voo |

Dependência da Forja: o EDL com o vídeo de origem explícito (hoje é deduzido pelo caminho do áudio) e uma rota leve de miniaturas de 96 px (cerca de 1,4 MB a menos no 4G). Até lá, a Parte B lê o que existe pela rota `/api/motor/arquivos/...`, com `loading="lazy"` e `decoding="async"`.

### 7.4 Os traços (a "mão")

`componentes/projeto/tracos.ts` gera os `d` dos SVG com **semente** (a semente é `versao + indice`), para nunca sair dois iguais e o mesmo sempre sair igual na mesma versão:
- `circulo(seed, w, h)`: elipse com 1,15 volta, raio variando ±6% em 8 pontos de controle, começo e fim sobrepostos 20°, abertura de 10° no ponto de partida;
- `xis(seed, tam)`: dois traços com inclinação de 38° a 52°, o segundo 4% mais curto;
- `colchete(seed, largura, lado)`: haste com 2% de curvatura e pontas de 6 px;
- `numeroNoCirculo(n, seed)`: círculo pequeno (18 px) com o número em Anton 13;
- `sublinhado(seed, largura)`: uma onda com 2 períodos e 2 px de amplitude;
- `laco(pontos)`: suaviza o traço livre do dono (Catmull-Rom, tensão 0,5).

Estilo comum: `stroke: var(--cor-lapis); stroke-width: 3; stroke-linecap: round; fill: none; filter: url(#cera)`, com `#cera` = `feTurbulence baseFrequency .9 numOctaves 2` + `feDisplacementMap scale 1.4`. Isso dá a borda de cera. No tema claro, igual; sobre a película, o vermelho tem contraste de 4,9:1.

### 7.5 Técnica

- **Sem dependência nova.** O traço é animado com a Web Animations API em `stroke-dashoffset` (`pathLength="1"`, `stroke-dasharray: 1`). O voo é um FLIP à mão: `getBoundingClientRect` antes e depois, `transform` inverso e `animate()`. A revelação é uma transição de `filter`. O GSAP (3.15.1 no kit da casa) fica como opção, entrando só pelo devops se a WAAPI falhar no Safari.
- Sons em `lib/som.ts` (o tic de corte e o risco), carregados sob demanda, só com o som da ilha ligado. O navegador não faz o iPhone vibrar.
- **Movimento reduzido:** as marcas aparecem prontas em 120 ms (fade), sem voo e sem traço correndo. Os sons tocam só o último tic.
- Leitor de tela: cada marca tem texto equivalente numa região `aria-live="polite"`: "Faísca escolheu o gancho: vídeo 31, de 0:00 a 0:10. 8 vídeos escolhidos, 3 descartados por estarem escuros."

---

## 8. Divisão do trabalho em três partes, sem arquivo em comum

**Ordem:** a Parte A vai primeiro, com tokens, primitivas e estado único (um escritor). Em seguida, B e C rodam em paralelo. No fim, uma etapa curta da Parte A (A2) apaga o CSS morto.

**Regra de CSS:** só a Parte A escreve em `app/globals.css`. B e C escrevem só nos seus arquivos novos de CSS, com prefixo próprio (`.pj-` na B, `.pg-` na C), e montam sobre as primitivas. As classes antigas do projeto e das páginas continuam no globals até a A2.

### PARTE A · base visual (escreve **só** estes arquivos)

| arquivo | o que muda |
|---|---|
| `app/globals.css` | Ficha nova; tokens da seção 1 (escuro, claro e `data-tema`); reset; primitivas da seção 3.4; casca (topo, nav celular, nav computador, gaveta, avisos); apelidos dos nomes antigos (`--cor-ambar` → `--cor-vez`, `--cor-erro` → cartela, `--r1..r7` → os 4 raios). A2: apagar regras sem uso (conferir com `grep` das classes no `componentes/` e no `app/`) |
| `app/layout.tsx` | `themeColor` novo, `description` sem "30 minutos", script inline de tema e `<html data-tema>` |
| `app/projetos/layout.tsx` | casca do grupo projetos (Topo com a rota; sem nav em `[id]`) |
| `componentes/Topo.tsx` | topo de 48 (celular) ou 56 (computador), luz NO AR (lê `estadoDoProjeto` por contexto ou prop), navegação inferior de 4 itens sem âmbar, navegação do computador, menu Mais. Continua importando `conversa/ChaveConversa`, sem editá-lo |
| `componentes/Gaveta.tsx` | gaveta da seção 3.3 |
| `componentes/Avisos.tsx` | pele nova do aviso |
| `componentes/SeloEstado.tsx` (novo) | selo único |
| `componentes/Disco.tsx` (novo) | avatar do agente |
| `componentes/MenuMais.tsx` (novo) | menu por item |
| `lib/estadoUnico.ts` (novo) | `estadoDoProjeto` (seção 2) |
| `lib/estados.ts` | `seloDoProjeto` passa a usar `estadoDoProjeto`; rótulos com o vocabulário fixo; `traduzirMensagem` cobre "sem crédito" e "sem notícia há N min" |
| `public/manifest.webmanifest` | `theme_color` e `background_color` novos |

**Pronto quando:** os prints das 10 telas atuais continuam funcionando com a casca nova (nada quebra pelos apelidos); a navegação some em `/projetos/[id]`; `verificacao-visual` passa em celular e computador, claro e escuro.

### PARTE B · página do projeto (escreve **só** estes arquivos)

| arquivo | o que muda |
|---|---|
| `app/projetos/[id]/page.tsx` | importa `@/componentes/projeto/projeto.css` e passa os dados iniciais |
| `componentes/Projeto.tsx` | vira o orquestrador (≤ 300 linhas): lê o estado, escolhe o palco, monta a cabeça, o rolo, a barra e as gavetas. As funções exportadas (`extrairLinks`, `ehPastaDrive`, `resumoConferencia`) continuam com a mesma assinatura |
| `componentes/projeto/projeto.css` (novo) | todo o CSS da página, com prefixo `.pj-` |
| `componentes/projeto/Cabeca.tsx` (novo) | nome, meta e régua de etapas |
| `componentes/projeto/Palco.tsx` (novo) | escolhe entre Recebendo, Folha, Pronta e Parou |
| `componentes/projeto/Recebendo.tsx` (novo) | a seção 4.3a (usa `Envio.tsx`) |
| `componentes/projeto/Folha.tsx` (novo) | a folha de contato: negativo, revelação, quadro erguido, marcas |
| `componentes/projeto/Tira.tsx` (novo) | a tira e régua do player: planos, colchetes, cabeça de leitura, pinos, busca |
| `componentes/projeto/Player.tsx` (novo) | o player próprio, sem tarja, com o modo cinema |
| `componentes/projeto/Lata.tsx` (novo) | V25, dados, selo de 21, Aba 71 |
| `componentes/projeto/Rolo.tsx` (novo) | os 3 chips |
| `componentes/projeto/BarraAcao.tsx` (novo) | a barra por estado e a frase viva |
| `componentes/projeto/Versoes.tsx` (novo) | a gaveta Versões (película, comparar, voltar) |
| `componentes/projeto/Tentativas.tsx` (novo) | o agrupamento por causa |
| `componentes/projeto/EquipeAgora.tsx` (novo) | o checklist de 6 etapas e quem está na mesa |
| `componentes/projeto/Conferencia.tsx` (novo) | a gaveta das 21 checagens |
| `componentes/projeto/Ficha.tsx` (novo) | pedido, material, cliente, custo, avisos e apagar |
| `componentes/projeto/Aprovar.tsx` (novo) | a gaveta da seção 4.7 |
| `componentes/projeto/Marcar.tsx` (novo) | o gesto da seção 4.8 |
| `componentes/projeto/Lapis.tsx` (novo) | o momento-assinatura (seção 7) |
| `componentes/projeto/tracos.ts` (novo) | os traços com semente |
| `componentes/conversa/*` (todos: `Barra`, `CartaoConfirma`, `CartaoDecisao`, `CartaoPergunta`, `ChaveConversa`, `Fio`, `GrupoMesa`, `LinhaFerramenta`, `LinhaPasso`, `MesaAoVivo`, `Microfone`, `Pecas`, `Rodada`, `useConversa.ts`) | pele nova; `GrupoMesa` sem ícone girando em passo interrompido e com o tempo congelado; `MesaAoVivo` e `Rodada` só no Registro completo; `Barra` vira o campo da gaveta Conversa |
| `componentes/Envio.tsx`, `Segurada.tsx`, `Notas.tsx`, `Cor.tsx`, `LinkCliente.tsx`, `ApagarProjeto.tsx` | pele nova e mudança de lugar (ver a seção 4.6) |
| `lib/equipe.json`, `lib/equipe.ts` | frases de até 6 palavras (texto do Verbo) |
| `lib/fio.ts`, `lib/conversa.ts`, `lib/som.ts`, `lib/acoes.ts` | o que a página precisar (sons do lápis em `som.ts`; marca com região em `acoes.ts`). C e A só importam |

B **importa sem editar**: `Gaveta`, `SeloEstado`, `Disco`, `MenuMais`, `Avisos` (A); `AvisosNoCelular` e `lerMarcas` de `Marcas.tsx` (C).

**Pronto quando:**
- No iPhone 13 (390 × 664), nos estados Recebendo, Revelando, Dirigindo, Pronta, Parou e Aprovado, nada rola na primeira dobra, e a página toda tem no máximo 1,5 tela.
- O filme não tem tarja.
- A parte fixa ocupa até 20% da altura.
- Não há uma linha sequer de "Rodada" fora do Registro completo.
- Não há relógio correndo em `pronta` nem em `aprovado`.
- O Aprovar sem escolha explícita fica desabilitado.
- O lápis toca uma vez e respeita o movimento reduzido.
- Percorrido no `navegador` com o projeto real (Kal, 56 vídeos, V25): aprovar com "Só aprovar" num projeto de teste, nunca no do cliente.
- `verificacao-visual` passa em claro e escuro.

### PARTE C · demais páginas (escreve **só** estes arquivos)

| arquivo | o que muda |
|---|---|
| `app/paginas.css` (novo) | CSS das páginas, com prefixo `.pg-`, importado por cada página abaixo |
| `app/page.tsx` | mantém o redirecionamento (ajuste só se preciso) |
| `app/projetos/page.tsx` | o Início da seção 5.1 |
| `app/projetos/novo/page.tsx`, `componentes/NovoProjeto.tsx` | a seção 5.2 |
| `app/novo/page.tsx` (novo) | redireciona para `/projetos/novo` |
| `app/not-found.tsx` | a seção 5.3 |
| `app/entrar/page.tsx`, `componentes/FormEntrar.tsx`, `componentes/Iso.tsx` | a seção 5.4 (o `Iso` também é usado por `c/[token]`: manter a API) |
| `app/sistema/layout.tsx`, `app/sistema/page.tsx`, `componentes/EscolhaCerebro.tsx`, `componentes/Backup.tsx`, `componentes/SomClaquete.tsx`, `componentes/AvisosNoCelular.tsx` | a seção 5.5 (o `AvisosNoCelular` também aparece na Ficha da B: manter a API) |
| `app/caderno/layout.tsx`, `app/caderno/page.tsx`, `componentes/MemoriaLista.tsx`, `componentes/Referencias.tsx` | a seção 5.6 |
| `app/atualizacoes/layout.tsx`, `app/atualizacoes/page.tsx`, `componentes/Novidades.tsx`, `lib/atualizacoes.ts` | a seção 5.7 |
| `app/clientes/layout.tsx`, `app/clientes/page.tsx`, `componentes/Marcas.tsx`, `componentes/PedidosCliente.tsx` | a seção 5.8 (`lerMarcas` mantém a assinatura) |
| `app/biblioteca/layout.tsx`, `app/biblioteca/page.tsx`, `componentes/Biblioteca.tsx` | a seção 5.9 |
| `app/gastos/layout.tsx`, `app/gastos/page.tsx` | a seção 5.10 |

C **importa sem editar**: as primitivas e os componentes da A e `lib/acoes.ts`, `lib/som.ts` e `conversa/ChaveConversa` da B.

**Pronto quando:**
- No celular, Início, Novo, Sistema, Biblioteca, Clientes e Entrar cabem numa tela; Caderno, Atualizações e Gastos, com o detalhe recolhido, em até 1,5 tela.
- Não sobra nenhum hash, nenhuma letra de monograma, nenhum "Apagar" vermelho solto, nenhum select nativo de largura total nem Anton gigante.
- Há um só âmbar por tela.
- `verificacao-visual` passa em claro e escuro, no celular e no computador.

### Fora das partes (motor, Forja), em paralelo, sem bloquear

1. Estados verdadeiros: a v1 presa em "montando", "feita" que no motor é reprovada, o passo aberto sem fim.
2. O EDL com o vídeo de origem explícito.
3. A rota de miniaturas de 96 px (folha e pôster por versão).
4. A marca com região na rota de comentário no tempo.
5. A causa da parada classificada (`retentou`, `sem_retentativa`, `sem_credito`, `sem_noticia`) para a gaveta Tentativas.

Até lá, B e C usam os planos B descritos em cada seção.

---

## 9. Conferência final (antes de dizer pronto)

1. Fotografar de novo as 10 telas, nas mesmas condições do "antes" (iPhone 13 e 1440 × 900), **nos dois temas**, incluindo `/projetos/novo` (que faltou).
2. Medir: altura de cada página no celular (meta: projeto ≤ 1,5 tela; consulta ≤ 1,5), parte fixa no projeto (≤ 20%), largura do filme no PC (≥ 400 px), número de tamanhos de fonte no CSS (6), número de raios (4), estilos inline com cor ou tamanho (0).
3. Teste do dono: abrir o projeto Kal e responder em 5 s "está editando?", "qual a versão?" e "o que eu aperto?". Fazer o mesmo com alguém que nunca viu o editor.
4. Lupa no iPhone real: Safari e app instalado, 4G, claro e escuro, movimento reduzido ligado.
