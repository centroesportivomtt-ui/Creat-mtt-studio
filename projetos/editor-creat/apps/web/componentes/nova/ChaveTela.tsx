'use client';
// A chave da tela (preferência deste aparelho): `?tela=lapis`, `?tela=nova` ou `?tela=atual` grava o cookie da tela com o próprio
// valor. Sem nada no endereço, vale o cookie; sem cookie, o LÁPIS (padrão desde 29/12, pedido do dono).
import { useEffect } from 'react';
import { COOKIE_TELA, type ChaveDaTela } from '@/lib/telaNova';

export default function ChaveTela({ valor }: { valor: ChaveDaTela }) {
  useEffect(() => {
    try {
      const seg = location.protocol === 'https:' ? '; secure' : '';
      document.cookie = `${COOKIE_TELA}=${valor}; path=/; max-age=${365 * 24 * 3600}; samesite=lax${seg}`;
    } catch { /* sem cookie: a chave vale só por este endereço */ }
  }, [valor]);
  return null;
}
