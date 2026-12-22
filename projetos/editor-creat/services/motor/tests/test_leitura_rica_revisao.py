"""Correções da revisão de 22/12 na leitura rica: lugar reservado para o b-roll, resposta cortada (HTTP simulado) aproveitada e no livro,
AUGE sem testemunha possível, altura da voz na releitura da visão, poda dos momentos, proxies em lotes e o ponto do produto."""
import copy
import io
import json
import pathlib

import leitura_exemplo as EX
import numpy as np
import pytest
import soundfile as sf
import validar
from b_sintetico import analise
from test_leitura_rica import MEDIA, NORMAL, SR, projeto, voz

from motor import banco, config
from motor.cerebro import gemini_vertex as G
from motor.cerebro.orcamento import estimar_tokens
from motor.etapas import catalogo
from motor.etapas import leitura_fala as LF
from motor.provedores import visao_rica as R
from motor.provedores import visao_vertex as VV


# ================================================================ 1. o b-roll por palavra tem lugar garantido
SECAO = ("### B-roll disponível (imagem real do material para a palavra: clipe, trecho no tempo do clipe e nota 0-1)\n"
         + "\n".join(f'- "palavra{i:02d}": ' + "; ".join(f"C{j:02d} {i + j}.5-{i + j + 3}.5 s (nota 0.8{j})" for j in (1, 7, 19)) for i in range(12)))


@pytest.fixture()
def etapa(tmp_path, dados, monkeypatch):
    """A etapa `catalogo` de verdade, com 25 clipes de leitura rica; só o ouvido fino e a busca por imagem (modelos) são trocados."""
    from motor.etapas import Contexto, broll_busca
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    arm, con = armazenamento_de(cfg), banco.conectar(cfg.banco)
    con.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES ('p_t','t','dirigindo','a','a','{}')")
    for i in range(25):
        a = projeto(tmp_path, aid=f"a{i:03d}")
        arm.gravar_json(f"derivados/p_t/a{i:03d}/analise.json", a)
    arm.gravar_json("projetos/p_t/pedido.json", {"versao": "1", "projeto": "p_t", "texto": "reel do açougue"})
    monkeypatch.setattr(catalogo, "_ouvido_fino", lambda *a: None)
    monkeypatch.setattr(catalogo, "_alinhamento", lambda *a: None)
    monkeypatch.setattr(broll_busca, "assinatura_modelo", lambda cfg: "siglip-teste")

    def rodar(sec, limite):
        monkeypatch.setenv("EDITOR_ORCAMENTO_ENTRADA", str(limite))
        monkeypatch.setattr(catalogo, "broll_para_diretor", lambda *a: sec)
        arm.gravar_json("projetos/p_t/catalogo.meta.json", {})
        catalogo.rodar(Contexto(con=con, cfg=config.carregar(), job={"id": "j", "etapa": "catalogo", "projeto": "p_t", "alvo": None}, armazenamento=arm))
        return arm.caminho_local("projetos/p_t/catalogo.txt").read_text(), arm.ler_json("projetos/p_t/catalogo.json")
    return rodar


def test_25_clipes_o_broll_inteiro_continua_no_catalogo(etapa):
    sem, _ = etapa("", 40000)
    cheio = estimar_tokens(sem)                                              # a leitura rica inteira, sem aperto
    vistos = set()
    for limite in (cheio, cheio + 100, cheio - 1500, 12000):                 # justo no ponto em que ela ocuparia tudo
        txt, cat = etapa(SECAO, limite)
        assert txt.count('- "palavra') == 12, limite                          # nenhuma linha do b-roll some
        assert estimar_tokens(txt) <= limite and cat["orcamento"]["tokens_estimados"] == estimar_tokens(txt)
        assert " F01.1 " in txt and "# leitura:" in txt and validar.erros("catalogo", cat) == []
        vistos.add(tuple(cat["orcamento"]["cortes"]))
    assert len(vistos) > 1                                                    # quem cedeu foi a leitura rica
    assert etapa(SECAO, 40000)[0].startswith(sem.rstrip())                     # com folga, nada muda


def test_encaixar_de_novo_refaz_a_marca_de_fala_truncada(tmp_path):
    longa = " ".join(f"palavra{i}" for i in range(40))
    an = [analise(aid=f"a{i:03d}", falante="F1", falas=[(1.0, longa)]) for i in range(30)]
    cat, _ = catalogo.montar(an, {"texto": "x"}, "p_t", limite=2500)
    assert cat["clipes"][0]["falas"][0]["truncado"]
    cat["orcamento"]["limite"] = 10 ** 6
    catalogo.encaixar(cat, {"texto": "x"}, com_leitura=False)
    assert not cat["clipes"][0]["falas"][0]["truncado"] and cat["orcamento"]["cortes"] == []


