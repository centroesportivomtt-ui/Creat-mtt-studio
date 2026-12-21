'use client';
import { CircleAlert } from 'lucide-react';
import SeloEstado from '@/componentes/SeloEstado';
import { useCallback, useEffect, useState } from 'react';
import { dataCurta, type LinkCliente } from '@/lib/cliente';
import { dataHora } from '@/lib/versao';

// Caderno: o que os clientes responderam pelos links de aprovação. Pedido de ajuste fica aqui até o dono resolver;
// só vira regra da casa se o dono reprovar a versão com o motivo dele.
export default function PedidosCliente() {
  const [lista, setLista] = useState<LinkCliente[] | null>(null);
  const [erro, setErro] = useState('');
  const carregar = useCallback(async () => {
    try {
      const r = await fetch('/api/motor/v1/clientes', { cache: 'no-store' });
      if (r.ok) setLista((await r.json()).respostas);
    } catch { /* próxima volta */ }
  }, []);
  useEffect(() => { carregar(); const t = setInterval(carregar, 20000); return () => clearInterval(t); }, [carregar]);
  if (lista === null) return <p className="pg-nota" aria-busy="true">Lendo as respostas…</p>;
  if (lista.length === 0) return <p className="pg-nota" data-teste="pedidos-cliente-vazio">Nenhum cliente respondeu ainda. O link sai do botão “Gerar o link”, no filme pronto.</p>;
  const abertos = lista.filter((l) => l.resposta === 'ajuste' && !l.tratado);
  return (
    <div data-teste="pedidos-cliente">
      {abertos.length > 0 && <p className="pg-nota"><strong>{abertos.length}</strong> {abertos.length > 1 ? 'pedidos de ajuste esperam' : 'pedido de ajuste espera'} você.</p>}
      <ul className="lista">
        {lista.map((l) => (
          <li key={l.id} className="pg-pedido" data-resposta={l.resposta}>
            <p className="pg-pedido__topo">
              <SeloEstado estado={l.resposta === 'aprovar' || l.tratado ? 'aprovado' : 'precisa'}
                texto={l.resposta === 'aprovar' ? 'Aprovou' : l.tratado ? 'Ajuste (resolvido)' : 'Pediu ajuste'} />
              <span className="pg-contador">{dataCurta(l.respondido)}</span>
            </p>
            {l.texto && <p className="pg-pedido__texto">“{l.texto}”</p>}
            <a className="pg-pedido__link" href={`/projetos/${l.projeto}`}>{l.projeto_nome || 'Abrir o projeto'}{l.criado ? ` · link de ${dataHora(l.criado)}` : ''}{l.nome ? ` · ${l.nome}` : ''}</a>
            {l.resposta === 'ajuste' && !l.tratado && (
              <button className="botao botao--sec" type="button" data-teste="pedido-tratar" onClick={async () => {
                setErro('');
                try {
                  const r = await fetch(`/api/motor/v1/clientes/${l.id}/tratar`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' });
                  if (!r.ok) setErro('Não deu para marcar. Tente de novo.'); else carregar();
                } catch { setErro('Sem conexão. Tente de novo.'); }
              }}>Marcar como resolvido</button>
            )}
          </li>
        ))}
      </ul>
      {erro && <p className="cartela cartela--pequena" role="alert"><CircleAlert aria-hidden="true" />{erro}</p>}
    </div>
  );
}
