'use client';
// Trilhas e efeitos (redesenho, seção 5.9): a resposta numa linha, os chips Trilhas · Efeitos e uma linha por som (nome,
// duração em mono, se pode tocar e o selo curto da licença). O texto inteiro da licença fica na gaveta do ⓘ; registrar um
// som novo, na gaveta "Registrar som". Só toca no filme o que tem licença registrada para uso comercial.
// Cada linha tem o botão de ouvir (um som por vez).
import { CircleAlert, Info, Pause, Play, Plus } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import Gaveta from '@/componentes/Gaveta';

type Licenca = { tipo: string; fonte: string; autor?: string | null; termos_url?: string | null; atribuicao?: string | null };
type Som = { id: string; tipo: string; titulo: string; dur?: number; bpm?: number; clima?: string | null; ativo?: boolean; licenca?: Licenca | null; pode_tocar: boolean; problema?: string | null };
type Lista = { trilhas: Som[]; sfx: Som[]; tipos_licenca: Record<string, string>; nomes_sfx: string[]; andamento: { id: string; titulo: string; estado: string; erro?: string }[] };

const tempo = (n?: number) => (typeof n === 'number' ? `${Math.floor(n / 60)}:${String(Math.round(n % 60)).padStart(2, '0')}` : '');
const CURTA: Record<string, string> = { livre: 'livre', propria: 'própria', comprada: 'comprada', gerada_ia: 'gerada por IA' };
const CLIMA: Record<string, string> = { energetico: 'energético', cinematografico: 'cinematográfico', epico: 'épico', comico: 'cômico', dramatico: 'dramático', misterio: 'mistério', romantico: 'romântico', nostalgico: 'nostálgico', comico_leve: 'cômico leve', tecnologico: 'tecnológico' };
const curta = (l?: Licenca | null) => (!l ? 'sem licença' : l.atribuicao ? 'com crédito' : CURTA[l.tipo] ?? l.tipo);

