# Formato: tipografia cinética em cena (referência @chamadegui, Reel de 10/09/2026)

Link público: https://www.instagram.com/reel/DdH2VWuRvou/ (34 s, corte de podcast, 197 palavras por minuto, 4,4 cortes a cada 10 s).
Pedido do dono (01/12/2026): "Quero esse nível de edição. Copie tudo, estude tudo, mapeie tudo e execute em nosso sistema."
A casa traz a TÉCNICA com a assinatura da creat.MTT (âmbar/vermelho da marca, Aba 71), nunca a arte, a marca nem o texto do autor.

## O que faz o vídeo funcionar (medido nos quadros)

1. **Legenda cinética dentro da cena.** Palavras pequenas, minúsculas, sem serifa pesada e apertada (tipo Helvetica Bold, espaçamento negativo), brancas, que nascem uma a uma e ficam ACUMULADAS em volta de quem fala (esquerda, direita, em degraus), não numa linha fixa. Tamanho de ~3% da altura.
2. **Palavra-chave explode.** A palavra central da frase ("criativo", "treinar") entra GIGANTE (35 a 60% da largura), vermelha, com borrão de movimento, e pode ficar ATRÁS da pessoa ou cortada pela borda. As pequenas continuam em volta. Uma por frase, no máximo.
3. **Recuo de câmera impossível.** Do rosto fechado para o cenário inteiro e depois para um plano aberto externo (zoom out contínuo), com o texto preso no espaço.
4. **Preto e branco na ênfase.** No argumento forte o plano vira P&B por 1 a 2 s e SÓ o texto fica vermelho. Volta a cor no corte seguinte.
5. **Cartão tipográfico.** Tela cheia em creme (#DCE5D2), tipografia condensada vermelha em caixa alta, construindo a frase-tese palavra a palavra ("CRIATIVIDADE / É SOLUÇÃO / DE PROBLEMAS"), da esquerda para a direita, cada parte maior que a anterior.
6. **Moldura de cartões.** Fundo creme, o vídeo dentro de cartão com canto bem arredondado (dois cartões lado a lado: quem ouve e quem fala), legenda vermelha pequena embaixo.
7. **Paleta curta e assinatura fixa.** Verde do cenário, creme, vermelho, branco. Marca pequena no canto inferior esquerdo e ® no direito em TODOS os quadros.
8. **Ritmo.** Troca de recurso a cada 3 a 4 s (cinética → P&B → cartões → cartão tipográfico → plano aberto → fecho com flash branco). Nenhum recurso se repete em seguida.

## Como a casa faz (peças do kit e do motor)

| técnica | peça nossa | estado |
|---|---|---|
| 1 e 2 | modelo `legenda_cinetica` (kit) | a construir |
| 4 | efeito `pb` (motor, fx) | a construir |
| 5 | modelo `cartao_tipo` (kit) | a construir |
| 6 | modelo `moldura_cartao` (kit, janela arredondada sobre o vídeo) | a construir |
| 7 | `hud` já existe; assinatura Aba 71 | já temos |
| 3 | zoom out por enquadre já existe; plano externo gerado por IA é decisão do dono (pago) | parcial |
| 8 | regra na skill `direcao-ultra-criativa` | a escrever |

Cores da casa para este formato: creme `#E9E4D8`, vermelho Aba 71 `#E5231B`, âmbar `#F5B84D`, branco `#FFFFFF`.
