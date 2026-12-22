'use client';
// Tela Sistema (redesenho, seção 5.5): o resumo em uma linha ("Tudo certo" ou a cartela do que parou) e uma lista de ajustes,
// cada um com o valor atual à direita, que abre a sua gaveta. O endereço com #backup, #cerebro, #banco, #avisos, #conversa ou
// #aparencia já abre a gaveta certa (o ponto de saúde do topo e os avisos usam isso).
import { BellRing, Brain, ChevronRight, CircleAlert, HardDriveDownload, Images, LogOut, MessageCircle, Palette } from 'lucide-react';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import Gaveta from '@/componentes/Gaveta';
import AvisosNoCelular from '@/componentes/AvisosNoCelular';
import Backup, { ROTULO_BACKUP } from '@/componentes/Backup';
import BancoRecursos, { lerBanco, resumoBanco } from '@/componentes/BancoRecursos';
import EscolhaCerebro, { lerCerebro, nomeCurtoCerebro } from '@/componentes/EscolhaCerebro';
import SomClaquete from '@/componentes/SomClaquete';
import ChaveConversa from '@/componentes/conversa/ChaveConversa';
import * as conversa from '@/lib/conversa';
import { limparAparelho } from '@/lib/pendentes';
import { aplicarTema, lerTema, type Tema } from '@/lib/tema';

type Painel = 'aparencia' | 'cerebro' | 'banco' | 'conversa' | 'avisos' | 'backup';
const PAINEIS: Painel[] = ['aparencia', 'cerebro', 'banco', 'conversa', 'avisos', 'backup'];
type EstadoBackup = { estado: string; destino: string; ultimo_ok?: string; horas_desde_o_ultimo?: number };
const TEMAS: { valor: Tema; rotulo: string }[] = [{ valor: 'auto', rotulo: 'Automático' }, { valor: 'escuro', rotulo: 'Escuro' }, { valor: 'claro', rotulo: 'Claro' }];

/** "hoje 17:16", "ontem 17:16" ou "28/11" */
function quandoCurto(iso?: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const hora = d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  const dia = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const dif = Math.round((dia(new Date()) - dia(d)) / 86_400_000);
  if (dif === 0) return `hoje ${hora}`;
  if (dif === 1) return `ontem ${hora}`;
  return d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
}

function Linha({ icone, titulo, valor, teste, ...resto }: { icone: ReactNode; titulo: string; valor?: string; teste?: string } & React.ButtonHTMLAttributes<HTMLButtonElement> & { ref?: React.Ref<HTMLButtonElement> }) {
  return (
    <button type="button" className="linha" data-teste={teste} {...resto}>
      <span className="linha__icone" aria-hidden="true">{icone}</span>
      <span className="linha__texto">
        <span className="linha__titulo">{titulo}</span>
        {valor && <span className="linha__apoio">{valor}</span>}
      </span>
      <span />
      <ChevronRight className="linha__seta" aria-hidden="true" />
    </button>
  );
}

