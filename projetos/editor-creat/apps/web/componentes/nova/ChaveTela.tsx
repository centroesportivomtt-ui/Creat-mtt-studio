'use client';
// A chave da tela nova (preferência deste aparelho): `?tela=nova` liga e grava o cookie ec_tela; `?tela=atual` volta para a
// tela antiga e grava ec_tela=atual. Sem nada no endereço, vale o cookie; sem cookie, a tela NOVA (padrão desde 18/12, pedido do dono).
import { useEffect } from 'react';
import { COOKIE_TELA } from '@/lib/telaNova';

export default function ChaveTela({ valor }: { valor: 'nova' | 'atual' }) {
  useEffect(() => {
    try {
      const seg = location.protocol === 'https:' ? '; secure' : '';
      document.cookie = valor === 'nova'
        ? `${COOKIE_TELA}=nova; path=/; max-age=${365 * 24 * 3600}; samesite=lax${seg}`
        : `${COOKIE_TELA}=atual; path=/; max-age=${365 * 24 * 3600}; samesite=lax${seg}`;   // 18/12: a nova é o padrão
    } catch { /* sem cookie: a chave vale só por este endereço */ }
  }, [valor]);
  return null;
}
