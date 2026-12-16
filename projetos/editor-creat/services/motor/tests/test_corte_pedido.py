"""Emenda pedida pelo dono (16/12, achado no ar no Super Kal p_89aa45e10e, v13).

O dono pediu "cortar 'rapaziada' e emendar 'dá um abraço' em 'a todo mundo que acompanha o grupo Super Kal'". O diretor obedeceu
(B5.0.1 termina em «abraço», C04 37,05 s; B5.1.0 começa em «a todo mundo», C04 38,04 s), mas o portão barrou: na fala corrida,
tirar «pro rapaziara aí e» do meio da frase "continua depois do corte" e "começa no meio de um som", e o corte pelo som da montagem
ainda andava o fim para 37,26 s, dentro de «rapaziara». Cada teste falha no código anterior e passa no novo.

Duas partes: (1) testes puros e com material SINTÉTICO (rodam em qualquer máquina): texto do pedido (negação, manter, aspas),
pedidos que valem agora, validação da marca (pedido do dono lido pela conferência, janelas das palavras, vão, ponta dupla),
escolha do ponto, régua da emenda, gancho do pipeline (falha apaga a marca, teto de áudio, tempo inventado, idempotência);
(2) testes com o caso REAL (EDL da v13 em /tmp/claude-0/sk/v13, áudio e análises de /tmp/claude-0/onda7; só leitura do
projeto real), pulados sem ele."""
from __future__ import annotations

import copy
import json
import pathlib
import shutil
import sqlite3
import types

import numpy as np
import pytest

REAL_EDL = pathlib.Path("/tmp/claude-0/sk/v13/edl.json")
REAL = pathlib.Path("/tmp/claude-0/onda7")
ARQS = {"C01": "a001", "C02": "a002", "C03": "a003", "C04": "a004"}
PEDIDO = "cortar 'rapaziada' e emendar 'dá um abraço' em 'a todo mundo que acompanha o grupo Super Kal'"
OUTRO_PEDIDO = ("Refazer do zero em ULTRA, com conceito novo. Fala natural, sem cortar sílaba. Sem marca nem chip da creat.MTT, "
                "sem laço de voz, apoio com conversa entra mudo.")
SR16 = 16000
TEM_REAL = REAL_EDL.exists() and all((REAL / "fontes" / f"{a}.wav").exists() and (REAL / "analises" / f"{a}_analise.json").exists()
                                     for a in ARQS.values())
real = pytest.mark.skipif(not TEM_REAL, reason="sem o caso real (EDL da v13, áudio e análise das 4 fontes) nesta máquina")


def _ped(*pares):
    """Lista de pedidos do projeto: (texto, estado) na ordem do mais antigo ao mais novo."""
    return [{"id": f"pd{i + 1}", "texto": t, "estado": e} for i, (t, e) in enumerate(pares)]


PEDIDOS_DO_CASO = _ped((OUTRO_PEDIDO, "atendido"), (PEDIDO, "atendido"))      # o ajuste é o mais novo (vira "atendido" ao responder)


class _Conf:
    """O mínimo da conferência que a fala_cortada usa: fontes, áudio da fonte, sem mix (régua 4 fora), sem modelo de voz e com o
    contexto da conferência (a lista viva dos pedidos do dono)."""

    def __init__(self, edl, pedidos=PEDIDOS_DO_CASO, cfg=None, projeto="p_job"):
        from motor.etapas.montagem.comum import Fontes
        self.edl, self.fontes, self.memo, self.cfg = edl, Fontes(edl), {}, cfg
        # o contexto do JOB: o projeto do job (nunca o do EDL) e a lista viva dele
        ctx = {**({"projeto": projeto} if projeto else {}), **({"pedidos": pedidos} if pedidos is not None else {})}
        self.contexto = ctx or None
        self.mix = self.final = None
        self._a: dict = {}
        self._assinador = types.SimpleNamespace(disponivel=False)

    def audio_fonte(self, fid, sr=SR16):
        from motor.etapas.montagem.comum import ler_audio
        if (fid, sr) not in self._a:
            self._a[(fid, sr)] = (ler_audio(self.fontes.audio(fid), sr=sr), float(self.fontes.offset(fid)))
        return self._a[(fid, sr)]

    def transcrever(self, *a, **k):
        return None

    @staticmethod
    def palavras(tr, conf_min=0.0):
        return []


def _voz(edl, vid):
    return next(v for v in edl["voz"] if v["id"] == vid)


# ================================================================== material sintético (qualquer máquina)
def _sintetico(pasta: pathlib.Path, pulada=("rapaziada", 1.50, 2.10), sem_palavras=False, lixo=False) -> dict:
    """Fonte sintética: «isso aqui | <pulada> | agora sim», palavras em tom com sílabas, pausas de ruído de -60 dB. Duas peças:
    A = «isso aqui» e B = «agora sim», com a pulada entre elas. `sem_palavras`: o segmento sem tempo por palavra (o
    `palavras_do_arquivo` inventa). `lixo`: o áudio não se lê."""
    pasta.mkdir(parents=True, exist_ok=True)
    w_nome, w0, w1 = pulada
    pal = [[0.50, 0.90, "isso"], [1.00, 1.40, "aqui"], [w0, w1, w_nome], [w1 + 0.15, w1 + 0.60, "agora"], [w1 + 0.70, w1 + 1.10, "sim"]]
    dur = pal[-1][1] + 1.5
    rng = np.random.default_rng(7)
    t = np.arange(int(dur * SR16)) / SR16
    x = 0.001 * rng.standard_normal(len(t))
    for a, b, _ in pal:
        m = (t >= a) & (t < b)
        x[m] += 0.2 * np.sin(2 * np.pi * 180 * t[m]) * (0.6 + 0.4 * np.sin(2 * np.pi * 6 * (t[m] - a)))
    wav = pasta / "audio.wav"
    if lixo:
        wav.write_bytes(b"isto nao e audio" * 100)
    else:
        import soundfile as sf
        sf.write(str(wav), x.astype(np.float32), SR16)
    seg = {"s": 0.5, "e": pal[-1][1], "texto": " ".join(p[2] for p in pal), "conf": 0.9}
    if not sem_palavras:
        seg["palavras"] = [[a, b, w, 0.95] for a, b, w in pal]
    (pasta / "analise.json").write_text(json.dumps({"transcricao": {"segmentos": [seg]}}), encoding="utf-8")
    a_s1, b_s0 = 1.42, w1 + 0.13
    b_s1 = pal[-1][1] + 0.05
    dur_a, dur_b = a_s1 - 0.45, b_s1 - b_s0
    return {"versao": "1", "projeto": "p_sint", "origem": {}, "duracao": round(dur_a + 0.1 + dur_b, 4), "blocos": [],
            "fontes": {"C01": {"chave": str(wav), "audio": str(wav), "offset": 0.0}},
            "voz": [{"id": "B1.0.0", "fonte": "C01", "s0": 0.45, "s1": a_s1, "t0": 0.0, "t1": round(dur_a, 4), "vel": 1.0, "texto": "isso aqui"},
                    {"id": "B1.1.0", "fonte": "C01", "s0": b_s0, "s1": b_s1, "t0": round(dur_a + 0.1, 4),
                     "t1": round(dur_a + 0.1 + dur_b, 4), "vel": 1.0, "texto": "agora sim"}],
            "planos": [{"id": "P1", "fonte": "C01", "s0": 0.45, "t0": 0.0, "t1": round(dur_a + 0.1 + dur_b, 4)}],
            "motion": [], "legendas": {}, "fx": [], "sfx": [], "qa": {}}


def _fontes(edl):
    from motor.etapas.montagem.comum import Fontes
    return Fontes(edl)


