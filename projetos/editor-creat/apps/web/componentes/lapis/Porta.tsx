'use client';
// A porta das telas do lápis: cada uma vem num pedaço à parte, baixado só quando a chave está ligada. As páginas do servidor
// importam daqui, e nunca da tela direto: importando direto, quem está sem a chave baixaria tudo junto com a tela de sempre.
import dynamic from 'next/dynamic';

export const Filmes = dynamic(() => import('./Filmes'));
export const Pedir = dynamic(() => import('./Pedir'));
export const ProjetoLapis = dynamic(() => import('./ProjetoLapis'));
export const SemResposta = dynamic(() => import('./ProjetoLapis').then((m) => m.SemResposta));
export const AvisaAoAbrir = dynamic(() => import('./Casca').then((m) => m.AvisaAoAbrir));
