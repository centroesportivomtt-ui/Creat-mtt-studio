'use client';
// O que o topo mostra dentro do projeto (luz NO AR e o nome no computador).
import { useSyncExternalStore } from 'react';
import type { EstadoUnico } from './estadoUnico';

// ---------- o que o topo mostra dentro do projeto (luz NO AR e nome no computador) ----------
// O topo mora no layout e a página do projeto mora embaixo dele: não dividem contexto do React. A página anuncia o estado
// aqui (`anunciarNoTopo`) e o topo ouve (`useNoTopo`). Enquanto ninguém anuncia, o topo lê o projeto sozinho (plano B).
export type NoTopo = { projeto: string; nome: string; estado: EstadoUnico; marcando?: string | null };
let atualNoTopo: NoTopo | null = null;
const ouvintes = new Set<() => void>();
const avisarOuvintes = () => { for (const f of ouvintes) f(); };

/** A página do projeto chama a cada mudança de estado; `null` ao sair. `marcando` = "0:19" durante o gesto Marque e fale. */
export function anunciarNoTopo(dados: NoTopo | null) {
  atualNoTopo = dados;
  avisarOuvintes();
}
export function useNoTopo(): NoTopo | null {
  return useSyncExternalStore(
    (f) => { ouvintes.add(f); return () => { ouvintes.delete(f); }; },
    () => atualNoTopo,
    () => null,
  );
}
