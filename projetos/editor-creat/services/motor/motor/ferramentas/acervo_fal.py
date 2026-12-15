"""Metade gerada do acervo (onda 2, 15/12): trilhas instrumentais no Lyria 3 Pro pela fal, com preço conferido antes.

Por quê: a outra metade do acervo sai por código (`acervo_compor.py`), que não faz instrumento acústico de verdade (cavaquinho,
sanfona, guitarra, orquestra, coro). O Lyria 3 Pro faz, a US$ 0,08 a faixa (preço da fal conferido em 15/12 em
/v1/models/pricing), e a fal tem autorização permanente do dono (03/12) com preço conferido antes e gasto registrado.

Regras desta ferramenta:
- confere o preço do modelo na fal ANTES de gerar (`/v1/models/pricing?endpoint_id=`) e para se mudou para mais que o esperado;
- consulta o saldo (`/v1/account/billing?expand=credits`) e anota no livro de gastos;
- teto por rodada (`--teto`, padrão US$ 6): nada é pedido se o total previsto mais o já gasto no livro passar do teto;
- cada faixa gerada é anotada em `docs/gastos-acervo-2026-12-15.md` (modelo, preço, pedido, id da fal);
- o áudio vai para a pasta de brutos (fora do git); a fal apaga os arquivos dela, então baixa na mesma rodada.

Licença (lida em 15/12; registrada na ficha de cada faixa):
- a fal marca o modelo `fal-ai/lyria3/pro` como `license_type: commercial` (catálogo /v1/models);
- termos da fal (fal.ai/terms, seção de AI Features): o cliente pode usar o Output Content de forma lícita; a saída pode não
  ser única (outro usuário pode receber igual ou parecida) e a fal não garante que não infrinja direito de terceiros;
- o Google não reivindica a faixa gerada; toda saída leva marca d'água SynthID.
Por isso o acervo marca estas faixas como `gerada_ia` e a ficha diz «sem exclusividade».

Uso (a chave vem de FAL_KEY; nesta máquina o proxy injeta a chave):
    python -m motor.ferramentas.acervo_fal --saida /tmp/claude-0/acervo/musica/bruto/fal --livro ../../docs/gastos-acervo-2026-12-15.md
    python -m motor.ferramentas.acervo_fal ... --so pista-acesa --orcar     # só mostra a conta, não gera
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

MODELO = "fal-ai/lyria3/pro"
PRECO_ESPERADO = 0.08
FILA = "https://queue.fal.run"
API = "https://api.fal.ai/v1"
TERMOS = "https://fal.ai/terms"

# (id, título, clima canônico, bpm, energia 1..5, estilo em inglês, instrumentos em pt para a ficha)
PEDIDOS = [
    ("pista-acesa", "Pista Acesa", "energetico", 128, 5, "festival big-room electronic dance track, huge supersaw drop, punchy four-on-the-floor kick, bright plucks",
     ["sintetizadores", "bumbo reto", "palmas"]),
    ("treino-pesado", "Treino Pesado", "energetico", 140, 5, "hybrid rock-electronic workout anthem, distorted power-chord guitars, driving live drums, gritty synth bass",
     ["guitarra distorcida", "bateria", "baixo sintetizado"]),
    ("estrada-aberta", "Estrada Aberta", "energetico", 150, 4, "energetic indie rock road-trip track, jangly electric guitars, fast driving drums, bass guitar, open and free",
     ["guitarras", "bateria", "baixo"]),
    ("maos-que-constroem", "Mãos que Constroem", "emocional", 70, 2, "intimate emotional solo piano that grows into warm cello and string ensemble, hopeful and human",
     ["piano", "violoncelo", "cordas"]),
    ("cartas-da-familia", "Cartas da Família", "emocional", 84, 3, "warm acoustic fingerpicked guitar with soft felt piano and light strings, tender family memories feeling",
     ["violão dedilhado", "piano", "cordas"]),
    ("futuro-claro", "Futuro Claro", "corporativo", 110, 3, "uplifting modern corporate track, bright piano chords, marimba plucks, light claps and kick, optimistic",
     ["piano", "marimba", "palmas", "bateria leve"]),
    ("vidro-e-luz", "Vidro e Luz", "corporativo", 118, 3, "elegant premium minimal deep house, smooth round bass, soft chords, refined and luxurious",
     ["baixo redondo", "acordes suaves", "bateria eletrônica"]),
    ("feira-de-sabado", "Feira de Sábado", "varejo", 120, 4, "cheerful upbeat acoustic pop for a supermarket ad, ukulele strums, handclaps, glockenspiel, whistled melody",
     ["ukulele", "palmas", "glockenspiel", "assovio"]),
    ("preco-bom", "Preço Bom", "varejo", 116, 4, "fun energetic pop-funk for a retail sale ad, tight brass section hits, slap bass, funky guitar, claps",
     ["metais", "baixo slap", "guitarra funk", "palmas"]),
    ("contagem-regressiva", "Contagem Regressiva", "varejo", 126, 5, "hype promotional countdown track, punchy electro-pop beat, stabbing synth brass, risers before each hit",
     ["sintetizadores", "bateria eletrônica", "metais sintetizados"]),
    ("grande-abertura", "Grande Abertura", "cinematografico", 90, 4, "epic orchestral trailer music, choir pads, taiko drums, soaring brass and strings, heroic",
     ["orquestra", "coro", "taikos", "metais"]),
    ("segredo-revelado", "Segredo Revelado", "cinematografico", 100, 4, "suspenseful pulsing strings and ticking percussion that resolve into a triumphant reveal",
     ["cordas em pulso", "percussão", "metais"]),
    ("sala-de-edicao", "Sala de Edição", "lofi", 80, 2, "lofi hip hop, dusty swung drums, jazzy Rhodes chords, warm upright bass, vinyl crackle",
     ["Rhodes", "bateria empoeirada", "contrabaixo", "vinil"]),
    ("chuva-na-janela", "Chuva na Janela", "lofi", 72, 2, "mellow chillhop, soft nylon guitar, mellow keys, brushed drums, cozy and calm",
     ["violão de nylon", "teclado suave", "bateria de vassourinha"]),
    ("esquina-808", "Esquina 808", "urbano", 142, 4, "dark Brazilian trap beat, deep gliding 808, rolling hi-hats, haunting bell melody, confident",
     ["808", "chimbal em rolagem", "sino"]),
    ("drill-da-cidade", "Drill da Cidade", "urbano", 142, 4, "UK drill style instrumental, sliding 808 bass, syncopated hi-hats, dark piano melody",
     ["808 deslizante", "chimbal", "piano escuro"]),
    ("pagode-de-mesa", "Pagode de Mesa", "tropical", 96, 4, "Brazilian pagode samba, cavaquinho, pandeiro, tantan, surdo, banjo, festive roda de samba",
     ["cavaquinho", "pandeiro", "tantã", "surdo", "banjo"]),
    ("forro-pe-de-serra", "Forró Pé de Serra", "tropical", 125, 4, "traditional Brazilian forro, accordion melody, zabumba, triangle, joyful northeastern dance",
     ["sanfona", "zabumba", "triângulo"]),
    ("axe-verao", "Axé Verão", "tropical", 130, 5, "Brazilian axe summer carnival, samba-reggae drums, bright brass, electric guitar, party energy",
     ["percussão de samba-reggae", "metais", "guitarra"]),
    ("baile-de-vitrine", "Baile de Vitrine", "tropical", 130, 5, "Brazilian funk carioca instrumental, tamborzao percussion, heavy bass, catchy synth hook",
     ["tamborzão", "baixo pesado", "sintetizador"]),
]


def _mmss(t: int) -> str:
    return f"{t // 60}:{t % 60:02d}"


def montar_pedido(estilo: str, bpm: int, dur: int = 75) -> str:
    """Pedido com forma explícita (o Lyria 3 Pro lê [mm:ss - mm:ss] e Intensity n/10, guia do Google lido em 01/12)."""
    partes = [(0.0, 0.10, "intro, sparse", 3), (0.10, 0.36, "verse, groove settles in", 5), (0.36, 0.44, "build-up with riser", 7),
              (0.44, 0.66, "main climax, the drop hits here", 10), (0.66, 0.74, "breakdown, breathing space", 4),
              (0.74, 0.94, "second climax", 9), (0.94, 1.0, "clean final hit with a short natural tail", 3)]
    linhas = [f"Create a {dur}-second instrumental track at {bpm} BPM for a vertical social-media video ad.",
              f"Style: {estilo}.",
              "Instrumental only, no vocals, no singing, no spoken words, no lyrics. Steady tempo, clean modern mix that leaves room for a voice-over."]
    for a, b, papel, inten in partes:
        linhas.append(f"[{_mmss(round(a * dur))} - {_mmss(round(b * dur))}] {papel}. Intensity: {inten}/10.")
    linhas.append("No fade-out loop: end on a clear final hit.")
    return "\n".join(linhas)


# ---------------------------------------------------------------- transporte
def _chave() -> str:
    return os.environ.get("FAL_KEY", "").strip() or "proxy-injected:proxy-injected"


def _req(url: str, corpo: dict | None = None, metodo: str | None = None, tempo=60) -> dict:
    dados = json.dumps(corpo).encode() if corpo is not None else None
    rq = urllib.request.Request(url, data=dados, method=metodo or ("POST" if dados else "GET"),
                                headers={"Authorization": f"Key {_chave()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(rq, timeout=tempo) as f:
        return json.loads(f.read() or b"{}")


def preco() -> dict:
    d = _req(f"{API}/models/pricing?endpoint_id={MODELO}")
    p = (d.get("prices") or [{}])[0]
    return {"preco": float(p.get("unit_price", 0)), "unidade": p.get("unit"), "moeda": p.get("currency")}


def saldo() -> float | None:
    try:
        return float(_req(f"{API}/account/billing?expand=credits")["credits"]["current_balance"])
    except Exception:  # noqa: BLE001 - saldo é informativo; a fal recusa o pedido se não houver crédito
        return None


def _baixar(url: str, destino: pathlib.Path) -> None:
    with urllib.request.urlopen(urllib.request.Request(url), timeout=180) as f:
        destino.write_bytes(f.read())


def gerar_um(pid: str, pedido: str, pasta: pathlib.Path, *, espera_max=600) -> dict:
    """Pede na fila da fal, espera, baixa. Devolve a ficha da geração (sem gravar no livro)."""
    r = _req(f"{FILA}/{MODELO}", {"prompt": pedido})
    rid = r.get("request_id")
    st_url = r.get("status_url") or f"{FILA}/{MODELO}/requests/{rid}/status"
    res_url = r.get("response_url") or f"{FILA}/{MODELO}/requests/{rid}"
    t0 = time.monotonic()
    while True:
        st = _req(st_url)
        if st.get("status") == "COMPLETED":
            break
        if time.monotonic() - t0 > espera_max:
            raise TimeoutError(f"{pid}: a fal não terminou em {espera_max} s (pedido {rid})")
        time.sleep(4)
    out = _req(res_url)
    audio = out.get("audio") or {}
    url = audio.get("url") if isinstance(audio, dict) else audio
    if not url:
        raise RuntimeError(f"{pid}: a fal respondeu sem áudio ({str(out)[:200]})")
    arq = pasta / f"{pid}.mp3"
    _baixar(url, arq)
    return {"id": pid, "arquivo": arq.name, "request_id": rid, "legenda_modelo": out.get("lyrics"), "s": round(time.monotonic() - t0, 1)}


# ---------------------------------------------------------------- livro de gastos
CABECALHO = """# Gastos do acervo de música (15/12/2026)

