'use client';
// Falar em vez de escrever, por cima do gravador que já existe (componentes/conversa/Microfone.tsx): pedaços de até 60 s, guardados no
// aparelho até virarem texto. O texto chega inteiro quando a transcrição termina; enquanto isso, a tela mostra o nível do microfone.
// Sair da tela (ou fechar a folha) termina a gravação e guarda: a fala que virar texto depois disso espera na aba e é entregue ao
// próximo `useFalar` do mesmo projeto.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useGravador } from '@/componentes/conversa/Microfone';
import { irEntrar } from '@/lib/pendentes';
import { semJargao } from '@/lib/textoLapis';
import Icone from './Icone';
import { vibra } from './Tracos';

export type Falar = { estado: 'parado' | 'pedindo' | 'gravando' | 'escrevendo'; /** 0 a 1 */ nivel: number; seg: number; nota: string | null; alternar(): void };

const ESPERA_PROJETO_MS = 4000;
const chave = (pid: string) => `ec-falar-${pid}`;
const lerSobra = (pid: string): string => { try { return sessionStorage.getItem(chave(pid)) ?? ''; } catch { return ''; } };
const gravarSobra = (pid: string, t: string) => { try { if (t) sessionStorage.setItem(chave(pid), t); else sessionStorage.removeItem(chave(pid)); } catch { /* sem armazenamento */ } };

/** `pid` null: o projeto ainda está sendo criado; o toque espera por ele alguns segundos. `aoTexto` recebe cada fala pronta. */
export function useFalar(pid: string | null, aoTexto: (t: string) => void): Falar {
  const [nota, setNota] = useState<string | null>(null);
  const [querendo, setQuerendo] = useState(false);
  const cb = useRef(aoTexto);
  useEffect(() => { cb.current = aoTexto; });
  const vivo = useRef(false);
  const entregar = useCallback((t: string) => {
    if (vivo.current) { cb.current(t); return; }
    if (pid) gravarSobra(pid, [lerSobra(pid), t].filter(Boolean).join(' '));
  }, [pid]);
  const g = useGravador(pid ?? '', entregar, (n) => setNota(n ? semJargao(n.texto) : null), () => { if (pid) irEntrar(pid); });

  useEffect(() => {
    vivo.current = true;
    const sobra = pid ? lerSobra(pid) : '';
    if (pid && sobra) { gravarSobra(pid, ''); cb.current(sobra); }
    return () => { vivo.current = false; };
  }, [pid]);

  const iniciar = useRef(g.iniciar);
  useEffect(() => { iniciar.current = g.iniciar; });
  useEffect(() => {
    if (!querendo) return;
    if (pid) { setQuerendo(false); void iniciar.current(); return; }
    const t = window.setTimeout(() => { setQuerendo(false); setNota('Escolha os vídeos primeiro. Depois é só falar.'); }, ESPERA_PROJETO_MS);
    return () => window.clearTimeout(t);
  }, [querendo, pid]);

  const alternar = () => {
    vibra(10);
    if (g.estado === 'gravando') { g.parar(); return; }
    if (g.estado === 'pedindo') return;
    if (!pid) { setNota(null); setQuerendo((q) => !q); return; }
    void g.iniciar();
  };
  const estado = g.estado === 'gravando' ? 'gravando' : g.estado === 'pedindo' || querendo ? 'pedindo' : g.ouvindo > 0 ? 'escrevendo' : 'parado';
  return { estado, nivel: g.estado === 'gravando' ? g.niveis[g.niveis.length - 1] ?? 0 : 0, seg: g.seg, nota, alternar };
}

/** O botão redondo do microfone. O anel vermelho cresce com a voz. */
export function Mic({ falar, rotulo = 'Falar o pedido' }: { falar: Falar; rotulo?: string }) {
  const gravando = falar.estado === 'gravando';
  return (
    <button type="button" className="lp-mic" aria-pressed={gravando} aria-busy={falar.estado === 'pedindo' || undefined}
      aria-label={gravando ? 'Terminar de falar' : rotulo} style={{ ['--nivel' as string]: falar.nivel }} onClick={falar.alternar}>
      <Icone nome="mic" />
    </button>
  );
}
