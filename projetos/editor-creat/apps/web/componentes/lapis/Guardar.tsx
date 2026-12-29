'use client';
// Guardar: o filme sai da lista, e nada dele é apagado. O mesmo botão devolve. Os guardados moram em Ajustes.
import { useState } from 'react';
import { guardar } from '@/lib/acoes';
import type { Vivo } from '@/lib/useProjetoVivo';
import { avisa } from './Casca';

/** `leve`: no topo das telas de filme parado; sem ele, o botão cheio da folha «O que foi feito». */
export default function Guardar({ vivo, leve }: { vivo: Vivo; leve?: boolean }) {
  const guardado = Boolean((vivo.p.dados as { guardado?: string } | undefined)?.guardado);
  const [indo, setIndo] = useState(false);
  const ir = async () => {
    if (indo) return;
    setIndo(true);
    const r = await guardar(vivo.p.id, !guardado);
    if (r.ok) { window.location.assign(guardado ? '/projetos' : '/projetos?guardado=1'); return; }
    avisa(r.erro, 5000); setIndo(false);
  };
  return (
    <button type="button" className={leve ? 'lp-leve' : 'lp-botao'} disabled={indo} onClick={() => void ir()} data-teste="guardar-filme">
      {guardado ? 'Voltar para a lista' : leve ? 'Guardar' : 'Guardar este filme'}
    </button>
  );
}
