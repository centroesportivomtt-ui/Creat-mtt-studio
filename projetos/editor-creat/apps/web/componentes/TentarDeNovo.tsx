'use client';
// 23/12: a página do projeto que não abriu (servidor reiniciando) dizia "o site tenta de novo sozinho" e nada tentava.
import { useEffect, useTransition } from 'react';
import { useRouter } from 'next/navigation';

const DE_NOVO_MS = 6000;

export default function TentarDeNovo() {
  const router = useRouter();
  const [indo, comecar] = useTransition();
  const tentar = () => { if (navigator.onLine) comecar(() => router.refresh()); };   // sem rede o refresh vira a tela de erro do navegador
  useEffect(() => {
    const t = setInterval(tentar, DE_NOVO_MS);
    window.addEventListener('online', tentar);
    return () => { clearInterval(t); window.removeEventListener('online', tentar); };
  });
  return <button type="button" className="botao botao--secundario" onClick={tentar} disabled={indo}>{indo ? 'Abrindo' : 'Tentar de novo'}</button>;
}
