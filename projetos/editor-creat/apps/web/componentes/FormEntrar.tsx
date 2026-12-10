'use client';
// Entrar: usuário e senha. O botão só fica âmbar quando os dois campos estão preenchidos (antes disso, cinza com a dica
// embaixo). Ele continua tocável: o preenchimento automático do celular às vezes não avisa a página, e o toque confere.
import { CircleAlert, Eye, EyeOff } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { voltaSegura } from '@/lib/volta';

export default function FormEntrar({ volta = '/projetos' }: { volta?: string }) {
  const [erro, setErro] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [mostrar, setMostrar] = useState(false);   // digitar às cegas é o erro mais comum no celular
  const [cheio, setCheio] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  // Antes de o JavaScript da página carregar (4G lento), tocar em Entrar faria o envio comum do navegador, com a senha no
  // endereço. O botão só acende depois de a página estar pronta; e o form é POST, para nunca pôr a senha na URL.
  const [pronto, setPronto] = useState(false);
  const conferir = () => {
    const f = form.current;
    if (!f) return;
    const d = new FormData(f);
    setCheio(Boolean(String(d.get('usuario') ?? '').trim() && String(d.get('senha') ?? '')));
  };
  useEffect(() => {
    setPronto(true);
    conferir();
    // preenchimento automático que chega depois da pintura
    const t = window.setTimeout(conferir, 600);
    return () => window.clearTimeout(t);
  }, []);

  async function entrar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const dados = new FormData(e.currentTarget);
    const usuario = String(dados.get('usuario') ?? '').trim();
    const senha = String(dados.get('senha') ?? '');
    if (!usuario || !senha) { setErro('Preencha usuário e senha.'); return; }
    setEnviando(true); setErro('');
    try {
      const r = await fetch('/api/entrar', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ usuario, senha }) });
      if (r.ok) { window.location.assign(voltaSegura(volta)); return; }
      const c = await r.json().catch(() => null);
      setErro(c?.erro ?? 'Não deu para entrar agora. Tente de novo.');
    } catch {
      setErro('Sem conexão com o site. Confira a internet e tente de novo.');
    }
    setEnviando(false);
  }

  const apagado = !cheio || enviando;
  return (
    <form ref={form} className="pg-entrar__form" method="post" onSubmit={entrar} onInput={conferir} noValidate data-pronto={pronto ? 'sim' : undefined}>
      <div className="campo">
        <label className="campo__rotulo" htmlFor="campo-usuario">Usuário</label>
        <input className="campo" id="campo-usuario" name="usuario" type="text" autoComplete="username" autoCapitalize="words"
          placeholder="Marcos Creat" required data-teste="campo-usuario" />
      </div>
      <div className="campo">
        <label className="campo__rotulo" htmlFor="campo-senha">Senha</label>
        <span className="pg-senha">
          <input className="campo" id="campo-senha" name="senha" type={mostrar ? 'text' : 'password'} autoComplete="current-password" required
            autoCapitalize="off" autoCorrect="off" spellCheck={false}
            aria-invalid={erro ? true : undefined} aria-describedby={erro ? 'erro-senha' : undefined} />
          <button type="button" className="pg-senha__olho" aria-pressed={mostrar} aria-label="Mostrar a senha"
            data-teste="mostrar-senha" onClick={() => setMostrar((m) => !m)}>
            {mostrar ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
          </button>
        </span>
      </div>
      {erro && (
        <p className="erro cartela cartela--pequena" id="erro-senha" role="alert"><CircleAlert aria-hidden="true" />{erro}</p>
      )}
      <button className={`botao botao--largo${apagado ? '' : ' botao--vez'}`} type="submit" disabled={!pronto || enviando}
        aria-disabled={apagado || undefined} aria-describedby={!cheio ? 'entrar-dica' : undefined}>
        {enviando ? 'Conferindo…' : 'Entrar'}
      </button>
      {!cheio && <p className="pg-dica" id="entrar-dica">Preencha usuário e senha.</p>}
    </form>
  );
}
