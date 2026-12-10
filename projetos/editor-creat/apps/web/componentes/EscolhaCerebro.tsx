'use client';
// Cérebro da equipe (tela Sistema, dentro da gaveta). O dono troca o cérebro (Gemini ou Claude) e o modelo; o servidor
// guarda a escolha e vale para a direção, o conserto e o olho de IA. Só aparece como opção o cérebro cuja chave o servidor
// tem. Em cima, quem dirige AGORA; "Testar agora" faz uma pergunta curta a cada cérebro (GET /v1/cerebro/teste).
// Redesenho (10/12): as escolhas viram linhas com rádio, no lugar do select nativo de largura total.
import { CircleAlert } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';

type Opcao = { id: string; nome: string; disponivel?: boolean };
type Efetivo = { cerebro: string; modelo: string; nome: string; conversa: string | null; modelo_conversa: string; nome_conversa: string };
export type EstadoCerebro = { cerebro: string; modelo: string; origem: string; cerebros: Opcao[]; modelos_gemini: Opcao[]; modelos_claude: Opcao[]; efetivo?: Efetivo };

type Teste = { cerebro_configurado?: string; gemini: { ok: boolean; resposta?: string; s?: number; erro?: string } | null; claude: { ok: boolean; resposta?: string; erro?: string } | null };
export const NOME_CEREBRO: Record<string, string> = { gemini: 'Gemini', anthropic: 'Claude' };
// o nome do modelo sem o parêntese ("Gemini 4 Argon (o mais forte liberado hoje)" → "Gemini 4 Argon" + a nota)
export function partesModelo(nome: string): { nome: string; nota: string } {
  const m = /^(.*?)\s*\((.*)\)\s*$/.exec(nome);
  return m ? { nome: m[1], nota: m[2] } : { nome, nota: '' };
}
/** "Fable 5.2" / "Gemini 4 Argon": o valor curto que a linha da tela Sistema mostra */
export function nomeCurtoCerebro(e: EstadoCerebro): string {
  const lista = e.cerebro === 'anthropic' ? e.modelos_claude : e.modelos_gemini;
  const nome = e.modelo ? partesModelo(lista.find((x) => x.id === e.modelo)?.nome ?? e.modelo).nome : (e.efetivo?.nome || 'automático');
  return nome.replace(/^Claude\s+/, '') || (NOME_CEREBRO[e.cerebro] ?? e.cerebro);
}

export async function lerCerebro(init?: RequestInit): Promise<{ ok: true; dados: EstadoCerebro } | { ok: false; status: number; erro: string }> {
  try {
    const r = await fetch('/api/motor/v1/cerebro/escolha', { cache: 'no-store', ...init });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, status: r.status, erro: typeof d?.detail === 'string' ? d.detail : 'Não deu para falar com o editor.' };
    return { ok: true, dados: d as EstadoCerebro };
  } catch {
    return { ok: false, status: 0, erro: 'Sem conexão com o editor.' };
  }
}

function Radios({ nome, opcoes, valor, travado, teste, aoEscolher }: {
  nome: string; opcoes: (Opcao & { nota?: string })[]; valor: string; travado: boolean; teste: string; aoEscolher: (id: string) => void;
}) {
  return (
    <ul className="lista pg-modos" role="radiogroup" aria-label={nome} data-teste={teste}>
      {opcoes.map((o) => {
        const p = partesModelo(o.nome);
        const fora = o.disponivel === false;
        return (
          <li key={o.id || 'auto'}>
            <label className="linha" data-valor={o.id}>
              <span className="pg-radio linha__icone">
                <input type="radio" name={teste} value={o.id} checked={valor === o.id} disabled={travado || fora} onChange={() => aoEscolher(o.id)} />
                <span />
              </span>
              <span className="linha__texto">
                <span className="linha__titulo">{p.nome}</span>
                {(fora || p.nota || o.nota) && <span className="linha__apoio">{fora ? 'sem chave no servidor' : p.nota || o.nota}</span>}
              </span>
            </label>
          </li>
        );
      })}
    </ul>
  );
}

