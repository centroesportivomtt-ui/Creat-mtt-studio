'use client';
// Novo projeto (redesenho, seção 5.2): uma tela, sem rolar no celular. Nome, tipo (chips) e como editar (linhas com rádio);
// o botão âmbar fica fixo no rodapé e leva ao projeto já no estado Recebendo.
// O motor cria o projeto só com nome e tipo; o modo escolhido aqui segue como rascunho do pedido (sessionStorage
// `ec-pedido-<id>`, o mesmo que a página do projeto já lê), e o dono confirma junto com o pedido.
import { CircleAlert } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { MODOS, TIPOS_VIDEO } from '@/lib/estados';

const PRIMEIROS = ['auto', 'ultra', 'cinema'];
const semEmoji = (t: string) => t.replace(/^[^\p{L}\p{N}]+/u, '');

export default function NovoProjeto() {
  const router = useRouter();
  const [erro, setErro] = useState('');
  const [criando, setCriando] = useState(false);
  const [todosModos, setTodosModos] = useState(false);
  // antes de a página ficar pronta, o toque faria o envio comum do navegador (recarrega e perde o nome digitado)
  const [pronto, setPronto] = useState(false);
  useEffect(() => setPronto(true), []);

  async function criar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const nome = String(f.get('nome') ?? '').trim();
    const modo = String(f.get('modo') ?? 'auto');
    if (!nome) { setErro('Dê um nome ao vídeo (ex.: Kal em 3 lojas).'); return; }
    setCriando(true); setErro('');
    try {
      const r = await fetch('/api/motor/v1/projetos', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ nome, tipo_video: f.get('tipo') ?? 'auto' }),
      });
      const c = await r.json().catch(() => null);
      if (r.ok && c?.id) {
        if (modo !== 'auto') {
          try { sessionStorage.setItem(`ec-pedido-${c.id}`, JSON.stringify({ modo })); } catch { /* sem armazenamento: escolhe no pedido */ }
        }
        router.push(`/projetos/${c.id}`);
        return;
      }
      setErro(typeof c?.detail === 'string' ? c.detail : 'Não deu para criar agora. Tente de novo.');
    } catch {
      setErro('Sem conexão. Confira a internet e tente de novo.');
    }
    setCriando(false);
  }

  const modos = todosModos ? MODOS : MODOS.filter((m) => PRIMEIROS.includes(m.valor));
  return (
    <form className="pg-form" method="post" onSubmit={criar} noValidate data-pronto={pronto ? 'sim' : undefined}>
      <label className="campo">
        <span className="campo__rotulo">Nome do vídeo</span>
        <input className="campo" name="nome" maxLength={120} placeholder="Ex.: Kal em 3 lojas" autoComplete="off" required
          aria-invalid={erro ? true : undefined} aria-describedby={erro ? 'novo-erro' : undefined} />
      </label>
      <fieldset className="campo">
        <legend className="campo__rotulo">Tipo</legend>
        <div className="segmentos" role="radiogroup" aria-label="Tipo de vídeo">
          {TIPOS_VIDEO.map((t, i) => (
            <label className="pg-escolha" key={t.valor}>
              <input className="so-leitor" type="radio" name="tipo" value={t.valor} defaultChecked={i === 0} />
              <span className="chip">{t.rotulo}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="campo">
        <legend className="campo__rotulo">Como editar</legend>
        <ul className="lista pg-modos">
          {modos.map((m) => (
            <li key={m.valor}>
              <label className="linha">
                <span className="pg-radio linha__icone"><input type="radio" name="modo" value={m.valor} defaultChecked={m.valor === 'auto'} /><span /></span>
                <span className="linha__texto">
                  <span className="linha__titulo">{semEmoji(m.rotulo)}</span>
                  <span className="linha__apoio">{m.dica}</span>
                </span>
              </label>
            </li>
          ))}
        </ul>
        {!todosModos && (
          <button type="button" className="pg-mais" onClick={() => setTodosModos(true)} data-teste="novo-mais-modos">
            Ver os outros {MODOS.length - PRIMEIROS.length} modos
          </button>
        )}
      </fieldset>
      <div className="pg-fixo">
        {erro && (
          <p className="cartela cartela--pequena" id="novo-erro" role="alert"><CircleAlert aria-hidden="true" />{erro}</p>
        )}
        <button className="botao botao--vez botao--largo" type="submit" disabled={criando || !pronto}>{criando ? 'Criando…' : 'Criar e enviar os vídeos'}</button>
      </div>
    </form>
  );
}
