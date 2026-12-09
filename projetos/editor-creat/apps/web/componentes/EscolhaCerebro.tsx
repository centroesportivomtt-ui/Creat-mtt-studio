'use client';
// 03/12: o dono troca o cérebro do editor aqui (Gemini ou Claude, e o modelo do Gemini). O servidor guarda a escolha e
// vale para a direção, o conserto e o olho de IA. Só aparece como opção o cérebro cuja chave o servidor tem.
// Onda 5: em destaque, quem dirige AGORA e com que modelo (escolha + saúde do motor), e "Testar agora", que faz uma
// pergunta curta a cada cérebro (GET /v1/cerebro/teste) e mostra quem respondeu e em quanto tempo.
import { useCallback, useEffect, useState } from 'react';

type Opcao = { id: string; nome: string; disponivel?: boolean };
type Efetivo = { cerebro: string; modelo: string; nome: string; conversa: string | null; modelo_conversa: string; nome_conversa: string };
type Estado = { cerebro: string; modelo: string; origem: string; cerebros: Opcao[]; modelos_gemini: Opcao[]; modelos_claude: Opcao[]; efetivo?: Efetivo };

type Teste = { cerebro_configurado?: string; gemini: { ok: boolean; resposta?: string; s?: number; erro?: string } | null; claude: { ok: boolean; resposta?: string; erro?: string } | null };
const NOME_CEREBRO: Record<string, string> = { gemini: 'Gemini', anthropic: 'Claude' };
// o nome do modelo sem o parêntese ("Gemini 4 Argon (o mais forte liberado hoje)" → "Gemini 4 Argon" + a nota)
function partesModelo(nome: string): { nome: string; nota: string } {
  const m = /^(.*?)\s*\((.*)\)\s*$/.exec(nome);
  return m ? { nome: m[1], nota: m[2] } : { nome, nota: '' };
}

async function pedir(init?: RequestInit): Promise<{ ok: true; dados: Estado } | { ok: false; status: number; erro: string }> {
  try {
    const r = await fetch('/api/motor/v1/cerebro/escolha', { cache: 'no-store', ...init });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return { ok: false, status: r.status, erro: typeof d?.detail === 'string' ? d.detail : 'Não deu para falar com o editor.' };
    return { ok: true, dados: d as Estado };
  } catch {
    return { ok: false, status: 0, erro: 'Sem conexão com o editor.' };
  }
}

