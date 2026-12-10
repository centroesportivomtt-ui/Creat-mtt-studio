'use client';
// Gaveta (especificação do redesenho, 3.3): no celular, folha que sobe do rodapé (raio 16 só em cima, alça 36x4, até 85svh,
// rolagem interna); no computador (1024 px ou mais), painel lateral direito de 440 px na altura toda. Fecha pelo ×, pelo
// véu, por Esc e arrastando (para baixo no celular, para a direita no painel). Foco preso dentro, aria-modal e foco de
// volta ao gatilho: Drawer do Base UI vestido com os tokens da casa. Sem animação com movimento reduzido (CSS).
// Uso: <Gaveta aberta={a} aoMudar={setA} titulo="Versões">conteúdo</Gaveta>
// Sem `aoMudar` controlado por fora, use `gatilho` (o botão que abre).
import { Drawer } from '@base-ui/react/drawer';
import { X } from 'lucide-react';
import { useEffect, useState, type ReactElement, type ReactNode, type RefObject } from 'react';

type Props = {
  aberta?: boolean;
  aoMudar?: (aberta: boolean) => void;
  titulo: ReactNode;
  descricao?: ReactNode;
  children: ReactNode;
  /** elemento que abre a gaveta (vira o Drawer.Trigger, sem perder classe nem data-teste) */
  gatilho?: ReactElement;
  /** data-teste do painel, para o aceite achar a gaveta aberta */
  teste?: string;
  /** mantém o conteúdo montado com a gaveta fechada (campos de formulário que precisam continuar valendo) */
  manterMontada?: boolean;
  /** depois de fechar (animação terminada): devolve o foco ou limpa estado */
  aoFechar?: () => void;
  /** campo que recebe o foco ao abrir (ex.: o texto do ajuste); sem ele, o primeiro elemento focável */
  focoInicial?: RefObject<HTMLElement | null>;
  /** 'auto' (padrão): folha no celular e painel lateral no computador. 'baixo': folha sempre, também no computador */
  lado?: 'baixo' | 'auto';
  /** altura fixa de 85svh no celular (Conversa); sem ela a altura segue o conteúdo até 85svh */
  alta?: boolean;
  /** false: não modal (a página continua tocável por trás, sem véu); a folha de decisão do projeto usa assim */
  modal?: boolean;
  /** toque fora não fecha (só o × ou a escolha) */
  semFecharFora?: boolean;
  /** classe a mais no painel (CSS da página, com o prefixo dela) */
  classe?: string;
  /** rodapé fixo da gaveta (o botão âmbar dela); fica sempre à vista, fora da rolagem */
  rodape?: ReactNode;
};

const LARGO = '(min-width: 1024px)';
/** true no computador (1024 px ou mais). No servidor e no primeiro quadro, falso: a folha de baixo é o padrão seguro. */
function useLargo() {
  const [largo, setLargo] = useState(false);
  useEffect(() => {
    const m = window.matchMedia(LARGO);
    const f = () => setLargo(m.matches);
    f();
    m.addEventListener('change', f);
    return () => m.removeEventListener('change', f);
  }, []);
  return largo;
}

export default function Gaveta({ aberta, aoMudar, titulo, descricao, children, gatilho, teste, manterMontada, aoFechar, focoInicial,
  lado = 'auto', alta = false, modal = true, semFecharFora = false, classe, rodape }: Props) {
  const largo = useLargo();
  const lateral = lado === 'auto' && largo;
  return (
    <Drawer.Root open={aberta} onOpenChange={(a) => aoMudar?.(a)} onOpenChangeComplete={(a) => { if (!a) aoFechar?.(); }}
      swipeDirection={lateral ? 'right' : 'down'} modal={modal} disablePointerDismissal={semFecharFora}>
      {gatilho && <Drawer.Trigger render={gatilho} />}
      <Drawer.Portal keepMounted={manterMontada}>
        {modal && <Drawer.Backdrop className="gaveta__fundo" />}
        <Drawer.Viewport className="gaveta__vista" data-lado={lateral ? 'lateral' : 'baixo'}>
          <Drawer.Popup className={`gaveta${classe ? ` ${classe}` : ''}`} data-teste={teste} initialFocus={focoInicial}
            data-lado={lateral ? 'lateral' : 'baixo'} data-alta={alta || undefined}>
            {!lateral && <div className="gaveta__alca" aria-hidden="true" />}
            <Drawer.Content className="gaveta__conteudo">
              <div className="gaveta__cabeca">
                <Drawer.Title className="gaveta__titulo">{titulo}</Drawer.Title>
                <Drawer.Close className="gaveta__fechar" aria-label="Fechar">
                  <X aria-hidden="true" />
                </Drawer.Close>
              </div>
              {descricao && <Drawer.Description className="gaveta__descricao">{descricao}</Drawer.Description>}
              {children}
            </Drawer.Content>
            {rodape && <div className="gaveta__rodape">{rodape}</div>}
          </Drawer.Popup>
        </Drawer.Viewport>
      </Drawer.Portal>
    </Drawer.Root>
  );
}
