'use client';
// Os vídeos do pedido: o botão que abre o seletor do celular, a fileira com o véu que desce enquanto sobe e a folha com a lista
// (continuar, tirar, juntar mais, colar um link). O site não lê a galeria: quem escolhe é sempre o seletor do próprio aparelho.
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { guardarQuadro } from '@/lib/arquivosEscolhidos';
import { ehPastaDrive, extrairLinks, importarLink, rotuloLink } from '@/lib/importar';
import { midia, mmss, plural, semJargao } from '@/lib/textoLapis';
import { MAX_AUTO, type ItemEnvio, type Pendente } from '@/lib/useEnvio';
import type { ArquivoLapis } from '@/lib/useProjetoVivo';
import Folha from '../Folha';
import Icone from '../Icone';

const ACEITA = 'video/*,audio/*,.mov,.mp4,.m4v,.mts,.m4a,.wav';

/** Botão que abre o seletor no mesmo toque. `aoDesistir`: fechou sem escolher (navegador antigo não avisa; aí nada acontece). */
export function Escolher({ children, className, aoEscolher, aoDesistir, teste }:
  { children: ReactNode; className: string; aoEscolher: (l: File[]) => void; aoDesistir?: () => void; teste?: string }) {
  const entrada = useRef<HTMLInputElement>(null);
  const desistir = useRef(aoDesistir);
  useEffect(() => { desistir.current = aoDesistir; });
  useEffect(() => {
    const el = entrada.current;
    const f = () => desistir.current?.();
    el?.addEventListener('cancel', f);
    return () => el?.removeEventListener('cancel', f);
  }, []);
  return (
    <label className={`lp-escolher ${className}`} data-teste={teste}>
      {children}
      <input ref={entrada} type="file" multiple accept={ACEITA} onChange={(e) => {
        const l = Array.from(e.currentTarget.files ?? []);
        e.currentTarget.value = '';
        aoEscolher(l);
      }} />
    </label>
  );
}

/** Um vídeo do pedido, venha de onde vier: escolhido agora, já no editor, ou parado no meio quando a página fechou. */
export type Video = { id: string; nome: string; item?: ItemEnvio; arquivo?: ArquivoLapis; pendente?: Pendente };
export function juntarVideos(itens: ItemEnvio[], arquivos: ArquivoLapis[], pendentes: Pendente[]): Video[] {
  const livres = [...arquivos];
  const meus = [...itens].reverse().map((item): Video => {
    // o motor registra com o mesmo tamanho: dali em diante o vídeo é um só na lista
    const i = item.estado === 'concluido' ? livres.findIndex((a) => a.bytes === item.tamanho && a.bytes > 0) : -1;
    return { id: item.chave, nome: item.nome, item, arquivo: i < 0 ? undefined : livres.splice(i, 1)[0] };
  });
  return [...livres.map((a): Video => ({ id: a.id, nome: a.nome, arquivo: a })), ...pendentes.map((x): Video => ({ id: x.id, nome: x.nome, pendente: x })), ...meus];
}
export const parouDeVez = (i: ItemEnvio) => i.estado === 'pausado' || (i.estado === 'erro' && (!i.retentavel || i.tentativasAuto >= MAX_AUTO));
const doLink = (a: ArquivoLapis) => !a.chave && !a.bytes;
const nomeDe = (v: Video) => (v.arquivo && doLink(v.arquivo) ? 'Vídeo do link' : v.nome.split('/').pop() || v.nome);

