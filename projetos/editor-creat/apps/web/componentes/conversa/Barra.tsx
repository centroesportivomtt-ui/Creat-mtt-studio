'use client';
// A barra de comando, no polegar (onda 5, celular primeiro): UMA linha fixa [conversa] [próximo passo do projeto]. A caixa da
// conversa [Fale com a mesa…] [microfone · enviar · parar] fica recolhida no botão da conversa e só abre com o fio aberto, com
// texto no campo, gravando ou transcrevendo. Assim a barra fechada ocupa uma linha (antes eram três, ~300 px no iPhone).
// Gravando: ponto vermelho (o único status em vermelho Aba 71), tempo e uma onda simples. Depois, o texto cai no campo,
// editável: nada é enviado sem o toque.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { mmss, usd } from '@/lib/conversa';
import { irEntrar } from '@/lib/pendentes';
import { useGravador } from './Microfone';
import type { Conversa } from './useConversa';

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
// Enviar vira Parar no mesmo lugar assim que a mensagem sai: o segundo toque (dedo que pesa, toque duplo) não pode parar
// a resposta nem abrir o microfone. Por 1,2 s depois de enviar, esse botão não aceita toque.
const SEGURA_MS = 1200;
// 09/12: com o instante preso, um toque preenche a caixa (nunca envia)
export const SUGESTOES_PONTO = ['Tira esse trecho', 'Corta antes daqui', 'Zoom aqui', 'Troca a legenda daqui'];

