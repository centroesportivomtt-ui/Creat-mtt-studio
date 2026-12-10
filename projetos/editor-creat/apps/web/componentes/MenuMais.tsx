'use client';
// Menu por item (`.menu-mais`): o botão "…" de 44 px que abre as ações daquela linha (Editar, Apagar, Desfazer, Voltar para
// esta). Tira das listas o "Apagar" vermelho solto. Item destrutivo não apaga no primeiro toque: o menu vira uma cartela
// de confirmação ali mesmo ("Apagar? Não dá para desfazer." · Apagar · Cancelar). Teclado, Esc e foco: Base UI Menu.
// Uso: <MenuMais rotulo="Ações da regra" itens={[{ rotulo: 'Editar', icone: <Pencil />, aoTocar: editar },
//        { rotulo: 'Apagar', icone: <Trash2 />, aoTocar: apagar, destrutivo: true, confirmar: 'Apagar esta regra?' }]} />
import { Menu } from '@base-ui/react/menu';
import { Ellipsis, CircleAlert } from 'lucide-react';
import { useState, type ReactNode } from 'react';

export type ItemMenu = {
  rotulo: string;
  icone?: ReactNode;
  aoTocar: () => void;
  /** pede confirmação na cartela antes de rodar */
  destrutivo?: boolean;
  /** a pergunta da cartela (padrão: "<rótulo>? Não dá para desfazer.") */
  confirmar?: string;
  desabilitado?: boolean;
  teste?: string;
};

type Props = {
  itens: ItemMenu[];
  /** nome do botão para o leitor de tela (padrão "Mais ações") */
  rotulo?: string;
  teste?: string;
};

export default function MenuMais({ itens, rotulo = 'Mais ações', teste }: Props) {
  const [aberto, setAberto] = useState(false);
  const [confirmando, setConfirmando] = useState<number | null>(null);
  const item = confirmando !== null ? itens[confirmando] : null;
  return (
    <Menu.Root open={aberto} onOpenChange={(a) => { setAberto(a); if (!a) setConfirmando(null); }}>
      <Menu.Trigger className="menu-mais" aria-label={rotulo} data-teste={teste}>
        <Ellipsis aria-hidden="true" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner className="menu-mais__lugar" side="bottom" align="end" sideOffset={4} collisionPadding={16}>
          <Menu.Popup className="menu-mais__menu" data-confirmando={item ? '' : undefined}>
            {item ? (
              <div className="menu-mais__cartela" role="group" aria-label="Confirmar">
                <p className="menu-mais__pergunta"><CircleAlert aria-hidden="true" />{item.confirmar ?? `${item.rotulo}? Não dá para desfazer.`}</p>
                <div className="menu-mais__botoes">
                  <Menu.Item className="botao botao--sec menu-mais__sim" data-teste={item.teste ? `${item.teste}-confirmar` : undefined}
                    onClick={() => { item.aoTocar(); setConfirmando(null); }}>
                    {item.rotulo}
                  </Menu.Item>
                  <Menu.Item className="botao botao--fantasma" closeOnClick={false} onClick={() => setConfirmando(null)}>Cancelar</Menu.Item>
                </div>
              </div>
            ) : itens.map((it, i) => (
              <Menu.Item key={it.rotulo} className="menu-mais__item" disabled={it.desabilitado} data-teste={it.teste}
                data-destrutivo={it.destrutivo ? '' : undefined} closeOnClick={!it.destrutivo}
                onClick={() => { if (it.destrutivo) setConfirmando(i); else it.aoTocar(); }}>
                {it.icone && <span className="menu-mais__icone" aria-hidden="true">{it.icone}</span>}
                {it.rotulo}
              </Menu.Item>
            ))}
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}