export default function Biblioteca() {
  const [l, setL] = useState<Lista | null>(null);
  const [ver, setVer] = useState<'trilha' | 'sfx'>('trilha');
  const [tipo, setTipo] = useState<'trilha' | 'sfx'>('trilha');
  const [erro, setErro] = useState('');
  const [indo, setIndo] = useState(false);
  const [registrar, setRegistrar] = useState(false);
  const [info, setInfo] = useState<Som | null>(null);
  const som = useRef<HTMLAudioElement | null>(null);
  const [tocando, setTocando] = useState<string | null>(null);
  const [mudo, setMudo] = useState<string | null>(null);      // o que não abriu
  const [casa, setCasa] = useState<{ trilhas: number; efeitos: number } | null>(null);      // tudo o que o editor tem para usar, além dos que dão para ouvir aqui
  useEffect(() => {
    const ler = (u: string) => fetch(`/api/motor/v1/${u}`, { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null), () => null);
    void Promise.all([ler('acervo?tipo=trilha&itens=false'), ler('saude')]).then(([a, s]) => {
      const t = Number(a?.totais?.trilha), e = Number(s?.efeitos?.gravacoes);
      if (t > 0 && e > 0) setCasa({ trilhas: t, efeitos: e });
    });
  }, []);
  const parar = useCallback(() => { som.current?.pause(); som.current = null; setTocando(null); }, []);
  useEffect(() => parar, [parar]);
  const ouvir = (s: Som) => {
    const k = `${s.tipo}/${s.id}`, era = tocando;
    parar(); setMudo(null);
    if (era === k) return;
    const a = new Audio(`/api/motor/v1/biblioteca/${k}/ouvir`);
    som.current = a; setTocando(k);
    const falhou = () => { if (som.current === a) { parar(); setMudo(k); } };
    a.onended = () => { if (som.current === a) parar(); };
    a.onerror = falhou;
    a.play().catch(falhou);
  };
  const carregar = useCallback(async () => {
    try {
      const r = await fetch('/api/motor/v1/biblioteca', { cache: 'no-store' });
      if (r.ok) setL(await r.json());
    } catch { /* tenta de novo no próximo ciclo */ }
  }, []);
  useEffect(() => { carregar(); const t = setInterval(carregar, 6000); return () => clearInterval(t); }, [carregar]);
  const ativos = (x: Som[] = []) => x.filter((s) => s.ativo !== false);
  const trilhas = ativos(l?.trilhas), efeitos = ativos(l?.sfx);
  const itens = ver === 'trilha' ? trilhas : efeitos;
  const naoTocam = [...trilhas, ...efeitos].filter((s) => !s.pode_tocar).length;

  return (
    <div data-teste="biblioteca">
      <div className="resumo pg-resumo" data-teste="biblioteca-resumo">
        <p className="resumo__frase">{l ? (casa && casa.trilhas >= trilhas.length ? `${casa.trilhas} trilhas e ${casa.efeitos} efeitos no editor` : `${trilhas.length} ${trilhas.length === 1 ? 'trilha' : 'trilhas'} e ${efeitos.length} ${efeitos.length === 1 ? 'efeito' : 'efeitos'}`) : 'Lendo a biblioteca…'}</p>
        {l && <p className="resumo__apoio">{naoTocam ? `${naoTocam} ainda não ${naoTocam === 1 ? 'toca' : 'tocam'}: falta licença ou o áudio.` : 'Todos liberados para usar em vídeo de cliente e anúncio.'}{casa && casa.trilhas > trilhas.length ? ` Aqui dá para ouvir ${trilhas.filter((s) => s.pode_tocar).length} trilhas e ${efeitos.filter((s) => s.pode_tocar).length} efeitos.` : ''}</p>}
      </div>
      <div className="segmentos pg-segmentos" role="group" aria-label="Mostrar">
        <button type="button" className="pg-alvo" aria-pressed={ver === 'trilha'} onClick={() => { parar(); setVer('trilha'); }} data-teste="bib-ver-trilhas"><span className="chip">Trilhas</span></button>
        <button type="button" className="pg-alvo" aria-pressed={ver === 'sfx'} onClick={() => { parar(); setVer('sfx'); }} data-teste="bib-ver-efeitos"><span className="chip">Efeitos</span></button>
      </div>
      <ul className="lista" data-teste="biblioteca-lista">
        {l && itens.length === 0 && (
          <li><p className="pg-nota">{ver === 'trilha' ? 'Nenhuma trilha registrada. Sem trilha da casa, o filme sai sem música.' : 'Nenhum efeito registrado. Sem efeito, a equipe usa um som sintético simples.'}</p></li>
        )}
        {itens.map((s, i) => (
          <li key={`${s.tipo}-${s.id}-${i}`} className="pg-som" data-pode={s.pode_tocar ? 'sim' : 'nao'}>
            <button type="button" className="pg-info pg-ouvir" aria-pressed={tocando === `${s.tipo}/${s.id}`} aria-label={`${tocando === `${s.tipo}/${s.id}` ? 'Parar' : 'Ouvir'} ${s.titulo}`} onClick={() => ouvir(s)} data-teste="bib-ouvir">{tocando === `${s.tipo}/${s.id}` ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}</button>
            <span className="pg-som__texto">
              <span className="pg-som__titulo">{s.titulo}</span>
              <span className="pg-som__meta">
                {s.dur ? <span className="pg-contador">{tempo(s.dur)}</span> : null}
                {s.pode_tocar ? <span>pode tocar</span> : <span className="pg-som__nao">não toca: {s.problema ?? 'áudio não encontrado'}</span>}
                {mudo === `${s.tipo}/${s.id}` && <span className="pg-som__nao" role="alert">não consegui abrir</span>}
                {s.tipo === 'sfx' ? <span>{s.id}</span> : s.clima ? <span>{CLIMA[s.clima] ?? s.clima.replace(/_/g, ' ')}</span> : null}
              </span>
            </span>
            <span className="pg-licenca">{curta(s.licenca)}</span>
            <button type="button" className="pg-info" aria-label={`Licença de ${s.titulo}`} onClick={() => setInfo(s)}><Info aria-hidden="true" /></button>
          </li>
        ))}
        {(l?.andamento ?? []).map((a, i) => (
          <li key={`${a.id}-${i}`} className="pg-som">
            <span className="pg-som__texto">
              <span className="pg-som__titulo">{a.titulo}</span>
              <span className="pg-som__meta">{a.estado === 'erro' ? <span className="pg-som__nao">não entrou: {a.erro}</span> : <span>entrando…</span>}</span>
            </span>
          </li>
        ))}
      </ul>

      <div className="pg-secao">
        <Gaveta titulo="Registrar som" aberta={registrar} aoMudar={setRegistrar} teste="gaveta-biblioteca" manterMontada
          gatilho={<button type="button" className="botao botao--vez" data-teste="bib-abrir"><Plus aria-hidden="true" />Registrar som</button>}>
          <form className="pg-form-curto" noValidate data-teste="form-biblioteca" onSubmit={async (ev) => {
            ev.preventDefault();
            const form = ev.currentTarget;
            const f = new FormData(form);
            const s = (k: string) => String(f.get(k) ?? '').trim();
            if (!s('url') || !s('titulo') || !s('fonte')) { setErro('Preencha o link, o título e de onde veio.'); return; }
            if (tipo === 'sfx' && !s('nome')) { setErro('Escolha em que momento a equipe usa este efeito.'); return; }
            if (f.get('uso_comercial') !== 'on') { setErro('Só entra som que pode ser usado em vídeo de cliente e anúncio. Confirme a licença.'); return; }
            const corpo = {
              url: s('url'), tipo, titulo: s('titulo'), ...(tipo === 'sfx' ? { nome: s('nome') } : { clima: s('clima') || undefined }),
              licenca: { tipo: s('lic_tipo'), fonte: s('fonte'), autor: s('autor') || undefined, termos_url: s('termos') || undefined, uso_comercial: true },
            };
            setIndo(true); setErro('');
            try {
              const r = await fetch('/api/motor/v1/biblioteca', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(corpo) });
              const c = await r.json().catch(() => null);
              if (!r.ok) setErro(typeof c?.detail === 'string' ? c.detail : 'Confira os campos: link do Dropbox ou Drive, título, fonte e, no efeito, o momento.');
              else { form.reset(); setVer(tipo); setRegistrar(false); }
            } catch { setErro('Sem conexão. Tente de novo.'); }
            setIndo(false); carregar();
          }}>
            <fieldset className="campo">
              <legend className="campo__rotulo">O que é?</legend>
              <div className="segmentos">
                <label className="pg-escolha"><input className="so-leitor" type="radio" name="tipo" checked={tipo === 'trilha'} onChange={() => setTipo('trilha')} /><span className="chip">Trilha</span></label>
                <label className="pg-escolha"><input className="so-leitor" type="radio" name="tipo" checked={tipo === 'sfx'} onChange={() => setTipo('sfx')} data-teste="bib-sfx" /><span className="chip">Efeito sonoro</span></label>
              </div>
            </fieldset>
            <label className="campo">
              <span className="campo__rotulo">Link do arquivo (Dropbox ou Drive, “qualquer pessoa com o link”)</span>
              <input className="campo" name="url" type="url" maxLength={500} placeholder="https://www.dropbox.com/scl/fi/..." autoComplete="off" />
            </label>
            <label className="campo">
              <span className="campo__rotulo">Título</span>
              <input className="campo" name="titulo" minLength={2} maxLength={80} placeholder={tipo === 'trilha' ? 'Ex.: Mercado em festa' : 'Ex.: Pancada grave'} />
            </label>
            {tipo === 'sfx' ? (
              <fieldset className="campo">
                <legend className="campo__rotulo">Em que momento a equipe usa este efeito?</legend>
                <div className="segmentos">
                  {(l?.nomes_sfx ?? []).map((n) => (
                    <label className="pg-escolha" key={n}><input className="so-leitor" type="radio" name="nome" value={n} /><span className="chip">{n}</span></label>
                  ))}
                </div>
              </fieldset>
            ) : (
              <label className="campo">
                <span className="campo__rotulo">Clima (opcional)</span>
                <input className="campo" name="clima" maxLength={40} placeholder="Ex.: animado, emocionante" />
              </label>
            )}
            <fieldset className="campo">
              <legend className="campo__rotulo">Licença</legend>
              <ul className="lista pg-modos">
                {Object.entries(l?.tipos_licenca ?? { comprada: 'biblioteca paga' }).map(([k, v]) => (
                  <li key={k}>
                    <label className="linha">
                      <span className="pg-radio linha__icone"><input type="radio" name="lic_tipo" value={k} defaultChecked={k === 'comprada'} /><span /></span>
                      <span className="linha__texto"><span className="linha__titulo">{CURTA[k] ? CURTA[k].charAt(0).toUpperCase() + CURTA[k].slice(1) : k}</span><span className="linha__apoio">{v}</span></span>
                    </label>
                  </li>
                ))}
              </ul>
            </fieldset>
            <label className="campo">
              <span className="campo__rotulo">De onde veio (fonte)</span>
              <input className="campo" name="fonte" minLength={2} maxLength={120} placeholder="Ex.: Artlist, gravado na creat" />
            </label>
            <label className="campo">
              <span className="campo__rotulo">Autor (opcional)</span>
              <input className="campo" name="autor" maxLength={120} />
            </label>
            <label className="campo">
              <span className="campo__rotulo">Link dos termos da licença (opcional)</span>
              <input className="campo" name="termos" type="url" maxLength={300} placeholder="https://..." />
            </label>
            <label className="pg-confirma">
              <input type="checkbox" name="uso_comercial" data-teste="bib-comercial" />
              <span>Confirmo: a creat.MTT pode usar este som em vídeo de cliente e em anúncio.</span>
            </label>
            {erro && <p className="cartela cartela--pequena" role="alert"><CircleAlert aria-hidden="true" />{erro}</p>}
            <div className="pg-acoes">
              <button className="botao botao--vez" type="submit" disabled={indo} data-teste="bib-enviar">{indo ? 'Mandando…' : 'Registrar na biblioteca'}</button>
            </div>
          </form>
        </Gaveta>
      </div>

      <Gaveta titulo={info ? `Licença · ${info.titulo}` : 'Licença'} aberta={Boolean(info)} aoMudar={(a) => { if (!a) setInfo(null); }} teste="gaveta-licenca">
        {info && (
          <div className="pg-gaveta">
            <ul className="pg-aparelhos">
              <li><b>Tipo:</b> {info.licenca ? l?.tipos_licenca[info.licenca.tipo] ?? info.licenca.tipo : 'sem licença registrada'}</li>
              {info.licenca?.fonte && <li><b>Fonte:</b> {info.licenca.fonte}</li>}
              {info.licenca?.autor && <li><b>Autor:</b> {info.licenca.autor}</li>}
              {info.licenca?.atribuicao && <li><b>Crédito:</b> {info.licenca.atribuicao}</li>}
              {info.bpm ? <li><b>Andamento:</b> {Math.round(info.bpm)} BPM</li> : null}
              <li><b>No filme:</b> {info.pode_tocar ? 'pode tocar' : `não toca (${info.problema ?? 'áudio não encontrado'})`}</li>
            </ul>
            {info.licenca?.termos_url && <a className="botao botao--sec" href={info.licenca.termos_url} target="_blank" rel="noreferrer noopener">Ler os termos</a>}
          </div>
        )}
      </Gaveta>
    </div>
  );
}