# ================================================================ 2. resposta cortada: a do HTTP, não a de _gerar
def _http(texto, fim, entrada=9000, saida=3000, pensou=25000):
    return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": texto}]}, "finishReason": fim}],
                                  "usageMetadata": {"promptTokenCount": entrada, "candidatesTokenCount": saida, "thoughtsTokenCount": pensou}}).encode())


@pytest.fixture()
def vertex(monkeypatch, tmp_path):
    """VisaoVertex inteiro até o urlopen; o proxy é um arquivo de mentira (aqui interessa a resposta, não o vídeo)."""
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.setenv("EDITOR_VERTEX_MODELO", "gemini-3.1-pro-preview")
    monkeypatch.setattr(R, "acao", lambda *a, **k: 0.0)

    def proxy(arq, ini, t0, t1, saida, altura):
        pathlib.Path(saida).write_bytes(b"v" * 2000)
        return pathlib.Path(saida)
    monkeypatch.setattr(VV, "proxy", proxy)
    fonte, jpg = tmp_path / "f.mp4", tmp_path / "q.jpg"
    fonte.write_bytes(b"x")
    jpg.write_bytes(b"\xff\xd8\xff\xd9")
    pedidos = []

    def ler(respostas, dur=60.0):
        fila = iter(respostas)

        def abrir(rq, timeout=0):
            pedidos.append(json.loads(rq.data))
            return next(fila)
        monkeypatch.setattr(G.urllib.request, "urlopen", abrir)
        v = VV.VisaoVertex(None)
        out = v.descrever(None, [], {"midia": {"duracao": dur, "tem_video": True}, "transcricao": {"segmentos": EX.segmentos()}, "picos": [],
                                     "sinais": {"rostos": [], "cenas": [], "telas": [], "tremor": {"trechos": [], "media_px": 1.0}}, "fala_pct": 0.3,
                                     "quadros": [(float(t), jpg) for t in range(0, int(dur), 6)], "video": [(0.0, fonte)]})
        return v, out, pedidos
    return ler


def _usd(entrada, saida):
    pe, ps = G.precos("gemini-3.1-pro-preview")
    return round((entrada * pe + saida * ps) / 1e6, 5)


def test_resposta_cortada_no_limite_e_aproveitada_sem_pagar_de_novo(vertex):
    t = EX.texto()
    v, out, pedidos = vertex([_http(t[: t.index('"n":"3"') + 30], "MAX_TOKENS")])
    assert len(pedidos) == 1                                                       # uma chamada só: o bloco não volta por quadros
    assert out["provedor"] == "vertex" and len(out["momentos"]) == 8 and len(out["falas"]) == 2
    assert v.ultimo_uso["modo"] == "video" and v.ultimo_uso["custo_usd"] == pytest.approx(_usd(9000, 28000))


def test_resposta_cortada_sem_nada_aproveitavel_vai_aos_quadros_com_os_dois_gastos(vertex):
    quadros = json.dumps({"momentos": [{"t0": 3, "t1": 6, "tipo": "broll", "desc": "gôndola", "nota": 3, "emocao": "neutro·energia 1·x"}]})
    v, out, pedidos = vertex([_http("", "MAX_TOKENS"), _http(quadros, "STOP", 2000, 400, 0)])
    assert len(pedidos) == 2 and out["momentos"][0]["desc"] == "gôndola" and v.ultimo_uso["modo"] == "quadros"
    assert v.ultimo_uso["custo_usd"] == pytest.approx(_usd(9000, 28000) + _usd(2000, 400))
    assert v.ultimo_uso["entrada"] == 11000 and v.ultimo_uso["saida"] == 28400


def test_tudo_cortado_cai_na_heuristica_e_o_gasto_entra_no_livro(vertex):
    v, out, _ = vertex([_http("", "MAX_TOKENS"), _http('{"resumo": "x', "MAX_TOKENS", 2000, 100, 11900)])
    assert out["provedor"] == "local" and v.queda and v.ultimo_uso["modo"] == "queda"
    assert v.ultimo_uso["custo_usd"] == pytest.approx(_usd(9000, 28000) + _usd(2000, 12000))


