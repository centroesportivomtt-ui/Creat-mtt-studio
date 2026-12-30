// As páginas de fora do editor (Entrar, o link do cliente, página que não existe): a letra e as cores do lápis, sem menu.
import type { ReactNode } from 'react';
import Logo from './Logo';
import { CeraFiltro } from './Tracos';
import './lapis.css';
import './dentro.css';

export default function Fora({ children }: { children: ReactNode }) {
  return <div className="lp-dentro lp-fora"><CeraFiltro />{children}</div>;
}
export const LogoFora = () => <span className="lp-fora__logo" role="img" aria-label="creat.MTT"><Logo /></span>;
