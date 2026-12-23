"""23/12: o filme de comida com apoio em vídeo no nível do feito à mão (motor/apoio_externo/completar.py): quantos, onde, em que ordem, e o
melhor pedaço do vídeo do banco. Tudo com fala, imagem e prateleira inventadas; nenhum teste faz rede."""
from __future__ import annotations

import copy
import json
import subprocess
import types

import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS, analise
from test_prateleira import _isolado, _item, _servico, casa, pequena  # noqa: F401 - as mesmas salas de prova

from motor.apoio_externo import completar as AC
from motor.apoio_externo import fonte, prateleira, preparo
from motor.etapas import broll_frase as BF
from motor.etapas import catalogo
from motor.etapas import direcao as D
from motor.memoria.loja import Loja

VAGO = "olha só como a gente faz isso aqui bem devagar todo santo dia"
FALAS = [f"bom dia pessoal hoje a conversa vai ser boa e tem churrasquinho no quintal {VAGO}",
         f"{VAGO} aí bota pra assar e fica bonito {VAGO} com uma batatinha do lado",
         f"{VAGO} e um temperozinho por cima {VAGO} vai salzinho grosso ou chimichurri",
         f"{VAGO} e depois jogou na brasa {VAGO} e pega uma cerveja",
         f"{VAGO} valeu gente até a próxima com carne na mesa"]


def _video(n, conceitos, **k):
    return _item(n, conceitos, tipo="video", w=1080, h=1920, dur=9.0, fonte="banco", licenca="pexels", url=f"https://videos.pexels.com/video-files/1/{n}.mp4",
                 pagina=f"https://www.pexels.com/video/{n}/", **k)


ACERVO = [_video("grelha", ["churrasco", "bife"]), _item("grelha-foto", ["churrasco", "bife"]), _video("forno", ["forno"]), _video("batata", ["batata"]),
          _item("batata-foto", ["batata"]), _video("sal", ["sal"]), _video("ervas", ["ervas"]), _video("brasa", ["brasa"]), _item("cerveja", ["cerveja"]),
          _video("tempero", ["temperos"]), _video("carne", ["carne"])]


@pytest.fixture()
def acervo(pequena):  # noqa: F811
    d = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    d["itens"] = ACERVO
    d["fontes"]["banco"] = {"nome": "Banco de teste", "licenca": "pexels", "declaracao": "https://www.pexels.com/license/", "diz": "livre"}
    prateleira.ARQ.write_text(json.dumps(d), encoding="utf-8")
    prateleira._catalogo.cache_clear()
    return prateleira


def _dirige(casa, falas=FALAS, *, momentos=(), nova=True, d=None, sem_fora=False, **k):  # noqa: F811
    t, fs = 1.0, []
    for x in falas:
        fs.append((round(t, 2), x))
        t += len(x.split()) * 0.34 + 2.0
    an = analise(falas=fs, dur=t + 12)
    an["visao"] = {**(an.get("visao") or {}), "momentos": [*[{"t0": a - 0.2, "t1": a + 1.0, "tipo": "fala_dono", "nota": 3, "desc": "pessoa fala"} for a, _ in fs], *momentos]}
    cat, _ = catalogo.montar([an], {}, "p_t")
    if d is None:
        d = {"versao": "1", "tipo_video": "anuncio", "modelo": "anuncio-produto", "duracao_alvo": round(t), "vel_fala": 1.0, "conceito": "teste", "alem_do_pedido": [],
             "linguagem": "bastidor_vivo", "gancho": {"texto_tela": ["OLHA ISSO"]}, "trilha": {"id": "t_teste", "clima": "energia", "curva": [3], "drop_em": None},
             "blocos": [{"id": f"B{i + 1}", "funcao": "contexto", "intensidade": 3, "falas": [{"id": f["id"], "de": None, "ate": None, "corrigir": None, "imagem": "falante"}],
                         "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"} for i, f in enumerate(cat["clipes"][0]["falas"])],
             "fecho": {"cta": "VEM VER", "apoio": None, "arroba": None}, "riscos": [], **k}
    achar = lambda fs: {}      # noqa: E731
    achar.fora = None if sem_fora else _servico(casa)
    edl, prob = D._resolver_uma(d, catalogo=cat, analises={"a001": an}, loja=Loja(), pedido={}, trilhas=TRILHAS, buscar_broll=achar, nova=nova, cena_hoje=True if not nova else None)
    assert prob == []
    return d, edl, achar.fora