# ================================================================ 3. AUGE quando não há som para conferir
def _auges(a, **kw):
    cat, txt = catalogo.montar([a], {"texto": "reel"}, "p_t", **kw)
    assert validar.erros("catalogo", cat) == []
    return [m["auge"] for m in cat["clipes"][0]["momentos"] if m.get("auge")], txt


@pytest.mark.parametrize("partes", [None, [(60.0, 0, 0)]], ids=["sem série de som", "vídeo mudo"])
def test_sem_som_para_conferir_o_auge_fica_com_confianca_baixa(tmp_path, partes):
    auges, txt = _auges(projeto(tmp_path, partes=partes))
    assert len(auges) == 2 and all(a == {"confirmado": False, "conferido": False, "confianca": "baixa", "sinais": ["leitura"]} for a in auges)
    assert txt.count("♥AUGE: ") == 2 and txt.count("(auge ?)") == 2


def test_pouca_voz_nao_desmente_o_auge(tmp_path):
    """Um clipe com 3 s de voz: não há um «normal» com que comparar."""
    r = {**EX.resposta(), "momentos": EX.MOMENTOS[:1], "falas": EX.FALAS[:1]}
    a = projeto(tmp_path, r, partes=[(1.0, 0, 0), (3.0, 120, -24), (56.0, 0, 0)])
    a["transcricao"]["segmentos"] = a["transcricao"]["segmentos"][:1]
    auges, txt = _auges(a)
    assert auges == [{"confirmado": False, "conferido": False, "confianca": "baixa", "sinais": ["leitura"]}] and "♥AUGE: empolgação" in txt


def test_com_a_leitura_rica_fora_do_texto_o_auge_continua_dito(tmp_path):
    a = projeto(tmp_path, partes=NORMAL)
    antigo = copy.deepcopy(a)
    antigo["visao"].pop("leitura")
    auges, txt = _auges(a, limite=300)                                                # não cabe a leitura rica
    velho = catalogo.montar([antigo], {"texto": "reel"}, "p_t", limite=300)[1]
    assert "# leitura:" not in txt and [x["confirmado"] for x in auges] == [True, False]
    assert "♥AUGE: empolgação" in txt and "♥surpresa" in txt and txt.count("auge?") == 1
    assert len(txt) == len(velho)                                                       # «auge?» ocupa o lugar do «AUGE: » que saiu


# ================================================================ 4. a releitura da visão também mede a voz
def test_revisar_a_visao_grava_a_altura_da_voz(tmp_path, dados, monkeypatch):
    from motor.api import direcao as API
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    arm, con = armazenamento_de(cfg), banco.conectar(cfg.banco)
    con.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES ('p_t','t','pronto','a','a','{}')")
    a = analise(dur=60.0)
    a["transcricao"]["segmentos"] = EX.segmentos()
    wav = tmp_path / "a.wav"
    sf.write(wav, voz(NORMAL), SR)
    arm.gravar("derivados/p_t/a001/audio.wav", wav)
    arm.gravar_json("derivados/p_t/a001/analise.json", a)
    arm.gravar_json("derivados/p_t/a001/ingest.json", {**{k: a[k] for k in ("arquivo", "midia")},
                                                       "derivados": {"audio_wav": "derivados/p_t/a001/audio.wav", "quadros_chave": []}})
    rica = projeto(tmp_path, aid="a001")["visao"]
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "AQ.teste")
    monkeypatch.setattr(VV.VisaoVertex, "descrever", lambda self, *x: rica)
    API._revisar_visao("p_t")
    nova = arm.ler_json("derivados/p_t/a001/analise.json")
    assert nova["visao"]["leitura"] and nova["sinais"]["voz"] == {"passo": LF.PASSO_VOZ, "chave": "derivados/p_t/a001/voz.npy"}
    assert validar.erros("analise", nova) == []
    f0 = np.load(arm.caminho_local("derivados/p_t/a001/voz.npy"))
    assert abs(np.median(f0[f0 > 0]) - 120) < 4


# ================================================================ 5. arquivo longo: saem os momentos fracos
def test_poda_tira_os_de_nota_menor_e_nao_o_fim_da_gravacao():
    ms = [{"t0": 5.0 * i, "t1": 5.0 * i + 4, "nota": 5 if i % 10 == 0 else 3 if i % 2 else 2, "tipo": "broll", "desc": "x",
           "emocao": "AUGE: humor·energia 5·ri" if i == 333 else "neutro·energia 2·x"} for i in range(720)]
    out = R.podar(ms, 250)
    notas = [m["nota"] for m in out]
    assert len(out) == 250 and notas.count(5) == 72 and 2 not in notas and any(m["t0"] == 5.0 * 333 for m in out)
    assert [m["t0"] for m in out] == sorted(m["t0"] for m in out)
    quartos = np.histogram([m["t0"] for m in out], bins=4, range=(0, 3600))[0]
    assert quartos.min() > 55                                                           # espalhados: cada quarto de hora continua representado
    assert R.podar(ms[:90], 250) == ms[:90] and R.teto_momentos(15000) == 250 and R.teto_momentos(3000) == R.MOMENTOS_MIN


