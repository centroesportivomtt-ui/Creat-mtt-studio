"""legenda_contraste (aviso, não bloqueia): a letra da legenda lê em cena clara e em close de rosto (skill direcao-ultra-criativa).

Como mede, numa amostra das legendas (até 24 instantes, de 0,5 em 0,5 s no mínimo, só onde há legenda e o PNG do overlay existe):
1. A letra: o alfa > 200 do PNG do overlay naquele quadro (o mesmo quadro que zona_segura e legenda_sobre_rosto leem). Com outra
   camada de texto no ar (chip, gancho), só a faixa de altura da legenda (legendas.y ± 12% da tela).
2. As cores da letra: o miolo dos traços (distância à borda do traço no terço de cima) separado por cor; cada cor com >= 10% do
   miolo é uma "tinta" (a palavra-chave em âmbar conta à parte do branco).
3. O fundo imediato de cada tinta: o anel de 1 a 4 px em volta dela, lido NO QUADRO FINAL (o que a pessoa vê: contorno, sombra,
   véu e a cena). Contorno escuro da própria letra conta a favor, como conta para quem lê.
4. Contraste no padrão WCAG 2.x: (L1 + 0,05) / (L2 + 0,05), L = luminância relativa sRGB da mediana da tinta (no PNG, com alfa
   > 200 é a cor que vai à tela) e da mediana do anel (no quadro final).
   A amostra vale o pior contraste entre as tintas.
Mínimo 4,5:1 (16/12, onda 7, regra do dono: a legenda lê em TODO quadro; era 3:1, o AA de texto grande). Abaixo disso: aviso
com o instante e a palavra.

16/12 (onda 7), o que a régua mediu no Super Kal v9 (13 de 24 abaixo de 3:1), conferido renderizando o kit sobre os quadros reais:
- o defeito é real: a palavra FALADA ganha a cor do destaque (vermelho #E5231B) e saía sem contorno (o contorno medido pelo motor
  só entrava na chave). Vermelho sobre camisa azul-clara ou branca não passa de ~2,3:1 no lado sem sombra; corrigido na raiz no
  kit (destaque.js, cssLeitura: todo modelo de legenda leva contorno de leitura);
- o NÚMERO (1,1 a 1,3:1) é a mediana de um anel que mistura a sombra escura e a cena clara: uma cor que não existe em volta da
  letra. O veredito não muda (os dois lados ficam abaixo de 4,5:1), por isso a mediana fica;
- com contorno opaco, o primeiro pixel em volta da tinta é a mistura da letra com o contorno (antisserrilhado, alfa 255) e puxava
  a mediana: agora sai do anel quando o contorno tem 2 px ou mais (ver contraste_no_quadro);
- 9,2 s e 20,2 s não eram a legenda: era o palavra_tela (o mesmo texto em letra gigante, na faixa da legenda). Continua medido
  (texto na tela tem de ler), mas o aviso diz qual camada estava junto.
"""
from __future__ import annotations

import os

import numpy as np

# 15/12 (onda 3): só avisa até a calibragem no gabarito. Para segurar a entrega, troque BLOQUEIO_LIGADO para True (o conserto
# rápido já troca a cor da palavra-chave pelo fundo medido e liga o contorno quando o contrato da legenda tiver o campo:
# conserto_local.ajustar_contraste). Calibrado em 15/12 nos casos reais (Super Kal v1, v2, v5; A LINHA v19): 4 de 4 quadros de
# evidência têm a palavra-chave vermelha sobre fundo claro (camisa bege, fachada rosa) com 1,2 a 1,4:1 medidos, a razão é real;
# no olho, 3 dos 4 ainda se leem pelo tamanho (330 px, sombra dura). A régua mede certo; o limite de 3:1 para a chave gigante
# ainda não foi calibrado contra "ilegível de verdade", por isso não liga o bloqueio.
BLOQUEIO_LIGADO = False
ID, BLOQUEIA = "legenda_contraste", BLOQUEIO_LIGADO   # 19/12: segura só abaixo de MINIMO_BLOQUEIO (bloqueia no resultado)
MINIMO = 4.5
# 19/12 (prova 11, diretor de produção: "o 2,0:1 tem que BARRAR e ir para o conserto grátis"): abaixo de 3:1 a legenda segura
# a entrega (o conserto engrossa, contorna, troca a cor da chave ou sai do chip); entre 3 e 4,5:1 continua aviso.
MINIMO_BLOQUEIO = 3.0
AMOSTRAS = 24
PASSO_MIN = 0.5
MODELOS_LEGENDA = {"legenda", "legenda_cinetica", "legenda_cinema", "legenda_revelada", "legenda_adesivo", "legenda_letra"}


