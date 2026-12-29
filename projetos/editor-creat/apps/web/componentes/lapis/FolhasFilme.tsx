'use client';
// As folhas das telas Filme e Mudar: o que foi feito, mandar para o cliente, pedir falando e corrigir a legenda.
// Só linha com dado do editor aparece; o que ele não sabe não vira frase.
import { useEffect, useState, type ReactNode } from 'react';
import * as A from '@/lib/acoes';
import ApagarProjeto from '@/componentes/ApagarProjeto';
import { lerDoEditor, lerRoteiro, type Roteiro } from '@/lib/apiLapis';
import { dataCurta, type LinkCliente } from '@/lib/cliente';
import { contagemDoQa, lerQa } from '@/lib/contagem';
import { MAX_LETRAS, type Frase, type Mudar } from '@/lib/mudar';
import { PEDIDO_LIVRE, pedidoVisivel } from '@/lib/pedidoLapis';
import { mmss, plural, semJargao } from '@/lib/textoLapis';
import type { Vivo } from '@/lib/useProjetoVivo';
import { semVersao } from '@/lib/versao';
import { avisa } from './Casca';
import { Mic, useFalar } from './Falar';
import Folha from './Folha';
import Icone from './Icone';

// ---------- guardar: sai da lista, e nada é apagado ----------
function Guardar({ pid, guardado }: { pid: string; guardado: boolean }) {
  const [indo, setIndo] = useState(false);
  const [erro, setErro] = useState('');
  const ir = async () => {
    if (indo) return;
    setIndo(true); setErro('');
    const r = await A.guardar(pid, !guardado);
    if (r.ok) { window.location.assign(guardado ? '/projetos' : '/projetos?guardado=1'); return; }
    setErro(r.erro); setIndo(false);
  };
  return (
    <div className="lp-guardar">
      <button type="button" className="lp-botao" disabled={indo} onClick={() => void ir()} data-teste="guardar-filme">{guardado ? 'Voltar para a lista' : 'Guardar este filme'}</button>
      {!guardado && <p>Ele sai da lista, e nada é apagado.</p>}
      {erro && <p className="lp-erro" role="alert">{erro}</p>}
    </div>
  );
}

// ---------- o que foi feito ----------
type VersaoInteira = { id: string; origem?: { mudancas?: unknown } | null };
type Feito = { pedido: string | null; roteiro: Roteiro | null; mudancas: string[] };