def test_uma_hora_com_720_momentos_cabe_no_catalogo():
    rng = np.random.default_rng(5)
    brutos = [{**EX.MOMENTOS[i % 8], "t0": 5.0 * i, "t1": 5.0 * i + 4.5, "nota": int(rng.choice([2, 3, 3, 4, 5]))} for i in range(720)]
    a = analise(dur=3600.0, falante=None, falas=[(12.0 * i + 1, "a gente trabalha com carne fresca todo dia aqui no açougue") for i in range(299)])
    junto = {"resumo": "r", "pessoas": "", "camera": "", "serve_para": "", "momentos": brutos}
    for teto, cabe in ((10 ** 6, False), (R.teto_momentos(15000), True)):
        a["visao"] = VV.VisaoVertex._normalizar(junto, [{"_t": 3600.0, "falas": []}], 3600.0, teto)
        cat, txt = catalogo.montar([a], {"texto": "reel"}, "p_t", limite=15000)
        print(teto, len(a["visao"]["momentos"]), cat["orcamento"]["tokens_estimados"])
        assert (estimar_tokens(txt) <= 15000) is cabe


# ================================================================ 6. proxies em lotes
def test_quatro_horas_nunca_tem_mais_de_um_lote_de_proxies_no_disco(vertex, monkeypatch, tmp_path):
    feitos, no_disco = [], []

    def proxy(arq, ini, t0, t1, saida, altura):
        pathlib.Path(saida).write_bytes(b"v" * 2000)
        feitos.append(pathlib.Path(saida))
        no_disco.append(sum(p.exists() for p in feitos))
        return pathlib.Path(saida)
    monkeypatch.setattr(VV, "proxy", proxy)
    monkeypatch.setattr(R, "acao", lambda clip, fps: 1.0 if len(feitos) > 40 else 0.0)      # a ação só aparece no meio da gravação
    n = len(VV.blocos([(0.0, tmp_path)], 14400.0))
    v, out, pedidos = vertex([_http(EX.texto(), "STOP") for _ in range(n)], dur=14400.0)
    assert n == len(feitos) == len(pedidos) == 80 and max(no_disco) == VV.LOTE_BLOCOS and not any(p.exists() for p in feitos)
    fps = v.ultimo_uso["fps"]
    assert fps[0] == 1.0 and max(fps) == 4.0                                                # a sobra dos lotes parados passou adiante
    antes, depois = 80 * 3 * R.fichas_minuto(MEDIA, 1.0, False), sum(3 * R.fichas_minuto(MEDIA, f) for f in fps)
    assert depois <= R.TETO_CUSTO * antes


# ================================================================ 7. o ponto do produto
def test_ponto_do_produto_sai_no_catalogo_e_no_texto(tmp_path):
    r = copy.deepcopy(EX.resposta())
    r["momentos"][1]["ponto"] = {"x": 0.41, "y": 0.633}
    r["momentos"][3]["ponto"] = {"x": 410, "y": 600}                                      # escala 0-1000 do Gemini
    r["momentos"][4]["ponto"] = {"x": 0.5, "y": 0.5}                                      # carvão só falado: não tem lugar na imagem
    r["momentos"][6]["ponto"] = {"x": 0.5, "y": 0.5}                                      # sem produto
    a = projeto(tmp_path, r)
    cat, txt = catalogo.montar([a], {"texto": "reel"}, "p_t")
    ms = cat["clipes"][0]["momentos"]
    assert ms[1]["ponto"] == [0.41, 0.633] and ms[3]["ponto"] == [0.41, 0.6] and "ponto" not in ms[4] and "ponto" not in ms[6]
    assert ms[2]["mira"] == [0.72, 0.31]                                                   # a mira é outra coisa: para onde se olha ou aponta
    assert "ponto=0.41,0.63" in txt and "ponto=x,y do CENTRO do produto" in txt and "de 0 a 1 no quadro da fonte em pé" in txt
    assert '"ponto"' in R.PEDIDO_RICO and validar.erros("catalogo", cat) == []
