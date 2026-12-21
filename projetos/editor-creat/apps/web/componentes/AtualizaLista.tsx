'use client';
// A lista de projetos é desenhada no servidor. Sem isto, "Radar lendo 13 de 23" ficava congelado enquanto a página estivesse aberta
// (21/12). Relê quando o dono volta para a página (celular destravado, aba trocada, botão voltar) e, com ela à vista, de tempos em
// tempos enquanto algum projeto anda ou a equipe não respondeu. router.refresh() troca só o conteúdo: a rolagem fica onde estava.
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useTransition } from 'react';

const DE_VOLTA_MS = 5_000;      // voltar duas vezes seguidas não relê duas vezes

export default function AtualizaLista({ aCada }: { /** segundos entre releituras com a página à vista; 0 = só ao voltar */ aCada: number }) {
  const router = useRouter();
  const [lendo, comecar] = useTransition();
  const ocupado = useRef(false);
  useEffect(() => { ocupado.current = lendo; }, [lendo]);
  const ultima = useRef(0);
  useEffect(() => {
    ultima.current = Date.now();
    const ler = (minimo: number) => {
      if (document.visibilityState !== 'visible' || ocupado.current || Date.now() - ultima.current < minimo) return;
      ultima.current = Date.now();
      comecar(() => router.refresh());
    };
    const voltou = () => ler(DE_VOLTA_MS);
    document.addEventListener('visibilitychange', voltou);
    window.addEventListener('pageshow', voltou);
    window.addEventListener('online', voltou);
    const t = aCada > 0 ? window.setInterval(() => ler(0), aCada * 1000) : undefined;
    return () => {
      document.removeEventListener('visibilitychange', voltou);
      window.removeEventListener('pageshow', voltou);
      window.removeEventListener('online', voltou);
      window.clearInterval(t);
    };
  }, [aCada, router]);
  return null;
}