# ------------------------------------------------------------------ I1: o texto do pedido (negação, manter, aspas)
POSITIVOS = [
    (PEDIDO, ["rapaziada"]),
    ("corta o rapaziada", ["rapaziada"]),
    ("tira a parte que ele fala rapaziada", ["rapaziada"]),
    ("sem o 'né' do começo", ["ne"]),
    ("remove a palavra rapaziada, por favor", ["rapaziada"]),
    ("pode tirar o 'pro rapaziada aí'", ["pro", "rapaziada", "ai"]),
]
NEGATIVOS = [
    "não corte 'rapaziada'",
    "mantém o 'rapaziada', sem cortar o 'abraço'",
    "deixa sem corte a frase 'dá um abraço'",
    "nunca corte o rapaziada",
    "não precisa tirar o 'rapaziada'",
    "jamais tire a palavra rapaziada",
    "pode deixar o rapaziada, não remove",
    "preserva o rapaziada sem tirar nada",
    "não mexe no 'rapaziada'",
    "sem tapar quem fala",
]


@pytest.mark.parametrize("texto,palavras", POSITIVOS)
def test_pedido_de_corte_positivo(texto, palavras):
    from motor.etapas import corte_pedido as CP
    obs = CP.objetos_de_corte([texto])
    assert obs and obs[0]["palavras"] == palavras, obs


@pytest.mark.parametrize("texto", NEGATIVOS)
def test_negacao_e_manter_nao_viram_pedido_de_corte(texto):
    from motor.etapas import corte_pedido as CP
    assert CP.objetos_de_corte([texto]) == []


def test_virgula_fecha_o_objeto_e_rapaziara_parece_rapaziada():
    from motor.etapas import corte_pedido as CP
    assert [o["palavras"] for o in CP.objetos_de_corte(["sem laço de voz, sem música"])] == [["laco", "voz"], ["musica"]]
    assert CP.parecida("rapaziara", "rapaziada") and not CP.parecida("galera", "rapaziada")


def test_toda_palavra_de_conteudo_pulada_tem_de_estar_no_pedido():
    """Mata a mutação `any` no lugar de `all`: uma palavra de conteúdo fora do pedido derruba a emenda."""
    from motor.etapas import corte_pedido as CP
    obs = CP.objetos_de_corte(["corta o 'rapaziada'"])
    assert CP.palavras_pedidas(obs, ["pro", "rapaziara", "aí", "e"]) is not None
    assert CP.palavras_pedidas(obs, ["rapaziara", "galera"]) is None
    assert CP.palavras_pedidas(obs, ["aí", "né"]) is None                         # só muleta, sem aspas na muleta: não
    assert CP.palavras_pedidas(CP.objetos_de_corte(["sem o 'né'"]), ["né"]) is not None


# ------------------------------------------------------------------ I2: só o pedido que vale agora
def test_so_pedido_aberto_ou_da_rodada_atual_vale():
    from motor.etapas import corte_pedido as CP
    lista = _ped(("corta o rapaziada", "atendido"), ("música mais alta", "aberto"), ("tira o @", "revogado"), ("legenda maior", "atendido"))
    assert CP.textos_que_valem(lista) == ["música mais alta", "legenda maior"]        # o corte velho, já respondido, não vale
    assert CP.textos_que_valem(_ped((PEDIDO, "atendido"))) == [PEDIDO]                # o da rodada atual vale mesmo "atendido"
    # dados["pedido"] (o formulário) só vale com a lista vazia
    assert CP.textos_do_projeto({"pedido": {"texto": "corta o rapaziada"}}) == ["corta o rapaziada"]
    assert CP.textos_do_projeto({"pedido": {"texto": "corta o rapaziada"}, "pedidos": _ped(("legenda maior", "aberto"))}) == ["legenda maior"]
    assert CP.textos_do_projeto({}) == []


# ------------------------------------------------------------------ validação da marca (sintético)
def test_emenda_sintetica_marcada_e_aceita(tmp_path):
    from motor.etapas import corte_pedido as CP
    from motor.etapas.qa import fala_cortada as FC
    edl = _sintetico(tmp_path / "f")
    rel = CP.marcar(edl, ["corta o 'rapaziada'"], _fontes(edl))
    assert [(m["de"], m["para"], m["palavras"]) for m in rel["marcadas"]] == [("B1.0.0", "B1.1.0", "rapaziada")], rel
    mk = edl["origem"]["cortes_pedidos"][0]
    assert 1.37 <= mk["s_fim"] <= 1.58 and 2.02 <= mk["s_inicio"] <= 2.28, mk
    fc = FC.checar(_Conf(edl, _ped(("corta o 'rapaziada'", "aberto"))))
    assert not set(fc["valor"]["reprovadas"]) & {"B1.0.0", "B1.1.0"} and "emenda pedida pelo dono: 1" in fc["detalhe"], fc["detalhe"]


def _marca_sint(edl, **mudar):
    mk = {"de": "B1.0.0", "para": "B1.1.0", "fonte": "C01", "s_fim": _voz(edl, "B1.0.0")["s1"], "s_inicio": _voz(edl, "B1.1.0")["s0"],
          "palavras": "rapaziada", "pedido": "corta o 'rapaziada'"}
    mk.update(mudar)
    return mk


def _pal_sint(pasta):
    from motor.etapas.resolvedor import palavras_do_arquivo
    return palavras_do_arquivo(json.loads((pasta / "analise.json").read_text(encoding="utf-8")))


def test_marca_vale_so_com_o_pedido_do_dono_lido_pela_conferencia(tmp_path):
    """B1: o `pedido` gravado na marca não se autoatesta: tem de ser um pedido que vale agora, e sem acesso aos pedidos nada vale."""
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f")
    edl["origem"]["cortes_pedidos"] = [_marca_sint(edl)]
    pal = _pal_sint(tmp_path / "f")
    ok, _ = CP.marcas_validas(edl, edl["voz"], lambda f: pal, ["corta o 'rapaziada'"])
    assert len(ok) == 1
    for dono, motivo in ((["música mais alta"], "não é um pedido"), (None, "não leu os pedidos")):
        v, ign = CP.marcas_validas(edl, edl["voz"], lambda f: pal, dono)
        assert not v and motivo in ign[0]["motivo"], ign


@pytest.mark.parametrize("mudar,motivo", [
    ({"de": "B9.9.9"}, "não existe"),
    ({"fonte": "C03"}, "fonte"),
    ({"s_fim": 1.30}, "não batem"),
    ({"pedido": "deixa a música mais alta"}, "não é um pedido"),
])
def test_marca_que_nao_bate_e_ignorada(tmp_path, mudar, motivo):
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f")
    edl["origem"]["cortes_pedidos"] = [_marca_sint(edl, **mudar)]
    pal = _pal_sint(tmp_path / "f")
    v, ign = CP.marcas_validas(edl, edl["voz"], lambda f: pal, ["corta o 'rapaziada'"])
    assert not v and motivo in ign[0]["motivo"], ign


def test_ponta_marcada_duas_vezes_vale_uma_so(tmp_path):
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f")
    edl["origem"]["cortes_pedidos"] = [_marca_sint(edl), _marca_sint(edl)]
    pal = _pal_sint(tmp_path / "f")
    v, ign = CP.marcas_validas(edl, edl["voz"], lambda f: pal, ["corta o 'rapaziada'"])
    assert len(v) == 1 and "duas vezes" in ign[0]["motivo"], ign


def test_vao_maximo(tmp_path):
    """Palavras puladas por mais de 4 s: não é emenda pedida (nem achada, nem marca válida)."""
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f", pulada=("rapaziada", 1.50, 5.80))
    pal = _pal_sint(tmp_path / "f")
    assert CP.achar_emendas(edl["voz"], {"C01": pal}, CP.objetos_de_corte(["corta o 'rapaziada'"])) == []
    edl["origem"]["cortes_pedidos"] = [_marca_sint(edl)]
    v, ign = CP.marcas_validas(edl, edl["voz"], lambda f: pal, ["corta o 'rapaziada'"])
    assert not v and "vão" in ign[0]["motivo"], ign


def test_vao_minimo_nao_emenda(tmp_path):
    """Pontas a menos de 0,32 s na fonte: a montagem juntaria as peças e a palavra tirada voltaria. Recusa."""
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f", pulada=("rapaz", 1.46, 1.58))
    rel = CP.marcar(edl, ["corta o 'rapaz'"], _fontes(edl))
    assert not rel["marcadas"] and "curto demais" in rel["recusadas"][0]["motivo"], rel