def luminancia(bgr) -> float:
    """Luminância relativa WCAG de uma cor BGR 0-255."""
    c = np.asarray(bgr, np.float64)[::-1] / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])


def razao(a, b) -> float:
    la, lb = luminancia(a), luminancia(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def contraste_no_quadro(ov: np.ndarray, q: np.ndarray, faixa: tuple[int, int] | None = None) -> dict | None:
    """Pior contraste letra x fundo imediato. ov = PNG BGRA do overlay, q = quadro final BGR do mesmo instante.
    None quando não há letra suficiente para medir."""
    import cv2
    a = ov[:, :, 3]
    G = a > 200
    if faixa is not None:
        z = np.zeros_like(G)
        z[max(0, faixa[0]):faixa[1]] = True
        G &= z
    if G.sum() < 300:
        return None
    ys, xs = np.flatnonzero(G.any(1)), np.flatnonzero(G.any(0))       # só a caixa da letra (+ folga do anel): 10x menos conta
    y0, y1 = max(0, ys[0] - 12), min(G.shape[0], ys[-1] + 13)
    x0, x1 = max(0, xs[0] - 12), min(G.shape[1], xs[-1] + 13)
    G, a, ov, q = G[y0:y1, x0:x1], a[y0:y1, x0:x1], ov[y0:y1, x0:x1], q[y0:y1, x0:x1]
    dist = cv2.distanceTransform(G.astype(np.uint8), cv2.DIST_L2, 3)
    corte = max(1.0, float(np.percentile(dist[G], 67)))
    D = G & (dist >= corte)
    if D.sum() < 60:
        return None
    cores = ov[:, :, :3].astype(np.int16)
    quant = (cores[D] // 48).astype(np.int32)
    chave = quant[:, 0] * 10000 + quant[:, 1] * 100 + quant[:, 2]
    vals, cont = np.unique(chave, return_counts=True)
    tintas = []
    for v, n in zip(vals, cont):
        if n < 0.10 * D.sum():
            continue
        cor = np.median(cores[D][chave == v], axis=0)
        # 30/12: a mesma cor partida em duas faixas da quantização é uma tinta só (as duas passavam uma por contorno da outra)
        if not any(np.abs(cor - x).max() <= 40 for x in tintas):
            tintas.append(cor)
    if not tintas:
        return None
    perto = [(np.abs(cores - cor).max(2) <= 40) & G for cor in tintas]
    perto = sem_contornos(perto, G)
    todas = np.zeros_like(G)
    for m in perto:
        todas |= m
    k9 = np.ones((9, 9), np.uint8)
    k3 = np.ones((3, 3), np.uint8)
    borda_aa = (a > 0) & (a <= 200)                       # antisserrilhado da própria letra: nem letra nem fundo
    opaco = a > 200
    pior = None
    kp = np.ones((5, PALAVRA_PX), np.uint8)
    for cor, F0 in zip(tintas, perto):
        if F0.sum() < 150:
            continue
        # 16/12 (fecho da onda 7; revisão: "a mediana da tinta branca fica dominada pelas outras palavras"): a régua mede PALAVRA
        # a palavra (as letras da mesma tinta a até PALAVRA_PX na horizontal são uma palavra) e a amostra vale a pior. Antes, uma
        # tinta = um anel só: a chave branca com contorno branco (ilegível, 1,54:1 isolada) sumia na mediana das outras palavras
        # brancas de contorno preto e o quadro dava 8,13:1.
        n_p, lab = cv2.connectedComponents((cv2.dilate(F0.astype(np.uint8), kp) > 0).astype(np.uint8))
        for g in range(1, n_p):
            F = F0 & (lab == g)
            if F.sum() < 150:
                continue
            anel = (cv2.dilate(F.astype(np.uint8), k9) > 0) & ~todas & ~(borda_aa & (np.abs(cores - cor).max(2) <= 40))
            # 16/12 (onda 7): com contorno OPACO de 2 px ou mais, o primeiro pixel em volta da tinta é a mistura da própria letra com
            # o próprio contorno (antisserrilhado entre duas tintas do overlay, alfa 255), não o fundo. Prova (kit renderizado sobre
            # os quadros reais da v9, contorno preto de 3 px): esse pixel puxava a mediana do anel do vermelho com contorno para
            # (26, 8, 7) e dava 4,24:1 onde o contorno é preto puro (6, 1, 1: 4,53:1). Contorno de 1 px continua contando inteiro.
            f1 = (cv2.dilate(F.astype(np.uint8), k3) > 0) & ~F
            f2 = (cv2.dilate(f1.astype(np.uint8), k3) > 0) & ~f1 & ~F
            if f1.any() and (opaco[f1].mean() > 0.9) and (opaco[f2].mean() > 0.9 if f2.any() else False):
                anel &= ~f1
            if anel.sum() < 100:
                continue
            letra = np.median(ov[:, :, :3][F], axis=0)       # a tinta desenhada (o quadro final pode estar a 1 quadro do PNG)
            fundo = np.median(q[anel], axis=0)
            r = razao(letra, fundo)
            if pior is None or r < pior["razao"]:
                pior = {"razao": round(r, 2), "letra": [int(x) for x in letra[::-1]], "fundo": [int(x) for x in fundo[::-1]]}
    return pior


# 16/12 (fecho da onda 7): o contorno de leitura CLARO (cor escura de marca com contorno branco, destaque.contornoPara) é tinta
# opaca branca em volta da letra. A régua o contava como LETRA branca e media o anel dele contra a cena clara: kit renderizado
# com a chave #1A1A40 de contorno branco sobre camisa clara deu 2,04:1 na "tinta branca" (o traço), com a letra lendo a ~15:1
# contra o próprio contorno. Componente de uma tinta que está inteira colada em OUTRA tinta (>= 90% dos pixels a até
# CONTORNO_PX dela) é o contorno dela: sai das tintas medidas e vira o fundo imediato da letra que ele envolve.
CONTORNO_PX = 12
PALAVRA_PX = 31          # letras da mesma tinta a até ~30 px na horizontal são a mesma palavra (o vão entre palavras é maior)


def _outras_letras(resto: np.ndarray, cercada) -> np.ndarray:
    """As letras de cor que não é tinta medida (a palavra curta: «A» branco ao lado de «SÁBADO» amarelo, menos de 10% do miolo). Não são
    medidas, mas dizem de quem é o contorno em volta delas: sem elas ele ficava órfão e era medido como letra. Só o que tem corpo (não o
    antisserrilhado) e está cercado de tinta."""
    import cv2
    n, lab, st, _ = cv2.connectedComponentsWithStats(resto.astype(np.uint8))
    fica = np.zeros_like(resto)
    for k in range(1, n):
        if st[k, cv2.CC_STAT_AREA] < 150:
            continue
        comp = lab == k
        if cv2.erode(comp.astype(np.uint8), np.ones((3, 3), np.uint8)).sum() >= 60 and cercada(comp):
            fica |= comp
    return fica


def sem_contornos(perto: list, opaco: np.ndarray | None = None) -> list:
    """As máscaras de cada tinta sem os componentes que são contorno de outra tinta (ver o bloco acima).
    23/12 (a letra do filme, contorno de 9 a 10 px): com contorno grosso as duas tintas estão a menos de 12 px uma da outra, cada uma passava
    por contorno da outra e as duas saíam da conta (nada medido, ou o contorno medido contra a cena). Quem está cercado de tinta a 3 e 4 px de
    distância é a letra; o contorno tem a cena do lado de fora."""
    import cv2
    if not perto:
        return perto
    medidas, todas = len(perto), np.any(perto, axis=0)

    def cercada(comp) -> bool:
        c = comp.astype(np.uint8)
        anel = (cv2.dilate(c, np.ones((9, 9), np.uint8)) > 0) & ~(cv2.dilate(c, np.ones((5, 5), np.uint8)) > 0)
        return bool(anel.any()) and float(todas[anel].mean()) >= 0.9
    if opaco is not None:
        outras = _outras_letras(opaco & ~todas, cercada)
        if outras.any():
            perto = [*perto, outras]
    if len(perto) < 2:
        return perto
    dist = [cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 3) for m in perto]
    out, dentro, letras = [], [], []
    for i, m in enumerate(perto):
        n, lab = cv2.connectedComponents(m.astype(np.uint8))
        limpo, ilhas, cheias = m.copy(), [], []
        for k in range(1, n):
            comp = lab == k
            ilha = cercada(comp)
            if ilha:
                cheias.append(comp)
            if not any(j != i and float((dist[j][comp] <= CONTORNO_PX).mean()) >= 0.9 and perto[j].sum() >= 0.2 * comp.sum()
                       for j in range(len(perto))):
                continue
            if ilha:
                ilhas.append(comp)
            else:
                limpo &= ~comp
        out.append(limpo)
        dentro.append(ilhas)
        letras.append(cheias)                    # a letra grossa tem o miolo a mais de CONTORNO_PX do contorno: entra pelo cerco
    # 30/12 (prova real: legenda nítida em 19 dos 85 estilos do acervo media 1,1 a 3,9:1 e segurava o filme): o olho do A, do O e do D
    # tem a tinta do contorno e está cercado de letra por todos os lados; passava por letra e era medido contra a cena. Ele é contorno
    # quando a letra em volta dele está cercada e leva, por fora, o contorno já reconhecido da mesma tinta
    limpas = [m.copy() for m in out]
    for i, ilhas in enumerate(dentro):
        contorno = perto[i] & ~out[i]
        if not ilhas or not contorno.any():
            continue
        com_contorno = np.zeros_like(contorno)
        for j, cheias in enumerate(letras):
            for letra in cheias if j != i else ():
                c = letra.astype(np.uint8)
                volta = (cv2.dilate(c, np.ones((9, 9), np.uint8)) > 0) & ~letra
                if float(contorno[volta].mean()) >= 0.3:
                    com_contorno |= letra
        if not com_contorno.any():
            continue
        longe = cv2.distanceTransform((~com_contorno).astype(np.uint8), cv2.DIST_L2, 3)
        for ilha in ilhas:
            if float((longe[ilha] <= CONTORNO_PX).mean()) >= 0.9:
                limpas[i] &= ~ilha
    return limpas[:medidas]


# 21/12 (açougue do Super Kal, v8 e v9: «O tempero aqui é o» deu 2,0 e 2,9:1 com a chave lendo a 16:1 no próprio contorno). Provado
# renderizando a legenda real no kit: no quadro da amostra o overlay tem a chave com contorno preto (16,39:1). A amostra caiu no
# 1º quadro da página (palavra de 60 ms + a chave entrando em escala 1,18 -> 1) e o quadro FINAL lido pode estar a 1 quadro do PNG:
# a letra vinha de um quadro e o «fundo» do vizinho, que ainda não tinha a legenda (a cena crua) ou a tinha em outro tamanho.
# A régua mede a leitura com a legenda PARADA: a amostra anda até o 1º quadro em que o overlay é igual ao anterior e ao seguinte.
REGUA = "2026-12-30-olho-da-letra-e-painel"
BORDA_QUADROS = 2         # a camada pode aparecer ou sumir até 2 quadros fora do que o EDL diz (arredondamento do desenho)
PARADO_MAX = 8            # quadros que a amostra pode andar (0,27 s a 30 qps: o soco da chave dura 0,12 a 0,17 s)
PARADO_TOL = 0.01         # fração da letra que pode mudar entre quadros vizinhos (antisserrilhado)


def quadro_parado(d: str, n: int) -> int:
    """O 1º quadro >= n (até PARADO_MAX adiante) em que a máscara da letra do overlay é igual à do quadro anterior e à do seguinte.
    Sem vizinho para comparar, ou sem quadro parado no alcance, devolve `n` (mede como antes)."""
    import cv2
    cache: dict[int, np.ndarray | None] = {}

    def mascara(k: int):
        if k not in cache:
            p = os.path.join(d, f"quadro_{k:05d}.png")
            ov = cv2.imread(p, cv2.IMREAD_UNCHANGED) if k >= 0 and os.path.exists(p) else None
            cache[k] = (ov[:, :, 3] > 200) if ov is not None and ov.ndim == 3 and ov.shape[2] == 4 else None
        return cache[k]
    for k in range(n, n + PARADO_MAX + 1):
        m = mascara(k)
        if m is None:
            break
        tam = int(m.sum())
        if tam < 300:
            continue                                   # ainda sem letra: a página está nascendo
        a, b = mascara(k - 1), mascara(k + 1)
        if a is None or b is None:
            break
        if int((m ^ a).sum()) <= PARADO_TOL * tam and int((m ^ b).sum()) <= PARADO_TOL * tam:
            return k
    return n


def _amostra(c, leg) -> list[float]:
    ts, ult = [], -1e9
    for w in leg:
        t = (float(w[0]) + float(w[1])) / 2
        if t - ult >= PASSO_MIN:
            ts.append(t)
            ult = t
    if len(ts) > AMOSTRAS:
        ts = [ts[int(i * len(ts) / AMOSTRAS)] for i in range(AMOSTRAS)]
    return ts


def _outras(c, t) -> list[str]:
    """Os modelos de texto que não são legenda no ar no instante t (o aviso diz que a letra medida pode ser deles)."""
    return sorted({str(m.get("modelo")) for m in c.edl.get("motion") or []
                   if float(m["de"]) <= t < float(m["ate"]) and m.get("modelo") not in MODELOS_LEGENDA and m.get("modelo") != PAINEL})


PAINEL = "quadro_pedido"
PAINEL_FOLGA = 16         # px em volta da caixa do painel (sombra e o pulo da entrada)


def sem_paineis(c, t, ov: np.ndarray) -> np.ndarray:
    """O overlay sem o painel do elemento que o dono pediu. 30/12 (prova real): o painel tem fundo próprio e a legenda nunca passa por
    cima dele (rostos.encaixar), mas ele cabe na faixa da legenda: os ícones amarelos do calendário e do coração eram medidos como letra
    (1,0 e 1,4:1) e três tentativas pararam com a legenda nítida."""
    from motor.etapas.montagem.texto_caixas import caixa_quadro
    borda = BORDA_QUADROS / float(getattr(c, "FPS", 30) or 30)
    for m in c.edl.get("motion") or []:
        if m.get("modelo") != PAINEL or not float(m["de"]) - borda <= t < float(m["ate"]) + borda:
            continue
        x0, y0, x1, y1 = caixa_quadro(m.get("props") or {}, c.W, c.H)
        ov = ov.copy()
        ov[max(0, int(y0) - PAINEL_FOLGA):int(y1) + PAINEL_FOLGA, max(0, int(x0) - PAINEL_FOLGA):int(x1) + PAINEL_FOLGA] = 0
    return ov


def _faixa(c, t) -> tuple[int, int] | None:
    """Faixa de altura da legenda quando há outra camada de texto no ar; None = o quadro inteiro é legenda."""
    from motor.etapas.qa.zona_segura import TELA_CHEIA
    ativos = [m for m in c.edl.get("motion") or [] if float(m["de"]) <= t < float(m["ate"])]
    # 21/12 (Super Kal do açougue): com palavra grande na tela a legenda não é desenhada (overlay.COBRE_LEGENDA). A régua media a
    # letra da palavra como se fosse a legenda (1,1:1) e o editor parava perguntando ao dono por um defeito que não existia
    from motor.etapas.montagem.overlay import COBRE_LEGENDA
    # 23/12: no quadro em que ela entra (47,467 s com `de` 47,48) a palavra grande já está desenhada e ainda não contava: a régua media a
    # palavra branca contra a amarela dela mesma (1,7:1) e o filme inteiro ficava segurado por um defeito que não existia
    borda = BORDA_QUADROS / float(getattr(c, "FPS", 30) or 30)
    vizinhos = [m for m in c.edl.get("motion") or [] if float(m["de"]) - borda <= t < float(m["ate"]) + borda]
    if any(m.get("modelo") in TELA_CHEIA or m.get("modelo") in COBRE_LEGENDA for m in vizinhos):
        return (-1, -1)
    outros = [m for m in ativos if m.get("modelo") not in MODELOS_LEGENDA and m.get("modelo") != PAINEL]
    if not outros:
        return None
    leg = c.edl.get("legendas") or {}
    if not leg.get("palavras"):
        return (-1, -1)                                   # legenda de camada (revelada) com outro texto junto: não separa
    y = float(leg.get("y", 0.62))
    for a, b, yy in leg.get("y_trechos") or []:
        if float(a) <= t < float(b):
            y = float(yy)
    return int((y - 0.12) * c.H), int((y + 0.12) * c.H)


def _texto(leg, t) -> str:
    return " ".join(str(w[2]) for w in leg if float(w[0]) - 0.6 <= t <= float(w[1]) + 0.6)[:60]


def checar(c):
    import cv2
    leg = c.palavras_legenda()
    if not leg:
        return {"ok": True, "detalhe": "filme sem legenda: não se aplica"}
    d = getattr(c, "overlay_dir", None)
    if not d or not os.path.isdir(d):
        return {"ok": True, "detalhe": "sem o overlay da legenda para medir o contraste (não medido)"}
    pedidos = []
    for t in _amostra(c, leg):
        n = quadro_parado(d, round(t * c.FPS))
        p = os.path.join(d, f"quadro_{n:05d}.png")
        fx = _faixa(c, n / c.FPS)
        if os.path.exists(p) and fx != (-1, -1):
            pedidos.append((n / c.FPS, p, fx))
    if not pedidos:
        return {"ok": True, "detalhe": "nenhum quadro de legenda medível (só com tela cheia por cima): não medido"}
    from motor.etapas.qa import LoteDivergiu

    def quadros(ts):
        if hasattr(c, "quadros_em"):
            try:
                return list(c.quadros_em(ts))
            except LoteDivergiu:
                pass
        return [(t, c.quadro(t)) for t in ts]

    medidas = []
    for (t, q), (_, p, fx) in zip(quadros([t for t, _, _ in pedidos]), pedidos):
        ov = cv2.imread(p, cv2.IMREAD_UNCHANGED)
        if q is None or ov is None or ov.ndim != 3 or ov.shape[2] != 4 or ov.shape[:2] != q.shape[:2]:
            continue
        m = contraste_no_quadro(sem_paineis(c, t, ov), q, fx)
        if m is not None:
            outras = _outras(c, t) if fx is not None else []
            medidas.append({"t": round(t, 2), **m, "texto": _texto(leg, t), **({"junto": outras} if outras else {})})
    if not medidas:
        return {"ok": True, "detalhe": "não achei letra de legenda nos quadros amostrados (não medido)"}
    baixas = [m for m in medidas if m["razao"] < MINIMO]
    pior = min(medidas, key=lambda m: m["razao"])
    val = {"amostras": len(medidas), "minimo": MINIMO, "pior": pior, "baixas": baixas[:10]}
    if not baixas:
        return {"ok": True, "valor": val,
                "detalhe": f"{len(medidas)} legenda(s) medida(s), contraste mínimo {_br(pior['razao'])}:1 (pede {_br(MINIMO)}:1)"}
    evid = []
    q = c.quadro(pior["t"])
    if q is not None:
        evid.append(c.salvar_quadro(q, f"contraste_{pior['t']:.1f}.jpg"))
    lista = ", ".join(f"{str(round(m['t'], 1)).replace('.', ',')} s «{m['texto'][:24]}» {_br(m['razao'])}:1"
                      + (f" (com {'/'.join(m['junto'])} na faixa)" if m.get("junto") else "") for m in baixas[:4])
    return {"ok": False, "valor": val, "evidencia": evid, "bloqueia": pior["razao"] < MINIMO_BLOQUEIO,
            "detalhe": f"legenda com pouco contraste em {len(baixas)} de {len(medidas)} amostra(s) (pede {_br(MINIMO)}:1): {lista}"}


def _br(x: float) -> str:
    """Uma casa, para baixo (2,95:1 aparece 2,9:1, nunca 3,0:1 reprovando)."""
    import math
    return f"{math.floor(x * 10 + 1e-9) / 10:.1f}".replace(".", ",")