def _apoios(d, edl):
    """[(palavra, conceito da ficha, tipo, entra quanto antes, sai quanto depois, dura)]"""
    out = []
    for b in d["blocos"]:
        for c in b["cobertura"]:
            p = next(p for p in edl["planos"] if p["fonte"] == fonte.fonte_id(c["apoio"]))
            na = [prateleira.norm(w) for w in c["na_palavra"].split()]
            pal = edl["legendas"]["palavras"]
            k = next(i for i in range(len(pal)) if [prateleira.norm(w[2]).strip(".,") for w in pal[i:i + len(na)]] == na and pal[i][0] > p["t0"] - 0.05)
            out.append((c["na_palavra"], c["apoio"]["ref"], c["apoio"]["tipo"], round(pal[k][0] - p["t0"], 2), round(p["t1"] - pal[k + len(na) - 1][1], 2), round(p["t1"] - p["t0"], 2)))
    return out


# ================================================================ 1. quantos, onde e em que ordem
def test_o_filme_de_comida_chega_na_cobertura_do_feito_a_mao(acervo, casa):  # noqa: F811
    d, edl, _ = _dirige(casa)
    xs, m = _apoios(d, edl), edl["origem"]["apoio_medida"]
    refs = [x[1][3:] for x in xs]
    # cada coisa dita com a imagem dela: «assar» é forno, «temperozinho» é tempero, «chimichurri» são ervas; só a cerveja, sem vídeo, é foto
    assert {"grelha", "batata", "sal", "brasa"} <= set(refs) and len(set(refs)) == len(refs)
    assert [x[2] for x in xs if x[1] != "pr-cerveja"] == ["video"] * (len(xs) - ("cerveja" in refs))
    for x in xs:
        assert 0.05 <= x[3] <= 1.05 and x[4] >= -0.02 and 1.15 <= x[5] <= 3.05, x                  # entra antes da palavra, nunca sai antes dela
    assert m["apoios"] == len(xs) >= m["meta"]["apoios"] - 2 and m["em_video"] >= 0.8
    ultimo = d["blocos"][-1]["cobertura"]
    assert ultimo == []                                                                             # a despedida é de quem fala
    assert validar.erros("direcao", d) == [] and validar.erros("edl", edl) == []


def test_a_direcao_guardada_encaixa_igual_e_o_filme_de_antes_nao_muda(acervo, casa):  # noqa: F811
    d, edl, _ = _dirige(casa)
    _, de_novo, _ = _dirige(casa, nova=False, d=copy.deepcopy(d))
    cara = lambda e: [(p["fonte"], p["t0"], p["t1"], p["enquadre"]) for p in e["planos"]]      # noqa: E731
    assert cara(de_novo) == cara(edl)
    limpa = copy.deepcopy(d)
    for b in limpa["blocos"]:
        b["cobertura"] = []
    antes = copy.deepcopy(limpa)
    _, velho, _ = _dirige(casa, nova=False, d=limpa)
    assert limpa == antes and all(p.get("origem") != "apoio" for p in velho["planos"]) and "apoio_medida" not in velho["origem"]


@pytest.mark.parametrize("muda", [{"linguagem": "comunicado_claro"}, {"tipo_video": "depoimento"}, {"sem_fora": True}])
def test_quem_nao_e_filme_de_produto_fica_como_o_diretor_fez(acervo, casa, muda):  # noqa: F811
    d, edl, _ = _dirige(casa, **muda)
    assert all(b["cobertura"] == [] for b in d["blocos"]) and "apoio_medida" not in edl["origem"]


