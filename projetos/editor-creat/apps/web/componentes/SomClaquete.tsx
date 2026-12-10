'use client';
// Som da ilha (tela Sistema): interruptor na própria linha. Fica neste aparelho (o editor é usado em evento e na rua:
// desligado por padrão). Ligado, toca a claquete ao aprovar e os sons do lápis; ao ligar, a claquete bate uma vez.
import { Volume2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { baterClaquete, ligarSom, somLigado } from '@/lib/som';

export default function SomClaquete() {
  const [ligado, setLigado] = useState<boolean | null>(null);
  useEffect(() => { setLigado(somLigado()); }, []);
  return (
    <button type="button" role="switch" aria-checked={Boolean(ligado)} className="linha" disabled={ligado === null} data-teste="som-claquete" id="som"
      onClick={() => { const novo = !ligado; ligarSom(novo); setLigado(novo); if (novo) baterClaquete(true); }}>
      <span className="linha__icone" aria-hidden="true"><Volume2 /></span>
      <span className="linha__texto">
        <span className="linha__titulo">Som da ilha</span>
        <span className="linha__apoio">Claquete e lápis · {ligado ? 'ligado aqui' : 'desligado'}</span>
      </span>
      <span className="pg-trilho" aria-hidden="true" />
    </button>
  );
}
