'use client';
// O envio na tela de sempre. O estado, a retomada e o registro moram em lib/useEnvio.ts (23/12), junto das telas do lápis.
import { useEffect, useRef, useState } from 'react';
import { bytesLegiveis } from '@/lib/estados';
import { useEnvio } from '@/lib/useEnvio';

function tempoLegivel(s: number): string {
  if (s < 60) return `${Math.max(1, Math.ceil(s))} s`;
  if (s < 3600) return `${Math.ceil(s / 60)} min`;
  const h = Math.floor(s / 3600);
  return `${h} h ${Math.ceil((s - h * 3600) / 60)} min`;
}

export default function Envio({ projeto, parteMB, aberto, aoConcluir, aoMudarAtivos, aoMudarInterrompidos }: {
  projeto: string; parteMB: number; aberto: boolean; aoConcluir: () => void;
  /** quantos envios ainda estão subindo: a barra de comando não deixa começar a edição no meio de um envio */
  aoMudarAtivos?: (n: number) => void;
  /** quantos envios pararam (interrompidos ao recarregar, pausados, com erro): fechar o envio perderia esses vídeos */
  aoMudarInterrompidos?: (n: number) => void;
}) {
  const { itens, interrompidos: interrompidosVisiveis, ativos, parados, juntar, pausar, continuar, cancelar, esquecer } = useEnvio(projeto, parteMB, aoConcluir);
  const [arrastando, setArrastando] = useState(false);
  const entrada = useRef<HTMLInputElement>(null);
  useEffect(() => { aoMudarAtivos?.(ativos); }, [ativos, aoMudarAtivos]);
  useEffect(() => () => aoMudarAtivos?.(0), [aoMudarAtivos]);
  useEffect(() => { aoMudarInterrompidos?.(parados); }, [parados, aoMudarInterrompidos]);
  useEffect(() => () => aoMudarInterrompidos?.(0), [aoMudarInterrompidos]);

  const [aviso, setAviso] = useState('');
  // Entre tocar em "Escolher" e o seletor devolver os vídeos, o iPhone prepara/baixa cada um (do app Dropbox ou da
  // galeria) e a página fica parada: sem este aviso parece que "o botão não vai para lugar nenhum".
  const [esperandoSeletor, setEsperandoSeletor] = useState(false);
  useEffect(() => {
    const el = entrada.current;
    if (!el) return;
    const cancelou = () => setEsperandoSeletor(false);
    el.addEventListener('cancel', cancelou);
    return () => el.removeEventListener('cancel', cancelou);
  }, []);
  // Safari antigo não avisa quando a pessoa cancela: o aviso some sozinho em 3 min
  useEffect(() => {
    if (!esperandoSeletor) return;
    const t = window.setTimeout(() => setEsperandoSeletor(false), 180_000);
    return () => window.clearTimeout(t);
  }, [esperandoSeletor]);
  const escolher = (lista: FileList | null) => {
    setEsperandoSeletor(false);
    const arquivos = lista ? Array.from(lista) : [];
    // o seletor do iPhone com arquivos do app Dropbox pode voltar VAZIO (ele precisa baixar os vídeos antes e às vezes desiste)
    setAviso(arquivos.length ? '' : 'Nenhum arquivo chegou do seletor. Vídeos do app Dropbox: o celular baixa tudo antes de entregar, '
      + 'e com vídeo grande isso pode falhar. Mais rápido: cole aqui embaixo o link do Dropbox (da pasta ou dos vídeos).');
    juntar(arquivos);
    if (entrada.current) entrada.current.value = '';
  };

  const escolherDeNovo = () => { if (aberto) entrada.current?.click(); };

  const temAtivo = ativos > 0 || itens.some((i) => i.estado === 'erro' && i.retentavel);

  return (
    <div>
      <div
        className="soltar"
        data-arrastando={arrastando}
        onDragOver={(e) => { e.preventDefault(); if (aberto) setArrastando(true); }}
        onDragLeave={() => setArrastando(false)}
        onDrop={(e) => { e.preventDefault(); setArrastando(false); if (aberto) escolher(e.dataTransfer.files); }}
      >
        {/* No celular não existe arrastar: lá o gesto é escolher os vídeos da galeria (o título some e o botão vem primeiro). */}
        <p className="soltar__grande so-mouse">Solte o material aqui</p>
        <label className="botao botao--secundario" aria-disabled={!aberto}>
          <span className="so-mouse">Escolher arquivos</span><span className="so-toque">Escolher vídeos</span>
          <input ref={entrada} id="entrada-arquivo" className="so-leitor" type="file" multiple disabled={!aberto}
            accept="video/*,audio/*,image/*,.mov,.mp4,.mts,.m4a,.wav,.zip,.pdf"
            onClick={() => setEsperandoSeletor(true)}
            onChange={(e) => escolher(e.currentTarget.files)} data-teste="entrada-arquivo" />
        </label>
        <p className="aviso">Vídeos de vários GB. Se a rede cair, continua sozinho de onde parou.</p>
        {esperandoSeletor && (
          <p className="aviso" role="status" data-teste="envio-esperando">
            Escolheu? Se o celular mostrar &quot;Preparando&quot; ou &quot;Baixando&quot;, espere nesta tela: ele está pegando os vídeos
            (do app Dropbox pode levar alguns minutos). O envio começa sozinho.
          </p>
        )}
        {!aberto && <p className="aviso">O envio foi fechado: este projeto já está sendo editado.</p>}
        {aviso && <p className="erro" role="alert" data-teste="envio-aviso">{aviso}</p>}
        <p className="aviso">No Dropbox ou no Drive? Cole o link logo abaixo (pasta também vale): o servidor baixa direto.</p>
      </div>

      {interrompidosVisiveis.length > 0 && (
        <ul className="envios" aria-label="Envios interrompidos">
          {interrompidosVisiveis.map((p) => (
            <li className="envio" key={p.id} data-estado="pausado" data-pendente={p.nome} data-tipo={p.tipo}>
              <div className="envio__linha">
                <span className="envio__nome">{p.nome}</span>
                <span className="envio__num">{p.fracao !== null ? `${Math.floor(p.fracao * 100)}%` : '…'}</span>
              </div>
              <div className="barra" role="progressbar" aria-label={`Envio interrompido de ${p.nome}`} aria-valuemin={0} aria-valuemax={100}
                aria-valuenow={p.fracao !== null ? Math.floor(p.fracao * 100) : undefined}>
                <i style={{ transform: `scaleX(${p.fracao ?? 0})` }} />
              </div>
              <div className="envio__linha">
                <p className="envio__info">Parou quando a página fechou. Escolha o mesmo arquivo: continua de onde parou.</p>
                {aberto && <button type="button" className="botao botao--fantasma botao--pequeno" data-teste="envio-escolher-de-novo" onClick={escolherDeNovo}>Escolher</button>}
                <button type="button" className="botao botao--fantasma botao--pequeno" data-teste="envio-esquecer" onClick={() => esquecer(p.id)}>Cancelar</button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {itens.length > 0 && (
        <>
          {temAtivo && (
            <p className="aviso" role="status" data-teste="envio-pode-bloquear">Pode bloquear a tela: se cair, continua sozinho de onde parou.</p>
          )}
          <ul className="envios" aria-label="Envios" aria-live="polite">
            {itens.map((i) => {
              const fracao = i.tamanho ? Math.min(1, i.enviados / i.tamanho) : 0;
              const pct = Math.floor(fracao * 100);
              const falta = i.velocidade > 0 && i.estado === 'enviando' ? Math.max(0, (i.tamanho - i.enviados) / i.velocidade) : null;
              const andamento = `${bytesLegiveis(i.enviados)} de ${bytesLegiveis(i.tamanho)}`
                + `${i.velocidade && i.estado === 'enviando' ? ` · ${bytesLegiveis(i.velocidade)}/s` : ''}`
                + `${falta !== null ? ` · faltam ~${tempoLegivel(falta)}` : ''}`;
              const parado = i.estado === 'pausado' || i.estado === 'erro';
              return (
                <li className="envio" key={i.chave} data-envio={i.nome} data-estado={i.estado}
                  data-progresso={fracao.toFixed(4)} data-retomado-de={i.retomadoDe !== null && i.tamanho ? (i.retomadoDe / i.tamanho).toFixed(4) : undefined}>
                  <div className="envio__linha">
                    <span className="envio__nome">{i.nome}</span>
                    <span className="envio__num">{pct}%</span>
                  </div>
                  <div className="barra" role="progressbar" aria-label={`Envio de ${i.nome}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
                    <i style={{ transform: `scaleX(${fracao})` }} />
                  </div>
                  <div className="envio__linha">
                    <span className="envio__info" data-teste="envio-andamento">
                      {i.mensagem || andamento}
                      {i.retomadoDe !== null && i.estado === 'enviando' && !i.mensagem ? ` · retomado de ${Math.floor((i.retomadoDe / i.tamanho) * 100)}%` : ''}
                    </span>
                    {i.estado === 'enviando' && <button type="button" className="botao botao--fantasma botao--pequeno" onClick={() => pausar(i.chave)}>Pausar</button>}
                    {parado && (i.upload || i.controle || i.registrar) && <button type="button" className="botao botao--fantasma botao--pequeno" onClick={() => continuar(i.chave)}>Continuar</button>}
                    {i.estado !== 'concluido' && !i.registrar && (
                      <button type="button" className="botao botao--fantasma botao--pequeno" data-teste="envio-cancelar"
                        aria-label={`Cancelar o envio de ${i.nome}`} onClick={() => cancelar(i.chave)}>Cancelar</button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
