'use client';
// Aba Atualizações (03/12): a pesquisa semanal que o próprio editor faz com o Gemini. Regra de edição nova entra sozinha na
// direção (com Desfazer); modelo Gemini novo que a conta alcança vai para a frente da fila; o resto fica "para construir".
import { useCallback, useEffect, useState } from 'react';

type Item = { titulo: string; categoria: string; o_que_e: string; ganho: string; custo: string; fonte: string; data: string;
  aplicacao: 'regra' | 'modelo' | 'construir'; instalado: string | null };
type Estado = { quando?: string; modelo?: string; custo_usd?: number; novidades?: Item[]; ligada: boolean };

export default function Novidades() {
  const [e, setE] = useState<Estado | null>(null);
  const [msg, setMsg] = useState('');
  const ler = useCallback(async () => {
    const r = await fetch('/api/motor/v1/atualizacoes', { cache: 'no-store' });
    if (r.status === 401) { window.location.assign('/entrar?volta=/atualizacoes'); return; }
    if (r.ok) setE(await r.json()); else setMsg('Não deu para ler as atualizações agora.');
  }, []);
  useEffect(() => { void ler(); }, [ler]);

  async function buscar() {
    setMsg('Pesquisando agora (leva uns minutos). Volte daqui a pouco.');
    await fetch('/api/motor/v1/atualizacoes/buscar', { method: 'POST' });
  }
  async function desfazer(id: string) {
    const r = await fetch(`/api/motor/v1/atualizacoes/${id}/desfazer`, { method: 'POST' });
    setMsg(r.ok ? 'Regra desfeita: o editor não usa mais.' : 'Essa regra já não existe.');
  }
  const quando = e?.quando ? new Date(e.quando).toLocaleDateString('pt-BR') : null;
  const rotulo = (i: Item) => i.aplicacao === 'regra' ? (i.instalado ? 'Instalada na direção' : 'Regra (já existia)')
    : i.aplicacao === 'modelo' ? (i.instalado ? 'Modelo instalado no cérebro' : 'Modelo ainda não liberado na conta') : 'Para construir';

  return (
    <section className="cartao" aria-labelledby="c-novidades" data-teste="novidades">
      <h2 className="cartao__titulo" id="c-novidades">Novidades da semana</h2>
      <p className="aviso" style={{ maxWidth: '68ch' }}>
        Toda semana o editor pesquisa sozinho o que saiu de novo para editar melhor: modelos de IA, ferramentas, técnicas e formatos.
        Técnica de edição entra direto na direção; modelo novo do Gemini que a conta alcança vai para o cérebro; o resto fica aqui para construir.
        {quando ? ` Última pesquisa: ${quando}${e?.modelo ? ` (${e.modelo})` : ''}.` : ' A primeira pesquisa roda logo depois da atualização do editor.'}
      </p>
      <button type="button" className="botao" style={{ marginTop: 8 }} onClick={() => void buscar()} data-teste="novidades-buscar">Pesquisar agora</button>
      {msg && <p className="aviso" role="status" style={{ marginTop: 8 }}>{msg}</p>}
      <div style={{ display: 'grid', gap: 10, marginTop: 14 }}>
        {(e?.novidades ?? []).map((i) => (
          <article key={i.titulo} style={{ border: '1px solid var(--linha, #ddd)', borderRadius: 8, padding: '10px 14px' }}>
            <strong>{i.titulo}</strong> <span className="aviso">· {rotulo(i)}</span>
            <p style={{ margin: '4px 0' }}>{i.o_que_e} {i.ganho && <>Ganho: {i.ganho}.</>} {i.custo && <>Custo: {i.custo}.</>}</p>
            <p className="aviso" style={{ margin: 0, overflowWrap: 'anywhere' }}>{i.data} · <a href={i.fonte} target="_blank" rel="noreferrer">fonte</a>
              {i.aplicacao === 'regra' && i.instalado && <> · <button type="button" className="link" onClick={() => void desfazer(i.instalado as string)}>Desfazer</button></>}
            </p>
          </article>
        ))}
      </div>
    </section>
  );
}
