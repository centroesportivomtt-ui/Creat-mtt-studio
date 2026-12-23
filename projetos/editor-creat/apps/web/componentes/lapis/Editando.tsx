'use client';
// EDITANDO: a hora em que fica pronto, o filme pequeno, o que está sendo feito agora e o roteiro riscado. Tudo sai do motor: sem
// previsão, nenhuma hora aparece; sem medida da etapa, a barra dela espera vazia.
import Link from 'next/link';
import { useEffect, useMemo, useRef, useState } from 'react';
import { refazer, refazerOpcoes, type Opcao } from '@/lib/acoes';
import { quadroDoAparelho } from '@/lib/arquivosEscolhidos';
import { trabalhoAtivo } from '@/lib/estadoUnico';
import { nomeDoFilme, pedidoVisivel } from '@/lib/pedidoLapis';
import { irEntrar } from '@/lib/pendentes';
import { lerRascunho, type Rascunho } from '@/lib/rascunhoMudar';
import { horaCurta, midia, plural, semJargao, useNoAparelho } from '@/lib/textoLapis';
import { useAvisos } from '@/lib/useAvisos';
import type { Vivo } from '@/lib/useProjetoVivo';
import { PassosIphone, semAviso } from './Ajustes';
import Casca from './Casca';
import Folha from './Folha';
import Icone from './Icone';
import Roteiro from './Roteiro';
import { vibra } from './Tracos';
import './pedir.css';

const FILME: [string, string][] = [
  ['Assistindo aos seus vídeos', 'Depois: escolher as melhores falas'], ['Escolhendo as melhores falas', 'Depois: música e legenda'],
  ['Colocando cor, música e legenda', 'Depois: conferir tudo'], ['Conferindo antes de te mostrar', 'É a última parte'],
];
const MUDANCA: [string, string][] = [
  ['Conferindo o som das mudanças', 'Depois: montar o filme'], ['Montando com as suas mudanças', 'Depois: conferir tudo'], ['Conferindo antes de te mostrar', 'É a última parte'],
];
const PASSO_DA_MUDANCA: Record<string, number> = { portao: 0, montagem: 1, qa: 2, entrega: 2 };
const QUADRO_MS = 2500;
const SEM_FORA: [number, number][] = [];
const ESCOLHENDO = 1;
const MONTANDO = 2;                              // do 3º passo em diante o filme já tem cor
export type MudancaEmCurso = { id?: string; de?: string; itens?: string[] };

/** Onde a edição está (0 a 3; na mudança, 0 a 2) e quanto do passo andou. Nunca anda para trás dentro do mesmo passo. */
function useAndamento(vivo: Vivo, mudanca: boolean): { passo: number; fracao: number } {
  const { p, et } = vivo;
  const etapa = trabalhoAtivo(p.jobs)?.etapa ?? '';
  // com as falas escolhidas, o motor ainda escuta os cortes antes de montar: é aqui que o lápis risca, e a montagem não começou
  const ouvindo = !mudanca && et.tela !== 'conferindo' && etapa === 'portao';
  const passo = mudanca ? PASSO_DA_MUDANCA[etapa] ?? (p.estado === 'conferindo' ? 2 : 1)
    : et.tela === 'conferindo' ? 3 : ouvindo ? ESCOLHENDO : Math.min(3, Math.max(0, et.unico.etapa - 1));
  const agora = ouvindo ? 1 : !mudanca && et.tela === 'conferindo' && p.estado !== 'conferindo' ? 0 : et.unico.fracao ?? 0;
  const topo = useRef({ passo: -1, fracao: 0 });
  if (topo.current.passo !== passo) topo.current = { passo, fracao: agora };
  else if (agora > topo.current.fracao) topo.current.fracao = agora;
  return { passo, fracao: topo.current.fracao };
}