function DentroDoFeito({ vivo, vid, dur, m }: { vivo: Vivo; vid: string; dur: number; m: Mudar | null }) {
  const pid = vivo.p.id;
  const [f, setF] = useState<Feito | null>(null);
  useEffect(() => {
    let vale = true;
    void Promise.all([lerDoEditor<{ texto?: string }>(`/projetos/${pid}/pedido`), lerRoteiro(pid), lerDoEditor<{ versoes: VersaoInteira[] }>(`/projetos/${pid}/versoes`)]).then(([p, r, v]) => {
      if (!vale) return;
      const l = v.ok ? v.dados.versoes?.find((x) => x.id === vid)?.origem?.mudancas : null;
      setF({ pedido: p.ok ? p.dados.texto ?? null : null, roteiro: r.ok ? r.dados : null, mudancas: Array.isArray(l) ? l.filter((x): x is string => typeof x === 'string') : [] });
    });
    return () => { vale = false; };
  }, [pid, vid]);
  if (!f) return <p className="lp-apoio" role="status">Buscando o que foi feito…</p>;

  const inteiro = f.pedido?.trim();              // o projeto guarda só o começo do pedido
  const pedido = inteiro ? (inteiro === PEDIDO_LIVRE ? null : inteiro) : pedidoVisivel(vivo.p.dados.pedido?.texto);
  const r = f.roteiro;
  const gravado = vivo.p.arquivos.map((a) => a.duracao_s);
  const bruto = gravado.length && gravado.every((x) => typeof x === 'number') ? (gravado as number[]).reduce((s, x) => s + x, 0) : 0;
  const nomes = { versoes: vivo.p.versoes, nomes: [vivo.p.nome], ids: true };
  const conferidas = contagemDoQa(lerQa(vivo.et.versao?.qa)).filter((c) => c.estado === 'ok');
  const linhas: ReactNode[] = [
    pedido && <><b>Você pediu</b><br />«{pedido}»</>,
    r && r.fase !== 'mudanca' && r.lidas > 0 && r.escolhidas > 0 && `Escolheu ${plural(r.escolhidas, 'fala', 'falas')} de ${r.lidas}.`,
    bruto > dur && dur > 0 && `De ${mmss(bruto)} de gravação ficou ${mmss(dur)}.`,
    m?.musica.atual?.titulo && <>Pôs a música «{m.musica.atual.titulo}».</>,
    f.mudancas.length > 0 && <><b>O que mudou neste filme</b><br />{f.mudancas.map((x) => semVersao(x, nomes)).join(' · ')}</>,
    ...conferidas.map((c) => (c.id === 'pedido' ? `Conferiu o seu pedido: ${c.medida.charAt(0).toLowerCase()}${c.medida.slice(1)}` : c.medida)),
  ].filter(Boolean) as ReactNode[];
  return (
    <>
      {linhas.length ? <ul className="lp-lista">{linhas.map((x, i) => <li key={i}>{x}</li>)}</ul> : <p>O editor não guardou os detalhes deste filme.</p>}
      <Guardar pid={pid} guardado={Boolean((vivo.p.dados as { guardado?: string } | undefined)?.guardado)} />
      <div className="lp-apagar"><ApagarProjeto pid={pid} nome={vivo.p.nome} enviando={0} filme /></div>
    </>
  );
}
export function FolhaFeito({ aberta, aoFechar, ...p }: { aberta: boolean; aoFechar: () => void; vivo: Vivo; vid: string; dur: number; m: Mudar | null }) {
  return <Folha aberta={aberta} aoFechar={aoFechar} titulo="O que foi feito" teste="folha-feito">{aberta && <DentroDoFeito {...p} />}</Folha>;
}

// ---------- mandar para o cliente ----------
// o link aparece uma vez só (o editor guarda apenas a impressão digital) e gerar outro desliga o anterior: o mesmo link serve para o
// WhatsApp e para copiar enquanto a página estiver aberta, senão copiar mataria o que ele acabou de mandar
const feitos = new Map<string, string>();

