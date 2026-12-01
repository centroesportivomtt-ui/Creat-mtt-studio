"""Visão com Gemini pelo Vertex (crédito do Google do dono): o editor passa a ENXERGAR o que tem em cada cena.

Pedido do Marcos (30/11): o corte tinha rosto sem nexo e nunca mostrava o produto que a fala citava. O catálogo só dizia «b-roll nota 3».
Aqui cada arquivo vira momentos com descrição do que aparece (quem, o que faz, objeto, produto, lugar), em janelas de 6 minutos,
com um quadro a cada ~6 s lido do que a ingestão já gravou (quadros_chave). O diretor usa essas descrições para cobrir a fala com a
imagem que mostra o que ela cita. Qualquer falha cai nos momentos heurísticos: a leitura nunca para por causa da visão."""
from __future__ import annotations

import base64
import json
import logging
import pathlib

from motor.cerebro.gemini_vertex import CerebroGemini
from motor.provedores.visao_claude import normalizar_saida
from motor.provedores.visao_local import momentos_heuristicos

log = logging.getLogger("motor.visao")
JANELA_S = 360.0          # um chamado por 6 minutos de arquivo
PASSO_S = 6.0             # um quadro a cada ~6 s
MAX_QUADROS = 60

INSTRUCAO = (
    "Você cataloga material bruto de vídeo para o editor da creat.MTT (estúdio de vídeo do Marcos, Bahia). Recebe quadros de UM arquivo, "
    "cada um precedido do seu tempo em segundos, e a transcrição do trecho. Devolva só JSON: {\"resumo\":\"1 frase\",\"pessoas\":\"quem aparece\","
    "\"camera\":\"estável/tremida/andando e plano\",\"serve_para\":\"uso no corte\",\"momentos\":[{\"t0\":s,\"t1\":s,\"tipo\":..,\"desc\":..,\"nota\":1-5,\"emocao\":\"\"}]}. "
    "momentos: de 2 a 8 s cada, em tempos do arquivo, cobrindo os acontecimentos DIFERENTES da janela (12 a 40 momentos). tipo em "
    "{fala_dono, fala_evento, broll, produto, ambiente, app_tela, impacto, emocao, outro}. desc: até 18 palavras, em português, dizendo "
    "QUEM aparece e o QUE faz e o que MOSTRA (objeto, produto, marca legível, máquina, comida, lugar): «Xande bebe shake no carro, copo Super Coffee na mão», "
    "«sachê da Bold sobre a bancada», «máquina articulada de academia, instrutor ao lado». Para quem fala, diga se fala PARA a câmera ou com outra pessoa. "
    "Pessoas da equipe (use o nome só se o aspecto bater): Marcos = barba grande e quadrada, cabelo curto crespo, camiseta branca com logo mtt; "
    "Xande (Alexandre) = faixa na cabeça, cachos, óculos de lente colorida, alargador na orelha, tatuagens; Ruan = cabelo ondulado grande. "
    "Terceiros sem nome (instrutores, clientes) descreva só pela função. nota 5 = imagem forte que o corte deve ter. Não descreva o que não está visível. "
    "EMOÇÃO (obrigatória em TODO momento, é o que o diretor usa para montar com vibe): campo emocao no formato «estado·energia N·detalhe», com "
    "estado em {alegria, humor, empolgação, orgulho, surpresa, tensão, seriedade, cansaço, anúncio, neutro}, energia de 1 (calma) a 5 (explosiva) e detalhe curto "
    "do que se VÊ e OUVE: sorriso aberto, riso, olha para a câmera, olha para o lado, gesto grande, sobrancelha levantada, fala acelerada, voz baixa, silêncio, "
    "grito, aplauso. Exemplos: «humor·energia 4·ri alto e olha para a câmera», «seriedade·energia 2·explica baixo, olhar fixo», «empolgação·energia 5·gesto grande e fala acelerada». "
    "Comece a emocao com «AUGE: » quando for o ponto mais forte do trecho (riso, virada, frase de impacto, gesto marcante, revelação), no máximo 1 a cada ~20 s."
)


class VisaoVertex:
    nome = "vertex"

    def __init__(self, cfg):
        self.g = CerebroGemini(cfg)
        self.ultimo_uso: dict | None = None

    def _janelas(self, quadros: list, dur: float):
        qs = sorted(quadros, key=lambda q: q[0])
        t = 0.0
        while t < dur + 1e-6:
            pick, ult = [], -1e9
            for tq, arq in qs:
                if t <= tq < t + JANELA_S and tq - ult >= PASSO_S - 0.5:
                    pick.append((tq, arq))
                    ult = tq
            if pick:
                yield t, min(t + JANELA_S, dur), pick[:MAX_QUADROS]
            t += JANELA_S

    def _chamar(self, t0: float, t1: float, pick: list, contexto: dict) -> dict | None:
        partes = []
        for tq, arq in pick:
            p = pathlib.Path(arq)
            if not p.is_file():
                continue
            partes.append(f"Quadro em {tq:.1f} s:")
            partes.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.standard_b64encode(p.read_bytes()).decode()}})
        if not partes:
            return None
        falas = [f" {s['s']:.1f}-{s['e']:.1f} {s['texto']}" for s in contexto["transcricao"]["segmentos"] if t0 - 1 <= s["e"] and s["s"] <= t1 + 1]
        partes.append(f"Janela {t0:.0f}-{t1:.0f} s de um arquivo de {contexto['midia']['duracao']:.0f} s. Falas do trecho:\n" + "\n".join(falas)[:6000])
        texto, uso = self.g._gerar(INSTRUCAO, partes, max_saida=12000, json_saida=True)
        for k in ("entrada", "saida", "custo_usd"):
            self.uso_total[k] = self.uso_total.get(k, 0) + (uso.get(k) or 0)
        self.uso_total["modelo"] = uso.get("modelo")
        try:
            from motor.cerebro.gemini_vertex import _json
            return json.loads(_json(texto))
        except (ValueError, KeyError):
            return None

    def descrever(self, folha_jpg, tempos, contexto: dict) -> dict | None:
        quadros = contexto.get("quadros") or []
        dur = float(contexto["midia"]["duracao"])
        self.uso_total = {}
        try:
            saidas = [x for x in (self._chamar(a, b, pick, contexto) for a, b, pick in self._janelas(quadros, dur)) if x]
        except Exception as e:  # noqa: BLE001 - a leitura nunca para por causa da visão
            log.warning("visão vertex falhou (%s); usando heurística local", e)
            return momentos_heuristicos(contexto)
        if not saidas:
            return momentos_heuristicos(contexto)
        self.ultimo_uso = {**self.uso_total, "cerebro": "vertex"}
        junto = {"resumo": saidas[0].get("resumo", ""), "pessoas": saidas[0].get("pessoas", ""), "camera": saidas[0].get("camera", ""),
                 "serve_para": saidas[0].get("serve_para", ""), "momentos": [m for x in saidas for m in x.get("momentos", []) if isinstance(m, dict)]}
        try:
            return normalizar_saida(junto, dur, "vertex")
        except (KeyError, ValueError, TypeError):
            return momentos_heuristicos(contexto)
