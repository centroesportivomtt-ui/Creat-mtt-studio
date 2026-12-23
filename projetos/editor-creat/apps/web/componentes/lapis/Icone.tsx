// Os ícones das telas do lápis (os mesmos traços da maquete). Sempre enfeite: quem dá o nome é o texto ou o aria-label do botão.
import type { ReactNode } from 'react';

export type NomeIcone = 'volta' | 'frente' | 'x' | 'mais' | 'mic' | 'play' | 'pausa' | 'baixar' | 'ajuste' | 'lapis' | 'fala' | 'musica' | 'letra'
  | 'veloz' | 'tesoura' | 'desfaz' | 'manda' | 'sino' | 'certo';

const TRACO: Record<NomeIcone, ReactNode> = {
  volta: <path d="M15 5l-7 7 7 7" />,
  frente: <path d="M9 5l7 7-7 7" />,
  x: <path d="M6 6l12 12M18 6L6 18" />,
  mais: <path d="M12 5v14M5 12h14" />,
  mic: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3" /></>,
  play: <path d="M7 4.5v15a1 1 0 0 0 1.5.86l12-7.5a1 1 0 0 0 0-1.72l-12-7.5A1 1 0 0 0 7 4.5z" />,
  pausa: <><rect x="6" y="4.5" width="4.5" height="15" rx="1.2" /><rect x="13.5" y="4.5" width="4.5" height="15" rx="1.2" /></>,
  baixar: <path d="M12 4v11M7 10.5l5 5 5-5M5 20h14" />,
  ajuste: <><path d="M4 7h9M17 7h3M4 17h3M11 17h9" /><circle cx="15" cy="7" r="2.2" /><circle cx="9" cy="17" r="2.2" /></>,
  lapis: <path d="M4 20l1.2-4.6L16.6 4a2 2 0 0 1 2.8 0l.6.6a2 2 0 0 1 0 2.8L8.6 18.8 4 20zM14.5 6.2l3.3 3.3" />,
  fala: <path d="M4 7h16M4 12h11M4 17h14" />,
  musica: <><path d="M9 18V6l10-2v12" /><circle cx="6.5" cy="18" r="2.5" /><circle cx="16.5" cy="16" r="2.5" /></>,
  letra: <><rect x="3" y="5" width="18" height="14" rx="2.5" /><path d="M7 14.5h5M15 14.5h2" /></>,
  veloz: <path d="M4 6l7 6-7 6zM13 6l7 6-7 6z" />,
  tesoura: <><circle cx="6" cy="6.5" r="2.6" /><circle cx="6" cy="17.5" r="2.6" /><path d="M8.3 8l11.7 9.5M8.3 16L20 6.5" /></>,
  desfaz: <path d="M8.5 6L4 10.5 8.5 15M4.5 10.5H15a5 5 0 0 1 0 10h-3" />,
  manda: <path d="M21 3L10 14M21 3l-7 18-4-7-7-4z" />,
  sino: <path d="M6 10a6 6 0 0 1 12 0c0 5 2 6.5 2 6.5H4S6 15 6 10zM10 20h4" />,
  certo: <path d="M5 12.5l4.5 4.5L19 7" />,
};

export default function Icone({ nome, tamanho }: { nome: NomeIcone; tamanho?: number }) {
  return (
    <svg className="lp-i" viewBox="0 0 24 24" aria-hidden="true" style={tamanho ? { width: tamanho, height: tamanho } : undefined}>
      {TRACO[nome]}
    </svg>
  );
}
