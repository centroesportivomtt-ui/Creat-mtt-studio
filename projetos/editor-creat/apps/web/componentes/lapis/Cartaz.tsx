'use client';
// O cartaz da casa: a frase grande, com o lápis passando embaixo do que o editor faz. Mora em Filmes (lista vazia) e em Entrar.
import { CERA } from './Tracos';
import './cartaz.css';

export default function Cartaz() {
  return (
    <h1 className="lp-manda">Manda o vídeo que <span>eu edito<svg viewBox="0 0 300 26" preserveAspectRatio="none" aria-hidden="true" style={{ filter: `url(#${CERA})` }}><path pathLength="100" d="M4 15C70 5 180 4 296 10 220 12 120 15 58 22" /></svg></span></h1>
  );
}
