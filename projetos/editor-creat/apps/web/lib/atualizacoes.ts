// Aba Atualizações (pedido do dono, 03/12/2026): o que mudou no editor, em linguagem do dono, a mais nova primeiro.
// Quem mexe no editor (conversa ★ EDITOR · ENGENHARIA) acrescenta uma linha aqui a cada atualização que vai ao ar.
export type Atualizacao = { data: string; titulo: string; itens: string[] };

export const ATUALIZACOES: Atualizacao[] = [
  {
    data: 'Próximas',
    titulo: 'Na fila da engenharia (código a construir)',
    itens: [
      'Trocar a senha dos três logins por uma forte.',
      'Calibrar as conferências novas (estabilização, fundo da voz, contraste, logo parada) em filmes reais antes de deixá-las segurar a entrega.',
    ],
  },
  {
    data: '09/12/2026 (noite)',
    titulo: 'Ajuste sem diretor, comentário no ponto do vídeo e aviso no celular',
    itens: [
      'Ajuste direto: "abaixa a música", "tira essa fala", "troca essa palavra da legenda" são feitos na versão sem chamar o diretor. Mais rápido e quase sem custo; na dúvida, o diretor assume como antes.',
      'Comentar aqui: no player, o botão marca o segundo e a versão; o editor sabe exatamente de que ponto você está falando.',
      'Aviso no celular quando a versão fica pronta ou quando o editor precisa de você (no iPhone, com o site adicionado à Tela de Início).',
      'Texto fora do rosto: título e legenda saem de cima do rosto de quem fala antes do filme ser montado.',
      'Fecho limpo: o vídeo por baixo da logo e do convite fica desfocado, para eles lerem sozinhos.',
      'Chip com nome da equipe só aparece com a pessoa confirmada (na voz, na fala ou no seu pedido).',
      'Gemini sem cota: o próximo modelo assume na hora, e o mais forte volta sozinho depois.',
      'Conferências novas (só avisam): borda ou ondulação na estabilização, fundo da voz irregular, legenda com pouco contraste, logo parada e preço da tela diferente do falado.',
      'Sete regras suas que estavam só nas skills entraram na memória do diretor (causa antes do efeito, emoção verdadeira, nome a confirmar, direito de imagem, logo queimada, cena gerada só ilustra, nada autoral de terceiro); fala acelerada no seu padrão, 1,1x a 1,2x.',
    ],
  },
  {
    data: '09/12/2026',
    titulo: 'Envio que funciona, conversa no Gemini e tela que mostra o que está acontecendo',
    itens: [
      'Conserto do travamento: a direção caía no Claude sem crédito porque um modelo só de transcrição tinha entrado na fila do Gemini. Agora só modelo de uso geral entra, testado no formato da direção.',
      'Se um modelo do Gemini sai do ar ou recusa o pedido, o editor passa sozinho para o próximo Gemini (Carbon primeiro) antes de pensar no Claude.',
      'A conferência não reprova mais o vídeo por frase inventada pela transcrição no som ambiente ("que é isso" no tom de sala).',
      'Legendas e letreiros: se o gerador cair por falta de memória, o editor refaz sozinho com menos carga, e o erro diz a causa.',
      'Envio de vídeo consertado: o envio direto travava em 0% (armazenamento sem permissão para o site). Agora sobe direto, retoma sozinho quando a rede volta, e no celular vai em partes menores.',
      'A conversa funciona com o Gemini 4 Carbon: não depende mais do crédito do Claude.',
      'Mesa dos agentes enxuta: uma frase por passo, o técnico recolhido nos Bastidores, os passos sem problema numa linha só.',
      'A faixa do projeto diz "Corrigindo sozinho" quando a conferência reprova e o editor conserta; a reprovação aparece na mesa com o motivo.',
      'Relógio parado congela em projeto parado, "Pronto para aprovar" no lugar de "Entregue", versões antigas numa gaveta.',
      'Cada versão diz a que pedido responde, o que mudou e quem dirigiu; "Comparar com a anterior" troca o vídeo no mesmo segundo.',
      'Ajuste pedido mexe só no que foi pedido: música, cor, legendas, final, abertura e ritmo ficam iguais quando o pedido não fala deles.',
      'Modo ⚡ ULTRA: três diretores disputam a mesma peça (retenção, cinema, verdade) e o crítico junta o melhor das três.',
      'Celular: barra de baixo numa linha só, mesa e conversa agrupadas por rodada, campos com altura de toque; a página Sistema mostra o modelo que dirige agora.',
      'Barra ULTRA para o Claude Code: instalável pela equipe (/plugin install creat-ultra@creat-mtt-studio).',
      'Master 4K vertical: depois que você aprova, o editor remonta o filme em 2160x3840 das gravações originais e deixa o botão de baixar na versão.',
      'Gravação escura ou noturna: limpeza de ruído da imagem proporcional ao escuro, sem lavar a pele.',
      'Efeitos sonoros variados: um som por transição, nunca o mesmo seguido, com riser no auge.',
      'Logo de cliente em vetor: aceita SVG e PDF e vetoriza sozinho a logo PNG já cadastrada; a conferência não trava mais o filme por causa da logo.',
      'Plano de apoio nunca passa do fim da gravação (era a causa de versão reprovada em toda tentativa).',
      'Disco: confere o espaço antes de cada etapa, limpa só o que é seguro apagar e, se encher no meio, refaz só aquele plano.',
      'Gemini com tempo máximo por chamada: se o modelo demora ou está sobrecarregado, o próximo assume; se a segunda olhada falhar, o filme segue.',
      'Legenda não troca nome legítimo pelo nome da casa ("Juan Carlos" continua Juan Carlos).',
    ],
  },
  {
    data: '03/12/2026',
    titulo: 'Cérebro novo, três logins e as regras da casa',
    itens: [
      'Cérebro do editor: Gemini 4 Argon, o mais forte do Google liberado para a conta. O Carbon e o Neon entram sozinhos quando o Google liberar.',
      'Troca de cérebro na tela Sistema: Gemini (automático ou modelo fixo) ou Claude (Fable 5.2, Opus 5.5, Sonnet 5.5).',
      'O olho de IA, que confere os quadros antes de entregar, funciona com o Gemini: o editor não depende mais do Claude.',
      'Três logins: Marcos, Ruan e Xande. Cada um vê e cuida dos próprios projetos; o Marcos vê todos.',
      'Regras da casa na direção: história pelo conflito, a vibe decide corte, zoom, música e cor, auge em todo bloco, nada repetido seguido, produto citado aparece na tela, fala corrigida sai do corte.',
      'Corte palavra por palavra (alinhamento como o WhisperX) e lista de termos da casa (creat.MTT, Cimerian, Super Kal e clientes).',
      'Voz limpa com IA, volume padrão de -14 LUFS e música que abaixa sozinha sob a fala, conferidos de ponta a ponta.',
      'Cor por cena: cenas escuras e claras corrigidas e o mesmo tom entre os clipes.',
      'Master com uma só codificação do vídeo: os planos ficam sem perda até a exportação final.',
    ],
  },
];