function DentroDoCliente({ vivo, vid }: { vivo: Vivo; vid: string }) {
  const chave = `${vivo.p.id}|${vid}`;
  const [links, setLinks] = useState<LinkCliente[]>([]);
  const [url, setUrl] = useState(() => feitos.get(chave) ?? null);
  const [indo, setIndo] = useState<'zap' | 'copiar' | null>(null);
  const [erro, setErro] = useState('');
  const [aVista, setAVista] = useState(false);   // a cópia automática não deu: o link fica escrito para segurar e copiar
  useEffect(() => {
    let vale = true;
    void lerDoEditor<{ links: LinkCliente[] }>(`/projetos/${vivo.p.id}/links-cliente`).then((r) => { if (vale && r.ok) setLinks((r.dados.links ?? []).filter((l) => l.versao === vid)); });
    return () => { vale = false; };
  }, [vivo.p.id, vid]);

  const pegar = async (): Promise<string> => {
    const ja = feitos.get(chave);
    if (ja) return ja;
    const r = await vivo.postar<{ caminho: string }>(`/versoes/${vid}/link-cliente`, { dias: 7 });
    if (!r.ok) throw new Error(r.frase);
    const novo = window.location.origin + r.dados.caminho;
    feitos.set(chave, novo);
    setUrl(novo);
    return novo;
  };
  const faz = async (o: 'zap' | 'copiar') => {
    if (indo) return;
    setIndo(o); setErro('');
    const link = pegar();
    try {
      if (o === 'zap') window.location.href = `https://wa.me/?text=${encodeURIComponent(`Seu vídeo está pronto para aprovação: ${await link}`)}`;
      else {
        // o iPhone só deixa copiar dentro do toque: a promessa do link vai junto com o pedido de cópia
        try { await navigator.clipboard.write([new ClipboardItem({ 'text/plain': link.then((t) => new Blob([t], { type: 'text/plain' })) })]); avisa('Link copiado'); }
        catch { await link; setAVista(true); }
      }
    } catch (e) { setErro(e instanceof Error ? e.message : 'Não deu certo. Tente de novo.'); } finally { setIndo(null); }
  };
  const ativo = links.some((l) => l.ativo);
  return (
    <>
      <div className="lp-opcoes">
        <button type="button" disabled={Boolean(indo)} onClick={() => void faz('zap')}><Icone nome="manda" /><span>{indo === 'zap' ? 'Fazendo o link…' : 'Mandar no WhatsApp'}</span></button>
        <button type="button" disabled={Boolean(indo)} onClick={() => void faz('copiar')}><Icone nome="letra" /><span>{indo === 'copiar' ? 'Fazendo o link…' : 'Copiar o link do filme'}</span></button>
      </div>
      {aVista && url && <p className="lp-link">Segure em cima do link para copiar:<br /><b>{url}</b></p>}
      <p className="lp-apoio">O cliente assiste, aprova ou pede ajuste pelo link. Ele vale 7 dias.{ativo && !url && ' Um link novo desliga o anterior.'}</p>
      {links.filter((l) => l.resposta).map((l) => (
        <p key={l.id} className="lp-resposta">{l.nome ? `${l.nome}, do cliente,` : 'O cliente'} {l.resposta === 'aprovar' ? 'aprovou' : 'pediu ajuste'} em {dataCurta(l.respondido)}{l.resposta === 'ajuste' && l.texto ? `: «${l.texto}»` : '.'}</p>
      ))}
      {erro && <p className="lp-deu-errado" role="alert">{erro}</p>}
    </>
  );
}
export function FolhaCliente({ aberta, aoFechar, cliente, ...p }: { aberta: boolean; aoFechar: () => void; cliente: string | null; vivo: Vivo; vid: string }) {
  return <Folha aberta={aberta} aoFechar={aoFechar} titulo={`Mandar para ${cliente ?? 'o cliente'}`} teste="folha-cliente">{aberta && <DentroDoCliente {...p} />}</Folha>;
}