// 16/12 (tela nova): `rotuloVersao` troca o id técnico da versão ("v12") pelo número que o dono vê ("V2") na etiqueta do
// instante preso. Sem ele (tela atual), fica como sempre foi.
export default function BarraConversa({ c, comando, rotuloVersao }: { c: Conversa; comando: ReactNode; rotuloVersao?: (id: string) => string }) {
  const { pid, texto, setTexto, nota, setNota } = c;
  const aoTexto = useCallback((t: string, conf: number) => {
    const atual = c.campoRef.current?.value ?? '';
    const junto = atual.trim() ? `${atual.trim()} ${t}` : t;
    setTexto(junto, 'audio');
    setNota(conf > 0 && conf < 0.55 ? { tom: 'info', texto: 'Confira o texto: pode ter palavra trocada. Corrija e toque em enviar.' } : { tom: 'info', texto: 'Confira e toque em enviar. Nada sai sem o seu toque.' });
  }, [c.campoRef, setTexto, setNota]);
  const g = useGravador(pid, aoTexto, setNota, useCallback(() => irEntrar(pid), [pid]));

  // o campo cresce até 5 linhas e depois rola por dentro
  useLayoutEffect(() => {
    const el = c.campoRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(132, Math.max(48, el.scrollHeight + 2))}px`;
  }, [texto, c.campoRef, c.aberta]);
  // a pergunta pendente abre a conversa no toque da pílula; responder do meu jeito leva o foco ao campo
  // "Responder do meu jeito" (e toda ação que pede texto): abre a conversa, abre a caixa e põe o foco no campo, depois de
  // a caixa existir na tela (recolhida, o campo ainda não está no DOM)
  useEffect(() => {
    if (!c.respondendo) return;
    c.abrir();
    const t = window.setTimeout(() => c.campoRef.current?.focus(), 40);
    return () => window.clearTimeout(t);
  }, [c.respondendo, c.abrir, c.campoRef]);

  const [segura, setSegura] = useState(false);
  const soltar = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => { if (soltar.current) clearTimeout(soltar.current); }, []);
  const enviar = useCallback(() => {
    setSegura(true);
    if (soltar.current) clearTimeout(soltar.current);
    soltar.current = setTimeout(() => setSegura(false), SEGURA_MS);
    void c.enviar();
  }, [c]);

  const espera = c.montado.espera;
  const rodando = Boolean(c.montado.rodando);
  const gravando = g.estado === 'gravando' || g.estado === 'pedindo';
  const temTexto = texto.trim().length > 0;
  const passou = texto.length - c.limite;
  const perto = texto.length >= c.limite - 200;

  const placeholder = c.respondendo ? 'Respondendo ao Nimbus…' : 'Fale com a mesa…';
  const notaVisivel = nota ?? (c.noTeto ? { tom: 'alerta' as const, texto: `Chegou no teto de hoje (${usd(c.estadoChave?.teto ?? 3)}). A conversa volta à meia-noite. A mesa e os botões continuam funcionando.` } : null);
  const carregando = !c.chave && !c.fio.inst;
  const ligada = !carregando && c.ligada;
  const peloDono = c.motivo === 'desligada_pelo_dono' || !c.motivo;
  // a caixa da conversa abre com o fio aberto, ou quando há algo nela que não pode sumir (texto, gravação, áudio indo)
  const expandida = ligada && (c.aberta || temTexto || gravando || g.ouvindo > 0 || Boolean(c.respondendo) || Boolean(c.marca));
  const nomeVersao = (id: string) => (rotuloVersao ? rotuloVersao(id) : id.toUpperCase());
  const instante = c.marca ? `${mmss(c.marca.t)} · ${nomeVersao(c.marca.versao)}` : '';
  const mostraSugestoes = Boolean(c.marca) && !gravando && (!temTexto || SUGESTOES_PONTO.includes(texto.trim()));
  const estado = carregando ? 'carregando' : !c.ligada ? 'desligada' : gravando ? 'gravando' : g.ouvindo ? 'transcrevendo' : rodando ? 'rodando' : 'pronta';
  const notaMostrada = nota ?? (expandida ? notaVisivel : null);

  return (
    <div className="conversa-barra" data-conversa data-teste="conversa-barra" data-estado={estado} data-expandida={expandida ? 'sim' : 'nao'}>
      {!carregando && !c.ligada && (peloDono ? (
        <button type="button" role="switch" aria-checked="false" className="conversa-barra__faixa conversa-barra__ligar" disabled={c.mudandoChave}
          onClick={() => void c.mudarChave(true)} data-teste="conversa-ligar">
          <span>Conversa desligada</span><b>{c.mudandoChave ? 'Ligando…' : 'Ligar'}</b>
        </button>
      ) : c.aberta && (
        <p className="conversa-barra__faixa" data-teste="conversa-servidor">A conversa está desligada no servidor.</p>
      ))}
      {ligada && espera && !c.aberta && (
        <button type="button" className="conversa-barra__pilula" onClick={c.abrir} data-teste="conversa-pilula">
          <span className="ponto-espera" aria-hidden="true" />Nimbus espera sua resposta · ver
        </button>
      )}
      {ligada && c.respondendo && (
        <p className="conversa-barra__nota" data-tom="info">
          Respondendo à pergunta do Nimbus.
          <button type="button" className="conversa-barra__link" onClick={() => c.setRespondendo(null)}>Mandar como mensagem nova</button>
        </p>
      )}
      {ligada && g.ouvindo > 0 && <p className="conversa-barra__nota" data-tom="info" role="status" data-teste="conversa-transcrevendo"><span className="girando" aria-hidden="true" />Radar · Ouvindo seu áudio…</p>}
      {notaMostrada && (
        <p className="conversa-barra__nota" data-tom={notaMostrada.tom} role="status" data-teste="conversa-nota">
          {notaMostrada.texto}
          {nota && !nota.fixa && <button type="button" className="conversa-barra__link" onClick={() => setNota(null)} aria-label="Fechar o aviso">ok</button>}
        </p>
      )}
      {expandida && perto && (
        <p className="conversa-barra__nota" id="conversa-contador" data-tom={passou > 0 ? 'alerta' : 'info'} role="status" data-teste="conversa-contador">
          {passou > 0
            ? `Passou de ${c.limite.toLocaleString('pt-BR')} letras: corte ${passou.toLocaleString('pt-BR')} para enviar. Nada é cortado sem você ver.`
            : `${texto.length.toLocaleString('pt-BR')} de ${c.limite.toLocaleString('pt-BR')} letras.`}
        </p>
      )}
      {expandida && c.marca && (
        <div className="conversa-barra__marca" data-teste="marca-presa">
          <span className="marca-tempo" id="conversa-marca">
            <span className="so-leitor">Comentário preso no instante </span>
            <span data-teste="marca-rotulo">{instante}</span>
            <button type="button" className="marca-tempo__soltar" data-teste="marca-soltar"
              // a etiqueta sai do DOM: o foco vai para o botão da conversa (nunca para o vazio)
              onClick={() => { c.setMarca(null); window.requestAnimationFrame(() => document.querySelector<HTMLElement>('[data-teste=conversa-abrir]')?.focus()); }}
              aria-label={`Soltar o instante ${mmss(c.marca.t)} da ${nomeVersao(c.marca.versao)}`}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg>
            </button>
          </span>
          {mostraSugestoes && (
            <div className="sugestoes-ponto" role="group" aria-label="Sugestões: o toque só preenche a mensagem" data-teste="marca-sugestoes">
              {SUGESTOES_PONTO.map((s) => (
                <button key={s} type="button" className="chip-alternar" aria-pressed={texto.trim() === s} data-teste="marca-sugestao"
                  onClick={() => { setTexto(s, 'texto'); c.campoRef.current?.focus({ preventScroll: true }); }}>{s}</button>
              ))}
            </div>
          )}
        </div>
      )}
      {expandida && (
        <div className="conversa-barra__linha" data-gravando={gravando ? 'sim' : undefined}>
          {gravando ? (
            <>
              <button type="button" className="conversa-barra__icone" onClick={g.cancelar} aria-label="Apagar a gravação" data-teste="conversa-cancelar-gravacao">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 7h14M10 7V4.5h4V7M7 7l1 13h8l1-13M10.5 11v5M13.5 11v5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
              </button>
              <div className="conversa-barra__gravando" role="status" data-teste="conversa-gravando">
                <span className="ponto-gravando" aria-hidden="true" />
                <span className="conversa-barra__tempo">{g.estado === 'pedindo' ? 'Abrindo o microfone…' : `Gravando ${fmt(g.seg)}`}</span>
                {g.estado === 'gravando' && <span className="onda" aria-hidden="true">{Array.from({ length: 12 }, (_, i) => <i key={i} style={{ transform: `scaleY(${0.2 + (g.niveis[g.niveis.length - 12 + i] ?? 0) * 0.8})` }} />)}</span>}
              </div>
              <button type="button" className="conversa-barra__icone conversa-barra__parar-gravacao" onClick={g.parar} aria-label="Parar de gravar" data-teste="conversa-parar-gravacao">
                <span className="quadrado" aria-hidden="true" />
              </button>
            </>
          ) : (
            <>
              <label htmlFor="conversa-campo" className="so-leitor">Mensagem para a mesa</label>
              <textarea id="conversa-campo" ref={c.campoRef} className="conversa-barra__campo" rows={1} lang="pt-BR"
                aria-describedby={[c.marca ? 'conversa-marca' : '', perto ? 'conversa-contador' : ''].filter(Boolean).join(' ') || undefined} aria-invalid={passou > 0 || undefined}
                placeholder={c.marca && !c.respondendo ? `O que mudar em ${mmss(c.marca.t)}?` : placeholder} value={texto} data-teste="conversa-campo"
                disabled={c.noTeto && !c.respondendo}
                // com o instante preso, o player continua na tela (o fio abre quando a mensagem sai)
                onFocus={() => { if (!c.aberta && !c.marca) c.abrir(); }}
                onChange={(e) => setTexto(e.target.value)}
                onKeyDown={(e) => {
                  // no computador, Enter manda e Shift+Enter quebra a linha; no celular, Enter sempre quebra a linha
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && window.matchMedia('(pointer: fine)').matches) { e.preventDefault(); enviar(); }
                }} />
              {temTexto ? (
                <button type="button" className="conversa-barra__icone conversa-barra__enviar" onClick={enviar} aria-label="Enviar" data-teste="conversa-enviar"
                  disabled={passou > 0}>
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V6M6 11.5L12 5.5l6 6" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
                </button>
              ) : rodando && c.aberta ? (
                <button type="button" className="conversa-barra__icone" onClick={() => { if (!segura) void c.pararTurno(); }} aria-label="Parar a resposta"
                  disabled={c.parando || segura} data-teste="conversa-parar-barra">
                  <span className="quadrado" aria-hidden="true" />
                </button>
              ) : (
                <button type="button" className="conversa-barra__icone" aria-label="Gravar áudio" data-teste="conversa-microfone" disabled={(c.noTeto && !c.respondendo) || segura}
                  onClick={() => { if (segura) return; c.abrir(); void g.iniciar(); }}>
                  <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
                </button>
              )}
            </>
          )}
        </div>
      )}
      <div className="barra-comando__linha">
        <button type="button" className="conversa-barra__icone conversa-barra__abrir" aria-expanded={c.aberta} aria-controls="fio"
          aria-label={c.aberta ? 'Fechar a conversa e ver o projeto' : espera ? 'Abrir a conversa: Nimbus espera sua resposta' : 'Abrir a conversa com a mesa'}
          title={c.aberta ? 'Fechar a conversa' : 'Conversa com a mesa'} data-teste="conversa-abrir"
          onClick={() => (c.aberta ? c.fechar() : c.abrir())}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 5.5h15v10h-8l-4.5 3.5v-3.5h-2.5z" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" /></svg>
          <span className="conversa-barra__abrir-texto" aria-hidden="true">{c.aberta ? 'Fechar' : 'Conversa'}</span>
          {(espera || c.saindo.some((m) => m.falhou)) && <span className="conversa-barra__selo" aria-hidden="true" />}
        </button>
        {comando}
      </div>
    </div>
  );
}
