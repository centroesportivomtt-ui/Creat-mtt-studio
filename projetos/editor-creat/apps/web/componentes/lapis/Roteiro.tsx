'use client';
// O roteiro da edição: as falas dos vídeos dele, como o editor ouviu. As que ficam de fora são riscadas pelo lápis; quando a montagem
// começa, as riscadas saem e sobra o filme. Só texto que veio do motor (GET /roteiro); sem resposta, o lugar fica vazio.
import { useEffect, useRef, useState } from 'react';
import { lerRoteiro, type LinhaRoteiro, type Roteiro as TRoteiro } from '@/lib/apiLapis';
import { risca, traca } from './Tracos';

const PRIMEIRO_MS = 500, ENTRE_MS = 330, GROSSURA = 5.5;
const OLHAR_MS = 1600;                           // depois do último risco, o tempo de ele ver o que saiu antes de sumir

/** `n`: a posição entre as riscadas (o lápis passa por uma de cada vez). `pronta`: a tela abriu com a escolha já feita. */
function Fala({ l, i, n, pronta, sumiu }: { l: LinhaRoteiro; i: number; n: number; pronta: boolean; sumiu: boolean }) {
  const caixa = useRef<HTMLDivElement>(null), texto = useRef<HTMLSpanElement>(null);
  const [fora, setFora] = useState(false);
  const sai = l.fica === false;
  const jaPronta = useRef(pronta);
  useEffect(() => {
    if (!sai || !caixa.current || !texto.current) return;
    const c = caixa.current, t = texto.current;
    if (jaPronta.current) { setFora(true); traca(c, t, GROSSURA, 'cheio'); return; }
    const espera = window.setTimeout(() => { setFora(true); void risca(c, t, GROSSURA); }, PRIMEIRO_MS + n * ENTRE_MS);
    return () => window.clearTimeout(espera);
  }, [sai, n]);
  return (
    <li className="lp-roteiro__fala" style={{ ['--i' as string]: i }} data-fora={fora || undefined} data-sumiu={(sai && sumiu) || undefined} data-fica={l.fica === null ? undefined : l.fica}>
      <div className="lp-riscavel" ref={caixa}><span ref={texto}>{l.texto}</span>{sai && fora && <span className="so-leitor"> (fica de fora)</span>}</div>
    </li>
  );
}

/** `momento` muda quando a edição passa de um passo para outro: é a hora de reler. `montando`: as riscadas saem do filme. */
export default function Roteiro({ pid, momento, montando }: { pid: string; momento: string; montando: boolean }) {
  const [r, setR] = useState<TRoteiro | null>(null);
  const abriuPronta = useRef<boolean | null>(null);
  useEffect(() => {
    let vivo = true;
    void lerRoteiro(pid).then((x) => {
      if (!vivo || !x.ok) return;
      const l = x.dados.linhas ?? [];
      if (abriuPronta.current === null) abriuPronta.current = l.some((y) => y.fica !== null) && montando;
      setR(x.dados);
    });
    return () => { vivo = false; };
  // `montando` só importa na primeira resposta; quem manda reler é o momento
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pid, momento]);
  // a escolha e a montagem chegam quase juntas: as riscadas só somem depois que o lápis passou por todas
  const fora = r?.linhas?.filter((l) => l.fica === false).length ?? 0;
  const [limpo, setLimpo] = useState(false);
  useEffect(() => {
    if (!montando || !fora) { setLimpo(false); return; }
    const t = window.setTimeout(() => setLimpo(true), abriuPronta.current ? 0 : PRIMEIRO_MS + fora * ENTRE_MS + OLHAR_MS);
    return () => window.clearTimeout(t);
  }, [montando, fora]);
  if (!r?.linhas?.length) return <div className="lp-roteiro" />;
  let n = -1;
  return (
    <ul className="lp-roteiro" tabIndex={0} aria-label="Falas dos seus vídeos" data-teste="roteiro" data-fase={r.fase}>
      {r.linhas.map((l, i) => { if (l.fica === false) n++; return <Fala key={l.id} l={l} i={i} n={Math.max(0, n)} pronta={abriuPronta.current === true} sumiu={limpo} />; })}
    </ul>
  );
}