Frente: acervo grande e com ficha (onda 2, item crítico 6 da releitura). Teto desta frente: US$ 6,00.
Modelo: `{modelo}` na fal (autorização permanente do dono, 03/12). Preço conferido antes de gerar em
`/v1/models/pricing?endpoint_id={modelo}`.

| quando (UTC) | faixa | modelo | preço (US$) | pedido na fal | resultado |
|---|---|---|---|---|---|
"""


def livro_total(livro: pathlib.Path) -> float:
    """Soma do que o livro já registrou (coluna preço das linhas de faixa gerada ou falha cobrada)."""
    if not livro.exists():
        return 0.0
    tot = 0.0
    for ln in livro.read_text(encoding="utf-8").splitlines():
        cols = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cols) == 6 and cols[0][:2] == "20":
            try:
                tot += float(cols[3].replace(",", "."))
            except ValueError:
                pass
    return round(tot, 4)


def livro_anotar(livro: pathlib.Path, linha: list[str]) -> None:
    if not livro.exists():
        livro.parent.mkdir(parents=True, exist_ok=True)
        livro.write_text(CABECALHO.format(modelo=MODELO), encoding="utf-8")
    # a linha entra logo depois da última linha da tabela (o livro tem notas embaixo dela)
    linhas = livro.read_text(encoding="utf-8").splitlines()
    fim = max((i for i, ln in enumerate(linhas) if ln.startswith("|")), default=len(linhas) - 1)
    linhas.insert(fim + 1, "| " + " | ".join(c.replace("|", "/") for c in linha) + " |")
    livro.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gera a metade IA do acervo no Lyria 3 Pro (fal), com preço e teto.")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--livro", required=True, help="arquivo .md do livro de gastos")
    ap.add_argument("--teto", type=float, default=6.0)
    ap.add_argument("--so", default="")
    ap.add_argument("--dur", type=int, default=75)
    ap.add_argument("--orcar", action="store_true", help="só mostra preço, saldo e total previsto")
    ap.add_argument("--paralelo", type=int, default=3)
    a = ap.parse_args(argv)
    pasta = pathlib.Path(a.saida)
    pasta.mkdir(parents=True, exist_ok=True)
    livro = pathlib.Path(a.livro)
    so = {s.strip() for s in a.so.split(",") if s.strip()}
    fila = [p for p in PEDIDOS if (not so or p[0] in so) and not (pasta / f"{p[0]}.mp3").exists()]
    pr = preco()
    sd = saldo()
    ja = livro_total(livro)
    previsto = round(pr["preco"] * len(fila), 2)
    print(json.dumps({"modelo": MODELO, **pr, "saldo_fal": sd, "faixas": len(fila), "previsto_usd": previsto, "ja_gasto_usd": ja,
                      "teto_usd": a.teto}, ensure_ascii=False))
    if pr["preco"] > PRECO_ESPERADO + 1e-9 or pr["unidade"] not in ("audios", "audio", "generations"):
        raise SystemExit(f"preço mudou ({pr}); conferir antes de gerar")
    if ja + previsto > a.teto + 1e-9:
        raise SystemExit(f"passa do teto: já gasto {ja} + previsto {previsto} > {a.teto}")
    if a.orcar or not fila:
        return

    def um(p):
        pid, titulo, clima, bpm, energia, estilo, instrumentos = p
        pedido = montar_pedido(estilo, bpm, a.dur)
        quando = time.strftime("%Y-%m-%d %H:%M", time.gmtime())
        try:
            g = gerar_um(pid, pedido, pasta)
        except urllib.error.HTTPError as e:
            corpo = e.read().decode(errors="replace")[:160].replace("|", "/").replace("\n", " ")
            livro_anotar(livro, [quando, pid, MODELO, "0.00", "-", f"recusado HTTP {e.code} (não cobra): {corpo}"])
            return {"id": pid, "erro": f"HTTP {e.code}: {corpo}"}
        except Exception as e:  # noqa: BLE001 - uma faixa que falha não derruba as outras
            livro_anotar(livro, [quando, pid, MODELO, f"{pr['preco']:.2f}", "-", f"falhou depois de pedir (conferir cobrança): {str(e)[:120]}"])
            return {"id": pid, "erro": str(e)}
        ficha = {**g, "titulo": titulo, "clima": clima, "bpm_alvo": bpm, "energia_alvo": energia, "prompt": pedido, "instrumentos": instrumentos,
                 "descricao": estilo, "modelo": MODELO, "custo_usd": pr["preco"], "gerada_em": quando,
                 "origem": f"gerada por IA: Google Lyria 3 Pro pela fal ({MODELO})",
                 "licenca": {"tipo": "gerada_ia", "fonte": f"Google Lyria 3 Pro via fal.ai ({MODELO})", "autor": "gerada por IA para a creat.MTT",
                             "termos_url": TERMOS, "uso_comercial": True,
                             "atribuicao": "Sem atribuição exigida. fal: license_type commercial; saída sem exclusividade (outro "
                                           "usuário pode receber parecida) e sem garantia contra direito de terceiros; SynthID do Google."}}
        (pasta / f"{pid}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf-8")
        livro_anotar(livro, [quando, pid, MODELO, f"{pr['preco']:.2f}", str(g.get("request_id")), f"ok, {g['s']} s"])
        return {"id": pid, "ok": True}

    with ThreadPoolExecutor(max_workers=max(1, a.paralelo)) as ex:
        for r in ex.map(um, fila):
            print(json.dumps(r, ensure_ascii=False))
    print(json.dumps({"gasto_total_livro_usd": livro_total(livro), "saldo_fal_depois": saldo()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