def test_tempo_inventado_nao_marca(tmp_path):
    """Segmento sem tempo por palavra (o palavras_do_arquivo distribui por igual): nenhuma emenda fina ali."""
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f", sem_palavras=True)
    rel = CP.marcar(edl, ["corta o 'rapaziada'"], _fontes(edl))
    assert not rel["marcadas"] and any("inventado" in r["motivo"] for r in rel["recusadas"]), rel


def test_marca_com_comeco_dentro_da_palavra_mantida_e_invalida(tmp_path):
    """I4: o começo 60 ms dentro de «agora» (palavra mantida) sai da janela: a marca não vale (mesmo com a peça batendo)."""
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f")
    b = _voz(edl, "B1.1.0")
    b["s0"] = 2.31
    edl["origem"]["cortes_pedidos"] = [_marca_sint(edl)]
    pal = _pal_sint(tmp_path / "f")
    v, ign = CP.marcas_validas(edl, edl["voz"], lambda f: pal, ["corta o 'rapaziada'"])
    assert not v and "palavra mantida «agora»" in ign[0]["motivo"], ign


# ------------------------------------------------------------------ régua da emenda (sintético)
def test_regua_da_emenda_reprova_som_forte_e_salto_de_ruido():
    from motor.etapas import corte_pedido as CP
    from motor.etapas.qa import fala_cortada as FC
    rng = np.random.default_rng(1)
    t = np.arange(int(4.0 * SR16)) / SR16
    voz = 0.3 * np.sin(2 * np.pi * 220 * t)
    x = (voz * ((t < 1.95) | (t > 2.05)) + 0.0005 * rng.standard_normal(len(t))).astype(np.float32)
    assert 1.96 <= CP.escolher_ponto(x, SR16, 1.90, 2.10, 2.0) <= 2.04
    assert FC.conferir_emenda(x, SR16, 2.0, 2.0)[0] == []                                     # vale: passa
    mot, med = FC.conferir_emenda(x, SR16, 1.5, 2.0)                                           # fim no meio do tom
    assert [o for o, _ in mot] == ["fim"] and "som forte" in mot[0][1] and med["fim"]["rel_db"] > -FC.EMENDA_LIMITE_DB
    # salto do ruído do lugar: -66 dBFS antes, -34 dBFS depois (o mesmo vale nos dois cortes)
    y = np.where(t < 2.0, 0.0005, 0.02) * rng.standard_normal(len(t))
    for a, b in ((1.5, 1.85), (2.15, 2.5)):                                                   # uma palavra de cada lado
        y[(t > a) & (t < b)] += 0.3 * np.sin(2 * np.pi * 220 * t[(t > a) & (t < b)])
    mot, med = FC.conferir_emenda(y.astype(np.float32), SR16, 1.95, 2.05)
    assert med["salto_piso_db"] > FC.EMENDA_SALTO_DB and any("ruído do lugar" in m for _, m in mot), (mot, med)


# ------------------------------------------------------------------ o gancho (sintético)
class _Arm:
    def __init__(self, base: pathlib.Path):
        self.base = base

    def _p(self, chave):
        return self.base / chave

    def existe(self, chave):
        return self._p(chave).exists()

    def ler_json(self, chave):
        return json.loads(self._p(chave).read_text(encoding="utf-8"))

    def gravar_json(self, chave, obj):
        self._p(chave).parent.mkdir(parents=True, exist_ok=True)
        self._p(chave).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    def caminho_local(self, chave):
        return self._p(chave)


def _con(dados: dict, pid="p_sint"):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE projetos (id TEXT PRIMARY KEY, dados TEXT)")
    con.execute("INSERT INTO projetos VALUES (?, ?)", (pid, json.dumps(dados)))
    return con


def _cfg(tmp_path):
    return types.SimpleNamespace(dados=tmp_path, nice=0)


def _banco(pasta: pathlib.Path, projetos: dict) -> pathlib.Path:
    arq = pasta / "motor.db"
    con = sqlite3.connect(arq)
    con.execute("CREATE TABLE projetos (id TEXT PRIMARY KEY, dados TEXT)")
    for pid, dados in projetos.items():
        con.execute("INSERT INTO projetos VALUES (?, ?)", (pid, json.dumps(dados)))
    con.commit()
    con.close()
    return arq


@pytest.mark.parametrize("na_transacao", [True, False])
def test_gancho_que_falha_apaga_a_marca_do_disco(tmp_path, na_transacao):
    """B2: áudio ilegível com uma marca escrita no EDL. Dentro da transação o teto de áudio recusa antes de ouvir; fora dela a
    leitura estoura. Nos dois casos a marca sai do edl.json gravado."""
    from motor import pipeline
    edl = _sintetico(tmp_path / "f", lixo=True)
    edl["origem"]["cortes_pedidos"] = [_marca_sint(edl)]
    arm = _Arm(tmp_path / "arm")
    arm.gravar_json("saidas/p_sint/v2/edl.json", edl)
    con = _con({"pedidos": _ped(("corta o 'rapaziada'", "aberto"))})
    pipeline.cortes_pedidos(con, "p_sint", "v2", arm=arm, cfg=_cfg(tmp_path), na_transacao=na_transacao)
    assert "cortes_pedidos" not in arm.ler_json("saidas/p_sint/v2/edl.json")["origem"]


def test_gancho_marca_com_o_pedido_da_rodada_e_nao_com_o_velho(tmp_path):
    """I2 no gancho: o corte pedido numa rodada antiga (já respondida) não marca a versão de um pedido novo."""
    from motor import pipeline
    edl = _sintetico(tmp_path / "f")
    arm = _Arm(tmp_path / "arm")
    arm.gravar_json("saidas/p_sint/v2/edl.json", edl)
    velho = _con({"pedidos": _ped(("corta o 'rapaziada'", "atendido"), ("música mais alta", "atendido"))})
    assert pipeline.cortes_pedidos(velho, "p_sint", "v2", arm=arm, cfg=_cfg(tmp_path)) is None
    novo = _con({"pedidos": _ped(("música mais alta", "atendido"), ("corta o 'rapaziada'", "atendido"))})
    rel = pipeline.cortes_pedidos(novo, "p_sint", "v2", arm=arm, cfg=_cfg(tmp_path))
    assert rel and rel["marcadas"] and rel["tempo_s"] >= 0, rel
    assert arm.ler_json("saidas/p_sint/v2/edl.json")["origem"]["cortes_pedidos"][0]["de"] == "B1.0.0"


def test_gancho_na_transacao_tem_teto_de_audio(tmp_path, monkeypatch):
    """I3: dentro da transação do worker, a soma das fontes a ouvir tem teto; acima dele, recusa sem ouvir (e mede)."""
    from motor import pipeline
    from motor.etapas import corte_pedido as CP
    monkeypatch.setattr(CP, "TETO_AUDIO_TRANSACAO_S", 1.0)
    edl = _sintetico(tmp_path / "f")
    arm = _Arm(tmp_path / "arm")
    arm.gravar_json("saidas/p_sint/v2/edl.json", edl)
    con = _con({"pedidos": _ped(("corta o 'rapaziada'", "aberto"))})
    rel = pipeline.cortes_pedidos(con, "p_sint", "v2", arm=arm, cfg=_cfg(tmp_path))
    assert not rel["marcadas"] and "teto" in rel["recusadas"][0]["motivo"] and rel["audio_s"] > 1.0, rel
    rel = pipeline.cortes_pedidos(con, "p_sint", "v2", arm=arm, cfg=_cfg(tmp_path), na_transacao=False)
    assert rel["marcadas"], rel


def test_marcar_duas_vezes_nao_mexe_em_nada(tmp_path):
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f")
    CP.marcar(edl, ["corta o 'rapaziada'"], _fontes(edl))
    um = copy.deepcopy(edl)
    CP.marcar(edl, ["corta o 'rapaziada'"], _fontes(edl))
    assert edl == um


