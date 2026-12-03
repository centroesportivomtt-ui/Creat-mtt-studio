'use client';
// 03/12: o dono troca o cérebro do editor aqui (Gemini ou Claude, e o modelo do Gemini). O servidor guarda a escolha e
// vale para a direção, o conserto e o olho de IA. Só aparece como opção o cérebro cuja chave o servidor tem.
import { useCallback, useEffect, useState } from 'react';

type Opcao = { id: string; nome: string; disponivel?: boolean };
type Estado = { cerebro: string; modelo: string; origem: string; cerebros: Opcao[]; modelos_gemini: Opcao[]; modelos_claude: Opcao[] };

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
