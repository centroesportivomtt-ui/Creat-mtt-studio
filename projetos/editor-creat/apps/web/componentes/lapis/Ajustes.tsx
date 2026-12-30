'use client';
// A folha de ajustes (tela Filmes) e a folha dos avisos no celular, que a tela Editando também abre.
import { useRouter } from 'next/navigation';
import { useRef, useState } from 'react';
import { depoisDeFechar } from '@/lib/camada';
import { limparAparelho } from '@/lib/pendentes';
import { aplicarTema, lerTema, type Tema } from '@/lib/tema';
import { useAvisos, type EstadoAvisos } from '@/lib/useAvisos';
import Folha from './Folha';
import { Linha, Trio } from './Pecas';
import './pedir.css';

const TEMAS: [Tema, string][] = [['auto', 'Automática'], ['claro', 'Clara'], ['escuro', 'Escura']];

/** O que dizer quando este celular não tem como avisar (null: tem). */
export const semAviso = (e: EstadoAvisos): string | null => (e === 'negado' ? 'Os avisos estão bloqueados. Libere em Notificações, nos ajustes do celular.'
  : e === 'sem-suporte' ? 'Este navegador não recebe avisos.' : e === 'indisponivel' ? 'Os avisos estão fora do ar agora.' : null);

/** Os 2 passos do iPhone: lá, só o aplicativo da Tela de Início recebe aviso. */
export function PassosIphone() {
  return (
    <ol className="lp-lista" data-teste="passos-iphone">
      <li><b>1.</b> Toque em Compartilhar e escolha «Adicionar à Tela de Início».</li>
      <li><b>2.</b> Abra o editor por esse ícone e ligue os avisos lá.</li>
    </ol>
  );
}

function Avisos({ usuario }: { usuario?: string }) {
  const { estado, ligar, desligar, recado } = useAvisos(usuario);
  const sem = semAviso(estado);
  const ligado = estado === 'ligado' || estado === 'desligando';
  return (
    <>
      <p>{estado === 'conferindo' ? 'Conferindo…' : sem ?? (estado === 'instalar' ? 'No iPhone, os avisos chegam pelo aplicativo na Tela de Início.'
        : ligado ? 'Este celular avisa quando um filme fica pronto e quando o editor precisa de você.' : 'O celular avisa quando um filme fica pronto e quando o editor precisa de você.')}</p>
      {estado === 'instalar' && <PassosIphone />}
      {(ligado || estado === 'desligado' || estado === 'ligando') && (
        <button type="button" className={`lp-botao${ligado ? '' : ' lp-botao--vez'}`} disabled={estado === 'ligando' || estado === 'desligando'} onClick={() => void (ligado ? desligar() : ligar())} data-teste="avisos-chave">
          {estado === 'ligando' ? 'Ligando' : estado === 'desligando' ? 'Desligando' : ligado ? 'Desligar os avisos' : 'Ligar os avisos'}
        </button>
      )}
      {recado?.tom === 'erro' && <p className="lp-dizer" role="alert">{recado.texto}</p>}
    </>
  );
}

export default function Ajustes({ aberta, aoFechar, usuario, alerta }: { aberta: boolean; aoFechar: () => void; usuario?: string; /** o servidor ou a cópia de segurança falhou */ alerta?: boolean }) {
  const router = useRouter();
  // fecha antes de ir: estas páginas são de fora das telas do lápis, e a folha que some junto com a tela puxaria de volta para Filmes
  const ir = (destino: string) => () => { aoFechar(); depoisDeFechar(() => router.push(destino)); };
  const [tema, setTema] = useState<Tema>('auto');
  const [avisos, setAvisos] = useState(false);
  const [saindo, setSaindo] = useState(false);
  const sair = useRef<HTMLFormElement>(null);
  const [lido, setLido] = useState(false);
  if (aberta && !lido) { setLido(true); setTema(lerTema()); }          // o tema mora no aparelho: lido na hora de abrir
  return (
    <>
      <Folha aberta={aberta} aoFechar={aoFechar} titulo="Ajustes" teste="folha-ajustes">
        <div className="lp-grupo"><h3>Aparência</h3><Trio nome="Aparência" opcoes={TEMAS} valor={tema} aoMudar={(t) => { aplicarTema(t); setTema(t); }} /></div>
        <div className="lp-grupo">
          <h3>A equipe</h3>
          <Linha rotulo="Ferramentas" aoTocar={ir('/ferramentas')} />
          <Linha rotulo="Filtros e legendas" aoTocar={ir('/acervo')} />
          <Linha rotulo="Trilhas e efeitos" aoTocar={ir('/biblioteca')} />
          <Linha rotulo="Caderno de regras" aoTocar={ir('/caderno')} />
          <Linha rotulo="Novidades" aoTocar={ir('/atualizacoes')} />
        </div>
        <div className="lp-grupo">
          <h3>A conta</h3>
          <Linha rotulo="Filmes guardados" aoTocar={ir('/projetos?guardados=1')} />
          <Linha rotulo="Clientes e logos" aoTocar={ir('/clientes')} />
          <Linha rotulo="Gastos do mês" aoTocar={ir('/gastos')} />
          <Linha rotulo="Avisos no celular" aoTocar={() => { aoFechar(); setAvisos(true); }} />
          <Linha rotulo="Sistema e cérebro" valor={alerta ? 'Veja o que houve' : undefined} aoTocar={ir('/sistema')} />
          {/* antes de sair, o aparelho esquece o que ele escreveu e gravou; depois o formulário segue normal */}
          <form ref={sair} action="/api/sair" method="post">
            <Linha rotulo={saindo ? 'Saindo' : 'Sair'} aoTocar={() => { if (saindo) return; setSaindo(true); void limparAparelho().finally(() => sair.current?.submit()); }} />
          </form>
        </div>
      </Folha>
      <Folha aberta={avisos} aoFechar={() => setAvisos(false)} titulo="Avisos no celular" teste="folha-avisos"><Avisos usuario={usuario} /></Folha>
    </>
  );
}
