// Tema do editor (especificação do redesenho, 1.5): segue o sistema, com escuro quando não há preferência.
// A escolha do dono ("Aparência: Automático · Escuro · Claro", na tela Sistema) fica em localStorage['tema'] e vira
// data-tema no <html>. O script SCRIPT_TEMA roda no <head>, antes da pintura, para nunca piscar o tema errado.
export type Tema = 'auto' | 'escuro' | 'claro';

export const COR_DO_TEMA = { escuro: '#0E0D0C', claro: '#F2F1ED' } as const;

/** Lido pelo layout raiz antes da pintura. Curto, sem dependência e à prova de armazenamento bloqueado. */
export const SCRIPT_TEMA =
  "try{var t=localStorage.getItem('tema');if(t==='claro'||t==='escuro')document.documentElement.setAttribute('data-tema',t)}catch(e){}";

export function lerTema(): Tema {
  try {
    const t = localStorage.getItem('tema');
    return t === 'claro' || t === 'escuro' ? t : 'auto';
  } catch {
    return 'auto';
  }
}

/** Grava e aplica na hora (sem recarregar). Também acerta a cor da barra do navegador e do app instalado. */
export function aplicarTema(t: Tema) {
  try {
    if (t === 'auto') localStorage.removeItem('tema');
    else localStorage.setItem('tema', t);
  } catch { /* sem armazenamento: vale só nesta aba */ }
  const html = document.documentElement;
  if (t === 'auto') html.removeAttribute('data-tema');
  else html.setAttribute('data-tema', t);
  const escuro = t === 'escuro' || (t === 'auto' && !window.matchMedia('(prefers-color-scheme: light)').matches);
  for (const m of document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) {
    if (t === 'auto') {
      // volta ao par do sistema que o layout declarou
      m.content = /light/.test(m.media) ? COR_DO_TEMA.claro : COR_DO_TEMA.escuro;
    } else {
      m.content = escuro ? COR_DO_TEMA.escuro : COR_DO_TEMA.claro;
    }
  }
}
