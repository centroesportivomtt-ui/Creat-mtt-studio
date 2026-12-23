'use client';
// A folha de meia tela: sobe do rodapé, fecha pelo X, pelo véu, arrastando para baixo, com Esc e com o voltar do celular.
// Drawer do Base UI (foco preso dentro, foco de volta a quem abriu, página de trás parada) com a cara da maquete.
// `rodape` fica sempre à vista, fora da rolagem (o âmbar da folha). O teclado do celular empurra a folha, não cobre o campo.
import { Drawer } from '@base-ui/react/drawer';
import { useRef, type ReactNode } from 'react';
import { useCamada } from '@/lib/camada';
import Icone from './Icone';
import './lapis.css';

// a partir daqui, soltar fecha (o Drawer sozinho só fecha depois da metade da altura, ou num puxão rápido)
const PUXOU_PX = 80;

export default function Folha({ aberta, aoFechar, titulo, children, rodape, teste }:
  { aberta: boolean; aoFechar: () => void; titulo: string; children: ReactNode; rodape?: ReactNode; teste?: string }) {
  useCamada(aberta, aoFechar);
  const folha = useRef<HTMLDivElement>(null);
  const soltou = () => { if (parseFloat(folha.current?.style.getPropertyValue('--drawer-swipe-movement-y') ?? '') > PUXOU_PX) aoFechar(); };
  return (
    <Drawer.Root open={aberta} onOpenChange={(a) => { if (!a) aoFechar(); }} swipeDirection="down">
      <Drawer.Portal>
        <Drawer.Backdrop className="lp-camada lp-veu" />
        <Drawer.VirtualKeyboardProvider>
          <Drawer.Viewport className="lp-camada lp-vista">
            <Drawer.Popup className="lp-folha" ref={folha} initialFocus={folha} onTouchEnd={soltou} data-teste={teste}>
              <header className="lp-folha__cabeca">
                <Drawer.Title className="lp-folha__titulo">{titulo}</Drawer.Title>
                <Drawer.Close className="lp-quadrado" aria-label="Fechar"><Icone nome="x" /></Drawer.Close>
              </header>
              <Drawer.Content className="lp-folha__dentro" data-com-rodape={rodape ? '' : undefined}>{children}</Drawer.Content>
              {rodape && <div className="lp-folha__fixo">{rodape}</div>}
            </Drawer.Popup>
          </Drawer.Viewport>
        </Drawer.VirtualKeyboardProvider>
      </Drawer.Portal>
    </Drawer.Root>
  );
}