function Miniatura({ v }: { v: Video }) {
  const arquivo = v.item?.original;
  const [url, setUrl] = useState<string | null>(null);
  const [abriu, setAbriu] = useState(false);
  const [tempo, setTempo] = useState<number | null>(null);
  useEffect(() => {
    if (!arquivo || arquivo.type.startsWith('audio/')) return;
    const u = URL.createObjectURL(arquivo);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [arquivo]);
  const quadro = v.arquivo?.quadros?.[0];
  const dura = tempo ?? v.arquivo?.duracao_s ?? null;
  const p = v.item ? (v.item.estado === 'concluido' ? 1 : v.item.tamanho ? v.item.enviados / v.item.tamanho : 0) : v.pendente ? v.pendente.fracao ?? 0 : v.arquivo && doLink(v.arquivo) ? 0 : 1;
  return (
    <span className="lp-video" data-abriu={abriu || undefined}>
      {!abriu && <span className="lp-video__nome">{nomeDe(v).replace(/\.[a-z0-9]{2,4}$/i, '')}</span>}
      {/* #t=0.1: sem isto o iPhone não desenha o primeiro quadro de um vídeo parado */}
      {url ? <video src={`${url}#t=0.1`} muted playsInline preload="metadata" tabIndex={-1} aria-hidden="true" data-abriu={abriu || undefined}
        onLoadedMetadata={(e) => { const d = e.currentTarget.duration; if (Number.isFinite(d)) setTempo(d); }} onLoadedData={(e) => { if (e.currentTarget.videoWidth) { setAbriu(true); if (arquivo) guardarQuadro(arquivo, e.currentTarget); } }} />
        // a imagem pode ter chegado antes de a página acordar, e aí o onLoad já passou
        : quadro ? <img ref={(el) => { if (el?.complete && el.naturalWidth && !abriu) setAbriu(true); }} src={midia(quadro)} alt="" data-abriu={abriu || undefined} onLoad={() => setAbriu(true)} /> : null}
      <i className="lp-video__veu" style={{ ['--p' as string]: `${Math.min(100, p * 100)}%` }} />
      {dura !== null && dura > 0 && <b className="lp-video__tempo">{mmss(dura)}</b>}
    </span>
  );
}

/** A fileira de até 3 vídeos; toda ela abre a folha. */
export function Fileira({ videos, aoTocar }: { videos: Video[]; aoTocar: () => void }) {
  return (
    <button type="button" className="lp-videos" onClick={aoTocar} aria-label={`${plural(videos.length, 'vídeo', 'vídeos')}. Juntar ou trocar`} data-teste="videos">
      {videos.slice(0, 3).map((v) => <Miniatura key={v.id} v={v} />)}
      <span className="lp-video lp-video--mais"><Icone nome="mais" /><span>{videos.length > 3 ? `Mais ${videos.length - 3}` : 'Juntar ou trocar'}</span></span>
    </button>
  );
}

function situacao(v: Video, semRede: boolean): string {
  const i = v.item;
  if (v.arquivo?.estado === 'falhou') return 'Não abriu. Vai ficar de fora.';
  if (v.arquivo) return doLink(v.arquivo) ? 'Buscando no link' : 'Já está com o editor';
  if (v.pendente) return 'Parou no meio. Escolha o mesmo vídeo de novo.';
  if (!i || i.estado === 'preparando') return 'Preparando';
  if (i.estado === 'concluido') return 'Já está com o editor';
  if (i.estado === 'pausado') return 'Parado';
  if (i.estado === 'erro') return parouDeVez(i) ? 'Não terminou de subir' : 'A internet caiu. Continua sozinho.';
  return `${semRede ? 'Sem internet' : 'Enviando'}, ${Math.floor((i.enviados / Math.max(1, i.tamanho)) * 100)}%`;
}

export function FolhaVideos({ aberta, aoFechar, videos, semRede, aoEscolher, aoContinuar, aoTirar, criar, aoChegar, aoSessao, focoNoLink }: {
  aberta: boolean; aoFechar: () => void; videos: Video[]; semRede: boolean; aoEscolher: (l: File[]) => void;
  aoContinuar: (v: Video) => void; aoTirar: (v: Video) => void;
  /** devolve o projeto (cria se ainda não existe) */
  criar: () => Promise<string | null>; aoChegar: () => void; aoSessao: () => void; focoNoLink?: boolean;
}) {
  const [link, setLink] = useState('');
  const [indo, setIndo] = useState(false);
  const [dito, setDito] = useState<{ erro: boolean; texto: string } | null>(null);
  const trava = useRef(false);
  const campo = useRef<HTMLInputElement>(null);
  useEffect(() => { if (!aberta || !focoNoLink) return; const t = window.setTimeout(() => campo.current?.focus(), 420); return () => window.clearTimeout(t); }, [aberta, focoNoLink]);
  const links = extrairLinks(link);
  async function importar() {
    if (trava.current) return;
    if (!links.length) { setDito({ erro: true, texto: 'Não achei um link aí. Copie o link do Dropbox ou do Drive e cole aqui.' }); return; }
    trava.current = true; setIndo(true); setDito(null);
    const pid = await criar();
    const bons: string[] = [], ruins: string[] = [], voltam: string[] = [];
    if (!pid) { ruins.push('Não consegui falar com o editor agora. Tente de novo.'); voltam.push(...links); }
    else for (const u of links) {
      const r = await importarLink(pid, u);
      if (r.ok) bons.push(r.detalhe ? semJargao(r.detalhe) : 'Vídeo do link a caminho.');
      else if (r.sessao) { aoSessao(); return; }
      else { ruins.push(semJargao(links.length > 1 ? `${rotuloLink(u)}: ${r.erro}` : r.erro)); voltam.push(u); }
      if (r.ok && r.aviso) ruins.push(semJargao(r.aviso));
    }
    setLink(voltam.join(' '));
    setDito({ erro: voltam.length > 0, texto: [...new Set([...bons, ...ruins])].join(' ') });
    trava.current = false; setIndo(false);
    if (bons.length) aoChegar();
  }
  return (
    <Folha aberta={aberta} aoFechar={aoFechar} titulo={videos.length ? 'Seus vídeos' : 'De onde vêm os vídeos'} teste="folha-videos"
      rodape={<Escolher className="lp-botao" aoEscolher={(l) => { aoEscolher(l); if (l.length) aoFechar(); }} teste="juntar-mais"><Icone nome="mais" />{videos.length ? 'Juntar mais vídeos' : 'Escolher no celular'}</Escolher>}>
      {videos.length > 0 && (
        <ul className="lp-lista" aria-label="Vídeos deste filme">
          {videos.map((v) => {
            const parado = v.item && (v.item.estado === 'erro' || v.item.estado === 'pausado') && Boolean(v.item.upload || v.item.controle || v.item.registrar);
            const sai = Boolean(v.pendente || (v.item && v.item.estado !== 'concluido' && !v.item.registrar));
            return (
              <li className="lp-arquivo" key={v.id}>
                <span><b>{nomeDe(v)}</b><small>{situacao(v, semRede)}</small></span>
                {parado && <button type="button" className="lp-leve" onClick={() => aoContinuar(v)}>Continuar<span className="so-leitor"> {nomeDe(v)}</span></button>}
                {sai && <button type="button" className="lp-leve" onClick={() => aoTirar(v)}>Tirar<span className="so-leitor"> {nomeDe(v)}</span></button>}
              </li>
            );
          })}
        </ul>
      )}
      <form className="lp-grupo" style={videos.length ? { marginTop: 20 } : undefined} noValidate onSubmit={(e) => { e.preventDefault(); void importar(); }}>
        <label className="lp-campo">Colar um link do Dropbox ou do Drive
          <input ref={campo} type="url" inputMode="url" autoComplete="off" value={link} onChange={(e) => setLink(e.currentTarget.value)} placeholder="https://" data-teste="link" />
        </label>
        {link.trim() && <button type="submit" className="lp-botao" disabled={indo} data-teste="importar">{indo ? (links.some(ehPastaDrive) ? 'Lendo a pasta…' : 'Conferindo o link…') : 'Importar'}</button>}
        {dito && <p className="lp-dizer" role={dito.erro ? 'alert' : 'status'} data-teste="link-dito">{dito.texto}</p>}
        <p className="lp-dizer lp-apoio">Pode ser a pasta inteira. No aplicativo, use Compartilhar e deixe «Qualquer pessoa com o link».</p>
      </form>
    </Folha>
  );
}
