// Aba Atualizações (pedido do dono, 03/12/2026): o que mudou no editor, em linguagem do dono, a mais nova primeiro.
// Quem mexe no editor (conversa ★ EDITOR · ENGENHARIA) acrescenta uma linha aqui a cada atualização que vai ao ar.
export type Atualizacao = { data: string; titulo: string; itens: string[] };

export const ATUALIZACOES: Atualizacao[] = [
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
