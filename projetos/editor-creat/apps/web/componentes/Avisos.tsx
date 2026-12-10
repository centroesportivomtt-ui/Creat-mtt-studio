'use client';
// Avisos (especificação do redesenho, 3.5): pílula escura de tinta com texto do fundo, 15 px, no rodapé e acima da barra
// (ou da navegação). Somem em 4 s, uma linha e meia no máximo, e podem ter UMA ação ("Desfazer"). Em erro ganham o ícone
// de alerta, sem vermelho (o vermelho da casa é o lápis, nunca erro). Sonner, vestido com os tokens.
// Os erros de verdade continuam também na própria tela (role="alert" junto do botão): o aviso é retorno, não o único lugar.
import { Check, CircleAlert, Info } from 'lucide-react';
import { Toaster, toast } from 'sonner';

export function Avisos() {
  return (
    <Toaster
      position="bottom-center"
      visibleToasts={2}
      duration={4000}
      gap={8}
      offset={{ bottom: 'var(--avisos-baixo)' }}
      mobileOffset={{ bottom: 'var(--avisos-baixo)', left: '16px', right: '16px' }}
      swipeDirections={['left', 'right', 'bottom']}
      containerAriaLabel="Avisos"
      icons={{
        success: <Check aria-hidden="true" strokeWidth={2.5} />,
        info: <Info aria-hidden="true" />,
        error: <CircleAlert aria-hidden="true" />,
        warning: <CircleAlert aria-hidden="true" />,
      }}
      toastOptions={{ className: 'aviso-toast' }}
      style={{
        // as variáveis do Sonner apontam para os tokens: a pílula é a tinta invertida nos dois temas
        ['--normal-bg' as string]: 'var(--cor-tinta)',
        ['--normal-border' as string]: 'var(--cor-tinta)',
        ['--normal-text' as string]: 'var(--cor-fundo)',
        ['--success-bg' as string]: 'var(--cor-tinta)',
        ['--success-border' as string]: 'var(--cor-tinta)',
        ['--success-text' as string]: 'var(--cor-fundo)',
        ['--error-bg' as string]: 'var(--cor-tinta)',
        ['--error-border' as string]: 'var(--cor-tinta)',
        ['--error-text' as string]: 'var(--cor-fundo)',
        ['--border-radius' as string]: 'var(--raio-pilula)',
        ['--width' as string]: 'min(420px, calc(100vw - 32px))',
      }}
    />
  );
}

/** Retorno curto de uma ação (sucesso, informação, erro com "Tentar de novo" ou "Desfazer"). */
export const avisar = {
  ok: (texto: string) => toast.success(texto),
  info: (texto: string) => toast(texto),
  erro: (texto: string, tentar?: () => void) =>
    toast.error(texto, tentar ? { action: { label: 'Tentar de novo', onClick: tentar }, duration: 6000 } : undefined),
  /** "V25 aprovada" com "Desfazer" por 8 s (padrão do Aprovar e das respostas da Conversa) */
  desfazer: (texto: string, aoDesfazer: () => void, duracao = 8000) =>
    toast.success(texto, { action: { label: 'Desfazer', onClick: aoDesfazer }, duration: duracao }),
};