def test_nunca_em_cima_do_preco_nem_do_produto_na_mao(acervo, casa):  # noqa: F811
    falas = [f"{VAGO} {VAGO}", f"{VAGO} a batata sai a nove e noventa o quilo {VAGO}", f"{VAGO} {VAGO} olha essa brasa {VAGO}", f"{VAGO} até mais"]
    d, _, _ = _dirige(casa, falas)
    assert [c["busca"] for b in d["blocos"] for c in b["cobertura"]] == ["brasa"]
    na_mao = {"t0": 0.0, "t1": 60.0, "tipo": "impacto", "nota": 5, "desc": "pessoa mostra e ri"}
    d, edl, _ = _dirige(casa, falas, momentos=[na_mao])
    ed = [AC._momento_da_fala(edl, {"clipes": [{"id": "C01", "momentos": [na_mao]}]}, t) for t in (5.0, 12.0)]
    assert ed == ["impacto", "impacto"]


def test_o_produto_do_cliente_vem_da_gravacao_dele_e_nunca_do_banco(acervo, casa):  # noqa: F811
    falas = [f"{VAGO} {VAGO}", f"{VAGO} aqui nós temos picanha {VAGO}", f"{VAGO} {VAGO}", f"{VAGO} até mais"]
    fim = sum(len(x.split()) * 0.34 + 2.0 for x in falas) + 2
    close = {"t0": fim, "t1": fim + 4.0, "tipo": "produto", "nota": 5, "desc": "Close na peça de Picanha na bancada"}
    d, edl, _ = _dirige(casa, falas, momentos=[close])
    [c] = [c for b in d["blocos"] for c in b["cobertura"]]
    p = next(p for p in edl["planos"] if p["fonte"] == "Sa001")
    assert c["m"] == "M800.1" and c["cena"]["t0"] >= fim - 0.01 and c["na_palavra"] == "picanha" and "apoio" not in c and fim - 0.01 <= p["s0"] <= fim + 4
    assert validar.erros("direcao", d) == [] and edl["origem"]["apoio_medida"]["em_video"] == 1.0
    # duas peças no mesmo quadro: não dá para saber qual é a dela. Fica quem fala, e do banco nunca vem
    d, _, _ = _dirige(casa, falas, momentos=[{**close, "desc": "Bancada com Picanha e Linguiça"}])
    assert all(b["cobertura"] == [] for b in d["blocos"])


def test_a_foto_da_direcao_guardada_da_lugar_ao_video(acervo, casa):  # noqa: F811
    s = _servico(casa)
    foto = s._na_prateleira({"busca": "batata", "palavra": "batata"}, set(), tipo="imagem")
    d = {"blocos": [{"id": "B1", "cobertura": [{"m": "M900.1", "busca": "batata", "na_palavra": "batatinha", "apoio": foto}]}]}
    assert foto["tipo"] == "imagem" and len(AC.foto_vira_video(d, s)) == 1 and d["blocos"][0]["cobertura"][0]["apoio"]["ref"] == "pr-batata"
    assert AC.foto_vira_video(d, s) == []


def test_a_situacao_longe_do_nome_do_produto_pode_mostrar_a_carne(acervo, casa):  # noqa: F811
    """Filme de quem vende carne: «botou na grelha» mostra carne na grelha, como no aprovado; ao lado do nome do produto, não."""
    b = {"id": "B1", "produtos": [{"nome": "Picanha maturada", "na_palavra": "picanha"}]}
    im = AC._Imagens({"blocos": []}, {"planos": [], "voz": []}, {}, {}, _servico(casa))
    x = {"b": b, "conceito": "churrasco", "dito": "churrasco", "nomes": set(), "momento": "", "perto": "jogou no churrasco e pronto"}
    f = im.de_fora(x)["apoio"]
    assert f["ref"] == "pr-grelha" and f["situacao"] and fonte.nao_serve_mais(f, palavra="churrasco", produtos=["Picanha maturada picanha"]) == ""
    assert im.de_fora({**x, "perto": "a picanha no churrasco"})["apoio"]["ref"] == "pr-brasa"      # só a brasa, sem carne nenhuma