export default function EscolhaCerebro({ aoMudar }: { aoMudar?: (e: EstadoCerebro) => void }) {
  const [e, setE] = useState<EstadoCerebro | null>(null);
  const [erro, setErro] = useState('');
  const [indo, setIndo] = useState(false);
  const [salvo, setSalvo] = useState(false);

  const ler = useCallback(async () => {
    const r = await lerCerebro();
    if (r.ok) { setE(r.dados); setErro(''); } else if (r.status === 401) window.location.assign('/entrar'); else setErro(r.erro);
  }, []);
  useEffect(() => { void ler(); }, [ler]);
  // o provedor que o servidor usa de fato (sem chave, o motor cai para o roteiro de teste e diz isso na saúde)
  const [servidor, setServidor] = useState<string | null>(null);
  useEffect(() => {
    fetch('/api/motor/v1/saude', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (typeof d?.provedores?.cerebro === 'string') setServidor(d.provedores.cerebro); }).catch(() => {});
  }, []);
  const [teste, setTeste] = useState<Teste | null>(null);
  const [testando, setTestando] = useState(false);
  const [erroTeste, setErroTeste] = useState('');
  async function testar() {
    if (testando) return;
    setTestando(true); setErroTeste(''); setTeste(null);
    try {
      const r = await fetch('/api/motor/v1/cerebro/teste', { cache: 'no-store' });
      const d = await r.json().catch(() => null);
      if (r.status === 401) { window.location.assign('/entrar'); return; }
      if (!r.ok) setErroTeste(typeof d?.detail === 'string' ? d.detail : 'O teste não respondeu. Tente de novo.');
      else setTeste(d as Teste);
    } catch {
      setErroTeste('Sem conexão com o editor.');
    }
    setTestando(false);
  }

  async function escolher(cerebro: string, modelo: string) {
    if (indo) return;
    setIndo(true); setSalvo(false);
    const r = await lerCerebro({ method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ cerebro, modelo }) });
    setIndo(false);
    if (r.ok) { setE(r.dados); setErro(''); setSalvo(true); aoMudar?.(r.dados); } else if (r.status === 401) window.location.assign('/entrar'); else setErro(r.erro);
  }

  const lista = e ? (e.cerebro === 'anthropic' ? e.modelos_claude : e.modelos_gemini) : [];
  const m = e ? partesModelo(lista.find((x) => x.id === e.modelo)?.nome ?? (e.modelo || 'Automático')) : null;
  const semChave = Boolean(e && e.cerebros.find((c) => c.id === e.cerebro)?.disponivel === false);
  const caiu = servidor === 'fixture';
  return (
    <div className="pg-gaveta" id="cerebro" data-teste="sistema-cerebro">
      <p className="pg-nota">Quem dirige os vídeos: escolhe os cortes, lê a emoção, monta a legenda e confere os quadros. Se o escolhido falhar, a equipe tenta o outro sozinha.</p>
      {!e && !erro && <p className="pg-nota" aria-busy="true">Conferindo…</p>}
      {e && m && (
        <div className="pg-gaveta" data-teste="cerebro-agora" data-alerta={semChave || caiu ? 'sim' : undefined}>
          <div className="resumo pg-resumo">
            <p className="selo selo--editando"><span className="selo__forma" aria-hidden="true" />Dirigindo agora</p>
            <p className="resumo__frase" data-teste="cerebro-agora-nome">{NOME_CEREBRO[e.cerebro] ?? e.cerebro} · {e.modelo ? m.nome : (e.efetivo?.nome || 'modelo automático')}</p>
            <p className="resumo__apoio" data-teste="cerebro-agora-modelo">
              {e.modelo ? m.nota || 'modelo fixo' : 'automático: o mais forte que a conta alcança'} · {e.origem === 'tela' ? 'escolhido aqui' : 'padrão do servidor'}
            </p>
            {e.efetivo?.nome_conversa && (
              <p className="resumo__apoio" data-teste="cerebro-agora-conversa">Na conversa: {e.efetivo.nome_conversa}</p>
            )}
          </div>
          {(semChave || caiu) && (
            <p className="cartela cartela--pequena" role="alert">
              <CircleAlert aria-hidden="true" />
              {semChave ? `O servidor está sem a chave do ${NOME_CEREBRO[e.cerebro] ?? e.cerebro}.` : 'O servidor está sem chave de cérebro: os vídeos saem pelo roteiro de teste.'}
            </p>
          )}
          <div className="pg-acoes">
            <button type="button" className="botao botao--sec" onClick={() => void testar()} disabled={testando} data-teste="cerebro-testar">
              {testando ? 'Testando…' : 'Testar agora'}
            </button>
          </div>
          <p className="pg-nota">Uma pergunta curta a cada cérebro. Custa menos de 1 centavo.</p>
          {erroTeste && <p className="cartela cartela--pequena" role="alert"><CircleAlert aria-hidden="true" />{erroTeste}</p>}
          {teste && (
            <ul className="pg-teste" data-teste="cerebro-teste-resultado" aria-live="polite">
              {([['gemini', teste.gemini], ['anthropic', teste.claude]] as const).map(([id, r]) => (
                <li key={id} data-ok={r?.ok ? 'sim' : 'nao'} data-cerebro={id}>
                  <b>{NOME_CEREBRO[id]}</b>
                  <span>{!r ? 'sem chave no servidor' : r.ok ? `respondeu${'s' in r && typeof r.s === 'number' ? ` em ${r.s.toLocaleString('pt-BR')} s` : ''}` : `não respondeu: ${r.erro ?? 'erro'}`}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {e && (
        <>
          <fieldset className="campo">
            <legend className="campo__rotulo">Cérebro</legend>
            <Radios nome="Cérebro" teste="cerebro-escolha" valor={e.cerebro} travado={indo} opcoes={e.cerebros}
              aoEscolher={(id) => void escolher(id, '')} />
          </fieldset>
          {e.cerebro === 'anthropic' && (
            <fieldset className="campo">
              <legend className="campo__rotulo">Modelo do Claude</legend>
              <Radios nome="Modelo do Claude" teste="cerebro-modelo-claude" valor={e.modelo} travado={indo} opcoes={e.modelos_claude}
                aoEscolher={(id) => void escolher('anthropic', id)} />
            </fieldset>
          )}
          {e.cerebro === 'gemini' && (
            <fieldset className="campo">
              <legend className="campo__rotulo">Modelo do Gemini</legend>
              <Radios nome="Modelo do Gemini" teste="cerebro-modelo" valor={e.modelo} travado={indo} opcoes={e.modelos_gemini}
                aoEscolher={(id) => void escolher('gemini', id)} />
            </fieldset>
          )}
          <p className={salvo ? 'pg-ok' : 'pg-nota'} role="status">
            {indo ? 'Trocando…' : salvo ? 'Pronto: vale a partir do próximo vídeo.' : e.origem === 'tela' ? 'Escolhido aqui.' : 'Padrão do servidor.'}
          </p>
        </>
      )}
      {erro && <p className="cartela cartela--pequena" role="alert"><CircleAlert aria-hidden="true" />{erro}</p>}
    </div>
  );
}