export default function EscolhaCerebro() {
  const [e, setE] = useState<Estado | null>(null);
  const [erro, setErro] = useState('');
  const [indo, setIndo] = useState(false);
  const [salvo, setSalvo] = useState(false);

  const ler = useCallback(async () => {
    const r = await pedir();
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
    const r = await pedir({ method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ cerebro, modelo }) });
    setIndo(false);
    if (r.ok) { setE(r.dados); setErro(''); setSalvo(true); } else if (r.status === 401) window.location.assign('/entrar'); else setErro(r.erro);
  }

  return (
    <section className="cartao" aria-labelledby="c-cerebro" id="cerebro" data-teste="sistema-cerebro">
      <h2 className="cartao__titulo" id="c-cerebro">Cérebro do editor</h2>
      <p className="aviso" style={{ maxWidth: '62ch' }}>
        Quem dirige os vídeos: escolhe os cortes, lê a emoção, monta a legenda e confere os quadros antes de entregar. Se o escolhido
        falhar, o editor tenta o outro sozinho.
      </p>
      {!e && !erro && <p className="aviso">Conferindo…</p>}
      {e && (() => {
        const lista = e.cerebro === 'anthropic' ? e.modelos_claude : e.modelos_gemini;
        const m = partesModelo(lista.find((x) => x.id === e.modelo)?.nome ?? (e.modelo || 'Automático'));
        const semChave = e.cerebros.find((c) => c.id === e.cerebro)?.disponivel === false;
        const caiu = servidor === 'fixture';
        return (
          <div className="cerebro-agora" data-teste="cerebro-agora" data-alerta={semChave || caiu ? 'sim' : undefined}>
            <p className="cerebro-agora__rotulo"><span className="ponto-vivo" aria-hidden="true" />Dirigindo agora</p>
            <p className="cerebro-agora__nome" data-teste="cerebro-agora-nome">{NOME_CEREBRO[e.cerebro] ?? e.cerebro}</p>
            <p className="cerebro-agora__modelo" data-teste="cerebro-agora-modelo">
              {e.modelo ? <b>{m.nome}</b> : <b>{e.efetivo?.nome || 'Modelo automático'}</b>}
              <span>{e.modelo ? m.nota : 'automático: o mais forte que a conta alcança'} · {e.origem === 'tela' ? 'escolhido aqui' : 'padrão do servidor'}</span>
            </p>
            {e.efetivo?.nome_conversa && (
              <p className="cerebro-agora__modelo" data-teste="cerebro-agora-conversa">
                <b>Conversa: {e.efetivo.nome_conversa}</b><span>quem responde no chat do projeto</span>
              </p>
            )}
            {(semChave || caiu) && (
              <p className="erro" role="alert">{semChave ? `O servidor está sem a chave do ${NOME_CEREBRO[e.cerebro] ?? e.cerebro}.` : 'O servidor está sem chave de cérebro: os vídeos saem pelo roteiro de teste.'}</p>
            )}
            <div className="cerebro-agora__acoes">
              <button type="button" className="botao botao--secundario" onClick={() => void testar()} disabled={testando} data-teste="cerebro-testar">
                {testando ? 'Testando…' : 'Testar agora'}
              </button>
              <span className="aviso">Uma pergunta curta a cada cérebro · menos de 1 centavo</span>
            </div>
            {erroTeste && <p className="erro" role="alert">{erroTeste}</p>}
            {teste && (
              <ul className="cerebro-teste" data-teste="cerebro-teste-resultado" aria-live="polite">
                {([['gemini', teste.gemini], ['anthropic', teste.claude]] as const).map(([id, r]) => (
                  <li key={id} data-ok={r?.ok ? 'sim' : 'nao'} data-cerebro={id}>
                    <b>{NOME_CEREBRO[id]}</b>
                    <span>{!r ? 'sem chave no servidor' : r.ok ? `respondeu${'s' in r && typeof r.s === 'number' ? ` em ${r.s.toLocaleString('pt-BR')} s` : ''}` : `não respondeu: ${r.erro ?? 'erro'}`}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })()}
      {e && (
        <div style={{ display: 'grid', gap: 12, marginTop: 12 }}>
          <label className="campo">
            <span className="campo__rotulo">Cérebro</span>
            <select value={e.cerebro} disabled={indo} data-teste="cerebro-escolha"
              onChange={(ev) => void escolher(ev.target.value, '')}>
              {e.cerebros.map((c) => (
                <option key={c.id} value={c.id} disabled={!c.disponivel}>{c.nome}{c.disponivel ? '' : ' (sem chave no servidor)'}</option>
              ))}
            </select>
          </label>
          {e.cerebro === 'anthropic' && (
            <label className="campo">
              <span className="campo__rotulo">Modelo do Claude</span>
              <select value={e.modelo} disabled={indo} data-teste="cerebro-modelo-claude" onChange={(ev) => void escolher('anthropic', ev.target.value)}>
                {e.modelos_claude.map((m) => <option key={m.id || 'padrao'} value={m.id}>{m.nome}</option>)}
              </select>
            </label>
          )}
          {e.cerebro === 'gemini' && (
            <label className="campo">
              <span className="campo__rotulo">Modelo do Gemini</span>
              <select value={e.modelo} disabled={indo} data-teste="cerebro-modelo" onChange={(ev) => void escolher('gemini', ev.target.value)}>
                {e.modelos_gemini.map((m) => <option key={m.id || 'auto'} value={m.id}>{m.nome}</option>)}
              </select>
            </label>
          )}
          <p className="aviso" role="status">
            {indo ? 'Trocando…' : salvo ? 'Pronto: vale a partir do próximo vídeo.' : e.origem === 'tela' ? 'Escolhido aqui.' : 'Padrão do servidor.'}
          </p>
        </div>
      )}
      {erro && <p className="erro" role="alert" style={{ marginTop: 8 }}>{erro}</p>}
    </section>
  );
}
