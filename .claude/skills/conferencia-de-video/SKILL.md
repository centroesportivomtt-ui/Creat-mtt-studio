---
name: conferencia-de-video
description: Portão obrigatório antes de qualquer vídeo sair, mesmo prova ou versão de revisão. Um comando confere a máquina (quadro solto ou repetido, legenda sobre rosto, contraste, rosto borrado, cara de recorte, som, fala esquecida), monta a folha de print parado e gera a ficha; os outros portões cobrem falas esquecidas, má interpretação, banca cega e a IA que assiste com som. Use depois de renderizar e antes de enviar, agendar ou dizer "pronto", ou quando o dono disser "muitos erros simples", "confere antes", "passou pelo portão?".
---

# Conferência de vídeo

**Não passou, não sai.** Vale para filme final, prova, corte curto e "só para você ver". Nenhum link de vídeo vai ao dono sem a ficha do mesmo arquivo.

```bash
python3 -I -B .claude/skills/conferencia-de-video/conferir.py filme.mp4 --saida <scratchpad>/ficha \
  --legendas legendas.json --falas falas.json
```

- `legendas.json`: `[{"inicio": 1.2, "fim": 2.8, "texto": "..."}]` · `falas.json`: o mesmo, com `quem` (tempos opcionais). Sem eles, as checagens de texto ficam **não verificadas**.
- Saída `0` PASSOU, `1` NÃO PASSOU, `2` PENDENTE. Falta de ferramenta vira `nao_verificado`, nunca aprovação.
- A ficha leva o sha256. Renderizou de novo, confere de novo: ficha de outro arquivo não vale.
- A pasta de saída tem quadros e falas: o script recusa pasta dentro do repositório, que é público.

## Os 6 portões

**1. Nada esquecido** (antes de montar). Duas colunas: cada fala escolhida e cada pedido do dono, e o quadro do filme onde está. Linha vazia trava. Liste a pasta de gravações de novo: os envios chegam aos poucos. Toda pessoa do filme tem a sua fala ou o motivo escrito.

**2. Quadros antes do render.** Um quadro de cada plano em tamanho real, com legenda, antes de gastar render. Plano com recorte: olhar o primeiro, o do meio e o último.

**3. Máquina.** O comando acima, mais recorte, letra e som conferidos no olho e no ouvido. `reprova` corrige. `aviso` é olhado um por um: corrige ou anota por que fica.

**4. Má interpretação.** Abra `folha-maos-*.jpg` e leia cada quadro como print sem som, na pior leitura possível, começando pelo quadro 0 (é a capa automática).

**5. Banca cega.** Quem não editou (pessoa ou agente sem o roteiro) assiste uma vez e responde: o que é isto, para quem é, o que pedem que eu faça, onde eu sairia. Depois aplica a [régua de edição](regua.md); os eliminatórios dela travam.

**6. IA que assiste com som, às cegas.**
- Ferramenta: `vidiq_video_watch`, do conector vidIQ, com o arquivo em `videoUrl`. Até 60 s e 50 MB custa 5 créditos; até 180 s e 150 MB, 10; acima disso, 25. Confira o preço na descrição da ferramenta, peça o "pode" se ele ainda não foi dado e registre o gasto.
- O vídeo sobe para a conta do dono no vidIQ. Material de cliente só vai com autorização.
- **Para colher queixas: pergunta dura.** Não conta o roteiro nem a intenção. Modelo: "Assista com som, sem contexto. Diga o que entendeu, quem fala e o que pedem de você. Liste os momentos fracos com o tempo e o motivo. Aponte qualquer coisa falsa, estranha ou que possa ser mal lida. Dê nota de 0 a 10 para gancho, imagem, som, ritmo e clareza." As notas servem para ela justificar a queixa, não para medir o vídeo.
- **Toda queixa é conferida no quadro ou no som antes de virar correção.** Ela erra: já chamou de colagem um plano filmado de verdade. O que não se confirmou fica anotado como engano dela.
- **Para decidir entre duas versões: só comparação cega, nas duas ordens.** Um arquivo com a cartela "VERSION A", um trecho, a cartela "VERSION B" e o outro trecho; pergunta neutra ("qual prende mais e por quê?"), sem dizer qual é a nova. Depois o mesmo com a ordem trocada. Se a escolha mudar com a ordem, é empate.
- **A nota solta não é régua.** No nosso teste, a pergunta dura deu quase a mesma nota ao corte novo (3, 2, 4, 4, 3) e ao antigo (3, 2, 4, 5, 4); a comparação cega separou os dois nas duas ordens (9 a 4 e 8 a 3). É um teste só, não uma lei.
- **Nota não aprova vídeo.** Quem aprova é o dono.
- Alternativa: Gemini pela API, quando o projeto tiver crédito. Chave nunca em arquivo.

