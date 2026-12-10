import type { Metadata, Viewport } from 'next';
import './globals.css';
import { Avisos } from '@/componentes/Avisos';
import { COR_DO_TEMA, SCRIPT_TEMA } from '@/lib/tema';

export const metadata: Metadata = {
  title: { default: 'Editor creat.MTT', template: '%s · Editor creat.MTT' },
  description: 'Editor de vídeo da creat.MTT: você envia, a equipe edita e você aprova.',
  manifest: '/manifest.webmanifest',
  icons: { icon: '/icone.svg', apple: '/icone-192.png' },
  appleWebApp: { capable: true, title: 'Editor', statusBarStyle: 'black-translucent' },
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
  themeColor: [
    { media: '(prefers-color-scheme: dark)', color: COR_DO_TEMA.escuro },
    { media: '(prefers-color-scheme: light)', color: COR_DO_TEMA.claro },
  ],
};

// O tema escolhido pelo dono (localStorage['tema']) entra no <html> como data-tema ANTES da pintura: o script do <head>
// muda o atributo antes do React hidratar, por isso o aviso de hidratação do <html> fica desligado (só ele).
export default function Raiz({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: SCRIPT_TEMA }} />
      </head>
      <body>
        {children}
        <Avisos />
      </body>
    </html>
  );
}
