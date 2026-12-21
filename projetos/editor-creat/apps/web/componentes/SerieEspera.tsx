'use client';
// Filme de uma série que ainda não começou (21/12): o que ele espera e, discreto, "Começar este agora" (POST /serie/soltar). A
// frase vem pronta do motor. Um toque só: o botão trava até o motor responder, e a recusa dele aparece aqui mesmo.
import Link from 'next/link';
import { useRef, useState } from 'react';
import { soltarDaSerie } from '@/lib/acoes';
import type { Serie } from '@/lib/estados';
import { irEntrar } from '@/lib/pendentes';

const PRECISA = ['reprovado_qa', 'erro', 'parado'];

export default function SerieEspera({ pid, serie, classe, aoSoltar }: { pid: string; serie: Serie; /** classe do botão no padrão da tela */ classe: string; aoSoltar: () => void }) {
  const [indo, setIndo] = useState(false);
  const [erro, setErro] = useState('');
  const trava = useRef(false);
  const e = serie.espera;
  async function soltar() {
    if (trava.current) return;
    trava.current = true; setIndo(true); setErro('');
    const r = await soltarDaSerie(pid);
    if (r.ok) { aoSoltar(); return; }          // continua travado: a tela troca sozinha quando a edição começa
    trava.current = false; setIndo(false);
    if (r.status === 401) irEntrar(pid); else setErro(r.erro);
  }
  return (
    <div className="serie-espera" data-teste="serie-espera">
      {e?.projeto && <p><Link className="link" href={`/projetos/${e.projeto}`}>{PRECISA.includes(e.estado ?? '') ? `Abrir o filme ${e.filme}, que precisa de você` : `Ver o filme ${e.filme}`}</Link></p>}
      <button type="button" className={classe} onClick={() => void soltar()} disabled={indo} data-teste="serie-soltar">{indo ? 'Começando…' : 'Começar este agora'}</button>
      <p className="serie-espera__nota">Um de cada vez evita pagar o mesmo erro duas vezes. Se tiver pressa, comece sem esperar.</p>
      {erro && <p className="erro" role="alert">{erro}</p>}
    </div>
  );
}