def test_a_medida_diz_onde_o_filme_esta_vazio():
    edl = {"duracao": 40.0, "origem": {"avisos": ["outro"]}, "voz": [{"id": "V1", "fonte": "C01", "s0": 0.0, "s1": 40.0, "t0": 0.0, "t1": 40.0, "vel": 1.0}],
           "planos": [{"id": f"P{i}", "fonte": f, "t0": a, "t1": b, "s0": s, **k} for i, (f, a, b, s, k) in enumerate(
               [("C01", 0, 10, 0, {}), ("Aabc", 10, 12, 0, {"origem": "apoio", "apoio_tipo": "imagem"}), ("C01", 12, 15, 12, {}), ("C02", 15, 17, 3, {}), ("C01", 17, 40, 17, {})])],
           "motion": [{"id": "gancho", "de": 0.0, "ate": 2.0}, {"id": "fecho", "de": 38.0, "ate": 40.0}], "efeitos": [{"de": 25.0, "ate": 27.0}]}
    AC.registrar(edl)
    m = edl["origem"]["apoio_medida"]
    assert (m["apoios"], m["em_video"], m["vazio_max_s"], m["vazio_em"], m["meta"]["apoios"]) == (2, 0.5, 11.0, [27.0, 38.0], 6)
    AC.registrar(edl)
    assert len(edl["origem"]["avisos"]) == 2 and "27,0 a 38,0 s" in edl["origem"]["avisos"][1]


# ================================================================ 2. a palavra e a escolha
@pytest.mark.parametrize("fala,quer", [
    ("bota pra assar e fica bom", ["forno"]), ("um temperozinho e o salzinho grosso", ["temperos", "sal"]), ("aquele churrascão de domingo", ["churrasco"]),
    ("jogou temperou botou na brasa", ["temperos", "brasa"]), ("pra um pós-ceia tranquilo", []), ("meu vizinho e o padrinho dele", []), ("o carinho da família", []),
    ("a coxinha e a salsinha", ["ervas"]), ("tá certinho no caminho, uma opção massa nessa hora", []),
])
def test_a_fala_do_dia_a_dia_nomeia_a_coisa(fala, quer):
    assert [c for *_, c in prateleira.coisas_ditas(fala.split())] == quer


def test_video_antes_de_foto_mesmo_mais_usado(acervo, casa):  # noqa: F811
    prateleira.usou(casa[0], "pr-batata", "p_outro")
    assert [m["id"] for m in prateleira.candidatos({"busca": "batata", "palavra": "batata"}, projeto="p_t", cfg=casa[0])] == ["pr-batata", "pr-batata-foto"]


