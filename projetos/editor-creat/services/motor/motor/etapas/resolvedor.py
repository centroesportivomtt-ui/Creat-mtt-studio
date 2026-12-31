"""Resolvedor (frente B): direção (ids do catálogo) -> EDL de montagem (edl.schema.json). Sem LLM, determinístico.

ARQUITETURA.md §4.4. Reaproveita as regras do V2 de 17/11 (edl_fala.py / voz_build.py): folga na entrada e na saída,
aperto de pausas acima de ~0,28 s mantendo 0,10 s de cada lado, encaixe por energia quando a série existe,
fala em vel_fala (atempo), blocos começando na batida da trilha, legenda só com palavra dita e confirmada.
"""
from __future__ import annotations

import logging
import os

import difflib
import hashlib
import json
import math
import re

from motor import movimento as MV
from motor import musica as MU
from motor.etapas import audio_vales as AV
from motor.etapas import camadas as CAM
from motor.etapas import cobertura_livre as COBL
from motor.etapas import entrada_em_cena as ENTRA
from motor.etapas import cor as COR
from motor.etapas import fala_limpa as FL
from motor.etapas import linguagens as LING
from motor.etapas import produto_falado as PF
from motor.etapas import sem_fala as SF
from motor.etapas import sons_reais as SONS
from motor import marca as MARCA
from motor import itens_pedido as PA_ITENS
from motor.etapas.montagem import formatos as FMT
from motor.etapas.montagem.comum import interp_kf
from motor.etapas.catalogo import EQUIPE, norm, tokens

log = logging.getLogger("motor.resolvedor")

LETRA = "a-zà-öø-ÿ"


Y_ATRAS = 0.30          # título atrás da pessoa começa mais alto (a cabeça passa na frente da parte de baixo das letras)
DESFOQUE_FUNDO = 0.7    # "fundo_desfocado" do bloco: lente bem aberta, sem virar borrão de vidro
DESTAQUE_PESSOA = 0.6   # "destaque_pessoa" do bloco: fundo ~1/5 de ponto mais escuro e com menos cor
PELE_TRATADA = 0.5      # regra do dono ("pele tratada"): sempre nos planos de fala, sutil (textura fina -27%)
LENTO_FOLGA = 0.95      # câmera lenta verdadeira: fps_fonte * vel >= fps_saída * 0,95 (59,94 fps faz 0,5x em 30; 120 faz 0,25x)
# formato tipografia cinética (referência estudada em 01/12: docs/referencias/formato-tipografia-cinetica-chamadegui.md)
TESE_DUR = 2.2          # "tese" do bloco: cartão tipográfico de tela cheia nos últimos 2,2 s do bloco
TESE_CURTA = 1.4        # ... encurtado quando cobriria o fim da fala sem 0,4 s de respiro depois dela
TESE_RESPIRO = 0.4
PB_DUR = 1.6            # "pb" do bloco: P&B nos últimos 1,6 s da última fala (só o texto fica em cor)
MOLDURA_DUR = 2.4       # "moldura" do bloco: o primeiro plano de fala entra em moldura de cartão
# janela da moldura alta o bastante para a legenda cinética (y 0,62, palavras de depois da chave abaixo dela) ficar
# inteira sobre o vídeo: no padrão do kit (y 0,20 a 0,70) a última palavra caía no creme, branco sobre creme (print de 01/12)
# 01/12 (revisão visual): a janela chega perto das bordas, como a referência (86% da largura), e segue alta até y 0,80
MARGEM_FIM_FONTE = 0.05       # 09/12: o plano termina um quadro e meio antes do fim da gravação (a conferência tolera 0,05 s)
PLANO_MAX_CINETICO = 3.8      # 01/12: no estilo cinético nenhum plano de fala passa disto sem corte de reenquadre
PLANO_ALVO_CINETICO = 2.8
MOLDURA_JANELA = {"x": 0.07, "y": 0.14, "w": 0.86, "h": 0.66}
# formato "podcast dentro do cinema" (referência estudada em 01/12: docs/referencias/formato-cinema-podcast-deepstory.md)
PLANO_MAX_CINEMA = 5.0        # estilo cinema: ritmo de cinema, plano de fala de 3 a 5 s (nada do corte de 2,8 s do cinético)
PLANO_ALVO_CINEMA = 4.0       # plano de fala mais longo que 5 s vira partes de ~4 s sobre a mesma fala
PUSH_CINEMA = 1.06            # push-in lento ao longo do plano de fala (1,00 -> 1,06), no lugar do 1,02 padrão
PUSH_FUNDO_CENA = 1.04        # 01/12 (pessoa dentro da cena): o fundo empurra um pouco menos que a pessoa (paralaxe leve)
FUNDO_CENA_MARGEM = 0.15      # começa 0,15 s dentro do momento (o momento costuma nascer num corte de cena)
CHAVE_CINEMA_INTERVALO = 3.0  # frase-chave dourada no máximo a cada 3 s: estímulo novo a cada 3 a 4 s, sem virar ouro em toda página
CHIP_SERIE_FOLGA = 0.15       # o chip de série sai da frente do chip de nome (mesmo canto) com esta folga de cada lado
CHIP_SERIE_MIN = 1.5          # pedaço do chip de série menor que isto (entre dois chips de nome) não entra
CHIP_SERIE_EMENDA = 1.0       # blocos com a mesma série separados por até 1 s (transição entre blocos): o chip fica, não sai e volta
TESE_PASSO = 0.45       # partes da tese entram a cada 0,45 s no máximo: a frase fica inteira e parada mais tempo
SOBREPOE_MAX = 0.5      # 01/12: voz sobreposta até isto é separada (a de trás anda); mais que isto é defeito do layout: recusa
# formato "problema que é dom" (referência estudada em 01/12: docs/referencias/formato-criativo-demais-guilhermeleal.md):
# um recurso tipográfico por frase. Cartões de tela cheia no começo do bloco, em série; palavras por cima da cena a partir
# da 1a fala do bloco; mosaico na saída. Durações dentro do que o kit pede (cartão de número 0,6 a 1,2 s).
TIPO_DUR = {"numero": 0.9, "relogio": 1.2, "contorno": 1.1, "palavra_tela": 1.2, "cores": 1.3}
TIPO_MODELO = {"numero": "cartao_numero", "relogio": "cartao_relogio", "contorno": "palavra_contorno", "palavra_tela": "palavra_tela",
               "cores": "palavra_cores"}
TIPO_TELA_CHEIA = ("numero", "relogio", "contorno")     # nessa ordem, colados, a partir do corte de entrada do bloco
TIPO_SOBRE_CENA = ("palavra_tela", "cores")             # nessa ordem, a partir da 1a fala do bloco
TIPO_MIN = 0.6          # peça que não cabe com pelo menos 0,6 s no bloco fica de fora (aviso)
TIPO_Y_CHIP = 0.56      # palavra por cima da cena sobe com chip no ar (placa do chip encostada em y 1480, topo ~1300)
PIXELADO_DUR = 0.5      # "pixelado" na saída do bloco: mosaico 4 -> 80 px em 0,25 s até o corte e volta
PIXELADO_TINTA = 0.6
# minimapa da rota (formato "vida em jogo", 01/12): chip no canto de cima à direita da zona segura (x 624 a 944, y 301 a 425)
MAPA_SOME = ("cartao_tipo", "cartao_numero", "cartao_relogio", "palavra_contorno")   # cartões opacos de tela cheia: o mapa sai
MAPA_X = 624            # borda esquerda do chip do minimapa (minimapa.js: W - 120 - 16 - 320)
MAPA_TEXTO_X = 130      # rotulo do texto_tela: x 60 + respiros, ponto e vão (~70 px) antes do título
MAPA_LETRA = 22.5       # px por letra do título do rotulo (Inter 900 30 px em caixa alta, conta folgada)
MAPA_FOLGA = 0.15       # o mapa sai da frente do texto_tela longo com esta folga de cada lado
MAPA_MIN = 1.0          # pedaço de mapa menor que isto não entra (entrar 0,3 s + sair 0,2 s precisa de ar no meio)
MAPA_EMENDA = 1.0       # blocos com a mesma rota separados por até 1 s (transição entre blocos): um mapa só, sem sair e entrar
# palavras compridas que não carregam a frase: nunca viram a palavra-chave gigante da legenda cinética
FRACAS_CINETICA = {norm(x) for x in ("porque", "quando", "também", "depois", "estava", "estavam", "estamos", "aquele", "aquela", "aquilo",
                                     "aqueles", "aquelas", "outros", "outras", "alguma", "alguns", "algumas", "nenhum", "nenhuma", "enquanto",
                                     "através", "embora", "dentro", "porquê", "vocês", "tinham", "seriam", "fazendo", "falando", "falar",
                                     "coisas", "pessoal", "mesmos", "apenas", "sempre", "nesse", "nessa", "desse", "dessa", "daquele",
                                     "daquela", "naquele", "naquela", "comigo", "conosco", "contigo", "assim", "estão", "esteve", "tipo")}


def vel_minima(fps_fonte: float | None, fps_saida: float) -> float:
    """Menor velocidade sem quadro inventado (pedido do dono: câmera lenta só de verdade). Abaixo disso cada quadro da
    fonte se repete ou vira mistura de dois e a imagem "engasga". Fonte sem fps conhecido não tem lenta (1,0)."""
    if not fps_fonte or fps_fonte <= 0:
        return 1.0
    return round(min(1.0, fps_saida * LENTO_FOLGA / float(fps_fonte)), 4)


def _br(x: float, casas: int = 2) -> str:
    """Número com vírgula para os avisos que o dono lê."""
    return f"{x:.{casas}f}".replace(".", ",")


def cena_de_hoje(edl: dict | None) -> bool:
    """23/12: a abertura, a piada e o corte do trecho morto valem para a direção recém-escrita. O EDL que nasce com elas leva a marca, e é
    por ela (não pela direção) que o ajuste, a troca de música e a correção sabem se a versão anterior já era assim: a de antes sai igual."""
    return bool(((edl or {}).get("origem") or {}).get("cena_hoje"))


class ErroResolucao(Exception):
    """A direção cita algo que não existe ou não foi encontrado na transcrição. .problemas vai para o cérebro corrigir."""

    def __init__(self, problemas: list[str]):
        super().__init__("; ".join(problemas[:8]))
        self.problemas = problemas


# ---------------- palavras ----------------
# Nomes e siglas da casa: a legenda os mantém mesmo quando o reconhecimento de voz duvida (nome próprio quase nunca passa de 0,5).
NOMES_DA_CASA = {"xande", "ruan", "marcos", "alexandre", "drako", "kal", "ctmtt", "ct", "mtt", "creat", "cre", "t", "e", "super", "black",
                 "valente", "coite", "riachao", "jacuipe", "plex", "elite", "cimeria", "christian"}


# 30/11 (dono, soletrado por ele: C-I-M-E-R-I-A-N): a marca de equipamentos é Cimerian. O ASR e o ditado dele escrevem de outros jeitos.
# A internet não traz a marca (3 buscas, 30/11): vale a grafia do dono.
ORTOGRAFIA_DA_CASA = {"cimeria": "Cimerian", "cimerians": "Cimerian", "cimerianos": "Cimerian", "sumerian": "Cimerian",
                      "sumerians": "Cimerian", "sumeria": "Cimerian", "cimerian": "Cimerian"}


try:                                   # bloco 1: a lista versionada (memoria/termos/casa.json) soma às fixas acima
    from motor.etapas import termos as _termos
    NOMES_DA_CASA |= _termos.nomes()
    ORTOGRAFIA_DA_CASA.update({k: v for k, v in _termos.ortografia().items() if k not in ORTOGRAFIA_DA_CASA})
except Exception:  # noqa: BLE001 - lista ilegível: ficam as fixas
    pass


def ortografia_da_casa(txt: str) -> str:
    """Corrige só a palavra inteira (sem pontuação ao redor mudar): «Cimerian,» -> «Sumerian,»."""
    m = re.match(r"^(\W*)(.*?)(\W*)$", str(txt), re.S)
    if not m:
        return txt
    pre, miolo, pos = m.groups()
    certo = ORTOGRAFIA_DA_CASA.get(norm(miolo))
    return f"{pre}{certo}{pos}" if certo else txt


def desmentidas(palavras: list[str]) -> set[int]:
    """09/12: índices das palavras em que a vizinha desmente a troca da casa ("Juan Carlos", "civilização suméria"). Nelas a
    legenda e o texto da peça não aplicam o vocabulário do dono nem a ortografia fixa (a transcrição já tinha a grafia certa)."""
    try:
        from motor.etapas import termos as T
        exc = T.excecoes()
        if not exc:
            return set()
        fs = [T.fichas(w) for w in palavras]
    except Exception:  # noqa: BLE001 - sem a lista, vale a troca de sempre
        return set()
    fora = set()
    for i, f in enumerate(fs):
        if len(f) != 1 or f[0] not in exc:
            continue
        antes, depois = exc[f[0]]
        ant = fs[i - 1][-1] if i > 0 and fs[i - 1] else None
        prox = fs[i + 1][0] if i + 1 < len(fs) and fs[i + 1] else None
        if (ant is not None and ant in antes) or (prox is not None and prox in depois):
            fora.add(i)
    return fora


def apoio_fora_da_cena(p: dict, voz: list[dict]) -> bool:
    """16/12 (onda 9): no diálogo ("varias"), o som direto do apoio `p` com certeza NÃO é o diálogo da cena, decidido só pelo EDL com
    a mesma conta de `qa.voz_externa.cena_do_som_direto`: nenhuma fala toca junto com o plano (>= CRUZA_S), ou todas as que tocam
    são da MESMA câmera e o trecho do som direto fica a mais de CENA_GAP_S de cada uma (outra cena). Fala de outra câmera tocando
    junto: a cena só se decide com a sincronia medida na conferência (False: não decide aqui)."""
    from motor.etapas.qa import cobertura_sintonia as COB
    from motor.etapas.qa import fala_cortada as FC
    from motor.etapas.qa import voz_externa as VE
    vel = float(p.get("vel", 1.0) or 1.0)
    ps0 = float(p["s0"])
    ps1 = ps0 + (float(p["t1"]) - float(p["t0"])) * vel
    juntas = [v for v in voz or [] if min(float(p["t1"]), float(v["t1"])) - max(float(p["t0"]), float(v["t0"])) >= VE.CRUZA_S]
    for v in juntas:
        if COB._base(v["fonte"]) != COB._base(p["fonte"]):
            return False
        if max(0.0, ps0 - FC.fim_na_fonte(v), float(v["s0"]) - ps1) <= VE.CENA_GAP_S:
            return False
    return True


def palavras_do_arquivo(analise: dict) -> list[list]:
    out = []
    for s in analise["transcricao"]["segmentos"]:
        pal = s.get("palavras") or []
        if not pal and s.get("texto"):
            ws = s["texto"].split()
            passo = (s["e"] - s["s"]) / max(1, len(ws))
            pal = [[s["s"] + i * passo, s["s"] + (i + 1) * passo, w, s.get("conf") or 0.6] for i, w in enumerate(ws)]
        for p in pal:
            txt = str(p[2]).strip()
            if not txt:
                continue
            if out and txt[0] in ".@" and not str(p[2]).startswith(" "):      # 'CREIT' + '.MTT' = uma palavra só
                out[-1] = [out[-1][0], float(p[1]), out[-1][2] + txt, min(out[-1][3], float(p[3]))]
            else:
                out.append([float(p[0]), float(p[1]), txt, float(p[3])])
    out.sort(key=lambda p: p[0])
    return out


def _tokens_com_indice(pal: list[list], i0: int, i1: int):
    toks, idx = [], []
    for i in range(i0, i1):
        for t in tokens(pal[i][2]):
            toks.append(t)
            idx.append(i)
    return toks, idx


def _melhor(toks: list[str], alvo: list[str], ini: int = 0, fim_ref: bool = False):
    """Janela de toks mais parecida com alvo. Devolve (posição inicial, razão). Empate: a mais cedo."""
    n = len(alvo)
    if n == 0 or len(toks) < 1:
        return None, 0.0
    alvo_s = " ".join(alvo)
    melhor, razao = None, 0.0
    for j in range(ini, max(ini + 1, len(toks) - n + 1)):
        for m in {n - 1, n, n + 1}:
            if m <= 0 or j + m > len(toks):
                continue
            r = difflib.SequenceMatcher(None, " ".join(toks[j:j + m]), alvo_s).ratio()
            if r > razao + 1e-9:
                melhor, razao = (j, m), r
    return melhor, razao


# ---------------- correções ----------------
def aplicar_vocabulario(texto: str, vocabulario: list[dict]) -> str:
    for v in vocabulario:
        texto = re.sub(rf"(?<![{LETRA}]){re.escape(v['de'])}(?![{LETRA}])", v["para"], texto, flags=re.I)
    return texto


def aplicar_corrigir(pal: list[list], pares: list[dict]) -> list[list]:
    """pal = [[s, e, texto, conf], ...] (cópia). Substitui sequências inteiras de palavras; corrigido vale conf 1."""
    pal = [list(p) for p in pal]
    for par in pares or []:
        de, para = tokens(par["de"]), par["para"].split()
        if not de or not para:
            continue
        i = 0
        while i <= len(pal) - len(de):
            if [norm(pal[i + k][2]).replace(" ", "") for k in range(len(de))] == [d for d in de]:
                s, e = pal[i][0], pal[i + len(de) - 1][1]
                passo = (e - s) / len(para)
                novas = [[s + k * passo, s + (k + 1) * passo, w, 1.0] for k, w in enumerate(para)]
                pal[i:i + len(de)] = novas
                i += len(para)
            else:
                i += 1
    return pal


def _forca_da_pontuacao(w) -> int:
    """22/12: o que a pontuação no fim da palavra transcrita diz à legenda: 2 = fim de frase, 1 = vírgula (respiro), 0 = nada."""
    t = re.sub(r"[\s\"'”’)\]]+$", "", str(w or ""))
    return 2 if re.search(r"[.!?…]$", t) else 1 if re.search(r"[,;:]$", t) else 0


def _limpa(w: str) -> str:
    if re.fullmatch(r"\W*R\$\W*", w or "", flags=re.I):          # 21/12: «R$» fica «R$» (a legenda mostrava «R 39,99»)
        return "R$"
    m = re.fullmatch(r"\W*R\$\s?(\d[\d.,]*\d|\d)\W*", w or "", flags=re.I)
    if m:
        return "R$ " + m.group(1)
    # 22/12: o sinal que faz parte do número fica («50%» virava «50» na legenda, «2ª unidade» virava «2 unidade»)
    m = re.search(r"(?<=\d)([%ºª°²³])\W*$", w or "")
    return re.sub(rf"^[^{LETRA}0-9@#½¼¾]+|[^{LETRA}0-9½¼¾]+$", "", w, flags=re.I) + (m.group(1) if m else "")


# ---------------- resolvedor ----------------
def _silabas_db(serie, passo: float) -> float:
    """Desvio (dB) do envelope menos a média móvel de 0,5 s, sem os buracos da série (-90). Fala: >= 4-5 dB; ar-condicionado,
    freezer e música de fundo estável: ~1-2 dB."""
    import numpy as np
    x = np.asarray(serie, dtype=float)
    x = x[x > -89]
    k = max(3, int(round(0.5 / max(passo, 1e-3))))
    if len(x) < 2 * k:
        return 0.0
    media = np.convolve(x, np.ones(k) / k, mode="valid")
    return float(np.std(x[k // 2:k // 2 + len(media)] - media))


def _palavras_da_peca(v: dict, resolvidas: dict) -> list[list]:
    """Palavras dentro da peça de voz `v` (meio da palavra em [s0, s1)), de todas as falas que ela leva (junção), sem repetir."""
    out, vistas = [], set()
    chaves = v.get("chaves") or [v["chave"]]
    for ch in chaves:
        desta = [p for p in resolvidas[ch]["palavras"] if v["s0"] <= (p[0] + p[1]) / 2 < v["s1"]
                 and (round(p[0], 3), round(p[1], 3)) not in vistas]
        vistas.update((round(p[0], 3), round(p[1], 3)) for p in desta)
        out += desta
    if len(chaves) > 1:
        out.sort(key=lambda p: p[0])
    return out


# ---------------- âncora na palavra (16/12, releitura, onda 4)
# Contrato de 16/12: texto de tela, apoio/b-roll (inclusive o zoom de impacto, efeito punch), efeito sonoro pontual e palavra em
# tela levam `na_palavra`, as palavras exatas da fala em que entram (como o de/ate da fala). O resolvedor os põe no início da
# palavra - 0,1 s pelo tempo da transcrição levado ao filme. Por que: a posição padrão do bloco errava a palavra de 1,6 a 15 s
# (academia v14) e o k-ésimo rótulo chegava a nascer depois do fim do bloco (4 camadas negativas nos 108 EDLs do ar).
TIPOS_ANCORA = TIPO_TELA_CHEIA + TIPO_SOBRE_CENA        # palavra em tela: número, relógio, contorno, palavra na tela, cores


NOMES_DE_AJUSTE = frozenset(("vermelho", "vermelha", "creme", "preto", "preta", "branco", "branca", "azul", "amarelo", "amarela", "verde",
                             "laranja", "roxo", "rosa", "dourado", "dourada", "cinza", "cor", "cores", "marca", "destaque", "true",
                             "false", "none", "null", "sim", "auto", "padrao"))


def nome_de_ajuste(texto, falas) -> bool:
    """21/12 (Super Kal do açougue: a palavra «vermelho» grande na tela): o diretor pôs o NOME da cor no campo que é o texto da
    palavra. Nome de cor ou de ajuste sozinho só vai para a tela quando alguém fala isso no filme."""
    from motor.etapas.qa.legenda_palavras import fichas
    fs = fichas(texto)
    if not fs or not (all(f in NOMES_DE_AJUSTE for f in fs) or re.fullmatch(r"#[0-9a-fA-F]{3,8}", str(texto).strip())):
        return False
    ditas = {w for t in falas or [] for w in fichas(t)}
    return not all(f in ditas for f in fs)


def item_texto_tela(x) -> tuple[str, str | None]:
    """Item de texto_tela: string (contrato antigo, sem âncora) ou {texto, na_palavra} (16/12)."""
    if isinstance(x, dict):
        return str(x.get("texto") or ""), (str(x["na_palavra"]).strip() or None) if x.get("na_palavra") else None
    return str(x), None


def tem_ancora(d: dict) -> bool:
    """A direção já fala o contrato de 16/12 (alguma âncora em qualquer lugar): então toda âncora que falta é erro."""
    for b in d.get("blocos") or []:
        if any(item_texto_tela(x)[1] for x in b.get("texto_tela") or []):
            return True
        if any(cb.get("na_palavra") for cb in b.get("cobertura") or []) or any(s.get("na_palavra") for s in b.get("sons") or []):
            return True
        if isinstance(b.get("na_palavra"), dict) and any(b["na_palavra"].values()):
            return True
    return False


def ancoras_que_faltam(d: dict) -> list[str]:
    """Os grafismos do contrato de 16/12 sem `na_palavra`, em frase para o diretor corrigir. Bloco sem fala e filme sem fala
    não precisam (não há palavra onde ancorar)."""
    out = []
    for b in d.get("blocos") or []:
        if not b.get("falas"):
            continue
        bid = b.get("id")
        for x in b.get("texto_tela") or []:
            txt, na = item_texto_tela(x)
            if not na:
                out.append(f"bloco {bid}: texto de tela «{txt}» sem na_palavra (escreva {{\"texto\": \"{txt}\", \"na_palavra\": "
                           "\"as palavras exatas da fala em que ele entra\"}, copiadas do catálogo como no de/ate da fala)")
        com_som = {s.get("m") for s in b.get("sons") or [] if s.get("papel") == "pontual" and s.get("na_palavra")}
        for cb in b.get("cobertura") or []:
            if cb.get("sobre") and not cb.get("na_palavra") and cb.get("m") not in com_som:
                o_que = "zoom de impacto (punch)" if cb.get("efeito") == "punch" else "apoio"
                out.append(f"bloco {bid}: {o_que} {cb.get('m')} sobre {cb['sobre']} sem na_palavra (as palavras exatas da fala em que a "
                           "imagem entra)")
        # 22/12 (açougue): o efeito sonoro sem na_palavra NÃO derruba a direção: ele cai no ataque da imagem do `m` dele e, sem imagem,
        # sai com aviso (sons_reais.py). Uma direção de US$ 0,74 foi descartada só por isto.
        ancs = b.get("na_palavra") if isinstance(b.get("na_palavra"), dict) else {}
        for k in TIPOS_ANCORA:
            if b.get(k) and not ancs.get(k):
                out.append(f"bloco {bid}: {k} sem âncora (escreva \"na_palavra\": {{\"{k}\": \"as palavras exatas da fala\"}} no bloco)")
    return out


# 22/12 (p_484280532a v5): muda quando o resolvedor passa a encaixar o que antes perdia. A direção já paga de um filme que barrou por
# isso é encaixada de novo, de graça, antes de qualquer conserto ou diretor (direcao._reencaixar); uma vez por régua.
# 22/12 (v10 do mesmo filme): a régua nova é a do TEMPO do efeito (o texto na palavra dele, a janela no trecho em que algo acontece)
# 23/12 (açougue v15 a v18): a imagem de apoio guardada é perguntada de novo à prateleira e o texto que perde palavra sai bem formado
# 23/12 (retorno da produção sobre o v23): capa nítida, piada com preparo, apoio que sai com a palavra, nome só no produto certo
# 23/12 (noite, contra o filme feito à mão): apoio em vídeo da coisa certa, câmera viva, título em tempos, piada que dá tempo de ler, fecho de 3 s
# 23/12 (revisão quadro a quadro): boca e trecho certos, fala limpa, texto que é dito, cama de som constante
# 23/12 (depois de no ar): a piada chega sem enrolar (preparo_piada)
ENCAIXE = "2026-12-30-legenda-e-telas-do-pedido"


class Resolvedor:
    # 16/12 (onda 5): padrões de classe para quem monta o resolvedor sem o __init__ (testes e ferramentas com __new__): sem
    # linguagem, tudo como antes
    contrato5 = False
    sem_diretor, fala_hoje, fala_antes = False, False, None
    ling: dict | None = None
    _ctx_bloco: str | None = None
    _cam_ultimo: dict | None = None
    _cam_i = 0
    acervo: dict | None = None                               # 16/12 (onda 5b): {tipo: [itens da biblioteca]}; None = lê do servidor
    _direcao_entrada: dict | None = None
    _dono_disse: list | None = None                          # 22/12: [pedido, nome do projeto] para a régua do texto de tela

    def __init__(self, direcao: dict, catalogo: dict, analises: dict, modelo: dict, trilhas: list[dict] | None = None,
                 vocabulario: list[dict] | None = None, energias: dict | None = None, projeto: str | None = None,
                 ambiente: str | None = None, vozes: str | None = None, movimentos: dict | None = None,
                 ouvinte=None, marca_existe=None, cliente: str | None = None, ouvido=None, nomes_confirmados=None,
                 pedido: dict | None = None, nome_projeto: str | None = None, perfil: dict | None = None, marcas_cadastradas=None,
                 formato=None, trilha_do_dono: bool = False, exigir_ancora: bool | None = None,
                 contrato_linguagem: bool | None = None, acervo: dict | None = None, musica_anterior: dict | None = None,
                 manter_musica: bool | None = None, cena_hoje: bool | None = None, sem_diretor: bool = False,
                 fala_hoje: bool | None = None, fala_antes: dict | None = None):
        # 22/12 (batida: 77 s no mesmo corredor): o produto falado que APARECE num momento sem fala de outro vídeo do projeto vira
        # cobertura muda na palavra (produto_falado.cenas_do_material). A direção de quem chamou fica como veio; sem cena, é a mesma.
        entrada, self._apoio_cena = direcao, []
        try:
            direcao, self._apoio_cena = PF.cenas_do_material(direcao, catalogo, analises)
        except Exception:  # noqa: BLE001 - o apoio de cena nunca derruba a resolução
            direcao = entrada
        self.d, self.cat, self.an, self.m = direcao, catalogo, analises, modelo
        # 16/12 (onda 5b): o acervo de filtros de cor e texturas que pode entrar ({"lut": [...], "textura": [...]}, fichas de
        # biblioteca.acervo_valido). None = o resolvedor lê da biblioteca do servidor só se a direção ou a linguagem pedir
        self.acervo = acervo
        self._direcao_entrada = entrada                      # 16/12 (fechamento da 5b): onde o padrão do acervo fica gravado
        # 16/12 (onda 4): quem chama com a direção recém-escrita pelo diretor passa exigir_ancora=True (grafismo sem âncora é
        # erro devolvido ao diretor e ao crítico; direcao._resolver_uma(nova=True)). Fechamento da onda (achado do revisor): o
        # padrão era "decide pela direção" (uma âncora bastava para o modo estrito), e isso travava o ajuste direto do dono
        # numa direção guardada: «tira o som» deixava sem âncora a cobertura que a herdava do som e o resolvedor recusava um
        # ajuste que funcionava. Agora o padrão (None/False) é aviso: direção guardada nunca é recusada por âncora.
        self.exigir_ancora = bool(exigir_ancora)
        self.cena_hoje = self.exigir_ancora if cena_hoje is None else bool(cena_hoje)      # 23/12: ver `cena_de_hoje`
        self.sem_diretor = bool(sem_diretor)              # 23/12: direção guardada encaixada de novo, ninguém reescreve o trecho (fala_limpa)
        # 23/12: a limpeza da fala tem régua própria (`cena_hoje` já saiu em filme feito antes dela); `fala_antes`: ver fala_limpa.do_filme
        self.fala_hoje, self.fala_antes = self.cena_hoje and fala_hoje is not False, fala_antes
        self._ancoras: list[dict] = []
        self._pal_filme_memo: tuple | None = None
        # 15/12 (onda 2, música; pedido da frente de música): o cliente para o livro de uso das trilhas e se a trilha foi
        # escolhida pelo dono pelo nome (troca de música na tela: fica mesmo se tocou nos últimos filmes do cliente)
        self.cliente = cliente
        self.trilha_do_dono = bool(trilha_do_dono)
        # 22/12: a música da versão de onde este filme veio (edl.trilha), e se a do livro do projeto vale na falta dela
        self.musica_anterior = musica_anterior if isinstance(musica_anterior, dict) else None
        self.manter_musica = (not exigir_ancora) if manter_musica is None else bool(manter_musica)
        from motor import acervo_musicas as _AM
        self._natal = _AM.fala_de_natal((pedido or {}).get("texto"), *((pedido or {}).get("obrigatorio") or []))
        # 22/12: o que o dono escreveu (pedido e ajustes) e o nome do projeto valem como fonte do texto de tela (`_so_o_dito`)
        self._dono_disse = [pedido or {}, str(nome_projeto or "")]
        # 09/12 (teste no ar): nome da equipe que o dono citou no pedido (quem chama passa); vale como confirmação para o chip
        self.nomes_confirmados = {str(n).upper() for n in (nomes_confirmados or ())}
        # corte no vale (01/12): ouvido(chave do áudio da fonte) -> envelope da conferência (audio_vales.ouvido). Sem ele, o corte
        # é o de sempre (palavra do Whisper + série de energia da análise) e a montagem.cortes conserta depois.
        self.ouvido = ouvido
        self._env_memo: dict = {}
        self._vales = {"ajustados": 0, "estendidos": 0, "coladas": 0, "juncoes": 0}
        # tom de sala (onda 4, D45): ouvinte(arquivo_id, s0, s1) -> trechos de voz contínua, a régua física da conferência
        self.ouvinte = ouvinte
        self._tom_info: dict | None = None
        self.mov = movimentos or {}                         # arquivo -> série de motor/movimento.py (opcional)
        # 15/12 (releitura, item 11): o formato é campo do pedido (9:16, 4:5, 1:1, 16:9). Até aqui era 1080x1920 fixo e «Manter
        # 4:5» virava só aviso. Ordem: `formato` de quem chama (o pedido vivo mais novo, pedido.formato_da_peca), senão o do
        # formulário do pedido, senão 9:16. Fora da tabela também cai no 9:16 (nunca um tamanho que a montagem não conhece).
        self.formato = FMT.dimensoes(formato if FMT.normalizar(formato) else (pedido or {}).get("formato"))
        self.razao = FMT.razao(self.formato["w"], self.formato["h"])
        self._amp: dict[str, float] = {}                    # clipe -> maior ampliação usada (aviso no fim)
        self._mom_usados = {cb["m"] for b in direcao.get("blocos", []) for cb in b.get("cobertura", [])}
        self.vozes = vozes if vozes in ("uma", "varias") else None
        self.ambiente = ambiente if ambiente in COR.LOOKS else None      # pedido do dono (ex.: academia) vence a medição
        self.trilhas = trilhas or []
        self.voc = vocabulario or []
        self.energias = energias or {}
        self.projeto = projeto or catalogo.get("projeto", "p")
        self.clipe = {c["id"]: c for c in catalogo["clipes"]}
        self.fala = {f["id"]: (c, f) for c in catalogo["clipes"] for f in c["falas"]}
        self.mom = {m["id"]: (c, m) for c in catalogo["clipes"] for m in c["momentos"]}
        self._clipes_de_apoio(direcao)
        self._clipes_de_cena(direcao)
        self._pal = {}
        self.problemas: list[str] = []
        self.avisos: list[str] = list(getattr(self, "_apoio_recusado", None) or [])
        self._usadas_por: dict[str, str] = {}             # repetição -> id do ditado que o diretor escolheu
        self.r = modelo["ritmo"]
        self._chaves_logo: dict[str, str] = {}               # 09/12: slug -> logo.svg (o fecho usa o vetor)
        # 15/12 (releitura, C1; decisão do dono): de quem é a peça. Gancho, fecho, chip, destaque da legenda e cor saem do
        # PERFIL da peça, não do modelo de vídeo: em peça de cliente a creat.MTT não aparece (nem logo, nem @, nem
        # "// creat.MTT", nem chip ou cargo da casa) e o fecho leva a logo VETORIAL do cliente ou nenhuma. Quem chama passa
        # o pedido e o nome do projeto quando tem; sem eles, vale o cliente do pedido e o que a direção põe na tela.
        self.perfil = perfil or MARCA.perfil_da_peca(cliente=cliente, pedido=pedido, nome_projeto=nome_projeto, direcao=direcao,
                                                     existe=marca_existe, cadastradas=marcas_cadastradas)
        if self.perfil.get("dona") == MARCA.CLIENTE:
            self.m = MARCA.aplicar_no_modelo(modelo, self.perfil)
            if isinstance(direcao.get("fecho"), dict) and direcao["fecho"].get("logo_cliente") is not None:
                # a logo do cliente é a PROTAGONISTA do fecho (props.logo); logo_cliente faria o kit pôr a creat embaixo
                self.d = {**direcao, "fecho": {k: v for k, v in direcao["fecho"].items() if k != "logo_cliente"}}
        elif marca_existe is not None:                       # logo do cliente pelo código (onda 4, D48)
            self.d = _com_logo_cliente(direcao, cliente, marca_existe, self.avisos, self._chaves_logo)
        # 16/12 (onda 5, «cada filme com a sua cara»): a LINGUAGEM da direção (motor/etapas/linguagens.py). Só liga quando a direção
        # declara `linguagem` ou quem chama pede (contrato_linguagem=True: direção recém-escrita). Direção guardada sem o campo
        # re-resolve como foi entregue (zoom alternado, push 1,02 e fecho do modelo, exatamente como antes).
        self.ling, av_ling = LING.da_direcao(self.d, forcar=contrato_linguagem, modelo=self.m.get("id"), modo=self.m.get("modo"))
        self.avisos.extend(av_ling)
        self.contrato5 = self.ling is not None
        # 31/12: apresentação musical (etapas/show.py): o que o diretor marcou como fala é letra de música, e o som do filme é o do show
        self.show = None
        self._pedido_fecho = " ".join(str(x) for k in ("texto", "obrigatorio", "proibido", "_ajustes_do_dono") for x in (
            [(pedido or {}).get(k)] if not isinstance((pedido or {}).get(k), (list, tuple)) else (pedido or {})[k]) if x)
        if (self.cena_hoje or (musica_anterior or {}).get("show")) and not self.trilha_do_dono:
            from motor.etapas import show as SHOW
            ant = musica_anterior if isinstance(musica_anterior, dict) and musica_anterior.get("chave") else None
            self.show = SHOW.achar(self.cat, pedido) if ant is None or ant.get("show") else None      # conserto e ajuste mantêm o som que o filme já tinha
            if self.show and not SHOW.cabe(self):
                self.show = None
                self.avisos.append("show ao vivo: nenhum clipe com som tem uma passagem contínua que sirva; o filme segue com música do banco")
            if self.show:
                if any(b.get("falas") for b in self.d.get("blocos") or []):
                    self.avisos.append("show ao vivo: as falas marcadas pela direção são letra da música e não viram legenda")
                self.d = {**self.d, "sem_fala": True, "blocos": [{**b, "falas": []} for b in self.d.get("blocos") or []]}
        self._cam_i = 0                                     # posição na curva de câmera da linguagem
        self._cam_ultimo: dict | None = None                # último plano de fala {clipe, kf}: corte do mesmo take não salta
        self._ctx_bloco: str | None = None                  # bloco do plano em montagem (cor por bloco)
        if self.contrato5:
            self._aplicar_linguagem()

    # --- linguagem (16/12, onda 5)
    def _cliente(self) -> bool:
        return (self.perfil or {}).get("dona") == MARCA.CLIENTE

    def _aplicar_linguagem(self) -> None:
        """Cópia do modelo e da direção com a linguagem aplicada (nenhum arquivo muda). Tudo o que a direção pediu fora da
        linguagem vira aviso e cai no padrão dela; nada quebra.
        - transição de cada bloco: do banco da linguagem (só o que existe no motor), nunca igual à do bloco anterior;
        - legenda: família (= modelo do kit), cor da palavra-chave e peso;
        - gancho, cor dos grafismos, música (volume e ducking) e fecho (logo, só texto ou nenhum; no máximo 2 s)."""
        from motor.etapas.montagem import gl as GL
        lg, m = self.ling, json.loads(json.dumps(self.m))
        d = json.loads(json.dumps(self.d))
        trans = dict(m.get("transicoes") or {})
        sem_modo = set()                                     # transição que o modo de edição tirou (o pedido do dono vence)
        if m.get("modo"):
            sem_modo = {k for k in ("whip", "mascara", "aba71", "impacto", "match", "flash", "fade", "chicote", "zoom_blur", "luma",
                                    "pixelize", "glitch", "pessoa") if k not in trans}

        def existe(t: str) -> bool:
            if t in sem_modo:
                return False
            if t in trans:
                return bool(trans[t])
            try:
                return GL.existe(t)
            except Exception:  # noqa: BLE001 - índice do gl-transitions ilegível: o shader não entra
                return False
        todas = LING.transicoes_validas(lg, existe, cliente=self._cliente())
        sem_recorte = [t for t in todas if t != "pessoa"] or [LING.CORTE_SECO]
        anterior = None
        for b, prox in zip(d.get("blocos") or [], [*(d.get("blocos") or [])[1:], None]):
            # 23/12: o recorte da pessoa revela a cena por trás da silhueta. Com a MESMA pessoa dos dois lados ela aparecia duas vezes na tela
            banco = sem_recorte if self.cena_hoje and not self._troca_de_pessoa(b, prox) else todas
            if self.cena_hoje and self._mesma_pessoa(b, prox):
                # 30/12 (prova real: a testa flutuando ao lado do rosto e o rosto partido em dois, na `luma`): a transição que recorta ou funde as
                # duas imagens rasga o rosto quando quem fala é a mesma pessoa dos dois lados. Ali só entra a que borra, clareia ou corta
                banco = [t for t in banco if t in LING.LIMPAS_NO_ROSTO] or [LING.CORTE_SECO]
            t, av = LING.escolher_transicao(b.get("saida"), banco, anterior, f"bloco {b.get('id')}")
            if av and b.get("saida") in todas and b.get("saida") not in banco:
                av = f"bloco {b.get('id')}: transição «{b['saida']}» rasgaria o rosto entre dois planos da mesma pessoa; entrou «{t}»"
            if av:
                self.avisos.append(av)
            if t not in trans and t != LING.CORTE_SECO:      # shader do gl-transitions curado pela linguagem
                trans[t] = {"fx": "gl", "nome": t, "dur": GL.dur_padrao(t), "sfx": "whip"}
                self.avisos.append(f"bloco {b.get('id')}: transição «{t}» é shader do gl-transitions (sem GL na hospedagem vira dissolve)")
            b["saida"] = t
            anterior = t
            look = b.get("cor")
            if look is not None and not LING.cor_valida(look, lg, lambda x: x in COR.LOOKS):
                self.avisos.append(f"bloco {b.get('id')}: cor «{look}» fora da linguagem; ficou a da linguagem ({lg['cor']['padrao']})")
                b.pop("cor", None)
            cam = b.get("camera")
            if cam is not None and cam not in LING.CAMERAS:
                self.avisos.append(f"bloco {b.get('id')}: câmera «{cam}» não existe ({', '.join(LING.CAMERAS)}); vale a curva da linguagem")
                b.pop("camera", None)
            n_txt = len(b.get("texto_tela") or [])
            if n_txt > int((lg.get("densidade") or {}).get("texto_por_bloco", 9)):
                self.avisos.append(f"bloco {b.get('id')}: {n_txt} textos de tela passam da densidade da linguagem "
                                   f"({lg['densidade']['texto_por_bloco']} por bloco)")
            for fd in b.get("falas") or []:
                if fd.get("camera") is not None and fd["camera"] not in LING.CAMERAS:
                    self.avisos.append(f"fala {fd.get('id')}: câmera «{fd['camera']}» não existe; vale a curva da linguagem")
                    fd.pop("camera", None)
        m["transicoes"] = trans
        if "fx_pico" in lg and isinstance((m.get("intensidade") or {}).get("5"), dict) and not m.get("modo"):
            m["intensidade"]["5"]["fx"] = lg["fx_pico"]      # efeito de pico da linguagem (sóbria: nenhum); o modo do dono vence
        estilo, av = LING.legenda_estilo(lg, d.get("legenda_estilo"), d.get("estilo"))
        self.avisos.extend(av)
        self._leg_estilo = estilo
        if estilo["estilo"] == "padrao":
            d.pop("estilo", None)
        else:
            d["estilo"] = estilo["estilo"]
        g = lg.get("gancho") or {}
        m["gancho"] = {**(m.get("gancho") or {}), **{k: v for k, v in g.items() if k in ("modelo", "y")},
                       "_modo": g.get("modo"), "_cantos": g.get("cantos")}
        ganho, duck, av = LING.musica(lg, d.get("trilha"), self._anuncio())
        self.avisos.extend(av)
        mt = dict(m.get("trilha") or {})
        if not m.get("modo") or (d.get("trilha") or {}).get("volume_db") is not None:
            mt["ganho_db"] = ganho                           # o modo do pedido (dono) vence a linguagem; a direção vence os dois
        if not m.get("modo") or (d.get("trilha") or {}).get("ducking_db") is not None:
            mt["ducking"] = duck
        m["trilha"] = mt
        tipo, modelo_fecho, dur, av = LING.fecho(lg, d.get("fecho"))
        if tipo == "nenhum" and self._cliente() and str(self.perfil.get("logo") or "").lower().endswith((".svg", ".pdf")):
            # 22/12 (batida de loja do Super Kal, filme 1: a direção fechou «nenhum» e o filme do cliente saiu sem a logo dele).
            # Peça de CLIENTE com a logo em vetor cadastrada fecha com ela animada: é a assinatura do anúncio
            tipo, modelo_fecho, dur, av = LING.fecho(lg, {**(d.get("fecho") or {}), "tipo": "logo"})
            av = list(av) + ["fecho: a direção pediu nenhum, mas peça de cliente com logo cadastrada fecha com a logo animada do cliente"]
        elif tipo == "nenhum" and self.cena_hoje and (self.show or SF.ativo(self.d)) and not self._dono_sem_fecho():
            # 31/12 (praia e cantor: os dois perderam a primeira montagem nisto): «nenhum» quer dizer «o convite está na fala», e aqui não há fala
            tipo, modelo_fecho, dur, av = LING.fecho(lg, {**(d.get("fecho") or {}), "tipo": "logo"})
            av = list(av) + ["fecho: a direção pediu nenhum, mas filme sem fala não tem quem faça o convite; fecha com a logo animada"]
        self.avisos.extend(av)
        self._fecho_tipo = tipo
        if tipo == "logo" and self._vende():
            dur = LING.FECHO_VENDE_S                         # 23/12: 1,8 s deixava o convite 1,2 s no ar; o aprovado pelo dono fecha em 3,2 s
        m["fecho"] = {**(m.get("fecho") or {}), "modelo": modelo_fecho, "dur": dur}
        if tipo == "nenhum":
            self.avisos.append("fecho: nenhum (decisão da direção); o convite tem de estar na fala do fim")
        self.m, self.d = m, d

    def _dono_sem_arroba(self) -> bool:
        """O dono pediu o filme sem o @? A mesma leitura do pedido que a conferência usa (motor/pedido.py)."""
        from motor import pedido as PED
        return bool(next(i[1] for i in PED.ITENS if i[0] == "sem_arroba").search(PED._n(self._pedido_fecho)))

    def _dono_sem_fecho(self) -> bool:
        p = self._pedido_fecho
        return bool(re.search(r"\b(?:sem|nenhuma?|tir\w+|remov\w+|retir\w+|n[aã]o\s+(?:\w+\s+)?(?:coloc\w+|coloqu\w+|p[oõ]e\w*|ponha|bot\w+|quero|precisa|us\w+))\s+(?:de\s+)?"
                              r"(?:(?:a|o|as|os|uma?|nenhuma?|essa?|minha|nossa)\s+)*(?:logo\w*|fecho|assinatura|encerramento|arroba|@|(?:cart[aã]o|tela)\s+(?:final|do fim))", p, re.I))

    def _cor_grafismo(self) -> str:
        """Cor dos grafismos de texto: a do perfil em peça de cliente, senão a da linguagem."""
        if self._cliente() and self.perfil.get("cor") in ("vermelho", "ambar"):
            return self.perfil["cor"]
        return (self.ling or {}).get("cor_grafismo") or "ambar"

    def _y(self, y: float) -> float:
        """15/12 (item 11): altura de texto pensada no 9:16 -> a mesma posição relativa na zona segura do formato da peça.
        No 9:16 devolve o mesmo número (nenhum filme vertical muda)."""
        return FMT.y_no_formato(y, self.formato["w"], self.formato["h"])

    def chave_logo_cliente(self, slug: str) -> str:
        """Chave que o fecho e a conferência usam: o SVG da marca quando existe (ou foi gerado), senão o PNG (antes de 09/12)."""
        return self._chaves_logo.get(slug) or f"marcas/{slug}/logo.png"

    def pal(self, cid: str) -> list[list]:
        if cid not in self._pal:
            self._pal[cid] = palavras_do_arquivo(self.an[self.clipe[cid]["arquivo"]])
        return self._pal[cid]

    # --- fala -> trechos da fonte
    def resolver_fala(self, fd: dict) -> dict | None:
        if fd["id"] not in self.fala:
            self.problemas.append(f"fala {fd['id']} não existe no catálogo")
            return None
        dit = self.fala[fd["id"]][1].get("ditado")
        if dit and dit in self.fala:
            # item 4 (defeito da cerveja, 20/11): a fala escolhida é a equipe DITANDO; entra a repetição de quem fala no vídeo
            self.avisos.append(f"fala {fd['id']} é ditado da equipe: troquei pela repetição da voz principal ({dit})")
            n = len(self.problemas)
            r = self._resolver_fala({**fd, "id": dit})
            if r is None:                                   # as palavras pedidas não batem com a repetição: usa a repetição inteira
                r = self._resolver_fala({**fd, "id": dit, "de": None, "ate": None})
                if r is not None:
                    del self.problemas[n:]                  # a 1a tentativa falhou, mas a repetição entrou: não é problema
                    self.avisos.append(f"fala {dit} entrou inteira: o trecho pedido do ditado não bate palavra a palavra com a repetição")
            if r is None:
                del self.problemas[n:]
                self.problemas.append(f"fala {fd['id']} é ditado da equipe e a repetição {dit} não foi achada: o ditado não entra")
            else:
                r["fala_usada"] = dit
                self._usadas_por[dit] = fd["id"]
            return r
        return self._resolver_fala(fd)

    def _resolver_fala(self, fd: dict) -> dict | None:
        c, f = self.fala[fd["id"]]
        pal = self.pal(c["id"])
        i0 = next((i for i, p in enumerate(pal) if p[1] > f["t0"] - 0.3), len(pal))
        i1 = next((i for i, p in enumerate(pal) if p[0] > f["t1"] + 0.3), len(pal))
        i_ext = next((i for i, p in enumerate(pal) if p[0] > f["t1"] + 20), len(pal))
        if i1 <= i0:
            self.problemas.append(f"fala {fd['id']} sem palavras na transcrição")
            return None
        toks, idx = _tokens_com_indice(pal, i0, i_ext)
        n_fala = sum(1 for i in idx if i < i1)
        ws, we = i0, i1 - 1
        if fd.get("de"):
            pos, r = _melhor(toks[:n_fala], tokens(fd["de"]))
            if pos is None or r < 0.6:
                self.problemas.append(f"fala {fd['id']}: início «{fd['de']}» não encontrado (melhor {r:.2f})")
                return None
            ws = idx[pos[0]]
            ini_tok = pos[0]
        else:
            ini_tok = 0
        if fd.get("ate"):
            alvo = tokens(fd["ate"])
            pos, r = _melhor(toks, alvo, ini=ini_tok)
            if pos is None or r < 0.6:
                self.problemas.append(f"fala {fd['id']}: fim «{fd['ate']}» não encontrado (melhor {r:.2f})")
                return None
            we = idx[pos[0] + pos[1] - 1]
        if we < ws:
            self.problemas.append(f"fala {fd['id']}: fim antes do início")
            return None
        ap = fd.get("_apara")                               # 22/12: contagem solta na ponta que o contador não fecha (`_sem_contagem_na_ponta`)
        if isinstance(ap, (list, tuple)) and len(ap) == 2 and we - int(ap[1]) - (ws + int(ap[0])) >= 1:
            ws, we = ws + int(ap[0]), we - int(ap[1])
        return self._recortar(fd, c, f, pal, ws, we)

    def _recortar(self, fd: dict, c: dict, f: dict, pal: list, ws: int, we: int) -> dict:
        """As palavras `ws` a `we` da gravação viram peças (23/12: à parte, para `fala_limpa` refazer a fala com outra ponta)."""
        folga_in, folga_out = self.r.get("folga_in", 0.06), self.r.get("folga_out", 0.09)
        s0 = pal[ws][0] - folga_in
        if ws > 0:
            s0 = max(s0, pal[ws - 1][1] + 0.02)
        s1 = pal[we][1] + folga_out
        if we + 1 < len(pal):
            s1 = min(s1, pal[we + 1][0] - 0.02)
        s0, s1 = self._energia(c["arquivo"], s0, s1, pal[ws][0], pal[we][1])
        s1 = self._cauda(c["arquivo"], s1, pal[ws][0], pal[we][1], pal[we + 1][0] - 0.01 if we + 1 < len(pal) else None)
        palavras = aplicar_corrigir(pal[ws:we + 1], fd.get("corrigir") or [])
        # aperto de pausas: corta silêncio interno acima de pausa_max, deixando 0,10 s de cada lado
        gmax, manter = self.r.get("pausa_max", 0.28), 0.10
        pecas, a = [], s0
        for k in range(len(palavras) - 1):
            g0, g1 = palavras[k][1], palavras[k + 1][0]
            if g1 - g0 > gmax and (g1 - g0 - 2 * manter) >= 0.10:
                # o corte de pausa também não come a última sílaba: anda até a voz morrer, sem encostar na retomada
                fim = min(self._cauda(c["arquivo"], g0 + manter, pal[ws][0], g0, g1 - 0.01), g1 - manter - 0.02)
                pecas.append((a, max(fim, g0 + manter)))
                a = g1 - manter
        pecas.append((a, s1))
        return {"clipe": c["id"], "fala": f, "s0": s0, "s1": s1, "pecas": pecas, "palavras": palavras,
                "coladas": [[None, None, None] for _ in pecas], "i0": ws, "i1": we, "id": fd["id"], "corrigir": fd.get("corrigir") or []}

    # --- corte no vale (01/12): a régua da conferência (fala_cortada) do lado de quem corta
    def _env(self, fid: str):
        """(envelope, offset) do MESMO áudio que a conferência ouve para a fonte `fid`; None sem ouvido ou sem áudio."""
        if self.ouvido is None:
            return None
        if fid not in self._env_memo:
            info = self._fontes({fid})[fid]
            chave = info.get("audio") or info["chave"]
            env = self.ouvido(chave)
            self._env_memo[fid] = (env, float(info.get("offset") or 0.0), chave) if env is not None else None
        return self._env_memo[fid]

    def _vales_todas(self, resolvidas: dict) -> None:
        """Corte no vale em todas as falas resolvidas. A extensão de uma ponta nunca entra numa palavra que OUTRA fala da direção
        usa (do mesmo clipe): repetir fala é pior que a ponta colada (que a junção ou o aviso resolvem)."""
        if self.ouvido is None:
            return
        usos = [(ch, rf["clipe"], self.pal(rf["clipe"])[rf["i0"]][0], self.pal(rf["clipe"])[rf["i1"]][1]) for ch, rf in resolvidas.items()]
        for ch, rf in resolvidas.items():
            pal, ws, we = self.pal(rf["clipe"]), rf["i0"], rf["i1"]
            w0, w1 = pal[ws][0], pal[we][1]
            depois = [a for k, c, a, _ in usos if k != ch and c == rf["clipe"] and a > w1 - 1e-6]
            antes = [b for k, c, _, b in usos if k != ch and c == rf["clipe"] and b < w0 + 1e-6]
            self._fala_no_vale = rf.get("id")          # 16/12 (onda 8): a marca da outra pessoa medida leva o id da fala
            self._raiz_perdeu = set()                   # 17/12 (onda 10): pontas em que a raiz da fala colada tirou uma palavra
            fixos = {*(rf.get("firmes") or {}).values(), *(x for q in rf.get("buracos") or [] for x in q)}      # 23/12: o ponto que `fala_limpa` mediu
            pecas, coladas, notas = self._no_vale(rf["clipe"], rf["pecas"], pal, ws, we,
                                                  teto=min(depois) if depois else None, piso=max(antes) if antes else None, fixos=fixos)
            self._fala_no_vale = None
            s0, s1 = pecas[0][0], pecas[-1][1]
            dentro = [i for i, p in enumerate(pal) if s0 <= (p[0] + p[1]) / 2 < s1 and not FL.engolida(rf, p)]
            i0 = min(dentro) if dentro and "inicio" in self._raiz_perdeu else min([ws] + dentro)
            i1 = max(dentro) if dentro and "fim" in self._raiz_perdeu else max([we] + dentro)
            if (i0, i1) != (ws, we):
                rf["palavras"] = aplicar_corrigir(pal[i0:i1 + 1], rf["corrigir"])
                if rf.get("buracos"):
                    rf["palavras"] = FL.sem_buracos(rf)
            rf.update(pecas=pecas, coladas=coladas, s0=s0, s1=s1, i0=i0, i1=i1)
            for nota in notas:
                self.avisos.append(f"fala {rf['id']}: {nota}")

    def _no_vale(self, cid: str, pecas: list, pal: list, ws: int, we: int, teto: float | None = None,
                 piso: float | None = None, fixos=frozenset()) -> tuple[list, list, list[str]]:
        """Cada ponta de peça vai para o vale de energia que passa na régua da conferência (audio_vales). Peças da mesma fala que
        se encostam (ou ficam sem corte limpo entre si) viram uma. `teto`/`piso` (tempo da fonte): a peça não passa daqui (outra
        fala da direção começa/acaba ali). Sem estender, o fim nunca passa do começo da próxima palavra transcrita e o começo
        nunca volta para antes do fim da anterior (v173). Devolve (peças, coladas, notas); coladas[k] = [nota do começo colado
        ou None, nota do fim colado ou None, fade do fim (s) ou None]."""
        out, notas = [], []
        for kp, (a, b) in enumerate(pecas):
            fid = self.fonte_de(cid, a)
            ev = self._env(fid)
            if ev is None:
                out.append([a, b, None, None, None])
                continue
            env, off, chave = ev
            idx = [i for i in range(ws, we + 1) if a <= (pal[i][0] + pal[i][1]) / 2 < b]
            w_ini = pal[idx[0]][0] if idx else a
            w_fim = pal[idx[-1]][1] if idx else b
            prox = pal[idx[-1] + 1][0] - off if idx and idx[-1] + 1 < len(pal) else None
            ant = pal[idx[0] - 1][1] - off if idx and idx[0] > 0 else None
            estender = self._estender(env, off, chave, a, b, notas)
            dialogo = self._dialogo(env, off, chave, a, b)
            preso = lambda x: any(abs(x - q) < 1e-3 for q in fixos)      # noqa: E731
            ri = {"s": a - off, "como": "ok", "nota": ""} if preso(a) else AV.ajustar_inicio(env, a - off, teto=w_ini - off + AV.PALAVRA_DENTRO, pal=pal, off=off,
                                   piso=(piso - off) if piso is not None else None, estender=estender, ant=ant, dialogo=dialogo)
            rf = {"s": b - off, "como": "ok", "nota": ""} if preso(b) else AV.ajustar_fim(env, b - off, piso=w_fim - off - AV.PALAVRA_DENTRO, pal=pal, off=off,
                                teto=(teto - off) if teto is not None else None, estender=estender, prox=prox,
                                dialogo=dialogo, ini_peca=a - off)
            # 17/12 (onda 10, frente B): a ponta que cai em fala que CONTINUA colada (palavra seguinte sem pausa) se resolve aqui,
            # na raiz: estende até a pausa real (curto) ou perde uma palavra; sem nenhum dos dois, o passo 3 (tirar a peça) roda
            # depois de o EDL existir (`_raiz_tirar`). Nada disso gasta tentativa nem pergunta ao dono.
            ri, rf = self._raiz(env, off, pal, idx, a, b, ri, rf, estender, kp == 0, kp == len(pecas) - 1, teto, piso)
            if rf["como"] == "fora":
                notas.append(rf["nota"])
                continue
            # 16/12 (onda 7): a ponta que volta colada vai com o motivo da conferência (a régua que vai reprovar): o portão
            # segura ANTES de montar, em vez de a versão nascer e a conferência descobrir depois.
            if ri["como"] == "colada":
                ok_i, mot_i = AV.inicio_passa(env, ri["s"])
                if not ok_i:
                    ri["nota"] += f" [a conferência reprova: {mot_i}]"
            if rf["como"] == "colada":
                mots = AV.motivos_do_fim(env, rf["s"], pal, off)
                if mots:
                    rf["nota"] += " [a conferência reprova: " + "; ".join(f"{m['regua']}: {m['motivo']}" for m in mots) + "]"
            a2, b2 = round(ri["s"] + off, 4), round(rf["s"] + off, 4)
            if b2 <= a2 + 0.05:                              # nada que se ouça entre as pontas novas: fica como estava
                out.append([a, b, None, None, None])
                continue
            for r in (ri, rf):
                self._vales["ajustados"] += r["como"] != "ok"
                if r["como"] == "estendido":
                    self._vales["estendidos"] += 1
                    notas.append(r["nota"])
                elif r["como"] == "raiz":
                    notas.append(r["nota"])
            out.append([a2, b2, ri["nota"] if ri["como"] == "colada" else None, rf["nota"] if rf["como"] == "colada" else None,
                        rf.get("fade")])
        juntas = [out[0]]
        for q2 in out[1:]:
            q = juntas[-1]
            if q2[0] <= q[1] + 1e-6 or q[3] or q2[2]:        # sem corte limpo entre duas partes da mesma fala: uma peça só
                q[1], q[3], q[4] = max(q[1], q2[1]), q2[3], q2[4]
            else:
                juntas.append(q2)
        return [(q[0], q[1]) for q in juntas], [[q[2], q[3], q[4]] for q in juntas], notas

    def _raiz(self, env: dict, off: float, pal: list, idx: list, a: float, b: float, ri: dict, rf: dict, estender,
              primeira: bool, ultima: bool, teto: float | None, piso: float | None) -> tuple[dict, dict]:
        """17/12 (onda 10, frente B; p_03f1398673 v26-v28, «gestão» em C03 ~126 s): a ponta da fala (começo da 1a peça, fim da
        última) que voltou `colada` com a fala CONTINUANDO colada (a palavra transcrita vizinha sem pausa) e que a conferência
        reprova é resolvida aqui, antes de montar: 1) estende até a próxima pausa real, no máximo `raiz_estender_max` do ritmo
        (padrão `raiz_fala.ESTENDER_MAX_S`), sem entrar em palavra de outra fala da direção; 2) senão perde UMA palavra e corta na
        pausa. Sem os dois, a ponta segue colada como antes e o passo 3 (tirar a peça) roda em `_raiz_tirar`. A palavra vizinha
        que é de OUTRA fala da direção fica de fora (a junção resolve). `a`, `b`, `teto`, `piso` em tempo da fonte."""
        from motor.etapas import raiz_fala as RZ
        if not idx:
            return ri, rf
        lim = float(self.r.get("raiz_estender_max", RZ.ESTENDER_MAX_S))
        if ultima and rf["como"] == "colada" and idx[-1] + 1 < len(pal):
            w = pal[idx[-1] + 1]
            prox = float(w[0]) - off
            if not (teto is not None and teto <= float(w[0]) + 1e-3) and RZ.continua_colada(prox, rf["s"]) \
                    and AV.motivos_do_fim(env, rf["s"], pal, off):
                r = RZ.estender_fim(env, b - off, pal, off, prox, (teto - off) if teto is not None else None, lim, estender) \
                    or RZ.recuar_fim(env, pal, off, idx, a - off)
                if r is None and len(idx) == 1 and not primeira and idx[0] > 0 and RZ.fecha_sentido(pal[idx[0] - 1][2]):
                    # a última peça é UMA palavra depois de uma pausa (o aperto de pausa já cortou ali): perder a palavra é perder
                    # a peça; a peça anterior da mesma fala já termina na pausa
                    r = {"s": None, "palavra": str(pal[idx[0]][2]), "como": "fora",
                         "nota": f"fala colada sem pausa depois de «{pal[idx[0]][2]}»: a palavra sai e a fala termina na pausa antes "
                                 "dela (raiz, antes de montar)"}
                if r:
                    if r.get("palavra"):
                        self.__dict__.setdefault("_raiz_perdeu", set()).add("fim")
                    self._vales["raiz"] = self._vales.get("raiz", 0) + 1
                    rf = {"s": r["s"], "como": r.get("como", "raiz"), "nota": r["nota"]}
        if primeira and ri["como"] == "colada" and idx[0] > 0:
            w = pal[idx[0] - 1]
            ant = float(w[1]) - off
            if not (piso is not None and piso >= float(w[1]) - 1e-3) and RZ.continua_colada(ant, ri["s"]) \
                    and not AV.inicio_passa(env, ri["s"])[0]:
                r = RZ.estender_inicio(env, a - off, pal, off, ant, (piso - off) if piso is not None else None, lim, estender) \
                    or RZ.avancar_inicio(env, pal, off, idx, b - off)
                if r:
                    if r.get("palavra"):
                        self.__dict__.setdefault("_raiz_perdeu", set()).add("inicio")
                    self._vales["raiz"] = self._vales.get("raiz", 0) + 1
                    ri = {"s": r["s"], "como": "raiz", "nota": r["nota"]}
        return ri, rf

    def _raiz_tirar(self, edl: dict) -> None:
        """17/12 (onda 10, frente B, passo 3): a ponta que ficou colada e que a conferência reprova (`cortes_vale.reprovaveis`),
        sem pausa perto nem palavra a perder, sai do filme AQUI, antes de montar: a peça sai e o filme emenda na fala seguinte
        (`conserto_local.pode_tirar` + `tirar_trecho`, as mesmas do conserto), com registro em qa.riscos. Antes a versão nascia,
        o portão barrava e o conserto gastava 3 tentativas para chegar na mesma pergunta ao dono. Peça que o roteiro não dispensa
        (gancho, fecho, bloco de função que não sai, trecho grande, camada de tela cheia ou logo) fica e o portão segura como antes."""
        rep = self._vales.get("reprovaveis") or []
        if not rep or not edl.get("voz"):
            return
        from motor.etapas import conserto_local as CL
        from motor.etapas import raiz_fala as RZ
        fica, tirados = [], []
        dur0, tirado_s = float(edl.get("duracao") or 0), 0.0      # revisão: a soma do que sai também respeita o teto do conserto
        for r in rep:
            v = next((x for x in edl["voz"] if x.get("fala") == r.get("fala") and x.get("fonte") == r.get("fonte")
                      and abs(float(x["s1" if r.get("ponta") == "fim" else "s0"]) - float(r.get("s") or 0)) < 0.06), None)
            if v is None:
                if not any(t.get("fala") == r.get("fala") for t in tirados):
                    fica.append(r)
                continue
            ok, motivo = CL.pode_tirar(edl, v)
            d = float(v["t1"]) - float(v["t0"])
            if ok and dur0 > 0 and tirado_s + d > CL.TIRAR_MAX_FRACAO * dur0:
                ok, motivo = False, f"somado ao que já saiu, passaria de {CL.TIRAR_MAX_FRACAO:.0%} do filme"
            if not ok:
                fica.append(dict(r, raiz=f"não sai sozinha: {motivo}"))
                continue
            tirado_s += d
            CL.tirar_trecho(edl, v)
            tirados.append({"fala": r.get("fala"), "id": v["id"], "ponta": r.get("ponta"), "fonte": r.get("fonte"), "s": r.get("s"),
                            "texto": v.get("texto")})
            aviso = (f"fala {r.get('fala')}: «{str(v.get('texto') or '')[:50]}» saiu do filme antes de montar: a fala segue colada "
                     f"sem pausa ({r.get('ponta')} em {_br(float(r.get('s') or 0))} s), não há pausa a até "
                     f"{_br(float(self.r.get('raiz_estender_max', RZ.ESTENDER_MAX_S)))} s nem palavra a perder, e o roteiro fecha sem ela "
                     f"({_br(d)} s de fala a menos; o filme emenda na fala seguinte)")
            self.avisos.append(aviso)
            riscos = edl.setdefault("qa", {}).setdefault("riscos", [])
            if aviso not in riscos:
                riscos.append(aviso)
        if fica == rep and not tirados:
            return
        self._vales["reprovaveis"] = fica
        if tirados:
            self._vales["tirados_raiz"] = self._vales.get("tirados_raiz", []) + tirados
        edl.setdefault("origem", {})["cortes_vale"] = dict(self._vales)

    def _estender(self, env: dict, off: float, chave: str, a: float, b: float, notas: list):
        """Pode estender a peça pela fala colada? Fora do diálogo, sim. No diálogo (vozes "varias"), só quando a continuação é da
        MESMA pessoa (assinatura de voz e altura da voz, as funções da conferência); outra voz bloqueia (v173: sem extensão, 24
        peças ficaram coladas em fala da mesma pessoa)."""
        if self.vozes != "varias":
            return True
        audio = getattr(self.ouvido, "audio", None)
        assinador = getattr(self.ouvido, "assinador", None)

        def pode(lado: str, x: float, s: float) -> bool:
            xa = audio(chave) if audio else None
            if xa is None:
                return False
            ok, quem = AV.mesma_pessoa(env, xa, lado, x, (a - off, b - off), assinador() if assinador else None)
            if not ok:
                notas.append(f"diálogo: a fala colada {'depois' if lado == 'fim' else 'antes'} é de outra pessoa ({quem}): sem extensão")
                self._marcar_outra(lado, x + off, quem)
            return ok
        return pode

    def _marcar_outra(self, lado: str, s: float, quem: str) -> None:
        """16/12 (onda 8, item b): a fala colada na ponta `lado` da fala em resolução foi MEDIDA como de outra pessoa (assinatura
        ou altura da voz, as funções da conferência). Fica em `origem.cortes_vale.outras` ({"fala", "ponta", "s", "motivo"}): é a
        prova que o portão e o conserto usam para tratar o que entrar dali como fala alheia (antes ficava só no aviso em texto)."""
        fala = getattr(self, "_fala_no_vale", None)
        outras = self._vales.setdefault("outras", [])
        if fala and not any(m.get("fala") == fala and m.get("ponta") == lado for m in outras):
            outras.append({"fala": fala, "ponta": lado, "s": round(float(s), 2),
                           "motivo": f"a fala colada {'depois' if lado == 'fim' else 'antes'} é de outra pessoa ({quem})"})

    def _dialogo(self, env: dict, off: float, chave: str, a: float, b: float):
        """16/12 (onda 7): no diálogo (vozes "varias"), `(lado, corte) -> bool`: a fala colada do outro lado do corte é de OUTRA
        pessoa, MEDIDA (assinatura ou altura da voz, `AV.mesma_pessoa`, as funções da conferência)? É a última condição da régua do
        diálogo (`qa.fala_cortada.colada_em_outra`); o vale e a palavra inteira o `audio_vales` confere. Fora do diálogo: None."""
        if self.vozes != "varias":
            return None
        audio = getattr(self.ouvido, "audio", None)
        assinador = getattr(self.ouvido, "assinador", None)

        def outra(lado: str, corte: float) -> bool:
            xa = audio(chave) if audio else None
            if xa is None:
                return False
            # mesma_pessoa devolve False só com OUTRA voz medida; sem fala colada ou sem como medir, não é diálogo
            ok, quem = AV.mesma_pessoa(env, xa, lado, corte, (a - off, b - off), assinador() if assinador else None)
            if not ok:
                self._marcar_outra(lado, corte + off, quem)
            return not ok
        return outra

    def _energia(self, aid, s0, s1, w0, w1):
        serie = self.energias.get(aid)
        if serie is None:
            return s0, s1
        passo = self.energias.get("_passo", {}).get(aid, 0.02)
        try:
            a, b = int((s0 - 0.12) / passo), int(w0 / passo)
            if b > a > 0:
                j = a + int(min(range(b - a), key=lambda k: serie[a + k]))
                s0 = max(s0 - 0.12, min(s0, j * passo))
            a, b = int(w1 / passo), int((s1 + 0.15) / passo)
            if b > a and b < len(serie):
                j = a + int(min(range(b - a), key=lambda k: serie[a + k]))
                s1 = min(s1 + 0.15, max(s1, j * passo))
        except (IndexError, ValueError):
            pass
        return s0, s1

    def _cauda(self, aid, s1, w0, w1, teto):
        """Nunca cortar a última sílaba (regra do dono, 19/11): o fim da palavra na transcrição costuma vir antes do fim
        do som. Se a voz ainda está ativa em s1, o corte anda até ela morrer (no máximo +0,40 s e nunca além do começo
        da palavra seguinte)."""
        serie = self.energias.get(aid)
        if serie is None:
            return s1
        passo = self.energias.get("_passo", {}).get(aid, 0.02)
        try:
            a, b = max(0, int(w0 / passo)), int(w1 / passo) + 1
            if b - a < 3:
                return s1
            ref = sorted(float(v) for v in serie[a:b])[int(0.9 * (b - a - 1))]
            i = int(round(s1 / passo))
            if i >= len(serie) or float(serie[i]) <= ref - 14.0:
                return s1
            fim = min(len(serie) - 1, i + int(0.40 / passo))
            for j in range(i, fim):
                if float(serie[j]) < ref - 24.0 and float(serie[j + 1]) < ref - 24.0:
                    novo = j * passo + 0.02
                    return round(min(novo, teto), 4) if teto is not None else round(novo, 4)
        except (IndexError, ValueError):
            pass
        return s1

    # --- apoio de fora do projeto (22/12, motor/apoio_externo)
    def _clipes_de_apoio(self, direcao: dict) -> None:
        """Cada `cobertura[].apoio` (a ficha de um arquivo de banco) vira um clipe com um momento só, o do `m` reservado do item.
        Fica fora de `self.cat`: ninguém escolhe um apoio de banco no lugar de um momento do material, nem o contrário."""
        from motor.apoio_externo import fonte as AF
        # 22/12 (açougue v15: a mesa com velas, presa a «ceia» pela direção antiga, voltou ao filme e ainda tirou «CARNES SELECIONADAS»
        # da tela): a direção guardada re-resolve sem buscar de novo, mas a ficha da prateleira que a prateleira de HOJE não escolheria
        # para a busca (`so_com`, produto do cliente, ficha que perdeu o conceito) não vira clipe: o item sai, fica quem fala
        self._apoio_recusado: list[str] = []
        for b in direcao.get("blocos", []):
            for cb in [x for x in b.get("cobertura") or [] if isinstance(x, dict) and x.get("apoio") and x.get("m")]:
                porque = AF.nao_serve_mais(cb["apoio"], palavra=cb.get("na_palavra"),
                                           produtos=[f"{p.get('nome') or ''} {p.get('na_palavra') or ''}" for p in b.get("produtos") or [] if isinstance(p, dict)],
                                           hoje=self.cena_hoje) \
                    if AF.valida(cb["apoio"]) else ""
                if porque:
                    b["cobertura"] = [x for x in b["cobertura"] if x is not cb]
                    self._apoio_recusado.append(f"apoio de fora {cb['m']} ({b.get('id')}), «{str(cb.get('busca') or cb['apoio'].get('busca') or '')[:40]}»: "
                                                f"a imagem guardada não entra de novo ({porque}); fica quem fala")
        fichas = [(cb["m"], cb["apoio"]) for b in direcao.get("blocos", []) for cb in b.get("cobertura", []) if cb.get("apoio") and cb.get("m")]
        if not fichas:
            return
        self.an = dict(self.an)
        for m, f in fichas:
            if not AF.valida(f) or m in self.mom:
                continue                                    # ficha que não confere: o momento segue «não existe no catálogo»
            c, mom, an = AF.clipe(f, m)
            self.clipe[c["id"]], self.mom[m], self.an[c["arquivo"]] = c, (c, mom), an

    def _clipes_de_cena(self, direcao: dict) -> None:
        """22/12: cada `cobertura[].cena` (momento sem fala de outro vídeo do MESMO projeto) vira um clipe com um momento só, o do
        `m` reservado (M800.1...). Fica fora de `self.cat`, como o apoio de banco. A análise é a do próprio arquivo: sem ela (o irmão
        da série só recebe os vídeos dele), o momento segue «não existe no catálogo» e o diretor é avisado."""
        for b in direcao.get("blocos", []):
            for cb in b.get("cobertura", []):
                c, m = cb.get("cena"), cb.get("m")
                if not isinstance(c, dict) or not PF.RE_M_CENA.match(str(m or "")) or m in self.mom:
                    continue
                an = self.an.get(c.get("arquivo")) if isinstance(self.an, dict) else None
                if not an:
                    continue
                cli, mom = PF.clipe_da_cena(c, m, an)
                self.clipe.setdefault(cli["id"], cli)
                if self.clipe[cli["id"]] is not cli:        # dois produtos em momentos do mesmo vídeo: um clipe, dois momentos
                    self.clipe[cli["id"]]["momentos"].append(mom)
                self.mom[m] = (self.clipe[cli["id"]], mom)

    def _marcar_apoio(self, planos: list) -> None:
        """O plano de banco: sem o som do arquivo, sem estabilização (já vem firme), corte seco, zoom lento e a etiqueta do que se vê."""
        from motor.apoio_externo import fonte as AF
        k = 0
        for p in planos:
            f = (self.clipe.get(p["fonte"]) or {}).get("_apoio")
            if not f:
                continue
            # o recorte do meio é o que a escolha pontuou (servico._previas), ou o ponto de foco da prateleira: a janela não anda atrás de
            # rosto nem de assunto
            p.update(origem="apoio", estab="nao", seguir="nao", som_direto_db=None, etiqueta=AF.etiqueta(f.get("busca") or "", f.get("busca_en")))
            AF.vestir(p, k, f, self.cena_hoje)
            for campo in ("flash", "rampa", "trajeto"):
                p.pop(campo, None)
            k += 1

    APOIO_MIN_S, APOIO_MAX_S = 0.7, 3.0                      # receita do filme do açougue aprovado pelo dono (22/12)
    # 22/12 (açougue v14: a mesa com velas entrou 1,6 s antes de «ceia», por cima de «carnes selecionadas»): medida das 11 imagens de
    # fora do filme aprovado. A imagem entra de 0,1 a 1,0 s antes da palavra (meio 0,7; uma só a 1,2), sempre no começo de uma frase
    # CURTA dela; sem esse começo, de 0,1 a 0,35 s antes. Nunca sai antes de a palavra acabar: fica de 0 a 0,45 s depois (meio 0,27),
    # ou até o fim da frase quando ele está a menos de 1 s
    APOIO_PERTO_S, APOIO_ANTES_S, APOIO_RESPIRO_S, APOIO_CAUDA_S = 1.0, 0.2, 0.25, 1.0
    APOIO_ATE_S = 2.1                                        # 23/12: a cauda não estica a imagem além disto (a batata ficou 2,3 s no ar; no aprovado, 1,6)
    APOIO_BOM_S = 1.5                                        # 23/12: o tamanho do filme aprovado (11 cenas em 17,7 s); com menos de 1,2 s não dá tempo de ver
    TEXTO_LIDO_S = 1.2                                       # o tempo da palavra grande (TIPO_DUR): lido isso, o texto de outra coisa dá a vez

    def _faixa_do_apoio(self, quem: str, alvo: float | None, a: float, z: float, f0: float, f1: float, L, *, fim: float | None = None,
                        coisa=None, textos=()) -> tuple[float, float]:
        """22/12, a régua medida no filme aprovado: a imagem (de fora ou cena do material) entra NA PALAVRA dela, `APOIO_ANTES_S` antes;
        só começa no início da frase quando ele está a até `APOIO_PERTO_S` da palavra e, entre um e outro, ninguém diz outra coisa
        concreta nem há texto de tela de outra coisa. Fica até a palavra acabar e mais um respiro (ou o fim da frase, se está perto),
        de 0,7 a 3 s, nunca por cima do preço (ali o rosto volta) nem por baixo de texto de tela de outra coisa. A coisa fecha a fala:
        o começo recua até caber 0,7 s. A expressão passa de 3 s: cobre a palavra da coisa e o respiro.
        `alvo` = início da palavra (None = sem âncora: a faixa pedida); `fim` = onde a expressão ancorada acaba; `coisa` = o que a
        imagem mostra (texto ou `regras.radicais`); `textos` = [(de, até, texto, radicais)] dos textos de tela presos na palavra.
        Não cabe: faixa vazia (o plano não nasce) e aviso."""
        from motor.apoio_externo import regras as RG
        from motor.etapas import texto_dito as TD
        ws = [w for w in self._palavras_filme(L) if w[1] > f0 - 0.05 and w[0] < f1 + 0.05]
        dur = min(self.APOIO_MAX_S, max(self.APOIO_MIN_S, z - a))
        k = min(range(len(ws)), key=lambda i: abs(ws[i][0] - alvo)) if alvo is not None and ws else None
        fim_pal = None
        if k is not None:
            coisa = coisa if isinstance(coisa, frozenset) else RG.radicais(coisa)
            outros = [t for t in textos if not RG.mesma_coisa(coisa, t[3])] if coisa else []
            outra = lambda w: RG.coisa_concreta(w[2]) and not RG.mesma_coisa(coisa, RG.radicais(w[2]))      # noqa: E731
            pausa = lambda i: ws[i + 1][0] - ws[i][1] >= 0.35 or str(ws[i][2]).strip()[-1:] in ".,;:!?…"    # noqa: E731 - depois de ws[i]
            kf = max([j for j in range(k, len(ws)) if fim is not None and ws[j][0] < fim - 0.01] or [k])
            fim_pal = ws[kf][1]
            i = k
            while i > 0 and not pausa(i - 1) and ws[k][0] - ws[i - 1][0] <= self.APOIO_PERTO_S and not outra(ws[i - 1]) \
                    and not any(t[0] < ws[k][0] and t[1] > ws[i - 1][0] for t in outros):
                i -= 1
            na_frase = i == 0 or pausa(i - 1)                 # parou no começo de verdade da frase, não no limite nem em outra coisa
            a = ws[i][0] - 0.05 if na_frase and i < k else ws[k][0] - self.APOIO_ANTES_S
            a = f0 if a - f0 < 0.35 else a                        # lasca de rosto de poucos quadros antes da imagem pisca na tela
            z = max(fim_pal + self.APOIO_RESPIRO_S, a + self.APOIO_MIN_S)
            j = kf
            # 23/12 (a foto da churrasqueira seguia enquanto a fala já era «que nós temos»): a cauda para onde a frase abre outra oração
            abre = lambda i: getattr(self, "cena_hoje", False) and i < len(ws) and TD.abre_oracao(ws[i][2])      # noqa: E731
            while j + 1 < len(ws) and not pausa(j) and ws[j + 1][1] - fim_pal <= self.APOIO_CAUDA_S and not outra(ws[j + 1]) and not abre(j + 1):
                j += 1
            if self.cena_hoje and ws[j][1] - a > self.APOIO_ATE_S - 0.2:
                j = kf
            if j > kf and (j + 1 == len(ws) or pausa(j) or abre(j + 1)):      # o fim da frase está perto: a imagem vai até ele
                z = max(z, ws[j][1])
            if self.cena_hoje and j + 1 < len(ws) and ws[j + 1][1] - ws[j + 1][0] > 0.35 + 0.1 * len(str(ws[j + 1][2]).strip()) and not pausa(j):
                # palavra curta que «dura» muito é silêncio que a transcrição grudou nela («assar e… fica»): a imagem cobre a pausa em vez de voltar para o rosto calado
                z = max(z, min(ws[j + 1][1], a + self.APOIO_ATE_S + 0.3))
            z = min(z, a + self.APOIO_MAX_S)
            if z < fim_pal - 0.02 and kf > k:                     # expressão de mais de 3 s: cobre a palavra da coisa e o respiro
                kf, fim_pal = k, ws[k][1]
                z = min(max(fim_pal + self.APOIO_RESPIRO_S, a + self.APOIO_MIN_S), a + self.APOIO_MAX_S)
            if f1 - a < self.APOIO_MIN_S:
                # 22/12 (conferência): a coisa fecha a fala («bota na brasa»), que acaba uns 0,1 s depois da palavra. A imagem não
                # passa do fim da fala: o começo recua até caber 0,7 s, no máximo `APOIO_PERTO_S` antes da palavra e sem cobrir
                # outra coisa concreta (texto de tela e preço no caminho são cobrados logo abaixo)
                piso = max([f0, ws[k][0] - self.APOIO_PERTO_S] + [w[1] for w in ws[:k] if outra(w)])
                a = min(a, max(piso, f1 - self.APOIO_MIN_S))
                a = f0 if a - f0 < 0.35 and piso <= f0 + 1e-6 else a
                z = max(z, a + self.APOIO_MIN_S)
            for de, ate, txt, _r in sorted(outros):               # 22/12: imagem e texto de tela dizem a mesma coisa
                if ate <= a + 0.05 or de >= z - 0.05:
                    continue
                if de <= a + 0.05:                                # o texto já está na tela: a imagem espera ele ser lido (depois ele dá a vez)
                    a = max(a, min(ate, de + self.TEXTO_LIDO_S))
                    z = max(z, min(a + self.APOIO_MIN_S, fim_pal + self.APOIO_CAUDA_S))
                else:                                             # o texto da outra coisa nasce na palavra dele: a imagem sai antes
                    z = min(z, de)
                if a > ws[k][0] + 0.1 or z < fim_pal - 0.02 or z - a < self.APOIO_MIN_S - 0.05:
                    self.avisos.append(f"{quem}: a imagem não entrou: ficaria por baixo do texto de tela «{txt}», que é de outra coisa; fica quem fala")
                    return f1, f1
        else:
            z = a + dur
        z = min(z, f1) if f1 - z > 0.35 or f1 - a > self.APOIO_MAX_S else f1
        from motor.apoio_externo.regras import palavras_de_preco
        preco = False
        for j in palavras_de_preco([str(w[2]) for w in ws]):
            w = ws[j]
            if w[1] <= a or w[0] >= z:
                continue
            preco = True
            if k is not None and j < k:                      # preço antes da palavra: a imagem espera ele acabar
                a = max(a, w[1] + 0.05)
            else:
                z = min(z, w[0] - 0.05)
        if z - a < self.APOIO_MIN_S - 0.05 or (fim_pal is not None and (z < min(fim_pal, f1) - 0.02 or a > ws[k][0] + 0.1)):
            porque = "perto do preço" if preco else f"a fala não tem {_br(self.APOIO_MIN_S)} s em volta da palavra dela"
            self.avisos.append(f"{quem}: a imagem não entrou ({porque}); fica quem fala")
            return f1, f1
        if getattr(self, "cena_hoje", False) and k is not None and z - a < self.APOIO_BOM_S:
            # 23/12 (o filme aprovado: 1,6 s em média): a imagem curta demais começa antes, até 1 s da palavra, e depois fica mais um pouco.
            # Preço, outra coisa dita e texto de tela de outra coisa continuam sendo o limite dos dois lados
            precos = [ws[j] for j in palavras_de_preco([str(w[2]) for w in ws])]
            ate = [w[1] for w in [*precos, *(w for w in ws if outra(w))] if w[1] <= ws[k][0] + 0.01] + [min(t[1], t[0] + self.TEXTO_LIDO_S) for t in outros if t[0] <= a]
            de = [w[0] - 0.05 for w in precos if w[0] >= z - 0.01] + [w[0] for w in ws if w[0] >= fim_pal - 0.01 and outra(w)] + [t[0] for t in outros if t[0] >= z - 0.01]
            a = min(a, max([f0, ws[k][0] - self.APOIO_PERTO_S, z - self.APOIO_BOM_S, *ate]))
            z = max(z, min([f1, fim_pal + self.APOIO_CAUDA_S, a + self.APOIO_BOM_S, *de]))
        return a, z

    def _sem_lasca(self, cobertos: list, planos: list, L) -> None:
        """23/12: a imagem de apoio que acaba a poucos quadros de um corte de quem fala, ou da imagem seguinte, vai até ele: o rosto por 0,2 s é um
        pisca. Nunca por cima de outra coisa dita (o bife do «sal grosso» seguia no ar em «chimichurri»)."""
        from motor.apoio_externo import regras as RG
        cortes, pal = sorted({float(p["t1"]) for p in planos}), self._palavras_filme(L)
        for c in cobertos:
            cl = self.clipe.get(c.get("_clipe")) or {}
            if not {"_apoio", "_cena"} & set(cl):
                continue
            perto = [o["t0"] for o in cobertos if o is not c and o["t0"] < c["t1"] + 0.7 and o["t1"] > c["t0"]]
            t = min(perto) if perto else next((t for t in cortes if 0.01 < t - c["t1"] < 0.45), None)
            coisa = RG.radicais(" ".join(str(m.get("desc") or "") for m in cl.get("momentos") or []))
            antes = next((x for x in reversed([0.0, *cortes]) if x < c["t0"] - 0.01), c["t0"])
            if c["t0"] - antes < 0.35 and not any(o is not c and o["t1"] > antes and o["t0"] < c["t0"] for o in cobertos) and self._sem_preco_embaixo(antes, c["t1"], L)[1] >= c["t1"] - 0.01:
                c["t0"] = antes                               # dois quadros de rosto antes da imagem também piscam
            if t is not None and any(c["t1"] - 0.05 <= w[0] < t - 0.05 and RG.coisa_concreta(w[2]) and not RG.mesma_coisa(coisa, RG.radicais(w[2])) for w in pal):
                continue
            if t is not None and 0.01 < t - c["t1"] and t - c["t0"] <= self.APOIO_ATE_S + (0.45 if perto else 0.0) and self._sem_preco_embaixo(c["t0"], t, L)[1] >= t - 0.01:
                c["t1"] = t

    def _textos_presos(self, L) -> list[tuple]:
        """22/12: onde vão nascer os textos de tela presos numa palavra (rótulo, palavra grande), antes de `_motion` os criar:
        [(de, até, texto, radicais do texto e da palavra dele)]. O `até` é o do grafismo mais demorado. Nunca derruba: falhou, lista vazia."""
        if getattr(self, "_textos_memo", None) is not None and self._textos_memo[0] is L:
            return self._textos_memo[1]
        out = []
        try:
            from motor.apoio_externo import regras as RG
            corr = lambda t: ortografia_da_casa(aplicar_vocabulario(t, self.voc))      # noqa: E731 - a mesma correção da legenda
            for b, bl in zip(self.d.get("blocos") or [], L["blocos"]):
                for item in b.get("texto_tela") or []:
                    tx, na = item_texto_tela(item)
                    if not na:
                        continue
                    ac = CAM.achar(na, self._palavras_filme(L), perto=float(bl["t0"]), janela=(float(bl["t0"]), float(bl["t1"])), vocabulario=self.voc, corrigir=corr)
                    rad = RG.radicais(f"{tx} {na}")
                    if ac["achou"] and self._nomeia_coisa(tx, rad):
                        de = CAM.instante(ac)
                        out.append((de, de + float(self.m["texto_tela"]["dur"]), str(tx), rad))
        except Exception:  # noqa: BLE001 - a régua nova nunca derruba a resolução
            out = []
        self._textos_memo = (L, out)
        return out

    @staticmethod
    def _nomeia_coisa(texto, rad) -> bool:
        """22/12 (conferência): o texto de tela só é «de outra coisa» quando nomeia uma coisa que se vê («CARNES SELECIONADAS»). O preço
        («R$ 59,90») e o texto sem coisa nenhuma («CARINHO») convivem com a imagem, como antes: o preço nunca é encurtado."""
        from motor.apoio_externo.regras import coisa_concreta
        return not PF.e_preco(texto) and coisa_concreta(" ".join(sorted(rad)))

    def _texto_cede_ao_apoio(self, planos: list, motion: list) -> None:
        """22/12 (açougue v14: «CARNES SELECIONADAS» por cima da foto da ceia): o texto de tela de outra coisa, já lido, sai quando a
        imagem de apoio entra na palavra dela. O que sobrar por cima (texto que outra etapa moveu) vira aviso. A imagem é achada pelo
        clipe E pela faixa dela (`_apoios_na_palavra`); preço e texto que não nomeia coisa nenhuma ficam como estão."""
        try:
            from motor.apoio_externo import regras as RG
            for r in getattr(self, "_apoios_na_palavra", None) or []:
                for p in planos:
                    if not (p.get("fonte") == r["cid"] or str(p.get("fonte") or "").startswith(r["cid"] + "_")):
                        continue
                    if p["t1"] <= r["t0"] + 0.05 or p["t0"] >= r["t1"] - 0.05:        # o mesmo clipe em outra hora mostra outra coisa
                        continue
                    for c in motion:
                        if not str(c.get("id") or "").startswith("texto_") or c["de"] >= p["t1"] - 0.05 or c["ate"] <= p["t0"] + 0.05:
                            continue
                        pr = c.get("props") or {}
                        txt = str(pr.get("texto") or pr.get("titulo") or " ".join(str(y) for y in pr.get("partes") or pr.get("linhas") or [])).replace("*", " ")
                        rad = RG.radicais(f"{txt} {(c.get('ancora') or {}).get('na_palavra') or ''}")
                        if RG.mesma_coisa(r["coisa"], rad) or not self._nomeia_coisa(txt, rad):
                            continue
                        if p["t0"] - c["de"] >= self.TEXTO_LIDO_S - 0.06:
                            self.__dict__.setdefault("_texto_cedeu", []).append({"id": c.get("id"), "ate": c["ate"], "plano": p.get("id")})
                            c["ate"] = round(p["t0"], 3)
                            self.avisos.append(f"texto de tela «{txt}»: sai em {_br(p['t0'])} s, quando entra a imagem de «{r['nome']}» (outra coisa)")
                        else:
                            self.avisos.append(f"texto de tela «{txt}» fica por cima da imagem de «{r['nome']}» (outra coisa) em {_br(max(c['de'], p['t0']))} s")
        except Exception as e:  # noqa: BLE001 - a régua nova nunca derruba a resolução
            self.avisos.append(f"a régua do texto sobre a imagem de apoio não rodou ({type(e).__name__})")

    def _sem_preco_embaixo(self, a: float, z: float, L) -> tuple[float, float]:
        """A faixa da imagem de fora até o primeiro preço dito dentro dela; sobrou pouco, faixa vazia."""
        from motor.apoio_externo.regras import palavras_de_preco
        ws = [w for w in self._palavras_filme(L) if w[1] > a - 3.0 and w[0] < z + 3.0]      # com a vizinhança: «59» e «e 90» separados não dizem nada
        for j in palavras_de_preco([str(w[2]) for w in ws]):
            if ws[j][1] > a + 0.01 and ws[j][0] < z - 0.01:
                z = min(z, ws[j][0] - 0.05)
        return (a, z) if z - a >= self.APOIO_MIN_S - 0.05 else (a, a)

    # --- fontes (trechos do original)
    def fonte_de(self, cid: str, s: float) -> str:
        trechos = self.an[self.clipe[cid]["arquivo"]]["derivados"].get("trechos") or []
        if len(trechos) <= 1:
            return cid
        for k, t in enumerate(trechos):
            if t["ini"] - 0.05 <= s and (t.get("fim") is None or s <= t["fim"]):
                return f"{cid}_{k}"
        self.avisos.append(f"{cid} @ {s:.1f} s fora dos trechos disponíveis")
        return f"{cid}_0"

    def _fontes(self, usadas: set[str]) -> dict:
        out = {}
        for fid in sorted(usadas):
            cid, _, k = fid.partition("_")
            if self.clipe[cid].get("_apoio"):                # 22/12: arquivo de banco, com a licença dele
                from motor.apoio_externo import fonte as AF
                out[fid] = AF.fonte_edl(self.clipe[cid]["_apoio"])
                continue
            a = self.an[self.clipe[cid]["arquivo"]]
            trechos = a["derivados"].get("trechos") or []
            if trechos:
                t = trechos[int(k or 0)]
                out[fid] = {"chave": t["chave"], "audio": None, "offset": float(t["ini"]), "rotacao": 0, "fps": a["midia"].get("fps")}
            else:
                out[fid] = {"chave": a["arquivo"]["chave"], "audio": a["derivados"].get("audio_wav"), "offset": 0.0, "rotacao": 0,
                            "fps": a["midia"].get("fps")}
            if a["arquivo"].get("gravado_em"):           # a sincronia entre câmeras centra a busca na diferença (onda 4)
                out[fid]["gravado_em"] = a["arquivo"]["gravado_em"]
        return out

    # --- grade da trilha
    def _trilha(self):
        """15/12 (onda 2, música; troca pedida pela frente de música): a escolha sai do acervo (motor/biblioteca.py) e não da
        primeira trilha da lista. Trilha pedida que não existe vira aviso com o nome e o que entrou; a que tocou nos 3 últimos
        filmes do mesmo cliente é trocada por outra do mesmo clima, com aviso (a não ser que o dono a tenha escolhido pelo nome).
        O cliente do livro é a dona da peça (perfil de marca; casa = creat-mtt), mesmo quando o pedido não traz o campo cliente."""
        from motor import acervo_musicas, biblioteca
        cliente = (self.perfil or {}).get("slug") or self.cliente
        dt = self.d.get("trilha") or {}
        sug = self.cat.get("musica_sugerida")                 # 22/12: a leitura do material, quando o catálogo traz
        if getattr(self, "cena_hoje", False) and not sug:                        # 23/12: catálogo sem ela: sai da emoção dos momentos e do assunto da fala
            from motor.etapas import leitura_fala as LF
            sug = LF.musica_do_filme(self.d, self.cat)

        manter = getattr(self, "manter_musica", not self.exigir_ancora)

        def escolher(lista, dt=dt, **kw):
            return biblioteca.escolher_da_direcao(lista, dt, cliente=cliente, projeto=self.projeto, respeitar_pedida=self.trilha_do_dono,
                                                  sugerida=sug, natal=getattr(self, "_natal", None), **{"manter": manter, **kw})
        t = self._musica_da_anterior()
        if t is None:
            self._ids_musica = None
            t, av = escolher(self.trilhas)
            # 22/12: a faixa do banco chega ao servidor agora; se não vier, vale a melhor que já está aqui, com aviso
            t, av2 = acervo_musicas.garantir(t, self.trilhas, lambda lista: escolher(lista, {k: v for k, v in dt.items() if k not in ("id", "ids")}),
                                             de_filme=manter)
            # direção guardada: as outras músicas saem só do pedido e do projeto (o livro muda todo dia e trocaria a 2a num ajuste)
            outras, av3 = acervo_musicas.sequencia(t, self.trilhas, dt, lambda lista, d2: escolher(
                lista, d2, manter=False, **({"recentes": [], "mes": {}} if manter else {})))
            self._ids_musica = [t["id"]] + [x["id"] for x in outras] if outras else None
            if not outras and len(dt.get("ids") or []) > 1 and not self.trilha_do_dono:
                ids, av3 = acervo_musicas.sem_natal(dt["ids"], self.trilhas, getattr(self, "_natal", False) or acervo_musicas.fala_de_natal(dt.get("clima")))
                self._ids_musica = ids if av3 else None
        else:
            av, av2, av3 = [], [], []
        for a in av + av2 + av3:
            if a not in self.avisos:
                self.avisos.append(a)
        self._musica = {"id": t["id"], "titulo": t.get("titulo"), "autor": t.get("autor"), "origem_url": t.get("origem_url"),
                        "porque": acervo_musicas.porque(t, acervo_musicas.ler_pedido(dt, sug))} if t and t.get("origem") == "banco" else None
        return t

    def _musica_da_anterior(self) -> dict | None:
        """22/12 (revisão): conserto e ajuste tocam exatamente as músicas da versão anterior (edl.trilha.chave e `faixas`), estejam elas no
        servidor ou só no banco. None: filme novo, música pedida pelo dono, ou a anterior não existe mais."""
        from motor import acervo_musicas
        ant = getattr(self, "musica_anterior", None)
        if not ant or not ant.get("chave") or self.trilha_do_dono:
            return None
        if not acervo_musicas.ligado() and not str(ant["chave"]).startswith(f"biblioteca/trilhas/{acervo_musicas.PREFIXO}"):
            return None                                       # banco desligado: a escolha de antes, sem tirar nem pôr
        seq = []
        for ch in dict.fromkeys([ant["chave"]] + [f.get("chave") for f in ant.get("faixas") or [] if isinstance(f, dict)]):
            t = next((x for x in self.trilhas if x.get("chave") == ch), None)
            if t is None or not acervo_musicas.do_banco(t.get("id")):     # a da casa: a lista não diz se o áudio ainda está lá
                try:
                    f = acervo_musicas.ficha_da_chave(ch)
                except Exception:  # noqa: BLE001 - biblioteca ilegível: escolhe como sempre
                    f = None
                if f is not None and t is None:
                    self.trilhas.append(f)
                t = (t or f) if f is not None else None
            t, av = acervo_musicas.garantir(t, self.trilhas, lambda _lista: (None, []), de_filme=True)
            if t is None:
                if not seq:
                    self.avisos += [a.replace("o filme sai sem música", "escolhi outra") for a in av] or [
                        "a música da versão anterior não está mais no servidor (ou perdeu a licença); escolhi outra"]
                    return None                                # a principal não existe mais: escolhe de novo, avisando
                self.avisos += [a.replace("o filme sai sem música", "o filme segue com as outras") for a in av]
                continue
            seq.append(t)
        self._ids_musica = [t["id"] for t in seq] if len(seq) > 1 else [seq[0]["id"]]
        return seq[0]

    def _na_batida(self, t: float, trilha) -> float:
        if not trilha or not self.r.get("corte_na_batida", True) or not trilha.get("bpm"):
            return t
        batida = 60.0 / trilha["bpm"]
        fase = trilha.get("fase", 0.0)
        return round(fase + math.ceil((t - fase - 1e-6) / batida) * batida, 4)

    ESPERA_MAX = 0.45                                       # silêncio entre a última palavra de um bloco e a primeira do outro

    def _entrada_na_batida(self, t: float, trilha, fim_voz: float) -> float:
        """23/12: esperar a batida seguinte deixava buraco (música de 100 bpm: até 0,6 s além do respiro). Quando a espera passa de `ESPERA_MAX` sem
        voz, vale a batida anterior ou a meia batida que caiba a pelo menos 0,12 s da última palavra; sem nenhuma, entra sem casar."""
        alvo = self._na_batida(t, trilha)
        limite = max(self.ESPERA_MAX, t - fim_voz)
        if alvo - fim_voz <= limite + 1e-6:
            return alvo
        meia, fase = 30.0 / trilha["bpm"], trilha.get("fase", 0.0)
        ks = range(math.ceil((fim_voz + 0.12 - fase) / meia - 1e-6), math.floor((fim_voz + limite - fase) / meia + 1e-6) + 1)
        cabem = [(abs(fase + k * meia - t) + 0.1 * (k % 2), round(fase + k * meia, 4)) for k in ks]      # a batida inteira vale um pouco mais
        return min(cabem)[1] if cabem else t

    def _vel_da_fala(self, fd: dict, vel: float) -> float:
        """16/12 (onda 5): a velocidade do trecho (fala.vel, validada em linguagens.velocidade_trecho) ou a do filme."""
        if fd.get("vel") is None:
            return vel
        v, aviso = LING.velocidade_trecho(fd.get("vel"), f"fala {fd.get('id')}")
        if aviso and aviso not in self.avisos:
            self.avisos.append(aviso)
        return float(v) if v is not None else vel

    # --- linha do tempo
    def _layout(self, vel: float, resolvidas: dict, trilha) -> dict:
        t = self.r.get("t0", 0.2)
        self._entrada = ENTRA.achar(self, resolvidas) if getattr(self, "cena_hoje", False) and not getattr(self, "_sem_entrada", False) else None
        if self._entrada:                                       # 23/12: quem abre surge em cena antes de falar: a voz espera
            t = max(t, self._entrada["leva"] / (self._vel_da_fala(self.d["blocos"][0]["falas"][0], vel) or 1.0))
        blocos, voz, cobs, reserva = [], [], [], {}
        janelas_fala, janelas_chave, riso = {}, {}, None
        cob_padrao = self.m.get("cobertura", {}).get("dur_padrao", 2.0)
        for bi, b in enumerate(self.d["blocos"]):
            if bi > 0:
                solto = round(t, 4)
                # só com fala dos dois lados do corte e o respiro de sempre: depois do riso da piada e da imagem muda, a espera é de propósito
                fala_fala = getattr(self, "fala_hoje", False) and voz and any((b["id"], k) in resolvidas for k in range(len(b["falas"]))) \
                    and abs(t - voz[-1]["t1"] - self.r.get("gap_fala", 0.1) - self.r.get("gap_bloco", 0.22)) < 1e-3
                t = self._entrada_na_batida(t, trilha, voz[-1]["t1"]) if fala_fala else self._na_batida(t, trilha)
                # 23/12: a batida empurrava só o bloco seguinte, e a transição tocava antes do corte (o plano que saía voltava à tela)
                if getattr(self, "cena_hoje", False) and blocos[-1]["t1"] == solto:
                    blocos[-1]["t1"] = round(t, 4)
            b0 = t
            for kf, fd in enumerate(b["falas"]):
                rf = resolvidas.get((b["id"], kf))
                if not rf:
                    continue
                if not rf.get("junta_anterior"):
                    t += self._silencio_antes_da_resposta(b["id"], kf)
                f0 = t
                # 16/12 (onda 5, pendência da onda 4): velocidade por trecho. `vel` da fala (1,0 a 1,25) é decisão do diretor
                # para AQUELE trecho; sem o campo, a velocidade do filme (como antes)
                vf = self._vel_da_fala(fd, vel)
                pecas = list(enumerate(zip(rf["pecas"], rf.get("coladas") or [[None, None, None]] * len(rf["pecas"]))))
                ant = voz[-1] if voz else None
                if rf.get("junta_anterior") and ant is not None and ant["chaves"][-1] == (b["id"], kf - 1):
                    # junção (01/12): a fala continua a anterior na fonte, sem pausa: a peça anterior segue até o fim da 1a
                    # peça desta, sem corte interno (o vão da fala anterior some). A peça é UMA: segue na velocidade dela
                    _, ((s0, s1), col) = pecas[0]
                    va = float(ant.get("vel") or vel)
                    f0 = ant["t0"] + (s0 - ant["s0"]) / va
                    ant["s1"] = round(max(ant["s1"], s1), 4)
                    ant["t1"] = round(ant["t0"] + (ant["s1"] - ant["s0"]) / va, 4)
                    ant["chaves"].append((b["id"], kf))
                    ant["colada"] = bool(ant["colada_ini"] or col[1])
                    ant["fade_fim"] = col[2]
                    t = ant["t1"]
                    pecas = pecas[1:]
                for k, ((s0, s1), col) in pecas:
                    t1 = t + (s1 - s0) / vf
                    voz.append({"id": f"{b['id']}.{kf}.{k}", "bloco": b["id"], "fala": fd["id"], "chave": (b["id"], kf), "chaves": [(b["id"], kf)],
                                "fonte": self.fonte_de(rf["clipe"], s0),
                                "clipe": rf["clipe"], "s0": round(s0, 4), "s1": round(s1, 4), "t0": round(t, 4), "t1": round(t1, 4), "vel": vf,
                                "imagem": fd.get("imagem", "misto"), "colada": bool(col[0] or col[1]), "colada_ini": bool(col[0]),
                                "fade_fim": col[2], "fundo_de": fd.get("fundo_de"), "pos": fd.get("pos")})
                    t = t1
                janelas_fala.setdefault(fd["id"], (f0, t, fd.get("imagem", "misto"), b))
                janelas_chave[(b["id"], kf)] = (f0, t)      # 22/12: a mesma fala pode estar em dois blocos; esta é a DESTE bloco
                if rf.get("fala_usada"):                    # cobertura/chip que citam a repetição também acham a janela
                    janelas_fala.setdefault(rf["fala_usada"], janelas_fala[fd["id"]])
                fim_voz, t = t, t + self.r.get("gap_fala", 0.1)
                if (getattr(self, "_piada", None) or {}).get("fecha") == (b["id"], kf):
                    ate_bloco = self.r.get("gap_bloco", 0.22) if kf == len(b["falas"]) - 1 else 0.0
                    r, riso = self._respiro_da_piada(fim_voz, t, ate_bloco, vf, vel, trilha if ate_bloco and bi + 1 < len(self.d["blocos"]) else None)
                    t += r
            for cb in b["cobertura"]:
                if cb.get("sobre") in janelas_fala:
                    cobs.append((cb, b, None))
                else:
                    d = cb.get("dur") or cob_padrao
                    if getattr(self, "cena_hoje", False):   # 23/12: o tempo cede quando o material não tem mais o que mostrar sem repetir
                        d = COBL.reservar(self, cb, d, resolvidas, reserva, ultima=cb is b["cobertura"][-1],
                                          sozinha=not b["falas"] and cb is b["cobertura"][-1] and not any(x[1] is b for x in cobs))
                        if d is None:
                            continue
                    cobs.append((cb, b, (t, t + d)))
                    t += d
            if not b["falas"] and not b["cobertura"]:
                t += cob_padrao
            t += self.r.get("gap_bloco", 0.22)
            # 23/12: quando a imagem da resposta acaba antes do respiro, o corte (e a transição do bloco) é ali
            corte = riso[1] if riso and self._piada["bloco"] == b["id"] and riso[1] < t else t
            blocos.append({"id": b["id"], "funcao": b["funcao"], "intensidade": b["intensidade"], "t0": round(b0, 4), "t1": round(corte, 4)})
        fecho_t = t
        dur = round(fecho_t + self.m["fecho"]["dur"], 4)
        return {"blocos": blocos, "voz": voz, "cobs": cobs, "janelas": janelas_fala, "janelas_chave": janelas_chave, "fecho_t": fecho_t, "duracao": dur,
                **({"riso": riso} if riso else {}), **({"reserva": reserva} if reserva else {})}

    # --- principal
    def _equipe_confirmada(self) -> set:
        """Quem da equipe está de fato no material: voz identificada no catálogo, nome dito numa fala, momento que cita a
        pessoa, ou nome citado pelo dono no pedido. O diretor não inventa quem aparece."""
        apelidos = {"MARCOS": {"marcos"}, "RUAN": {"ruan", "juan"}, "XANDE": {"xande", "alexandre"}}
        ok = set(self.nomes_confirmados)
        for c in self.cat.get("clipes") or []:
            for f in c.get("falas") or []:
                if str(f.get("falante") or "").upper() in EQUIPE:
                    ok.add(str(f["falante"]).upper())
                ditas = set(tokens(str(f.get("texto") or "")))
                ok |= {n for n, ap in apelidos.items() if ap & ditas}
            for mo in c.get("momentos") or []:
                txt = set(tokens(" ".join(str(mo.get(k) or "") for k in ("tipo", "desc", "descricao", "quem"))))
                ok |= {n for n, ap in apelidos.items() if ap & txt}
        return ok & set(EQUIPE)

    def resolver(self) -> dict:
        if SF.ativo(self.d):                                # filme sem fala (M3): a trilha é a espinha, não a voz
            return self._grade(self._formato_no_edl(self._marca_no_edl(self._emendar_musicas(self._sem_fala_sem_conversa(SF.resolver(self))))))
        return self._grade(self._formato_no_edl(self._marca_no_edl(self._calar_musica(self._emendar_musicas(self._resolver_com_fala())))))

    def _grade(self, edl: dict) -> dict:
        """16/12 (onda 4): a grade única de camadas (motor/etapas/camadas.py) no fim de todo caminho: recusa camada que termina
        antes de começar ou de duração zero, tira o rótulo da janela do gancho, desfaz caixa de texto sobreposta no mesmo
        instante. Os avisos vão para o crítico e para a conferência; o rastro das âncoras fica em origem.ancoras."""
        if not isinstance(edl, dict):
            return edl
        n = len(self.avisos)
        if self.contrato5:
            self._linguagem_no_edl(edl)
        if getattr(self, "cena_hoje", False):
            self._camera_viva(edl)                          # com os cortes e a palavra grande da legenda já decididos
            self._rosto_inteiro(edl)
        self._acervo_no_edl(edl)
        self._so_o_dito(edl)                                # 22/12: antes da grade (o texto que sai não empurra os outros)
        # 16/12 (fechamento da 5b, achado do revisor): o produto citado na fala (bloco.produtos -> produto_palavra do kit) é
        # ligado aqui, antes da grade, junto com o campo no schema da direção. Antes o prompt já pedia o campo e o contrato o
        # recusava (remendo pago no Gemini, produto apagado em silêncio no Anthropic). Imagem que não está no projeto, palavra
        # não dita ou nenhum lugar livre: aviso e o filme segue sem o produto.
        # 22/12 (conferência): o nome e o preço na palavra, o placar e a etiqueta em corpo de celular entram ANTES do produto com
        # imagem, que escolhe o lugar dele livre «dos textos no ar». Na ordem de antes a imagem caía em cima da placa e a grade a tirava.
        self._produto_falado(edl)
        try:
            voc = getattr(self, "voc", None) or []
            for a in CAM.produtos_na_palavra(self.d if isinstance(self.d, dict) else {}, edl, vocabulario=voc,
                                             corrigir=lambda t: ortografia_da_casa(aplicar_vocabulario(t, voc))):
                if a not in self.avisos:
                    self.avisos.append(a)
        except Exception as ex:  # noqa: BLE001 - produto nunca derruba a resolução
            self.avisos.append(f"produto citado na fala ficou de fora (erro: {str(ex)[:80]})")
        for a in CAM.arrumar_com_tarjas(self, edl):         # 22/12: a grade e, depois dela, a tarja de nome só com a pessoa na tela
            if a not in self.avisos:
                self.avisos.append(a)
        try:                                                # 22/12: o placar que ficou curto depois da grade sai inteiro (nunca para no meio)
            self.avisos.extend(a for a in PF.conferir_placar(edl) if a not in self.avisos)
        except Exception as ex:  # noqa: BLE001 - a conferência do placar nunca derruba a resolução
            self.avisos.append(f"o placar não foi conferido depois da grade (erro: {type(ex).__name__})")
        try:                                                # 22/12: emoji, seta, destaque, foto, adesivo e ícone (depois da grade)
            from motor.etapas import elementos as ELEM
            self.avisos.extend(a for a in ELEM.do_resolvedor(self, edl) if a not in self.avisos)
        except Exception as ex:  # noqa: BLE001 - elemento nunca derruba a resolução
            self.avisos.append(f"elementos na tela ficaram de fora (erro: {str(ex)[:80]})")
        self._lista_nao_conta_a_piada(edl)
        self._so_o_dito(edl)                                # e depois dos elementos, que também escrevem na tela
        self._tela_com_a_fala(edl)
        self._telas_do_pedido(edl)                          # 30/12: por último: nenhum passo de cima tira o que o dono descreveu
        self._gravar_sfx(edl)
        org = edl.setdefault("origem", {})
        if org.get("avisos") is not self.avisos:
            org.setdefault("avisos", [])
            org["avisos"].extend(a for a in self.avisos[n:] if a not in org["avisos"])
        if self._ancoras:
            org["ancoras"] = list(self._ancoras)
        return self._avisos_em_riscos(edl, n)

    def _telas_do_pedido(self, edl: dict) -> None:
        """30/12: o título, o calendário, o cartão de horário, o coração e a barra das redes que o dono descreveu (motor/telas_pedidas.py)."""
        dono = (getattr(self, "_dono_disse", None) or [{}])[0] or {}
        telas = dono.get("_telas")
        from motor import legenda_pedida as LEG
        from motor import telas_pedidas as TELAS
        if self.cena_hoje:
            LEG.aplicar(edl, dono.get("_legenda"))
        if dono.get("_chaves"):
            TELAS.destacar(edl, dono["_chaves"])
        if not telas:
            return
        from motor.etapas import elementos as ELEM

        def icone(nome):
            i = ELEM.achar_figura(nome, "icones")
            return ELEM.caminho_figura(i, "icones") if i else None
        self.avisos.extend(a for a in TELAS.no_edl(edl, telas, icone=icone) if a not in self.avisos)
        self._banco_cede_ao_painel(edl)

    def _banco_cede_ao_painel(self, edl: dict) -> None:
        """30/12 (prova real: uma criança de costas por baixo do «DESCANSO DA EQUIPE»): onde o dono descreveu o elemento da tela, a imagem de banco
        que a direção pôs no mesmo momento sai e quem fala continua no quadro. Imagem do próprio material fica."""
        from motor.etapas import conserto_local as CL
        paineis = [(float(m["de"]), float(m["ate"])) for m in edl.get("motion") or [] if m.get("modelo") == "quadro_pedido"]
        for p in [p for p in edl.get("planos") or [] if p.get("origem") == "apoio"]:
            if any(a < float(p["t1"]) - 0.05 and b > float(p["t0"]) + 0.05 for a, b in paineis):
                try:
                    saiu = CL.tirar_plano(edl, p["id"])
                except Exception:  # noqa: BLE001 - sem trecho de quem fala para pôr no lugar, a imagem fica
                    saiu = []
                if saiu:
                    self.avisos.append(f"a imagem de banco de {_br(p['t0'], 1)} s saiu: ali o dono pediu um elemento na tela")

    def _tela_com_a_fala(self, edl: dict) -> None:
        """23/12 (noite): o texto grande com o tempo da fala, sem calar nem repetir o que é dito (`etapas/texto_tela.py`). Só o filme novo."""
        if not getattr(self, "cena_hoje", False):
            return
        try:
            from motor.etapas import texto_tela as TT
            self.avisos.extend(a for a in TT.no_edl(edl) if a not in self.avisos)
            if desceram := sorted(m["id"] for m in edl["motion"] if m.get("modelo") == "rotulo" and m.get("id") in getattr(self, "_desceram", ())):
                edl["origem"]["texto_desceu"] = desceram
        except Exception as ex:  # noqa: BLE001 - a régua nova nunca derruba a resolução: o texto fica no tempo da direção
            self.avisos.append(f"o texto grande ficou no tempo da direção (erro: {type(ex).__name__})")

    def _nome_da_casa(self, texto: str, L, onde: str) -> str:
        """23/12 (o fecho mandava para «MERCADO AZUL» e a voz só diz «Novo Mercado Azul»): o texto com o nome da loja como a fala o diz, quando
        ela diz assim todas as vezes, duas ou mais. O texto que o dono escreveu no pedido fica como ele escreveu."""
        nome = (getattr(self, "perfil", None) or {}).get("nome")
        if not getattr(self, "cena_hoje", False) or not nome or not texto:
            return texto
        from motor.etapas import texto_dito as TD
        from motor.etapas import texto_tela as TT
        completo, vezes = TT.nome_completo_dito(self._palavras_filme(L), nome)
        novo, duvida = TT.com_nome_completo(texto, nome, completo, TD.texto_do_dono((getattr(self, "_dono_disse", None) or [{}])[0]),
                                            TT.genero_do_nome(self._palavras_filme(L), completo))
        if novo == texto and not duvida:
            return texto
        if duvida:
            self.avisos.append(f"{onde} «{texto}»: a fala diz «{completo}»; confira o nome da loja")
            return texto
        if vezes < 2:
            self.avisos.append(f"{onde} «{texto}»: a fala diz «{completo}» (uma vez só); confira o nome da loja")
            return texto
        self.avisos.append(f"{onde}: «{texto}» virou «{novo}», o nome da loja como a fala diz as {vezes} vezes")
        return novo

    def _so_o_dito(self, edl: dict) -> None:
        """22/12 (batida de loja: o fecho «OFERTAS IMBATÍVEIS HOJE», que ninguém disse; açougue: o rótulo «CHÃ DE FORA · LOMBO», com a
        palavra em que os dois ouvidos discordam): só vai para a tela o que foi dito com certeza. A régua é uma só
        (`etapas/texto_dito.py`): afirmação de anúncio, nome de produto e palavra disputada sem fonte na fala ou no pedido saem do
        texto, com aviso; o texto com partes («A · B») perde só a parte. Nunca derruba a resolução."""
        try:
            from motor.etapas import texto_dito as TD
            if getattr(self, "_disputadas", None) is None:
                clipes, an = getattr(self, "clipe", None) or {}, getattr(self, "an", None) or {}
                # a palavra que o DIRETOR trocou na fala (`corrigir`: «longo» -> «lombo») também é disputa: ele não ouviu o áudio
                d = self.d if isinstance(getattr(self, "d", None), dict) else {}
                pares = [c for b in d.get("blocos") or [] if isinstance(b, dict) for fd in b.get("falas") or [] if isinstance(fd, dict)
                         for c in fd.get("corrigir") or [] if isinstance(c, dict)]
                # (terceira rodada) `material`: a palavra em disputa que a imagem do material mostra escrita (placa, embalagem) sobe
                self._disputadas = TD.disputadas_no_filme(edl, lambda fid: an.get((clipes.get(fid) or {}).get("arquivo")), corrigidas=pares,
                                                          material=[a for a in an.values() if isinstance(a, dict)]) or []
            perfil = getattr(self, "perfil", None) or {}
            dono, projeto = (self._dono_disse or [{}, ""])[:2]
            notas = TD.aplicar(edl, dono, conhecidas=[projeto, str(perfil.get("nome") or ""), *[str(x) for x in perfil.get("destaque") or []]],
                               disputadas=self._disputadas, vocabulario=getattr(self, "voc", None) or [], avisar=False)
        except Exception as ex:  # noqa: BLE001 - a régua nova nunca derruba a resolução: a montagem e a conferência medem de novo
            notas = [f"a régua do texto dito não rodou ({type(ex).__name__}); a montagem confere antes de montar"]
        self.avisos.extend(f"texto de tela {n}" for n in notas if f"texto de tela {n}" not in self.avisos)

    def _linguagem_no_edl(self, edl: dict) -> None:
        """16/12 (onda 5): rastro da linguagem em `origem.linguagem` (a conferência de variedade e o júri leem a assinatura daqui)
        e a logo conferida no fecho curto: o instante do pouso cabe dentro do fecho de até 2 s (o pouso de 2,2 s do fecho_logo
        era da janela de 4,3 s; desde 16/12 a coreografia do kit encolhe junto com a janela, fecho_logo.js e fecho.js). Fecho
        só de texto ou nenhum: nenhuma logo a conferir."""
        org = edl.setdefault("origem", {})
        fe = next((m for m in edl.get("motion") or [] if m.get("id") == "fecho"), None)
        org["linguagem"] = {"id": self.ling["id"], "fecho": getattr(self, "_fecho_tipo", "logo"),
                            "fecho_dur": round(float(edl.get("duracao") or 0) - float(fe["de"]), 3) if fe else 0.0,
                            "legenda": dict(getattr(self, "_leg_estilo", {}) or {})}
        vt = {fd["id"]: LING.velocidade_trecho(fd["vel"], "")[0] for b in self.d.get("blocos") or [] for fd in b.get("falas") or []
              if fd.get("vel") is not None and LING.velocidade_trecho(fd["vel"], "")[0] is not None}
        if vt:
            org["vel_trechos"] = vt
        qa = edl.setdefault("qa", {})
        if not fe or fe.get("modelo") == "cartao_tipo" or getattr(self, "_fecho_tipo", "logo") != "logo":
            qa["logos"] = []
            return
        dur_f = max(0.1, float(edl.get("duracao") or 0) - float(fe["de"]))
        # 16/12 (fechamento da onda 5, achado do revisor): o instante segue o pouso REAL da coreografia do kit encolhida para a
        # janela (fecho_logo: STUDIO assenta em 1,99 x k, k = janela/4,3 com piso de 1,4 s; fecho: pouso em 1,25 x k, k =
        # janela/3,25 com piso de 0,45), mais uma folga de 0,15 s; antes 0,85 x janela caía com a última letra chegando.
        if fe.get("modelo") == "fecho":
            pouso = 1.25 * min(1.0, max(0.45, dur_f / 3.25))
        else:
            pouso = 1.99 * min(1.0, max(1.4, dur_f) / 4.3)
        t_logo = float(fe["de"]) + min(dur_f - 0.05, pouso + 0.15)
        for lo in qa.get("logos") or []:
            lo["t"] = round(min(float(lo["t"]), t_logo), 3)

    # --- acervo no filme: filtro de cor (LUT) e textura (16/12, onda 5b)
    ACERVO_TIPOS = ("lut", "textura")

    def _itens_acervo(self) -> dict[str, dict[str, dict]]:
        """{tipo: {id: ficha}} do que pode entrar (ativo, licença válida, com chave de arquivo). Sem `acervo` de quem chama, lê a
        biblioteca do servidor (motor.biblioteca.acervo_valido); qualquer erro vira acervo vazio (o filme sai sem filtro)."""
        memo = self.__dict__.get("_acervo_memo")
        if memo is not None:
            return memo
        fonte = self.acervo
        if fonte is None:
            try:
                import pathlib
                import types

                from motor import biblioteca as BIB
                from motor import config as CONFIG
                # só a pasta de dados (a ficha mora em <dados>/biblioteca/<tipo>s.json): sem montar a Config inteira
                cfg = types.SimpleNamespace(dados=pathlib.Path(CONFIG._env("EDITOR_DADOS", str(CONFIG.RAIZ_REPO / "dados"))))
                fonte = {t: BIB.acervo_valido(cfg, t)[0] for t in self.ACERVO_TIPOS}
            except Exception:  # noqa: BLE001 - biblioteca ilegível não derruba a resolução: sem filtro e sem textura
                fonte = {}
        memo = {t: {str(i["id"]): i for i in (fonte.get(t) or []) if isinstance(i, dict) and i.get("id") and i.get("chave")
                    and i.get("ativo", True) is not False} for t in self.ACERVO_TIPOS}
        self.__dict__["_acervo_memo"] = memo
        return memo

    def _acervo_item(self, tipo: str, pedido, padrao, quem: str):
        """Entrada do EDL para um tipo: a escolha da direção (id do acervo), senão o padrão da linguagem. Devolve a entrada,
        "nenhum" (a direção desligou) ou None (nada). Item pedido que não está no acervo do servidor: aviso, e vale o padrão da
        linguagem (se existir); o padrão que não existe some em silêncio (o filme sai como hoje)."""
        itens = self._itens_acervo()[tipo]
        nome = "filtro de cor" if tipo == "lut" else "textura"
        escolha, de = None, None
        if isinstance(pedido, str):
            pedido = {"id": pedido}
        if isinstance(pedido, dict) and pedido.get("id"):
            pid = str(pedido["id"])
            if pid == "nenhum":
                return "nenhum"
            if pid in itens:
                escolha, de = pedido, "direcao"
            else:
                self.avisos.append(f"{quem}: {nome} «{pid[:40]}» não está no acervo do servidor; segue sem ele"
                                   + (f" (entrou o padrão da linguagem, «{padrao['id']}»)" if padrao and padrao.get("id") in itens else ""))
        if escolha is None and padrao and padrao.get("id") in itens:
            escolha, de = padrao, "linguagem"
        if escolha is None:
            return None
        it = itens[str(escolha["id"])]
        campo, (lo, hi), base = (("intensidade", LING.LUT_INTENSIDADE, LING.LUT_INTENSIDADE_PADRAO) if tipo == "lut"
                                 else ("opacidade", LING.TEXTURA_OPACIDADE, LING.TEXTURA_OPACIDADE_PADRAO))
        v_pad = (padrao or {}).get(campo, base)
        v = escolha.get(campo, v_pad)
        try:
            # 16/12 (fechamento da 5b, achado do revisor): direção fora do schema (ajuste manual, JSON antigo) com null ou texto
            # na força vira aviso e vale a da linguagem; antes float(None) derrubava a resolução inteira
            fv = float(v)
            if fv != fv:                                       # NaN
                raise ValueError(v)
        except (TypeError, ValueError):
            self.avisos.append(f"{quem}: {campo} «{str(v)[:20]}» do {nome} não é número; ficou {float(v_pad):g}")
            fv = float(v_pad)
        x = min(hi, max(lo, fv))
        if abs(x - fv) > 1e-9:
            self.avisos.append(f"{quem}: {campo} {fv:g} d{'o filtro' if tipo == 'lut' else 'a textura'} fora de {lo:g} a {hi:g}; "
                               f"ficou {x:g}")
        if de == "direcao" and padrao and str(escolha["id"]) == str(padrao.get("id")) and abs(fv - float(v_pad)) < 1e-9:
            de = "linguagem"                                   # o padrão gravado na direção nova (abaixo) continua sendo dela
        if tipo == "lut":
            teto = float(it.get("intensidade") or 1.0)         # a ficha do acervo pode limitar o filtro (ex.: P&B a 0,8)
            return {"id": it["id"], "chave": it["chave"], "intensidade": round(min(x, teto), 3), "de": de}
        return {"id": it["id"], "chave": it["chave"], "mistura": it.get("mistura") or "overlay", "opacidade": round(x, 3),
                "midia": it.get("midia") or "imagem", "de": de}

    def _acervo_no_edl(self, edl: dict) -> None:
        """`edl.acervo` (16/12, onda 5b): filtro de cor e textura do filme e por bloco. A direção escolhe por id do acervo em
        `acervo` (filme) ou `bloco.acervo`; sem escolha, o padrão da linguagem (linguagens.acervo_padrao), só se o item existe na
        biblioteca. Bloco com {"id": "nenhum"} desliga ali. Direção sem `acervo` e sem linguagem: o EDL sai sem o campo, igual ao
        de hoje (a montagem não muda um pixel)."""
        d = self.d if isinstance(self.d, dict) else {}
        filme = d.get("acervo") if isinstance(d.get("acervo"), dict) else {}
        blocos = {b.get("id"): b["acervo"] for b in d.get("blocos") or [] if isinstance(b, dict) and isinstance(b.get("acervo"), dict)}
        # 16/12 (fechamento da 5b, achado do revisor): o padrão da linguagem só vale para direção do contrato 5b, isto é, a que
        # traz o campo `acervo` (mesmo vazio) ou a recém-escrita pelo diretor (exigir_ancora=True, o mesmo sinal de "direção
        # nova" da onda 4). Direção da onda 5 já entregue (com `linguagem`, sem `acervo`) re-resolve SEM filtro e sem grão: a
        # imagem do filme não muda sozinha numa remontagem só porque o acervo subiu ao servidor.
        nova = bool(getattr(self, "exigir_ancora", False))
        padrao = LING.acervo_padrao(self.ling) if (self.contrato5 and ("acervo" in d or nova)) else {}
        if not filme and not blocos and not any(padrao.values()):
            return
        out: dict = {}
        for t in self.ACERVO_TIPOS:
            e = self._acervo_item(t, filme.get(t), padrao.get(t), "acervo do filme")
            if isinstance(e, dict):
                out[t] = e
        if nova and any(padrao.values()):
            self._gravar_acervo_na_direcao(filme, out, padrao)
        no_edl = {p.get("bloco") for p in edl.get("planos") or []}
        por_bloco: dict = {}
        for bid, ped in blocos.items():
            if bid not in no_edl:
                self.avisos.append(f"bloco {bid}: acervo pedido, mas o bloco não tem plano no filme; ignorado")
                continue
            x: dict = {}
            for t in self.ACERVO_TIPOS:
                if t not in ped:
                    continue                                 # sem o tipo: herda o do filme
                e = self._acervo_item(t, ped[t], None, f"bloco {bid}")
                if e == "nenhum":
                    x[t] = None
                elif isinstance(e, dict):
                    x[t] = e
            if x:
                por_bloco[str(bid)] = x
        if por_bloco:
            out["blocos"] = por_bloco
        if out:
            edl["acervo"] = out

    def _gravar_acervo_na_direcao(self, filme: dict, out: dict, padrao: dict) -> None:
        """16/12 (fechamento da 5b): na direção nova, o que o padrão da linguagem decidiu fica GRAVADO na direção (como a
        `linguagem` e a `vel_fala` em direcao.py): o tipo que entrou pelo padrão vira escolha explícita, e o que não entrou (item
        ainda fora do servidor) vira {"id": "nenhum"}. A direção guardada re-resolve igual ao filme entregue, mesmo que o acervo
        mude depois. Escolha válida do diretor fica como está."""
        novo = {k: v for k, v in filme.items()}
        for t in self.ACERVO_TIPOS:
            e = out.get(t)
            campo = "intensidade" if t == "lut" else "opacidade"
            if isinstance(e, dict) and e.get("de") == "linguagem" and padrao.get(t):
                novo[t] = {"id": padrao[t]["id"], campo: padrao[t][campo]}
            elif not isinstance(e, dict) and t not in filme:
                novo[t] = {"id": "nenhum"}
        for alvo in {id(x): x for x in (self.d, self._direcao_entrada) if isinstance(x, dict)}.values():
            alvo["acervo"] = {k: dict(v) if isinstance(v, dict) else v for k, v in novo.items()}

    # --- âncora na palavra (16/12)
    def _palavras_filme(self, L) -> list[list]:
        """Todas as palavras ditas no tempo do filme [t0, t1, texto, bloco] (sem o corte por confiança da legenda: a âncora
        precisa achar também o nome que o reconhecimento duvidou)."""
        if self._pal_filme_memo is not None and self._pal_filme_memo[0] is L:
            return self._pal_filme_memo[1]
        out = []
        res = getattr(self, "_resolvidas", None) or {}
        for v in L["voz"]:
            for p in (_palavras_da_peca(v, res) if res else []):
                t0 = v["t0"] + (max(p[0], v["s0"]) - v["s0"]) / v["vel"]
                t1 = v["t0"] + (min(p[1], v["s1"]) - v["s0"]) / v["vel"]
                out.append([round(t0, 3), round(max(t1, t0 + 0.06), 3), str(p[2]), v["bloco"]])
        out.sort(key=lambda w: w[0])
        self._pal_filme_memo = (L, out)
        return out

    def _ancorar(self, na_palavra: str, quem: str, L, perto: float, janela: tuple[float, float] | None) -> tuple[float, dict]:
        """Instante do grafismo: início da palavra - 0,1 s. Palavra não achada: aviso e o começo da frase mais próxima."""
        corr = lambda t: ortografia_da_casa(aplicar_vocabulario(t, self.voc))      # noqa: E731 - a mesma correção da legenda
        a = CAM.achar(na_palavra, self._palavras_filme(L), perto=perto, janela=janela, vocabulario=self.voc, corrigir=corr)
        t = CAM.instante(a)
        if not a["achou"]:
            self.avisos.append(f"{quem}: «{na_palavra}» não foi achada na fala; entrou no começo da frase mais próxima ({_br(t)} s)")
        elif a.get("motivo"):
            self.avisos.append(f"{quem}: «{na_palavra}» {a['motivo']} ({_br(a['t'])} s)")
        reg = {"quem": quem, "na_palavra": na_palavra, "t_palavra": a["t"] if a["achou"] else None, "t": t, "achou": a["achou"],
               **({"ouvida": a["texto"]} if a["achou"] and a.get("texto") else {})}
        self._ancoras.append(reg)
        return t, {"na_palavra": na_palavra, "t_palavra": reg["t_palavra"], "achou": a["achou"]}

    def _formato_no_edl(self, edl: dict) -> dict:
        """15/12 (item 11): grava o formato pedido em `origem.formato_pedido` (a conferência `formato` reprova o filme que sair
        em outra proporção) e põe a legenda do caminho sem fala na zona do formato (lá o y vem direto do modelo)."""
        if isinstance(edl, dict):
            edl.setdefault("origem", {})["formato_pedido"] = self.razao
            leg = edl.get("legendas")
            if SF.ativo(self.d) and isinstance(leg, dict) and isinstance(leg.get("y"), (int, float)):
                leg["y"] = self._y(leg["y"])
        return edl

    def _marca_no_edl(self, edl: dict) -> dict:
        """15/12 (C1): a última trava da marca. Grava o perfil em `origem.marca` (a conferência lê a dona dali) e, em peça
        de cliente, tira o que ainda for da casa: o diretor pode ter escrito «@creat.mtt» no fecho ou «SIGA A creat.MTT»
        num rótulo, e o caminho sem fala monta as logos conferidas por conta própria."""
        avisos = MARCA.aplicar_no_edl(edl, self.perfil)
        for a in avisos:
            if a not in self.avisos:
                self.avisos.append(a)
            riscos = edl.setdefault("qa", {}).setdefault("riscos", [])
            if a not in riscos:
                riscos.append(a)
        return edl

    def _logos_conferidas(self, fecho_t: float) -> list[dict]:
        """qa.logos: a logo do fecho (a do perfil) e a do cliente ao lado, quando é peça da casa com parceiro. 15/12: peça
        de cliente sem vetor não tem logo nenhuma no fecho, e nenhuma chave vazia vai para a conferência."""
        t = round(fecho_t + SF.pouso_logo(self.m), 3)
        out = [{"t": t, "chave": self.m["fecho"]["logo"]}] if self.m["fecho"].get("logo") else []
        if (self.d.get("fecho") or {}).get("logo_cliente"):
            out.append({"t": t, "chave": self.chave_logo_cliente(self.d["fecho"]["logo_cliente"])})
        return out

    def _resolver_com_fala(self) -> dict:
        d = self.d
        resolvidas = {}
        for b in d["blocos"]:
            for k, fd in enumerate(b["falas"]):
                rf = self.resolver_fala(fd)
                if rf:
                    resolvidas[(b["id"], k)] = rf
            for cb in b["cobertura"]:
                if cb["m"] not in self.mom:
                    self.problemas.append(f"momento {cb['m']} não existe no catálogo")
            for fd in b["falas"]:
                if fd.get("fundo_de") and fd["fundo_de"] not in self.mom:
                    self.problemas.append(f"fala {fd['id']}: fundo_de {fd['fundo_de']} não existe no catálogo")
        faltam = ancoras_que_faltam(d)
        if faltam and self.exigir_ancora:                  # 16/12: sem âncora é erro da direção, não posição padrão
            self.problemas += ["âncora: " + x for x in faltam]
        elif faltam:
            self.avisos.append(f"direção sem âncora na palavra (contrato de antes de 16/12): {len(faltam)} grafismo(s) na posição "
                               "padrão do bloco")
        if self.problemas:
            raise ErroResolucao(self.problemas)
        if self.fala_hoje:                                 # 23/12: começo no meio da frase, resmungo, repetição e emenda que tropeça
            FL.limpar(self, resolvidas)
        self._resolvidas = resolvidas
        self._vales_todas(resolvidas)
        self._juntar_falas(resolvidas)
        self._marcar_piada(resolvidas)
        d = self.d
        trilha = self._trilha()
        vel = float(d.get("vel_fala") or 1.1)
        L = self._layout(vel, resolvidas, trilha)
        alvo = float(d["duracao_alvo"])
        if L["duracao"] > alvo * 1.10 and vel < 1.2:      # passou de +10% do alvo: acelera a fala (até 1,2x) mirando +5%
            fixo = L["duracao"] - sum(v["t1"] - v["t0"] for v in L["voz"])
            fala_1 = sum(v["t1"] - v["t0"] for v in L["voz"]) * vel
            vel2 = min(1.2, max(vel, fala_1 / max(1.0, alvo * 1.05 - fixo)))
            if vel2 > vel + 0.005:
                self.avisos.append(f"fala acelerada de {vel:.2f}x para {vel2:.2f}x para caber no alvo de {alvo:.0f} s")
                vel = round(vel2, 3)
                L = self._layout(vel, resolvidas, trilha)
        if abs(L["duracao"] - alvo) > 0.1 * alvo:
            self.avisos.append(f"duração {L['duracao']:.1f} s fora de ±10% do alvo {alvo:.0f} s")
        L, planos = ENTRA.planos(self, L, lambda: self._layout(vel, resolvidas, trilha))
        sons = SONS.resolver_seguro(self, L, planos)              # som real pedido pela direção (M6); sem pedido: None, EDL igual
        motion, fx, sfx = self._motion(L)
        self._titulo_em_batidas(planos, motion, sfx)
        efeitos = self._efeitos(L, planos, motion)            # 17/12 (onda 11): o pulo do gato que vira imagem
        itens_ped = PA_ITENS.itens_do_pedido(d, getattr(self, "_efeitos_rastro", None))   # 17/12 (onda 11, A2): o que a conferência cobra
        if getattr(self, "_piada_ficha", None):              # 23/12: o soco de som cai na última palavra da resposta
            soco, sons_m = self._piada_ficha.pop("_soco"), self.m.get("sfx") or {}
            sfx += [{"t": soco, "som": sons_m.get("drop") or "impacto", "g": -6, "pan": 0},
                    *([{"t": round(soco + 0.35, 3), "som": sons_m["chip"], "g": -12, "pan": 0}] if sons_m.get("chip") else [])]
            sfx.sort(key=lambda x: x["t"])
            for it in itens_ped or []:                       # o olho confere o que a tela mostra: a letra gigante, não o voo até o alto
                if it.get("ref") == self._piada_ficha["efeito"]:
                    alvo = next((e["texto"] for e in efeitos if e["id"] == it["ref"]), "")
                    it["verificar"] = f"«{alvo}» em letra gigante no meio da tela, abaixo do rosto de quem fala, na hora em que é dito"
        self._so_o_efeito_diz(efeitos, motion, sfx)           # 22/12: o texto do efeito não aparece antes dele
        self._texto_cede_ao_apoio(planos, motion)              # 22/12: o texto de outra coisa não fica por cima da imagem de apoio
        self._casar_transicoes(planos, fx, sfx)
        self._variar_sfx(L, sfx)
        ampliados = getattr(self, "_ampliados", {})
        legendas = self._legendas(L, resolvidas)
        try:        # 22/12: a voz de trás da câmera (o segundo ouvido marcou) sai em `vozes`: o estilo de legenda pode dar outra cor a ela
            from motor.etapas.legenda_ouvido import vozes_de_fora
            fora = {cid: ((self.an[self.clipe[cid]["arquivo"]].get("transcricao") or {}).get("ouvido") or {}).get("fora") or []
                    for cid in {v["fonte"] for v in L["voz"]}}
            outras = vozes_de_fora(L["voz"], fora)
            if outras and legendas.get("palavras"):
                legendas["vozes"] = outras
                from motor.etapas.montagem import sentido as SENT      # 22/12: «quatro», «seis» de quem filma nunca são a palavra grande
                pal_l = legendas["palavras"]
                lido = SENT.Leitura(pal_l, SENT.marcas_das_palavras(pal_l))
                for i, w in enumerate(pal_l):
                    if len(w) > 3 and w[3] and SENT.contagem_solta(pal_l, i, (), outras, lido):
                        w[3] = 0
                SENT.prender_troca_de_voz(pal_l, outras)               # a página nunca mistura quem fala com quem filma
        except (KeyError, TypeError, ValueError):
            pass
        if self.contrato5:
            # 16/12 (onda 5): família (o modelo do kit, já decidido pelo estilo), cor da palavra-chave e peso da linguagem ou da
            # direção. `cor_de` diz quem decidiu: a escolha explícita da direção não deve ser desfeita por conserto automático.
            est = dict(self._leg_estilo)
            legendas["corChave"] = est["cor"]
            legendas["estilo"] = {"familia": est["familia"], "peso": est["peso"], "cor": est["cor"],
                                  "cor_de": "direcao" if (self.d.get("legenda_estilo") or {}).get("cor") == est["cor"] else "linguagem"}
        if d.get("letras") and legendas.get("modelo") == "legenda_cinetica":   # chave letra por letra (só no cinético)
            legendas["letras"] = True
        elif d.get("letras"):
            self.avisos.append("letras ficou de fora: a chave letra por letra só existe no estilo cinetico")
        usadas = {v["fonte"] for v in L["voz"]} | {p["fonte"] for p in planos} | {p["cena"]["fundo"]["fonte"] for p in planos if p.get("cena")}
        usadas |= {e["conteudo"]["fonte"] for e in efeitos if e.get("conteudo")}
        tom = self._tom_sala(L)
        if tom:
            usadas.add(tom["fonte"])
        edl = {
            "versao": "1", "projeto": self.projeto,
            "origem": {"encaixe": ENCAIXE,                 # 22/12: com que régua de encaixe este EDL nasceu (direcao.vale_reencaixar)
                       "titulo_efeito": _regua_titulo(),   # 22/12 (revisão): o EDL novo já nasce com a régua do título do efeito
                       "direcao": hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16],
                       "catalogo": self.cat.get("projeto"), "modelo": self.m["id"], "vel_aplicada": vel, "avisos": self.avisos,
                       "conceito": d.get("conceito"), "alem_do_pedido": d.get("alem_do_pedido", []),
                       **({"efeitos_assinatura": self._efeitos_rastro} if getattr(self, "_efeitos_rastro", None) else {}),
                       **({"cena_hoje": True, "montagem_hoje": True} if self.cena_hoje else {}),      # a segunda: montagem/comum.montagem_de_hoje
                       **({"abertura": self._abre} if getattr(self, "_abre", None) else {}),                      # 23/12: a medida do 1o quadro
                       **({"piada": self._piada_ficha} if getattr(self, "_piada_ficha", None) else {}),          # 23/12: efeitos.desenhar_piada
                       **({"texto_cedeu": self._texto_cedeu} if getattr(self, "_texto_cedeu", None) else {}),      # 22/12: broll_frase._devolver_texto
                       **({"itens_pedido": itens_ped} if itens_ped else {}),
                       **({"vozes": self.vozes} if getattr(self, "vozes", None) else {}),
                       **({"ampliacao": ampliados} if ampliados else {}),
                       **({"sons_reais": self._sons_reais} if sons is not None else {}),
                       **({"tom_sala": self._tom_info} if self._tom_info is not None else {}),
                       **({"cortes_vale": dict(self._vales)} if self.ouvido is not None else {}),
                       **({"som_direto_mudo": self._som_mudo} if getattr(self, "_som_mudo", None) else {}),
                       # 16/12 (fecho da onda 9): os nomes que a régua da legenda aceitou aqui (vocabulário, perfil) para a
                       # conferência, o portão e o conserto julgarem com a MESMA régua (legenda_palavras.nomes_do_projeto)
                       **({"legenda_nomes": self._legenda_nomes} if getattr(self, "_legenda_nomes", None) else {}),
                       # 23/12: o ajuste direto e a troca de música deste filme aparam o repetido de novo, em vez de devolvê-lo (direcao)
                       **({"sem_diretor": True} if self.fala_hoje and self.sem_diretor else {}), **({"fala_regua": getattr(self, "fala_regua", 1)} if self.fala_hoje else {}),
                       **({"fala_limpa": self._fala_limpa} if getattr(self, "_fala_limpa", None) else {})},
            "formato": dict(self.formato),
            "duracao": L["duracao"], "vel_fala": vel,
            "blocos": L["blocos"],
            "fontes": self._fontes(usadas),
            "voz": [{k: v[k] for k in ("id", "bloco", "fala", "fonte", "s0", "s1", "t0", "t1", "vel")} | {"ganho_db": 0, "limpeza": {"atenuacao_db": 15, "mistura": 0.8, "auto": True},
                     "texto": None} | ({"colada": True} if v.get("colada") else {}) | ({"fade_fim": v["fade_fim"]} if v.get("fade_fim") else {})
                    for v in L["voz"]],
            "planos": planos, "motion": motion, "legendas": legendas, "fx": fx, **({"efeitos": efeitos} if efeitos else {}),
            "trilha": self._trilha_edl(trilha, L), "sfx": sfx, **({"sons_reais": sons} if sons is not None else {}), "tom_sala": tom,
            "master": {"lufs": -14, "tp": -1.0, "crf": 17},
            "qa": {"logos": self._logos_conferidas(L["fecho_t"]),
                   "falas_confirmadas": sorted({fd["id"] for b in d["blocos"] for fd in b["falas"] if fd.get("corrigir")}),
                   "riscos": list(d.get("riscos", [])) + self.avisos},
        }
        if self.fala_hoje:
            FL.marcar_vales(self, edl["voz"], resolvidas)
        for v, vl in zip(edl["voz"], L["voz"]):
            pal_v = _palavras_da_peca(vl, resolvidas)
            fora = desmentidas([p[2] for p in pal_v])
            v["texto"] = " ".join(_limpa(p[2] if k in fora else aplicar_vocabulario(p[2], self.voc)) for k, p in enumerate(pal_v)) or None
        try:
            self._bordas_alheias(edl, L["voz"])
        except Exception as e:  # noqa: BLE001 - a guarda nova nunca derruba a resolução: o portão mede de novo antes de montar
            self.avisos.append(f"a régua da fala alheia na borda não rodou ({type(e).__name__}); o portão mede antes de montar")
        self._sem_voz_sobreposta(edl)
        self._raiz_tirar(edl)                     # 17/12 (onda 10): passo 3 da raiz da fala colada, antes de montar
        self._regua_do_portao(edl)                # 18/12: a régua do PORTÃO no EDL resolvido, antes de gravar a tentativa
        self._janelas_no_minimo(edl)              # 22/12: depois de todo corte, a janela ainda tem tempo de mostrar a ação
        if any(p.get("origem") == "apoio" for p in edl["planos"]):          # 22/12: o crítico lê os avisos
            from motor.etapas.qa import cobertura_sintonia as COB
            self.avisos.extend(a for a in COB.apoio_sobre_oferta(edl) if a not in self.avisos)
        return edl

    def _regua_do_portao(self, edl: dict) -> None:
        """18/12 (p_03f1398673, 6 provas: «gestão» em C03 126,81 s, o portão via a fala continuando até 127,18 s e a régua daqui,
        pela transcrição, não via nada): no EDL resolvido roda a MESMA régua de fala do portão (`regua_portao`: os cortes pelo som
        da montagem e a fala cortada pelas funções da conferência, sobre os envelopes das fontes que o `ouvido` já leu) e cada
        ponta reprovada sobe a escada determinística (juntar com a vizinha, vale medido, recuo sem frase pendurada, tirar a peça),
        re-medindo depois de cada degrau. Sem diretor, sem tentativa, sem ler a memória da linhagem. EDITOR_REGUA_PORTAO=0 desliga."""
        import os
        if self.ouvido is None or not edl.get("voz") or (os.environ.get("EDITOR_REGUA_PORTAO") or "1").strip() == "0":
            return
        from motor.etapas import regua_portao as RP
        try:
            envs, offs, pals = {}, {}, {}
            for fid in sorted({v["fonte"] for v in edl["voz"]}):
                ev = self._env(fid)
                if ev is None:
                    continue
                envs[fid], offs[fid] = ev[0], ev[1]
                pals[fid] = self.pal(fid.partition("_")[0])
            if not envs:
                return
            rel = RP.fechar(edl, envs, offs, pals, aceita=self._aceita_dialogo(envs, offs, pals), varias=self.vozes == "varias")
        except Exception as e:  # noqa: BLE001 - a régua a mais nunca derruba a resolução: o portão mede de novo antes de montar
            self.avisos.append(f"a régua do portão no resolvedor não rodou ({type(e).__name__}); o portão mede antes de montar")
            return
        if not rel["acoes"] and not rel["restam"]:
            return
        o = edl.setdefault("origem", {})
        o[RP.ORIGEM] = rel
        for a in rel["acoes"]:
            nota = f"voz {a['id']} ({a['ponta']}): {a['nota']} (régua do portão, antes de montar)"
            self.avisos.append(nota)
            if a["degrau"] == "tirar":
                self._vales["tirados_raiz"] = self._vales.get("tirados_raiz", []) + [
                    {"fala": a.get("fala"), "id": a["id"], "ponta": a["ponta"], "fonte": a.get("fonte"), "regua": "portao"}]
        if self.ouvido is not None:
            self._vales["reprovaveis"] = RP.para_reprovaveis(edl, rel)
            self._vales["regua_portao"] = len(rel["acoes"])
            o["cortes_vale"] = dict(self._vales)
        o["avisos"] = self.avisos

    def _aceita_dialogo(self, envs: dict, offs: dict, pals: dict):
        """No diálogo (vozes "varias"), a régua do diálogo do portão (`qa.fala_cortada.colada_em_outra`: corte no vale, palavra
        inteira e a fala colada de OUTRA pessoa pela assinatura ou altura da voz), com o áudio do `ouvido`. Fora dele: None."""
        if self.vozes != "varias":
            return None
        from motor.etapas.qa import fala_cortada as FC
        audio = getattr(self.ouvido, "audio", None)
        assinador = getattr(self.ouvido, "assinador", None)
        res = self

        class _Conf:                                          # o mínimo da Conferência que `colada_em_outra` lê
            cfg = None
            _assinador = assinador() if assinador else None

            def audio_fonte(self, fid, sr):
                ev = res._env(fid)
                x = audio(ev[2]) if audio and ev is not None else None
                if x is None:
                    raise FileNotFoundError(fid)
                return x, ev[1]
        conf = _Conf()

        def aceita(v: dict, onde: str):
            try:
                return FC.colada_em_outra(conf, v, onde, envs[v["fonte"]], float(offs.get(v["fonte"], 0.0)), pals.get(v["fonte"]))
            except Exception as e:  # noqa: BLE001 - sem medir a voz, a ponta fica reprovada (o portão mede de novo)
                return False, f"sem medir a voz ({type(e).__name__})"
        return aceita

    def _bordas_alheias(self, edl: dict, voz_l: list[dict]) -> None:
        """16/12 (onda 8, item b; Super Kal v8/v9: a B10.0.1 saiu do resolvedor terminando em «não foi, meu irmão, que», de outra
        pessoa, e a B6.0.0 ganhou no conserto «deixa eu ver aqui, já baixa»). Depois de o texto de cada peça existir, cada ponta
        passa pela régua da fala alheia (`bordas_alheias_do_edl`): com prova de outra pessoa (a marca medida no corte no vale,
        `_marcar_outra`, ou a medida da conferência agora), a ponta sai de cima da fala alheia quando há ponto que passe na régua
        da conferência; sem ponto, o trecho fica marcado em `origem.cortes_vale.alheias` e o portão segura antes de montar."""
        if self.ouvido is None or not edl.get("voz"):
            return
        from motor.etapas.qa import fala_cortada as FC
        from motor.etapas.qa import voz_externa as VE
        clipe = {v["id"]: vl.get("clipe") for v, vl in zip(edl["voz"], voz_l)}
        audio = getattr(self.ouvido, "audio", None)
        assinador = getattr(self.ouvido, "assinador", None)
        marcas = {(m.get("fala"), m.get("ponta")): m.get("motivo") for m in self._vales.get("outras") or []}

        def medir(v):
            ev, cid = self._env(v["fonte"]), clipe.get(v["id"])
            return (ev[0], ev[1], self.pal(cid)) if ev is not None and cid else None

        def outra(v, lado, al):
            if marcas.get((v.get("fala"), lado)):
                return marcas[(v.get("fala"), lado)]
            ev = self._env(v["fonte"])
            xa = audio(ev[2]) if audio and ev is not None else None
            if xa is None:
                return None
            off, s0, s1, lim = ev[1], float(v["s0"]), FC.fim_na_fonte(v), float(al["limite"])
            dono = (max(s0, lim), min(s1, lim + FC.TRECHO_MAX_S)) if lado == "inicio" else (max(s0, lim - FC.TRECHO_MAX_S), min(s1, lim))
            eh, quem = FC.outra_pessoa(VE._trecho(xa, AV.SR, dono[0] - off, dono[1] - off),
                                       VE._trecho(xa, AV.SR, al["s"][0] - off, al["s"][1] - off), AV.SR, assinador() if assinador else None)
            return quem if eh else None
        r = bordas_alheias_do_edl(edl, medir, outra, varias=self.vozes == "varias")
        for vid, pts in r["forcar"].items():
            self.avisos.append(f"voz {vid}: a ponta saiu de cima de fala de outra pessoa ("
                               + ", ".join(f"{'começo' if k == 's0' else 'fim'} em {_br(x)} s" for k, x in sorted(pts.items())) + ")")
        for m in r["marcas"]:
            self._vales.setdefault("alheias", []).append(m)
            self.avisos.append(f"voz {m['id']}: {m['motivo']}; sem ponto de corte que passe na régua da conferência: o portão segura "
                               "antes de montar e o conserto troca a saída")
        if r["forcar"] or r["marcas"]:
            edl.setdefault("origem", {})["cortes_vale"] = dict(self._vales)

    def _sem_voz_sobreposta(self, edl: dict) -> None:
        """01/12: nenhuma peça de voz por cima de outra no filme (a montagem soma as duas: voz em dobro e pico alto). Sobreposição
        pequena (junção, arredondamento) é separada como na montagem: a peça de trás anda para depois da anterior, sem cortar
        palavra, e o resto do filme acompanha (aviso). Maior que SOBREPOE_MAX: o layout errou, o EDL é recusado."""
        from motor.etapas.montagem import cortes as CORTES
        from motor.etapas.montagem import voz as VZ
        sob = VZ.sobreposicoes(edl.get("voz") or [])
        if not sob:
            return
        grandes = [x for x in sob if x["s"] > SOBREPOE_MAX]
        if grandes:
            raise ErroResolucao([f"voz {x['depois']} começa {_br(x['s'])} s antes do fim de {x['antes']} (sobreposta no filme: a voz "
                                 "sairia em dobro)" for x in grandes])
        CORTES.separar_sobrepostas(edl)

    def _juntar_falas(self, resolvidas: dict) -> None:
        """Junção (01/12): falas seguidas no mesmo bloco, da mesma fonte, sem palavra entre elas na transcrição e sem pausa que dê
        corte limpo (as pontas no vale se encostam, ou uma delas ficou colada) viram UMA peça contínua: a segunda ganha
        `junta_anterior` e o _layout estende a peça anterior por ela, sem corte interno. Depois avisa as pontas que ficaram coladas."""
        if self.ouvido is None:
            return
        for b in self.d["blocos"]:
            for kf in range(1, len(b["falas"])):
                ra, rb = resolvidas.get((b["id"], kf - 1)), resolvidas.get((b["id"], kf))
                if not ra or not rb or ra["clipe"] != rb["clipe"] or "i0" not in ra or "i0" not in rb:
                    continue
                (a0, a1), (b0, _) = ra["pecas"][-1], rb["pecas"][0]
                if self.fonte_de(ra["clipe"], a0) != self.fonte_de(rb["clipe"], b0) or b0 < a0:
                    continue
                if not (ra["i0"] < rb["i0"] <= ra["i1"] + 1) or b0 - a1 > AV.ESTENDER_MAX:
                    continue
                if b0 - a1 < AV.PAUSA_JUNTA or ra["coladas"][-1][1] or rb["coladas"][0][0]:
                    rb["junta_anterior"] = True
                    ra["coladas"][-1][1] = rb["coladas"][0][0] = ra["coladas"][-1][2] = None
                    self._vales["juncoes"] += 1
        for rf in resolvidas.values():
            for k, (ini, fim, _fade) in enumerate(rf.get("coladas") or []):
                for lado, nota in (("inicio", ini), ("fim", fim)):
                    if nota:
                        self._vales["coladas"] += 1
                        self.avisos.append(f"fala {rf.get('id')}: {nota}; a peça vai com colada:true (ouvir: a direção ou o jurado "
                                           "decide se troca o trecho)")
                        if "[a conferência reprova:" in nota:
                            # 16/12 (onda 7): a lista que o portão lê (origem.cortes_vale.reprovaveis): a ponta que a conferência
                            # vai reprovar, no tempo da fonte, com a régua. Medida aqui, antes de existir versão.
                            pa, pb = rf["pecas"][k]
                            self._vales.setdefault("reprovaveis", []).append(
                                {"fala": rf.get("id"), "ponta": lado, "fonte": self.fonte_de(rf["clipe"], pa),
                                 "s": round(pa if lado == "inicio" else pb, 3), "motivo": nota})

    # --- imagem
    def _enquadre(self, cid: str, s: float, zoom: float, push: float = 1.02) -> list:
        rostos = self.an[self.clipe[cid]["arquivo"]]["sinais"].get("rostos") or []
        cx, cy = 0.5, 0.45
        if rostos:
            r = min(rostos, key=lambda r: abs(r["t"] - s))
            if abs(r["t"] - s) < 3 and r["caixas"]:
                x, y, w, h = max(r["caixas"], key=lambda c: c[2] * c[3])[:4]
                cx, cy = round(x + w / 2, 3), round(y + h / 2, 3)
        return [[0, round(zoom, 3), cx, cy], [1, round(zoom * push, 3), cx, cy]]

    def _estab(self, cid: str, s0: float, s1: float) -> str:
        tr = self.an[self.clipe[cid]["arquivo"]]["sinais"].get("tremor") or {}
        lim = self.m.get("estab_px", 4.0)
        if any(a < s1 and b > s0 and px > lim for a, b, px in tr.get("trechos") or []):
            return "sim"
        return "sim" if (tr.get("media_px") or 0) > lim else "auto"

    def _cenas(self, cid: str) -> list:
        return self.an[self.clipe[cid]["arquivo"]]["sinais"].get("cenas") or []

    def _cena(self, cid: str, s: float) -> dict | None:
        cenas = self._cenas(cid)
        for c in cenas:
            if c["t0"] <= s <= c["t1"]:
                return c
        # 03/12 (bloco 4): a última cena acaba no último quadro-chave, que pode estar um GOP antes do fim do arquivo. Plano
        # nesse rabo ficava sem cena: look "neutro" e sem balanço, com a cor pulando no corte. Agora vale a cena mais próxima.
        return min(cenas, key=lambda c: max(c["t0"] - s, s - c["t1"], 0.0)) if cenas else None

    def _ambiente(self, cid: str, s: float) -> str:
        """Rótulo de ambiente da análise (o catálogo agrupa clipes por ele; usado no tom de sala)."""
        c = self._cena(cid, s)
        return c["ambiente"] if c and c.get("ambiente") else "neutro"

    def _cor(self, cid: str, s: float) -> str:
        """Look da biblioteca de cor: o do pedido, senão o medido na cena; análise antiga cai no rótulo de ambiente."""
        return self._cor_da_cena(self._cena(cid, s))

    def _cor_da_cena(self, c: dict | None) -> str:
        if self.contrato5:
            # 16/12 (onda 5): cor por bloco (`bloco.cor`, já validada contra a linguagem) > pedido do dono (ambiente) > luz que
            # tem de ser respeitada (noite, palco, sol medidos na cena) > a cor da linguagem. O balanço medido da cena continua.
            look = (self._bloco_dir(self._ctx_bloco).get("cor") if self._ctx_bloco else None)
            if look:
                return look
            if self.ambiente:
                return self.ambiente
            if c and c.get("look") in ("rua_noite", "palco", "rua_dia"):
                return c["look"]
            return (self.ling.get("cor") or {}).get("padrao") or "neutro"
        if self.ambiente:
            return self.ambiente
        if c and c.get("look") in COR.LOOKS:
            return c["look"]
        return c["ambiente"] if c and c.get("ambiente") else "neutro"

    def _balanco(self, cid: str, s: float) -> dict | None:
        """Primárias da cena (mesma correção para todos os planos da cena: sem cor pulando entre cortes)."""
        return self._balanco_da_cena(cid, self._cena(cid, s))

    def _balanco_da_cena(self, cid: str, c: dict | None) -> dict | None:
        if c and c.get("medicao"):
            return COR.balanco(c["medicao"], self._cor_da_cena(c))
        if c:                                                # 03/12 (bloco 4): análise antiga, sem medição: dito, nunca calado
            avisados = self.__dict__.setdefault("_sem_medicao_avisada", set())
            if cid not in avisados:
                avisados.add(cid)
                self.__dict__.setdefault("avisos", []).append(
                    f"{cid}: a análise não tem a medição de cor da cena (análise antiga); vai só com o look, sem o balanço de "
                    "branco e exposição da cena (reanalisar o clipe para ter a correção por cena)")
        return None

    def _cor_cenas(self, cid: str, s0: float, s1: float) -> list:
        """03/12 (bloco 4): plano que atravessa uma troca de cena na fonte. Antes o plano inteiro levava a correção da cena de
        `s0`; agora cada cena seguinte dentro do plano entra aqui com o look e o balanço dela. `s` é o quadro-chave onde a
        análise viu a cena nova e `de` o quadro-chave anterior: o corte real está entre os dois, e o render acha o quadro."""
        if s1 - s0 <= 0.05:
            return []
        cenas = sorted(self._cenas(cid), key=lambda c: c["t0"])
        kfs = sorted(float(q["t"]) for q in (self.an[self.clipe[cid]["arquivo"]].get("derivados") or {}).get("quadros_chave") or [])
        # revisão 03/12 (item 9): sem quadro-chave antes da cena, o chute do intervalo é o intervalo REAL entre os quadros-chave
        # desta análise (mediana); o passo do tremor (outra medida, outra grade) fica só como queda, sem quadros-chave.
        vaos = [y - x for x, y in zip(kfs, kfs[1:]) if y - x > 1e-3]
        passo = float(__import__("statistics").median(vaos)) if vaos else \
            float(((self.an[self.clipe[cid]["arquivo"]]["sinais"].get("tremor") or {}).get("passo")) or 1.0)
        atual = (self._cor(cid, s0), self._balanco(cid, s0))
        out = []
        for c in cenas:
            b = float(c["t0"])
            if not (s0 + 0.02 < b < s1 - 0.02):
                continue
            prox = (self._cor_da_cena(c), self._balanco_da_cena(cid, c))
            if prox == atual:
                continue
            antes = [t for t in kfs if t < b - 1e-3]
            de = antes[-1] if antes else b - passo
            item = {"s": round(b, 4), "de": round(max(0.0, min(de, b)), 4), "cor": prox[0]}
            if prox[1]:
                item["balanco"] = prox[1]
            out.append(item)
            atual = prox
        return out

    def _desfocar(self, cid: str, s0: float, s1: float) -> list:
        return [t["caixa"] for t in self.an[self.clipe[cid]["arquivo"]]["sinais"].get("telas") or [] if t["t0"] < s1 and t["t1"] > s0]

    def _vel_real(self, cid: str, vel: float, efeito: str = "lento") -> float:
        """vel < 1 só se a fonte tem quadros para isso; senão sobe para o mínimo permitido, com aviso (uma vez por clipe)."""
        if vel >= 1.0 - 1e-6:
            return vel
        fps = (self.an[self.clipe[cid]["arquivo"]].get("midia") or {}).get("fps")
        vmin = vel_minima(fps, float(self.formato["fps"]))
        if vel + 1e-6 >= vmin:
            return vel
        avisados = self.__dict__.setdefault("_lenta_avisada", set())
        if (cid, efeito) not in avisados:
            avisados.add((cid, efeito))
            self.avisos.append(f"{cid}: {efeito} a {_br(vel)}x pedida, mas a fonte tem {float(fps or 0):.0f} fps; vai a {_br(vmin)}x "
                               f"(câmera lenta de verdade precisa de {float(self.formato['fps']) * LENTO_FOLGA / vel:.0f} fps)")
        return vmin

    def _limites_da_fonte(self, cid: str, s: float) -> tuple[float, float | None]:
        """(início, fim) do que a fonte tem para o plano que começa em `s`: o trecho, em fonte partida; senão o arquivo inteiro."""
        a = self.an[self.clipe[cid]["arquivo"]]
        trechos = (a.get("derivados") or {}).get("trechos") or []
        d = (a.get("midia") or {}).get("duracao")
        if len(trechos) > 1:
            for t in trechos:
                if t["ini"] - 0.05 <= s and (t.get("fim") is None or s <= t["fim"]):
                    fim = t.get("fim") if t.get("fim") is not None else d
                    return float(t["ini"]), (float(fim) if fim else None)
        return 0.0, (float(d) if d else None)

    def _fim_da_fonte(self, cid: str, s: float) -> float | None:
        return self._limites_da_fonte(cid, s)[1]

    def _cabe_na_fonte(self, planos: list) -> None:
        """09/12 (teste do modo ULTRA no ar): o "sem buraco" estendia o plano além do fim da gravação (C03 tem 6,7 s e o plano
        ia até 10,2 s): imagem congelada e som direto num trecho que não existe, que a conferência não consegue ouvir
        (voz_externa NÃO VERIFICADO em toda versão). Plano de cobertura que não cabe na fonte:
          1. começa mais cedo, dentro do momento escolhido (e até 1 s antes dele);
          2. fonte curta: câmera lenta até caber (o mínimo que a fonte permite);
          3. nem assim: fica como está, sem som direto, com aviso (a imagem segura o último quadro).
        Plano de fala (a imagem acompanha a voz) não muda de lugar: a cauda além da fonte segura o último quadro, como antes."""
        for p in planos:
            cid = p.get("_clipe")
            if not cid or p.get("rampa") or p.get("_cena_ref") is not None:
                continue
            ini, fim = self._limites_da_fonte(cid, p["s0"])
            if not fim:
                continue
            fim -= MARGEM_FIM_FONTE
            dur = p["t1"] - p["t0"]
            vel = float(p.get("vel") or 1.0)
            excesso = p["s0"] + dur * vel - fim
            if excesso <= 1e-3 or dur <= 0:
                continue
            if not p.get("_cob"):
                if p.get("som_direto_db") is not None:
                    p["som_direto_db"] = None
                continue
            s_antes, v_antes = p["s0"], vel
            piso = max(ini, float(p.get("_m0", p["s0"])))             # nunca antes do início do trecho da fonte
            recuo = min(excesso, max(0.0, p["s0"] - piso))            # 1. mais cedo, dentro do momento escolhido
            recuo += max(0.0, min(excesso - recuo, 1.0, p["s0"] - recuo - ini))   # e até 1 s antes dele
            p["s0"] = round(p["s0"] - recuo, 4)
            excesso -= recuo
            if excesso > 1e-3:                                        # 2. fonte curta: câmera lenta até caber
                lenta = self._vel_real(cid, max(0.5, (fim - p["s0"]) / dur))
                if lenta < vel - 1e-3:
                    vel = lenta
                    p["vel"] = round(vel, 4)
                excesso = p["s0"] + dur * vel - fim
            if excesso > 1e-3:                                        # 3. não coube: sem som direto, com aviso
                p["som_direto_db"] = None
                self.avisos.append(f"{cid}: a gravação acaba {_br(round(excesso / max(vel, 1e-6), 1))} s antes do fim do plano em "
                                   f"{_br(round(p['t0'], 1))} s; a imagem segura o último quadro")
            s1 = p["s0"] + dur * vel
            self._ctx_bloco = p.get("bloco")                  # 16/12: a cor refeita é a do bloco do plano
            p["estab"] = self._estab(cid, p["s0"], s1)
            p["desfocar"] = self._desfocar(cid, p["s0"], s1)
            trocas = self._cor_cenas(cid, p["s0"], s1)
            if trocas:
                p["cor_cenas"] = trocas
            else:
                p.pop("cor_cenas", None)
            if abs(p["s0"] - s_antes) > 1e-3:
                # o plano mudou de lugar na fonte: tudo o que dependia do s0 antigo é refeito (revisão de 09/12)
                p["fonte"] = self.fonte_de(cid, p["s0"])
                cx, cy = self._enquadre(cid, p["s0"], 1.0, 1.0)[0][2:4]
                p["enquadre"] = [[k[0], k[1], cx, cy] + list(k[4:]) for k in p.get("enquadre") or []] or p.get("enquadre")
                p["cor"] = self._cor(cid, p["s0"])
                bal = self._balanco(cid, p["s0"])
                if bal:
                    p["balanco"] = bal
                else:
                    p.pop("balanco", None)
            if abs(p["s0"] - s_antes) > 1e-3 or abs(vel - v_antes) > 1e-3:
                self.__dict__.setdefault("_ajustes_fonte", []).append(
                    {"clipe": cid, "t0": round(p["t0"], 2), "s0": [round(s_antes, 2), p["s0"]], "vel": [round(v_antes, 3), round(vel, 3)]})

    def _som_direto_sem_conversa(self, planos: list, voz: list | None = None) -> None:
        """16/12 (onda 7): apoio com conversa no som direto entra MUDO, decidido aqui, antes de montar, com a régua 1b da conferência
        (`audio_vales.conversa_no_som_direto`, a conta de `qa.voz_externa`). O lugar continua soando pela cama (tom de sala difuso,
        sem palavra possível): sai só a banda com gente falando.

        Por que existe (Super Kal p_89aa45e10e): o pedido diz "apoio com conversa entra mudo", a direção pôs `som_direto_db=-20` em
        P00, P04, P05, P06, P11 e P16 (v8 e v9 iguais) e a conferência reprovou P00, P05, P11 e P16 nas duas; o conserto, pela
        regra de 15/12, não silencia o som do lugar, e a mesma reprovação voltou. Agora a conversa nunca chega à montagem.
        Sem ouvido (testes antigos, ferramentas) ou sem áudio da fonte, nada muda (a conferência continua sendo a régua).
        16/12 (fecho; revisão): a exceção `qa.vozes_confirmadas` saiu daqui: a direção não tem "qa" (direcao.schema.json,
        additionalProperties false) e o EDL que este resolvedor monta não leva vozes_confirmadas; ela só existe em EDL escrito à
        mão (POST .../edl), que não passa pelo resolvedor. No diálogo ("varias") só o apoio que com certeza não é a cena
        (`apoio_fora_da_cena`, 16/12 onda 9) é silenciado aqui (ver o corpo)."""
        audio = getattr(self.ouvido, "audio", None) if getattr(self, "ouvido", None) is not None else None
        if audio is None:
            return
        dialogo = getattr(self, "vozes", None) == "varias"
        # 16/12 (fecho; revisão): no diálogo a conferência aceita o som direto da PRÓPRIA cena (voz_externa.cena_do_som_direto, com a
        # sincronia que a montagem só mede depois): silenciar aqui tiraria o som da cena.
        # 16/12 (onda 9): mas o que a conferência decide SÓ PELO EDL já se decide aqui, com a mesma conta (`apoio_fora_da_cena`):
        # nenhuma fala toca junto com o plano (v19 P29, C04 33,01 s: «não é o diálogo: nenhuma fala toca junto com este plano»), ou
        # só falas da MESMA câmera, longe do trecho do som direto (outra cena). Esse apoio com conversa entra mudo já aqui e o portão
        # não barra (antes: portão, conserto e o teto de tentativas gastos para chegar ao mesmo apoio mudo). Com fala de outra câmera
        # tocando junto, a cena só se decide com a sincronia medida: fica para a conferência, como antes.
        memo: dict = {}
        mudos = []
        for p in planos:
            if p.get("som_direto_db") is None:
                continue
            if dialogo and (voz is None or not apoio_fora_da_cena(p, voz)):
                continue                                # sem as falas (quem chama não passou): a conferência decide
            fid = p.get("fonte")
            try:
                info = self._fontes({fid})[fid]
            except Exception:  # noqa: BLE001 - fonte sem cadastro: a conferência diz NÃO VERIFICADO
                continue
            chave = info.get("audio") or info.get("chave")
            if chave not in memo:
                x = audio(chave) if chave else None
                memo[chave] = (x, AV.piso_f0(x)) if x is not None and len(x) else None
            if memo[chave] is None:
                continue
            x, piso = memo[chave]
            vel = float(p.get("vel") or 1.0)
            dur = (float(p["t1"]) - float(p["t0"])) * vel
            conversa = AV.conversa_no_som_direto(x, piso, float(p["s0"]) - float(info.get("offset") or 0.0), dur)
            if conversa:
                p["som_direto_db"] = None
                mudos.append({"t0": round(float(p["t0"]), 2), "fonte": fid, "s0": round(float(p["s0"]), 2),
                              "voz": [[round(float(p["s0"]) + a, 2), round(float(p["s0"]) + b, 2)] for a, b in conversa[:4]]})
        if mudos:
            self._som_mudo = mudos
            self.avisos.append(f"apoio com conversa no som direto entra mudo em {len(mudos)} plano(s) ("
                               + ", ".join(f"{m['fonte']} {_br(m['s0'])} s" for m in mudos[:6]) + "): a cama do lugar fica por baixo")

    def _sem_fala_sem_conversa(self, edl: dict) -> dict:
        """16/12 (onda 7, fecho; revisão: "o conserto de raiz de voz_externa só roda no caminho com fala"): o filme sem fala
        (sem_fala.resolver põe som direto em todo plano com áudio) passa pela mesma régua 1b antes de montar."""
        if isinstance(edl, dict) and edl.get("planos"):
            self._som_mudo = None
            self._som_direto_sem_conversa(edl["planos"], edl.get("voz") or [])
            if getattr(self, "_som_mudo", None):           # o aviso já entra em origem.avisos (a lista é a mesma: R.avisos)
                edl.setdefault("origem", {})["som_direto_mudo"] = self._som_mudo
        return edl

    # --- câmera por momento (16/12, onda 5)
    def _bloco_dir(self, bid) -> dict:
        return next((b for b in self.d.get("blocos") or [] if b.get("id") == bid), {})

    def _camera_tipo(self, bid, pedida: str | None = None) -> str:
        """A câmera do momento: a da fala, a do bloco, o `push` do bloco (aproximar, decisão do diretor) ou a próxima da curva
        da linguagem. punch_auge fora do AUGE marcado vira aviso e a curva; o 1o plano do AUGE ganha o punch quando a linguagem
        usa punch."""
        b = self._bloco_dir(bid)
        auge = LING.bloco_e_auge(self.d, b)
        pedida = pedida or b.get("camera")
        if pedida == "punch_auge" and not auge:
            chave = ("punch_fora", bid)
            if chave not in self.__dict__.setdefault("_cam_avisos", set()):
                self._cam_avisos.add(chave)
                self.avisos.append(f"bloco {bid}: punch só no AUGE marcado (trilha.drop_em); ficou a câmera da linguagem")
            pedida = None
        if pedida:
            return pedida
        if b.get("push"):
            return "aproximar"
        cam = (self.ling or {}).get("camera") or {}
        feitos = self.__dict__.setdefault("_punch_feito", set())
        if auge and cam.get("punch_no_auge") and bid not in feitos:
            feitos.add(bid)
            return "punch_auge"
        curva = [c for c in cam.get("curva") or ["parado"] if c != "punch_auge"] or ["parado"]
        t = curva[self._cam_i % len(curva)]
        self._cam_i += 1
        return t

    def _camera_kf(self, cid: str, s0: float, tipo: str, bid=None, dur: float | None = None) -> list:
        """Quadros-chave da câmera `tipo` no plano. Corte entre dois planos do MESMO take com o mesmo enquadre seria um salto
        (jump cut): o parado vira o parado fechado (ou aberto) só nesse caso, para o corte se ler como corte."""
        cx, cy = self._enquadre(cid, s0, 1.0, 1.0)[0][2:4]
        lado = 1 if self._cam_i % 2 == 0 else -1
        if tipo == "aproximar":
            push = float(self._bloco_dir(bid).get("push") or 1.06)
            kf = [[0, 1.0, cx, cy], [1, round(push, 3), cx, cy]]
        elif tipo == "troca_eixo":
            kf = LING.enquadre("parado", cx, cy, lado)
        else:
            kf = LING.enquadre(tipo, cx, cy, lado)
        ult = self._cam_ultimo
        if ult and ult["clipe"] == cid and abs(kf[0][1] - ult["z"]) < 0.06 and abs(kf[0][2] - ult["x"]) < 0.02:
            if tipo in ("parado", "troca_eixo"):
                kf = LING.enquadre("parado_fechado" if ult["z"] < 1.06 else "parado", cx, cy, lado)
            elif tipo == "afastar":
                pass                                            # começa em 1,14: já se lê como corte
        self._cam_ultimo = {"clipe": cid, "z": kf[-1][1], "x": kf[-1][2]}
        return kf

    def _planos_fala_c5(self, v: dict, base: list, extra: dict, dur: float) -> None:
        """Planos de uma peça de fala no contrato da linguagem (16/12)."""
        fala = next((fd for b in self.d.get("blocos") or [] if b.get("id") == v["bloco"] for fd in b.get("falas") or []
                     if fd.get("id") == v.get("fala")), {})
        pedida = fala.get("camera")
        if "_cena_ref" in extra:                               # pessoa dentro da cena: a pessoa inteira na máscara, sem zoom
            kf = self._camera_kf(v["clipe"], v["s0"], "parado", v["bloco"])
            base.append(self._plano(f"P{len(base)}", v["bloco"], v["t0"], v["t1"], v["clipe"], v["s0"], v["vel"], kf=kf, **extra))
            return
        partes = 1
        if self.d.get("estilo") == "cinema" and dur > PLANO_MAX_CINEMA:
            partes = max(2, round(dur / PLANO_ALVO_CINEMA))
        elif self.d.get("estilo") == "cinetico" and dur > PLANO_MAX_CINETICO:
            partes = max(2, round(dur / PLANO_ALVO_CINETICO))
        for k in range(partes):
            a = v["t0"] + dur * k / partes
            z = v["t0"] + dur * (k + 1) / partes
            s0 = v["s0"] + (a - v["t0"]) * v["vel"]
            tipo = self._camera_tipo(v["bloco"], pedida if k == 0 else None)
            if tipo == "troca_eixo" and z - a >= LING.EIXO_MIN_S:
                # troca de eixo: a 2a metade do plano reenquadra fechado e do outro lado do rosto (lê como outro ângulo)
                meio = (a + z) / 2
                kf = self._camera_kf(v["clipe"], s0, "parado", v["bloco"])
                base.append(self._plano(f"P{len(base)}", v["bloco"], a, meio, v["clipe"], s0, v["vel"], kf=kf, **extra))
                s_m = v["s0"] + (meio - v["t0"]) * v["vel"]
                cx, cy = self._enquadre(v["clipe"], s_m, 1.0, 1.0)[0][2:4]
                kf2 = LING.enquadre("eixo_b", cx, cy, -1 if cx > 0.5 else 1)
                self._cam_ultimo = {"clipe": v["clipe"], "z": kf2[-1][1], "x": kf2[-1][2]}
                base.append(self._plano(f"P{len(base)}", v["bloco"], meio, z, v["clipe"], s_m, v["vel"], kf=kf2, **extra))
                continue
            kf = self._camera_kf(v["clipe"], s0, tipo, v["bloco"], z - a)
            base.append(self._plano(f"P{len(base)}", v["bloco"], a, z, v["clipe"], s0, v["vel"], kf=kf, **extra))

    def _plano(self, pid, bloco, t0, t1, cid, s0, vel=1.0, zoom=1.0, push=1.02, kf=None, **extra) -> dict:
        vel = self._vel_real(cid, vel)
        s1 = s0 + (t1 - t0) * vel
        if kf is None and self.contrato5:
            # 16/12 (onda 5): quem chama sem câmera decidida (caminho sem fala, cobertura) cai na curva da linguagem, nunca no
            # zoom alternado nem no push de 1,02 de antes
            kf = self._camera_kf(cid, s0, self._camera_tipo(bloco), bloco)
        self._ctx_bloco = bloco                                 # cor por bloco (16/12)
        p = {"id": pid, "bloco": bloco, "t0": round(t0, 4), "t1": round(t1, 4), "fonte": self.fonte_de(cid, s0), "s0": round(s0, 4), "vel": round(vel, 4),
             "enquadre": kf if kf is not None else self._enquadre(cid, s0, zoom, push), "estab": self._estab(cid, s0, s1), "cor": self._cor(cid, s0),
             "som_direto_db": None, "desfocar": self._desfocar(cid, s0, s1), "janela": None, "mblur": False,
             # 03/12 (bloco 6): enquadre automático. Na fonte horizontal o render segue o rosto ao longo do plano (reframe.py);
             # o centro de `enquadre` vira a queda sem rosto nem assunto. Fonte vertical: nada muda
             "seguir": "rosto"}
        bal = self._balanco(cid, s0)
        if bal:
            p["balanco"] = bal
        rampa = [r[1] for r in extra.get("rampa") or []]       # a rampa lê a fonte num trecho próprio
        trocas = self._cor_cenas(cid, min([s0] + rampa), max([s1] + rampa))
        if trocas:
            p["cor_cenas"] = trocas
        p.update(extra)
        p["_clipe"] = cid
        self._ctx_bloco = None
        return p

    def _planos(self, L) -> list:
        zooms = self.m.get("intensidade", {})
        intens = {b["id"]: b["intensidade"] for b in self.d["blocos"]}
        desfoca = {b["id"] for b in self.d["blocos"] if b.get("fundo_desfocado")}
        destaca = {b["id"] for b in self.d["blocos"] if b.get("destaque_pessoa")}
        pushes = {b["id"]: float(b["push"]) for b in self.d["blocos"] if b.get("push")}   # 01/12: push-in por bloco (dono: "jogada de câmera")
        base = []
        alterna = 0
        for v in L["voz"]:
            z = zooms.get(str(intens.get(v["bloco"], 3)), {}).get("zoom", 1.0)
            zoom = 1.0 if alterna % 2 == 0 else z                        # corte de escala entre frases da mesma fala
            alterna += 1
            fundo = {**({"desfoque": DESFOQUE_FUNDO} if v["bloco"] in desfoca else {}),
                     **({"destaque": DESTAQUE_PESSOA} if v["bloco"] in destaca else {})}
            extra = {"pessoa": {"pele": PELE_TRATADA}, **({"fundo": fundo} if fundo else {})}   # pele tratada: regra do dono
            if v.get("fundo_de"):
                # 01/12 (pessoa dentro da cena): o falante sai do fundo real e entra no plano de outro momento. Sem corte de
                # escala (a pessoa inteira na máscara) e sem fundo desfocado/destaque (o fundo real não aparece).
                ref = self._ref_cena(v, L)
                if ref is not None:
                    zoom = 1.0
                    extra = {"pessoa": {"pele": PELE_TRATADA}, "_cena_ref": ref}
            dur = v["t1"] - v["t0"]
            if self.contrato5:
                # 16/12 (onda 5): sem alternância automática de zoom e sem a aproximação padrão de 1,02. A câmera de cada momento
                # é a decidida (fala.camera, bloco.camera, bloco.push) ou a curva da linguagem, com planos parados e afastando;
                # punch só no AUGE marcado. Estilos cinema e cinético continuam partindo a frase longa, cada parte com a sua câmera.
                self._planos_fala_c5(v, base, extra, dur)
                continue
            if self.d.get("estilo") == "cinema":
                # 01/12 (formato cinema): ritmo de cinema, sem corte de escala entre frases. Todo plano de fala empurra devagar
                # (1,00 -> 1,06); frase de mais de 5 s vira partes de ~4 s sobre a MESMA fala (o recomeço do push é o corte).
                partes = max(2, round(dur / PLANO_ALVO_CINEMA)) if dur > PLANO_MAX_CINEMA else 1
                for k in range(partes):
                    a = v["t0"] + dur * k / partes
                    b = v["t0"] + dur * (k + 1) / partes
                    base.append(self._plano(f"P{len(base)}", v["bloco"], a, b, v["clipe"], v["s0"] + (a - v["t0"]) * v["vel"], v["vel"], 1.0,
                                            PUSH_CINEMA, **extra))
                continue
            if self.d.get("estilo") == "cinetico" and dur > PLANO_MAX_CINETICO and "_cena_ref" not in extra:
                # 01/12 (dono: "dinamismo"): o editor fazia UM plano por frase e frase de 8 s virava plano de 8 s. No estilo cinético a imagem
                # corta a cada ~3 s com reenquadre (afasta, aproxima): salto de escala sobre a MESMA fala, sem mexer no som.
                partes = max(2, round(dur / PLANO_ALVO_CINETICO))
                for k in range(partes):
                    a = v["t0"] + dur * k / partes
                    b = v["t0"] + dur * (k + 1) / partes
                    zk = 1.0 if alterna % 2 == 0 else max(z, 1.14)     # salto de escala que se lê como corte (1,06 quase não aparece)
                    alterna += 1
                    base.append(self._plano(f"P{len(base)}", v["bloco"], a, b, v["clipe"], v["s0"] + (a - v["t0"]) * v["vel"], v["vel"], zk,
                                            pushes.get(v["bloco"], 1.02), **extra))
                continue
            base.append(self._plano(f"P{len(base)}", v["bloco"], v["t0"], v["t1"], v["clipe"], v["s0"], v["vel"], zoom, pushes.get(v["bloco"], 1.02), **extra))
        if getattr(self, "_entrada", None) and base and base[0]["t0"] > 0:      # 23/12: a entrada é do plano de quem fala, não da cobertura que vier por cima
            base[0].update(s0=round(max(0.0, base[0]["s0"] - base[0]["t0"] * base[0]["vel"]), 4), t0=0.0)
        cobertos = []
        som = self.m.get("cobertura", {}).get("som_direto_db", {})
        lento = self.m.get("cobertura", {}).get("lento_vel", 0.5)
        por_fala = {}
        for cb, b, faixa in L["cobs"]:
            por_fala.setdefault(cb.get("sobre") if faixa is None else id(cb), []).append((cb, b, faixa))
        for chave, itens in por_fala.items():
            if itens[0][2] is not None:
                cb, b, (t0, t1) = itens[0]
                cobertos.append(self._cob(cb, b, t0, t1, som, lento, (base, cobertos, L, False)))
                continue
            f0, f1, imagem, b = L["janelas"][chave]
            span = f1 - f0
            if imagem == "cobertura":
                passo = span / len(itens)
                faixas = [(f0 + k * passo, f0 + (k + 1) * passo) for k in range(len(itens))]
            else:
                t = f0 + max(0.8, 0.35 * span) if span > 2.0 else f0
                faixas = []
                for cb, _, _ in itens:
                    d = cb.get("dur") or min(2.0, span)
                    faixas.append((t, min(f1, t + d)))
                    t += d
            faixas = self._cob_na_palavra(itens, faixas, f0, f1, L)
            for (cb, b, _), (t0, t1) in zip(itens, faixas):
                if self.cena_hoje and not cb.get("apoio"):
                    t1 = COBL.fim_da_frase(self, cb, t0, t1, L)
                if t1 - t0 >= 0.25:
                    c = self._cob(cb, b, t0, t1, som, lento, (base, cobertos, L, True))
                    if c is not None:
                        cobertos.append(c)
        # cobertura recorta o plano do falante (o depois continua a fonte no ponto certo)
        planos = base
        if self.cena_hoje:
            self._sem_lasca(cobertos, base, L)
            COBL.acertar(self, base, cobertos, L)
        for c in sorted(cobertos, key=lambda p: p["t0"]):
            novos = []
            for p in planos:
                if p["t1"] <= c["t0"] or p["t0"] >= c["t1"] or p.get("_cob"):
                    novos.append(p)
                    continue
                if p["t0"] < c["t0"]:
                    novos.append(dict(p, t1=c["t0"]))
                if p["t1"] > c["t1"]:
                    depois = dict(p, t0=c["t1"], s0=round(p["s0"] + (c["t1"] - p["t0"]) * p["vel"], 4))
                    if self.contrato5 and LING.movimento(p.get("enquadre")) in ("punch", "afastar", "aproximar"):
                        # 16/12 (onda 5): o resto do plano depois do apoio não repete o movimento (dois punches, dois afastar):
                        # segue parado no enquadre em que o movimento terminou
                        kz = p["enquadre"][-1]
                        depois["enquadre"] = [[0, kz[1], kz[2], kz[3]], [1, kz[1], kz[2], kz[3]]]
                    novos.append(depois)
            novos.append(c)
            planos = sorted(novos, key=lambda p: p["t0"])
        # sem buraco: estende o plano anterior (a fonte continua) até o próximo; o último vai até o fim (fundo do fecho)
        out = []
        for p in planos:
            if out and p["t0"] > out[-1]["t1"] + 1e-4:
                out[-1]["t1"] = p["t0"]
            if out and p["t0"] < out[-1]["t1"] - 1e-4:
                p = dict(p, t0=out[-1]["t1"])
                if p["t1"] - p["t0"] < 0.05:
                    continue
            out.append(p)
        if out:
            if out[0]["t0"] > 0:
                p = out[0]
                p["s0"] = round(max(0.0, p["s0"] - p["t0"] * p["vel"]), 4)
                p["t0"] = 0.0
            out[-1]["t1"] = L["duracao"]
            if self.contrato5 and LING.movimento(out[-1].get("enquadre")) == "parado":
                # 16/12 (onda 5): o plano que fica por baixo do fecho nunca parado (fecho de até 2 s, com movimento)
                k0 = out[-1]["enquadre"][0]
                out[-1]["enquadre"] = LING.enquadre("afastar", k0[2], k0[3])
        if self.cena_hoje:                                 # 23/12: a abertura e o trecho morto, com medida (filme de antes sai igual)
            self._voz_no_ar = L["voz"]
            self._abertura(out)
            self._cobertura_sem_chicote(out)
            self._sem_trecho_morto(out, L)
        self._cabe_na_fonte(out)
        self._qualidade_planos(out)
        self._ampliados = {}
        for k, p in enumerate(out):
            p["id"] = f"P{k:02d}"
            p.pop("_cob", None)
            p.pop("_livre", None)
            p.pop("_m0", None)
            p.pop("_clipe", None)
            ref = p.pop("_cena_ref", None)
            if ref is not None:
                self._ctx_bloco = p.get("bloco")
                p["cena"] = self._cena_do_plano(ref, p["t0"], p["t1"])
                self._ctx_bloco = None
            amp = p.pop("_amp", 1.0)
            if amp > 1.0 + 1e-3:
                self._ampliados[p["id"]] = amp
            p["t0"], p["t1"] = round(p["t0"], 4), round(p["t1"], 4)
        self._marcar_apoio(out)                             # 22/12: antes de ouvir o som direto (o apoio de fora é mudo)
        self._som_direto_sem_conversa(out, L.get("voz"))   # 16/12 (onda 7): depois dos ids finais; onda 9: com as falas (diálogo)
        # Aviso só pela ampliação do FORMATO (fonte horizontal recortada para 9:16, fonte menor que a saída): o zoom
        # criativo do enquadre (intensidade, punch) é escolha da direção, fica só em origem.ampliacao. Senão todo filme
        # sairia com aviso, e os avisos vão para o crítico (chamada paga) e para as 5 vagas do evento da etapa.
        for cid in sorted(self._amp):
            fmt = self._ampliacao(cid) or 1.0
            if fmt > 1.0 + 1e-3:
                m = self.an[self.clipe[cid]["arquivo"]]["midia"]
                self.avisos.append(f"{cid}: o recorte amplia a fonte {_br(fmt)}x ({m['w']}x{m['h']} para "
                                   f"{self.formato['w']}x{self.formato['h']}; até {_br(self._amp[cid])}x com o enquadre); "
                                   "acima de 1,0 a imagem perde nitidez")
        return out

    def _cob_na_palavra(self, itens: list, faixas: list, f0: float, f1: float, L) -> list:
        """16/12 (onda 4): apoio e zoom de impacto com `na_palavra` entram na palavra - 0,1 s, dentro da janela da fala (`sobre`),
        com a duração pedida. O som pontual do momento herda a âncora quando a cobertura não tem a dela (o som cai no plano do
        momento, que agora está na palavra). Sem âncora, a faixa de sempre. Faixas que se cruzariam: a de antes acaba onde a
        seguinte começa (nenhuma imagem de apoio por cima de outra)."""
        sons_na = {}
        for bb in self.d.get("blocos") or []:
            for so in bb.get("sons") or []:
                if so.get("papel") == "pontual" and so.get("na_palavra") and so.get("m"):
                    sons_na.setdefault((bb["id"], so["m"]), so["na_palavra"])
        novas, mexeu = [], False
        palavra_do_apoio: dict[int, float] = {}
        registro: dict[int, dict] = {}                        # 22/12: o que cada imagem mostra, para o texto de tela de outra coisa
        for (cb, b, _), (a, z) in zip(itens, faixas):
            na = cb.get("na_palavra") or sons_na.get((b["id"], cb["m"]))
            if cb.get("apoio") or cb.get("cena"):            # 22/12: a cena do próprio material entra pela mesma receita aprovada
                quem = f"apoio de fora {cb['m']} ({b['id']})" if cb.get("apoio") else f"apoio de cena {cb['m']} ({b['id']})"
                alvo = self._ancorar(str(na), quem, L, f0, (f0, f1))[0] + 0.1 if na else None
                extra = {}
                if alvo is not None:
                    alvo, extra = self._palavra_da_coisa(cb, str(na), alvo, f1, L)
                    palavra_do_apoio[len(novas)] = alvo - 0.1
                nome = extra.pop("nome", "")
                novas.append(list(self._faixa_do_apoio(quem, alvo, a, z, f0, f1, L, **extra)))
                if extra and cb.get("m") in self.mom:
                    registro[len(novas) - 1] = {"cid": self.mom[cb["m"]][0]["id"], "coisa": extra["coisa"], "nome": nome}
                mexeu = True
                continue
            if not na:
                novas.append([a, z])
                continue
            o_que = "zoom de impacto" if cb.get("efeito") == "punch" else "apoio"
            t, _anc = self._ancorar(str(na), f"{o_que} {cb['m']} ({b['id']})", L, f0, (f0, f1))
            t = min(max(t, f0), max(f0, f1 - 0.25))
            novas.append([t, min(f1, t + (z - a))])
            mexeu = True
        if not mexeu:
            return faixas
        # 22/12: duas imagens de fora na mesma frase («carne na brasa e uma cerveja»): a segunda espera a palavra dela
        ordem = sorted(range(len(novas)), key=lambda k: (novas[k][0], palavra_do_apoio.get(k, 0.0)))
        for i, j in zip(ordem, ordem[1:]):
            if j in palavra_do_apoio and novas[j][0] < f1 and novas[j][0] - novas[i][0] < self.APOIO_MIN_S:
                novas[j][0] = min(f1, max(palavra_do_apoio[j], novas[i][0] + self.APOIO_MIN_S))
                novas[j][1] = max(novas[j][1], min(f1, novas[j][0] + self.APOIO_MIN_S))
        ordem = sorted(range(len(novas)), key=lambda k: novas[k][0])
        for i, j in zip(ordem, ordem[1:]):
            novas[i][1] = min(novas[i][1], novas[j][0])
            vao = novas[j][0] - novas[i][1]
            if i in palavra_do_apoio and j in palavra_do_apoio and 0 < vao < self.APOIO_MIN_S and novas[j][0] - novas[i][0] <= self.APOIO_MAX_S:
                from motor.apoio_externo.regras import fala_de_oferta
                if not fala_de_oferta(" ".join(str(w[2]) for w in self._palavras_filme(L) if w[0] < novas[j][0] and w[1] > novas[i][1])):
                    novas[i][1] = novas[j][0]                 # rosto por menos de 0,7 s entre duas imagens é um pisca, não uma volta
        for i in palavra_do_apoio:                            # a troca de lugar acima não pode pôr a imagem em cima do preço
            novas[i][:] = self._sem_preco_embaixo(*novas[i], L)
        # 22/12 (conferência): com a faixa final de cada uma. Duas cenas do MESMO arquivo têm o mesmo id de clipe («picanha» e
        # «linguiça» no mesmo vídeo): só pelo id, o rótulo de uma era julgado contra a coisa da outra
        self.__dict__.setdefault("_apoios_na_palavra", []).extend({**r, "t0": novas[i][0], "t1": novas[i][1]} for i, r in registro.items()
                                                                   if novas[i][1] > novas[i][0])
        return [tuple(x) for x in novas]

    def _palavra_da_coisa(self, cb: dict, na: str, alvo: float, f1: float, L) -> tuple[float, dict]:
        """22/12: o diretor ancora na expressão («fazer sua ceia») e a coisa é uma palavra dela («ceia»). Devolve o início da palavra
        da coisa (a 1a da expressão quando nenhuma bate com a busca) e o que a faixa precisa: onde a expressão acaba, o que a imagem
        mostra e os textos de tela presos em palavra."""
        from motor.apoio_externo import regras as RG
        f = cb.get("apoio") if isinstance(cb.get("apoio"), dict) else {}
        nome = str(cb.get("busca") or f.get("busca") or na)   # a cena do material não tem busca: a coisa é a própria palavra
        coisa = RG.radicais(nome) or RG.radicais(na)
        ws = [w for w in self._palavras_filme(L) if w[0] >= alvo - 0.02]
        n = max(1, len(tokens(na)))
        dita = [w for w in ws[:n + 1] if w[0] < f1]
        while len(dita) > 1 and not RG.mesma_coisa(RG.radicais(na), RG.radicais(dita[-1][2])):      # só o que é da expressão
            dita.pop()
        da_coisa = next((w for w in dita if RG.mesma_coisa(coisa, RG.radicais(w[2]))), None)
        return (float(da_coisa[0]) if da_coisa else alvo), {"fim": float(dita[-1][1]) if dita else None, "coisa": coisa | (RG.radicais(na) if not da_coisa else frozenset()),
                                                              "textos": self._textos_presos(L), "nome": nome}

    # --- pessoa dentro da cena (01/12, referência formato-cinema-podcast-deepstory)
    def _ref_cena(self, v: dict, L: dict) -> dict | None:
        """Relógio do fundo de uma fala com `fundo_de`: o momento corre junto com a fala INTEIRA (do começo da 1a peça ao fim da
        última), então os planos partidos (cobertura, cinema, cinético) continuam o mesmo fundo sem pulo. Momento mais curto que
        a fala: o fundo vai em câmera lenta até caber (dentro do que a fonte permite); se nem assim couber, aviso."""
        c, m = self.mom[v["fundo_de"]]
        f0, f1 = L["janelas"].get(v["fala"], (v["t0"], v["t1"], None, None))[:2]
        fala = max(0.05, f1 - f0)
        cabe = m["t1"] - m["t0"]
        s_ini = m["t0"] + FUNDO_CENA_MARGEM if cabe > fala + 2 * FUNDO_CENA_MARGEM else m["t0"]
        util = m["t1"] - s_ini
        vel = 1.0
        if util < fala:
            vel = self._vel_real(c["id"], max(0.05, util / fala), "fundo da cena em câmera lenta")
            if util < fala * vel - 0.05:
                chave = ("cena_curta", v["fundo_de"], v["fala"])
                if chave not in self.__dict__.setdefault("_cena_avisada", set()):
                    self._cena_avisada.add(chave)
                    self.avisos.append(f"fala {v['fala']}: o momento {m['id']} ({_br(cabe, 1)} s) é curto para a fala ({_br(fala, 1)} s); "
                                       f"o fundo segue o clipe depois do fim do momento")
        self._mom_usados.add(m["id"])
        return {"cid": c["id"], "momento": m["id"], "s_ini": s_ini, "f0": f0, "vel": vel, "pos": v.get("pos") or "centro"}

    def _cena_do_plano(self, ref: dict, t0: float, t1: float) -> dict:
        cid = ref["cid"]
        s0 = round(ref["s_ini"] + max(0.0, t0 - ref["f0"]) * ref["vel"], 4)
        s1 = s0 + (t1 - t0) * ref["vel"]
        fundo = {"fonte": self.fonte_de(cid, s0), "s0": s0, "vel": round(ref["vel"], 4), "enquadre": self._enquadre(cid, s0, 1.0, PUSH_FUNDO_CENA),
                 "estab": self._estab(cid, s0, s1), "cor": self._cor(cid, s0), "desfocar": self._desfocar(cid, s0, s1)}
        bal = self._balanco(cid, s0)
        if bal:
            fundo["balanco"] = bal
        trocas = self._cor_cenas(cid, s0, s1)
        if trocas:
            fundo["cor_cenas"] = trocas
        return {"momento": ref["momento"], "pos": ref["pos"], "fundo": fundo}

    # --- 23/12: onde o filme aprovado feito à mão ganhava do editor: a abertura, a piada e o trecho morto
    ABRE_ROSTO = 0.17         # rosto com esta altura (fração do quadro) já prende no quadro 0; o filme reprovado abria com 0,09
    ABRE_ALVO = 0.22          # o tamanho a que a aproximação leva o rosto
    ABRE_ZOOM, ABRE_AMPLIA = 2.2, 1.15                         # e até onde: a fonte 4K dá 2x sem perder nitidez; 1080p quase nada
    ABRE_AGITO = 0.28         # alturas de quadro por segundo: quem aparece, levanta ou entra passa disto; quem fala parado faz 0,1
    ABRE_TROCA_S = 1.5        # o trecho que entra no lugar do plano parado
    ABRE_TIPOS = ("produto", "impacto", "humor", "emocao", "torcida", "levantamento", "premiacao")
    # 23/12 (o quadro 0 é a capa): rosto com menos da metade da nitidez do meio do clipe, ou bem mais escuro, é a câmera ainda acertando foco
    # e luz. Filme real: 0,30 e 0,52 no quadro mole; 0,53 e 0,85 no pior dos bons
    CAPA_NITIDEZ, CAPA_LUZ, CAPA_COBRE_S = 0.42, 0.7, (0.7, 2.4)
    MORTO_MIN = 0.2           # s: sobra de plano sem palavra que já se nota
    MORTO_PISCA = 0.6         # sobra muda menor que isto entre dois cortes é imagem que pisca, mesmo nítida
    MORTO_PUXA = 1.2          # até onde o plano seguinte começa antes da voz dele
    PIADA_LE_S, PIADA_REPETE_S = 2.6, 1.6                       # a letra gigante fica pelo menos isto (0,7 s no filme real: ninguém leu); e o que conta como repetir em seguida
    PIADA_RESPIRO = 1.2       # a resposta fica na tela isto depois de dita: ler e rir (o aprovado segura 1,6 s)
    ROSTO_AR = 0.5            # larguras de rosto de cada lado: a aba do boné de perfil e o corte da estabilização ficam fora da caixa do detector
    RISO = re.compile(r"\b(?:ri|rindo|riso|risos|risada|gargalhada|sorri\w*)\b")
    QUEM_FILMA = re.compile(r"\b(?:cinegrafista|quem filma|fora d[oea] (?:quadro|c[aâ]mera)|atr[aá]s da c[aâ]mera|voz de fundo)\b")
    GESTO_DA_MARCA = re.compile(r"\b(?:logo\w*|marca|camis\w+|uniforme|fachada|crach[aá])\b")
    PIADA_ANTES = 0.35        # e isto de silêncio antes dela, quando ela abre uma fala
    PIADA_PERGUNTA_S = 6.0    # a pergunta que prepara a resposta está até aqui atrás
    INTERROGA = frozenset(tokens("que quê qual quais quem como onde quando quanto quanta quantos quantas cadê"))
    MULETA = frozenset(("ou", "mas", "ai"))
    HUMOR = (("coracao", "marido esposa mulher namorado namorada casal casamento casar amor paixao apaixonado beijo noivo noiva sogra crush coracao"),
             ("moeda", "dinheiro rico rica barato caro conta boleto salario bolso pix preco desconto real reais"))

    def _rostos_medidos(self, cid: str) -> list[tuple[float, list | None]]:
        """[(t, maior rosto [x, y, w, h] da fonte ou None)]. A análise só guarda o quadro COM rosto: o quadro-chave sem par é um quadro
        medido e vazio (é assim que se vê alguém entrar em cena)."""
        memo = self.__dict__.setdefault("_rostos_memo", {})
        if cid not in memo:
            a = self.an[self.clipe[cid]["arquivo"]]
            com = {}
            for r in (a.get("sinais") or {}).get("rostos") or []:
                cs = [list(c[:4]) for c in r.get("caixas") or [] if c[2] > 0 and c[3] > 0]
                if cs:
                    com[float(r["t"])] = max(cs, key=lambda c: c[2] * c[3])
            vazios = [float(q["t"]) for q in (a.get("derivados") or {}).get("quadros_chave") or [] if isinstance(q, dict) and q.get("t") is not None]
            memo[cid] = sorted([*com.items(), *((t, None) for t in vazios if not any(abs(t - x) < 0.1 for x in com))], key=lambda x: x[0])
        return memo[cid]

    def _rosto_perto(self, cid: str, s: float) -> tuple[bool, list | None]:
        """(a análise mediu perto de `s`?, o rosto em `s`: entre duas medidas, o meio do caminho; quem levanta anda 15% do quadro nelas)."""
        ms = self._rostos_medidos(cid)
        r = min(ms, key=lambda x: abs(x[0] - s), default=None)
        if r is None or abs(r[0] - s) > 0.6:
            return False, None
        a, b = next((x for x in reversed(ms) if x[0] <= s), None), next((x for x in ms if x[0] > s), None)
        if a and b and a[1] and b[1] and b[0] - a[0] <= 1.2:
            u = (s - a[0]) / (b[0] - a[0])
            return True, [p + (q - p) * u for p, q in zip(a[1], b[1])]
        return True, r[1]

    def _capa(self, cid: str, s: float) -> float:
        """Quanto o rosto em `s` tem da nitidez e da luz que se pede da capa (1,0 ou mais: serve). Sem medida perto não acusa."""
        memo = self.__dict__.setdefault("_capa_memo", {})
        if cid not in memo:
            medir = self.mov.get("_rosto")
            try:
                ms = medir(self.clipe[cid]["arquivo"]) if medir and not self.clipe[cid].get("_apoio") else []
            except Exception as e:  # noqa: BLE001 - 23/12: a medida é um capricho a mais; uma falha nela parava a direção já paga
                log.warning("medida do rosto de %s não saiu: %s: %s", cid, type(e).__name__, str(e)[:160])
                ms = []
            meio = lambda k: sorted(m[k] for m in ms)[len(ms) // 2] or 1.0      # noqa: E731
            memo[cid] = [(t, min(n / meio(1) / self.CAPA_NITIDEZ, z / meio(2) / self.CAPA_LUZ)) for t, n, z, *_ in ms] if len(ms) >= 3 else []
            self.__dict__.setdefault("_olhos_memo", {})[cid] = [(m[0], m[3]) for m in ms if len(m) > 3 and m[3] is not None]
        t, nota = min(memo[cid], key=lambda m: abs(m[0] - s), default=(s, 1.0))
        return nota if abs(t - s) <= 0.6 else 1.0

    def _olhos_fechados(self, cid: str, a: float, b: float) -> bool:
        """Algum quadro medido de [a, b] mostra os olhos fechados ou o rosto virado? Sem medida não acusa."""
        self._capa(cid, a)
        return any(a - 0.05 <= t <= b + 0.05 and not aberto for t, aberto in self._olhos_memo[cid])

    def _quadro_bom(self, cid: str, s0: float, s1: float) -> float | None:
        """O primeiro segundo de [s0, s1) em que o rosto serve de capa: `s0` se já serve, o quadro medido que serve depois, ou None."""
        if self._capa(cid, s0) >= 1.0:
            return s0
        return next((t for t, nota in self._capa_memo[cid] if s0 < t < s1 and nota >= 1.0), None)

    def _na_tela(self, cid: str, caixa: list, kf: list, u: float = 0.0) -> tuple[float, float, float, float]:
        """O rosto da fonte no quadro do filme (x0, y0, x1, y1 em fração) em `u` (0 a 1) do plano, pela mesma janela que o render usa."""
        from motor.etapas.montagem import rostos as RO
        m = self.an[self.clipe[cid]["arquivo"]]["midia"]
        fw, fh = float(m.get("w") or self.formato["w"]), float(m.get("h") or self.formato["h"])
        x0, y0, ww, wh = RO.janela_plano({"t0": 0.0, "t1": 1.0, "enquadre": kf, "seguir": "rosto"}, u, fw, fh, self.formato["w"], self.formato["h"],
                                         rosto_cx=caixa[0] + caixa[2] / 2, rosto_cy=caixa[1] + caixa[3] / 2)
        return ((caixa[0] * fw - x0) / ww, (caixa[1] * fh - y0) / wh, ((caixa[0] + caixa[2]) * fw - x0) / ww, ((caixa[1] + caixa[3]) * fh - y0) / wh)

    def _rosto_cortado(self, cid: str, s0: float, leva: float, kf: list) -> float:
        """Quanto do rosto (com a testa e o boné) a borda da tela corta no PIOR instante do plano, em fração do quadro. 0 = inteiro sempre."""
        pior = 0.0
        for k in range(n := max(2, math.ceil(leva / 0.2)) + 1):
            u = k / (n - 1)
            cx = self._rosto_perto(cid, s0 + u * leva)[1]
            if cx and cx[3] >= 0.06:
                x0, y0, x1, y1 = self._na_tela(cid, cx, kf, u)
                ar = 0.7 * self.ROSTO_AR * (x1 - x0)
                pior = max(pior, ar - x0, x1 + ar - 1.0, 0.25 * (y1 - y0) - y0, y1 - 1.0)
        return round(pior, 4)

    def _troca_de_pessoa(self, b: dict, prox: dict | None) -> bool:
        """Quem fala no fim deste bloco é outra pessoa que quem abre o seguinte? Só com as duas vozes conhecidas (`voz`, a mesma letra no projeto inteiro; o
        `falante` é de cada gravação) e diferentes; na dúvida, não."""
        falas = (b.get("falas") or [None])[-1], ((prox or {}).get("falas") or [None])[0]
        a, z = ((self.fala.get((f or {}).get("id")) or (None, {}))[1] for f in falas)
        va, vz = (str(f.get("voz") or "") for f in (a, z))
        return bool(va and vz and va != vz)

    def _mesma_pessoa(self, b: dict, prox: dict | None) -> bool:
        """Quem fala no fim deste bloco é a mesma pessoa que abre o seguinte? Pela voz; sem ela nos dois lados, pela gravação. Bloco sem fala: não.
        Depois do último bloco vem o fecho, desenhado sobre o fim do mesmo plano: conta como a mesma pessoa."""
        falas = (b.get("falas") or [None])[-1], ((prox or {}).get("falas") or [None])[0]
        (ca, a), (cz, z) = (self.fala.get((f or {}).get("id")) or (None, None) for f in falas)
        if prox is None:
            return a is not None
        if a is None or z is None:
            return False
        va, vz = str(a.get("voz") or ""), str(z.get("voz") or "")
        return va == vz if va and vz else ca is not None and ca is cz

    def _anuncio(self) -> bool:
        """Filme novo que vende, numa linguagem de venda. A mesma linguagem serve ao evento e ao depoimento: ali a música, a câmera e os textos ficam
        como eram."""
        from motor.etapas.elementos import filme_que_vende
        return bool(self.cena_hoje and filme_que_vende(self.d) and ((self.ling or {}).get("camera") or {}).get("viva"))

    def _vende(self) -> bool:
        """O anúncio de cliente: produto em tela cheia, letra grande, logo grande no fecho."""
        return self._anuncio() and self._cliente()

    # --- a câmera do filme que vende (23/12). Medido no filme aprovado: o rosto vai de 12% a 29% da altura da tela (p90 29,5%) e nada fica
    # parado; o do editor ficava em 16,5% (p90 22,8%), com 21 dos 40 planos de gente congelados sobre a parede. A curva da linguagem era
    # escolhida antes de o apoio partir os planos e sem saber qual palavra vende. Aqui os cortes já existem e só o quadro é decidido
    ROSTO_LONGE, LONGE_ZOOM = 0.13, 1.45                      # rosto menor que isto na gravação: a pessoa está longe, e quanto a câmera chega
    ROSTO_MEDIO, ROSTO_PERTO = 0.18, 0.29                     # a altura do rosto na tela (fração), no plano médio e no fechado
    ANDA_S, ANDA_MAX, ANDA_TREME = 0.04, 0.12, 0.02           # quanto a câmera anda por segundo, até quanto, e quando a gravação treme
    SOCO_CADA_S, SOCO_S, SOCO_MIN = 6.0, 0.13, 1.18           # a aproximação na palavra: espaço entre duas, quanto dura, quanto fecha no mínimo
    # 23/12 (noite): 0,3 s de plano aberto e a imagem dobrando de tamanho em 2 quadros lia como corte errado. Antes disto o plano já entra fechado; e
    # o salto não passa deste tamanho (o resto do caminho a câmera anda)
    SOCO_ABERTO_MIN, SOCO_MAX = 0.8, 1.7
    BORDA = 0.14                                              # o meio do rosto mais perto que isto da borda da gravação: a pessoa está saindo do quadro
    SALTO_MIN = 1.15                                          # dois planos seguidos da mesma gravação mudam de tamanho pelo menos isto

    def _camera_viva(self, edl: dict) -> None:
        """Decide o quadro de cada plano de gente do filme de venda: na palavra grande da legenda (produto, preço, marca) a câmera fecha no rosto;
        no resto aproxima devagar, alternando aberto, médio e fechado. O que a direção pediu (câmera, push), a abertura, a piada, o efeito e
        o produto de perto ficam com o quadro deles. Só nas linguagens com `camera.viva`; o rastro fica em `origem.camera`."""
        self._viva = self._anuncio()
        if not self._viva:
            return
        blocos = {b.get("id"): b for b in self.d.get("blocos") or []}
        pedida = {fd["id"] for b in blocos.values() for fd in b.get("falas") or [] if fd.get("camera")}
        dele = [(float(v["t0"]), float(v["t1"])) for v in edl.get("voz") or [] if v.get("fala") in pedida]
        dele += [(float(e["de"]), float(e["ate"])) for e in edl.get("efeitos") or [] if e.get("de") is not None]
        abre = (edl.get("origem") or {}).get("abertura") or {}
        from motor.etapas.montagem import overlay as OV
        pal = (edl.get("legendas") or {}).get("palavras") or []
        vende = {k for i in range(0, len(pal), 4) for k in (i + j for j in OV.palavras_que_vendem(edl, pal[i:i + 4]))}
        fortes = [float(w[0]) for i, w in enumerate(pal) if i in vende or len(w) > 3 and w[3]]
        reg, ult_soco, ant, k = {"fechou_na_palavra": []}, -9.0, None, 0
        for i, p in enumerate(edl.get("planos") or []):
            cid = str(p.get("fonte") or "").partition("_")[0]
            t0, t1, b = float(p["t0"]), float(p["t1"]), blocos.get(p.get("bloco")) or {}
            if cid not in self.clipe or self.clipe[cid].get("_apoio"):
                ant = None
                continue
            kf, fixo = p.get("enquadre") or [], p.get("rampa") or p.get("janela") or p.get("cena") or b.get("push") or b.get("camera")
            if fixo or (i == 0 and abre.get("como") == "entrou") or any(a < t1 - 0.02 and z > t0 + 0.02 for a, z in dele) or (i < 2 and abre.get("como") in ("aproximou", "trocou", "entrou") and max(q[1] for q in kf) > 1.1):
                ant = (cid, max(q[1] for q in kf) if kf else 1.0)
                continue
            dur, vel, s0 = t1 - t0, float(p.get("vel") or 1.0), float(p["s0"])
            leva = dur * vel
            teto = min(self.ABRE_ZOOM, self.ABRE_AMPLIA / max(1e-6, self._ampliacao(cid) or 1.0))
            serie = self._serie(cid)
            treme = bool(serie) and MV.precisa_estabilizar(serie, s0, s0 + leva, self._escala_tremor(cid, 1.0))
            anda = min(self.ANDA_MAX, (self.ANDA_TREME if treme else self.ANDA_S) * dur)
            rosto = lambda u: self._rosto_perto(cid, s0 + u * leva)[1]      # noqa: E731, B023
            cx, tipo = rosto(0.5) or rosto(0.0), next((m.get("tipo") for m in self.clipe[cid]["momentos"] if m["t0"] <= s0 + 0.1 < m["t1"]), None)
            olha = [self._rosto_perto(cid, s0 + u / max(4, math.ceil(leva / 0.4)) * leva) for u in range(max(4, math.ceil(leva / 0.4)) + 1)]
            vazio = [m and c is None for m, c in olha]
            some = any(a and z for a, z in zip(vazio, vazio[1:]))      # entra ou sai de cena: perto demais filma parede (um vazio só é o detector que piscou)
            meio = [c[0] + c[2] / 2 for _, c in olha if c]
            some = some or bool(meio) and (min(meio) < self.BORDA or max(meio) > 1 - self.BORDA)      # 23/12: virou de lado e o meio da tela era boné e nuca
            pan = [math.hypot(serie["pan_x"][i], serie["pan_y"][i]) for i in MV._indices(serie, s0, s0 + leva) if i < len(serie.get("pan_x") or [])] if serie else []
            vira = any(v > MV.PAN_CHICOTE / 2 for v in pan[:-1] or pan)      # câmera virando: o rosto medido já não está ali
            longe = bool(cx) and not some and cx[3] < self.ROSTO_LONGE
            some = some or vira
            if longe and (vira or tipo == "produto"):                  # a pessoa pequena, com a peça na mão ou se mexendo: meia tela era teto e balcão
                z = min(teto / (1 + anda), max(1.0, self.LONGE_ZOOM))
                x, y = 0.5 if tipo == "produto" else cx[0] + cx[2] / 2, cx[1] + cx[3] / 2 + 0.05
                q = lambda k: [round(k, 3), *(round(min(1 - 0.5 / k, max(0.5 / k, v)), 3) for v in (x, y))]      # noqa: E731, B023
                p["enquadre"] = [[0, *q(z)], [1, *q(z * (1 + anda))]]
                ant = (cid, z * (1 + anda), s0 + leva, p["enquadre"][1][1:])
                continue
            if some and ant and len(ant) > 3 and ant[0] == cid and 0 <= s0 - ant[2] < 1.2:      # a mão passou na frente do rosto: segue o quadro de antes
                z, x, y = ant[3]
                p["enquadre"] = [[0, z, x, y], [1, round(min(teto, z * (1 + anda / 2)), 3), x, y]]
                ant = (cid, p["enquadre"][1][1], s0 + leva, [z, x, y])
                self.__dict__.setdefault("_segura", set()).add(p.get("id"))      # e o rosto que a análise achou perto dali pode já ser o de outra pessoa
                continue
            if cx is None or some or tipo == "produto":                # a peça de perto: a câmera chega nela, inteira
                x, y = kf[0][2:4] if kf and not some else (0.5, 0.5)
                z = max(1.0, 1.0 if not ant or ant[0] != cid else min(teto, self.SALTO_MIN) if ant[1] < 1.06 else 1.0)
                p["enquadre"] = [[0, round(z, 3), x, y], [1, round(min(teto, z + 1.5 * anda), 3), x, y]]
                ant = (cid, z + 1.5 * anda)
                continue
            r = self._na_tela(cid, cx, [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]])
            alto = max(0.03, r[3] - r[1])
            medio, perto = (min(teto / 1.03, max(1.0, alvo / alto)) for alvo in (self.ROSTO_MEDIO, self.ROSTO_PERTO))
            t = next((w for w in fortes if t0 + 0.3 <= w <= t1 - 0.45 and w - ult_soco >= self.SOCO_CADA_S), None)
            entra = t is not None and perto >= self.SOCO_MIN and t < t0 + self.SOCO_ABERTO_MIN
            soco = t is not None and perto >= self.SOCO_MIN and not entra
            if not soco:
                medio, perto = (min(z, max(1.0, teto / (1 + anda))) for z in (medio, perto))      # sobra para a câmera andar
            base = 1.0 if soco or perto < self.SOCO_MIN else perto if entra else (medio, 1.0, perto)[k % 3]
            salta = bool(ant) and len(ant) > 2 and abs(s0 - ant[2]) > 0.1      # um pedaço da gravação saiu entre os dois: no mesmo quadro o corpo pula de lugar
            if ant and ant[0] == cid and dur < self.MORTO_PISCA and not salta:      # pedaço de fala menor que um olhar segue o quadro do anterior
                base = min(ant[1], teto)
            elif ant and ant[0] == cid and max(base, ant[1]) / min(base, ant[1]) < self.SALTO_MIN:      # corte na mesma gravação lê como corte
                base = max((1.0, medio, perto), key=lambda z: max(z, ant[1]) / min(z, ant[1]))      # noqa: B023
            k += 1
            pts = [(0.0, base), (1.0, min(teto, base * (1 + anda)))]
            if entra and base == perto:                        # a palavra cai logo depois do corte: é o corte que fecha
                ult_soco = t
                reg["fechou_na_palavra"].append(round(t, 2))
            perto = min(perto, self.SOCO_MAX * base * (1 + anda * (t - t0) / dur)) if soco else perto
            if soco and perto / base >= self.SOCO_MIN:
                u = (t - t0) / dur
                pts = [(0.0, base), (max(0.01, u - 0.04 / dur), min(teto, base * (1 + anda * u))), (u + (self.SOCO_S - 0.04) / dur, perto), (1.0, min(teto, perto * 1.03))]
                ult_soco = t
                reg["fechou_na_palavra"].append(round(t, 2))
            novo = []
            for u, z in pts:
                c = rosto(u) or cx
                # o rosto no terço de cima e a pessoa no meio; perto da borda da fonte quem manda é a borda
                meia, h = 0.5 / z, c[1] + c[3] / 2
                novo.append([round(u, 3), round(z, 3), round(min(1 - meia, max(meia, c[0] + c[2] / 2)), 3), round(min(1 - meia, max(meia, h + 0.14 / z)), 3)])
            p["enquadre"] = novo
            zf = max(q[1] for q in novo)
            if serie:                                          # mais perto, o mesmo tremor aparece mais
                p["estab"] = "sim" if MV.precisa_estabilizar(serie, s0, s0 + leva, self._escala_tremor(cid, zf)) else p.get("estab")
            ant = (cid, novo[-1][1], s0 + leva)
        edl.setdefault("origem", {})["camera"] = {**reg, "parados_s": round(sum(float(p["t1"]) - float(p["t0"]) for p in edl.get("planos") or []
                                                                                 if LING.movimento(p.get("enquadre")) == "parado"), 1)}

    def _rosto_inteiro(self, edl: dict) -> None:
        """A aproximação nunca corta o rosto de quem está na tela. Filme real: zoom de 1,18 parado, a pessoa andou para a esquerda e ficou 1,5 s
        com meio boné e um olho de fora. O centro acompanha os pontos medidos, só o que precisa; se nem assim cabe, o plano fica aberto."""
        fecho = next((float(m["de"]) for m in edl.get("motion") or [] if m.get("id") == "fecho"), None) if self.__dict__.get("_viva") else None
        for p in edl.get("planos") or []:
            cid, kf = str(p.get("fonte") or "").partition("_")[0], p.get("enquadre") or []
            if cid not in self.clipe or self.clipe[cid].get("_apoio") or p.get("rampa") or p.get("janela") or p.get("cena") or max((k[1] for k in kf), default=1.0) <= 1.02:
                continue
            if p.get("id") in (self.__dict__.get("_segura") or ()):
                continue
            m = self.an[self.clipe[cid]["arquivo"]]["midia"]
            if float(m.get("w") or 9) / float(m.get("h") or 16) > self.formato["w"] / self.formato["h"] + 0.02:
                continue                                        # fonte larga: o reenquadre já segue o rosto
            s0, leva = float(p["s0"]), (float(p["t1"]) - float(p["t0"])) * float(p.get("vel") or 1.0)
            # 23/12: o que passa borrado por baixo do fecho não manda na câmera (ela saía da pessoa atrás de quem aparecia depois na gravação)
            uf = (fecho - float(p["t0"])) / (float(p["t1"]) - float(p["t0"])) if fecho and float(p["t0"]) + 0.1 < fecho < float(p["t1"]) - 0.02 else 1.0
            if uf < 1.0:
                kf, leva = [*([k[0] / uf, *k[1:4]] for k in kf if k[0] < uf - 1e-6), [1, *interp_kf([k[:4] for k in kf], uf)]], leva * uf
            aberto = [[0, 1.0, *kf[0][2:4]], [1, 1.0, *kf[-1][2:4]]]
            est = 1.1 if p.get("estab") == "sim" else 1.0       # a estabilização aproxima mais um tanto
            corta = lambda ks: self._rosto_cortado(cid, s0, leva, [[k[0], k[1] * est, *k[2:4]] for k in ks])      # noqa: E731, B023
            piso = corta(aberto) + 0.004                        # o que a própria gravação corta
            if corta(kf) <= piso:
                continue
            segue = None
            for partes in (1, 2, 3):                            # poucos pontos: a câmera para em cada um
                novo = []
                for u in sorted({round(k[0], 3) for k in kf} | {round(k / partes, 3) for k in range(partes + 1)}):
                    z, x, y = interp_kf([k[:4] for k in kf], u)
                    cx = self._rosto_perto(cid, s0 + u * leva)[1]
                    if cx:
                        meia, r = 0.5 / (z * est), lambda v, a, b: max(b, min(v, a)) if b <= a else (a + b) / 2      # noqa: E731
                        x = r(min(1 - meia, max(meia, x)), cx[0] - self.ROSTO_AR * cx[2] + meia, cx[0] + (1 + self.ROSTO_AR) * cx[2] - meia)
                        y = r(min(1 - meia, max(meia, y)), cx[1] - 0.27 * cx[3] + meia, cx[1] + cx[3] + 0.02 - meia)
                    novo.append([u, round(z, 3), round(x, 3), round(y, 3)])
                if corta(novo) <= piso:
                    segue = novo
                    break
            if segue is None and self.__dict__.get("_viva"):    # 23/12: menos perto antes de desistir: plano aberto e congelado é o que cansa
                for f in (0.6, 0.35, 0.15):
                    menos = [[k[0], round(1 + (k[1] - 1) * f, 3), *k[2:4]] for k in kf]
                    if menos[0][1] == menos[-1][1]:
                        menos[0][1] = 1.0
                    if corta(menos) <= piso:
                        segue = menos
                        break
            p["enquadre"] = [*([round(k[0] * uf, 3), *k[1:]] for k in segue or aberto), *([[1, *(segue or aberto)[-1][1:]]] if uf < 1.0 else [])]
            self.avisos.append(f"{p.get('id')}: a aproximação cortava o rosto ({cid} @ {_br(s0, 1)} s); " + ("o quadro acompanha" if segue else "ficou aberto"))

    def _agito(self, cid: str, a: float, b: float) -> float:
        """Quanto a pessoa se mexe em [a, b] (alturas de quadro por segundo); 1,0 quando alguém ENTRA em cena depois de dois quadros
        vazios. Câmera andando não é ação: com ela em movimento a conta é zero."""
        serie = self._serie(cid)
        if serie:
            sel = MV._indices(serie, a, b)
            pan = [math.hypot(serie["pan_x"][i], serie["pan_y"][i]) for i in sel if i < len(serie.get("pan_x") or [])]
            if pan and max(pan) > 0.25 * MV.ESCALA_REF:
                return 0.0
        ms = self._rostos_medidos(cid)
        # o par de medidas conta quando metade dele cai no trecho: o que a pessoa fez ANTES do quadro 0 ninguém vê
        ks = [k for k in range(1, len(ms)) if min(b, ms[k][0]) - max(a, ms[k - 1][0]) >= 0.5 * (ms[k][0] - ms[k - 1][0])]
        m = self.an[self.clipe[cid]["arquivo"]]["midia"]
        razao, v = float(m.get("w") or 9) / float(m.get("h") or 16), 0.0
        for i in ks:
            if not 0.05 < ms[i][0] - ms[i - 1][0] <= 1.2 or ms[i][1] is None:
                continue
            (ta, ca), (tb, cb) = ms[i - 1], ms[i]
            if ca is None:
                if (i < 2 or ms[i - 2][1] is None) and cb[3] >= 0.06:      # (um quadro vazio só é o detector que piscou)
                    v = max(v, 1.0)
                continue
            dx, dy = (cb[0] + cb[2] / 2 - ca[0] - ca[2] / 2) * razao, cb[1] + cb[3] / 2 - ca[1] - ca[3] / 2
            v = max(v, math.hypot(dx, dy) / (tb - ta))
        return round(v, 3)

    def _borrado(self, cid: str, a: float, b: float) -> bool:
        """O trecho da fonte é passagem: imagem borrada, câmera virando ou tranco. Sem a série de movimento não acusa."""
        serie = self._serie(cid)
        if not serie or b - a < 1e-3:
            return False
        sel = list(MV._indices(serie, a, b))
        nit = [serie["nitidez"][i] for i in sel if i < len(serie.get("nitidez") or [])]
        pan = [math.hypot(serie["pan_x"][i], serie["pan_y"][i]) for i in sel if i < len(serie.get("pan_x") or [])]
        return bool((nit and min(nit) < 0.75 * MV.NITIDEZ_BORRADO and pan and max(pan) > MV.PAN_MIN) or (pan and max(pan) > MV.PAN_CHICOTE / 2)
                    or MV.tremor_em(serie, a, b) > 3 * MV.LIMIAR_FORTE)

    def _abertura(self, planos: list) -> None:
        """O primeiro quadro é ação ou rosto grande. A direção que abre num plano aberto e parado (filme real: rosto com 9% da altura,
        meia tela de balcão) ganha, nesta ordem: a aproximação no rosto de quem já fala ali, se a fonte aguenta; o melhor trecho do
        MATERIAL que o filme ainda não usa (alguém entrando em cena, um rosto grande), por 1,5 s e mudo; o que der de aproximação. Sem
        medida do rosto não mexe. O rastro fica em `origem.abertura`.
        Antes de tudo a capa é nítida e tem luz (`_capa`): o plano mudo começa no primeiro quadro bom; o de quem já fala ganha por cima, até
        ali, um trecho calado do material, ou, sem ele, se parte ali: o pedaço ruim fica aberto e com a luz decidida só para ele."""
        p = planos[0] if planos else None
        cid = p.get("_clipe") if p else None
        c = self.clipe.get(cid)
        if c is None or c.get("_apoio") or p.get("_cena_ref") is not None or p.get("rampa") or p.get("janela") or p.get("cena"):
            return
        if getattr(self, "_entrada", None) and ENTRA.abrir(self, planos, self._entrada):
            return
        vel, dur = float(p.get("vel") or 1.0), float(p["t1"]) - float(p["t0"])

        def por_cima(q: dict) -> bool:
            """`q` abre o filme e `p` segue depois dele, com a boca na voz. False: não sobrou `p`."""
            planos.insert(0, q)
            if p["t1"] - q["t1"] < self.MORTO_PISCA:
                q["t1"] = p["t1"]
                planos.remove(p)
                return False
            p["s0"], p["t0"] = round(p["s0"] + (q["t1"] - p["t0"]) * vel, 4), q["t1"]
            return True
        reg = self._abre = {}                                    # vazio não vai ao EDL
        bom = self._quadro_bom(cid, p["s0"], p["s0"] + dur * vel)
        if bom != p["s0"]:
            falta = dur if bom is None else (bom - p["s0"]) / vel
            fim, q = self._fim_da_fonte(cid, p["s0"]), None
            if p.get("_cob"):
                if bom is not None and (not fim or bom + dur * vel <= fim - MARGEM_FIM_FONTE):
                    p["s0"], reg["capa"] = round(bom, 4), "começou no quadro bom"
            else:
                q = self._trecho_para_abrir(planos, p, max(falta, self.CAPA_COBRE_S[0])) if falta <= self.CAPA_COBRE_S[1] else None
                if q is not None:
                    q.pop("_medida")
                    reg["capa"] = f"entrou um trecho calado de {q['_clipe']} @ {_br(q['s0'], 1)} s"
                elif bom is not None and falta >= 0.4:
                    q = dict(p, t1=round(float(p["t0"]) + falta, 4))
                    reg.update(capa="o pedaço ruim fica aberto e com a luz corrigida só nele", escuro="P00")
            self.avisos.append(f"a capa sairia mole ou escura ({cid}, {_br(falta, 1)} s de foco e luz se acertando): "
                               + reg.get("capa", "o material não tem trecho calado e nítido para cobrir"))
            if q is not None and not por_cima(q):
                return
        if p.get("_cob"):                                       # apoio que a direção escolheu para abrir: o produto e a ação ficam
            m = next((m for m in c["momentos"] if abs(float(m["t0"]) - float(p.get("_m0", -9))) < 1e-6), None)
            if m is not None and (m.get("tipo") in self.ABRE_TIPOS or float(m.get("nota") or 0) >= 4):
                return
        dur = float(p["t1"]) - float(p["t0"])
        medido, caixa = self._rosto_perto(cid, p["s0"] + 0.1)
        if not medido:
            return
        if caixa is None and any(m["t0"] <= p["s0"] + 0.1 < m["t1"] and m.get("tipo") in self.ABRE_TIPOS for m in c["momentos"]):
            return                                              # sem rosto porque é o produto ou a ação de perto: já prende
        alt = lambda cx, kf: (lambda r: r[3] - r[1])(self._na_tela(cid, cx, kf))      # noqa: E731
        antes = round(alt(caixa, p["enquadre"]), 3) if caixa else 0.0
        agito = self._agito(cid, p["s0"], p["s0"] + min(0.6, dur * vel))
        reg.update(rosto=antes, movimento=agito, como="ficou")
        if antes >= self.ABRE_ROSTO or agito >= self.ABRE_AGITO:
            return
        kf = self._aproximar_no_rosto(cid, p["s0"], dur * vel) if caixa else None
        perto = round(alt(caixa, kf), 3) if kf else 0.0
        q = self._trecho_para_abrir(planos, p) if perto < self.ABRE_ROSTO and planos[0] is p else None
        if q is not None:
            medida = q.pop("_medida")
            por_cima(q)
            reg.update(como="trocou", por=[q["_clipe"], round(q["s0"], 2)], **medida)
        elif perto >= self.ABRE_ROSTO or perto > antes * 1.1:
            p["enquadre"] = kf
            reg.update(como="aproximou", rosto_depois=perto)
        fim = {"aproximou": f"aproximada no rosto (agora {_br(100 * reg.get('rosto_depois', 0), 0)}%)",
               "trocou": f"trocada por {reg['por'][0]} @ {_br(reg['por'][1], 1)} s do material" if reg.get("por") else ""}
        self.avisos.append(f"abertura em plano aberto e parado (rosto com {_br(100 * antes, 0)}% da altura): "
                           + fim.get(reg["como"], "a fonte não aguenta aproximar e o material não tem trecho melhor livre"))

    def _aproximar_no_rosto(self, cid: str, s0: float, dur_fonte: float) -> list | None:
        """Enquadre que leva o rosto a ABRE_ALVO no quadro 0, no terço de cima (o título lê embaixo), e recua se a pessoa vem para a
        câmera: o rosto não estoura o quadro. Rosto mole aproxima menos (`_capa`). None quando a fonte não tem pixel para isso."""
        m = self.an[self.clipe[cid]["arquivo"]]["midia"]
        fw, fh = float(m.get("w") or self.formato["w"]), float(m.get("h") or self.formato["h"])
        janela = min(1.0, fw * self.formato["h"] / self.formato["w"] / fh)           # quanto da altura da fonte cabe na tela com zoom 1
        teto = 1.0 + (min(self.ABRE_ZOOM, self.ABRE_AMPLIA / max(1e-6, self._ampliacao(cid) or 1.0)) - 1.0) * min(1.0, self._capa(cid, s0))
        kf: list = []
        for u in (0.0, 0.35, 0.7, 1.0):
            _, c = self._rosto_perto(cid, s0 + u * dur_fonte)
            if c is None:
                continue
            z = min(teto, max(1.0, self.ABRE_ALVO * janela / c[3]), kf[-1][1] if kf else 9.0)
            kf.append([u, round(z, 3), round(c[0] + c[2] / 2, 3), round(c[1] + c[3] / 2 + 0.17 * janela / z, 3)])
        if not kf or kf[0][1] < 1.05:
            return None
        kf[0][0] = 0.0
        if kf[-1][0] < 1.0:
            kf.append([1.0, *kf[-1][1:]])
        return kf

    def _trecho_para_abrir(self, planos: list, p: dict, dur: float = ABRE_TROCA_S) -> dict | None:
        """O melhor trecho livre do material para o quadro 0: rosto grande ou alguém entrando em cena, nítido e firme, sem ninguém
        falando nele (a boca não casaria com a voz) e que o filme não usa."""
        dur = min(dur, float(p["t1"]) - float(p["t0"]))
        usado = [(r[0], r[1] - 0.3, r[1] + 2.3) for r in [(getattr(self, "_piada", None) or {}).get("reacao")] if r]
        usado += [(q["_clipe"], q["s0"] - 0.3, q["s0"] + (q["t1"] - q["t0"]) * float(q.get("vel") or 1.0) + 0.3) for q in planos if q.get("_clipe")]
        melhor = None
        for cid, s, _, h, ag, m, kf in self._trechos_livres(p["_clipe"], dur, usado):
            # 23/12: o rosto calado de um por cima da voz do outro, ou da própria
            if h and (self._outra_pessoa(cid, p["_clipe"]) or COBL.voz_do_filme(self, self.clipe[cid], {"voz": getattr(self, "_voz_no_ar", None)})):
                continue
            if h < self.ABRE_ROSTO and ag < self.ABRE_AGITO:
                continue
            nota = min(1.0, h / self.ABRE_ALVO) + 1.2 * min(1.0, ag / (2 * self.ABRE_AGITO)) + 0.1 * float(m.get("nota") or 0)
            nota -= 0.6 * self._olhos_fechados(cid, s, s + 0.2)      # a capa é este quadro: piscando, só sem outro
            if melhor is None or nota > melhor[0] + 1e-6:
                melhor = (nota, cid, s, kf, {"rosto_depois": round(h, 3), "movimento_depois": ag})
        if melhor is None:
            return None
        _, cid, s, kf, medida = melhor
        if self._olhos_fechados(cid, s, s + 0.2):               # o quadro medido é a piscada: começa depois dela, se há imagem calada para isso
            sobra = min((self._limites_da_fonte(cid, s)[1] or 1e9) - MARGEM_FIM_FONTE - s - dur, self._sem_voz(cid, s + dur, True))
            s = round(s + next((d for d in (0.3, 0.25, 0.2) if d <= sobra), 0.0), 3)
        q = self._plano("C", p["bloco"], float(p["t0"]), float(p["t0"]) + dur, cid, s, kf=kf, _cob=True)
        q["_medida"] = medida
        return q

    def _outra_pessoa(self, a: str, b: str) -> bool:
        """As vozes conhecidas das duas gravações (`voz`, a mesma letra no projeto inteiro) são de gente diferente? Na dúvida, não."""
        va, vb = ({str(f.get("voz") or "") for f in (self.clipe.get(c) or {}).get("falas") or []} - {""} for c in (a, b))
        return bool(va and vb and not va & vb)

    def _trechos_livres(self, de: str, dur: float, usado: list):
        """Trechos de `dur` s do material com medida de rosto, nítidos, sem ninguém falando e fora de `usado` [(clipe, de, até)]; nunca mais
        moles que o clipe `de`. -> (clipe, s, caixa do rosto, altura dele na tela, movimento, momento, enquadre)."""
        teto = max(self.ABRE_AMPLIA, self._ampliacao(de) or 1.0)
        for c in self.cat["clipes"]:
            cid = c["id"]
            if c.get("_apoio") or c.get("_cena") or cid not in self.clipe or (self._ampliacao(cid) or 1.0) > teto + 1e-3:
                continue
            fim = self._limites_da_fonte(cid, 0.0)[1]
            pal = self.pal(cid)
            ms = self._rostos_medidos(cid)
            entra = [round(z[0] - 0.4, 3) for x, z in zip(ms, ms[1:]) if x[1] is None and z[1] and z[0] >= 0.4]      # a ação já nos primeiros quadros
            for s in [x[0] for x in ms if x[1]] + entra:
                b = s + dur
                if (fim and b > fim - MARGEM_FIM_FONTE) or any(q == cid and s < z and b > a for q, a, z in usado) \
                        or any(w[0] < b + 0.1 and w[1] > s - 0.1 for w in pal) or self._borrado(cid, s, b) or self._quadro_bom(cid, s, b) != s:
                    continue
                cx = self._rosto_perto(cid, s + 0.5)[1]
                kf = self._enquadre(cid, s, 1.0, 1.0)
                h = (lambda r: r[3] - r[1])(self._na_tela(cid, cx, kf)) if cx else 0.0
                ag = self._agito(cid, s, s + 0.6)
                yield cid, s, cx, h, ag, next((m for m in c["momentos"] if m["t0"] <= s < m["t1"]), {}), kf

    def _cobertura_sem_chicote(self, planos: list) -> None:
        """A imagem do material que cobre a fala não começa com a câmera ainda virando: até 1 s mais adiante, se a gravação tem e segue calada."""
        for p in planos:
            c = self.clipe.get(p.get("_clipe"))
            if not p.get("_cob") or c is None or c.get("_apoio") or p.get("rampa") or p.get("_livre"):      # `_livre`: já escolhida sem chicote
                continue
            leva, fim = (p["t1"] - p["t0"]) * float(p.get("vel") or 1.0), self._fim_da_fonte(c["id"], p["s0"]) or 1e9
            mudo = self._sem_voz(c["id"], p["s0"] + leva, True)      # andar não pode trazer a boca dizendo o que o filme não toca
            for s in [p["s0"] + k / 10 for k in range(11)]:
                if s - p["s0"] > mudo:
                    break
                if s + leva <= fim - MARGEM_FIM_FONTE and not self._borrado(c["id"], s, s + min(0.5, leva)):
                    p["s0"] = round(s, 4)
                    break

    def _sem_trecho_morto(self, planos: list, L) -> None:
        """Sobra de plano sem palavra nenhuma (logo, sem legenda) que é borrada ou só pisca não fica. Filme real, 0,36 s: o bloco
        seguinte espera a batida, e o vão mostrava a câmera virando. O plano seguinte entra mais cedo, no corte, com a voz dele no lugar
        de sempre; se a fonte dele não tem de onde (ou também é borrada ali), é o anterior que segura. Nenhum dos dois pode mostrar a pessoa
        dizendo o que o filme não toca (`_sem_voz`, a régua da reação da piada). Apoio escolhido pela direção, o respiro da piada e o fundo
        do fecho não são sobra."""
        pal = self._palavras_filme(L)
        riso = (L or {}).get("riso") or (0.0, 0.0, False)   # (fim da voz da resposta, até onde o take dela segue mudo)
        for p in list(planos[:-1]):
            i = next(k for k, x in enumerate(planos) if x is p)
            cid = p.get("_clipe")
            if p.get("_cob") or p.get("rampa") or p.get("_cena_ref") is not None or cid not in self.clipe or i + 1 >= len(planos):
                continue
            a, b, vel = float(p["t0"]), float(p["t1"]), float(p.get("vel") or 1.0)
            if b - a < 0.03 and planos[i + 1].get("_clipe") in self.clipe and not planos[i + 1].get("rampa"):      # lasca de arredondamento: nem um quadro
                n = planos[i + 1]
                n["t0"], n["s0"] = a, round(max(0.0, n["s0"] - (b - a) * float(n.get("vel") or 1.0)), 4)
                planos.remove(p)
                continue
            ditas = [w for w in pal if w[1] > a + 0.03 and w[0] < b - 0.03]
            ini = min(b, max(w[1] for w in ditas) + 0.08) if ditas else a
            ini = next((float(x["t1"]) for x in (L or {}).get("blocos") or [] if ini < float(x["t1"]) < b), ini)      # no corte da transição do bloco
            fala_muda = a <= riso[0] + 0.05 and 0 < riso[1] < b - 0.05      # dali em diante a pessoa volta a falar (ou a gravação acaba): sem voz no filme
            if fala_muda and riso[2]:             # reação: nada anda na voz, o plano mudo entra no lugar da sobra
                cr, sr, kf = self._piada["reacao"]
                dur_r, alto = b - riso[1], lambda t: (self._rosto_perto(cr, t)[1] or [0.0] * 4)[3]      # noqa: E731
                livre = self.PIADA_RESPIRO + 0.8 if any(x.get("_clipe") == cr for x in planos) else self._sem_voz(cr, sr, True)
                tarde = round(sr + max(0.0, livre - dur_r), 3)
                # quem vem andando para a câmera começa pequeno, atrás da letra gigante: a reação pega o fim do trecho
                if alto(sr + dur_r) > 1.3 * alto(sr):
                    sr, kf = tarde, self._enquadre(cr, tarde, 1.0, 1.0)
                q = self._plano("R", p["bloco"], riso[1], b, cr, sr, kf=kf, _cob=True)
                q["_m0"], p["t1"] = sr, riso[1]
                planos.insert(i + 1, q)
                self.avisos.append(f"o riso da piada segue em {_br(riso[1])} s sobre {cr} @ {_br(sr, 1)} s: em {cid} a fala continua ou a gravação acaba")
                continue
            if fala_muda:                                       # o take que vem só entra antes até onde ele também está calado
                ini = max(riso[1], b - self._piada["imagem"][1] / float(planos[i + 1].get("vel") or 1.0))
                if b - ini < 0.05:
                    continue
            elif b - ini < self.MORTO_MIN or (ini < riso[1] and b > riso[0] - 0.1):
                continue
            borra = fala_muda or self._borrado(cid, p["s0"] + (ini - a) * vel, p["s0"] + (b - a) * vel)
            if not borra and (ditas or i == 0 or b - a >= self.MORTO_PISCA):
                continue
            n, ant = planos[i + 1], planos[i - 1] if i and not ditas else None
            vn, falta = float(n.get("vel") or 1.0), b - ini
            cn = n.get("_clipe")
            como = None
            if falta <= self.MORTO_PUXA and cn in self.clipe and not n.get("rampa") and n.get("_cena_ref") is None:
                s = n["s0"] - falta * vn
                piso = max(self._limites_da_fonte(cn, n["s0"])[0], float(n.get("_m0", 0.0)))
                if s >= piso - 1e-6 and not self._borrado(cn, s, n["s0"]) and not COBL.no_filme(self, planos, (p, n), cn, s, n["s0"]) and (fala_muda or n["s0"] - s <= self._sem_voz(cn, n["s0"], False) + 0.05):
                    n["t0"], n["s0"], como = ini, round(s, 4), "o plano seguinte entrou mais cedo"
            if como is None and ant is not None and not ant.get("rampa") and ant.get("_cena_ref") is None:
                s1 = ant["s0"] + (ant["t1"] - ant["t0"]) * float(ant.get("vel") or 1.0)
                fim = self._limites_da_fonte(ant["_clipe"], ant["s0"])[1] if ant.get("_clipe") in self.clipe else None
                mais = falta * float(ant.get("vel") or 1.0)
                if (not fim or s1 + mais <= fim - MARGEM_FIM_FONTE) and not self._borrado(ant.get("_clipe"), s1, s1 + falta) \
                        and not COBL.no_filme(self, planos, (p, ant), ant.get("_clipe"), s1, s1 + mais) \
                        and (ant.get("_clipe") not in self.clipe or mais <= self._sem_voz(ant["_clipe"], s1, True) + 0.05):
                    ant["t1"], como = b, "o plano de antes segurou"
            if como is None:
                if borra and not fala_muda:
                    self.avisos.append(f"trecho sem fala e borrado em {_br(ini)} s ({_br(falta)} s, {cid}): sem imagem limpa ao lado para cobrir")
                continue
            if ditas:
                p["t1"] = ini
            else:
                planos.remove(p)
            self.avisos.append(f"o riso da piada segue em {_br(ini)} s por cima do plano seguinte: em {cid} a fala continua ou a gravação acaba" if fala_muda
                               else f"trecho morto fora em {_br(ini)} s ({_br(falta)} s de {cid} sem fala{', borrado' if borra else ''}): {como}")

        # o pedaço de fala que dura menos que um olhar não ganha enquadre só dele: segue o do vizinho do mesmo take (a escala muda uma vez)
        for i in range(len(planos) - 1, 0, -1):                # (o primeiro é da abertura: `_abertura` decide)
            p = planos[i]
            if p["t1"] - p["t0"] >= self.MORTO_PISCA or p.get("_cob") or p.get("rampa") or p.get("_cena_ref") is not None:
                continue
            for k, q in ((0, planos[i + 1] if i + 1 < len(planos) else None), (-1, planos[i - 1])):
                if q and q.get("_clipe") == p.get("_clipe") and not q.get("_cob") and not q.get("rampa") and abs(q["s0"] - p["s0"]) < 6.0:
                    z = q["enquadre"][k][1]
                    p["enquadre"] = [[0, z, *p["enquadre"][0][2:]], [1, z, *p["enquadre"][0][2:]]]
                    break

    # --- a piada
    def _marcar_piada(self, resolvidas: dict) -> None:
        """A piada do filme (uma só): o efeito de texto que sai da boca com a RESPOSTA, onde a LEITURA do material diz que há graça: a fala (ou a
        da pergunta) lida como piada, ou o momento lido como humor em que a direção calou a música. Só o silêncio não basta: ele também
        serve ao susto e à notícia triste. Linguagem ou modo sério não tem piada. Direção que marcou a piada e esqueceu o efeito ganha um com a última frase da fala, se
        ela é curta. Guarda em `self._piada`: o efeito, a fala, a pergunta que a prepara e a figura de humor. Os outros auges do filme
        (`elementos` com `auge`, máscara de coração) descem de tamanho: o auge é este."""
        d = json.loads(json.dumps(self.d))
        self._piada = pi = self._qual_piada(d, resolvidas)
        if pi is None:
            return
        ts = set(tokens(pi["texto"]))
        pi["figura"] = next((f for f, ws in self.HUMOR if ts & set(ws.split())), "tracos")
        for b in d["blocos"]:
            for x in b.get("elementos") or []:
                x.pop("auge", None)
                if x.get("tipo") == "mascara_coracao":
                    x["tipo"] = "coracao"
        self.d = d
        if pi["fecha"]:
            pi["imagem"] = self._imagem_do_riso(resolvidas)
            # a resposta que é a última fala do filme já tem o plano do fecho por baixo: ali não entra reação
            curto = sum(pi["imagem"]) < self.PIADA_RESPIRO + 0.5 and pi["fecha"] != list(resolvidas)[-1]
            pi["reacao"] = self._reacao(resolvidas, resolvidas[pi["fecha"]]["clipe"]) if curto else None

    def _qual_piada(self, d: dict, resolvidas: dict) -> dict | None:
        """A ficha da piada (`_marcar_piada`; o preparo dela, `preparo_piada`), ou None. O efeito esquecido pela direção entra em `d`."""
        from motor.etapas import elementos as ELEM
        if not self.cena_hoje or (self.ling or {}).get("id") in ELEM.SERIAS or self.m.get("modo") in ELEM.MODOS_SERIOS:
            return None
        calas = [(x.get("bloco"), set(tokens(str(x.get("palavra") or "")))) for x in (d.get("trilha") or {}).get("cala") or [] if isinstance(x, dict)]
        melhor = None
        for b in d.get("blocos") or []:
            ditas = [(kf, w) for kf in range(len(b.get("falas") or [])) if resolvidas.get((b["id"], kf)) for w in resolvidas[(b["id"], kf)]["palavras"]]
            graca = {kf for kf, fd in enumerate(b.get("falas") or []) for f in (fd["id"], (resolvidas.get((b["id"], kf)) or {}).get("fala_usada"))
                     if (self.fala.get(f) or ({}, {}))[1].get("funcao") == "piada"}
            efs = [(k, e) for k, e in enumerate(b.get("efeitos") or []) if e.get("tipo") == "texto_objeto" and (e.get("sentido") or "sai") == "sai" and e.get("texto")]
            if not efs and graca and any(bl == b["id"] for bl, _ in calas):
                txt = self._ultima_frase([w for kf, w in ditas if kf == max(graca)])
                if txt:
                    efs = [(len(b.get("efeitos") or []), {"tipo": "texto_objeto", "sobre": b["falas"][max(graca)]["id"], "texto": txt.upper(),
                                                         "na_palavra": txt, "sentido": "sai", "ancora": "boca"})]
                    b["efeitos"] = [*(b.get("efeitos") or []), efs[0][1]]
            for k, e in efs:
                alvo = tokens(str(e["texto"]))
                soltas = [(i, t) for i, (_, w) in enumerate(ditas) for t in tokens(str(w[2]))]
                na = [j for j in range(len(soltas) - len(alvo) + 1) if [t for _, t in soltas[j:j + len(alvo)]] == alvo] if alvo else []
                if not na:
                    continue
                i0, i1 = soltas[na[-1]][0], soltas[na[-1] + len(alvo) - 1][0]
                kf = ditas[i0][0]
                perto = set(alvo) | set(tokens(str(e.get("na_palavra") or "")))
                pergunta = self._pergunta(ditas[:i0])
                cala = any(bl == b["id"] and (not ts or ts & perto or ts & set(tokens(" ".join(pergunta or ())))) for bl, ts in calas)
                lida = kf in graca or bool(pergunta and kf - 1 in graca)
                if not lida and not (cala and self._momento_de_humor(resolvidas[(b["id"], kf)].get("clipe"), ditas[i0][1][0])):
                    continue
                nota = (cala + lida, int(b.get("intensidade") or 0))
                if melhor is None or nota > melhor[0]:
                    melhor = (nota, {"bloco": b["id"], "k": k, "fala": kf, "texto": str(e["texto"]), "pergunta": pergunta,
                                     "fecha": (b["id"], kf) if i1 == len(ditas) - 1 or ditas[i1 + 1][0] != kf else None, "abre": i0 == 0 or ditas[i0 - 1][0] != kf})
        return melhor[1] if melhor else None

    def _momento_de_humor(self, cid, s: float) -> bool:
        """A leitura da imagem e do tom viu graça neste segundo da fonte? (`tipo` humor, ou a emoção «humor», «alegria e humor», «riso»)."""
        return any(m["t0"] <= s < m["t1"] and (m.get("tipo") == "humor" or re.search(r"\b(humor|riso|gargalhada)", str(m.get("emocao") or "").split("·")[0].lower()))
                   for m in (self.clipe.get(cid) or {}).get("momentos") or [])

    def _leitura_diz(self, cid, a: float, b: float, ache) -> list[str]:
        """O que a leitura do material diz (desc e emoção) nos momentos que cruzam [a, b] e casam com `ache`."""
        ditos = [f"{m.get('desc') or ''} · {m.get('emocao') or ''}" for m in (self.clipe.get(cid) or {}).get("momentos") or [] if m["t0"] < b and m["t1"] > a]
        return [d for d in ditos if ache.search(d.lower())]

    def _segue_rindo(self, cid: str, s: float) -> float:
        """Segundos (até 1,5) em que o take da resposta continua servindo de imagem embora a transcrição tenha voz ali: a leitura diz que quem
        aparece ri e que quem fala é outro (quem filma), e o rosto segue inteiro no quadro. No filme real o motor largava o sorriso por outro take."""
        fora = self._leitura_diz(cid, s, s + 0.1, self.RISO)
        if not self._momento_de_humor(cid, s) or not fora or not any(self.QUEM_FILMA.search(d.lower()) for d in fora):
            return 0.0
        m = next(m for m in self.clipe[cid]["momentos"] if m["t0"] <= s < m["t1"])
        fim, t = min(s + 1.5, float(m["t1"]), (self._limites_da_fonte(cid, s)[1] or 1e9) - MARGEM_FIM_FONTE), s
        inteiro = [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]
        while t + 0.1 <= fim and (cx := self._rosto_perto(cid, t + 0.1)[1]) and 0.0 <= cx[0] and self._na_tela(cid, cx, inteiro)[2] <= 1.0:
            t += 0.1
        return round(t - s, 3)

    def _ultima_frase(self, ws: list) -> str:
        """A última frase dita, sem a palavra de ligação da frente, se cabe numa resposta em letra gigante (até 3 palavras, 20 letras)."""
        i = max((k + 1 for k in range(len(ws) - 1) if re.search(r"[.!?…]$", str(ws[k][2])) or ws[k + 1][0] - ws[k][1] > 0.45), default=0)
        fr = [_limpa(str(w[2])) for w in ws[i:]]
        while fr and set(tokens(fr[0])) <= self.LIGACAO | self.MULETA:
            fr.pop(0)
        txt = " ".join(x for x in fr if x)
        return txt if 1 <= len(fr) <= 3 and len(txt) <= 20 else ""

    def _pergunta(self, antes: list) -> list[str] | None:
        """As palavras da pergunta que prepara a resposta («é o molho o quê?» -> [molho, o, quê]), a mais perto dela."""
        ws = [w for _, w in antes]
        fim = next((k for k in range(len(ws) - 1, -1, -1) if ws[-1][1] - ws[k][1] <= self.PIADA_PERGUNTA_S and
                    (str(ws[k][2]).strip().endswith("?") or (set(tokens(str(ws[k][2]))) & self.INTERROGA and k + 1 < len(ws) and ws[k + 1][0] - ws[k][1] >= 0.3))), None)
        if fim is None:
            return None
        ini = fim
        while ini > 0 and fim - ini < 4 and not re.search(r"[.!?…]$", str(ws[ini - 1][2]).strip()) and ws[ini][0] - ws[ini - 1][1] < 0.45:
            ini -= 1
        while ini < fim and set(tokens(str(ws[ini][2]))) <= self.LIGACAO | self.MULETA and not set(tokens(str(ws[ini][2]))) & self.INTERROGA:
            ini += 1
        fr = [_limpa(str(w[2])) for w in ws[ini:fim + 1]]
        return fr if len(" ".join(fr)) <= 26 else None

    def _silencio_antes_da_resposta(self, bloco: str, kf: int) -> float:
        """O tempo de a pergunta pesar, só quando a resposta abre a fala."""
        pi = getattr(self, "_piada", None)
        return self.PIADA_ANTES if pi and (pi["bloco"], pi["fala"]) == (bloco, kf) and pi["abre"] and kf > 0 else 0.0

    def _sem_voz(self, cid: str, s: float, frente: bool) -> float:
        """Segundos da fonte, a partir de `s` e para a frente ou para trás, em que quem aparece não fala: até a palavra vizinha ou o fim
        da gravação. A voz que o segundo ouvido marcou como de fora da câmera não conta (a boca não é de quem se vê)."""
        fora = ((self.an[self.clipe[cid]["arquivo"]].get("transcricao") or {}).get("ouvido") or {}).get("fora") or []
        ws = [w for w in self.pal(cid) if not any(a - 0.05 <= (w[0] + w[1]) / 2 <= b + 0.05 for a, b in fora)]
        ini, fim = self._limites_da_fonte(cid, s)
        if frente:
            lim = min([w[0] - 0.08 for w in ws if w[0] >= s - 0.1], default=1e9)
            return max(0.0, min(lim, (fim or 1e9) - MARGEM_FIM_FONTE) - s)
        return max(0.0, s - max([w[1] + 0.08 for w in ws if w[1] <= s + 0.1], default=ini))

    def _reacao(self, resolvidas: dict, cid: str) -> tuple | None:
        """Quem contou calado noutro ponto do mesmo take, ou um rosto num momento lido como humor: (clipe, s, enquadre) para o riso."""
        dur = self.PIADA_RESPIRO + 0.8                          # o riso mais a espera da batida
        usado = [(rf["clipe"], a - 0.3, b + 0.3) for rf in resolvidas.values() for a, b in rf["pecas"]]
        usado += [(self.mom[c["m"]][0]["id"], self.mom[c["m"]][1]["t0"], self.mom[c["m"]][1]["t1"]) for b in self.d["blocos"] for c in b.get("cobertura") or [] if c.get("m") in self.mom]
        # outra pessoa só entra rindo o trecho inteiro, e nunca no gesto que mostra a marca (o fecho precisa dele)
        bons = [(self._momento_de_humor(q, s) + (q == cid) + h, q, s, kf) for q, s, cx, h, _, _, kf in self._trechos_livres(cid, dur, usado)
                if cx and not self._olhos_fechados(q, s, s + dur) and self._rosto_cortado(q, s, dur, kf) <= 0.004
                and (q == cid or (self._momento_de_humor(q, s) and self._leitura_diz(q, s, s + dur, self.RISO) and not self._leitura_diz(q, s, s + dur, self.GESTO_DA_MARCA)))]
        return max(bons, key=lambda x: (x[0], -x[2]))[1:] if bons else None

    def _imagem_do_riso(self, resolvidas: dict) -> tuple[float, float]:
        """(quanto o take segue mudo depois da resposta, quanto o take da fala seguinte tem de silêncio antes da voz), em s da fonte."""
        pi = self._piada
        rf = resolvidas[(pi["bloco"], pi["fala"])]
        livre = max(f(rf["clipe"], rf["pecas"][-1][1]) for f in (lambda c, s: self._sem_voz(c, s, True), self._segue_rindo))
        ordem = [(b["id"], k, fd) for b in self.d["blocos"] for k, fd in enumerate(b.get("falas") or []) if (b["id"], k) in resolvidas]
        i = next(k for k, x in enumerate(ordem) if x[:2] == (pi["bloco"], pi["fala"]))
        b0 = next(b for b in self.d["blocos"] if b["id"] == pi["bloco"])
        if i + 1 == len(ordem) or ordem[i + 1][2].get("imagem") == "cobertura" or ordem[i + 1][2].get("fundo_de") or \
                (ordem[i + 1][0] != pi["bloco"] and any(not c.get("sobre") for c in b0.get("cobertura") or [])):
            return livre, 0.0
        rn = resolvidas[ordem[i + 1][:2]]
        s, antes = rn["pecas"][0][0], min(self.MORTO_PUXA, self._sem_voz(rn["clipe"], rn["pecas"][0][0], False))
        return livre, 0.0 if self._borrado(rn["clipe"], s - antes, s) else antes

    def _respiro_da_piada(self, fim_voz: float, t: float, resto: float, vf: float, vel: float, trilha) -> tuple[float, tuple[float, float, bool]]:
        """(o riso depois da resposta, (fim da voz, até onde o take dela serve de imagem, entra a reação?)). O silêncio do filme nunca passa do que há de
        imagem sem boca falando: o mesmo take até a palavra seguinte ou o fim da gravação e, dali, o take que vem ou a reação (`_reacao`),
        mudos por baixo da letra gigante (`_sem_trecho_morto` corta, `_efeitos` segura a letra)."""
        livre, entra = self._piada["imagem"]

        def coube(cabe: float) -> float:
            r = self.PIADA_RESPIRO
            while r > 0 and self._na_batida(t + r + resto, trilha) - fim_voz > cabe + 1e-3:
                r = round(r - 0.05, 3)
            return max(0.0, r)
        r, corte, reage = coube(livre / vf + entra / vel), livre / vf, False
        if r < self.PIADA_RESPIRO - 0.2 and self._piada["reacao"]:      # a reação fica pelo menos o tempo de se ver
            r, reage = coube(livre / vf + self.PIADA_RESPIRO + 0.8), True
            corte = max(0.0, min(corte, self._na_batida(t + r + resto, trilha) - fim_voz - self.MORTO_PISCA))
        a = f"a resposta da piada só tem {_br(r, 1)} s de riso: o material não tem mais imagem sem fala para depois dela"
        if r < 0.6 and a not in self.avisos:
            self.avisos.append(a)
        return r, (round(fim_voz, 4), round(fim_voz + corte, 4), reage)

    def _armar_piada(self, L, e: dict, host: dict, motion: list) -> dict:
        """A preparação na tela e a ficha da resposta gigante. A pergunta dita entra grande na palavra dela (`palavra_tela`, que já é a
        legenda daquele instante) e fica até a resposta; o resto do texto que cairia no meio sai. `origem.piada` leva para o desenho
        (montagem/efeitos.desenhar_piada) o começo da frase que a resposta completa e a figura de humor."""
        pi = self._piada
        ficha = {"efeito": e["id"], "figura": pi["figura"], "sobre": None}
        cid = str(host.get("fonte") or "").partition("_")[0]
        cx = self._rosto_perto(cid, host["s0"] + (e["de"] - host["t0"]) * float(host.get("vel") or 1.0))[1] if cid in self.clipe else None
        queixo = self._na_tela(cid, cx, host["enquadre"])[3] if cx else 0.42
        if cx and not host.get("rampa"):
            self._soco_da_piada(cid, cx, e, host)
        y = round(self._y(min(0.66, max(0.52, (queixo + 0.02 + 0.77) / 2))), 3)
        e["destino"], e["tamanho"] = [0.5, y], 0.12
        de = float(e["de"])
        fr = pi["pergunta"]
        if fr:
            pal = [w for w in self._palavras_filme(L) if w[0] < de]
            ts = [t for x in fr for t in tokens(x)]
            pos = next((k for k in range(len(pal) - len(fr), -1, -1) if [t for w in pal[k:k + len(fr)] for t in tokens(str(w[2]))] == ts), None)
            if pos is not None and 0.5 <= de - pal[pos][0] <= self.PIADA_PERGUNTA_S:
                corte = next((k for k, x in enumerate(fr) if set(tokens(x)) & self.INTERROGA), len(fr))
                while corte > 0 and set(tokens(fr[corte - 1])) <= self.LIGACAO:
                    corte -= 1
                ini, cauda = " ".join(fr[:corte]).upper(), " ".join(fr[corte:]).upper()
                # a resposta só completa o começo da frase quando a pergunta ACABA no «o quê?»: «qual é o segredo?» não tem lacuna no fim
                if set(tokens(" ".join(fr[corte:]))) <= self.INTERROGA | self.LIGACAO:
                    ficha["sobre"] = ini or None
                de = round(pal[pos][0] - CAM.ANTECIPA, 3)
                motion.append({"id": f"pergunta_{pi['bloco']}", "modelo": "palavra_tela", "de": de, "ate": e["de"],
                               "props": {"texto": "|".join(x for x in (ini, cauda) if x) + "?", "cor": "creme", "y": y},
                               "ancora": {"na_palavra": " ".join(fr), "t_palavra": pal[pos][0], "achou": True}})
        for x in list(motion):
            if x.get("modelo") in self.GRAFISMO_DE_TEXTO and x["id"] not in (f"pergunta_{pi['bloco']}", "gancho", "fecho") and x["de"] < e["ate"] and x["ate"] > de:
                if x["de"] < de - 0.6:
                    x["ate"] = round(de - 0.05, 3)
                    continue
                # 29/12: o rótulo do bloco seguinte saía por cruzar 0,09 s com o fim da janela: ele espera a piada acabar, se ainda der para ler
                if getattr(self, "fala_regua", 1) >= 2 and x["de"] >= e["ate"] - 0.6 and x["ate"] - e["ate"] - 0.05 >= 1.2:
                    x["de"] = round(e["ate"] + 0.05, 3)
                    continue
                motion.remove(x)
                self.avisos.append(f"{x['id']} ({x['modelo']}) saiu: a tela é da piada de {_br(de)} a {_br(e['ate'])} s")
        return ficha

    def _soco_da_piada(self, cid: str, cx: list, e: dict, host: dict) -> None:
        """A câmera espera aberta e fecha NA resposta (0,1 s), com o rosto no terço de cima: o peito é o lugar da letra gigante. Fonte sem
        pixel para fechar fica como está."""
        z1 = min(1.18, self.ABRE_AMPLIA / max(1e-6, self._ampliacao(cid) or 1.0))
        if z1 < 1.06:
            return
        dur = max(1e-6, float(host["t1"]) - float(host["t0"]))
        u = (float(e["de"]) + CAM.ANTECIPA - float(host["t0"])) / dur
        x, queixo = round(cx[0] + cx[2] / 2, 3), cx[1] + cx[3]
        y = round(min(1 - 0.5 / z1, max(0.5 / z1, queixo - 0.40 / z1 + 0.5 / z1)), 3)
        abre = [[0, 1.0, x, round(cx[1] + cx[3] / 2, 3)], [round(u, 3), 1.0, x, round(cx[1] + cx[3] / 2, 3)]] if u > 0.02 else []
        host["enquadre"] = [*abre, [round(min(0.98, u + 0.1 / dur) if abre else 0, 3), round(z1, 3), x, y], [1, round(z1 * 1.02, 3), x, y]]

    def _lista_nao_conta_a_piada(self, edl: dict) -> None:
        """A lista escrita na tela não entrega a resposta antes da hora (filme real: a resposta estava na lista 4 s antes da piada)."""
        f = (edl.get("origem") or {}).get("piada") or {}
        e = next((x for x in edl.get("efeitos") or [] if x.get("id") == f.get("efeito")), None)
        if e is None:
            return
        alvo = tokens(str(e.get("texto") or ""))
        for m in list(edl.get("motion") or []):
            its = (m.get("props") or {}).get("itens")
            if m.get("modelo") != "lista_mao" or not isinstance(its, list) or float(m["de"]) >= float(e["ate"]):
                continue
            fica = [i for i in its if tokens(str(i.get("texto") or "")) != alvo]
            if len(fica) == len(its):
                continue
            if len(fica) >= 2:
                m["props"]["itens"] = fica
            else:
                edl["motion"].remove(m)
            self.avisos.append(f"a lista {m['id']} não diz mais «{e['texto']}»: é a resposta da piada, e ela só aparece na hora")

    # --- movimento, tremor e ampliação (M2)
    def _serie(self, cid: str) -> dict | None:
        return self.mov.get(self.clipe[cid]["arquivo"])

    def _ampliacao(self, cid: str, zoom: float = 1.0) -> float | None:
        m = self.an[self.clipe[cid]["arquivo"]]["midia"]
        return MV.ampliacao(m.get("w"), m.get("h"), self.formato["w"], self.formato["h"], zoom)

    def _escala_tremor(self, cid: str, zoom: float) -> float:
        """px a 1080 do lado maior da fonte -> px na saída (o recorte apertado mostra o mesmo tremor maior)."""
        m = self.an[self.clipe[cid]["arquivo"]]["midia"]
        amp = self._ampliacao(cid, zoom)
        if amp is None:
            return 1.0
        return max(m["w"], m["h"]) / MV.ESCALA_REF * amp

    def _equivalente(self, c: dict, m: dict, precisa: float, dur: float | None = None, vel: float = 1.0) -> tuple[dict, dict] | None:
        """Outro momento do mesmo tipo, nota igual ou maior e duração suficiente, num clipe NATIVO na orientação da saída
        (ampliação <= 1): o recorte de uma fonte horizontal para 9:16 amplia ~1,8x e a imagem fica mole. Desempata pelo
        mesmo ambiente e pelo clipe mais perto na ordem de gravação (o filme segue a ordem cronológica).
        Com `dur` e `vel` (câmera lenta), cada candidato precisa de dur x a velocidade que ELE aguenta: um clipe de fps menor
        sobe a lenta (vel_minima) e lê mais fonte, e o momento dele tem de caber nisso."""
        ordem = {x["id"]: k for k, x in enumerate(self.cat["clipes"])}
        ref = self._nota_imagem(c["id"], m, precisa)
        cands = []
        for c2 in self.cat["clipes"]:
            amp = self._ampliacao(c2["id"])
            if c2["id"] == c["id"] or amp is None or amp > 1.0 + 1e-3:
                continue
            precisa2 = precisa
            if dur is not None and vel < 1.0 - 1e-6:
                fps2 = (self.an[self.clipe[c2["id"]]["arquivo"]].get("midia") or {}).get("fps")
                precisa2 = max(precisa, dur * max(vel, vel_minima(fps2, float(self.formato["fps"]))))
            for m2 in c2["momentos"]:
                if m2["id"] in self._mom_usados or m2["tipo"] != m["tipo"] or m2["nota"] < m["nota"] or m2["t1"] - m2["t0"] < precisa2:
                    continue
                q2 = self._nota_imagem(c2["id"], m2, precisa)
                if q2 is not None and (q2 < 0 or (ref is not None and q2 < ref - 0.05)):
                    continue                                 # nativo, mas tremido forte ou mais mole que o original
                mesmo_amb = bool(set(c2.get("ambientes") or []) & set(c.get("ambientes") or []))
                cands.append(((not mesmo_amb, abs(ordem[c2["id"]] - ordem[c["id"]]), -m2["nota"], m2["id"]), c2, m2))
        if not cands:
            return None
        _, c2, m2 = min(cands, key=lambda x: x[0])
        return c2, m2

    def _nota_imagem(self, cid: str, m: dict, precisa: float) -> float | None:
        """Nota de imagem (0-1, motor/movimento.notas) do melhor trecho de `precisa` s dentro do momento, já na escala da
        saída; -1 se o trecho inteiro treme forte; None sem série (não dá para julgar, não veta a troca)."""
        serie = self._serie(cid)
        if not serie:
            return None
        esc = self._escala_tremor(cid, 1.0)
        a, b, nota = MV.melhor_trecho(serie, precisa, m["t0"], m["t1"], escala=esc)
        return -1.0 if MV.tremor_forte(serie, a, b, esc) else nota

    def _qualidade_planos(self, planos: list) -> None:
        """Depois de montar os planos: estabilização pela série de 0,5 s e ampliação final de cada plano.

        - estab: com a série, o plano que treme acima de MV.LIMIAR_ESTAB (já convertido para px da saída) vai com
          "sim" (a montagem estabiliza mesmo se a medição dela no plano curto ficar no limite); sem tremor, "auto".
          Sem a série, vale a regra antiga (tremor dos quadros-chave). Tremor forte vira aviso: a estabilização
          corta e pode ondular.
        - ampliação: fonte x formato de saída x enquadre (o maior zoom do plano), x1,05 quando estabiliza (a margem
          mínima que a montagem usa). Acima de 1,0 o plano entra em origem.ampliacao e num aviso por clipe."""
        fortes = set()
        for p in planos:
            cid = p.get("_clipe")
            if not cid:
                continue
            zmax = max((k[1] for k in p.get("enquadre") or [[0, 1.0]]), default=1.0)
            serie = self._serie(cid)
            if serie:
                s1 = p["s0"] + (p["t1"] - p["t0"]) * p.get("vel", 1.0)
                esc = self._escala_tremor(cid, zmax)
                p["estab"] = "sim" if MV.precisa_estabilizar(serie, p["s0"], s1, esc) else "auto"
                if MV.tremor_forte(serie, p["s0"], s1, esc) and cid not in fortes:
                    fortes.add(cid)
                    self.avisos.append(f"{cid} @ {_br(p['s0'], 1)} s: tremor forte ({_br(MV.tremor_em(serie, p['s0'], s1) * esc, 1)} px na saída); "
                                       "estabilizado, mas prefira outro trecho")
            amp = self._ampliacao(cid, zmax)
            if amp is None:
                continue
            if p.get("estab") == "sim":
                amp = round(amp * 1.05, 3)
            p["_amp"] = amp
            self._amp[cid] = max(self._amp.get(cid, 0.0), amp)

    def _casar_transicoes(self, planos: list, fx: list, sfx: list) -> None:
        """Whip no sentido em que a câmera já está indo no fim do plano que sai (pedido do dono: cada transição junto
        com a cena). Câmera indo para a direita = imagem correndo para a esquerda = whip com dir -1; o som do whip vai
        para o mesmo lado. Câmera parada ou movimento vertical: fica o padrão do modelo."""
        for e in fx:
            if e["tipo"] != "whip":
                continue
            p = next((x for x in planos if x["t0"] <= e["t"] - 0.05 < x["t1"]), None)
            if not p:
                continue
            serie = self._serie(p["fonte"].partition("_")[0]) if p["fonte"].partition("_")[0] in self.clipe else None
            if not serie:
                continue
            s = p["s0"] + (e["t"] - 0.05 - p["t0"]) * p.get("vel", 1.0)
            mvto = MV.direcao_do_movimento(serie, s - 0.25)
            if mvto["direcao"] not in ("direita", "esquerda"):
                continue
            e["dir"] = -1 if mvto["direcao"] == "direita" else 1
            for fe, x in getattr(self, "_whips", []):           # o som DESTE whip, não qualquer sfx no mesmo tempo
                if fe is e:
                    x["pan"] = 0.4 if mvto["direcao"] == "direita" else -0.4

    def _produto_falado(self, edl: dict) -> None:
        """22/12 (reprovação da batida, itens 1, 5 e 6): produto sem imagem com nome e preço na palavra exata, num estilo de preço
        só; o placar da lista numerada (contador de itens e relógio); a etiqueta do topo em corpo de celular; e o registro do apoio
        de cena. Antes da grade, que confere as caixas de tudo. Direção sem `produtos` de texto e sem `lista`: só o corpo do rótulo muda."""
        d = self.d if isinstance(self.d, dict) else {}
        anc = None
        try:
            voc = getattr(self, "voc", None) or []
            corr = lambda t: ortografia_da_casa(aplicar_vocabulario(t, voc))      # noqa: E731 - a mesma correção da legenda
            anc, avs = PF.ancorar(d, edl, vocabulario=voc, corrigir=corr)
            tt = (self.m.get("texto_tela") or {}) if isinstance(self.m, dict) else {}
            modelo = PF.preco_modelo(self.ling) if self.contrato5 else (tt.get("modelo") or "rotulo")
            padrao = lambda tx: {"titulo": tx, "x": tt.get("x", 60), "y": tt.get("y", 330)}      # noqa: E731
            props_de = (lambda mod, tx: self._props_texto_tela(mod, tx, padrao(tx))) if self.contrato5 else (lambda mod, tx: padrao(tx))
            avs += PF.oferta_na_palavra(d, edl, modelo=modelo, props_de=props_de, som=(self.m.get("sfx") or {}).get("texto_tela"),
                                        vocabulario=voc, corrigir=corr, ancorados=anc)
            self.avisos.extend(a for a in avs if a not in self.avisos)
        except Exception as ex:  # noqa: BLE001 - produto falado nunca derruba a resolução
            anc = None
            self.avisos.append(f"produto falado ficou de fora (erro: {type(ex).__name__}: {str(ex)[:80]})")
        try:
            PF.rotulos_de_celular(edl)                      # antes do placar: ele tira a etiqueta da frente pela caixa já no corpo novo
        except Exception as ex:  # noqa: BLE001
            self.avisos.append(f"a etiqueta do topo ficou no corpo antigo (erro: {type(ex).__name__})")
        try:
            voc = getattr(self, "voc", None) or []
            self._contagem_fora = []                        # as contagens ditas que tiraram o contador (`_sem_contagem_na_ponta`)
            avs = PF.placar(d, edl, cor=self._cor_grafismo(), vocabulario=voc, ancorados=anc,
                            corrigir=lambda t: ortografia_da_casa(aplicar_vocabulario(t, voc)), fora_da_conta=self._contagem_fora)
            self.avisos.extend(a for a in avs if a not in self.avisos)
        except Exception as ex:  # noqa: BLE001 - o placar nunca derruba a resolução
            self.avisos.append(f"o placar ficou de fora (erro: {type(ex).__name__}: {str(ex)[:80]})")
        if getattr(self, "_apoio_cena", None):
            usadas = [(str(p.get("fonte") or "").partition("_")[0], float(p.get("s0") or 0.0)) for p in edl.get("planos") or []]
            achadas = [c for c in self._apoio_cena if not c.get("fora")]
            entrou = [c for c in achadas if any(f == "S" + re.sub(r"[^A-Za-z0-9]", "", str(c["arquivo"])) and c["t0"] - 0.2 <= s0 <= c["t1"]
                                                for f, s0 in usadas)]
            if entrou:
                edl.setdefault("origem", {})["apoio_de_cena"] = entrou
                self.avisos.extend(a for a in (f"apoio de cena ({c['bloco']}): «{c['produto']}» mostra {c['arquivo']} de {_br(c['t0'])} a {_br(c['t1'])} s "
                                               f"(«{c['desc'][:80]}»), mudo, na palavra" for c in entrou) if a not in self.avisos)
            # 22/12 (conferência barrou: a cena achada que não entrava ficava calada): quem lê os avisos sabe que a imagem existe
            for c in self._apoio_cena:
                if c in entrou:
                    continue
                motivo = c.get("fora") or "não coube na fala (o apoio dura de 0,7 a 3 s e sai antes do preço)"
                a = (f"apoio de cena ({c['bloco']}): a cena de «{c['produto']}» foi achada ({c['arquivo']}, {_br(c['t0'])} a {_br(c['t1'])} s) "
                     f"e NÃO entrou: {motivo}")
                if a not in self.avisos:
                    self.avisos.append(a)

    def _gravar_sfx(self, edl: dict) -> None:
        """22/12 (comando do dono: "sound effects de verdade"): cada som ganha uma GRAVAÇÃO do banco curado (motor/sfx_gravados.py);
        o nome antigo é a reserva. No fim de tudo, para os sons dos elementos na tela entrarem na mesma conta (nada repete)."""
        try:
            from motor import sfx_gravados as SFXG
            d = self.d if isinstance(self.d, dict) else {}
            rel = SFXG.vestir(edl.get("sfx") or [], edl.get("motion") or [], semente=str(self.cat.get("projeto") or ""),
                              clima=SFXG.clima_do_filme(d, [{"intensidade": b.get("intensidade")} for b in d.get("blocos") or []]),
                              sobre=SFXG.assunto(" ".join(str(v.get("texto") or "") for v in edl.get("voz") or [])) if self.cena_hoje else None)
            if rel["sem_gravacao"]:
                self.avisos.append(f"{rel['sem_gravacao']} som(ns) sem gravação no banco: ficou o som do kit")
        except Exception as ex:  # noqa: BLE001 - som é enriquecimento: o filme sai com os sons do kit
            self.avisos.append(f"os efeitos gravados ficaram de fora ({type(ex).__name__}); ficou o som do kit")

    def _variar_sfx(self, L, sfx: list) -> None:
        """Um som por transição, nunca o mesmo seguido (regra do dono, 09/12; motor/sfx_variado.py). O AUGE (bloco do drop ou
        de intensidade 5, só quando o modo deixa o pico ligado) ganha riser. Som que o modo de edição desligou não volta pela
        variação (modo sério: nada de abre, chip, embaralha… nas transições)."""
        from motor import sfx_variado as SFXV
        m, d = self.m, self.d
        pico = bool(((m.get("intensidade") or {}).get("5") or {}).get("fx"))
        drop = (d.get("trilha") or {}).get("drop_em") if (m.get("sfx") or {}).get("drop") else None
        auges = [bl["t0"] for b, bl in zip(d["blocos"], L["blocos"]) if (pico and b.get("intensidade", 0) >= 5) or b["id"] == drop]
        ativos = {v for v in (m.get("sfx") or {}).values() if v} | {t["sfx"] for t in (m.get("transicoes") or {}).values() if t and t.get("sfx")}
        evitar = {"abre", "chip", "cta", "embaralha", "impacto", "risco"} - ativos
        SFXV.variar(sfx, auges=auges, semente=str(self.cat.get("projeto") or ""), evitar=evitar)
        if self.contrato5:
            self._sem_som_repetido(sfx)

    def _props_texto_tela(self, modelo: str, tx: str, padrao: dict) -> dict:
        """16/12 (onda 5): props do grafismo de texto de tela escolhido (cada modelo do kit tem o seu contrato)."""
        cor = self._cor_grafismo()
        if modelo == "rotulo":
            return {**padrao, "cor": cor}
        if modelo == "palavra_tela":
            from motor import pedido as PED                      # 23/12: a cor que o dono pediu pelo nome vence a da família (rostos.decidir_impacto)
            dono = (self._dono_disse or [{}])[0]
            pedida = PED.cor_do_texto([dono.get("texto"), *(dono.get("_ajustes_do_dono") or [])])
            return {"texto": tx, "cor": pedida or ("vermelho" if cor == "vermelho" else "creme")}
        if modelo == "palavra_cores":
            return {"texto": tx}
        if modelo == "carimbo":
            return {"texto": tx, "selo": "", "y": 990}
        return padrao

    def _sem_som_repetido(self, sfx: list) -> None:
        """16/12 (onda 5): nenhum som igual duas vezes seguidas no filme. O 2o troca pelo próximo do mesmo banco da variação
        (motor/sfx_variado.py), com aviso; som que não está em banco nenhum troca por um whoosh do banco."""
        from motor import sfx_variado as SFXV
        ordem = sorted((x for x in sfx if x.get("som")), key=lambda x: float(x["t"]))
        trocas = 0
        for a, b in zip(ordem, ordem[1:]):
            if b["som"] != a["som"]:
                continue
            tipo = next((k for k, v in SFXV.BANCO.items() if b["som"] in v), "whoosh")
            banco = list(SFXV.BANCO[tipo])
            i = banco.index(b["som"]) if b["som"] in banco else -1
            prox = next((banco[(i + k) % len(banco)] for k in range(1, len(banco) + 1) if banco[(i + k) % len(banco)] != a["som"]), None)
            if prox:
                b["som"] = prox
                trocas += 1
        if trocas:
            self.avisos.append(f"{trocas} som(ns) iguais seguidos trocados pelo próximo do banco (nenhum som igual duas vezes seguidas)")

    def _cob(self, cb, b, t0, t1, som, lento, livre=None) -> dict | None:
        """O plano da cobertura. `livre` = (planos da fala, coberturas já decididas, L, há fala embaixo): no filme de hoje o pedaço do material sai
        de `cobertura_livre` (nem boca dizendo outra coisa, nem trecho que o filme já mostra); None = não entrou, e fica quem fala."""
        c, m = self.mom[cb["m"]]
        dur = t1 - t0
        ef = cb.get("efeito", "nenhum")
        vel = self._vel_real(c["id"], lento) if ef == "lento" else 1.0
        precisa = dur * vel
        amp = self._ampliacao(c["id"])
        if amp is not None and amp > 1.0 + 1e-3 and not c.get("_apoio"):   # fonte que amplia: há o mesmo momento numa fonte nativa?
            eq = self._equivalente(c, m, precisa, dur, lento if ef == "lento" else 1.0)
            if eq:
                self.avisos.append(f"cobertura {m['id']} trocada por {eq[1]['id']}: {c['id']} ampliaria {_br(amp)}x para "
                                   f"{self.formato['w']}x{self.formato['h']}, {eq[0]['id']} é nativo")
                self._mom_usados.add(eq[1]["id"])
                self.__dict__.setdefault("_mom_trocado", {})[cb["m"]] = eq[1]["id"]   # o som pontual do momento segue a troca
                c, m = eq
                # a velocidade depende do fps do clipe NOVO: recalcula antes de escolher o trecho (s0) que o plano lê
                vel = self._vel_real(c["id"], lento) if ef == "lento" else 1.0
                precisa = dur * vel
        s0 = m["t0"] + 0.15 if m["t1"] - m["t0"] > precisa + 0.3 else m["t0"]
        serie = self._serie(c["id"])
        v_rampa = self._vel_real(c["id"], 0.4, "rampa") if ef == "rampa" else 0.4   # o miolo lento da rampa também é lenta
        consome = {"rampa": (1.04 + 0.3 * v_rampa) * dur, "congela": 0.5 * dur}.get(ef, precisa)   # quanto da fonte o efeito lê
        if serie and m["t1"] - m["t0"] > consome + 0.1:     # o trecho mais nítido e firme dentro do momento escolhido
            # mantém a margem antiga de 0,15 s quando cabe: o momento da visão costuma começar num corte de cena e os
            # primeiros quadros do plano anterior vazariam (melhor_trecho desempata para o começo da janela)
            lo = m["t0"] + 0.15 if m["t1"] - m["t0"] > consome + 0.3 else m["t0"]
            s0 = MV.melhor_trecho(serie, consome, lo, m["t1"], escala=self._escala_tremor(c["id"], 1.0))[0]
        extra = {"_cob": True, "_m0": float(m["t0"])}
        if livre and self.cena_hoje and not c.get("_apoio"):
            lo = m["t0"] + 0.15 if m["t1"] - m["t0"] > consome + 0.3 else m["t0"]
            s, leva, porque = COBL.trecho(self, c, m, consome, lo, t0, t1, *livre[:3], sobre=livre[3], encolhe=livre[3] and ef not in ("rampa", "congela"), eu=id(cb))
            fala = COBL.no_take(self, c, m, t0, t1, livre[0]) if s is None and livre[3] and ef == "punch" else None
            extra["_livre"] = {"m": m, "sobre": livre[3], "lo": lo, "fixo": s is None}
            if fala is not None:                             # zoom de impacto em quem fala: o próprio take, em sincronia
                t1, vel = min(t1, fala["t1"]), fala["vel"]
                s0, dur = fala["s0"] + (t0 - fala["t0"]) * vel, t1 - t0
            elif s is None:
                self.avisos.append(f"cobertura {m['id']} ({b['id']}, {_br(t0, 1)} s): " + (f"não entrou, {porque}; fica quem fala" if livre[3] else porque))
                if livre[3]:
                    return None
            else:
                s0 = s
                if leva < consome - 1e-6:                    # o pedaço livre é menor que o pedido: a imagem sai antes
                    t1 = t0 + leva / vel
                    dur = t1 - t0
        if not c.get("_apoio") and (cb.get("busca_en") or cb.get("origem_ok")):
            # 22/12: com `m` do material, `busca_en` é a reserva: se a conferência reprovar o take, o conserto procura esta imagem.
            # Vão junto o limite que o diretor pôs (`origem_ok`) e os produtos do bloco: o que o cliente vende nunca vem de banco
            prods = [" ".join(f"{x.get('nome') or ''} {x.get('na_palavra') or ''}".split())[:120] for x in b.get("produtos") or [] if isinstance(x, dict)]
            extra["reserva"] = {"busca": str(cb.get("busca") or cb.get("busca_en") or "")[:80],
                                **({"busca_en": str(cb["busca_en"])[:80]} if cb.get("busca_en") else {}),
                                **({"origem_ok": cb["origem_ok"]} if cb.get("origem_ok") else {}),
                                **({"produtos": [x for x in prods if x][:6]} if any(prods) else {})}
        zoom = 1.0
        if ef == "punch" or ef == "atras":
            zoom = 1.12
        if ef == "rampa":
            a = s0
            extra["rampa"] = [[0, round(a, 3)], [0.35, round(a + 0.35 * dur * 1.6, 3)], [0.65, round(a + 0.35 * dur * 1.6 + 0.3 * dur * v_rampa, 3)],
                              [1, round(a + 0.65 * dur * 1.6 + 0.3 * dur * v_rampa, 3)]]
        if ef == "congela":
            extra["rampa"] = [[0, round(s0, 3)], [0.5, round(s0 + 0.5 * dur, 3)], [1, round(s0 + 0.5 * dur, 3)]]
        if ef == "janela":
            extra["janela"] = {"x": 0.08, "y": 0.2, "w": 0.84, "h": 0.42, "titulo": m["tipo"].replace("_", " ").upper()}
        if m["tipo"] == "impacto":
            extra["flash"] = [[0.0, 0.12, 0.8]]
        kf = self._camera_cob(c["id"], s0, b, ef, cb) if self.contrato5 else None
        p = self._plano("C", b["id"], t0, t1, c["id"], s0, vel, zoom, kf=kf, **extra)
        if ef == "punch" and not self.contrato5:
            p["enquadre"] = [[0, 1.0, p["enquadre"][0][2], p["enquadre"][0][3]], [1, 1.15, p["enquadre"][0][2], p["enquadre"][0][3]]]
        if cb.get("sobre") is None:
            p["som_direto_db"] = som.get(m["tipo"], -20)
        if c.get("_cena"):
            # 22/12 (conferência barrou: o único apoio de cena do filme real saiu com `seguir: rosto` e o enquadre no rosto de
            # 0,5 s antes, não na etiqueta): a cena mostra o PRODUTO. Não segue rosto e o enquadre volta para o meio do quadro,
            # com o mesmo movimento
            cx, cy = self._enquadre(c["id"], s0, 1.0, 1.0)[0][2:4]
            p["seguir"] = "nao"
            p["enquadre"] = [[k[0], k[1], round(min(1.0, max(0.0, k[2] - cx + 0.5)), 3), round(min(1.0, max(0.0, k[3] - cy + 0.5)), 3), *k[4:]]
                             for k in p["enquadre"]]
        return p

    def _camera_cob(self, cid: str, s0: float, b: dict, ef: str, cb: dict) -> list:
        """16/12 (onda 5): câmera do apoio. O zoom de impacto (efeito punch) só no AUGE marcado: fora dele vira aviso e um
        plano parado fechado (o recorte fica, o soco sai). «atras» segura 1,12 parado (camada atrás da pessoa). Sem efeito de
        câmera: a do bloco ou parado/afastar/deriva em rodízio próprio (o apoio não gasta a curva da fala)."""
        cx, cy = self._enquadre(cid, s0, 1.0, 1.0)[0][2:4]
        if ef == "punch":
            if LING.bloco_e_auge(self.d, b) and (self.ling.get("camera") or {}).get("punch_no_auge"):
                return LING.enquadre("punch_auge", cx, cy)
            self.avisos.append(f"zoom de impacto {cb.get('m')} ({b.get('id')}): punch só no AUGE marcado e na linguagem que usa punch; "
                               "entrou parado fechado")
            return LING.enquadre("parado_fechado", cx, cy)
        if ef == "atras":
            return LING.enquadre("parado_fechado", cx, cy)
        pedida = b.get("camera")
        if pedida == "punch_auge" and not LING.bloco_e_auge(self.d, b):
            pedida = None
        if pedida in ("troca_eixo", None):
            k = self.__dict__.get("_cob_i", 0)
            self._cob_i = k + 1
            pedida = ("afastar", "parado", "deriva")[k % 3]
        return LING.enquadre(pedida, cx, cy, 1 if self.__dict__.get("_cob_i", 0) % 2 else -1)

    # --- efeitos-assinatura (17/12, onda 11)
    EFEITO_DUR = {"janela_tela": 4.0, "texto_objeto": 2.6, "texto_atras": 2.4}
    EFEITO_MIN = 1.2
    EFEITO_MIN_CURTO = {"texto_objeto": 0.9, "texto_atras": 1.0}   # 18/12: encurtado para caber (o voo cabe em 0,9 s)
    EFEITO_PROCURA_S = 8.0                                         # até onde procura outro plano depois do momento pedido
    EFEITO_ATRASO_MAX = 2.0                                        # 22/12: texto que sai da boca: até isto depois da palavra, no mesmo take
    JANELA_MIN = 1.8                                               # 22/12: menos que isto não dá para ver o que acontece dentro da janela
    PLANO_SOBRA_MIN = 0.5                                          # o corte que anda não deixa um pedaço de plano menor que isto
    JANELA_TREMOR_PESO = 12.0                                      # px de tremor -> px/s (um gesto vai e volta ~2 vezes por segundo)
    JANELA_TREMOR_MAX = 3 * MV.LIMIAR_FORTE                        # acima disto é tranco da câmera, não ação
    # o que escreve o texto do filme na tela, e o som com que cada um entra (chave do modelo de vídeo, som do kit)
    GRAFISMO_DE_TEXTO = {"rotulo": ("texto_tela", None), "palavra_tela": ("texto_tela", "risco"), "palavra_cores": ("chip", "chip"),
                         "carimbo": ("texto_tela", None), "produto_palavra": ("texto_tela", None), "palavra_contorno": ("drop", "abre"),
                         "cartao_tipo": ("impacto", "impacto")}
    LIGACAO = frozenset(tokens("a o as os um uma de do da dos das e é no na nos nas ao à pra para então só"))

    def _palavra_do_texto(self, L, txt: str, na_palavra, anc: dict | None, t: float, fim: float) -> float | None:
        """22/12 (p_484280532a v10: «PEGA MARIDO» saía da boca 1,2 s antes de ser dito): quando começa a 1a palavra do PRÓPRIO texto. O
        diretor ancora na frase («então pega marido») e o texto é só o fim dela. Em ordem: o texto dito a partir da âncora, dentro da
        fala; a 1a palavra dele dentro de `na_palavra`; a própria âncora. None = o texto não é dito ali (vale o instante pedido)."""
        ini = float(anc["t_palavra"]) if anc and anc.get("t_palavra") is not None else None
        de = ini if ini is not None else t
        pal = [w for w in self._palavras_filme(L) if de - 0.06 <= w[0] < fim]
        corr = lambda x: ortografia_da_casa(aplicar_vocabulario(x, self.voc))      # noqa: E731 - a mesma correção da legenda
        if txt and pal:
            a = CAM.achar(txt, pal, perto=de, vocabulario=self.voc, corrigir=corr)
            if a["achou"]:
                return float(a["t"])
            alvo = tokens(txt)[:1]
            if ini is not None:
                for w in pal[:len(tokens(str(na_palavra or ""))) + 1]:
                    if alvo and alvo[0] in tokens(str(w[2])) + tokens(corr(str(w[2]))):
                        return float(w[0])
        elif pal and ini is None:                            # sem texto: o título é o que se diz ali (`_texto_da_fala`)
            return float(pal[0][0])
        return ini

    @staticmethod
    def _tem_rosto(p: dict, fonte_voz) -> bool:
        return p.get("fonte") == fonte_voz or p.get("seguir") == "rosto" or bool(p.get("pessoa"))

    def _host_na_palavra(self, t: float, fonte_voz, planos: list, dur: float, bloco, duracao: float):
        """22/12: o plano do texto que SAI DA BOCA. Ele nunca começa antes da palavra (`t` = palavra - 0,1 s): a piada contada antes da
        hora morre. Em ordem: (1) o plano com rosto daquele instante, encurtado até EFEITO_MIN_CURTO; (2) a palavra na boca do corte: o
        plano que está entrando; (3) o corte de câmera do MESMO take anda para depois do efeito; (4) a continuação do take, até
        EFEITO_ATRASO_MAX depois; (5) o apoio sem rosto que está no ar. Devolve o mesmo que `_host_efeito`."""
        minimo, curto = self.EFEITO_MIN, self.EFEITO_MIN_CURTO["texto_objeto"]
        ords = sorted(planos, key=lambda p: p["t0"])

        def cabe(p, de, rot=None):
            ate = min(de + dur, float(p["t1"]), duracao)
            if ate - de < curto - 1e-6:
                return None
            return p, round(de, 3), round(ate, 3), ", ".join(x for x in (rot, None if ate - de >= min(minimo, dur) - 1e-6 else "encurtado") if x) or None
        dentro = sorted((p for p in ords if p["t0"] - 1e-3 <= t < p["t1"]), key=lambda p: p.get("fonte") != fonte_voz)
        com = [p for p in dentro if self._tem_rosto(p, fonte_voz)]
        depois = [p for p in ords if t < p["t0"] <= t + self.EFEITO_ATRASO_MAX and p.get("fonte") == fonte_voz
                  and (not bloco or p.get("bloco") == bloco)]
        for p in com:
            r = cabe(p, max(t, float(p["t0"])))
            if r:
                return r
        for p in (x for x in depois if x["t0"] <= t + 2 * CAM.ANTECIPA):
            r = cabe(p, float(p["t0"]))
            if r:
                return r
        for p in com:
            alvo = min(t + min(dur, minimo), duracao)
            fim = self._alcance(planos, p, alvo)
            if fim - t >= curto - 1e-6:
                self._mover_corte(planos, p, fim)
                r = cabe(p, max(t, float(p["t0"])), "o corte do mesmo take andou para depois do efeito")
                if r:
                    return r
        for p in depois:
            r = cabe(p, float(p["t0"]), "na continuação do mesmo take")
            if r:
                return r
        for p in dentro:
            r = cabe(p, max(t, float(p["t0"])), "num plano sem rosto (posição padrão)") if p not in com else None
            if r:
                return r
        return None, (f"da palavra ({_br(t + CAM.ANTECIPA)} s) em diante não há {_br(curto, 1)} s no plano nem na continuação do take; antes da "
                      "palavra ele não entra"), None, None

    # --- o corte de câmera que anda (22/12): dá tempo ao efeito sem mexer na fala nem inventar imagem
    @staticmethod
    def _segue_o_take(p: dict, q: dict) -> bool:
        """`q` continua `p` na mesma gravação, sem salto (corte de escala sobre a mesma fala): o corte entre eles pode andar."""
        if p.get("fonte") != q.get("fonte") or p.get("bloco") != q.get("bloco") or p.get("cor") != q.get("cor"):
            return False
        if any(x.get(k) for x in (p, q) for k in ("rampa", "cena", "janela", "cor_cenas", "desfocar")) or p.get("origem") != q.get("origem"):
            return False
        vp, vq = float(p.get("vel") or 1.0), float(q.get("vel") or 1.0)
        return abs(vp - vq) < 1e-6 and abs(p["s0"] + (p["t1"] - p["t0"]) * vp - q["s0"]) < 0.05

    def _alcance(self, planos: list, p: dict, alvo: float, pausa: float | None = None) -> float:
        """Até onde (tempo do filme) o plano `p` pode ir: por cima dos planos que continuam o mesmo take e, com `pausa` (fim do trecho sem
        voz logo depois dele), por cima do plano da mesma gravação que só cobre a pausa."""
        fim, ult = float(p["t1"]), p
        ini_f, fim_f = self._limites_da_fonte(str(p.get("fonte") or "").partition("_")[0], float(p["s0"])) if pausa is not None else (0.0, None)
        for q in sorted((x for x in planos if x["t0"] >= p["t1"] - 1e-3 and x is not p), key=lambda x: x["t0"]):
            if fim >= alvo - 1e-6 or abs(q["t0"] - fim) > 0.02:
                break
            if ult is not None and self._segue_o_take(ult, q):
                fim, ult = min(alvo, float(q["t1"])), q
                continue
            if pausa is None or q.get("fonte") != p.get("fonte") or q.get("bloco") != p.get("bloco") or any(x.get(k) for x in (p, q) for k in ("rampa", "cena")):
                break
            novo = min(alvo, float(q["t1"]), pausa)
            if fim_f:
                novo = min(novo, p["t0"] + (fim_f - MARGEM_FIM_FONTE - p["s0"]) / float(p.get("vel") or 1.0))
            if novo <= fim + 1e-6:
                break
            fim, ult = novo, None                            # daqui em diante a fonte de `p` já não casa com a dos vizinhos
        return round(fim, 4)

    def _mover_corte(self, planos: list, p: dict, ate: float) -> None:
        """O plano `p` vai até `ate`; o que estava por baixo começa depois dele no ponto certo da fonte. Sobra menor que
        PLANO_SOBRA_MIN do mesmo take entra inteira em `p` (nada de plano que pisca). NO LUGAR."""
        for q in sorted((x for x in planos if x is not p and x["t0"] >= p["t1"] - 1e-3 and x["t0"] < ate - 1e-6), key=lambda x: x["t0"]):
            segue = self._segue_o_take(p, q)
            if q["t1"] <= ate + 1e-3 or (segue and q["t1"] - ate < self.PLANO_SOBRA_MIN):
                p["t1"] = q["t1"]
                planos.remove(q)
                continue
            q["s0"] = round(q["s0"] + (ate - q["t0"]) * float(q.get("vel") or 1.0), 4)
            p["t1"] = q["t0"] = round(ate, 4)

    # --- a janela que mostra a ação (22/12)
    def _trecho_do_momento(self, cid: str, m: dict, dur: float) -> float:
        """Onde, no momento, a janela começa. 22/12 (p_484280532a v10): 1,3 s do COMEÇO de um momento de 8 s mostravam o homem debruçado; ele
        ergue a peça 2 s depois. A série de movimento (motor/movimento.py) diz onde a imagem mais mexe: o pico fica no primeiro terço da
        janela, para a ação começar e se completar. Chicote e tranco da câmera não são ação. Sem a série, ou sem nada que se
        destaque, o meio do momento (nunca o começo, onde a ação ainda não aconteceu)."""
        a, b = float(m["t0"]), float(m["t1"])
        if b - a <= dur + 0.3:
            return a
        lo, hi = a + 0.15, b - dur
        meio = round(a + (b - a - dur) / 2, 3)
        serie = self._serie(cid)
        if not serie or not serie.get("t") or float(serie.get("falhas") or 0.0) > MV.FALHAS_MAX:
            return meio
        passo = float(serie.get("passo") or MV.PASSO)
        jan = []                                             # (início, movimento em px/s, serve)
        for t, tr, px, py in zip(serie["t"], serie["tremor"], serie["pan_x"], serie["pan_y"]):
            if t < b and t + passo > a:
                v = math.hypot(px, py)
                jan.append((float(t), v + self.JANELA_TREMOR_PESO * tr, v <= MV.PAN_CHICOTE and tr <= self.JANELA_TREMOR_MAX))
        bons = sorted((x for x in jan if x[2] and x[0] >= a - 1e-6 and x[0] + passo <= b + 1e-6), key=lambda x: (-x[1], x[0]))
        if not bons or bons[0][1] < max(MV.PAN_MIN, 1.25 * sorted(x[1] for x in bons)[len(bons) // 2]):
            return meio
        piso = sorted(x[1] for x in bons)[len(bons) // 2]
        for t, mov, _ in bons:
            if mov < max(MV.PAN_MIN, piso):
                break
            s = min(hi, max(lo, t + passo / 2 - dur / 3))
            if all(ok for x, _, ok in jan if x < s + dur - 1e-6 and x + passo > s + 1e-6):
                return round(s, 3)
        return meio

    def _conteudo_da_janela(self, mid: str, dur: float) -> dict:
        c, m = self.mom[mid]
        cid, s0 = c["id"], self._trecho_do_momento(c["id"], m, dur)
        return {"momento": mid, "fonte": self.fonte_de(cid, s0), "s0": round(s0, 4), "vel": 1.0, "enquadre": self._enquadre(cid, s0, 1.0, 1.04),
                "estab": self._estab(cid, s0, s0 + dur), "cor": self._cor(cid, s0)}

    def _janelas_no_minimo(self, edl: dict) -> None:
        """22/12 (p_484280532a v10: a janela nasceu com 1,8 s, a régua do portão cortou a fala por baixo dela e sobrou 1,3 s): depois dos
        cortes, cada janela_tela com menos de JANELA_MIN procura o tempo que falta. Em ordem: dentro do plano dela; o corte do mesmo take
        (ou da pausa logo depois) anda; outro plano da mesma fala; o que der do 2o. Sem espaço, fica como está."""
        planos, efs = edl.get("planos") or [], edl.get("efeitos") or []
        for e in efs:
            de, ate = float(e["de"]), float(e["ate"])
            if e.get("tipo") != "janela_tela" or ate - de >= self.JANELA_MIN - 1e-3:
                continue
            p = next((x for x in planos if x["t0"] - 1e-3 <= de < x["t1"]), None)
            if p is None:
                continue
            outros = [(float(x["de"]), float(x["ate"])) for x in efs if x is not e] + \
                     [(float(x["de"]), float(x["ate"])) for x in edl.get("motion") or [] if x.get("atras")]
            livre = lambda a, b: not any(x < b - 1e-3 and y > a + 1e-3 for x, y in outros)      # noqa: E731, B023

            def no_plano(q):
                a = max(float(q["t0"]), min(de, float(q["t1"]) - self.JANELA_MIN))      # noqa: B023
                return (a, a + self.JANELA_MIN) if a + self.JANELA_MIN <= q["t1"] + 1e-3 and livre(a, a + self.JANELA_MIN) else None      # noqa: B023
            novo = no_plano(p)
            if novo is None:
                a = float(p["t0"])
                bl = next((x for x in edl.get("blocos") or [] if x.get("id") == p.get("bloco")), None)
                pausa = min([float(v["t0"]) for v in edl.get("voz") or [] if v["t1"] > p["t1"] + 0.02] + [float((bl or p)["t1"])])
                fim = self._alcance(planos, p, a + self.JANELA_MIN, pausa if pausa > p["t1"] + 0.02 else None)
                v = max(edl.get("voz") or [], key=lambda x: min(ate, x["t1"]) - max(de, x["t0"]), default=None)      # noqa: B023
                da_fala = [x for x in edl.get("voz") or [] if v and x.get("fala") == v.get("fala") and x.get("bloco") == v.get("bloco")]
                viz = [q for q in planos if q is not p and v and q.get("bloco") == v.get("bloco") and self._tem_rosto(q, v["fonte"])
                       and q["t1"] > min(x["t0"] for x in da_fala) and q["t0"] < max(x["t1"] for x in da_fala)]
                cands = [(q, n) for q in viz for n in [no_plano(q)] if n]
                if fim >= a + self.JANELA_MIN - 1e-3 or not cands:
                    if fim - a >= ate - de + 0.15 and livre(a, fim):
                        self._mover_corte(planos, p, fim)
                        novo = (a, min(fim, a + self.JANELA_MIN))
                else:
                    p, novo = min(cands, key=lambda x: abs(x[1][0] - de))      # noqa: B023
            if novo is None:
                continue
            e.update(de=round(novo[0], 4), ate=round(min(novo[1], float(p["t1"])), 4), plano=p["id"])
            mid = (e.get("conteudo") or {}).get("momento")
            if mid in self.mom:
                e["conteudo"] = self._conteudo_da_janela(mid, e["ate"] - e["de"])
                if e["conteudo"]["fonte"] not in (edl.get("fontes") or {}):
                    edl.setdefault("fontes", {}).update(self._fontes({e["conteudo"]["fonte"]}))
            for it in (edl.get("origem") or {}).get("itens_pedido") or []:
                if isinstance(it, dict) and it.get("ref") == e["id"]:
                    it["quando"] = [e["de"], e["ate"]]
                    if it.get("plano"):
                        it["plano"] = p["id"]
            self.avisos.append(f"efeito janela_tela {e['id']}: {_br(ate - de, 1)} s era pouco para ver o que passa nela; agora {_br(e['ate'] - e['de'], 1)} s "
                               f"({_br(e['de'])} a {_br(e['ate'])} s, plano {p['id']})")

    # --- um auge só (22/12)
    def _texto_da_camada(self, x: dict) -> list[str]:
        pr = x.get("props") or {}
        bruto = pr.get("texto") or pr.get("titulo") or " ".join(str(y) for y in pr.get("partes") or pr.get("linhas") or [])
        tk = tokens(str(bruto).replace("*", " "))
        return [w for w in tk if w not in self.LIGACAO] or tk

    def _so_o_efeito_diz(self, efeitos: list, motion: list, sfx: list) -> None:
        """22/12 (p_484280532a v10): «PEGA MARIDO» apareceu grande na tela 3 s antes de sair da boca: quem já leu a piada não ri dela. O grafismo com o
        mesmo texto de um texto_objeto/texto_atras, antes ou durante o efeito, sai com o som dele. Depois do efeito pode ficar. O título do
        gancho não sai (o filme ficaria sem abertura): só avisa. O fecho também não: o convite dito na última fala costuma ser o próprio CTA,
        e o cartão que o fixa no fim não estraga surpresa nenhuma (sem ele o filme termina sem fecho e sem o som dele)."""
        ditos = [(tokens(e["texto"]), float(e["ate"]), e["texto"]) for e in efeitos if e.get("tipo") == "texto_objeto" and e.get("texto")]
        atras = [x for x in motion if str(x.get("id", "")).startswith("ef_")]
        ditos += [(self._texto_da_camada(x), float(x["ate"]), " ".join((x.get("props") or {}).get("linhas") or [])) for x in atras]
        sons = self.m.get("sfx") or {}
        for toks, ate, txt in ditos:
            alvo = [w for w in toks if w not in self.LIGACAO] or toks
            for x in list(motion):
                if not alvo or x.get("id") == "fecho" or any(x is y for y in atras) or float(x["de"]) >= ate - 1e-3 or self._texto_da_camada(x) != alvo:
                    continue
                if x.get("id") == "gancho":
                    self.avisos.append(f"o título do gancho já diz «{txt}», o texto do efeito: a surpresa perde força (troque o gancho)")
                    continue
                if x.get("modelo") not in self.GRAFISMO_DE_TEXTO:
                    continue
                motion.remove(x)
                chave, kit = self.GRAFISMO_DE_TEXTO[x["modelo"]]
                som = next((y for y in sfx if y.get("som") in {kit, sons.get(chave)} - {None} and not y.get("_transicao")
                            and (abs(float(y["t"]) - float(x["de"])) < 2e-3 or (x["modelo"] == "cartao_tipo" and x["de"] <= y["t"] <= x["ate"]))), None)
                if som is not None:
                    sfx[:] = [y for y in sfx if y is not som]
                self.avisos.append(f"{x['id']} ({x['modelo']}) saiu: «{txt}» é o texto do efeito e só aparece nele, na hora em que é dito")

    def _host_efeito(self, tipo: str, t: float, fonte_voz: str | None, planos: list, dur: float, bloco, duracao: float):
        """18/12: o plano onde o efeito cabe, sem barrar o efeito por falta de "1,2 s livres". Em ordem: (1) o plano que
        contém o momento pedido, começando no momento; (2) o mesmo plano, deslocado para trás dentro dele (o efeito começa
        mais cedo para caber); (3) encurtado até o mínimo do tipo; (4) o primeiro plano com rosto (da fonte de quem fala,
        `seguir: rosto` ou `pessoa`) depois do momento, no mesmo bloco ou até EFEITO_PROCURA_S; (5) o último antes dele no
        bloco. Devolve (plano, de, ate, ajuste|None) ou (None, motivo)."""
        minimo = self.EFEITO_MIN
        curto = self.EFEITO_MIN_CURTO.get(tipo, minimo)
        ords = sorted(planos, key=lambda p: p["t0"])

        def com_rosto(p) -> bool:
            return p.get("fonte") == fonte_voz or p.get("seguir") == "rosto" or bool(p.get("pessoa"))

        def encaixe(p, t_ini: float, m: float):
            de = max(t_ini, p["t0"])
            ate = min(de + dur, p["t1"], duracao)
            if ate - de >= m - 1e-6:
                return round(de, 3), round(ate, 3)
            de2 = max(p["t0"], min(de, p["t1"] - dur))       # desloca para trás dentro do plano
            ate2 = min(de2 + dur, p["t1"], duracao)
            if ate2 - de2 >= m - 1e-6:
                return round(de2, 3), round(ate2, 3)
            return None
        dentro = [p for p in ords if p["t0"] - 1e-3 <= t < p["t1"]]
        dentro.sort(key=lambda p: (p.get("fonte") != fonte_voz,))

        def no_momento(cands):
            for m, rot in ((minimo, None), (curto, "encurtado")):
                for p in cands:
                    r = encaixe(p, t, m)
                    if r:
                        aj = rot or (None if abs(r[0] - max(t, p["t0"])) < 1e-3 else "deslocado para trás no plano")
                        return p, r[0], r[1], aj
            return None
        # o efeito se ancora em quem fala (boca, fone, janela atrás dela): plano COM rosto primeiro; apoio sem rosto por último
        achado = no_momento([p for p in dentro if com_rosto(p)])
        if achado:
            return achado
        mesmo_bloco = (lambda p: p.get("bloco") == bloco) if bloco else (lambda p: True)
        depois = [p for p in ords if p["t0"] >= t - 1e-3 and p["t0"] <= t + self.EFEITO_PROCURA_S and mesmo_bloco(p)]
        antes = [p for p in reversed(ords) if p["t1"] <= t + 1e-3 and mesmo_bloco(p)]
        for grupo, rot in ((depois, "no plano seguinte com rosto"), (antes, "no plano anterior com rosto")):
            for m in (minimo, curto):
                for p in grupo:
                    r = encaixe(p, p["t0"], m) if com_rosto(p) else None
                    if r:
                        return p, r[0], r[1], rot + ("" if m == minimo else ", encurtado")
        achado = no_momento([p for p in dentro if not com_rosto(p)])
        if achado:
            return achado[0], achado[1], achado[2], (achado[3] + ", " if achado[3] else "") + "num plano sem rosto (posição padrão)"
        return None, f"nenhum plano com rosto e {_br(curto, 1)} s livres perto de {_br(t)} s", None, None

    def _efeitos_dos_itens(self) -> list[tuple[dict, dict]]:
        """18/12: item do conceito (`itens_pedido` com `efeito`) que a direção NÃO pôs em `blocos[].efeitos` vira efeito
        completado aqui, a partir do próprio item (efeito + bloco + quando + texto/momento quando dados). Devolve
        [(bloco, spec)], com spec["_do_item"] = id do item. Casa como `itens_pedido.itens_do_pedido`: mesmo tipo e, se o item
        dá bloco, mesmo bloco; o primeiro livre."""
        blocos = self.d.get("blocos") or []
        livres = [(b, ef) for b in blocos for ef in b.get("efeitos") or []]
        usados: set[int] = set()
        out = []
        for it in self.d.get("itens_pedido") or []:
            if not isinstance(it, dict):
                continue
            tipo = it.get("efeito")
            if tipo not in ("janela_tela", "texto_objeto", "texto_atras"):
                continue
            achou = False
            for i, (b, ef) in enumerate(livres):
                if i in usados or ef.get("tipo") != tipo or (it.get("bloco") and b.get("id") != it["bloco"]):
                    continue
                usados.add(i)
                achou = True
                break
            if achou:
                continue
            b = next((x for x in blocos if x.get("id") == it.get("bloco")), None)
            if b is None:
                b = next((x for x in blocos if x.get("falas")), blocos[0] if blocos else None)
            if b is None:
                continue
            desc = str(it.get("descricao") or "")
            low = desc.lower()
            spec: dict = {"tipo": tipo, "_do_item": it.get("id") or desc[:40]}
            q = it.get("quando")
            if isinstance(q, str) and q.strip():
                spec["na_palavra"] = q.strip()
            elif isinstance(q, (int, float)):
                spec["_t"] = float(q)
            if it.get("dur"):
                spec["dur"] = it["dur"]
            if tipo == "janela_tela":
                spec["momento"] = it.get("momento") or self._momento_para_tela(desc)
                if it.get("regiao"):
                    spec["regiao"] = it["regiao"]
            else:
                if it.get("texto"):
                    spec["texto"] = it["texto"]
                if tipo == "texto_objeto":
                    entra = any(k in low for k in ("entra", "ouvid", "ouve", "no fone", "na concha", "orelha"))
                    sai = any(k in low for k in ("sai", "fala", "dit", "microfone", "título", "titulo"))
                    spec["sentido"] = it.get("sentido") or ("entra" if entra and not sai else "sai")
                    spec["ancora"] = it.get("ancora") or ("orelha" if spec["sentido"] == "entra" else "boca")
            out.append((b, spec))
        return out

    def _momento_para_tela(self, desc: str) -> str | None:
        """O momento do catálogo que passa na janela quando o item não diz: o de melhor nota que ainda não entrou, que não
        é da fonte de quem fala e tem pelo menos 2 s; palavra do item na descrição do momento conta a favor."""
        fontes_voz = {"C" + str(fd.get("id", "F"))[1:].split(".")[0] for b in self.d.get("blocos") or [] for fd in b.get("falas") or []}
        palavras = {w for w in re.findall(r"[a-zà-ú]{4,}", desc.lower())}
        melhor, nota_m = None, -1e9
        for mid, (c, m) in self.mom.items():
            if mid in self._mom_usados or m["t1"] - m["t0"] < 2.0:
                continue
            txt = " ".join(str(m.get(k) or "") for k in ("desc", "descricao", "rotulo", "o_que", "tipo")).lower()
            nota = float(m.get("nota") or 0) + 2.0 * sum(1 for w in palavras if w in txt) - (3.0 if c.get("id") in fontes_voz else 0.0)
            if nota > nota_m:
                melhor, nota_m = mid, nota
        return melhor

    def _fim_da_resposta(self, L, palavra: float, txt: str) -> tuple[float, float]:
        """(quando a última palavra da resposta começa, até quando ela fica na tela): até a palavra seguinte, no máximo o respiro mais 1 s
        (o bloco que vem espera a batida), nunca por cima do fecho."""
        pal = [w for w in self._palavras_filme(L) if w[0] >= palavra - 0.02]
        ws = pal[:max(1, len([x for x in txt.split() if x]))]
        if not ws:
            return palavra, palavra + self.EFEITO_MIN
        n = i = len(ws)
        diz = lambda xs: [x for w in xs for x in tokens(str(w[2]))]      # noqa: E731
        while diz(pal[i:i + n]) == diz(ws) and pal[i][0] - pal[i - n][0] < self.PIADA_REPETE_S:
            i += n
        prox = pal[i][0] - 0.05 if len(pal) > i else L.get("fecho_t") or L["duracao"]
        fim = min(pal[i - 1][1] + self.PIADA_RESPIRO + 1.0, max(prox, pal[i - 1][1]))
        # 23/12: a fala que emenda logo depois da resposta não apaga a piada: a letra segura o tempo de ler, dentro do bloco, e a legenda espera
        bloco = next((float(b["t1"]) for b in L.get("blocos") or [] if b["t0"] <= palavra < b["t1"]), fim)
        fica = max(fim, min(palavra + self.PIADA_LE_S, bloco))
        return ws[-1][0], bloco if 0 < bloco - fica < 0.8 else fica      # meio segundo da pessoa parada depois da graça é sobra: a letra sai no corte

    def _fala_no_bloco(self, L, b: dict, fid) -> tuple[list, tuple | None]:
        """A fala `fid` DESTE bloco, quando ela se juntou à peça da anterior (`_layout`: a peça guarda em `chaves` todas as falas dela).
        A mesma fala no gancho e no corpo: sem isto o efeito do corpo nascia em cima do gancho. -> (peças, (t0, t1)) ou ([], None)."""
        for kf, fd in enumerate(b.get("falas") or []):
            jan = (L.get("janelas_chave") or {}).get((b.get("id"), kf))
            if fd.get("id") not in {fid, self._usadas_por.get(fid)} - {None} or not jan or jan[1] - jan[0] <= 0.05:
                continue
            vozes = [v for v in L["voz"] if (b.get("id"), kf) in (v.get("chaves") or [])]
            if vozes:
                return vozes, jan
        return [], None

    def _fala_do_efeito(self, L, b: dict, fid, ef: dict, quem: str) -> tuple[list, tuple | None]:
        """22/12 (p_484280532a v5: «PEGA MARIDO» saindo da boca, o auge do filme, ficou de fora com «a fala onde ele acontece não está
        no filme», e a fala estava lá): onde está a fala `fid` quando nenhuma peça tem o nome dela.
        1. a fala que continua a anterior sem pausa se JUNTA à peça dela (`_layout`): vale a janela da fala dentro da peça;
        2. a repetição trocada pelo ditado (`_usadas_por`);
        3. o diretor errou o endereço, mas a palavra pedida (ou o texto que sai da boca) é dita no bloco do efeito: vale a palavra.
        -> (peças, (t0, t1) da fala) ou ([], None)."""
        for ident in (fid, self._usadas_por.get(fid)):
            jan = (L.get("janelas") or {}).get(ident) if ident else None
            if jan and jan[1] - jan[0] > 0.05:
                vozes = [v for v in L["voz"] if min(v["t1"], jan[1]) - max(v["t0"], jan[0]) > 0.02]
                if vozes:
                    return vozes, (jan[0], jan[1])
        do_bloco = [v for v in L["voz"] if v.get("bloco") == b.get("id")]
        alvo = ef.get("na_palavra") or (ef.get("texto") if ef.get("tipo") == "texto_objeto" else None)    # o que sai da boca é o que é dito
        if do_bloco and alvo:
            lim = (min(v["t0"] for v in do_bloco), max(v["t1"] for v in do_bloco))
            corr = lambda x: ortografia_da_casa(aplicar_vocabulario(x, self.voc))      # noqa: E731 - a mesma correção da legenda
            a = CAM.achar(alvo, [w for w in self._palavras_filme(L) if lim[0] - 1e-6 <= w[0] < lim[1]], perto=lim[0],
                          vocabulario=self.voc, corrigir=corr)
            if a["achou"]:
                self.avisos.append(f"{quem}: a fala {fid} não está no filme; «{alvo}» é dita no bloco ({_br(a['t'])} s) e o efeito foi para lá")
                v = next((x for x in do_bloco if x["t0"] - 1e-6 <= a["t"] < x["t1"]), None)
                if v is not None:
                    return [v], (v["t0"] if ef.get("na_palavra") else max(v["t0"], a["t"] - 0.1), v["t1"])
        return [], None

    def _texto_da_fala(self, L, t: float, n: int = 4) -> str:
        """As primeiras palavras ditas a partir de t (texto_objeto sem texto: o que é dito vira o título)."""
        pal = [w for w in self._palavras_filme(L) if w[0] >= t - 0.15][:n]
        return " ".join(re.sub(r"[^\wÀ-ú-]", "", str(w[2])) for w in pal).strip().upper()

    def _efeitos(self, L, planos: list, motion: list) -> list:
        """`blocos[].efeitos` da direção -> `efeitos[]` do EDL (janela_tela, texto_objeto) ou camada do kit atrás da pessoa
        (texto_atras, em `motion`). O efeito fica no plano da fala `sobre` (padrão: a 1a fala do bloco), começa na palavra
        pedida (ou no começo da fala) e dura o pedido, cortado no fim do plano; sem espaço, `_host_efeito` desloca, encurta
        ou usa o plano com rosto mais perto (18/12). Item do conceito com efeito que a direção esqueceu de pôr no bloco é
        completado a partir do item (`_efeitos_dos_itens`). Tudo fica em `origem.efeitos_assinatura` para a conferência
        "pedido atendido" saber o que foi prometido e o que entrou."""
        out: list = []
        rastro: list = []
        self._efeitos_rastro = rastro
        fila = [(b, k, ef) for b in self.d.get("blocos") or [] for k, ef in enumerate(b.get("efeitos") or [])]
        n_bloco = {b.get("id"): len(b.get("efeitos") or []) for b in self.d.get("blocos") or []}
        for b, spec in self._efeitos_dos_itens():
            k = n_bloco.get(b.get("id"), 0)
            n_bloco[b.get("id")] = k + 1
            fila.append((b, k, spec))
        for b, k, ef in fila:
            tipo = ef.get("tipo")
            quem = f"efeito {tipo} do bloco {b.get('id')}"
            reg = {"bloco": b.get("id"), "tipo": tipo, "entrou": False,
                   "spec": {kk: v for kk, v in ef.items() if not kk.startswith("_")}}   # spec: o conserto refaz o efeito (A2)
            if ef.get("_do_item"):
                reg["completado_do_item"] = ef["_do_item"]
                self.avisos.append(f"{quem}: a direção pediu no item «{ef['_do_item']}» e não pôs no bloco; completado pelo item")
            rastro.append(reg)

            def sai(motivo: str) -> None:
                reg["motivo"] = motivo
                self.avisos.append(f"{quem} ficou de fora: {motivo}")
            falas = [fd["id"] for fd in b.get("falas") or []]
            fid = ef.get("sobre") or (falas[0] if falas else None)
            # 21/12: a mesma fala pode estar em dois blocos (gancho e corpo). Vale a do bloco do efeito; antes os dois efeitos nasciam
            # na primeira, um por cima do outro («PEGA MARIDO» duas vezes no mesmo lugar, Super Kal do açougue)
            vozes, jan = [v for v in L["voz"] if v["fala"] == fid and v.get("bloco") == b.get("id")], None
            if not vozes:                                    # 22/12: junta à anterior: a peça tem outro nome, a fala é a deste bloco
                vozes, jan = self._fala_no_bloco(L, b, fid)
            if not vozes:
                vozes = [v for v in L["voz"] if v["fala"] == fid]
            if not vozes:
                vozes, jan = self._fala_do_efeito(L, b, fid, ef, quem)
            if not vozes and ef.get("_do_item"):
                vozes = [v for v in L["voz"] if v.get("bloco") == b.get("id")]
            if not vozes:
                sai("a fala onde ele acontece não está no filme")
                continue
            v0 = min(vozes, key=lambda v: v["t0"])
            t = jan[0] if jan else v0["t0"]
            if ef.get("_t") is not None:
                t = min(max(float(ef["_t"]), 0.0), L["duracao"] - 0.5)
            anc = None
            if ef.get("na_palavra"):
                t, anc = self._ancorar(ef["na_palavra"], quem, L, t if jan else v0["t0"], jan or (v0["t0"], max(v["t1"] for v in vozes)))
            dur_ped = float(ef.get("dur") or self.EFEITO_DUR.get(tipo, 2.5))
            if tipo == "janela_tela":
                dur_ped = max(dur_ped, self.JANELA_MIN)
            palavra = None
            if tipo == "texto_objeto" and (ef.get("sentido") or "sai") == "sai":     # 22/12: o que sai da boca espera ser dito
                f0, f1 = jan or (v0["t0"], max(v["t1"] for v in vozes))
                palavra = self._palavra_do_texto(L, str(ef.get("texto") or "").strip(), ef.get("na_palavra"), anc, f0, f1)
            pi = getattr(self, "_piada", None)
            pi = pi if pi and palavra is not None and (pi["bloco"], pi["k"]) == (b.get("id"), k) else None
            if pi:                                           # 23/12: a resposta fica o tempo de ler e rir, por cima do corte do mesmo take
                alvo = tokens(pi["texto"])                   # dita duas vezes na fala, a resposta é a ÚLTIMA (`_marcar_piada`)
                sol = [(w[0], x) for w in self._palavras_filme(L) if f0 - 0.05 <= w[0] < f1 + 0.05 for x in tokens(str(w[2]))]
                n, onde = len(alvo), [j for j in range(len(sol) - len(alvo), -1, -1) if [x for _, x in sol[j:j + len(alvo)]] == alvo]
                if onde:
                    j = onde[0]
                    while j - n in onde and sol[j][0] - sol[j - n][0] < self.PIADA_REPETE_S:      # repetida em seguida («… . …!»): a letra entra na primeira
                        j -= n
                    palavra = sol[j][0]
                t = max(t, round(palavra - CAM.ANTECIPA, 3))
                dita, fim = self._fim_da_resposta(L, palavra, pi["texto"])
                dur_ped = max(self.EFEITO_MIN, fim - t)
                p0 = next((p for p in sorted(planos, key=lambda p: p["t0"]) if p["t0"] - 1e-3 <= t < p["t1"] and self._tem_rosto(p, v0["fonte"])), None)
                if p0 is not None and p0["t1"] < t + dur_ped - 0.05:
                    ate_p = self._alcance(planos, p0, min(t + dur_ped, L["duracao"]))
                    if ate_p > p0["t1"] + 0.05:
                        self._mover_corte(planos, p0, ate_p)
            if pi and p0 is not None and p0["t1"] - t >= 0.25:      # a letra gigante fica por cima do corte até a palavra seguinte
                host, de, ate, ajuste = p0, t, round(fim if fim - p0["t1"] > 0.2 else min(fim, p0["t1"]), 3), None
            elif palavra is not None:
                t = max(t, round(palavra - CAM.ANTECIPA, 3))
                host, de, ate, ajuste = self._host_na_palavra(t, next((v["fonte"] for v in vozes if v["t0"] - 0.05 <= palavra < v["t1"]), v0["fonte"]),
                                                              planos, dur_ped, b.get("id"), L["duracao"])
            else:
                host, de, ate, ajuste = self._host_efeito(tipo, t, v0["fonte"], planos, dur_ped, b.get("id"), L["duracao"])
            if host is None:
                sai(de)
                continue
            if ajuste:
                reg["ajuste"] = ajuste
                self.avisos.append(f"{quem}: {ajuste} ({_br(de)} a {_br(ate)} s, plano {host['id']})")
            eid = f"ef_{b.get('id')}_{k}"
            if tipo == "texto_atras":
                txt = str(ef.get("texto") or "").strip() or self._texto_da_fala(L, de)
                if not txt:
                    sai("sem texto")
                    continue
                pal = txt.upper().split()
                meio = (len(pal) + 1) // 2
                linhas = [" ".join(pal[:meio]), " ".join(pal[meio:])] if len(pal) > 3 else [" ".join(pal)]
                camada = {"id": eid, "modelo": self.m["gancho"]["modelo"], "de": de, "ate": ate, "atras": True,
                          "props": {"sobrelinha": None, "linhas": [x for x in linhas if x], "y": self._y(self.m["gancho"].get("y_atras", Y_ATRAS))}}
                if anc:
                    camada["ancora"] = anc
                motion.append(camada)
                reg.update(entrou=True, de=de, ate=ate, plano=host["id"], texto=txt, id=eid)
                continue
            e = {"id": eid, "tipo": tipo, "bloco": b.get("id"), "de": de, "ate": ate, "plano": host["id"], "rastrear": True}
            if tipo == "janela_tela":
                mid = ef.get("momento")
                if not mid or mid not in self.mom:
                    sai(f"o momento «{mid}» não está no catálogo" if mid else "sem o momento que passa na tela")
                    continue
                hc = self.clipe.get(str(host["fonte"]).partition("_")[0]) or {}
                if self._vende() and not ef.get("_do_item") and any(x.get("tipo") == "produto" and x["t0"] <= float(host["s0"]) + 0.1 < x["t1"] for x in hc.get("momentos") or []):
                    sai("o produto de perto fica com a tela inteira")      # 23/12: a janelinha de quem fala tapava a peça que o anúncio vende
                    reg["de_proposito"] = True                             # escolha do editor, não falha: a conferência conta e não segura o filme
                    continue
                m, dur = self.mom[mid][1], ate - de
                e["conteudo"] = self._conteudo_da_janela(mid, dur)
                if m["t1"] - e["conteudo"]["s0"] < dur - 0.05:
                    self.avisos.append(f"{quem}: o momento {mid} ({_br(m['t1'] - m['t0'], 1)} s) é mais curto que a tela "
                                       f"({_br(dur, 1)} s); segue o clipe depois do fim do momento")
                self._mom_usados.add(mid)
                e["quad"] = ef.get("regiao") or None
                reg["spec"]["momento"] = mid
            elif tipo == "texto_objeto":
                txt = str(ef.get("texto") or "").strip() or self._texto_da_fala(L, de)
                if not txt:
                    sai("sem texto")
                    continue
                sentido = ef.get("sentido") or "sai"
                ancora = ef.get("ancora") or ("orelha" if sentido == "entra" else "boca")
                e.update(texto=txt, sentido=sentido, ancora=ancora, ponto=ef.get("ponto") or None)
                if e["ancora"] == "ponto" and not e["ponto"]:
                    e["ponto"] = [0.5, 0.5]
                dest = self._y(0.22 if e["sentido"] == "sai" else 0.16)
                e["destino"] = [0.5, round(dest, 3)]
                reg["spec"].setdefault("texto", txt)
                if pi:
                    self._piada_ficha = {**self._armar_piada(L, e, host, motion), "_soco": round(min(dita, ate - 0.1), 3)}
            else:
                sai(f"tipo «{tipo}» não existe")
                continue
            out.append(e)
            reg.update(entrou=True, de=de, ate=ate, plano=host["id"], id=eid)
        return out

    BATIDA_S = (0.7, 1.7)                                    # onde a troca do título pode cair: antes ninguém leu, depois já cansou

    def _titulo_em_batidas(self, planos: list, motion: list, sfx: list) -> None:
        """23/12: o título que a direção escreveu em duas ou mais frases entra uma por vez, cada uma sozinha e grande, e a troca cai no corte da
        abertura com o som batendo junto (o filme aprovado abre assim: uma pergunta por plano). As quatro linhas de uma vez eram o texto
        mais comprido do filme no segundo em que a plateia decide sair. Sem corte no lugar certo, o título fica inteiro."""
        frases = [str(x) for x in (self.d.get("gancho") or {}).get("texto_tela") or [] if str(x).strip()]
        g = next((m for m in motion if m.get("id") == "gancho"), None)
        if not self.cena_hoje or g is None or g.get("atras") or g["props"].get("troca") or len(frases) != 2:
            return
        corte = next((float(p["t0"]) for p in planos if self.BATIDA_S[0] <= float(p["t0"]) <= self.BATIDA_S[1]), None)
        if corte is None or g["ate"] - corte < self.BATIDA_S[0]:
            return
        grupos = [com_destaque(linhas_do_titulo([f], teto=2)) for f in frases]
        g["props"].update(linhas=[x for gr in grupos for x in gr], maximo={1: 230, 2: 190}[max(len(gr) for gr in grupos)],
                          batidas=[{"n": len(grupos[0]), "ate": round(corte - float(g["de"]), 3)}, {"n": len(grupos[1])}])
        sfx.append({"t": round(corte, 3), "som": self.m["sfx"]["gancho"], "g": -7, "pan": 0})

    # --- motion, fx, sfx
    def _motion(self, L):
        m, d = self.m, self.d
        motion, fx, sfx = [], [], []
        self._whips = []
        g = d.get("gancho") or {}
        if g.get("texto_tela"):
            # 15/12 (item 11): a altura do título é pensada no 9:16; fora dele vai para a MESMA posição dentro da zona do formato
            props = {"sobrelinha": m["gancho"].get("sobrelinha"), "linhas": g["texto_tela"], "y": self._y(m["gancho"].get("y", 0.42))}
            if self.contrato5:                          # 16/12 (onda 5): o gancho com a cara da linguagem (entrada e cantos)
                if m["gancho"].get("_modo"):
                    props["modo"] = m["gancho"]["_modo"]
                if m["gancho"].get("_cantos") is not None:
                    props["cantos"] = bool(m["gancho"]["_cantos"])
            if self.cena_hoje:                         # 23/12: pronto no quadro 0 (é a capa e o primeiro olhar) e em linhas curtas, letra grande
                ls = linhas_do_titulo(g["texto_tela"])
                # corpo por número de linhas: o bloco cabe entre o queixo e o pé da zona sem o passo do rosto ter de encolher tudo
                props.update(modo="quadro0", linhas=com_destaque(ls), maximo={1: 240, 2: 190, 3: 140}.get(len(ls), 105))
            if g.get("troca") and g["troca"].get("risca") and (not self.cena_hoje or g["troca"]["risca"] in " ".join(props["linhas"]).replace("*", "").split()):
                props["troca"] = {"de": g["troca"]["risca"], "para": g["troca"].get("para", ""), "em": 0.62, "dur": 0.36}
                sfx.append({"t": 0.62, "som": m["sfx"]["troca"], "g": -8, "pan": 0})
            camada = {"id": "gancho", "modelo": m["gancho"]["modelo"], "de": 0.0, "ate": round(min(m["gancho"]["dur"], L["duracao"]), 3), "props": props}
            if g.get("atras_da_pessoa"):            # quem fala passa NA FRENTE do título (a composição escolhe a altura legível)
                camada["atras"] = True
                props["y"] = self._y(m["gancho"].get("y_atras", Y_ATRAS))
            motion.append(camada)
            sfx.append({"t": 0.0, "som": m["sfx"]["gancho"], "g": -6, "pan": 0})
        primeira = {}
        for v in L["voz"]:
            primeira.setdefault(v["fala"], v["t0"])
        for fid, jan in L["janelas"].items():             # fala que entrou por junção dentro da peça da anterior
            primeira.setdefault(fid, jan[0])
        for rep, orig in self._usadas_por.items():         # chip "sobre" a repetição acha o tempo do ditado trocado
            if orig in primeira:
                primeira.setdefault(rep, primeira[orig])
        vistos = set()
        confirmada = self._equipe_confirmada()
        for b, bl in zip(d["blocos"], L["blocos"]):
            for k, ch in enumerate(b.get("chips") or []):
                if ch["nome"].upper() in vistos:
                    continue
                vistos.add(ch["nome"].upper())
                cliente = self.perfil.get("dona") == MARCA.CLIENTE
                if cliente and ch["nome"].upper() in EQUIPE:
                    # 15/12 (decisão do dono): em peça de cliente a casa não aparece, e isso inclui o chip da equipe
                    # («Marcos · creat.MTT» no Reel do Super Kal v7). O crédito da casa vai no texto do post.
                    self.avisos.append(f"chip «{ch['nome']}» saiu: peça de cliente não leva chip da equipe da casa (decisão do dono, 15/12)")
                    continue
                if ch["nome"].upper() in EQUIPE and ch["nome"].upper() not in confirmada:
                    # 09/12 (teste no ar): o diretor pôs "Ruan · creat.MTT" no representante do cliente. Nome de pessoa na tela
                    # é fato: só entra com a pessoa confirmada (voz identificada, citada na fala ou no pedido do dono).
                    self.avisos.append(f"chip «{ch['nome']}» saiu: ninguém no material foi confirmado como {ch['nome'].upper()} "
                                       "(nome da equipe só com a pessoa identificada na voz, citada na fala ou no pedido)")
                    continue
                de = primeira.get(ch.get("sobre"), bl["t0"]) + 0.3
                if g.get("texto_tela") and de < m["gancho"]["dur"] + 0.1:       # chip não briga com o gancho
                    de = m["gancho"]["dur"] + 0.1
                if ch["nome"].upper() not in EQUIPE and not ch["nome"].isupper():
                    self.avisos.append(f"chip «{ch['nome']}»: nome de terceiro nunca em chip (use a função)")
                cargo = ch.get("funcao") or m["chip"]["cargo"]
                if cliente and MARCA.RE_CASA.search(str(cargo or "")):       # cargo «creat.MTT» do diretor: vira o do perfil
                    cargo = m["chip"].get("cargo")
                props_chip = {"nome": ch["nome"].capitalize() if ch["nome"].upper() in EQUIPE else ch["nome"]}
                if cargo:
                    props_chip["cargo"] = cargo
                if cliente:
                    props_chip["aba"] = False                 # sem `aba: false` o kit põe o monograma "c." da casa no chip
                motion.append({"id": f"chip_{b['id']}_{k}", "modelo": m["chip"]["modelo"], "de": round(de, 3), "ate": round(de + m["chip"]["dur"], 3),
                               "props": props_chip})
                sfx.append({"t": round(de, 3), "som": m["sfx"]["chip"], "g": -10, "pan": 0})
            for k, item in enumerate(b.get("texto_tela") or []):
                tx, na = item_texto_tela(item)
                tx = self._nome_da_casa(tx, L, f"texto de tela ({b['id']})")
                if nome_de_ajuste(tx, [v.get("texto") for v in L["voz"]]):
                    self.avisos.append(f"texto de tela «{tx}» ({b['id']}): é nome de cor ou de ajuste, e ninguém fala isso; não vai para a tela")
                    continue
                anc = None
                if na:
                    # 16/12 (onda 4): na palavra que o texto nomeia (início - 0,1 s), procurada dentro do bloco
                    de, anc = self._ancorar(na, f"texto de tela «{tx}» ({b['id']})", L, float(bl["t0"]), (float(bl["t0"]), float(bl["t1"])))
                    ate = min(de + m["texto_tela"]["dur"], float(L["fecho_t"]))
                else:                                       # contrato antigo: a posição padrão de sempre (a grade recusa a negativa)
                    de = bl["t0"] + 0.2 + k * m["texto_tela"]["dur"]
                    ate = min(de + m["texto_tela"]["dur"], bl["t1"] + 0.5)
                modelo_tt, props_tt = m["texto_tela"]["modelo"], {"titulo": tx, "x": m["texto_tela"].get("x", 60), "y": m["texto_tela"].get("y", 330)}
                if self.contrato5:
                    # 16/12 (onda 5): o grafismo do texto de tela sai da linguagem (`bloco.grafismo` validado), nunca o mesmo duas
                    # vezes seguidas; as props são as do modelo escolhido do kit
                    if PF.e_preco(tx):
                        # 22/12 (batida: três estilos de preço no mesmo filme): o rodízio «nunca o mesmo grafismo duas vezes seguidas»
                        # punha um preço no rótulo do topo e o seguinte na palavra grande. Preço tem UM modelo por filme e não entra
                        # no rodízio (o texto seguinte, que não é preço, segue a vez dele)
                        modelo_tt = PF.preco_modelo(self.ling)
                    else:
                        modelo_tt, av = LING.escolher_grafismo(b.get("grafismo"), self.ling, self.__dict__.get("_tt_ant"), f"texto de tela «{tx}» ({b['id']})")
                        if av and av not in self.avisos:
                            self.avisos.append(av)
                        self._tt_ant = modelo_tt
                        if modelo_tt == "rotulo" and self._vende():
                            # 23/12: no anúncio de cliente o que a fala diz ali vira a palavra grande (o aprovado não tem etiqueta nenhuma). O que ninguém
                            # fala (data, endereço, condição) fica na etiqueta do alto, com a letra do filme: a palavra grande tomaria o lugar da
                            # legenda do que está sendo dito. Texto nenhum sai por não ter sido falado
                            dita = {x for w in self._palavras_filme(L) if de - 0.3 <= w[0] < de + 2.0 for x in tokens(str(w[2]))}
                            forte = [x for x in tokens(tx) if len(x) > 2 and not palavra_fraca(x)]
                            if forte and all(x in dita for x in forte):
                                modelo_tt = "palavra_tela"
                        if self.cena_hoje and modelo_tt in ("palavra_tela", "palavra_cores"):
                            # 23/12 (noite; «DIRETO PRO FORNO» por cima de «bota pra assar»): o texto grande que a fala não diz ali calava a legenda
                            # da fala verdadeira. No filme que vende a frase de efeito vira o trecho dito em que a direção a prendeu; o que informa
                            # (oferta, data, condição) e o texto dos outros filmes descem inteiros para a etiqueta; o que o dono escreveu fica como está
                            from motor.etapas import texto_dito as TD
                            from motor.etapas import texto_tela as TT
                            dito = TT.fala_do_texto(tx, na, self._palavras_filme(L), de, palavra_fraca, ate=min(ate, de + TIPO_DUR["palavra_tela"]),
                                                    troca=self._vende(), pedido=TD.texto_do_dono((self._dono_disse or [{}])[0]),
                                                    nomes=((getattr(self, "perfil", None) or {}).get("nome"),))
                            if dito is not None:
                                self.avisos.append(f"texto de tela «{tx}» ({b['id']}): a fala não diz isso ali; " + (f"foi escrito o que ela diz, «{dito}»" if dito else "ficou na etiqueta do alto, e a legenda segue"))
                                tx, modelo_tt = dito or tx, modelo_tt if dito else "rotulo"
                                if not dito:                  # o encaixe procura mais lugares para ela antes de desistir (rostos.tirar_rotulo_do_rosto)
                                    self.__dict__.setdefault("_desceram", set()).add(f"texto_{b['id']}_{k}")
                                props_tt["titulo"], self._tt_ant = tx, modelo_tt
                    props_tt = self._props_texto_tela(modelo_tt, tx, props_tt)
                    if modelo_tt in ("palavra_tela", "palavra_cores"):
                        ate = min(ate, de + TIPO_DUR["palavra_tela" if modelo_tt == "palavra_tela" else "cores"])
                motion.append({"id": f"texto_{b['id']}_{k}", "modelo": modelo_tt, "de": round(de, 3), "ate": round(ate, 3),
                               "props": props_tt, **({"ancora": anc} if anc else {})})
                sfx.append({"t": round(de, 3), "som": m["sfx"]["texto_tela"], "g": -12, "pan": 0})
            tr = m["transicoes"].get(b["saida"])
            corte = bl["t1"]
            if tr:
                fx.append({"tipo": tr["fx"], "t": round(corte, 3), "dur": tr["dur"], "forca": 0.6 + 0.1 * b["intensidade"],
                           **({"nome": tr["nome"]} if tr.get("nome") else {}), **({"params": tr["params"]} if tr.get("params") else {})})
                if tr["fx"] in ("whip", "mascara", "aba71"):
                    motion.append({"id": f"trans_{b['id']}", "modelo": "transicao", "de": round(corte - tr["dur"] / 2, 3), "ate": round(corte + tr["dur"] / 2, 3),
                                   "props": {"tipo": tr["fx"], "corte": round(corte, 3)}})
                if tr.get("sfx"):
                    sfx.append({"t": round(corte - (0.12 if tr["fx"] == "whip" else 0), 3), "som": tr["sfx"], "g": -5, "pan": 0,
                                "_transicao": {"fx": tr.get("nome") or tr["fx"], "corte": round(corte, 3)}})   # SFXV.variar escolhe o som
                    if tr["fx"] == "whip":
                        self._whips.append((fx[-1], sfx[-1]))   # o som deste whip (casar_transicoes ajusta o pan)
            if b["intensidade"] >= 5 and m["intensidade"]["5"].get("fx", "bloom"):      # modo sóbrio desliga o efeito de pico (fx None)
                fx.append({"tipo": m["intensidade"]["5"].get("fx", "bloom"), "t": round(bl["t0"], 3), "dur": 0.5, "forca": 0.7,
                           **({"params": {"claro": 0.3}} if self.cena_hoje and m["intensidade"]["5"].get("fx", "bloom") == "bloom" else {})})      # a força onde o quadro já é claro
            if (d.get("trilha") or {}).get("drop_em") == b["id"]:
                fx.append({"tipo": "impacto", "t": round(bl["t0"], 3), "dur": 0.2, "forca": 1.0})
                sfx.append({"t": round(bl["t0"], 3), "som": m["sfx"]["drop"], "g": -3, "pan": 0})
        fe = d["fecho"]
        fe = {**fe, "cta": self._nome_da_casa(fe["cta"], L, "fecho")}
        arroba = fe.get("arroba")
        if self.perfil.get("dona") == MARCA.CLIENTE:
            # 15/12: em peça de cliente o @ só fica se é do cliente (o da ficha da marca, ou um que o diretor escreveu e não é
            # da casa); «@creat.mtt» nunca. Sem @ conhecido, o fecho sai sem @ (não se inventa perfil de rede de ninguém).
            arroba = MARCA.arroba_do_cliente(arroba) or self.perfil.get("arroba")
        elif not arroba and self.cena_hoje and not self._dono_sem_arroba():
            arroba = self.perfil.get("arroba")               # 31/12: a direção esqueceu o @ da casa e a conferência barrava depois de montar tudo
        palavras = fe["cta"].split()
        meio = max(1, len(palavras) // 2)
        linhas = [" ".join(palavras[:meio]), "*" + " ".join(palavras[meio:]) + "*"] if len(palavras) > 1 else [fe["cta"]]
        apoio = " · ".join(x for x in (fe.get("apoio"), arroba) if x)
        props = {"cta": linhas, "apoio": apoio or None, "arroba": arroba, "logo": m["fecho"]["logo"]}
        if fe.get("logo_cliente"):
            props["logo_cliente"] = self.chave_logo_cliente(fe["logo_cliente"])     # 09/12: o SVG da marca
        camada_fecho = {"id": "fecho", "modelo": m["fecho"]["modelo"], "de": round(L["fecho_t"], 3), "ate": L["duracao"], "props": props}
        tipo_fecho = getattr(self, "_fecho_tipo", "logo") if self.contrato5 else "logo"
        if tipo_fecho == "logo" and self.contrato5 and props.get("logo_cliente"):
            # 16/12 (fechamento da onda 5, achado do revisor): peça da casa com parceiro (fecho.logo_cliente, que a onda 4
            # preenche sozinha). O fecho_logo não desenha logo_cliente: a logo do parceiro sumia do quadro enquanto qa.logos
            # pedia a conferência dela. O `fecho` desenha as duas (o parceiro protagonista, a creat assinando embaixo).
            camada_fecho["modelo"] = "fecho"
        if tipo_fecho == "texto":
            # 16/12 (onda 5): fecho só de texto (decisão da direção ou da linguagem): cartão tipográfico sem logo nenhuma, as
            # linhas entrando em sequência ao longo da janela (movimento até o fim); `cta` fica nas props para a conferência
            # de convite (retencao.convite_no_fim) achar a chamada
            dur_f = max(0.6, float(L["duracao"]) - float(L["fecho_t"]))
            if self.perfil.get("dona") == MARCA.CLIENTE:
                # 16/12 (fechamento, achado do revisor): peça de cliente passa pela MESMA guarda do fecho de cliente (marca.
                # fecho_de_cliente sem vetor = cartão só de texto): «SEGUE A creat.MTT» vira o nome do cliente (antes ficava
                # «SEGUE», convite pela metade) e o @ do cliente entra como linha (o cartao_tipo não desenha props.arroba)
                MARCA.fecho_de_cliente(camada_fecho, self.perfil, None)
                partes = list(camada_fecho["props"]["partes"])
                cta_txt = [x for x in partes if not str(x).startswith("@")] or partes
                cor = camada_fecho["props"].get("cor") or "preto"
            else:
                partes = [x for x in linhas if x]
                if apoio and len(apoio) <= 26:
                    partes.append(apoio)
                elif arroba:
                    partes.append(arroba)                   # apoio longo demais sai; o @ fica (o cartão não desenha props.arroba)
                cta_txt = linhas
                cor = "vermelho" if self._cor_grafismo() == "vermelho" else "preto"
            partes = partes[:4]
            passo = min(0.35, (dur_f - 0.5) / max(1, len(partes)))
            camada_fecho.update(modelo="cartao_tipo", props={
                "partes": partes, "cta": cta_txt,
                # um tempo por parte (antes a lista de tempos podia ser mais longa que a de partes)
                "tempos": [round(float(L["fecho_t"]) + 0.05 + i * passo, 3) for i in range(len(partes))],
                "cor": cor, "saida": "corte"})
        elif self.perfil.get("dona") == MARCA.CLIENTE:
            # 15/12: a logo VETORIAL do cliente é a protagonista (props.logo, revelação e respiro do kit, sem caixa, sem a
            # assinatura da creat embaixo); sem vetor, cartão só de texto: o `fecho` sem logo desenharia a da creat
            MARCA.fecho_de_cliente(camada_fecho, self.perfil, self.perfil.get("logo"))
            if self._vende() and camada_fecho["modelo"] == "fecho":
                # 23/12: a logo com mais da metade da tela, como no aprovado, e o convite embaixo dela; sem o aviãozinho vermelho, que é do direct da casa
                camada_fecho["props"].update(vende=True, larguraLogo=620, alturaLogo=800, yLogo=0.36, y=0.65, icone=False)
        if tipo_fecho != "nenhum":
            motion.append(camada_fecho)
            sfx.append({"t": round(L["fecho_t"] + min(0.6, 0.3 * (float(L["duracao"]) - float(L["fecho_t"]))), 3), "som": m["sfx"]["cta"],
                        "g": -12, "pan": 0})
        self._formato_cinetico(L, motion, fx, sfx)
        self._formato_tipografico(L, motion, fx, sfx)
        self._minimapa(L, motion, sfx)
        self._chip_serie(L, motion, sfx)
        sfx = [x for x in sfx if x.get("som")]           # som desligado pelo modo de edição
        motion.sort(key=lambda x: x["de"])
        fx.sort(key=lambda x: x["t"])
        sfx.sort(key=lambda x: x["t"])
        return motion, fx, sfx

    def _formato_cinetico(self, L, motion: list, fx: list, sfx: list) -> None:
        """Recursos por bloco do formato tipografia cinética (todos opcionais; sem eles nada muda no EDL):
        - tese: cartão tipográfico (cartao_tipo) nos últimos 2,2 s do bloco, sem passar do fim do bloco (a fala seguinte
          começa depois dele). Se cobriria o fim da última fala sem 0,4 s de respiro depois dela, encolhe para 1,4 s.
          As partes entram em tempos fixos (o impacto cai na última, que é a maior).
        - pb: P&B (fx pb) de 1,6 s terminando no fim da última fala do bloco.
        - moldura: moldura_cartao por 2,4 s a partir do primeiro plano de fala do bloco."""
        m, d = self.m, self.d
        g_fim = float(m["gancho"]["dur"]) if (d.get("gancho") or {}).get("texto_tela") else 0.0
        som_impacto = (m.get("sfx") or {}).get("impacto", (m.get("sfx") or {}).get("drop", "impacto"))
        for b, bl in zip(d["blocos"], L["blocos"]):
            if not (b.get("tese") or b.get("pb") or b.get("moldura")):
                continue
            falas = [v for v in L["voz"] if v.get("bloco") == b["id"]]
            fim_fala = max((v["t1"] for v in falas), default=None)
            if b.get("tese"):
                ate = float(bl["t1"])
                dur = TESE_DUR
                if fim_fala is not None and fim_fala > ate - TESE_DUR and ate - fim_fala < TESE_RESPIRO:
                    dur = TESE_CURTA
                de = max(float(bl["t0"]), g_fim, ate - dur)
                if ate - de < 0.9:
                    self.avisos.append(f"tese do bloco {b['id']} ficou de fora: o bloco não tem {_br(TESE_CURTA, 1)} s livres no fim")
                else:
                    partes = [str(x) for x in b["tese"]][:4]
                    # a 1ª parte já está à vista no 1º quadro do cartão (o kit a puxa para de - 0,1): nunca cartão vazio
                    a, z = de, max(de, ate - 0.6)
                    n = len(partes)
                    passo = 0.0 if n == 1 else min(TESE_PASSO, (z - a) / (n - 1))
                    tempos = [round(a + k * passo, 3) for k in range(n)]
                    pesada = next((k for k, x in enumerate(partes) if re.match(r"^\*.+\*$", x)), n - 1)
                    motion.append({"id": f"tese_{b['id']}", "modelo": "cartao_tipo", "de": round(de, 3), "ate": round(ate, 3),
                                   "props": {"partes": partes, "tempos": tempos, "cor": self.perfil.get("cor") or "vermelho", "saida": "corte",
                                             # 15/12: a assinatura do rodapé é a marca da casa: só em peça da creat.MTT
                                             **({"assinatura": self.perfil["assinatura"]} if self.perfil.get("assinatura") else {})}})
                    sfx.append({"t": tempos[pesada], "som": som_impacto, "g": -6, "pan": 0})
                    self._sem_texto_sobre_cartao(motion, sfx, de, ate, b["id"])
            if b.get("pb"):
                if fim_fala is None:
                    self.avisos.append(f"pb do bloco {b['id']} ficou de fora: o bloco não tem fala")
                else:
                    fim_pb = fim_fala
                    cart = [m for m in motion if m["id"] == f"tese_{b['id']}"]
                    if cart:                      # 01/12: o cartão opaco cobria o P&B; o efeito termina antes de ele entrar
                        fim_pb = min(fim_fala, float(cart[0]["de"]) - 0.05)
                    t = max(float(bl["t0"]), fim_pb - PB_DUR)
                    if (fim_pb - t) * float(self.formato["fps"]) >= 6:
                        fx.append({"tipo": "pb", "t": round(t, 3), "dur": round(fim_pb - t, 3), "forca": 1.0})
            if b.get("moldura"):
                if not falas:
                    self.avisos.append(f"moldura do bloco {b['id']} ficou de fora: o bloco não tem fala")
                else:
                    # a moldura não divide a tela com o título do gancho: começa depois dele
                    de = max(min(v["t0"] for v in falas), g_fim)
                    ate = min(de + MOLDURA_DUR, float(bl["t1"]))
                    if ate - de < 0.8:
                        self.avisos.append(f"moldura do bloco {b['id']} ficou de fora: menos de 0,8 s de fala depois do gancho")
                    else:
                        motion.append({"id": f"moldura_{b['id']}", "modelo": "moldura_cartao", "de": round(de, 3), "ate": round(ate, 3),
                                       "props": dict(MOLDURA_JANELA)})

    def _formato_tipografico(self, L, motion: list, fx: list, sfx: list) -> None:
        """Recursos por bloco do formato "problema que é dom" (todos opcionais; sem eles nada muda no EDL):
        - numero {linha, numero, cor?} -> cartao_numero (0,9 s); relogio {hora, apoio?} -> cartao_relogio (1,2 s);
          contorno "TDAH" -> palavra_contorno (1,1 s). Tela cheia, no começo do bloco (depois do título do gancho e da
          moldura do bloco), um depois do outro, sem passar do cartão da tese nem do fim do bloco.
        - palavra_tela "FALTA DE FOCO" -> palavra_tela (1,2 s); cores "criativa" -> palavra_cores (1,3 s). Por cima da cena,
          a partir da 1a fala do bloco (ou do fim dos cartões), em série; com chip no ar a palavra sobe (y 0,56).
        - pixelado: true -> fx pixelado de 0,5 s centrado no fim do bloco, tingido de vermelho; troca a transição de saída
          do bloco (o fx dela, a camada `transicao` e o som saem).
        Cada peça tem o seu som. Peça que não cabe (menos de 0,6 s) fica de fora com aviso."""
        m, d = self.m, self.d
        campos = TIPO_TELA_CHEIA + TIPO_SOBRE_CENA
        if not any(b.get(k) for b in d["blocos"] for k in campos + ("pixelado",)):
            return
        sons = m.get("sfx") or {}

        def som(nome: str, chave: str):
            return sons[chave] and nome if chave in sons else nome   # família desligada pelo modo (None): sem som

        g_fim = float(m["gancho"]["dur"]) if (d.get("gancho") or {}).get("texto_tela") else 0.0
        for b, bl in zip(d["blocos"], L["blocos"]):
            if not any(b.get(k) for k in campos + ("pixelado",)):
                continue
            t0, t1 = float(bl["t0"]), float(bl["t1"])
            falas = [v for v in L["voz"] if v.get("bloco") == b["id"]]
            tese = next((x for x in motion if x["id"] == f"tese_{b['id']}"), None)
            mold = next((x for x in motion if x["id"] == f"moldura_{b['id']}"), None)
            limite = min(t1, float(tese["de"]) if tese else t1, float(L["fecho_t"]))
            cursor = max(t0, g_fim, float(mold["ate"]) if mold else 0.0)

            def por(k: str, de: float) -> float:
                if k in TIPO_SOBRE_CENA and nome_de_ajuste(b[k], [v.get("texto") for v in L["voz"]]):
                    self.avisos.append(f"{k} do bloco {b['id']}: «{b[k]}» é nome de cor ou de ajuste, e ninguém fala isso no filme; "
                                       "não vai para a tela")
                    return de
                ate = min(de + TIPO_DUR[k], limite)
                if ate - de < TIPO_MIN:
                    self.avisos.append(f"{k} do bloco {b['id']} ficou de fora: o bloco não tem {_br(TIPO_MIN, 1)} s livres para ele")
                    return de
                props = {"numero": lambda v: {"linha": v.get("linha", "eu tenho"), "numero": str(v["numero"]), "cor": v.get("cor", "vermelho")},
                         "relogio": lambda v: {"hora": str(v["hora"]), "apoio": v.get("apoio") or ""},
                         "contorno": lambda v: {"texto": str(v)},
                         "palavra_tela": lambda v: {"texto": str(v)},
                         "cores": lambda v: {"texto": str(v)}}[k](b[k])
                chips = [(float(x["de"]), float(x["ate"])) for x in motion if x.get("modelo") in ("chip", "chip_serie")]
                if k in TIPO_SOBRE_CENA and any(a < ate and de < z for a, z in chips):
                    props["y"] = TIPO_Y_CHIP
                motion.append({"id": f"{k}_{b['id']}", "modelo": TIPO_MODELO[k], "de": round(de, 3), "ate": round(ate, 3), "props": props})
                if k == "numero":
                    sfx.append({"t": round(de, 3), "som": som("impacto", "drop"), "g": -6, "pan": 0})
                elif k == "relogio":
                    sfx.append({"t": round(de, 3), "som": som("embaralha", "texto_tela"), "g": -10, "pan": 0})
                    sfx.append({"t": round(de + 0.4, 3), "som": som("risco", "troca"), "g": -8, "pan": 0})   # os dígitos param
                elif k == "contorno":
                    sfx.append({"t": round(de, 3), "som": som("abre", "drop"), "g": -6, "pan": 0})
                elif k == "palavra_tela":
                    sfx.append({"t": round(de, 3), "som": som("risco", "texto_tela"), "g": -8, "pan": 0})
                else:
                    sfx.append({"t": round(de, 3), "som": som("chip", "chip"), "g": -10, "pan": 0})
                if k in TIPO_TELA_CHEIA:
                    # cartão opaco: chip ou texto que nasceria por cima dele (a ordem de empilhamento sai do `de`) espera o
                    # cartão sair e entra logo depois, com o seu som (o nome de quem fala não se perde, como na tese)
                    for x in [x for x in motion if x["id"].startswith(("chip_", "texto_")) and de - 1e-6 <= float(x["de"]) < ate]:
                        delta = ate + 0.05 - float(x["de"])
                        for y in [y for y in sfx if abs(float(y["t"]) - float(x["de"])) < 1e-3 and y.get("som") in (sons.get("chip"), sons.get("texto_tela"))]:
                            y["t"] = round(float(y["t"]) + delta, 3)
                            break
                        x["de"], x["ate"] = round(float(x["de"]) + delta, 3), round(float(x["ate"]) + delta, 3)
                        self.avisos.append(f"{x['id']} entrou {_br(delta)} s depois: nasceria por cima do cartão {TIPO_MODELO[k]} do bloco {b['id']}")
                return ate

            ancs = b.get("na_palavra") if isinstance(b.get("na_palavra"), dict) else {}

            def na(k: str, cur: float) -> float:
                """16/12 (onda 4): com âncora, a peça nasce na palavra - 0,1 s (nunca antes do que já está na tela: o título do
                gancho, a moldura e o cartão anterior). Sem âncora, o cursor de sempre."""
                if not ancs.get(k):
                    return cur
                t, anc = self._ancorar(str(ancs[k]), f"{k} do bloco {b['id']}", L, t0, (t0, t1))
                self._anc_peca = anc
                if t < t0 - 1e-6 or t > limite - TIPO_MIN + 1e-6:
                    # 16/12 (fechamento da onda 4, achado do revisor): palavra achada FORA do bloco (o `achar` procura no
                    # filme todo quando não acha no bloco) puxava a peça para depois do fim do bloco: `por` a derrubava e o
                    # cursor passava do limite, derrubando também a peça seguinte, que tinha a âncora certa. Aqui vale como
                    # não achada: aviso, e a peça fica no lugar livre do bloco (o cursor), dentro do bloco.
                    self._anc_peca = {**anc, "achou": False, "t_palavra": None}
                    self.avisos.append(f"{k} do bloco {b['id']}: «{ancs[k]}» só aparece fora do bloco; entrou no lugar livre do "
                                       f"bloco ({_br(cur)} s)")
                    return min(cur, max(t0, limite - TIPO_MIN))
                if t < cur - 1e-6:
                    self.avisos.append(f"{k} do bloco {b['id']} entrou {_br(cur - t)} s depois da palavra: a tela estava ocupada")
                return max(cur, t)

            def poe(k: str, cur: float) -> float:
                self._anc_peca = None
                antes = len(motion)
                fim = por(k, na(k, cur))
                if self._anc_peca and len(motion) > antes:
                    motion[antes]["ancora"] = self._anc_peca
                # 16/12: o cursor nunca passa do limite do bloco (uma peça que não coube não empurra as seguintes para fora)
                return min(fim, limite) if len(motion) > antes else cur

            for k in TIPO_TELA_CHEIA:
                if b.get(k):
                    cursor = poe(k, cursor)
            if falas:
                cursor = max(cursor, min(v["t0"] for v in falas))
            for k in TIPO_SOBRE_CENA:
                if b.get(k):
                    cursor = poe(k, cursor)

            if b.get("pixelado"):
                corte = t1
                if corte + PIXELADO_DUR / 2 > float(L["duracao"]) or corte - PIXELADO_DUR / 2 < 0:
                    self.avisos.append(f"pixelado do bloco {b['id']} ficou de fora: o corte fica colado no começo ou no fim do filme")
                    continue
                tr = (m.get("transicoes") or {}).get(b.get("saida")) or {}
                if tr.get("fx"):                           # o mosaico É a transição: a do modelo sai, com camada e som
                    for e in [e for e in fx if e["tipo"] == tr["fx"] and abs(float(e["t"]) - corte) < 1e-3]:
                        fx.remove(e)
                    for x in [x for x in motion if x["id"] == f"trans_{b['id']}"]:
                        motion.remove(x)
                    for y in [y for y in sfx if tr.get("sfx") and y.get("som") == tr["sfx"] and corte - 0.13 <= float(y["t"]) <= corte + 1e-3]:
                        sfx.remove(y)
                fx.append({"tipo": "pixelado", "t": round(corte, 3), "dur": PIXELADO_DUR, "tinta": PIXELADO_TINTA})
                sfx.append({"t": round(corte - 0.08, 3), "som": som("embaralha", "texto_tela"), "g": -6, "pan": 0})

    def _minimapa(self, L, motion: list, sfx: list) -> None:
        """Minimapa da rota (formato "vida em jogo", docs/referencias/formato-vida-em-jogo-matcreates.md): `rota` {pontos?, atual,
        progresso?, hora?} no bloco vira uma peça `minimapa` no canto de cima à direita durante o bloco. Os `pontos` valem a partir
        do bloco que os traz (os seguintes herdam). O mapa não divide a tela com o título do gancho nem passa do fecho; sai durante
        os cartões opacos de tela cheia (tese, número, relógio, contorno), como o chip, e sai da frente do texto_tela (rotulo à
        esquerda, y 330) cujo título chegaria perto do canto dele. Blocos com rota separados por até 1 s (sem cartão no vão) viram
        um mapa só: o anterior segura o vão e não sai, o seguinte não entra de novo, e o traço anda do estado anterior para o novo. Sem `rota` em nenhum bloco, nada muda no EDL."""
        d, m = self.d, self.m
        if not any(b.get("rota") for b in d["blocos"]):
            return
        g_fim = float(m["gancho"]["dur"]) if (d.get("gancho") or {}).get("texto_tela") else 0.0
        fim_filme = float(L["fecho_t"])
        tampa = [(float(x["de"]), float(x["ate"])) for x in motion if x.get("modelo") in MAPA_SOME]
        for x in motion:
            tit = str((x.get("props") or {}).get("titulo") or "")
            if x["id"].startswith("texto_") and MAPA_TEXTO_X + MAPA_LETRA * len(tit) > MAPA_X - 24:
                tampa.append((float(x["de"]) - MAPA_FOLGA, float(x["ate"]) + MAPA_FOLGA))
        faixas, pontos = [], None
        for b, bl in zip(d["blocos"], L["blocos"]):
            r = b.get("rota")
            if not r:
                continue
            pontos = [str(x).strip() for x in (r.get("pontos") or []) if str(x).strip()] or pontos
            if not pontos:
                self.avisos.append(f"rota do bloco {b['id']} ficou de fora: nenhum bloco até aqui disse os pontos da rota")
                continue
            atual = int(r.get("atual", 0))
            if atual >= len(pontos):
                self.avisos.append(f"rota do bloco {b['id']}: ponto {atual} não existe em {len(pontos)} pontos (ficou no último)")
                atual = len(pontos) - 1
            estado = {"atual": atual, "progresso": round(float(r.get("progresso", 0) or 0), 3)}
            de, ate = max(float(bl["t0"]), g_fim), min(float(bl["t1"]), fim_filme)
            pedacos = [(de, ate)] if ate > de else []
            for a, z in tampa:
                pedacos = [q for p0, p1 in pedacos for q in ((p0, min(p1, a)), (max(p0, z), p1)) if q[1] > q[0]]
            for a, z in pedacos:
                if z - a >= MAPA_MIN:
                    faixas.append((a, z, list(pontos), estado, r.get("hora")))
                else:
                    self.avisos.append(f"rota do bloco {b['id']}: pedaço de {_br(z - a)} s sem mapa (menos de {_br(MAPA_MIN, 1)} s livres)")
        ant = None
        for n, (a, z, pts, estado, hora) in enumerate(faixas):
            props = {"pontos": pts, "atual": estado["atual"], "progresso": estado["progresso"], **({"hora": str(hora)} if hora else {})}
            peca = {"id": f"mapa_{n}", "modelo": "minimapa", "de": round(a, 3), "ate": round(z, 3), "props": props}
            vao = (float(ant["ate"]), a) if ant else None
            if ant and ant["props"]["pontos"] == pts and a - vao[0] <= MAPA_EMENDA and not any(x < vao[1] and vao[0] < y for x, y in tampa):
                ant["props"]["saida"] = False
                ant["ate"] = round(a, 3)                      # o mapa segura o vão entre os blocos (a transição passa por baixo)
                props["entrada"] = False
                if (ant["props"]["atual"], ant["props"]["progresso"]) != (estado["atual"], estado["progresso"]):
                    props["anterior"] = {"atual": ant["props"]["atual"], "progresso": ant["props"]["progresso"]}
            elif (m.get("sfx") or {}).get("chip"):
                sfx.append({"t": round(a, 3), "som": m["sfx"]["chip"], "g": -16, "pan": 0})
            motion.append(peca)
            ant = peca

    def _chip_serie(self, L, motion: list, sfx: list) -> None:
        """Selo de série do formato cinema (`chip_serie`): `serie` e `tese_serie` na direção valem para o filme todo; no bloco,
        valem para aquele bloco (e mandam sobre os da direção). Blocos seguidos com a mesma série viram UM chip, do fim do
        título do gancho até o fecho (vão de até 1 s entre blocos não tira o chip). O chip de série mora no canto de baixo, o mesmo do chip de nome: sai da frente dele
        (com 0,15 s de folga) e volta depois; pedaço com menos de 1,5 s não entra. Sem os campos, nada muda no EDL."""
        d, m = self.d, self.m
        if not (d.get("serie") or any(b.get("serie") for b in d["blocos"])):
            return
        g_fim = float(m["gancho"]["dur"]) if (d.get("gancho") or {}).get("texto_tela") else 0.0
        fim_filme = float(L["fecho_t"])
        faixas = []                                       # [de, ate, serie, tese]
        for b, bl in zip(d["blocos"], L["blocos"]):
            serie = b.get("serie") or d.get("serie")
            if not serie:
                continue
            tese = b.get("tese_serie") if b.get("serie") else d.get("tese_serie")
            de, ate = max(float(bl["t0"]), g_fim), min(float(bl["t1"]), fim_filme)
            if ate <= de:
                continue
            if faixas and faixas[-1][2:] == [serie, tese] and de - faixas[-1][1] < CHIP_SERIE_EMENDA:
                faixas[-1][1] = ate
            else:
                faixas.append([de, ate, serie, tese])
        nomes = sorted((float(x["de"]) - CHIP_SERIE_FOLGA, float(x["ate"]) + CHIP_SERIE_FOLGA) for x in motion if x.get("modelo") == "chip")
        # o cartão opaco da tese cobre o chip que já estava no ar; um pedaço que nasceria dentro dele ficaria POR CIMA (a ordem
        # de empilhamento sai do `de`): esse pedaço começa quando o cartão sai
        cartoes = [(float(x["de"]), float(x["ate"])) for x in motion if x.get("modelo") == "cartao_tipo"]
        n = 0
        for de, ate, serie, tese in faixas:
            pedacos = [(de, ate)]
            for a, b in nomes:
                pedacos = [q for p0, p1 in pedacos for q in ((p0, min(p1, a)), (max(p0, b), p1)) if q[1] > q[0]]
            pedacos = [(next((b for a, b in cartoes if a <= p0 < b), p0), p1) for p0, p1 in pedacos]
            primeiro = True
            for a, b in pedacos:
                if b - a < CHIP_SERIE_MIN:
                    continue
                props = {"serie": serie, **({"tese": tese} if tese else {})}
                motion.append({"id": f"serie_{n}", "modelo": "chip_serie", "de": round(a, 3), "ate": round(b, 3), "props": props})
                n += 1
                if primeiro and (m.get("sfx") or {}).get("chip"):
                    sfx.append({"t": round(a, 3), "som": m["sfx"]["chip"], "g": -14, "pan": 0})
                primeiro = False

    def _sem_texto_sobre_cartao(self, motion: list, sfx: list, de: float, ate: float, bid: str) -> None:
        """O cartão da tese é opaco e foi feito para ficar sozinho. A ordem de empilhamento sai do `de` (motion.sort), então
        chip ou texto de tela que COMEÇA dentro do cartão ficaria por cima dele: sai do filme (com o som de entrada) e vira
        aviso. O que começou antes fica por baixo do cartão e é coberto por ele, como deve."""
        for x in [x for x in motion if x["id"].startswith(("chip_", "texto_")) and de - 1e-6 <= float(x["de"]) < ate]:
            motion.remove(x)
            for y in [y for y in sfx if abs(float(y["t"]) - float(x["de"])) < 1e-3 and y.get("som") in
                      ((self.m.get("sfx") or {}).get("chip"), (self.m.get("sfx") or {}).get("texto_tela"))]:
                sfx.remove(y)
                break
            self.avisos.append(f"{x['id']} saiu: começaria por cima do cartão da tese do bloco {bid}")

    # --- legendas: só palavra dita e confirmada, no tempo do filme
    def _legendas(self, L, resolvidas) -> dict:
        lm = self.m["legenda"]
        # 30/11 (Bastidor): com 0,5 o editor jogava fora 10% de todas as palavras (924 de 9.210) e SEMPRE os nomes (Drako 0,19, Kal 0,00,
        # Xande e Ruan ~0,48) e as letras soltas («tira o E», «CRE T»). Só fica de fora o que tem confiança quase nula (alucinação).
        # 16/12 (onda 9, regra nova da produção: "nenhuma legenda com palavra que não exista; sem certeza da transcrição, a palavra
        # sai"): o piso de 0,15 deixava passar «ervam» (0,49) e «copo» (0,45) no filme do Léo (Super Kal v22). A régua agora é uma
        # só, a de qa/legenda_palavras.py (a mesma do conserto e da conferência): abaixo de 0,5 fica só a palavra confirmada (nome
        # do projeto ou da casa, palavra comum do português, ou ouvida com certeza em outro ponto das análises do projeto). Os
        # nomes da casa continuam (Drako 0,19, Kal 0,00): estão em NOMES_DA_CASA, que entra nos nomes do projeto. O que sai vai
        # para qa.riscos (nome próprio incerto pede a grafia no vocabulário). Tirar a palavra não move o tempo de nenhuma outra.
        from motor.etapas.qa import legenda_palavras as LP
        # 16/12 (fecho da onda 9, achado do revisor: "a régua não é a mesma nos três lugares"): o léxico é o das MESMAS fontes que a
        # conferência e o conserto leem (as da voz: legenda_palavras.palavras_das_fontes), e os nomes que só o resolvedor conhece
        # (a grafia do vocabulário do projeto e o nome do perfil) vão para o EDL (origem.legenda_nomes), onde nomes_do_projeto(edl)
        # os lê. Antes um nome do vocabulário com confiança baixa ficava aqui e a conferência mandava o conserto tirá-lo.
        pp = {}
        for cid in sorted({v["fonte"] for v in L["voz"]}):
            try:
                pp[cid] = palavras_do_arquivo(self.an[self.clipe[cid]["arquivo"]])
            except (KeyError, TypeError):
                pp[cid] = []
        lex = LP.corpus(pp)
        self._legenda_nomes = sorted(set(LP.nomes_do_vocabulario(self.voc, [str((self.perfil or {}).get("nome") or "")])))
        nomes = LP.nomes_do_projeto(vocabulario=self.voc, extra=[str((self.perfil or {}).get("nome") or "")])
        enfase = {norm(w) for w in lm.get("enfase", [])}
        # 22/12 (segunda volta: «Tenho ovo branco», «Tem o tomate hoje» ficavam sem palavra grande, porque o perfil não conhece o
        # produto do dia): a palavra dita que a DIREÇÃO deu como produto do bloco (`produtos[].na_palavra`, a âncora da imagem do
        # produto) é palavra marcada, como a marca e o produto da ficha. Só o que a direção escreveu e foi dito: nada inventado.
        produtos = {norm(t) for b in (self.d.get("blocos") or []) if isinstance(b, dict) for x in (b.get("produtos") or [])
                    if isinstance(x, dict) for t in str(x.get("na_palavra") or "").split()}
        out = []
        # 22/12 (batida de loja: páginas «lá né», «é tenho», «ml 49»): a pontuação da transcrição diz onde a frase acaba e onde ela
        # respira, e era jogada fora aqui (`_limpa`). Agora fica PRESA À PALAVRA que vem depois dela, no 5º campo da palavra da legenda
        # (1 = vírgula, 2 = fim de frase): a quebra de página lê (montagem/sentido.py) e a tela continua sem pontuação. (segunda volta:
        # numa lista à parte, pelo relógio, o corte pelo som andava as palavras 0,2 s e a marca ficava no tempo velho; presa à palavra,
        # nenhum passo que mexe no tempo consegue separar as duas)
        pend = 0
        for v in L["voz"]:
            pal_v = LP.sem_sobra_da_ponta(LP.juntar_numeros(_palavras_da_peca(v, resolvidas)), pp.get(v["fonte"]) or [])
            fora = desmentidas([p[2] for p in pal_v])          # "Juan Carlos" não vira "Ruan Carlos"
            for k, p in enumerate(pal_v):
                corrigida = p[2] if k in fora else ortografia_da_casa(aplicar_vocabulario(p[2], self.voc))
                if corrigida == p[2] and not LP.julgar(p[2], p[3], lex=lex, nomes=nomes)[0]:   # incerta e não confirmada: fica fora
                    self.avisos += LP.avisos([{"s": float(p[0]), "texto": str(p[2]), "conf": p[3],
                                               "nome": LP.parece_nome(p[2], pal_v[k - 1][2] if k else None)}], v.get("fonte"))
                    pend = max(pend, _forca_da_pontuacao(p[2]))
                    continue
                txt = _limpa(corrigida)
                if not txt:
                    pend = max(pend, _forca_da_pontuacao(p[2]))
                    continue
                t0 = v["t0"] + (max(p[0], v["s0"]) - v["s0"]) / v["vel"]
                t1 = v["t0"] + (min(p[1], v["s1"]) - v["s0"]) / v["vel"]
                antes, pend = (pend if out else 0), _forca_da_pontuacao(p[2])
                # 15/12 (C1): o destaque sai do perfil da peça. Casa: as palavras do modelo (creat, mtt, abas...), como antes.
                # Cliente: nome da marca, produtos da ficha, o obrigatório do pedido e preço (a v6 do comunicado tinha 79
                # palavras e nenhuma destacada, porque o modelo só conhecia palavras da casa)
                marcada = MARCA.eh_destaque(txt, self.perfil, enfase) or norm(txt) in produtos
                out.append([round(t0, 3), round(max(t1, t0 + 0.06), 3), txt, 1 if marcada else 0, antes])
        out = LP.acertar_precos(out, L["voz"])                # 21/12: «R» + «49,00» e «2» + «99» partidos entre peças viram o preço inteiro
        LP.podar_destaques(out)                               # 22/12: «sem», «quatro» e «reais» sozinhos nunca são a palavra forte
        if not any(w[4] for w in out):                        # transcrição sem pontuação: a palavra fica com os 4 campos de sempre
            out = [w[:4] for w in out]
        # 22/12: a escolha da palavra grande usa as MESMAS páginas do overlay (pontuação + troca de gravação da voz) e, em peça de
        # cliente, só palavra com valor (preço, marca, produto, nome): nada de «estudando», «chega» e «melhor» gigantes
        valor = self._valor_da_legenda(L, out)
        # 22/12 (conserto da junção): `leitura` diz com que régua a legenda nasceu. O overlay e o passo do rosto só aplicam a quebra
        # pelo sentido, o piso da letra e o aperto no filme que a tem; filme antigo remontado sai igual (overlay.regua_de_antes)
        nova = {"leitura": "2212"}
        if self.d.get("estilo") == "cinetico":                # tipografia cinética: no máximo 1 palavra-chave por página
            return {"modelo": "legenda_cinetica", "y": self._y(lm.get("y_cinetico", 0.74)), "palavras": chaves_cineticas(out, **valor), **nova}   # 01/12: terço de baixo, rosto livre
        if self.d.get("estilo") == "cinema":                  # duas vozes: linha fina em caixa alta + frase-chave dourada
            return {"modelo": "legenda_cinema", "y": self._y(lm.get("y_cinema", 0.72)), "palavras": chaves_cinema(out, **valor), **nova}
        # 15/12 (item 11): legenda por formato. O y do modelo é do 9:16 (0,62 = 76% da faixa segura do Reels); no 4:5 a legenda
        # a 0,62 de um quadro mais baixo encosta no queixo de quem fala, então vai para 76% da faixa segura do formato
        sem_valor_fora(out, valor["marcas"], valor["fortes"])  # 22/12: a legenda padrão também não destaca palavra fraca nem contagem solta
        return {"modelo": lm.get("modelo", "legenda"), "y": self._y(lm.get("y", 0.62)), "palavras": out, **nova}

    def _valor_da_legenda(self, L, pal: list) -> dict:
        """O que a escolha da palavra grande precisa saber deste filme: as marcas de sentido (as do overlay), se a peça é de cliente
        (só palavra com valor) e as palavras que nunca são fracas (o nome da marca)."""
        from motor.etapas.montagem.overlay import marcas_de_sentido
        fortes = frozenset(norm(str((self.perfil or {}).get("nome") or "")).split())
        return {"marcas": marcas_de_sentido({"legendas": {"palavras": pal}, "voz": L["voz"]}), "so_valor": self._cliente(), "fortes": fortes}

    # --- tom de sala: trecho SEM fala, do mesmo ambiente da voz principal
    def _tom_sala(self, L):
        """Trecho sem ninguém falando, de qualquer clipe do projeto, ouvido com a régua da conferência (etapas/tom_sala.py)."""
        if not L["voz"]:
            return None
        from motor.etapas import tom_sala as TS
        tom, self._tom_info = TS.escolher(self, L, self.ouvinte)
        if tom is None:
            self.avisos.append(f"sem tom de sala: {self._tom_info['motivo']}")
        return tom

    def _silencios(self, cid: str, min_s: float) -> list[tuple[float, float]]:
        a = self.an[self.clipe[cid]["arquivo"]]
        pal = self.pal(cid)
        margem = 0.35
        dur = a["midia"]["duracao"]
        trechos = a["derivados"].get("trechos") or [{"ini": 0.0, "fim": dur}]
        segs = [(s["s"], s["e"]) for s in a["transcricao"]["segmentos"]]
        marcas = sorted([(-1.0, 0.0)] + [(p[0], p[1]) for p in pal] + segs + [(dur, dur + 1)])
        unidas = []                                              # une marcas sobrepostas: o vão é só onde não há fala nenhuma
        for x in marcas:
            if unidas and x[0] <= unidas[-1][1]:
                unidas[-1] = (unidas[-1][0], max(unidas[-1][1], x[1]))
            else:
                unidas.append(x)
        marcas = unidas
        serie = self.energias.get(a["arquivo"]["id"])
        passo = self.energias.get("_passo", {}).get(a["arquivo"]["id"], 0.02)
        cands = []
        for (x0, x1), (y0, y1) in zip(marcas, marcas[1:]):
            g0, g1 = x1 + margem, y0 - margem
            for t in trechos:                                     # só onde o arquivo existe
                lo, hi = max(g0, t["ini"] + 0.2), min(g1, (t.get("fim") or dur) - 0.2)
                if hi - lo >= min_s:
                    lo2, hi2 = (lo, hi) if hi - lo <= 6 else ((lo + hi) / 2 - 3, (lo + hi) / 2 + 3)
                    nivel = 0.0
                    if serie is not None:
                        import numpy as np
                        tr = serie[int(lo2 / passo):int(hi2 / passo)]
                        nivel = float(np.median(tr)) if len(tr) else 0.0
                        if nivel <= -89:                           # buraco da série (sem áudio medido)
                            continue
                        # conversa baixa da equipe não entra na transcrição, mas tem sílabas: o envelope sobe e desce rápido.
                        # Mede só a variação RÁPIDA (envelope menos a média de 0,5 s): música crescendo, freezer ou compressor
                        # ligando mudam devagar e não contam. Item J, cerveja v2, 22/11.
                        sil = _silabas_db(tr, passo)
                        tm = self.m.get("tom_sala", {})
                        if sil > tm.get("silabas_teto_db", 5.0):
                            continue
                        nivel += 3.0 * max(0.0, sil - tm.get("silabas_ok_db", 2.0))    # entre ok e teto: só perde preferência
                    cands.append((nivel - 0.5 * min(hi2 - lo2, 6), lo2, hi2))
        cands.sort()
        return [(lo, hi) for _, lo, hi in cands]

    def _inicio_na_virada(self, trilha, L, dur: float, td: float) -> float | None:
        """Sentir o momento (25/11): se a direção marcou o bloco do auge (trilha.drop_em) e a música tem virada medida, a música
        começa no ponto que faz a virada cair no começo desse bloco (a menos de meia batida). O deslocamento é em batidas inteiras, então os
        cortes continuam na batida. Só vale se a música cobrir o filme inteiro a partir desse ponto."""
        alvo, v, bpm = (self.d.get("trilha") or {}).get("drop_em"), trilha.get("virada"), trilha.get("bpm")
        if not alvo or not v or not bpm or not trilha.get("bpm_medido", True):     # bpm chutado (120) não tem grade de verdade
            return None
        bl = next((b for b in L["blocos"] if b.get("id") == alvo), None)
        if bl is None:
            return None
        batida = 60.0 / bpm
        ini = round((float(v) - float(bl["t0"])) / batida) * batida
        if ini < 0 or ini + dur > td + 1e-6:
            self.avisos.append(f"a virada da música ({v:.1f} s) não coube no auge do filme ({bl['t0']:.1f} s): a música toca do começo")
            return None
        return ini

    def _trilha_edl(self, trilha, L) -> dict:
        tm = self.m.get("trilha", {})
        if not trilha:
            return {"chave": None, "bpm": None, "fase": 0, "emendas": [], "ganho_db": tm.get("ganho_db", -14), "ducking": tm.get("ducking", {}), "acorde_final": None}
        dur, td = L["duracao"], trilha.get("dur") or L["duracao"]
        emendas, t, s = [], 0.0, 0.0
        ini = self._inicio_na_virada(trilha, L, dur, td)
        if ini is not None:
            emendas = [[0.0, round(ini, 3), round(ini + dur, 3), 0.05 if ini > 0 else 0.0]]
        elif td >= dur:
            emendas = [[0.0, 0.0, round(dur, 3), 0.0]]
        else:                                                     # emenda por compassos inteiros
            compasso = 4 * 60.0 / trilha["bpm"]
            bloco = max(compasso, math.floor(td / compasso) * compasso)
            while t < dur:
                d = min(bloco, dur - t)
                emendas.append([round(t, 3), round(s, 3), round(s + d, 3), 0.05 if t > 0 else 0.0])
                t += d
        return {"chave": trilha["chave"], "bpm": trilha["bpm"], "fase": trilha.get("fase", 0.0), "emendas": emendas,
                "ganho_db": tm.get("ganho_db", -14), "ducking": tm.get("ducking", {"db": 10, "desce": 0.4, "sobe": 0.55}),
                "acorde_final": round(L["fecho_t"] + 0.6, 3),
                # 16/12 (fechamento da onda 4): o bpm de reserva (120, não medido) vai marcado para a montagem não o usar de grade
                **({"bpm_medido": False} if trilha.get("bpm") and trilha.get("bpm_medido") is False else {})}


    def _calar_musica(self, edl: dict) -> dict:
        """22/12: a música se cala na piada (ou onde a direção marcou) e volta depois da frase (etapas/cala_musica.py)."""
        try:
            from motor.etapas import cala_musica
            self.avisos += cala_musica.aplicar(edl, self.d, self.cat)
        except Exception as e:  # noqa: BLE001 - silêncio de música é enriquecimento: o filme sai com a música inteira
            self.avisos.append(f"a música não se calou na piada ({type(e).__name__}); tocou inteira")
        return edl

    # --- duas ou três músicas em sequência (M4)
    def _emendar_musicas(self, edl: dict) -> dict:
        """Direção com trilha.ids (2 ou 3 músicas): a 1a toca como sempre (virada no auge, cortes na grade dela) e cada
        seguinte assume no fim de uma parte da anterior, no 1 do compasso das duas (musica.ponto_de_troca). Casada (tom
        que combina e bpm a até 6%): a nova é esticada para o tempo do filme e a grade de cortes continua valendo depois
        da troca. Respiro: aviso, porque dali em diante a batida da música nova não é mais a dos cortes."""
        if getattr(self, "_musica", None):                    # 22/12: que gravação toca, de quem, de onde veio e por que foi escolhida
            edl.setdefault("origem", {})["musica"] = self._musica
        dt = self.d.get("trilha") or {}
        ids = list(dict.fromkeys(getattr(self, "_ids_musica", None) or dt.get("ids") or []))
        tr = edl.get("trilha") or {}
        if tr.get("show"):
            return edl
        if len(ids) < 2 or not tr.get("chave"):
            return edl
        n_avisos = len(self.avisos)            # tudo o que for avisado daqui em diante vai para qa.riscos (a cópia já foi feita)
        por_id = {t["id"]: t for t in self.trilhas}
        faltam = [i for i in ids if i not in por_id]
        if faltam:
            self.avisos.append(f"trilha(s) {', '.join(faltam)} fora da biblioteca: o filme segue com as que existem")
        seq = [por_id[i] for i in ids if i in por_id]
        if any(t.get("no_servidor") is False for t in seq):   # 22/12: as outras músicas também vêm do banco; a que não vier fica de fora
            from motor import acervo_musicas
            veio = [acervo_musicas.garantir(t, self.trilhas, lambda _lista: (None, []), de_filme=getattr(self, "manter_musica", False)) for t in seq]
            self.avisos += [a.replace("o filme sai sem música", "o filme segue com as outras") for _, av in veio for a in av]
            seq = [t for t, _ in veio if t]
        if len(seq) >= 2 and seq[0]["chave"] != tr["chave"]:
            atual = next((t["id"] for t in self.trilhas if t["chave"] == tr["chave"]), tr["chave"])
            self.avisos.append(f"a trilha do filme ({atual}) não é a 1a de trilha.ids ({seq[0]['id']}): as outras músicas ficaram de fora")
        if len(seq) < 2 or seq[0]["chave"] != tr["chave"]:
            return self._avisos_em_riscos(edl, n_avisos)
        D = float(edl["duracao"])
        em = tr.get("emendas") or []
        s_de0 = float(em[0][1]) if em and float(em[0][0]) <= 1e-6 else 0.0
        faixas = [{"id": seq[0]["id"], "chave": seq[0]["chave"], "entra_em": 0.0, "s_de": round(s_de0, 3), "xf": 0.0, "razao": 1.0,
                   "bpm": _bpm_real(seq[0]), "fase": float(seq[0].get("fase") or 0.0)}]
        blocos = {b["id"]: b for b in edl.get("blocos") or []}
        pedidos = list(dt.get("troca_em") or [])
        for b in pedidos:
            if b not in blocos:
                self.avisos.append(f"troca_em pede o bloco {b}, que não existe: essa troca vai para a divisão por igual")
        # cada posição de troca_em vale para a SUA troca: um id errado não empurra as trocas seguintes para o lugar errado
        alvos = [float(blocos[pedidos[k]]["t0"]) if k < len(pedidos) and pedidos[k] in blocos else D * (k + 1) / len(seq)
                 for k in range(len(seq) - 1)] + [D]
        trocas = []
        for k, prox in enumerate(seq[1:], start=1):
            atual = faixas[-1]
            ta = next(t for t in seq if t["id"] == atual["id"])
            alvo_f = alvos[k - 1]
            r_a = float(atual["razao"])

            def na_musica(t_f, f=atual, r=r_a):
                return f["s_de"] + (t_f - f["entra_em"]) * r
            # bpm chutado (biblioteca grava 120 com bpm_medido falso) não é grade: sem ele a troca é respiro e nada é esticado
            # nem fatiado em pontos que não são batidas (o 1 do compasso também sairia errado)
            bpm_a, bpm_b = _bpm_real(ta), _bpm_real(prox)
            tempo_a = bpm_a * r_a if bpm_a else None
            precisa = max(0.0, alvos[k] - alvo_f - 2.0)       # a nova precisa durar até a troca seguinte (ou o fim)
            pt, T = None, None
            for _ in range(3):
                # a troca real cai na fronteira de parte mais perto do alvo, que pode estar bem antes dele: a nova então
                # precisa de mais música. Refaz com o que falta de verdade (revisão M4: 4,7 s de silêncio no fim).
                try:
                    pt = MU.ponto_de_troca(ta, prox, bpm_a, float(ta.get("fase") or 0.0), bpm_b, float(prox.get("fase") or 0.0),
                                           alvo_a=na_musica(alvo_f), minimo_a=na_musica(atual["entra_em"] + atual["xf"] + 4.0),
                                           dur_a=ta.get("dur"), dur_b=prox.get("dur"), precisa_b=precisa, tempo_a=tempo_a)
                except Exception as e:                      # dado estranho da biblioteca não derruba a direção: vira aviso
                    self.avisos.append(f"troca de {ta['id']} para {prox['id']} falhou ({type(e).__name__}: {e}): segue só com {ta['id']}")
                    pt = None
                    break
                if pt is None:
                    break
                T = round(atual["entra_em"] + (pt["sai_a"] - atual["s_de"]) / r_a, 3)
                falta = alvos[k] - T
                if not prox.get("dur") or float(prox["dur"]) - pt["entra_b"] + 1e-3 >= falta * float(pt["razao"]):
                    break
                if precisa >= falta - 1e-3:
                    pt = None
                    break
                precisa = falta
            else:
                pt = None                                    # 3 tentativas e a nova ainda não cobre o trecho: não troca
            if pt is None:
                if not any(a.startswith(f"troca de {ta['id']} para {prox['id']} falhou") for a in self.avisos[n_avisos:]):
                    self.avisos.append(f"sem ponto de troca de {ta['id']} para {prox['id']} (partes ou duração não deixam): segue só com {ta['id']}")
                break
            if T >= D - 2.0:
                self.avisos.append(f"a troca para {prox['id']} cairia a {D - T:.1f} s do fim: segue só com {ta['id']}")
                break
            xf, rb = float(pt["xf"]), float(pt["razao"])
            # Cruzamento CENTRADO no 1 do compasso: antes dele, a parte que fecha em A ainda está acima de 0,7; depois, a parte
            # que abre em B já está acima de 0,7. Assim nenhuma das duas pontas mais fracas (a intro de B, o resto de A)
            # fica sozinha e o som não afunda; o 1 de B sai a 0,7 junto com o fim de A. Sem pré-rolagem em B (entra no
            # segundo 0) ou sem sobra em A (acaba ali), o cruzamento vai todo para o lado que tem música.
            sobra_a = max(0.0, (float(ta["dur"]) - pt["sai_a"]) / r_a) if ta.get("dur") else xf
            pre_b = pt["entra_b"] / rb
            antes = min(xf / 2, pre_b)
            depois = min(xf - antes, sobra_a)
            antes = min(xf - depois, pre_b)
            xf = antes + depois
            if xf < 0.02:                                     # nem pré-rolagem nem sobra: entrada seca no 1, sem estalo
                antes, xf = 0.0, 0.02
            entra, s_de = T - antes, pt["entra_b"] - antes * rb
            faixas.append({"id": prox["id"], "chave": prox["chave"], "entra_em": round(max(0.0, entra), 3), "s_de": round(s_de, 3),
                           "xf": round(xf, 3), "razao": rb, "bpm": bpm_b, "fase": float(prox.get("fase") or 0.0),
                           "modo": pt["modo"], "troca_em": T})
            trocas.append({"de": ta["id"], "para": prox["id"], "t": T, "modo": pt["modo"], "combina": pt["combina"], "tom": [pt["tom_a"], pt["tom_b"]],
                           "razao": rb, "motivo": pt["motivo"]})
            if pt["modo"] == "respiro":
                self.avisos.append(f"troca de {ta['id']} para {prox['id']} aos {_br(T, 1)} s num respiro ({pt['motivo']}); os cortes "
                                   "depois dela seguem a grade da música anterior")
        if len(faixas) >= 2:
            ult = faixas[-1]
            tu = next(t for t in seq if t["id"] == ult["id"])
            if tu.get("dur"):
                cobre = (float(tu["dur"]) - ult["s_de"]) / float(ult["razao"])
                if cobre + 0.5 < D - ult["entra_em"]:
                    self.avisos.append(f"a música {tu['id']} acaba {D - ult['entra_em'] - cobre:.1f} s antes do fim do filme: silêncio no fim")
        if len(faixas) < 2:
            return self._avisos_em_riscos(edl, n_avisos)
        tr["faixas"] = faixas
        tr["emendas"] = []
        edl.setdefault("origem", {})["musicas"] = trocas
        return self._avisos_em_riscos(edl, n_avisos)

    def _avisos_em_riscos(self, edl: dict, desde: int) -> dict:
        """qa.riscos é uma cópia de self.avisos feita antes da emenda de músicas: os avisos novos entram aqui."""
        riscos = (edl.get("qa") or {}).get("riscos")
        if isinstance(riscos, list):
            riscos.extend(a for a in self.avisos[desde:] if a not in riscos)
        return edl


def _letras(txt: str) -> int:
    return len(re.findall(rf"[{LETRA}]", str(txt).lower()))


# 22/12 (batida de loja reprovada: destaque em «estudando», «chega» e «melhor»): a palavra grande da legenda tem de ter valor:
# preço ou número com unidade, o que o perfil ou a direção marcou (marca, produto, o obrigatório do pedido), nome próprio e o verbo
# do convite. Verbo genérico, advérbio, gerúndio e adjetivo de enfeite não viram a palavra grande nem quando o perfil os marcou
# (o bordão «chega pra cá» entrava no destaque palavra por palavra). Só as palavras do NOME da marca escapam desta lista.
FRACAS_DESTAQUE = frozenset(norm(x) for x in """chega chegar chegou chegam chegando vai vamos vamo vou vao ir indo faz fazer fez feito fazem tem ter tinha
temos tenho fica ficar ficou ficam da dar deu dou pode podem poder quer quero querer sabe saber sei diz dizer disse fala falou falar olha
olhar ver vejo viu vir veio acho achar coisa coisas negocio gente galera pessoal tudo todos todas toda todo nada algo alguem ninguem muito
muita muitos muitas pouco pouca bastante demais melhor melhores pior piores maior maiores menor menores grande grandes pequeno pequena bom
boa bons boas otimo otima bonito bonita legal show massa top mesmo mesma ainda agora hoje ontem amanha sempre nunca aqui ali la entao assim
tambem so apenas mais menos bem mal ja depois antes durante sobre entre contra coisinha jeito tipo meio""".split())
CONVITE_DESTAQUE = frozenset(norm(x) for x in """aproveita aproveite aproveitem garanta garante garantam compre comprem venha venham corre
corra corram peca pecam chama chame liga ligue clica clique segue siga sigam experimenta experimente experimentem confira confere acesse
baixe visite prove agende reserve encomende""".split())
_NAO_GERUNDIO = frozenset(("comando", "fernando", "orlando", "armando", "rolando", "contrabando", "dividendo", "reverendo", "horrendo",
                           "estupendo", "tremendo", "bemvindo"))
_NAO_ADVERBIO = frozenset(("semente", "sementes", "clemente", "veemente", "demente"))
_PRECO = re.compile(r"(?:r\$|\d[.,]\d{2}\b|%|/(?:kg|l)\b)", re.I)
_MEDIDA = re.compile(r"\d\s*(?:kg|g|ml|l|un)\b", re.I)
_UNIDADE_DE_PRECO = frozenset(("real", "reais", "centavo", "centavos"))


def palavra_fraca(txt, fortes=frozenset()) -> bool:
    """A palavra não vende nada sozinha (verbo genérico, advérbio, gerúndio, adjetivo de enfeite). `fortes`: palavras do nome da
    marca, que nunca são fracas."""
    fs = norm(str(txt or "")).split()
    if not fs or any(f in fortes for f in fs) or any(ch.isdigit() for ch in str(txt)):
        return False
    def uma(f):                                             # noqa: E306
        return (f in FRACAS_DESTAQUE or f in FRACAS_CINETICA
                or (len(f) >= 7 and f.endswith(("ando", "endo", "indo")) and f not in _NAO_GERUNDIO)
                or (len(f) >= 8 and f.endswith("mente") and f not in _NAO_ADVERBIO))
    return all(uma(f) for f in fs)


def valor_de_destaque(pal: list, i: int, marcas=(), fortes=frozenset(), vozes=(), lido=None) -> int:
    """Quanto vale `pal[i]` como a palavra grande da legenda: 5 = preço; 4 = marcada pelo perfil ou pela direção (marca, produto,
    obrigatório); 3 = nome próprio (maiúscula no meio da frase); 2 = número com unidade de medida («200 ml»); 1 = verbo do convite;
    0 = não vale. Contagem solta de quem filma («quatro», «seis»), palavra de ligação e palavra fraca valem 0. `lido`:
    `sentido.Leitura(pal, marcas)` já calculada (quem pergunta por todas as palavras do filme passa, para não refazer a conta)."""
    from motor.etapas.montagem import sentido as SENT
    from motor.etapas.qa.legenda_palavras import COMUNS, fichas, pode_destacar
    w = pal[i]
    txt = str(w[2])
    if not pode_destacar(txt) or SENT.contagem_solta(pal, i, marcas, vozes, lido):
        return 0
    perto = lambda k: 0 <= k < len(pal) and abs(float(pal[k][0]) - float(w[0])) <= 1.5      # noqa: E731
    marcada = len(w) > 3 and bool(w[3])
    if any(ch.isdigit() for ch in txt):
        depois = SENT.nu(pal[i + 1][2]) if perto(i + 1) else ""
        if (_PRECO.search(txt) or depois in _UNIDADE_DE_PRECO
                or (perto(i - 1) and re.fullmatch(r"\W*r\$?\W*", str(pal[i - 1][2]), flags=re.I))):
            return 5
        if _MEDIDA.search(txt) or (depois and SENT.unidade(depois)):
            return 2
        return 4 if marcada else 0
    if palavra_fraca(txt, fortes):
        return 0
    if marcada:
        return 4
    fs = fichas(txt)
    if txt[:1].isupper() and _letras(txt) >= 4 and not all(f in COMUNS for f in fs) and i > 0:
        # nome próprio: maiúscula que não abre frase (a transcrição põe maiúscula em toda palavra que vem depois de ponto)
        lido = lido or SENT.Leitura(pal, marcas)
        abre = lido.M[i] >= 2 or SENT.fim_forte(pal[i - 1][2]) or (not lido.com_marcas and float(w[0]) - float(pal[i - 1][1]) > SENT.PAUSA)
        if not abre:
            return 3
    return 1 if all(f in CONVITE_DESTAQUE for f in fs) else 0


def sem_valor_fora(palavras: list, marcas=(), fortes=frozenset(), vozes=()) -> None:
    """NO LUGAR: a palavra marcada que é fraca ou contagem solta perde o destaque. Para a legenda que não escolhe uma chave por
    página (a padrão); o resto do destaque do perfil fica como veio («reais» colado no preço é de `podar_destaques`)."""
    from motor.etapas.montagem import sentido as SENT
    lido = SENT.Leitura(palavras, marcas or ())
    for i, w in enumerate(palavras):
        if len(w) > 3 and w[3] and (palavra_fraca(w[2], fortes) or SENT.contagem_solta(palavras, i, marcas or (), vozes or (), lido)):
            w[3] = 0


def valor_do_edl(edl: dict) -> dict:
    """Os argumentos da escolha da palavra grande (`chaves_cineticas`, `chaves_cinema`, `sem_valor_fora`) lidos de um EDL já
    resolvido: as marcas de sentido do overlay, peça de cliente (só palavra com valor), o nome da marca (nunca fraco), a voz de trás
    e as palavras por página do estilo da legenda. Para quem refaz a legenda depois do resolvedor (o segundo ouvido) escolher igual."""
    from motor.etapas.montagem import overlay as OV
    marca = (edl.get("origem") or {}).get("marca") or {}
    lg = edl.get("legendas") or {}
    cinema = lg.get("modelo") == "legenda_cinema"
    est = OV.estilo_do_acervo(edl, str(lg.get("modelo") or ""))
    return {"marcas": OV.marcas_de_sentido(edl), "so_valor": marca.get("dona") == MARCA.CLIENTE,
            "fortes": frozenset(norm(str(marca.get("nome") or "")).split()), "vozes": [list(v) for v in lg.get("vozes") or []],
            "por_pagina": OV._por_pagina(est, OV.CINEMA_POR_PAGINA if cinema else OV.CINETICA_POR_PAGINA)}


def chaves_cineticas(palavras: list[list], marcas=None, so_valor: bool = False, fortes=frozenset(), vozes=None,
                     por_pagina: int | None = None) -> list[list]:
    """Palavra-chave da legenda cinética: no máximo UMA por página (as páginas do overlay: `paginas_cineticas` com as mesmas
    `marcas` e, quando dado, o `por_pagina` do estilo). 22/12: vale a palavra de mais valor (`valor_de_destaque`: preço, depois
    marca/produto do perfil, nome próprio, verbo do convite); empate: a mais comprida e, depois, a mais tarde (o peso da frase em
    português cai no fim). Sem nenhuma, a palavra mais comprida com 6 letras ou mais que não seja fraca; em peça de cliente
    (`so_valor`) nem isso: página sem palavra de valor fica sem palavra grande. Filme de cliente que ficaria sem NENHUMA palavra
    grande volta a aceitar a comprida."""
    out = _chaves_por_valor(palavras, marcas, so_valor, fortes, vozes, por_pagina)
    if so_valor and not any(w[3] for w in out):
        out = _chaves_por_valor(palavras, marcas, False, fortes, vozes, por_pagina)
    return out


def _chaves_por_valor(palavras, marcas, so_valor, fortes, vozes, por_pagina=None) -> list[list]:
    from motor.etapas.montagem import sentido as SENT
    from motor.etapas.montagem.overlay import CINETICA_POR_PAGINA, paginas_cineticas
    from motor.etapas.qa.legenda_palavras import pode_destacar
    out = [list(w) + [0] * (4 - len(w)) for w in palavras]
    ordem = sorted(out, key=lambda w: w[0])
    onde = {id(w): k for k, w in enumerate(ordem)}
    lido = SENT.Leitura(ordem, marcas or ())                 # uma vez por filme (a conta por palavra custava 7,6 s em 2.400 palavras)
    for pag in paginas_cineticas(out, por_pagina or CINETICA_POR_PAGINA, por_chave=False, marcas=marcas):
        cands = [(valor_de_destaque(ordem, onde[id(w)], marcas or (), fortes, vozes or (), lido), _letras(w[2]), k, w) for k, w in enumerate(pag)]
        cands = [c for c in cands if c[0] > 0]
        if not cands and not so_valor:
            cands = [(0, _letras(w[2]), k, w) for k, w in enumerate(pag)
                     if _letras(w[2]) >= 6 and not palavra_fraca(w[2], fortes) and pode_destacar(w[2])]
        alvo = max(cands, key=lambda c: c[:3])[3] if cands else None
        for w in pag:
            w[3] = 1 if w is alvo else 0
    return out


def chaves_cinema(palavras: list[list], marcas=None, so_valor: bool = False, fortes=frozenset(), vozes=None,
                  por_pagina: int | None = None) -> list[list]:
    """Frase-chave da legenda cinema: a mesma escolha da cinética (`chaves_cineticas`, no máximo uma por página de 5), mais
    rara: uma chave só fica se a anterior que ficou começou há 3 s ou mais (CHAVE_CINEMA_INTERVALO). O dourado marca a ideia,
    não toda página; o resto vira linha comum."""
    out = chaves_cineticas(palavras, marcas, so_valor, fortes, vozes, None)     # (as páginas de 5 de sempre: a frase-chave é rara)
    ult = None
    for w in out:
        if not w[3]:
            continue
        if ult is not None and w[0] - ult < CHAVE_CINEMA_INTERVALO:
            w[3] = 0
        else:
            ult = w[0]
    return out


def _bpm_real(t: dict) -> float | None:
    """bpm da música só se foi medido; o 120 de reserva da biblioteca (bpm_medido falso) não vale como grade."""
    return float(t["bpm"]) if t.get("bpm") and t.get("bpm_medido", True) else None


def _com_logo_cliente(direcao: dict, cliente: str | None, existe, avisos: list, chaves: dict | None = None) -> dict:
    """Cópia da direção com `fecho.logo_cliente` decidido pelo código (onda 4, D48): a logo que o diretor pôs só fica se está
    cadastrada (`marcas/<slug>/logo.png`); sem ela, a do cliente do pedido entra sozinha quando existe. Nunca chega ao overlay
    uma logo que não existe."""
    from motor.entregas_r2 import RE_CLIENTE, slug
    if not isinstance(direcao.get("fecho"), dict):
        return direcao
    fe = dict(direcao["fecho"])
    pedida = fe.get("logo_cliente")
    lc = None
    if pedida:
        s = slug(str(pedida))
        if RE_CLIENTE.match(s) and existe(s):
            lc = s
        else:
            avisos.append(f"logo do cliente «{str(pedida)[:40]}» não está cadastrada: saiu do fecho")
    if lc is None and cliente:
        s = slug(str(cliente))
        if RE_CLIENTE.match(s) and existe(s):
            lc = s
    # 09/12 (regra do dono: logo só do vetor): `existe.chave_logo` devolve o SVG (gerado do PNG se preciso). Sem vetor possível,
    # o fecho sai SEM a logo do cliente e a conferência avisa (não bloqueia): travar toda entrega é pior que sair sem ela.
    if lc is not None and callable(getattr(existe, "chave_logo", None)):
        k = existe.chave_logo(lc)
        if k:
            if chaves is not None:
                chaves[lc] = k
        else:
            from motor.marcas import AVISO_SO_PNG
            avisos.append(f"{AVISO_SO_PNG} (não deu para vetorizar «{lc}»); o fecho saiu sem ela")
            lc = None
    if lc == pedida:
        return direcao
    fe["logo_cliente"] = lc
    if lc is None:
        fe.pop("logo_cliente", None)
    return {**direcao, "fecho": fe}


def bordas_alheias_do_edl(edl: dict, medir, outra, *, varias: bool = False) -> dict:
    """16/12 (onda 8, item b): a régua da fala alheia nas pontas das peças de voz de um EDL, do lado de quem corta.
    `medir(peça) -> (envelope da conferência, offset, palavras da fonte) | None`; `outra(peça, lado, alheia) -> prova | None` (a
    fala alheia é de OUTRA pessoa? sem prova, a ponta fica: a mesma pessoa emendando a frase não é voz de fora).
    Para cada ponta com fala alheia provada (`audio_vales.bordas_alheias`): `audio_vales.sair_da_alheia` procura o ponto FORA dela
    em que a régua de corte da conferência passa (no diálogo, também o vale do diálogo). Achou: a ponta anda para lá, NO LUGAR,
    com o aparo exato do conserto (`conserto_local.aparar_ponta`: o pedaço tirado sai da linha do tempo). Não achou: a ponta fica e
    volta em "marcas" ({"id", "fala", "fonte", "ponta", "s", "palavras", "motivo"}). Emenda colada entre peças fica de fora.
    -> {"forcar": {id: {"s0"|"s1": tempo da fonte}}, "marcas": [...]}."""
    from motor.etapas.qa import fala_cortada as FC
    voz = edl.get("voz") or []
    sem_fim, sem_ini = FC.emendas(voz)
    forcar: dict = {}
    marcas: list = []
    for v in voz:
        m = medir(v) if v.get("texto") else None
        if m is None or not m[2]:
            continue
        env, off, pal = m
        s0, s1 = float(v["s0"]), FC.fim_na_fonte(v)
        for lado, al in AV.bordas_alheias(env, pal, s0, s1, v["texto"], off).items():
            if (lado == "fim" and v["id"] in sem_fim) or (lado == "inicio" and v["id"] in sem_ini):
                continue
            prova = outra(v, lado, al)
            if not prova:
                continue
            c = AV.sair_da_alheia(env, lado, al, pal, off, dialogo=(lambda _l, _c: True) if varias else None, ini_peca=s0 - off)
            if c is not None:
                forcar.setdefault(v["id"], {})["s0" if lado == "inicio" else "s1"] = round(c + off, 3)
            else:
                marcas.append({"id": v["id"], "fala": v.get("fala"), "fonte": v["fonte"], "ponta": lado, "s": al["s"],
                               "palavras": al["palavras"][:80],
                               "motivo": (f"{'termina' if lado == 'fim' else 'começa'} levando «{al['palavras'][:60]}» (fonte {v['fonte']} "
                                          f"{al['s'][0]:.2f}-{al['s'][1]:.2f} s), fala de outra pessoa ({str(prova)[:80]})")})
    if forcar:
        from motor.etapas.conserto_local import aparar_ponta
        for vid, pts in forcar.items():                        # a ponta entra na peça: aparo exato (legenda e planos do resto não se mexem)
            for k, x in sorted(pts.items()):
                aparar_ponta(edl, vid, k, x)
    return {"forcar": forcar, "marcas": marcas}


def resolver(direcao: dict, catalogo: dict, analises, modelo_video: dict, trilhas: list[dict] | None = None, **kw) -> dict:
    """analises: dict arquivo_id -> análise (ou lista)."""
    if isinstance(analises, list):
        analises = {a["arquivo"]["id"]: a for a in analises}
    r = Resolvedor(direcao, catalogo, analises, modelo_video, trilhas, **kw)
    edl = r.resolver()
    try:                                                    # 22/12: a contagem solta que tira o contador e está na ponta de uma fala
        edl = _sem_contagem_na_ponta(r, edl, direcao, lambda d: Resolvedor(d, catalogo, analises, modelo_video, trilhas, **kw).resolver())
    except Exception:  # noqa: BLE001 - a segunda passada nunca derruba a resolução: fica o filme da primeira, com o aviso do placar
        pass
    for c in (edl.get("sfx") or []) if isinstance(edl, dict) else []:      # 09/12: marca de trabalho nunca sai no EDL, por
        c.pop("_transicao", None)                                           # qualquer caminho (o contrato reprovaria o filme)
    return edl


def _sem_contagem_na_ponta(r: "Resolvedor", edl, direcao: dict, de_novo):
    """22/12 (conferência da junção barrou; filme real da batida: a direção cortou o 5º item, a fala seguiu contando «Seis!» e o
    contador saiu inteiro, de novo «10 produtos falados e nenhum contador»). Quando TODA contagem solta que não bate com o contador
    é a primeira ou a última palavra de uma fala da direção («...por 2,99. Seis!»), a fala é aparada dessa palavra e o filme
    é resolvido de novo, UMA vez. Vale a segunda passada só se o contador entrou; senão fica a primeira, com o aviso de antes
    (contagem no meio da fala não dá para tirar sem cortar a frase). A direção de quem chamou não muda: `_apara` vive só na cópia."""
    fora = getattr(r, "_contagem_fora", None)
    res = getattr(r, "_resolvidas", None)
    if not fora or not res or not isinstance(edl, dict) or any(m.get("id") == "placar" for m in edl.get("motion") or []):
        return edl
    blocos = [b.get("id") for b in direcao.get("blocos") or []]
    aparas: dict = {}
    for t, _n, txt in fora:
        v = next((v for v in edl.get("voz") or [] if float(v["t0"]) - 0.05 <= t < float(v["t1"]) + 0.05), None)
        if v is None:
            return edl
        fonte_s = float(v["s0"]) + (t - float(v["t0"])) * float(v.get("vel") or 1.0)
        achou = None
        for (bid, kf), rf in res.items():
            if bid != v.get("bloco") or rf["i1"] - rf["i0"] < 2:
                continue
            pal = r.pal(rf["clipe"])
            for lado, w in ((1, pal[rf["i1"]]), (0, pal[rf["i0"]])):
                if abs(float(w[0]) - fonte_s) < 0.3 and tokens(str(w[2])) == tokens(str(txt)):
                    achou = (bid, kf, lado)
        if achou is None:
            return edl                                      # contagem no meio de uma fala: nada a aparar, o contador fica de fora
        aparas.setdefault(achou[:2], [0, 0])[achou[2]] = 1
    import copy
    d2 = copy.deepcopy(direcao)
    for (bid, kf), ap in aparas.items():
        d2["blocos"][blocos.index(bid)]["falas"][kf]["_apara"] = ap
    try:
        edl2 = de_novo(d2)
    except ErroResolucao:
        return edl
    if not isinstance(edl2, dict) or not any(m.get("id") == "placar" for m in edl2.get("motion") or []):
        return edl
    if (edl.get("origem") or {}).get("direcao"):            # o rastro segue sendo o da direção de quem chamou (a cópia aparada é só daqui)
        edl2.setdefault("origem", {})["direcao"] = edl["origem"]["direcao"]
    ditas = ", ".join(f"«{str(x[2]).strip(' .,!?')}» ({f'{x[0]:.1f}'.replace('.', ',')} s)" for x in fora)
    edl2.setdefault("origem", {}).setdefault("avisos", []).append(
        f"placar: a contagem dita {ditas} não batia com o contador (a lista da direção não tem o item que ela contava) e estava na ponta "
        "da fala; a fala foi aparada dessa palavra para o contador entrar. Para a contagem voltar, devolva o item que falta")
    return edl2


def linhas_do_titulo(linhas: list, teto: int = 4, larga: int = 13) -> list[str]:
    """O título em até `teto` linhas curtas, cada linha comprida partida no meio: numa linha só, uma pergunta de 19 letras saía com letra de
    62 px. A quebra nunca deixa artigo ou preposição sozinha nem pendurada no fim da linha."""
    out = [" ".join(str(x).split()) for x in linhas or [] if str(x).strip()]
    fraca = lambda w: norm(w.strip("*.,!?")) in (Resolvedor.LIGACAO | {"com", "sem", "por", "que", "se"}) - {"e", "so"}      # noqa: E731
    while len(out) < teto:
        cand = []
        for i, ln in enumerate(out):
            ps = ln.split()
            ops = [(max(len(" ".join(ps[:k])), len(" ".join(ps[k:]))), k) for k in range(1, len(ps)) if not fraca(ps[k - 1]) and not all(fraca(w) for w in ps[k:])
                   and " ".join(ps[:k]).count("*") % 2 == 0]
            if len(ln) > larga and ops:
                cand.append((len(ln), i, min(ops)[1]))
        if not cand:
            break
        _, i, k = max(cand)
        ps = out[i].split()
        out[i:i + 1] = [" ".join(ps[:k]), " ".join(ps[k:])]
    return out


def com_destaque(linhas: list[str]) -> list[str]:
    """A palavra que carrega o título em cor (o `*` do kit): a da pergunta, senão a mais comprida. Título que a direção já marcou fica."""
    if not linhas or any("*" in x for x in linhas):
        return linhas
    soltas = [(i, k, w) for i, ln in enumerate(linhas) for k, w in enumerate(ln.split())]
    i, k, w = max(soltas, key=lambda x: (x[2].endswith("?"), len(norm(x[2]))))
    ps = linhas[i].split()
    ps[k] = f"*{w}*"
    return [*linhas[:i], " ".join(ps), *linhas[i + 1:]] if len(soltas) > 1 else linhas


def _regua_titulo() -> str:
    from motor.etapas.montagem import efeitos as _EF
    return _EF.REGUA_TITULO