// ---------- pedir falando (ou escrevendo) ----------
const MAX_PEDIDO = 1000;                         // o limite do editor para este pedido
function DentroDoPedir({ pid, texto, aoTexto, aoOcupado }: { pid: string; texto: string; aoTexto(fn: (t: string) => string): void; aoOcupado(x: boolean): void }) {
  const falar = useFalar(pid, (t) => aoTexto((x) => [x.trim(), t].filter(Boolean).join(' ')));
  const [escreve, setEscreve] = useState(false);
  const ocupado = falar.estado !== 'parado';
  useEffect(() => { aoOcupado(ocupado); return () => aoOcupado(false); }, [ocupado, aoOcupado]);
  const diz = { parado: null, pedindo: 'Abrindo o microfone…', gravando: 'Pode falar… Toque de novo para terminar.', escrevendo: 'Escrevendo o que você falou…' }[falar.estado];
  return (
    <>
      {(texto || escreve) && <textarea aria-label="O seu pedido" value={texto} onChange={(e) => { const v = e.currentTarget.value; aoTexto(() => v); }} />}
      <div className="lp-pedir-fala">
        <Mic falar={falar} rotulo={texto ? 'Falar mais' : 'Falar o pedido'} />
        <p role="status">{diz ?? falar.nota ?? (texto ? 'Confira e mande. Se faltou algo, fale mais.' : '')}</p>
        {!texto && !escreve && !ocupado && <button type="button" className="lp-leve" onClick={() => setEscreve(true)}>Prefiro escrever</button>}
      </div>
    </>
  );
}
/** `pendentes` > 0: o pedido falado passa pela direção e refaria o filme sem as mudanças marcadas; primeiro ele manda refazer. */
export function FolhaPedir({ aberta, aoFechar, vivo, vid, aprovado, pendentes, custo, aoRefazer }:
  { aberta: boolean; aoFechar: () => void; vivo: Vivo; vid: string; aprovado: boolean; pendentes: number; custo: string | null; aoRefazer: () => void }) {
  const [texto, setTexto] = useState('');
  const [ocupado, setOcupado] = useState(false);
  const [indo, setIndo] = useState(false);
  const [erro, setErro] = useState('');
  const mandar = async () => {
    if (indo) return;
    if (texto.trim().length > MAX_PEDIDO) { setErro('O pedido ficou grande demais. Encurte um pouco e mande de novo.'); return; }
    setIndo(true); setErro('');
    const r = await vivo.postar(`/versoes/${vid}/reprovar`, { motivo: texto.trim(), vira_regra: false });
    setIndo(false);
    if (!r.ok) { setErro(r.frase); return; }
    setTexto('');
    aoFechar();
    avisa('Pedido mandado');
  };
  const rodape = pendentes
    ? <button type="button" className="lp-botao lp-botao--vez" onClick={() => { aoFechar(); aoRefazer(); }}>Refazer com {plural(pendentes, 'mudança', 'mudanças')}</button>
    : texto.trim().length >= 3 ? <button type="button" className="lp-botao lp-botao--vez" disabled={ocupado || indo} onClick={() => void mandar()}>{indo ? 'Mandando…' : 'Mandar'}</button> : undefined;
  return (
    <Folha aberta={aberta} aoFechar={aoFechar} titulo={pendentes ? 'Uma coisa de cada vez' : 'Pedir outra coisa'} teste="folha-pedir" rodape={rodape}>
      {pendentes ? <p>Você já marcou {plural(pendentes, 'mudança', 'mudanças')} neste filme. Mande refazer com {pendentes === 1 ? 'ela' : 'elas'} primeiro. No filme novo, peça o resto falando.{custo && ` ${custo}`}</p> : <>
        <p className="lp-apoio">Fale como num áudio. Esse pedido escolhe as falas de novo e demora mais.{aprovado && ' Este filme já foi aprovado: com o pedido novo, ele deixa de valer e o link do cliente fecha.'}</p>
        {aberta && <DentroDoPedir pid={vivo.p.id} texto={texto} aoTexto={setTexto} aoOcupado={setOcupado} />}
        {erro && <p className="lp-deu-errado" role="alert">{erro}</p>}
      </>}
    </Folha>
  );
}

// ---------- corrigir a legenda ----------
export function FolhaCorrigir({ frase, texto, aoFechar, aoSalvar }: { frase: Frase | null; texto: string; aoFechar: () => void; aoSalvar(f: Frase, t: string): void }) {
  const [t, setT] = useState(texto);
  useEffect(() => { if (frase) setT(texto); }, [frase, texto]);
  const limpo = t.replace(/\s+/g, ' ').trim(), sinal = /[<>]/.test(t);
  return (
    <Folha aberta={Boolean(frase)} aoFechar={aoFechar} titulo="Como está escrito" teste="folha-corrigir"
      rodape={<button type="button" className="lp-botao lp-botao--vez" disabled={!limpo || sinal} onClick={() => { if (frase) aoSalvar(frase, limpo); aoFechar(); }}>Salvar</button>}>
      <textarea aria-label="Texto da frase" value={t} maxLength={MAX_LETRAS} onChange={(e) => setT(e.currentTarget.value)} />
      <p className="lp-apoio" role="status" style={{ marginTop: 10 }}>{sinal ? 'A legenda não pode ter os sinais < e >.' : 'Muda só a legenda. A voz continua igual.'}</p>
    </Folha>
  );
}
export const motivoDaFalha = (motivo: unknown): string => semJargao(typeof motivo === 'string' ? motivo : '').replace(/[.]$/, '');