/** O material dele, quadro a quadro, enquanto o filme não existe. */
function Bruto({ quadros, nome, bruto }: { quadros: string[]; nome: string; bruto: boolean }) {
  const [i, setI] = useState(0);
  useEffect(() => {
    if (quadros.length < 2 || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const t = window.setInterval(() => { if (document.visibilityState === 'visible') setI((x) => x + 1); }, QUADRO_MS);
    return () => window.clearInterval(t);
  }, [quadros.length]);
  if (!quadros.length) return <div className="lp-filme"><span className="lp-filme__nome">{nome}</span></div>;
  const n = quadros.length, k = i % n;
  return (
    <div className="lp-filme" data-bruto={bruto || undefined} data-teste="bruto">
      {i > 0 && n > 1 && <img key={i - 1} src={quadros[(i - 1) % n]} alt="" />}
      <img key={i} className="lp-filme__entra" src={quadros[k]} alt="Seu vídeo" />
      {quadros[(k + 1) % n].startsWith('/') && <link rel="prefetch" as="image" href={quadros[(k + 1) % n]} />}
    </div>
  );
}

/** O filme de antes, mudo e em laço, já sem os pedaços que ele tirou. */
function FilmeDeAntes({ pid, versao, video, fora }: { pid: string; versao: string; video: string; fora: [number, number][] }) {
  const v = useRef<HTMLVideoElement>(null);
  useEffect(() => { void v.current?.play().catch(() => {}); }, []);
  return (
    <div className="lp-filme" data-teste="filme-de-antes">
      <video ref={v} src={midia(video)} poster={midia(`saidas/${pid}/${versao}/capa.jpg`)} muted loop playsInline preload="metadata" aria-label="Seu filme, sendo refeito"
        onTimeUpdate={(e) => { const x = e.currentTarget, j = fora.find(([a, b]) => x.currentTime >= a && x.currentTime < b - 0.05); if (j) x.currentTime = j[1] >= x.duration - 0.1 ? 0 : j[1]; }} />
    </div>
  );
}

export default function Editando({ vivo, usuario }: { vivo: Vivo; usuario?: string }) {
  const { p, et } = vivo;
  const pid = p.id;
  const aqui = useNoAparelho();
  const mudanca = (p.dados?.mudanca_em_curso ?? null) as MudancaEmCurso | null;
  const { passo, fracao } = useAndamento(vivo, Boolean(mudanca));
  const FRASES = mudanca ? MUDANCA : FILME;
  const [agora, depois] = FRASES[passo];
  const montando = passo >= (mudanca ? 1 : MONTANDO);

  // ---------- a hora ----------
  const prev = p.previsao ?? null;
  const falta = prev && aqui ? Math.round((Date.parse(prev.pronto_em) - vivo.agora) / 60_000) : null;
  const comHora = prev && falta !== null && falta >= 1;

  // ---------- o filme pequeno ----------
  const quadros = useMemo(() => p.arquivos.flatMap((a) => (a.quadros?.length ? a.quadros.map(midia) : [quadroDoAparelho(a.nome, a.bytes)])).filter((q): q is string => Boolean(q)).slice(0, 24), [p.arquivos]);
  const base = et.versao;
  // o que saiu deste celular: os pedaços que o filme pequeno já pula e as mudanças com as palavras da tela Mudar
  const [mandado, setMandado] = useState<Rascunho['mandado']>(undefined);
  const de = mudanca?.de, mudancaId = mudanca?.id;
  useEffect(() => {
    const r = de ? lerRascunho(pid, de) : null;
    setMandado(r && mudancaId && r.id === mudancaId ? r.mandado : undefined);
  }, [pid, de, mudancaId]);

  const itens = mandado?.dito ?? mudanca?.itens ?? [];
  const pedido = mudanca ? (itens.length ? `${itens.join('. ')}.` : null) : (() => { const t = pedidoVisivel(p.dados?.pedido?.texto); return t ? `«${t}»` : null; })();

  // ---------- vídeo que não abriu ----------
  const falhou = p.arquivos.filter((a) => a.estado === 'falhou').length;
  const [ler, setLer] = useState<Opcao | null>(null);
  const [lendo, setLendo] = useState(false);
  const [erroLer, setErroLer] = useState('');
  useEffect(() => {
    if (!falhou) { setLer(null); return; }
    let ligado = true;
    void refazerOpcoes(pid).then((r) => { if (ligado && r.ok) setLer(r.dados.opcoes.find((o) => o.de === 'leitura') ?? null); });
    return () => { ligado = false; };
  }, [pid, falhou, p.estado]);
  const lerDeNovo = async () => {
    if (!ler || lendo) return;
    setLendo(true); setErroLer('');
    const r = await refazer(pid, ler);
    setLendo(false);
    if (r.ok) { setLer(null); vivo.recarregar(); } else if (r.status === 401) irEntrar(pid); else setErroLer(semJargao(r.erro));
  };

  // ---------- me avise ----------
  const avisos = useAvisos(usuario);
  const [passos, setPassos] = useState(false);
  const semComo = semAviso(avisos.estado);
  const ligado = avisos.estado === 'ligado' || avisos.estado === 'desligando';
  const avisar = () => { if (avisos.estado === 'instalar') setPassos(true); else { vibra(10); void avisos.ligar(); } };

  return (
    <Casca tela="editando">
      <div className="lp-mesa">
        <div className="lp-topo"><Link className="lp-leve" href="/projetos"><Icone nome="volta" />Filmes</Link></div>
        <div className="lp-bancada">
          <div className="lp-vaga">
            {base?.video ? <FilmeDeAntes key={base.id} pid={pid} versao={base.id} video={base.video} fora={mandado?.fora ?? SEM_FORA} />
              : <Bruto quadros={quadros} nome={nomeDoFilme(p)} bruto={!montando} />}
          </div>
          <div className="lp-ao-lado">
            {comHora ? (
              <>
                <p className="lp-rotulo">Fica pronto lá pelas</p>
                <p className="lp-tempo" data-teste="hora">{horaCurta(prev.pronto_em)}</p>
                <p className="lp-nota" data-teste="falta">{falta === 1 ? 'falta 1 minuto' : `faltam uns ${falta} minutos`}</p>
              </>
            ) : <p className="lp-tempo lp-tempo--frase" data-teste="sem-hora">{mudanca || base ? 'Refazendo o seu filme' : 'Fazendo o seu filme'}</p>}
            {pedido && <p className="lp-nota lp-ouvi" data-teste="ouvi">{pedido}</p>}
          </div>
        </div>
      </div>
      <div className="lp-papel">
        <div className="lp-agora">
          <div className="lp-passos" role="img" aria-label={`Parte ${passo + 1} de ${FRASES.length}`} data-teste="passos">
            {FRASES.map(([f], i) => <i key={f} style={{ ['--f' as string]: i < passo ? 1 : i === passo ? fracao : 0 }} />)}
          </div>
          <div aria-live="polite"><h1>{agora}</h1><p>{depois}</p></div>
          {falhou > 0 && !mudanca && (
            <p data-teste="video-falhou">{plural(falhou, 'vídeo não abriu e ficou', 'vídeos não abriram e ficaram')} de fora.{ler && <> <button type="button" className="lp-leve" onClick={() => void lerDeNovo()} disabled={lendo}>{lendo ? 'Tentando' : 'Tentar de novo'}</button></>}</p>
          )}
          {erroLer && <p role="alert">{erroLer}</p>}
        </div>
        <Roteiro pid={pid} momento={`${p.estado}|${trabalhoAtivo(p.jobs)?.etapa ?? ''}|${mudanca?.id ?? ''}`} montando={montando} />
        <div className="lp-pe">
          <p>{vivo.semSinal ? 'Sem internet neste celular. A edição continua sozinha no servidor.' : 'Pode sair do aplicativo. A edição continua sozinha.'}</p>
          {semComo ? <p data-teste="sem-aviso">{semComo}</p> : avisos.estado === 'conferindo' ? <button type="button" className="lp-botao" style={{ visibility: 'hidden' }} disabled>Conferindo</button>
            : ligado ? <button type="button" className="lp-botao" disabled data-teste="avisado" style={{ opacity: 1 }}><Icone nome="certo" />Combinado. Este celular avisa.</button>
              : <button type="button" className="lp-botao lp-botao--vez" disabled={avisos.estado === 'ligando'} onClick={avisar} data-teste="avisar"><Icone nome="sino" />{avisos.estado === 'ligando' ? 'Ligando o aviso' : 'Me avise quando ficar pronto'}</button>}
          {avisos.recado?.tom === 'erro' && <p role="alert" style={{ margin: '8px 0 0' }}>{avisos.recado.texto}</p>}
        </div>
      </div>
      <Folha aberta={passos} aoFechar={() => setPassos(false)} titulo="Para receber o aviso" teste="folha-iphone">
        <p>No iPhone, os avisos chegam pelo aplicativo na Tela de Início.</p>
        <PassosIphone />
      </Folha>
    </Casca>
  );
}