# ================================================================== caso real
def _edl_local(pasta: pathlib.Path) -> dict:
    """O EDL real com cada fonte apontando para o áudio local (com a análise ao lado, como no armazenamento)."""
    edl = json.loads(REAL_EDL.read_text(encoding="utf-8"))
    for fid, a in ARQS.items():
        d = pasta / fid
        d.mkdir(parents=True, exist_ok=True)
        if not (d / "audio.wav").exists():
            (d / "audio.wav").symlink_to(REAL / "fontes" / f"{a}.wav")
            shutil.copy(REAL / "analises" / f"{a}_analise.json", d / "analise.json")
        edl["fontes"][fid]["audio"] = str((d / "audio.wav").absolute())
    return edl


def _portao_fala(edl: dict, pedidos=PEDIDOS_DO_CASO) -> dict:
    """O que o portão faz com a fala: o EDL preparado como a montagem (cortes pelo som, sobrepostas, sincronia) e a fala_cortada."""
    from motor.etapas import prevoo
    from motor.etapas.qa import fala_cortada as FC
    e, _ = prevoo.preparar_edl(edl, _fontes(edl))
    return {"edl": e, "fc": FC.checar(_Conf(e, pedidos))}


def _pal_real(fid):
    from motor.etapas.resolvedor import palavras_do_arquivo
    return palavras_do_arquivo(json.loads((REAL / "analises" / f"{ARQS[fid]}_analise.json").read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def pasta(tmp_path_factory):
    return tmp_path_factory.mktemp("corte_pedido")


@pytest.fixture(scope="module")
def marcado(pasta):
    """O EDL real depois do gancho com os pedidos do caso, e o portão da fala nele."""
    from motor.etapas import corte_pedido as CP
    if not TEM_REAL:
        pytest.skip("sem o caso real")
    edl = _edl_local(pasta)
    rel = CP.marcar(edl, CP.textos_que_valem(PEDIDOS_DO_CASO), _fontes(edl))
    return {"rel": rel, "marcado": copy.deepcopy(edl), **_portao_fala(edl)}


@pytest.fixture(scope="module")
def sem_pedido(pasta):
    """O mesmo EDL real com só pedidos que não mandam tirar nada: o gancho não marca; o portão da fala nele."""
    from motor.etapas import corte_pedido as CP
    if not TEM_REAL:
        pytest.skip("sem o caso real")
    edl = _edl_local(pasta)
    sem = _ped((OUTRO_PEDIDO, "aberto"))
    rel = CP.marcar(edl, CP.textos_que_valem(sem), _fontes(edl))
    return {"rel": rel, **_portao_fala(edl, sem)}


@real
def test_emenda_real_e_reconhecida_pelo_texto_do_pedido(pasta):
    from motor.etapas import corte_pedido as CP
    edl = _edl_local(pasta)
    achadas = CP.achar_emendas(edl["voz"], {fid: _pal_real(fid) for fid in ARQS}, CP.objetos_de_corte([PEDIDO]))
    assert [(e["de"], e["para"], e["fonte"], e["tiradas"]) for e in achadas] == [("B5.0.1", "B5.1.0", "C04", "pro rapaziara aí e")]


@real
def test_emenda_real_e_cortada_no_vale_e_deixa_de_reprovar(marcado):
    from motor.etapas.montagem import cortes as C
    rel, m = marcado["rel"], marcado["marcado"]
    assert [(x["de"], x["para"]) for x in rel["marcadas"]] == [("B5.0.1", "B5.1.0")] and not rel["recusadas"], rel
    mk = m["origem"]["cortes_pedidos"][0]
    # o ponto pelo áudio: entre «abraço» (acaba 37,047 s) e «pro» (37,067 s); o começo entre «e» e «a» (38,034 s)
    assert 37.017 <= mk["s_fim"] <= 37.107 and 37.954 <= mk["s_inicio"] <= 38.064, mk
    assert mk["palavras"] == "pro rapaziara aí e" and mk["pedido"] == PEDIDO
    assert mk["medidas"]["fim_db"] <= -12 and mk["medidas"]["inicio_db"] <= -12, mk
    a, b = _voz(m, "B5.0.1"), _voz(m, "B5.1.0")
    assert a["s1"] == pytest.approx(mk["s_fim"]) and b["s0"] == pytest.approx(mk["s_inicio"]) and a["fade_fim"] == pytest.approx(0.03)
    assert b["t0"] > a["t1"] and C.ja_ajustado(m)            # tempos coerentes e a montagem não mexe de novo
    e, fc = marcado["edl"], marcado["fc"]
    assert _voz(e, "B5.0.1")["s1"] == pytest.approx(mk["s_fim"]) and _voz(e, "B5.1.0")["s0"] == pytest.approx(mk["s_inicio"])
    assert not set(fc["valor"]["reprovadas"]) & {"B5.0.1", "B5.1.0"}, fc["detalhe"]
    assert "emenda pedida pelo dono: 1" in fc["detalhe"], fc["detalhe"]
    em = fc["valor"]["emendas_pedidas"]
    assert len(em) == 1 and not em[0]["reprova"] and em[0]["medidas"]["salto_piso_db"] <= 10, em


@real
def test_sem_o_pedido_do_dono_a_mesma_emenda_continua_reprovando(sem_pedido):
    assert not sem_pedido["rel"]["marcadas"] and "cortes_pedidos" not in sem_pedido["edl"]["origem"]
    fc = sem_pedido["fc"]
    assert {"B5.0.1", "B5.1.0"} <= set(fc["valor"]["reprovadas"]), fc["detalhe"]
    p = {(x["id"], x["onde"]): x for x in fc["valor"]["problemas"]}
    assert p[("B5.0.1", "fim")]["s"] == pytest.approx(37.26) and p[("B5.1.0", "inicio")]["s"] == pytest.approx(38.03)
    assert "emenda pedida" not in fc["detalhe"]


@real
@pytest.mark.parametrize("pedidos", [_ped((OUTRO_PEDIDO, "aberto")), _ped((PEDIDO, "atendido"), (OUTRO_PEDIDO, "atendido")), None])
def test_marca_real_sem_pedido_vivo_do_dono_reprova_como_hoje(marcado, pedidos):
    """B1: o EDL real marcado, mas a conferência só lê pedidos sem corte (ou o corte de uma rodada antiga, ou nada): a marca é
    ignorada e a emenda reprova como hoje."""
    from motor.etapas.qa import fala_cortada as FC
    fc = FC.checar(_Conf(marcado["edl"], pedidos))
    assert {"B5.0.1", "B5.1.0"} <= set(fc["valor"]["reprovadas"]) and fc["valor"]["marcas_ignoradas"], fc["detalhe"]


@real
def test_marca_forjada_sem_rapaziada_do_edl_de_fora_reprova(sem_pedido):
    """B1 (o caso do revisor): marca posta à mão com pedido="sem rapaziada", pedidos do dono sem corte: reprova."""
    from motor.etapas.qa import fala_cortada as FC
    e = copy.deepcopy(sem_pedido["edl"])
    e["origem"]["cortes_pedidos"] = [{"de": "B5.0.1", "para": "B5.1.0", "fonte": "C04", "s_fim": _voz(e, "B5.0.1")["s1"],
                                      "s_inicio": _voz(e, "B5.1.0")["s0"], "palavras": "x", "pedido": "sem rapaziada"}]
    fc = FC.checar(_Conf(e, _ped((OUTRO_PEDIDO, "aberto"))))
    assert {"B5.0.1", "B5.1.0"} <= set(fc["valor"]["reprovadas"]), fc["detalhe"]


@real
def test_conferencia_le_os_pedidos_do_banco_pelo_projeto_do_job(marcado, tmp_path):
    """B1/N1: a conferência lê projetos.dados do banco do motor (só leitura) pelo projeto do JOB; sem ele, nada vale."""
    from motor.etapas.qa import fala_cortada as FC
    arq = _banco(tmp_path, {"p_job": {"pedidos": PEDIDOS_DO_CASO}})
    fc = FC.checar(_Conf(marcado["edl"], None, cfg=types.SimpleNamespace(banco=arq)))
    assert not set(fc["valor"]["reprovadas"]) & {"B5.0.1", "B5.1.0"}, fc["detalhe"]
    fc = FC.checar(_Conf(marcado["edl"], None, cfg=types.SimpleNamespace(banco=arq), projeto=None))   # sem o projeto do job
    assert {"B5.0.1", "B5.1.0"} <= set(fc["valor"]["reprovadas"]), fc["detalhe"]


@real
def test_projeto_cruzado_do_edl_de_fora_nao_passa(marcado, tmp_path):
    """N1 (r1.py do revisor): o EDL diz que é de outro projeto, que tem o pedido de corte; o projeto do JOB não tem. Reprova."""
    from motor.etapas.qa import fala_cortada as FC
    arq = _banco(tmp_path, {"p_job": {"pedidos": _ped((OUTRO_PEDIDO, "atendido"))}, "p_outro": {"pedidos": _ped((PEDIDO, "aberto"))},
                            "p_form": {"pedido": {"texto": PEDIDO}}})
    cfg = types.SimpleNamespace(banco=arq)
    e = copy.deepcopy(marcado["edl"])
    e["projeto"] = "p_outro"
    fc = FC.checar(_Conf(e, None, cfg=cfg, projeto="p_job"))
    assert {"B5.0.1", "B5.1.0"} <= set(fc["valor"]["reprovadas"]) and not fc["valor"]["emendas_pedidas"], fc["detalhe"]
    fc = FC.checar(_Conf(e, None, cfg=cfg, projeto=None))                                      # o portão sem o remendo
    assert {"B5.0.1", "B5.1.0"} <= set(fc["valor"]["reprovadas"]), fc["detalhe"]
    fc = FC.checar(_Conf(e, None, cfg=cfg, projeto="p_form"))                     # 1º pedido do formulário, lista viva vazia
    assert not set(fc["valor"]["reprovadas"]) & {"B5.0.1", "B5.1.0"}, fc["detalhe"]


@real
def test_b610_nao_pedida_continua_reprovando(marcado, sem_pedido):
    for caso in (marcado, sem_pedido):
        fc = caso["fc"]
        p = {(x["id"], x["onde"]): x for x in fc["valor"]["problemas"]}
        assert ("B6.1.0", "fim") in p and p[("B6.1.0", "fim")]["s"] == pytest.approx(71.06, abs=0.01), fc["detalhe"]
        assert "a fala continua depois do corte" in p[("B6.1.0", "fim")]["motivo"]


@real
def test_regua_da_emenda_no_audio_real(marcado):
    """Os números que definem o limite: o ponto escolhido passa (fim -35,0 dB, começo -17,5 dB contra a vizinhança); deslocado 80
    a 120 ms para DENTRO de uma sílaba reprova (de -7,6 a +0,6 dB)."""
    from motor.etapas.montagem.comum import ler_audio
    from motor.etapas.qa import fala_cortada as FC
    x = ler_audio(REAL / "fontes" / "a004.wav", sr=SR16)
    mk = marcado["marcado"]["origem"]["cortes_pedidos"][0]
    motivos, med = FC.conferir_emenda(x, SR16, mk["s_fim"], mk["s_inicio"])
    assert motivos == [] and med["fim"]["rel_db"] < -30 and med["inicio"]["rel_db"] < -FC.EMENDA_LIMITE_DB, med
    for d in (-0.12, -0.10, 0.08, 0.10, 0.12):
        assert FC.energia_no_corte(x, SR16, mk["s_fim"] + d)["rel_db"] > -FC.EMENDA_LIMITE_DB, d
    for d in (-0.12, -0.10, -0.08, 0.08, 0.10, 0.12):
        assert FC.energia_no_corte(x, SR16, mk["s_inicio"] + d)["rel_db"] > -FC.EMENDA_LIMITE_DB, d


@real
@pytest.mark.parametrize("lado,d", [("fim", 0.08), ("fim", -0.10), ("inicio", 0.06), ("inicio", -0.10)])
def test_emenda_deslocada_reprova(marcado, lado, d):
    """O mesmo corte deslocado para dentro de uma sílaba (marca acompanhando): sai da janela das palavras, a marca não vale e a
    ponta reprova pela régua de sempre."""
    from motor.etapas.qa import fala_cortada as FC
    e = copy.deepcopy(marcado["edl"])
    mk = e["origem"]["cortes_pedidos"][0]
    if lado == "fim":
        a = _voz(e, "B5.0.1")
        a["s1"], a["t1"] = round(a["s1"] + d, 3), round(a["t1"] + d, 4)
        mk["s_fim"] = a["s1"]
    else:
        b = _voz(e, "B5.1.0")
        b["s0"], b["t0"] = round(b["s0"] + d, 3), round(b["t0"] + d, 4)
        mk["s_inicio"] = b["s0"]
    fc = FC.checar(_Conf(e))
    assert any("janela" in m["motivo"] for m in fc["valor"]["marcas_ignoradas"]), fc["valor"]["marcas_ignoradas"]
    alvo = "B5.0.1" if lado == "fim" else "B5.1.0"
    assert alvo in fc["valor"]["reprovadas"], fc["detalhe"]


@real
def test_gancho_apaga_marca_que_o_diretor_escreveu(pasta):
    from motor.etapas import corte_pedido as CP
    edl = _edl_local(pasta)
    edl["origem"]["cortes_pedidos"] = [{"de": "B5.0.1", "para": "B5.1.0", "fonte": "C04", "s_fim": 37.05, "s_inicio": 38.04,
                                        "pedido": PEDIDO}]
    rel = CP.marcar(edl, [OUTRO_PEDIDO], _fontes(edl))
    assert rel["removidas"] == 1 and rel["mudou"] and not rel["marcadas"] and "cortes_pedidos" not in edl["origem"]


@real
def test_gancho_restaura_a_emenda_que_o_corte_pelo_som_tinha_andado_sem_mexer_no_resto(sem_pedido):
    """O EDL de hoje já passado pela montagem (fim de B5.0.1 em 37,26 s, marca `origem.cortes_audio`; é o caminho da versão do
    conserto): o gancho volta o fim para o vale e NENHUMA outra borda anda (B6.1.0 fica em 71,065 s)."""
    from motor.etapas import corte_pedido as CP
    e = copy.deepcopy(sem_pedido["edl"])
    antes = {v["id"]: (v["s0"], v["s1"]) for v in e["voz"]}
    rel = CP.marcar(e, [PEDIDO], _fontes(e))
    mk = rel["marcadas"][0]
    assert mk["palavras"] == "pro rapaziara aí e" and 37.017 <= mk["s_fim"] <= 37.107, rel
    depois = {v["id"]: (v["s0"], v["s1"]) for v in e["voz"]}
    mudou = {k for k in antes if antes[k] != depois[k]}
    assert mudou == {"B5.0.1", "B5.1.0"} and depois["B5.0.1"][0] == antes["B5.0.1"][0] and depois["B5.1.0"][1] == antes["B5.1.0"][1]
    fc = _portao_fala(e)["fc"]
    assert not set(fc["valor"]["reprovadas"]) & {"B5.0.1", "B5.1.0"}, fc["detalhe"]


@real
def test_marcar_real_e_idempotente_e_as_outras_bordas_sao_as_da_montagem(pasta, marcado):
    """Rodar o gancho de novo não muda nada; e no EDL cru as bordas não pedidas ficam onde o corte pelo som da montagem (o mesmo do
    portão) as poria: só B5.0.1 (fim) e B5.1.0 (começo) diferem."""
    from motor.etapas import corte_pedido as CP
    from motor.etapas.montagem import cortes as C
    e = copy.deepcopy(marcado["marcado"])
    CP.marcar(e, [PEDIDO], _fontes(e))
    assert e == marcado["marcado"]
    cru = _edl_local(pasta)
    C.ajustar_edl(cru, _fontes(cru))
    m = {v["id"]: v for v in marcado["marcado"]["voz"]}
    for v in cru["voz"]:
        s0, s1 = m[v["id"]]["s0"], m[v["id"]]["s1"]
        assert (s0 == pytest.approx(v["s0"]) or v["id"] == "B5.1.0") and (s1 == pytest.approx(v["s1"]) or v["id"] == "B5.0.1"), v["id"]


@real
def test_simulacao_trios_nas_4_fontes_nao_come_palavra_mantida():
    """I4 (a simulação do revisor): para cada trio «mantida | uma palavra de conteúdo pulada | mantida» nas 4 fontes reais, o ponto
    que o gancho escolheria e que passa na régua da emenda nunca corta mais de 50 ms de palavra mantida (pelos tempos da fonte)."""
    from motor.etapas import corte_pedido as CP
    from motor.etapas.montagem.comum import ler_audio
    from motor.etapas.qa import fala_cortada as FC
    aceitos, ruins = 0, []
    for fid, a in ARQS.items():
        pal = _pal_real(fid)
        x = ler_audio(REAL / "fontes" / f"{a}.wav", sr=SR16)
        for i in range(len(pal) - 2):
            wa, p, wb = pal[i], pal[i + 1], pal[i + 2]
            if not CP._conteudo(str(p[2])) or not 0 < wb[0] - wa[1] <= CP.VAO_MAX_S:
                continue
            (la, ha, ca), (lb, hb, cb) = CP.janelas(pal, i, i + 2)
            sa, sb = CP.escolher_ponto(x, SR16, la, ha, ca), CP.escolher_ponto(x, SR16, lb, hb, cb)
            if sa is None or sb is None or FC.conferir_emenda(x, SR16, sa, sb)[0] or sb - sa < 0.32:
                continue
            aceitos += 1
            come = max(wa[1] - sa, sb - wb[0])
            if come > 0.05:
                ruins.append((fid, wa[2], p[2], wb[2], round(come, 3)))
    assert aceitos >= 20 and ruins == [], (aceitos, ruins[:10])


# ------------------------------------------------------------------ N2: pedido ditado por áudio (sem aspas, sem pontuação)
# (texto, o que tem de cortar ou None = não é pedido de corte, palavras que NUNCA podem virar corte)
FRASES_REVISOR = [  # as 25 do revisor (8 citadas na mensagem + as do relatório das rodadas 1-2 + variações ditadas por áudio, reconstruídas)
    ("tira o irmão não tira o rapaziada", None, {"irmao"}),
    ("pode cortar o né mas mantém o irmão", {"ne"}, {"irmao"}),
    ("corta o né", {"ne"}, set()),
    ("tira o rapaziada pode deixar o abraço", {"rapaziada"}, {"abraco"}),
    ("não corta o abraço tira só o rapaziada", {"rapaziada"}, {"abraco"}),
    ("some com o rapaziada", {"rapaziada"}, set()),
    ("o rapaziada pode sair", {"rapaziada"}, set()),
    ("esse rapaziada aí tá sobrando tira ele", {"rapaziada"}, set()),
    ("não gostei do rapaziada corta", {"rapaziada"}, set()),
    ("não corte 'rapaziada'", None, {"rapaziada"}),
    ("mantém o 'rapaziada', sem cortar o 'abraço'", None, {"rapaziada", "abraco"}),
    ("deixa sem corte a frase 'dá um abraço'", None, {"da", "um", "abraco"}),
    ("corta o rapaziada", {"rapaziada"}, set()),
    ("tira a parte que ele fala rapaziada", {"rapaziada"}, set()),
    ("sem o 'né' do começo", {"ne"}, set()),
    ("cortar 'rapaziada' e emendar 'dá um abraço' em 'a todo mundo que acompanha o grupo Super Kal'", {"rapaziada"}, {"abraco", "todo", "mundo"}),
    ("tira o rapaziada", {"rapaziada"}, set()),
    ("não quero o rapaziada", None, set()),                 # sem verbo de corte: na dúvida, não
    ("pode tirar esse rapaziada", {"rapaziada"}, set()),
    ("tira o rapaziada mas não tira o abraço", {"rapaziada"}, {"abraco"}),
    ("nunca tira o abraço", None, {"abraco"}),
    ("tira o irmão, não, o rapaziada", {"rapaziada"}, {"irmao"}),
    ("deixa o abraço e corta o rapaziada", {"rapaziada"}, {"abraco"}),
    ("remove o rapaziada por favor", {"rapaziada"}, set()),
    ("não precisa tirar nada", None, set()),
]
FRASES_MINHAS = [
    ("corta o rapaziada e o né", {"rapaziada", "ne"}, set()),
    ("tira o rapaziada, quer dizer, o irmão", {"irmao"}, {"rapaziada"}),
    ("apaga o rapaziada aí", {"rapaziada"}, set()),
    ("jamais corte o abraço, tira o rapaziada", {"rapaziada"}, {"abraco"}),
    ("não mexe no abraço, corta o rapaziada", {"rapaziada"}, {"abraco"}),
    ("preserva o abraço", None, {"abraco"}),
    ("corta o rapaziada, não corta o rapaziada", None, {"rapaziada"}),
    ("o rapaziada tá sobrando", {"rapaziada"}, set()),
    ("pula o rapaziada que ele fala", {"rapaziada"}, set()),
    ("tira o rapaziada não tira o irmão", None, {"irmao"}),
]




@pytest.mark.parametrize("texto,esperado,proibidas", FRASES_REVISOR + FRASES_MINHAS)
def test_leitor_por_oracao(texto, esperado, proibidas):
    """Zero corta-o-errado: palavra protegida (negada, mantida, autocorreção ambígua) nunca vira corte; e o pedido real é aceito."""
    from motor.etapas import corte_pedido as CP
    corta = {CP._n(w) for o in CP.objetos_de_corte([texto]) for w in o["palavras"]}
    assert not corta & proibidas, corta
    if esperado is None:
        assert not corta, corta
    else:
        assert esperado <= corta, corta


# ------------------------------------------------------------------ N1 sintético (qualquer máquina)
def test_projeto_cruzado_sintetico(tmp_path):
    """N1: o projeto vem do job; edl["projeto"] não manda. O 1º pedido do formulário (lista viva vazia) vale pelo banco."""
    from motor.etapas import corte_pedido as CP
    from motor.etapas.qa import fala_cortada as FC
    edl = _sintetico(tmp_path / "f")
    CP.marcar(edl, ["corta o 'rapaziada'"], _fontes(edl))
    edl["projeto"] = "p_outro"
    arq = _banco(tmp_path, {"p_job": {"pedidos": _ped(("música mais alta", "aberto"))}, "p_outro": {"pedidos": _ped(("corta o 'rapaziada'", "aberto"))},
                            "p_form": {"pedido": {"texto": "corta o 'rapaziada'"}}})
    cfg = types.SimpleNamespace(banco=arq)
    for job, passa in (("p_job", False), (None, False), ("p_outro", True), ("p_form", True)):
        fc = FC.checar(_Conf(edl, None, cfg=cfg, projeto=job))
        assert bool(fc["valor"]["emendas_pedidas"]) == passa, (job, fc["detalhe"])


# ------------------------------------------------------------------ N3: o pedaço comido da palavra mantida
def _com_fim_macio(pasta: pathlib.Path) -> tuple[np.ndarray, list]:
    """«aqui» acaba em 1,40 s com um buraco de 10 ms em 1,38 s (oclusão) e som até 1,40; depois, ruído de -26 dBFS (loja)."""
    rng = np.random.default_rng(3)
    t = np.arange(int(4.0 * SR16)) / SR16
    x = 0.05 * rng.standard_normal(len(t))
    for a, b in ((0.5, 0.9), (1.0, 1.40), (1.55, 2.0), (2.2, 2.6)):
        m = (t >= a) & (t < b)
        x[m] = 0.3 * np.sin(2 * np.pi * 180 * t[m])
    x[(t >= 1.375) & (t < 1.385)] = 0.0005 * rng.standard_normal(int(0.01 * SR16) + 1)[:int(((t >= 1.375) & (t < 1.385)).sum())]
    pal = [[0.5, 0.9, "isso"], [1.0, 1.40, "aqui"], [1.55, 2.0, "rapaziada"], [2.2, 2.6, "agora"]]
    return x.astype(np.float32), pal


def test_pedaco_comido_com_som_vira_folga_zero():
    """N3: o vale mais fundo da janela fica DENTRO de «aqui» (1,38 s), mas os 20 ms entre ele e o fim da palavra têm som: o
    ponto não pode ficar ali (folga zero: só depois de 1,40 s)."""
    from motor.etapas import corte_pedido as CP
    from motor.etapas.qa import fala_cortada as FC
    x, pal = _com_fim_macio(None)
    lo, hi, c = CP.janelas(pal, 1, 3)[0]
    assert lo < 1.38 < hi and 1.375 <= CP.escolher_ponto(x, SR16, lo, hi, c) <= 1.385          # sem a régua, comeria o «i»
    assert FC.conferir_pedaco(x, SR16, 1.38, 1.40)[0] is not None
    sa, _ = CP.pontos_da_emenda(x, SR16, pal, 1, 3)
    assert sa is None or sa >= 1.40, sa


def test_marca_que_come_palavra_mantida_com_som_reprova(tmp_path):
    """N3 na conferência: a marca válida (dentro da janela de 30 ms) com o fim num buraco de 10 ms dentro de «aqui» e som depois
    dele: a régua da emenda reprova o pedaço comido, mesmo com o corte em si no silêncio."""
    import soundfile as sf

    from motor.etapas.qa import fala_cortada as FC
    edl = _sintetico(tmp_path / "f")
    x, _ = sf.read(str(tmp_path / "f" / "audio.wav"), dtype="float32")
    t = np.arange(len(x)) / SR16
    x[(t >= 1.375) & (t < 1.385)] = 0.0                                          # oclusão dentro de «aqui» (acaba em 1,40 s)
    sf.write(str(tmp_path / "f" / "audio.wav"), x, SR16)
    a = _voz(edl, "B1.0.0")
    a["s1"], a["t1"] = 1.38, round(1.38 - 0.45, 4)
    edl["origem"]["cortes_pedidos"] = [_marca_sint(edl)]
    fc = FC.checar(_Conf(edl, _ped(("corta o 'rapaziada'", "aberto"))))
    p = [x for x in fc["valor"]["problemas"] if x["id"] == "B1.0.0" and x["onde"] == "fim"]
    assert p and "palavra mantida" in p[0]["motivo"], fc["detalhe"]


# ------------------------------------------------------------------ mutações que sobreviviam (C, I, L)
def test_marca_com_pedido_valido_que_nao_manda_tirar_aquelas_palavras_e_ignorada(tmp_path):
    """Mata C: o pedido da marca é um pedido que vale agora, mas não manda tirar «rapaziada»."""
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f")
    edl["origem"]["cortes_pedidos"] = [_marca_sint(edl, pedido="corta o 'agora'")]
    pal = _pal_sint(tmp_path / "f")
    v, ign = CP.marcas_validas(edl, edl["voz"], lambda f: pal, ["corta o 'agora'"])
    assert not v and "não estão no pedido" in ign[0]["motivo"], ign


def test_marca_entre_pecas_nao_consecutivas_e_ignorada(tmp_path):
    """Mata I: há outra peça no filme entre as duas da marca; tudo o mais bate."""
    from motor.etapas import corte_pedido as CP
    edl = _sintetico(tmp_path / "f")
    a, b = _voz(edl, "B1.0.0"), _voz(edl, "B1.1.0")
    meio = {"id": "B1.0.5", "fonte": "C01", "s0": 3.40, "s1": 3.50, "t0": round(a["t1"] + 0.02, 4), "t1": round(a["t1"] + 0.06, 4), "vel": 1.0}
    edl["voz"].insert(1, meio)
    edl["origem"]["cortes_pedidos"] = [_marca_sint(edl)]
    pal = _pal_sint(tmp_path / "f")
    assert b["t0"] > meio["t1"]
    v, ign = CP.marcas_validas(edl, edl["voz"], lambda f: pal, ["corta o 'rapaziada'"])
    assert not v and "consecutivas" in ign[0]["motivo"], ign


def test_marcar_confere_a_regua_da_emenda(tmp_path, monkeypatch):
    """Mata L: com a régua da emenda reprovando o ponto, `marcar` recusa (não marca o que a conferência barraria)."""
    from motor.etapas import corte_pedido as CP
    from motor.etapas.qa import fala_cortada as FC
    edl = _sintetico(tmp_path / "f")
    monkeypatch.setattr(FC, "conferir_emenda", lambda x, sr, a, b: ([("fim", "som forte (teste)")], {"fim": {}, "inicio": {}, "salto_piso_db": None}))
    rel = CP.marcar(edl, ["corta o 'rapaziada'"], _fontes(edl))
    assert not rel["marcadas"] and "som forte (teste)" in rel["recusadas"][0]["motivo"] and "cortes_pedidos" not in edl["origem"], rel


# ------------------------------------------------------------------ a mesa do portão só fala da emenda quando há emenda
def test_aviso_da_emenda_so_com_emenda_pedida(tmp_path):
    from motor import pipeline
    edl = _sintetico(tmp_path / "f")
    arm = _Arm(tmp_path / "arm")
    arm.gravar_json("saidas/p_sint/v2/edl.json", edl)
    for pedidos, deve in ((_ped(("música mais alta", "aberto")), False), (_ped(("sem música alta, corta o 'agora sim'", "aberto")), False),
                          (_ped(("corta o 'rapaziada'", "aberto")), True)):
        avisos = []
        pipeline.cortes_pedidos(_con({"pedidos": pedidos}), "p_sint", "v2", arm=arm, cfg=_cfg(tmp_path), avisar=avisos.append)
        assert bool(avisos) == deve, (pedidos, avisos)


@real
def test_simulacao_nenhum_pedaco_comido_com_som():
    """N3 (t14 do revisor, com o ponto do gancho): em todo trio aceito nas 4 fontes reais, o pedaço de palavra mantida que o
    corte come (>= 5 ms) fica 12 dB ou mais abaixo da vizinhança. Inclui a fala rápida (palavra mantida < 150 ms)."""
    from motor.etapas import corte_pedido as CP
    from motor.etapas.montagem.comum import ler_audio
    from motor.etapas.qa import fala_cortada as FC
    aceitos, altos = 0, []
    for fid, a in ARQS.items():
        pal = _pal_real(fid)
        x = ler_audio(REAL / "fontes" / f"{a}.wav", sr=SR16)
        for i in range(len(pal) - 2):
            wa, p, wb = pal[i], pal[i + 1], pal[i + 2]
            if not CP._conteudo(str(p[2])) or not 0 < wb[0] - wa[1] <= CP.VAO_MAX_S:
                continue
            sa, sb = CP.pontos_da_emenda(x, SR16, pal, i, i + 2)
            if sa is None or sb is None or FC.conferir_emenda(x, SR16, sa, sb)[0] or sb - sa < 0.32:
                continue
            aceitos += 1
            for s_, borda, dentro in ((sa, wa[1], sa < wa[1]), (sb, wb[0], sb > wb[0])):
                if dentro and abs(borda - s_) >= 0.005:
                    m = FC.conferir_pedaco(x, SR16, s_, borda)[1]
                    if m["rel_db"] is not None and m["rel_db"] > -FC.EMENDA_LIMITE_DB:
                        altos.append((fid, wa[2], wb[2], m))
    assert aceitos >= 20 and altos == [], (aceitos, altos[:5])


@pytest.mark.parametrize("texto", ["corta o rapaziada, mantém o rapaziada", "tira o rapaziada mas não tira o rapaziada",
                                   "pode deixar o rapaziada e corta o rapaziada"])
def test_palavra_mandada_tirar_e_proteger_nao_vira_corte(texto):
    """Fail-closed: o mesmo pedido manda tirar e proteger a mesma palavra (sem ser a autocorreção ambígua): não vira corte."""
    from motor.etapas import corte_pedido as CP
    assert CP.objetos_de_corte([texto]) == []


def test_sem_projeto_do_job_a_lista_do_contexto_nao_basta(tmp_path):
    """N1: sem o projeto do job, nem a lista viva do contexto vale (ela poderia ser de outro lugar); nenhuma marca vale."""
    from motor.etapas import corte_pedido as CP
    from motor.etapas.qa import fala_cortada as FC
    edl = _sintetico(tmp_path / "f")
    CP.marcar(edl, ["corta o 'rapaziada'"], _fontes(edl))
    c = _Conf(edl, _ped(("corta o 'rapaziada'", "aberto")), projeto=None)
    assert FC.pedidos_do_dono(c) is None
    assert not FC.checar(c)["valor"]["emendas_pedidas"]
    assert FC.pedidos_do_dono(_Conf(edl, _ped(("corta o 'rapaziada'", "aberto")))) == ["corta o 'rapaziada'"]


# ================================================================== rodada 4: encaixe na onda 8
@pytest.mark.parametrize("cenario", ["portao_ligado", "portao_desligado", "portao_nao_registrado", "portao_muda_no_meio"])
def test_esteira_marca_uma_vez_fora_da_transacao(dados, monkeypatch, cenario):
    """Espionagem na esteira de verdade (worker.rodar_um com etapas falsas): a emenda é marcada UMA vez por direção, fora da
    transação (pipeline.apos_etapa), antes do portão ou da montagem rodar; com o portão ligado, desligado, não registrado ou
    com EDITOR_PORTAO mudando entre a direção e o portão."""
    from motor import banco, config, etapas, pipeline, worker
    from motor.etapas import ORDEM
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    agora = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES (?,?,?,?,?,?)",
                ("p1", "teste", "dirigindo", agora, agora, json.dumps({"envio_fechado": True, "pedido": {"texto": "corta o rapaziada"}})))
    banco.enfileirar(con, "direcao", "p1")
    ordem: list = []
    marcas: list = []

    def espiao(con_, projeto, versao, **k):
        marcas.append({"versao": versao, "na_transacao": con_.in_transaction, "na_transacao_arg": k.get("na_transacao")})
        ordem.append("marca")
        if cenario == "portao_muda_no_meio":
            monkeypatch.setenv("EDITOR_PORTAO", "0")       # o portão desliga entre a direção e o portão
    monkeypatch.setattr(pipeline, "cortes_pedidos", espiao)
    monkeypatch.setenv("EDITOR_PORTAO", "0" if cenario == "portao_desligado" else "1")

    def etapa(nome, saida):
        def f(ctx):
            ordem.append(nome)
            return dict(saida)
        return f
    falsas = {n: etapa(n, {"versao": "v1"} if n == "direcao" else {"aprovado": True} if n == "qa" else {}) for n in ORDEM}
    if cenario != "portao_nao_registrado":
        falsas["portao"] = etapa("portao", {"aprovado": True})
    monkeypatch.setattr(etapas, "_REGISTRO", falsas)
    monkeypatch.setattr(worker, "carregar_todas", lambda: falsas)
    n = 0
    while worker.rodar_um(con, cfg, None, "w") and n < 30:
        n += 1
    assert marcas == [{"versao": "v1", "na_transacao": False, "na_transacao_arg": False}], marcas
    seguinte = "portao" if cenario == "portao_ligado" else "montagem"
    assert ordem.index("direcao") < ordem.index("marca") < ordem.index(seguinte), ordem
    if cenario in ("portao_desligado", "portao_nao_registrado", "portao_muda_no_meio"):
        assert "portao" not in ordem, ordem


def test_contexto_qa_do_portao_leva_o_projeto_do_job(tmp_path, monkeypatch):
    """O portão (prevoo.etapa_portao) passa à conferência contexto_qa={"projeto": <projeto do job>} (nunca reaproveita o
    `contexto` da revisão de fatos); com ele, um EDL que diz ser de outro projeto (com pedido de corte) não vale."""
    import io

    from motor.etapas import corte_pedido as CP
    from motor.etapas import prevoo
    from motor.etapas import qa as QA
    from motor.etapas.qa import fala_cortada as FC
    edl = _sintetico(tmp_path / "f")
    CP.marcar(edl, ["corta o 'rapaziada'"], _fontes(edl))
    edl["projeto"] = "p_outro"
    arq = _banco(tmp_path, {"p_job": {"pedidos": _ped(("música mais alta", "aberto"))}, "p_outro": {"pedidos": _ped(("corta o 'rapaziada'", "aberto"))}})
    visto = {}

    def conferir_audio(e, cfg, **k):
        visto["contexto"] = k.get("contexto")
        c = _Conf(e, None, cfg=types.SimpleNamespace(banco=arq), projeto=None)
        c.contexto = k.get("contexto")                     # exatamente o que o portão passou
        visto["fc"] = FC.checar(c)
        return []
    monkeypatch.setattr(QA, "conferir_audio", conferir_audio)
    monkeypatch.setattr(prevoo, "montar_audio", lambda e, f, cfg, pasta: {"mix": str(pasta / "mix.wav"), "stems": {}, "s": 0})
    monkeypatch.setattr(prevoo, "preparar_edl", lambda e, f, cfg=None, contexto=None: (e, []))
    import motor.etapas as E
    monkeypatch.setattr(E, "ainda_e_minha", lambda ctx: None)

    class Arm(_Arm):
        def gravar(self, chave, buf):
            self._p(chave).parent.mkdir(parents=True, exist_ok=True)
            self._p(chave).write_bytes(buf.read() if isinstance(buf, io.BytesIO) else pathlib.Path(buf).read_bytes())
    arm = Arm(tmp_path / "arm")
    arm.gravar_json("saidas/p_job/v3/edl.json", edl)
    ctx = types.SimpleNamespace(projeto="p_job", alvo="v3", armazenamento=arm, cfg=types.SimpleNamespace(dados=tmp_path, nice=0),
                                con=None, progresso=lambda *a, **k: None)
    prevoo.etapa_portao(ctx)
    assert visto["contexto"] == {"projeto": "p_job"}, visto
    assert not visto["fc"]["valor"]["emendas_pedidas"] and visto["fc"]["valor"]["marcas_ignoradas"], visto["fc"]["detalhe"]


def test_contexto_da_conferencia_completa_leva_o_projeto(tmp_path):
    """qa.contexto_da_etapa passa o projeto do job (a conferência completa lê por ele os pedidos do dono)."""
    from motor.etapas import qa as QA
    con = _con({"pedidos": _ped(("corta o 'rapaziada'", "aberto"))}, pid="p_job")
    out = QA.contexto_da_etapa(con, _Arm(tmp_path), "p_job", "v1", {"voz": []})
    assert out.get("projeto") == "p_job"


FRASES_R4 = [   # (texto, o que tem de cortar ou None, palavras que nunca podem virar corte)
    ("o rapaziada é demais, tira", {"rapaziada"}, {"demais"}),
    ("o rapaziada é demais tira", {"rapaziada"}, {"demais"}),
    ("tira o rapaziada que é demais", {"rapaziada"}, {"demais"}),
    ("o rapaziada sai", {"rapaziada"}, set()),
    ("preciso que o rapaziada saia", {"rapaziada"}, {"preciso"}),
    ("o abraço fica mas o rapaziada sai", {"rapaziada"}, {"abraco"}),
    ("o abraço fica e o rapaziada sai", {"rapaziada"}, {"abraco"}),
    ("o rapaziada fica, o irmão sai", {"irmao"}, {"rapaziada"}),
    ("tira o rapaziada que fica melhor", {"rapaziada"}, {"melhor"}),
    ("a música sai mais alta", None, {"musica", "mais", "alta"}),
    ("o rapaziada é demais, mantém", None, {"rapaziada", "demais"}),
    ("não gostei do rapaziada, corta", {"rapaziada"}, set()),
]


@pytest.mark.parametrize("texto,esperado,proibidas", FRASES_R4)
def test_leitor_rodada_4(texto, esperado, proibidas):
    """«é» + predicado não é objeto; «sai/saia» fechando a oração é corte; «X fica» fechando a oração protege X."""
    from motor.etapas import corte_pedido as CP
    corta = {CP._n(w) for o in CP.objetos_de_corte([texto]) for w in o["palavras"]}
    assert not corta & proibidas, corta
    assert (not corta) if esperado is None else esperado <= corta, corta