## Erros que já aconteceram (checagem permanente)

**Falas e texto**
- Fala de um participante fora do filme; "obrigado" sem dizer a quem; convite que não diz para quê.
- Legenda diferente da fala, com erro de português, que pisca, pula de lugar ou aparece duas vezes.
- A mesma palavra repetida de um plano para o outro.
- Legenda sobre rosto ou mão, a menos de 5% da borda ou com contraste abaixo de 4,5 para 1.
- Palavra cortada que forma outra; número ao lado de frase que cria duplo sentido.
- Mais de uma família de letra sem motivo.

**Imagem**
- Pessoa recortada sobre cenário: contorno laranja ou claro, luz que não combina com o lugar, sem sombra no chão.
- Plano real que **parece** colagem porque a cor clareou demais o rosto contra o céu: ponha bruto e final lado a lado antes de culpar o recorte ou de aprovar a cor.
- Óculos, cabelo ou rosto comidos pelo recorte; cabeça ou braço a mais atrás de alguém; a mesma pessoa duas vezes.
- Rosto sem foco, ou borrado por mais de 2 quadros numa passagem.
- Um quadro com borda espelhada, sem a cor do plano ou com resto do plano anterior.
- Câmera lenta picada (quadros repetidos); plano de 8 ou 9 quadros que ninguém lê.
- Plano que começa na preparação do gesto: entre com o gesto já valendo.
- Mistura de linguagens visuais (filmado, colagem, tela, desenho) sem uma regra que una.
- Logo parada, pequena ou sem contraste.

**Leitura em print**
- Dedo do meio, anel de polegar e indicador, mão na virilha, braço esticado com a palma aberta.
- Carro sem cinto, moto sem capacete, motorista sem a mão no volante.
- QR code, placa, telefone ou nome legível; rosto de terceiro reconhecível.
- Afirmação sem registro.

**Som**
- Efeito sintético no lugar de gravação; efeito que some no celular (mais de 10 dB abaixo da música).
- Salto de 5 dB ou mais entre falas; última consoante cortada; buraco de som.
- Música comercial sem licença: a rede pode silenciar o vídeo inteiro.

## O que o comando não vê

Ele aponta onde olhar; não diz que está bom. **Não reconhece** gesto, pessoa repetida, membro a mais, óculos comidos, cinto, capacete, placa, erro de português, sincronia labial nem som sintético: esses itens ficam `pendente` até alguém assinar. Rosto e mão saem de cor de pele dentro do recorte da pessoa, então preto e branco, luz muito colorida e gente de costas escapam. Cor da pele e cara de recorte são pista, não prova: pôr do sol de verdade também acende o contorno. Grade, lâmpada e tela filmada às vezes passam por texto; com `legendas.json` isso cai bastante.

Medido em dois filmes nossos com lista de defeitos feita no olho: no de 60 s, apontou 9 dos 18 graves e 12 dos 42 médios, e as 6 reprovações eram defeitos de verdade. No de 96 s, já corrigido, deu 53 apontamentos, cerca de um terço alarme falso. Metade dos graves passa por ele: por isso existem os portões 4, 5 e 6. Leva de 1,5 a 3 minutos para 96 s de filme, conforme a máquina esteja livre ou ocupada.

## A ficha que acompanha o envio

Assine os itens de olho e rode de novo com `--revisao revisao.json`:

```json
{"sha256": "<o da ficha>", "itens": {"gestos": {"ok": true, "quem": "agente qa", "nota": "41 quadros olhados"}}}
```

O nome em `quem` é de quem olhou de verdade. Itens: `nada_esquecido`, `quadros_antes_do_render`, `recorte_e_lugar`, `som_de_ouvido`, `linguagem_unica`, `gestos`, `ma_interpretacao`, `seguranca_e_terceiros`, `verdade`, `banca_cega`, `ia_com_som`.

Ao dono vão o link e, em até quatro linhas: resultado, o que foi corrigido, o que ficou por escolha e **o que não foi verificado**. Nunca "conferido" sem dizer o que faltou.

## Manter vivo

Erro novo que o dono achou entra na lista acima na mesma rodada e, se der para medir, vira checagem no script com um clipe de defeito plantado:

```bash
python3 -I -B .claude/skills/conferencia-de-video/testar.py --pasta <scratchpad>/teste
```

Mudou um limite: rode o teste. O clipe limpo tem de sair sem apontamento.