export default function AjustesSistema({ usuario }: { usuario?: string }) {
  const [aberta, setAberta] = useState<Painel | null>(null);
  const [tema, setTema] = useState<Tema>('auto');
  const [cerebro, setCerebro] = useState('');
  const [chave, setChave] = useState<string>('');
  const [banco, setBanco] = useState('');
  const [backup, setBackup] = useState<EstadoBackup | null>(null);
  const [falhou, setFalhou] = useState(false);

  const lerBackup = useCallback(async () => {
    try {
      const r = await fetch('/api/motor/v1/backup', { cache: 'no-store' });
      if (r.status === 401) { window.location.assign('/entrar?volta=%2Fsistema'); return; }
      if (r.ok) { setBackup(await r.json()); setFalhou(false); } else setFalhou(true);
    } catch { setFalhou(true); }
  }, []);
  const lerChave = useCallback(async () => {
    const r = await conversa.chave();
    if (r.ok) setChave(r.dados.ligada ? 'Ligada' : 'Desligada');
  }, []);

  useEffect(() => {
    setTema(lerTema());
    void lerBackup();
    void lerChave();
    void lerBanco().then((r) => setBanco(resumoBanco(r.estado, r.efeitos)));
    void lerCerebro().then((r) => { if (r.ok) setCerebro(nomeCurtoCerebro(r.dados)); });
    const pelaHash = () => { const h = window.location.hash.slice(1) as Painel; if (PAINEIS.includes(h)) setAberta(h); };
    pelaHash();
    const f = () => void lerChave();
    window.addEventListener(conversa.EVENTO_CONVERSA, f);
    window.addEventListener('hashchange', pelaHash);
    return () => { window.removeEventListener(conversa.EVENTO_CONVERSA, f); window.removeEventListener('hashchange', pelaHash); };
  }, [lerBackup, lerChave]);

  const mudar = (p: Painel) => (a: boolean) => {
    setAberta(a ? p : null);
    if (!a) {
      if (window.location.hash) history.replaceState(null, '', window.location.pathname);
      if (p === 'backup') void lerBackup();
    }
  };

  // ---------- o resumo: tudo certo, ou o que parou
  const horas = backup?.horas_desde_o_ultimo;
  const parado = backup && (backup.estado === 'falha' || backup.estado === 'nunca rodou' || backup.estado === 'sem destino' || (typeof horas === 'number' && horas > 48));
  const fraseParado = !backup ? '' : backup.estado === 'falha' ? 'O último backup falhou.'
    : backup.estado === 'nunca rodou' || backup.estado === 'sem destino' ? 'O backup ainda não rodou.'
    : `Backup parado há ${Math.floor((horas ?? 0) / 24)} dias.`;
  const apoio = [backup?.ultimo_ok ? `Último backup ${quandoCurto(backup.ultimo_ok)}` : '', cerebro ? `cérebro: ${cerebro}` : ''].filter(Boolean).join(' · ');
  const temaRotulo = TEMAS.find((t) => t.valor === tema)?.rotulo ?? 'Automático';
  const valorBackup = backup ? (backup.ultimo_ok ? quandoCurto(backup.ultimo_ok) : ROTULO_BACKUP[backup.estado] ?? backup.estado) : '';

  return (
    <>
      {!backup && !falhou ? (
        <div className="resumo" aria-busy="true"><p className="resumo__frase">Conferindo…</p></div>
      ) : parado || falhou ? (
        <div className="cartela" role="status" data-teste="sistema-resumo">
          <CircleAlert aria-hidden="true" />
          <p className="cartela__frase">{falhou ? 'O servidor não respondeu agora.' : fraseParado}</p>
          <p className="cartela__apoio">{falhou ? 'A tela tenta de novo quando você voltar.' : apoio || 'Toque em Backup para conferir.'}</p>
        </div>
      ) : (
        <div className="resumo" data-teste="sistema-resumo">
          <p className="resumo__frase">Tudo certo</p>
          {apoio && <p className="resumo__apoio">{apoio}</p>}
        </div>
      )}

      <ul className="lista pg-lista-ajustes">
        <li>
          <Gaveta titulo="Aparência" aberta={aberta === 'aparencia'} aoMudar={mudar('aparencia')} teste="gaveta-aparencia"
            gatilho={<Linha icone={<Palette />} titulo="Aparência" valor={temaRotulo} teste="sistema-aparencia" />}>
            <div className="pg-gaveta">
              <div className="segmentos" role="group" aria-label="Aparência">
                {TEMAS.map((t) => (
                  <button key={t.valor} type="button" className="pg-alvo" aria-pressed={tema === t.valor}
                    onClick={() => { aplicarTema(t.valor); setTema(t.valor); }} data-teste={`tema-${t.valor}`}>
                    <span className="chip">{t.rotulo}</span>
                  </button>
                ))}
              </div>
              <p className="pg-nota">Automático segue o celular. A escolha fica neste aparelho.</p>
            </div>
          </Gaveta>
        </li>
        <li>
          <Gaveta titulo="Cérebro da equipe" aberta={aberta === 'cerebro'} aoMudar={mudar('cerebro')} teste="gaveta-cerebro"
            gatilho={<Linha icone={<Brain />} titulo="Cérebro da equipe" valor={cerebro} teste="sistema-cerebro-linha" />}>
            <EscolhaCerebro aoMudar={(e) => setCerebro(nomeCurtoCerebro(e))} />
          </Gaveta>
        </li>
        <li>
          <Gaveta titulo="Banco de recursos" aberta={aberta === 'banco'} aoMudar={mudar('banco')} teste="gaveta-banco"
            gatilho={<Linha icone={<Images />} titulo="Banco de recursos" valor={banco} teste="sistema-banco" />}>
            <BancoRecursos aoMudar={setBanco} />
          </Gaveta>
        </li>
        <li>
          <Gaveta titulo="Conversa com a equipe" aberta={aberta === 'conversa'} aoMudar={mudar('conversa')} teste="gaveta-conversa"
            gatilho={<Linha icone={<MessageCircle />} titulo="Conversa com a equipe" valor={chave} teste="sistema-conversa" />}>
            <div className="pg-gaveta" id="conversa">
              <ChaveConversa variante="cartao" />
            </div>
          </Gaveta>
        </li>
        <li><SomClaquete /></li>
        <li>
          <Gaveta titulo="Avisos no celular" aberta={aberta === 'avisos'} aoMudar={mudar('avisos')} teste="gaveta-avisos"
            gatilho={<Linha icone={<BellRing />} titulo="Avisos no celular" teste="sistema-avisos" />}>
            <AvisosNoCelular variante="sistema" usuario={usuario} />
          </Gaveta>
        </li>
        <li>
          <Gaveta titulo="Backup" aberta={aberta === 'backup'} aoMudar={mudar('backup')} teste="gaveta-backup"
            gatilho={<Linha icone={<HardDriveDownload />} titulo="Backup" valor={valorBackup} teste="sistema-backup" />}>
            <Backup />
          </Gaveta>
        </li>
        <li>
          <form action="/api/sair" method="post" onSubmit={(e) => {
            // antes de sair, o aparelho esquece o que a conversa guardou; depois o formulário segue normal
            const f = e.currentTarget;
            if (f.dataset.limpo === '1') return;
            e.preventDefault();
            void limparAparelho().finally(() => { f.dataset.limpo = '1'; f.requestSubmit(); });
          }}>
            <button className="linha linha--sair" type="submit" data-teste="sistema-sair">
              <span className="linha__icone" aria-hidden="true"><LogOut /></span>
              <span className="linha__texto"><span className="linha__titulo">Sair</span></span>
            </button>
          </form>
        </li>
      </ul>
    </>
  );
}
