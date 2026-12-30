'use client';
// Ferramentas da equipe (especificação 3.8): para cada função, a escolhida agora e por quê (GET /v1/ferramentas), o gasto do
// mês e os pedidos para as plataformas do dono (GET /v1/geracao/fila). Nota medida em tinta cheia com tique; estimada em
// cinza, sem tique. O motor ainda não lê os saldos das plataformas nem aceita o "pode gastar" por esta tela: a página
// mostra o que existe e avisa onde decidir hoje (a conversa).
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { comApoio, naLinguaDoDono } from '@/lib/vocabulario';
import './nova.css';

type Funcao = { funcao: string; nome: string; vai?: string | null; vai_nome?: string | null; tipo_nome?: string | null; nota?: number | null;
  medida?: boolean | null; porque?: string | null; avisos?: string[]; fila?: boolean };
type Painel = { mes?: string; erro?: string; funcoes?: Funcao[]; gasto_mes?: { total_usd?: number; estimado_usd?: number; usos?: number;
  por_ferramenta?: { id: string; nome: string; usos: number; custo_usd: number }[] } };
type Pedido = { id: string; estado: string; funcao?: string | null; ferramenta_nome?: string | null; plataforma?: string | null; projeto_nome?: string | null;
  prompt?: string | null; custo_estimado_usd?: number | null; custo_usd?: number | null; preco_a_conferir?: boolean | null; dentro_do_teto?: boolean | null };
type Fila = { pedidos?: Pedido[]; contagem?: { aberto?: number }; custo?: { estimado_abertos_usd?: number }; erro?: string };

