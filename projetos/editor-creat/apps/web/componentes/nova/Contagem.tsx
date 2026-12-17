'use client';
// O momento-assinatura (especificação 3.2): a contagem de ponta passa por cima do primeiro quadro da versão. 6 PEDIDO,
// 5 GANCHO, 4 RITMO, 3 NOVIDADE, 2 VERDADE; o tique de cada conferência acende quando ela passa (quando entra o número
// seguinte); no 2 o lápis circula o número; aos 1,6 s o filme acende. Dura no máximo 2 s, roda uma vez por versão, qualquer
// toque pula, e com movimento reduzido nem começa (quem chama confere antes). Os sinais vêm do qa.json, nunca inventados.
import { useEffect, useRef, useState } from 'react';
import type { Criterio } from '@/lib/contagem';
import { Circulo, Sinal } from './Lapis';
import { tique, riscoDeLapis } from './sons';

const PASSO = 300;
const FIM = 1600;

export default function Contagem({ criterios, aoTerminar }: { criterios: Criterio[]; aoTerminar: () => void }) {
  const [i, setI] = useState(0);              // 0..4: qual número está na tela
  const [ultimoAceso, setUltimoAceso] = useState(false);   // o 5º tique acende aos 1,4 s
  const terminou = useRef(false);
  const fim = useRef(aoTerminar);
  fim.current = aoTerminar;

  useEffect(() => {
    const ts: number[] = [];
    tique();
    for (let k = 1; k < 5; k++) ts.push(window.setTimeout(() => { setI(k); if (k < 4) tique(); else riscoDeLapis(); }, k * PASSO));
    ts.push(window.setTimeout(() => setUltimoAceso(true), 1400));
    ts.push(window.setTimeout(() => { if (!terminou.current) { terminou.current = true; fim.current(); } }, FIM));
    return () => ts.forEach((x) => window.clearTimeout(x));
  }, []);

  const pular = () => { if (!terminou.current) { terminou.current = true; fim.current(); } };
  const c = criterios[i];
  return (
    <div className="nv-contagem" role="presentation" onPointerDown={pular} data-teste="contagem">
      <div className="nv-contagem__lider" aria-hidden="true">
        <span className="nv-contagem__varre" key={i} />
        <span className="nv-contagem__aro nv-contagem__aro--1" />
        <span className="nv-contagem__aro nv-contagem__aro--2" />
        <span className="nv-contagem__cruz" />
        <span className="nv-contagem__numero">
          {c.numero}
          {i === 4 && <Circulo desenhar className="nv-contagem__circulo" />}
        </span>
      </div>
      <p className="nv-contagem__palavra" aria-live="off">{c.palavra}</p>
      <ol className="nv-contagem__tiques" aria-label="Conferências">
        {criterios.map((x, k) => {
          const aceso = k < i || (k === 4 && ultimoAceso);
          return (
            <li key={x.id} data-aceso={aceso ? 'sim' : undefined}>
              {aceso ? <Sinal estado={x.estado} tamanho={20} /> : <span className="nv-contagem__apagado" aria-hidden="true" />}
            </li>
          );
        })}
      </ol>
      <button type="button" className="nv-contagem__pular" onClick={pular} data-teste="contagem-pular">Toque para pular</button>
    </div>
  );
}