# ================================================================ 3. o vídeo do banco
def _filmar(arq, partes, w=180, h=320):
    """partes = [(segundos, "parado" | "mexe")]"""
    rng, q = np.random.default_rng(7), []
    fundo = np.kron(rng.integers(40, 200, (h // 20, w // 20), np.uint8), np.ones((20, 20), np.uint8))
    for s, o_que in partes:
        q += [np.roll(fundo, 4 * i if o_que == "mexe" else 0, axis=1) for i in range(int(s * 30))]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", "30", "-i", "pipe:", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(arq)],
                   input=b"".join(x.tobytes() for x in q), check=True)
    return arq


def test_entra_o_pedaco_que_se_mexe_e_o_clipe_sai_inteiro(tmp_path):
    v = _filmar(tmp_path / "a.mp4", [(4, "parado"), (5, "mexe")])
    ini = preparo.melhor_pedaco(v, 4.0)
    assert 3.8 <= ini <= 5.0 and preparo.melhor_pedaco(v, 4.0) == ini
    r = preparo.clipe(v, tmp_path / "b.mp4", tipo="video", w=180, h=320, dur=4.0, ini=ini)
    assert r["dur"] == 4.0 and not preparo.parado(tmp_path / "b.mp4")
    assert preparo.melhor_pedaco(_filmar(tmp_path / "c.mp4", [(3, "mexe")]), 2.9) == 0.0            # curto: do começo
    assert preparo.parado(_filmar(tmp_path / "d.mp4", [(3, "parado")]))


def test_do_banco_ao_plano_com_luz_e_camera_do_filme(acervo, casa, tmp_path):  # noqa: F811
    v = _filmar(tmp_path / "v.mp4", [(6, "parado")], 1080, 1920).read_bytes()
    d0 = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    import hashlib
    d0["itens"] = [{**_video("brasa", ["brasa"]), "sha256": hashlib.sha256(v).hexdigest(), "bytes": len(v), "dur": 6.0}]
    prateleira.ARQ.write_text(json.dumps(d0), encoding="utf-8")
    prateleira._catalogo.cache_clear()
    from test_apoio_externo import Internet

    from motor.apoio_externo.rede import Rede
    d, edl, s = _dirige(casa, [f"{VAGO} {VAGO}", f"{VAGO} joga na brasa {VAGO}", f"{VAGO} até mais"])
    s.rede = Rede(Internet(("brasa.mp4", v)))
    assert BF.materializar_apoio(s, d, edl) == []
    p = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    f = next(c["apoio"] for b in d["blocos"] for c in b["cobertura"])
    assert f["parado"] and f["trecho"] == "melhor" and p["apoio_tipo"] == "video" and abs(p["enquadre"][0][1] - p["enquadre"][1][1]) == pytest.approx(0.14)
    assert 0.88 <= p["balanco"]["exp"] <= 1.1 and validar.erros("edl", edl) == [] and validar.erros("direcao", d) == []
    # a mesma imagem escolhida de novo numa direção nova: o arquivo já está lá, e a medida dele vem do registro
    d2, edl2, s2 = _dirige(casa, [f"{VAGO} {VAGO}", f"{VAGO} joga na brasa {VAGO}", f"{VAGO} até mais"])
    assert BF.materializar_apoio(s2, d2, edl2) == [] and next(q for q in edl2["planos"] if q.get("origem") == "apoio") == p
    # guardada na direção, a ficha volta com a mesma luz e a mesma câmera, sem abrir o arquivo de novo
    _, de_novo, _ = _dirige(casa, [f"{VAGO} {VAGO}", f"{VAGO} joga na brasa {VAGO}", f"{VAGO} até mais"], nova=False, d=copy.deepcopy(d))
    assert next(q for q in de_novo["planos"] if q.get("origem") == "apoio") == p


def test_a_camera_do_filme_de_antes_e_a_de_sempre():
    f = {"tipo": "video", "parado": True, "luz": {"p50": 0.1, "p98": 0.8, "ganho_wb": [1.1, 1.0, 0.9]}, "provedor": "pexels"}
    p, q = {"cor": "neutro"}, {"cor": "neutro"}
    fonte.vestir(p, 0, f)
    fonte.vestir(q, 0, f, True)
    assert p == {"cor": "neutro", "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.08, 0.5, 0.5]]} and q["enquadre"][1][1] == 1.14 and q["balanco"]["exp"] <= 1.1


# ================================================================ 4. as fichas novas entram na prateleira
def test_juntar_so_aceita_ficha_inteira_e_nova_e_nao_mexe_no_resto(tmp_path):
    from motor.apoio_externo import juntar
    base = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    juntar.gravar(base, tmp_path / "p.json")
    assert (tmp_path / "p.json").read_text(encoding="utf-8") == prateleira.ARQ.read_text(encoding="utf-8")      # gravar não muda uma letra do que já está lá
    n = len(base["itens"])
    novo = {"fontes": {"banco": {"nome": "Banco de teste", "licenca": "pexels", "declaracao": "https://www.pexels.com/license/", "diz": "livre"}},
            "conceitos": {"brasa": {"nome": "brasa", "pt": ["brasa", "batata", "tição"], "en": ["ember"]}},
            "itens": [_video("novo", ["brasa"]), _video("novo", ["brasa"]), _video("torto", ["nao_existe"]), {"id": "pr-x"}]}
    entrou, fora = juntar.juntar(base, novo)
    assert entrou == ["pr-novo"] and len(fora) == 3 and "já está" in fora[0] and len(base["itens"]) == n + 1
    assert base["conceitos"]["brasa"]["pt"][-1] == "tição" and "batata" not in base["conceitos"]["brasa"]["pt"]      # termo de outro conceito não troca de dono


def test_a_foto_da_casa_espera_o_video_do_banco_com_chave(acervo, casa, monkeypatch, tmp_path):  # noqa: F811
    """A foto da casa tirava a frase da fila e o banco com chave nem era perguntado. Agora: vídeo da casa, vídeo do banco, e só então a foto."""
    from test_apoio_externo import CHAVE, Internet, Olho, _jpg, _pixabay

    from motor.apoio_externo import geracao
    from motor.apoio_externo.rede import Rede
    from motor.apoio_externo.servico import Apoio

    class Ve(Olho):
        CORES = (("cerveja", [1, 0, 0]), ("beer", [1, 0, 0]))
    monkeypatch.setattr(geracao, "_FORA", set())
    monkeypatch.setenv("PIXABAY_API_KEY", CHAVE)
    vid = {"id": 9, "pageURL": "https://pixabay.com/videos/9/", "tags": "beer", "duration": 14, "user": "Bia", "videos": {
        "medium": {"url": "https://cdn.pixabay.com/v9.mp4", "width": 1080, "height": 1920, "size": 9 << 20, "thumbnail": "https://cdn.pixabay.com/v9.jpg"}}}
    pede = lambda *vs: [f["ref"] for f, _ in Apoio(types.SimpleNamespace(dados=tmp_path / str(len(vs)), nice=0, threads=2), casa[1], "p_t", rede=Rede(Internet(*_pixabay(videos=vs), ("v9.jpg", _jpg((0, 0, 255))))), vetorizador=Ve())      # noqa: E731
                        .achar([{"busca": "cerveja", "palavra": "cerveja"}, {"busca": "batata", "palavra": "batata"}])]
    assert pede(vid) == ["9", "pr-batata"] and pede() == ["pr-cerveja", "pr-batata"]


def test_a_imagem_de_uma_comida_de_que_o_filme_nao_fala_fica_de_fora(acervo, casa):  # noqa: F811
    """Sal caindo no peixe responde a «sal», mas não num filme de carne."""
    d0 = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    d0["itens"] = [_video("sal-no-peixe", ["peixe", "sal"]), _video("sal-na-costela", ["costela", "sal"]), _item("pote-de-sal", ["sal"])]
    prateleira.ARQ.write_text(json.dumps(d0), encoding="utf-8")
    prateleira._catalogo.cache_clear()
    quais = lambda *a: {m["id"][3:] for m in prateleira.candidatos({"busca": "sal", "palavra": "sal", "assunto": a}, projeto="p_t")}      # noqa: E731
    assert quais("carne", "sal") == {"sal-na-costela", "pote-de-sal"} and quais("peixe", "sal") == {"sal-no-peixe", "pote-de-sal"} and len(quais()) == 3


def test_entre_duas_imagens_da_mesma_coisa_fica_a_do_assunto_do_filme(acervo, casa):  # noqa: F811
    d0 = json.loads(prateleira.ARQ.read_text(encoding="utf-8"))
    d0["itens"] = [_video("ceia-de-pao", ["ceia", "pao"]), _video("ceia-de-assado", ["ceia", "frango"]), _video("grelha-de-frango", ["churrasco", "frango"]), _video("grelha-de-bife", ["churrasco", "bife"])]
    prateleira.ARQ.write_text(json.dumps(d0), encoding="utf-8")
    prateleira._catalogo.cache_clear()
    for p in range(6):                                                                              # o sorteio por projeto não decide isto
        um = lambda c, *a: prateleira.candidatos({"busca": c, "palavra": c, "assunto": a}, projeto=f"p_{p}")[0]["id"][3:]      # noqa: E731, B023
        assert um("ceia", "ceia", "peru") == "ceia-de-assado" and um("churrasco", "churrasco", "bife", "peru") == "grelha-de-bife"