const usd = (n: number | null | undefined) => `US$ ${(Number(n) || 0).toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
/** "Whisper (faster-whisper small + turbo no ouvido fino)" vira "Whisper": o detalhe técnico fica de fora */
const curto = (s: string | null | undefined) => naLinguaDoDono((s ?? '').replace(/\s*\([^)]*\)/g, '').trim());
/** "Whisper, programa aberto de transcrição · funciona no nosso servidor" (o tipo não se repete quando o apoio já diz) */
function nomeComTipo(f: Funcao) {
  const nome = comApoio(curto(f.vai_nome ?? f.vai));
  if (!nome) return 'Nenhuma disponível agora';
  const tipo = f.tipo_nome ? naLinguaDoDono(f.tipo_nome) : '';
  return <>{nome}{tipo && !nome.toLowerCase().includes(tipo.toLowerCase()) ? <span className="nv-pg__meta"> · {tipo}</span> : null}</>;
}
const maiuscula = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
const NOTA = (n: number) => n.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });

export default function Ferramentas() {
  const [painel, setPainel] = useState<Painel | null>(null);
  const [fila, setFila] = useState<Fila | null>(null);
  const [erro, setErro] = useState('');
  useEffect(() => {
    let vivo = true;
    const ler = async (u: string) => {
      const r = await fetch(u, { cache: 'no-store' }).catch(() => null);
      if (r?.status === 401) { window.location.href = '/entrar?volta=/ferramentas'; return null; }
      return r?.ok ? r.json().catch(() => null) : null;
    };
    void Promise.all([ler('/api/motor/v1/ferramentas'), ler('/api/motor/v1/geracao/fila?estado=aberto')]).then(([p, f]) => {
      if (!vivo) return;
      if (!p) setErro('Não deu para ler as ferramentas agora. Tente de novo em instantes.');
      setPainel(p ?? {}); setFila(f ?? {});
    });
    return () => { vivo = false; };
  }, []);
  const abertos = (fila?.pedidos ?? []).filter((x) => x.estado === 'aberto');
  const gasto = painel?.gasto_mes;

  return (
    <main className="pagina nv-pg" data-teste="ferramentas">
      <h1 className="nv-pg__titulo">Ferramentas da equipe</h1>
      <p className="nv-pg__lead">Para cada função, a melhor que funciona agora.</p>
      <p className="nv-pg__apoio">Qualidade primeiro, preço depois. Nota com tique foi medida por nós. Nota em cinza, com «estimada», ainda não foi medida aqui.</p>
      {erro && <p className="nv-pg__erro" role="alert">{erro}</p>}
      {!painel && !erro && <p className="nv-pg__apoio" role="status">Lendo…</p>}

      {abertos.length > 0 && (
        <div className="nv-pg__caixa" data-teste="fila-espera">
          <p className="nv-pg__corpo"><b>{abertos.length === 1 ? '1 pedido espera' : `${abertos.length} pedidos esperam`}</b> nas suas plataformas{fila?.custo?.estimado_abertos_usd ? ` · uns ${usd(fila.custo.estimado_abertos_usd)} no total` : ''}.</p>
          <a className="nv-botao nv-botao--vez nv-pg__botao" href="#pedidos">Ver os pedidos</a>
        </div>
      )}

      {gasto && (
        <section className="nv-pg__secao" aria-labelledby="t-gasto">
          <h2 className="nv-pg__subtitulo" id="t-gasto">Gasto com as plataformas neste mês</h2>
          <p className="nv-pg__corpo">{usd(gasto.total_usd)}{gasto.estimado_usd ? ` · ${usd(gasto.estimado_usd)} ainda estimado` : ''}{typeof gasto.usos === 'number' ? ` · ${gasto.usos} usos` : ''}</p>
          <ul className="nv-pg__lista">
            {(gasto.por_ferramenta ?? []).filter((x) => x.custo_usd > 0).map((x) => (
              <li key={x.id} className="nv-pg__linha"><p className="nv-pg__nome">{curto(x.nome)}</p><p className="nv-pg__meta">{usd(x.custo_usd)} · {x.usos} {x.usos === 1 ? 'uso' : 'usos'}</p></li>
            ))}
          </ul>
          <p className="nv-pg__apoio">Só as ferramentas desta lista. A conta inteira, com o cérebro, está em <Link className="nv-link" href="/gastos">Gastos do mês</Link>.</p>
        </section>
      )}

      {painel?.funcoes && painel.funcoes.length > 0 && (
        <section className="nv-pg__secao" aria-labelledby="t-funcoes">
          <h2 className="nv-pg__subtitulo" id="t-funcoes">A escolhida de cada função</h2>
          <ul className="nv-pg__lista">
            {painel.funcoes.map((f) => (
              <li key={f.funcao} className="nv-pg__linha nv-pg__funcao">
                <div>
                  <p className="nv-pg__nome">{maiuscula(naLinguaDoDono(f.nome))}</p>
                  <p className="nv-pg__corpo">{nomeComTipo(f)}</p>
                  {f.porque && <details className="nv-pg__porque"><summary>Por quê</summary><p className="nv-pg__frase">{naLinguaDoDono(f.porque)}</p></details>}
                </div>
                {typeof f.nota === 'number' && (
                  <p className="nv-pg__nota" data-medida={f.medida ? 'sim' : 'nao'}>
                    {f.medida && <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M4.5 12.8l4.6 4.6L19.8 6.4" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>}
                    {NOTA(f.nota)}<span>{f.medida ? 'medida' : 'estimada'}</span>
                  </p>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="nv-pg__secao" aria-labelledby="pedidos" id="pedidos-secao">
        <h2 className="nv-pg__subtitulo" id="pedidos">Pedidos para as suas plataformas</h2>
        <p className="nv-pg__apoio">Quando a melhor ferramenta é uma conta sua, o pedido entra nesta fila e a equipe gera lá. fal e Higgsfield já têm o seu pode permanente; nas outras, autorize pela conversa.</p>
        {fila && !abertos.length && <p className="nv-pg__corpo">Nenhum pedido esperando agora.</p>}
        <ul className="nv-pg__lista">
          {abertos.map((x) => (
            <li key={x.id} className="nv-pg__linha">
              <p className="nv-pg__nome">{naLinguaDoDono(x.funcao ?? 'Pedido')}{x.projeto_nome ? <span className="nv-pg__meta"> · {x.projeto_nome}</span> : null}</p>
              <p className="nv-pg__meta">{[x.plataforma ? curto(x.plataforma) : curto(x.ferramenta_nome), x.custo_estimado_usd ? `custa uns ${usd(x.custo_estimado_usd)}` : null,
                x.preco_a_conferir ? 'preço a conferir' : null, x.dentro_do_teto === false ? 'acima do teto' : null].filter(Boolean).join(' · ')}</p>
            </li>
          ))}
        </ul>
      </section>
      <p><Link className="nv-link" href="/acervo">Ver filtros e legendas ›</Link></p>
    </main>
  );
}
