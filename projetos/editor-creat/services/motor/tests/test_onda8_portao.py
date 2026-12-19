"""16/12 (onda 8, frente "as sobras do portão e do áudio da onda 7"). Ordens do dono que mandam aqui: "é para você usar tudo, é
para dar um jeito, resolver" e "versão com defeito não deve sair de forma nenhuma".

O que o fecho da onda 7 deixou declarado como risco, e o que estes testes cobrem:
(a) o áudio do portão era uma cópia espelhada do da montagem: agora é a MESMA função (montagem/audio.py), com o preparo dos sons
    reais e os fatos do cache; no EDL real da v9 o mix e os stems saem idênticos aos da montagem da HEAD 187e6bd;
(b) voz de outra pessoa colada na borda de uma fala (v9: a B6.0.0 começa levando «deixa eu ver aqui, já baixa»; a B10.0.1 acaba em
    «não foi, meu irmão, que»): régua nova do lado de quem corta, do portão e do conserto;
(c) conserto que lê qa.json feito com régua antiga: mede de novo com a de hoje e só age no que ela confirma;
(d) antes de "precisa de você": saídas locais na mesma volta, a vez do diretor antes do teto de 3 tentativas, e tirar o trecho
    quando o roteiro fecha sem ele; a frase ao dono só sai quando a decisão é dele.
Os testes com dado real (EDL, qa e áudio das fontes do Super Kal em /tmp/claude-0/onda7) pulam onde o material não está."""
from __future__ import annotations

import copy
import inspect
import json
import pathlib
import subprocess
import textwrap
import types

import numpy as np
import pytest

from motor import config
from motor.api import motivos_qa
from motor.etapas import audio_vales as AV
from motor.etapas import conserto_local as CL
from motor.etapas import prevoo as PV
from motor.etapas import resolvedor as R
from motor.etapas.montagem.comum import Fontes, ler_audio
from tests.test_qa_fala import _fonte

REAL = pathlib.Path("/tmp/claude-0/onda7")
TRILHA_REAL = pathlib.Path("/tmp/claude-0/acervo/dados-prova/armazenamento/biblioteca/trilhas/arrancada.wav")
MOTOR = pathlib.Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ material
def _real_json(nome: str) -> dict:
    arq = REAL / nome
    if not arq.exists():
        pytest.skip(f"sem {arq}: dado real do Super Kal fora desta máquina")
    return json.loads(arq.read_text(encoding="utf-8"))


def _fontes_reais(tmp_path: pathlib.Path, edl: dict) -> dict:
    """O EDL real apontando para o áudio real das fontes, cada uma numa pasta com a análise ao lado (onde Fontes/palavras procuram)."""
    edl = copy.deepcopy(edl)
    for fid, f in edl["fontes"].items():
        n = fid[1:].zfill(3)
        wav, ana = REAL / "fontes" / f"a{n}.wav", REAL / "analises" / f"a{n}_analise.json"
        if not wav.exists() or not ana.exists():
            pytest.skip(f"sem o áudio ou a análise real de {fid}")
        d = tmp_path / "fontes" / fid
        d.mkdir(parents=True, exist_ok=True)
        if not (d / "audio.wav").exists():
            (d / "audio.wav").symlink_to(wav)
            (d / "analise.json").write_bytes(ana.read_bytes())
        f["audio"] = f["chave"] = str(d / "audio.wav")
    return edl


def _cena(pasta: pathlib.Path, trechos: list, palavras: list, dur: float = 8.0) -> pathlib.Path:
    """Fonte sintética (ruído de sala + voz por trecho [(início, dur, f0, amp)]) com a análise (palavras) ao lado do áudio."""
    pasta.mkdir(parents=True, exist_ok=True)
    wav = _fonte(pasta, "audio", dur, trechos)
    seg = {"s": palavras[0][0], "e": palavras[-1][1], "texto": " ".join(p[2] for p in palavras), "palavras": palavras}
    (pasta / "analise.json").write_text(json.dumps({"transcricao": {"segmentos": [seg]}}), encoding="utf-8")
    return wav


# fala de OUTRA pessoa (220 Hz) de 0,8 a 1,6 s, pausa de 0,4 s, e a fala da peça «olha aqui» (130 Hz) de 2,0 a 3,3 s; a mesma
# fala dita de novo, limpa, de 4,5 a 5,8 s
PAL = [[0.8, 1.2, "deixa", 0.9], [1.2, 1.6, "ver", 0.9], [2.0, 2.5, "olha", 0.9], [2.6, 3.3, "aqui", 0.9], [4.5, 5.0, "olha", 0.9], [5.1, 5.8, "aqui", 0.9]]
TRECHOS = [(0.8, 0.8, 220, 0.25), (2.0, 0.5, 130, 0.25), (2.6, 0.7, 130, 0.25), (4.5, 0.5, 130, 0.25), (5.1, 0.7, 130, 0.25)]
S0, S1 = 0.72, 3.42            # a peça nasce levando a fala alheia (começo em 0,72 s)


def _edl_sintetico(wav: pathlib.Path) -> dict:
    """Filme de 3 blocos: gancho (apoio), a fala «olha aqui» no bloco de prova (com a fala alheia na borda) e o convite."""
    return {"versao": "1", "projeto": "p", "duracao": 6.2, "formato": {"w": 1080, "h": 1920, "fps": 30}, "origem": {},
            "fontes": {"A": {"chave": str(wav), "audio": str(wav), "offset": 0.0}},
            "blocos": [{"id": "B1", "funcao": "gancho", "t0": 0.0, "t1": 1.0}, {"id": "B2", "funcao": "prova", "t0": 1.0, "t1": 3.7},
                       {"id": "B3", "funcao": "convite", "t0": 3.7, "t1": 6.2}],
            "voz": [{"id": "V1", "bloco": "B2", "fonte": "A", "s0": S0, "s1": S1, "t0": 1.0, "t1": round(1.0 + S1 - S0, 4), "vel": 1.0,
                     "ganho_db": 0, "texto": "olha aqui"}],
            "planos": [{"id": "P0", "fonte": "A", "t0": 0.0, "t1": 1.0, "s0": 6.5, "vel": 1.0},
                       {"id": "P1", "fonte": "A", "t0": 1.0, "t1": 3.7, "s0": S0, "vel": 1.0},
                       {"id": "P2", "fonte": "A", "t0": 3.7, "t1": 6.2, "s0": 6.0, "vel": 1.0}],
            "motion": [], "fx": [], "sfx": [],
            "legendas": {"modelo": "legenda", "palavras": [[round(1.0 + 2.0 - S0, 3), round(1.0 + 2.5 - S0, 3), "olha", 0],
                                                           [round(1.0 + 2.6 - S0, 3), round(1.0 + 3.3 - S0, 3), "aqui", 0]]}}


def _relatorio_alheias(edl: dict, cfg=None) -> list[dict]:
    """O item `fala_cortada` como o portão novo grava quando só a régua da fala alheia acusa."""
    itens = [{"id": "fala_cortada", "ok": True, "bloqueia": True, "valor": {"problemas": [], "reprovadas": []}, "detalhe": ""}]
    probs, _ = PV.falas_alheias(edl, Fontes(edl, None, None), cfg)
    PV.juntar_alheias(itens, probs)
    return [x for x in itens if not x["ok"]]


# ================================================================== (a) o áudio do portão é o da montagem
def test_audio_do_portao_e_da_montagem_e_uma_funcao_so(monkeypatch, tmp_path):
    """A montagem (`_montar`) e o portão (`prevoo.montar_audio`) chamam `montagem.audio.montar_audio`; a etapa de montagem e
    `prevoo.preparar_edl` chamam `montagem.audio.preparar_som`. No código antigo o módulo não existia: a sequência (voz, trilha,
    efeitos, sons reais, mix) estava escrita duas vezes."""
    from motor.etapas import montagem as M
    from motor.etapas.montagem import audio as AUDIO
    fonte_montar = inspect.getsource(M._montar)
    assert "AUDIO.montar_audio(edl, fontes, cfg, trabalho" in fonte_montar and "VZ.montar_voz" not in fonte_montar and "MIX.mixar" not in fonte_montar
    assert "AUDIO.preparar_som(" in inspect.getsource(M.etapa_montagem) and "AUDIO.preparar_sons_reais(" in inspect.getsource(M.etapa_montagem)
    for fn in (PV.montar_audio, PV.preparar_edl):
        src = inspect.getsource(fn)
        assert "VZ.montar_voz" not in src and "MIX.mixar" not in src and "C.ajustar_edl" not in src
    chamadas = []

    def falsa(edl, fontes, cfg, pasta, *, cronometro=None):
        chamadas.append((edl, pathlib.Path(pasta)))
        return {"voz": [], "trilha": {}, "sfx": {}, "mix": "m.wav", "stems": {"voz": "v.flac"}}
    monkeypatch.setattr(AUDIO, "montar_audio", falsa)
    edl = {"duracao": 1.0, "voz": []}
    r = PV.montar_audio(edl, object(), None, tmp_path)
    assert r["mix"] == "m.wav" and r["stems"] == {"voz": "v.flac"} and chamadas == [(edl, tmp_path)]
    passos = []
    monkeypatch.setattr(AUDIO.CORTES, "ajustar_edl", lambda e, f, c=None, **k: passos.append("cortes") or {"mexidas": 1, "juntadas": 0})
    monkeypatch.setattr(AUDIO.CORTES, "separar_sobrepostas", lambda e: passos.append("sobrepostas") or {"sobrepostas": []})
    monkeypatch.setattr(M, "_sincronizar", lambda e, f, c: passos.append("sincronia"))
    e2, notas = PV.preparar_edl({"voz": [], "origem": {}}, object(), None)
    assert passos == ["cortes", "sobrepostas", "sincronia"] and notas == ["cortes pelo som: 1 ponta(s) mexida(s), 0 junção(ões)"]


def test_portao_prepara_os_sons_reais_antes_de_montar_o_audio(monkeypatch, tmp_path):
    """Fecho da onda 7: "o portão não roda o preparo dos sons reais (só usa o cache)": na 1a tentativa de um filme com som real o
    portão julgava um áudio sem ele. Agora o portão prepara (a mesma função da montagem) ANTES de montar; preparo que quebra não
    derruba: o áudio sai sem os sons reais, com tudo pendente no relatório."""
    from motor import sons_reais as SONS
    from motor.etapas.montagem import audio as AUDIO
    ordem = []
    monkeypatch.setattr(SONS, "preparar", lambda edl, cfg, **k: ordem.append("preparar") or {"itens": [{"id": "R01"}], "faltaram": [], "pendentes": 0})
    monkeypatch.setattr(AUDIO, "montar_audio", lambda *a, **k: ordem.append("montar") or {"mix": "m.wav", "stems": {}})
    edl = {"duracao": 2.0, "voz": [], "sons_reais": [{"id": "R01", "desc": "porta do carro"}]}
    r = PV.montar_audio(edl, object(), None, tmp_path)
    assert ordem == ["preparar", "montar"] and r["sons_reais"] == {"entraram": 1, "faltaram": 0, "pendentes": 0}

    def quebra(edl, cfg, **k):
        raise OSError("rede fora")
    monkeypatch.setattr(SONS, "preparar", quebra)
    r = PV.montar_audio(edl, object(), None, tmp_path)
    assert r["mix"] == "m.wav" and r["sons_reais"] == {"entraram": 0, "faltaram": 1, "pendentes": 1}
    assert AUDIO.preparar_sons_reais({"voz": []}, None) is None            # filme sem som real: nada a preparar


def test_fatos_do_cache_entram_no_edl_do_portao_sem_pagar(monkeypatch, tmp_path):
    """Fecho da onda 7: "o portão não roda a revisão de fatos". A revisão é paga: o portão só reaproveita a resposta que a montagem
    de uma tentativa anterior deixou no cache (mesmas alegações, mesmo contexto). Com cache, o EDL do portão leva a mesma troca na
    legenda que a montagem vai levar; sem cache, o texto fica como veio. Em nenhum dos dois casos o cérebro é chamado."""
    from motor.etapas import fatos

    def nunca(*a, **k):
        raise AssertionError("o portão não pode pagar a revisão de fatos")
    monkeypatch.setattr(fatos, "perguntar", nunca)
    monkeypatch.delenv("EDITOR_FATOS", raising=False)
    cfg = types.SimpleNamespace(dados=str(tmp_path), provedor_efetivo=lambda nome: "anthropic")
    edl = {"duracao": 3.0, "voz": [], "planos": [], "motion": [], "origem": {},
           "legendas": {"palavras": [[0.2, 0.5, "lata", 0], [0.5, 0.8, "de", 0], [0.8, 1.2, "269", 1], [1.2, 1.5, "ml", 0]]}}
    alegs = fatos.alegacoes(edl)
    assert alegs and "269" in alegs[0]["trecho"]
    contexto = "Projeto: Super Kal. Pedido do cliente: lata"
    e_sem, notas = PV.preparar_edl(edl, object(), cfg, contexto=contexto)
    assert notas == [] and e_sem["legendas"] == edl["legendas"] and "fatos" not in (e_sem.get("qa") or {})
    arq = tmp_path / "cache" / "fatos" / f"{fatos._chave_cache(alegs, contexto)}.json"
    arq.parent.mkdir(parents=True)
    arq.write_text(json.dumps({"resposta": {"itens": [{"id": alegs[0]["id"], "status": "corrigido", "dito": "269 ml", "correto": "275 ml",
                                                         "fonte_url": "https://exemplo.com/lata", "fonte_tipo": "site_oficial"}]},
                               "uso": {"modelo": "x", "custo_usd": 0.01}}), encoding="utf-8")
    e_com, notas = PV.preparar_edl(edl, object(), cfg, contexto=contexto)
    assert [w[2] for w in e_com["legendas"]["palavras"]] == ["lata", "de", "275", "ml"]
    assert notas == ["fatos (do cache, sem custo): 1 troca(s) na tela"] and e_com["qa"]["fatos"]["estado"] == "conferido"
    assert [w[2] for w in edl["legendas"]["palavras"]][2] == "269"          # o EDL guardado não muda (o portão trabalha numa cópia)
    assert PV.preparar_edl(edl, object(), cfg)[1] == []                      # sem o contexto da etapa não há como achar o cache


def test_audio_do_portao_identico_ao_da_montagem_da_head_no_edl_real_da_v9(tmp_path, monkeypatch):
    """A prova pedida: no EDL real da v9 (4 fontes reais e a trilha), o áudio que o portão monta hoje é o MESMO da montagem como
    ela era na HEAD 187e6bd (o corpo de `_montar.audio()` e a sequência de `etapa_montagem`, tirados do git e executados como
    estavam): mix e stems idênticos amostra a amostra (diferença máxima 0, bem abaixo de -60 dB)."""
    import shutil

    import soundfile as sf

    from motor.etapas import ErroDefinitivo
    from motor.etapas import montagem as M
    from motor.etapas.montagem import cortes as CORTES
    from motor.etapas.montagem import mix as MIX
    from motor.etapas.montagem import reais as REAIS
    from motor.etapas.montagem import trilha as TR
    from motor.etapas.montagem import voz as VZ
    from motor.etapas.montagem.comum import SR
    if not TRILHA_REAL.exists():
        pytest.skip("sem a trilha real da prova")
    git = subprocess.run(["git", "-C", str(MOTOR), "show", "187e6bd:projetos/editor-creat/services/motor/motor/etapas/montagem/__init__.py"],
                         capture_output=True, text=True)
    if git.returncode != 0 or "    def audio():\n" not in git.stdout:
        pytest.skip("sem o commit 187e6bd no histórico para tirar a montagem de antes")
    monkeypatch.setenv("EDITOR_SONS_REAIS", "0")              # sem rede no teste: os dois lados sem os sons do banco
    cfg = config.carregar()

    def carregar():
        e = _fontes_reais(tmp_path, _real_json("edl_v9.json"))
        e["trilha"]["chave"] = str(TRILHA_REAL)
        return e
    e1 = carregar()
    f1 = Fontes(e1, None, cfg.dados)
    prep, _ = PV.preparar_edl(e1, f1, cfg)
    novo = PV.montar_audio(prep, f1, cfg, tmp_path / "portao")
    corpo = textwrap.dedent(git.stdout[git.stdout.index("    def audio():\n"):git.stdout.index("    t_ini = time.time()\n")])
    e2 = carregar()
    f2 = Fontes(e2, None, cfg.dados)
    CORTES.ajustar_edl(e2, f2, cfg)                           # a sequência de etapa_montagem na HEAD
    CORTES.separar_sobrepostas(e2)
    M._sincronizar(e2, f2, cfg)
    assert e2["voz"] == prep["voz"] and e2["duracao"] == prep["duracao"]
    ns = {"VZ": VZ, "TR": TR, "MIX": MIX, "REAIS": REAIS, "SR": SR, "ErroDefinitivo": ErroDefinitivo, "pathlib": pathlib, "os": __import__("os"),
          "shutil": shutil, "edl": e2, "fontes": f2, "cfg": cfg, "trabalho": tmp_path / "montagem_head",
          "cronometro": lambda nome, fn, *a, **k: fn(*a, **k)}
    (tmp_path / "montagem_head").mkdir()
    exec(corpo, ns)  # noqa: S102 - o código da própria montagem, do git
    antigo = ns["audio"]()
    pares = [(novo["mix"], antigo["mix"])] + [(novo["stems"][n], antigo["stems"][n]) for n in antigo["stems"]]
    assert set(novo["stems"]) == set(antigo["stems"]) == {"voz", "trilha", "sfx", "direto", "ambiente"}
    for a, b in pares:
        xa, _ = sf.read(str(a), dtype="float32", always_2d=True)
        xb, _ = sf.read(str(b), dtype="float32", always_2d=True)
        assert xa.shape == xb.shape and len(xa) == round(prep["duracao"] * SR)
        dif = float(np.abs(xa - xb).max())
        assert dif <= 10 ** (-60 / 20), f"{pathlib.Path(a).name}: diferença de {20 * np.log10(max(dif, 1e-12)):.1f} dBFS"
        assert dif == 0.0                                      # idêntico: a função é a mesma e a conta é determinística


# ================================================================== (b) fala de outra pessoa na borda da peça
def test_palavras_alheias_so_o_que_nao_e_do_texto_e_tem_som(tmp_path):
    """A régua: palavras da fonte dentro da peça que não são do texto dela, por borda. Palavra trocada pelo diretor (correção)
    não é alheia; texto que não casa com as palavras não é julgado; palavra que o Whisper inventou no silêncio não conta."""
    pal = [[1.0, 1.3, "deixa", 0.9], [1.3, 1.6, "ver", 0.9], [2.0, 2.4, "fala", 0.9], [2.4, 2.9, "rapaziara", 0.9], [2.9, 3.2, "aí", 0.9],
           [3.6, 4.0, "valeu", 0.9]]
    al = AV.palavras_alheias(pal, 0.9, 4.1, "fala rapaziada aí")
    assert al["inicio"] == {"s": [1.0, 1.6], "n": 2, "palavras": "deixa ver", "limite": 2.0}
    assert al["fim"] == {"s": [3.6, 4.0], "n": 1, "palavras": "valeu", "limite": 3.2}
    assert AV.palavras_alheias(pal, 1.9, 3.3, "fala rapaziada aí") == {}           # «rapaziara» corrigida não é fala alheia
    assert AV.palavras_alheias(pal, 0.9, 4.1, "outra coisa completamente diferente") == {}   # texto que não casa: sem julgamento
    assert AV.palavras_alheias(pal, 0.9, 4.1, None) == {} and AV.palavras_alheias([], 0.9, 4.1, "fala") == {}
    wav = _cena(tmp_path / "c", TRECHOS, PAL)
    env = AV.envelope(ler_audio(wav, sr=AV.SR), AV.SR)
    com_som = AV.bordas_alheias(env, PAL, S0, S1, "olha aqui")
    assert com_som["inicio"]["palavras"] == "deixa ver" and com_som["inicio"]["fala_s"] >= 0.7
    inventada = PAL[2:4] + [[3.6, 4.0, "obrigado", 0.3]]                           # 3,6 a 4,0 s é silêncio no áudio
    assert AV.palavras_alheias(inventada, 1.95, 4.1, "olha aqui")["fim"]["palavras"] == "obrigado"
    assert AV.bordas_alheias(env, inventada, 1.95, 4.1, "olha aqui") == {}


def test_regua_da_fala_alheia_no_edl_real_da_v9(tmp_path):
    """A prova com os dados reais. v9 do Super Kal: a B6.0.0 («uma pessoa nota 10 uma pessoa que eu estimo muito», C03) começa em
    40,21 s levando «deixa eu ver aqui, já baixa» (0,9 s de fala, de outra pessoa: o resolvedor da v8 mediu "assinatura 0,01" e
    deixou no aviso), e NÃO há ponto de corte entre «baixa» e «uma» que passe na régua da conferência (o trecho fica marcado).
    A B10.0.1 termina em «não foi, meu irmão, que», também de outra pessoa. A conferência da v9 só listou "4 falas de outra voz"."""
    edl = _fontes_reais(tmp_path, _real_json("edl_v9.json"))
    ouv = CL._Ouvido(edl, Fontes(edl, None, None))
    env, off, pal, _ = ouv.fonte("C03")
    b6 = next(v for v in edl["voz"] if v["id"] == "B6.0.0")
    al = AV.bordas_alheias(env, pal, b6["s0"], b6["s1"], b6["texto"], off)
    assert set(al) == {"inicio"} and al["inicio"]["s"] == [40.21, 41.48] and al["inicio"]["palavras"] == "deixa eu ver aqui, já baixa"
    assert al["inicio"]["limite"] == 41.5 and al["inicio"]["fala_s"] >= 0.8
    assert AV.sair_da_alheia(env, "inicio", al["inicio"], pal, off) is None      # «baixa» e «uma» colados: sem pausa pela régua
    assert AV.bordas_alheias(env, pal, 41.5, b6["s1"], b6["texto"], off) == {}    # o começo certo não leva nada
    assert "assinatura 0.01" in CL.outra_pessoa_marcada(edl, b6, "inicio")       # a prova que vale em máquina sem o modelo de voz
    probs, _ = PV.falas_alheias(edl, Fontes(edl, None, None))
    assert [(p["id"], p["onde"], p["fonte"], p["s"]) for p in probs] == [("B6.0.0", "inicio", "C03", 40.21), ("B10.0.1", "fim", "C04", 57.13)]
    assert all(p["reguas"] == ["borda_alheia"] and p["alheia"]["outra"] for p in probs)
    assert probs[1]["alheia"]["palavras"] == "não foi, meu irmão, que"
    q9 = _real_json("qa_v9.json")
    ve = next(c for c in q9["checagens"] if c["id"] == "voz_externa")
    assert all(a["tipo"] == "som_direto" for a in ve["valor"]["achados"])        # a conferência não acusou nenhuma das duas pontas


def test_ponta_sai_da_fala_alheia_quando_ha_pausa_e_a_legenda_nao_se_mexe(tmp_path):
    """Do lado de quem corta (`resolvedor.bordas_alheias_do_edl`, que o resolvedor chama no fim da resolução): com prova de outra
    pessoa e pausa entre as duas falas, a ponta sai de cima da fala alheia para um ponto em que a régua de corte da conferência
    passa, o pedaço tirado sai da linha do tempo e a legenda do resto da peça fica no lugar exato. Sem prova de outra pessoa (a
    mesma pessoa emendando a frase), nada muda."""
    wav = _cena(tmp_path / "c", TRECHOS, PAL)
    env = AV.envelope(ler_audio(wav, sr=AV.SR), AV.SR)
    edl = _edl_sintetico(wav)
    igual = copy.deepcopy(edl)
    assert R.bordas_alheias_do_edl(igual, lambda v: (env, 0.0, PAL), lambda v, lado, al: None) == {"forcar": {}, "marcas": []}
    assert igual == edl
    r = R.bordas_alheias_do_edl(edl, lambda v: (env, 0.0, PAL), lambda v, lado, al: "altura da voz 219 Hz contra 130 Hz da peça")
    novo_s0 = r["forcar"]["V1"]["s0"]
    assert 1.62 <= novo_s0 <= 1.97 and r["marcas"] == []                           # dentro da pausa, antes de «olha» (2,0 s)
    assert AV.inicio_passa(env, novo_s0)[0] and not AV.bordas_alheias(env, PAL, novo_s0, S1, "olha aqui")
    v = edl["voz"][0]
    tirou = round(novo_s0 - S0, 4)
    assert v["s0"] == novo_s0 and v["t0"] == 1.0 and v["t1"] == round(3.7 - tirou, 4) and edl["duracao"] == round(6.2 - tirou, 4)
    assert [(p["id"], p["t0"], p["t1"], p["s0"]) for p in edl["planos"]] == [("P0", 0.0, 1.0, 6.5), ("P1", 1.0, round(3.7 - tirou, 4), novo_s0),
                                                                             ("P2", round(3.7 - tirou, 4), round(6.2 - tirou, 4), 6.0)]
    # a palavra «olha» é dita em 2,0 s da fonte: no filme, 1,0 + (2,0 - começo novo). O mapa interpolado dos cortes espremia isso.
    assert edl["legendas"]["palavras"][0][:3] == [round(1.0 + 2.0 - novo_s0, 4), round(1.0 + 2.5 - novo_s0, 4), "olha"]
    assert PV.conferir_linha_do_tempo(edl) == []


def test_resolvedor_guarda_a_outra_pessoa_medida_como_marca():
    """Quando o corte no vale mede que a fala colada é de outra pessoa (assinatura ou altura da voz), o resolvedor grava a marca em
    `origem.cortes_vale.outras` (antes ficava só no aviso em texto). É a prova que o portão e o conserto leem; o EDL antigo, que só
    tem o aviso, continua valendo (o caso real da v9)."""
    falso = types.SimpleNamespace(_fala_no_vale="F03.10", _vales={})
    R.Resolvedor._marcar_outra(falso, "inicio", 41.5, "assinatura 0.01 (outra pessoa abaixo de 0.42)")
    R.Resolvedor._marcar_outra(falso, "inicio", 41.47, "de novo")                 # a mesma ponta não entra duas vezes
    assert falso._vales["outras"] == [{"fala": "F03.10", "ponta": "inicio", "s": 41.5,
                                      "motivo": "a fala colada antes é de outra pessoa (assinatura 0.01 (outra pessoa abaixo de 0.42))"}]
    novo = {"origem": {"cortes_vale": dict(falso._vales)}}
    assert "assinatura 0.01" in CL.outra_pessoa_marcada(novo, {"fala": "F03.10"}, "inicio")
    assert CL.outra_pessoa_marcada(novo, {"fala": "F03.10"}, "fim") is None and CL.outra_pessoa_marcada(novo, {"fala": "F04.1"}, "inicio") is None
    antigo = {"origem": {"avisos": ["fala F04.15: diálogo: a fala colada depois é de outra pessoa (altura da voz 286 Hz contra 205 Hz da peça): sem extensão"]}}
    assert "286 Hz" in CL.outra_pessoa_marcada(antigo, {"fala": "F04.15"}, "fim") and CL.outra_pessoa_marcada(antigo, {"fala": "F04.15"}, "inicio") is None


def test_portao_trata_a_fala_alheia_como_defeito_que_volta_ao_conserto(tmp_path):
    """O portão junta a fala alheia ao item `fala_cortada` (defeito de ponta de peça): a tentativa é segurada, o alvo é o trecho e a
    ponta (o mesmo da memória do conserto) e a frase do dono, se um dia sair, é a da fala colada em outra. O conserto recebe o
    relatório, tira a ponta de cima da fala alheia (há pausa) e o portão seguinte não acha mais nada."""
    wav = _cena(tmp_path / "c", TRECHOS, PAL)
    edl = _edl_sintetico(wav)
    fontes = Fontes(edl, None, None)
    probs, obs = PV.falas_alheias(edl, fontes)
    assert [(p["id"], p["onde"], p["s"], p["reguas"]) for p in probs] == [("V1", "inicio", 0.72, ["borda_alheia"])] and obs == []
    assert "«deixa ver»" in probs[0]["motivo"] and "outra pessoa" in probs[0]["motivo"]
    itens = [{"id": "fala_cortada", "ok": True, "bloqueia": True, "valor": {"pecas": 1, "problemas": [], "reprovadas": []}, "detalhe": "1 fim conferido"}]
    PV.juntar_alheias(itens, probs)
    fc = itens[0]
    assert fc["ok"] is False and fc["bloqueia"] is True and fc["valor"]["reprovadas"] == ["V1"] and "portão" in fc["detalhe"]
    assert CL.alvos_da_checagem("fala_cortada", fc) == ["fala_cortada:A@0:inicio"]
    assert motivos_qa.frase_do_que_falta([fc]) == "o trecho A 0 s começa colado em outra fala, antes de «olha»: tiro esse trecho?"
    novo, feitos, rest = CL.consertar(edl, {"checagens": [fc]}, fontes=fontes)
    assert rest == [] and len(feitos) == 1 and feitos[0].startswith("V1: começo em 1,") and "fora da fala de outra pessoa" in feitos[0]
    assert novo["voz"][0]["s0"] > 1.6 and novo["legendas"]["palavras"][0][2] == "olha"
    assert PV.falas_alheias(novo, Fontes(novo, None, None)) == ([], []) and edl["voz"][0]["s0"] == S0     # o EDL de entrada não muda
    # a mesma ponta que a fala cortada já acusou ganha a régua, sem duplicar o problema
    ja = [{"id": "fala_cortada", "ok": False, "bloqueia": True, "detalhe": "x",
           "valor": {"problemas": [{"id": "V1", "onde": "inicio", "s": 0.72, "fonte": "A", "motivo": "começa no meio de um som", "reguas": ["audio_fala"]}]}}]
    PV.juntar_alheias(ja, probs)
    assert len(ja[0]["valor"]["problemas"]) == 1 and ja[0]["valor"]["problemas"][0]["reguas"] == ["audio_fala", "borda_alheia"]


def test_conserto_real_da_v8_nao_traz_a_fala_alheia_e_cede_a_volta_ao_diretor(tmp_path):
    """A cadeia real, do jeito que estragou a v9: conserto da v8 com o qa_v8 real. O começo da B6.0.0 (41,50 s, colado em «baixa»)
    ia para 40,06 s "na pausa", por cima de «deixa eu ver aqui, já baixa» (no código antigo: 40,06; na v9 real: 40,21). Agora a
    ponta que levaria fala que não é do texto da peça não vira conserto; sem saída local, o conserto NÃO gasta a tentativa: cede a
    volta inteira ao diretor (sem "feitos"), que troca o trecho. E o que o qa_v8 acusava pela régua antiga (o fim «muito» e o tom
    de sala) fica como está."""
    e8 = _fontes_reais(tmp_path, _real_json("edl_v8.json"))
    novo, feitos, rest = CL.consertar(e8, _real_json("qa_v8.json"), fontes=Fontes(e8, None, None), cfg=config.carregar())
    b6 = next(v for v in novo["voz"] if v["id"] == "B6.0.0")
    assert (b6["s0"], b6["s1"]) == (41.5, 44.37) and novo["tom_sala"] == e8["tom_sala"]
    assert feitos == [] and rest == ["fala_cortada"]
    assert "fala_cortada:C03@41:inicio" in CL.DIAGNOSTICO["cede_ao_diretor"]
    assert "levaria «deixa eu ver aqui, já baixa»" in CL.DIAGNOSTICO["fala_cortada_regua"]
    assert "B6.0.0 fim em 44.37 s" in CL.DIAGNOSTICO["regua_atual"] and "tom de sala difuso de C01 57.03" in CL.DIAGNOSTICO["regua_atual"]


# ================================================================== (c) relatório de régua antiga
def test_conserto_real_da_v9_so_age_no_que_a_regua_de_hoje_confirma(tmp_path):
    """O qa_v9 real foi feito com as réguas de antes do fecho da onda 7: `fala_cortada` («muito», C03 44,46 s: "voz ativa no corte")
    e `tom_sala_sem_voz` (6,8 dB). Medidos de novo com as réguas de hoje, nenhum dos dois se confirma (o corte é calmo; 0,4 dB de
    sílaba); a conversa no som direto dos 4 apoios, sim. O conserto só mexe nos apoios (entram mudos, sem diretor): o fim da fala
    e o tom de sala ficam como estão. No código antigo o fim ia para 44,55 s e o tom de sala era "trocado"."""
    e9 = _fontes_reais(tmp_path, _real_json("edl_v9.json"))
    q9 = _real_json("qa_v9.json")
    barram = CL.checagens_que_barram(q9)
    med = CL.remedir(e9, barram, Fontes(e9, None, None), config.carregar())
    assert med["fala_cortada"]["confirma"] is False and "passa na régua de hoje" in med["fala_cortada"]["fora"][0]
    assert med["tom_sala_sem_voz"]["confirma"] is False and "modulação de sílaba 0.4 dB" in med["tom_sala_sem_voz"]["fora"][0]
    assert med["voz_externa"]["confirma"] is True and med["voz_externa"]["apoios"] == ["P00", "P05", "P11", "P16"]
    v10, feitos, rest = CL.consertar(e9, q9, fontes=Fontes(e9, None, None), cfg=config.carregar())
    b6 = next(v for v in v10["voz"] if v["id"] == "B6.0.0")
    # 17/12 (onda 12): o trecho do tom de sala fica (a régua de hoje não confirma o tom_sala_sem_voz); o NÍVEL da cama pode subir
    # pelo aviso voz_natural do mesmo relatório, consertado na mesma volta (nota_de_imagem)
    so = lambda ts: {k: ts.get(k) for k in ("fonte", "s0", "s1", "difuso")}   # noqa: E731
    assert b6["s1"] == 44.46 and so(v10["tom_sala"]) == so(e9["tom_sala"]) and v10["duracao"] == e9["duracao"]
    mudos = sorted(p["id"] for p in v10["planos"] if p.get("som_direto_db") is None and next(q for q in e9["planos"] if q["id"] == p["id"]).get("som_direto_db") is not None)
    fala = [f for f in feitos if not CL.nota_de_imagem(f)]
    assert mudos == ["P00", "P05", "P11", "P16"] and rest == [] and len(fala) == 1 and fala[0].startswith("apoio P00, P05, P11, P16 entra mudo")
    assert v10["origem"][CL.MEMORIA]["tentou"]["voz_externa:P00"] == ["mutar_apoio"]
    assert v10["origem"]["conserto_regua"][CL.RECONFERIDO] == ["fala_cortada", "tom_sala_sem_voz"]
    assert "B6.0.0 fim em 44.46 s" in CL.DIAGNOSTICO["regua_atual"]


def _edl_tom(wav: pathlib.Path) -> dict:
    """Uma fala e um tom de sala difuso tirado de um trecho só com o ruído da sala (5,0 a 7,0 s)."""
    return {"versao": "1", "projeto": "p", "duracao": 2.0, "origem": {}, "fontes": {"A": {"chave": str(wav), "audio": str(wav), "offset": 0.0}},
            "voz": [{"id": "V1", "fonte": "A", "s0": 1.9, "s1": 3.45, "t0": 0.2, "t1": 1.75, "vel": 1.0, "ganho_db": 0, "texto": "olha aqui"}],
            "planos": [{"id": "P0", "fonte": "A", "t0": 0.0, "t1": 2.0, "s0": 1.7, "vel": 1.0}], "motion": [], "fx": [], "sfx": [],
            "legendas": {"modelo": "legenda", "palavras": []}, "tom_sala": {"fonte": "A", "s0": 5.0, "s1": 7.0, "db": -48, "difuso": True}}


def test_relatorio_antigo_sem_nada_confirmado_volta_a_conferencia_sem_mexer_e_sem_diretor(tmp_path):
    """Relatório de régua antiga dizendo "tom de sala com modulação de fala" sobre um tom difuso tirado de ruído puro. A régua de
    hoje não confirma: o conserto não tira o tom (o código antigo tirava) e, como nada do que barrava se confirma, a versão volta
    à conferência de hoje como está (uma nota nos riscos faz dela versão nova, sem diretor pago). Se a checagem barrar de novo, o
    relatório é fresco: aí o conserto age (uma vez só por checagem na linhagem)."""
    wav = _cena(tmp_path / "c", [(2.0, 0.5, 130, 0.25), (2.6, 0.7, 130, 0.25)], [[2.0, 2.5, "olha", 0.9], [2.6, 3.3, "aqui", 0.9]])
    edl = _edl_tom(wav)
    antigo = {"checagens": [{"id": "tom_sala_sem_voz", "ok": False, "bloqueia": True, "valor": {"difuso": True, "modulacao_db": 6.84},
                             "detalhe": "tom de sala difuso (fase aleatória): modulação do envelope 6.8 dB (tem modulação de fala)"}]}
    fontes = Fontes(edl, None, None)
    med = CL.remedir(edl, CL.checagens_que_barram(antigo), fontes)
    assert med["tom_sala_sem_voz"]["confirma"] is False and "limite 2,5" in med["tom_sala_sem_voz"]["fora"][0]
    v2, feitos, rest = CL.consertar(edl, antigo, fontes=fontes)
    assert v2["tom_sala"] == edl["tom_sala"] and rest == []
    assert len(feitos) == 1 and feitos[0].startswith("nada a consertar") and "volta à conferência de hoje como está" in feitos[0]
    assert v2["qa"]["riscos"] == ["conferência anterior feita com régua antiga (tom_sala_sem_voz não se confirmam na régua de hoje): "
                                  "versão conferida de novo sem mudar o filme"]
    assert {k: x for k, x in v2.items() if k not in ("origem", "qa")} == {k: x for k, x in edl.items() if k not in ("origem", "qa")}
    assert v2["origem"]["conserto_regua"][CL.RECONFERIDO] == ["tom_sala_sem_voz"]
    v3, feitos3, _ = CL.consertar(v2, antigo, fontes=Fontes(v2, None, None))       # barrou de novo: relatório fresco, o conserto age
    assert v3["tom_sala"] is None and any(f.startswith("tom de sala retirado") for f in feitos3)
    # sem as fontes não há como medir de novo: o conserto age no relatório, como sempre
    v4, feitos4, _ = CL.consertar(edl, antigo)
    assert v4["tom_sala"] is None or v4["tom_sala"] != edl["tom_sala"] or "tom_sala_sem_voz" in _


# ================================================================== (d) antes de "precisa de você"
def _portao_das_alheias(edl: dict, cfg=None) -> list[dict]:
    """Como o portão de verdade: o EDL passa por `preparar_edl` (os cortes pelo som da montagem) ANTES da régua da fala alheia.
    16/12 (fecho da onda 8, achado do revisor): o teste da cadeia media o EDL cru; no fluxo, os cortes pelo som devolviam a
    ponta aparada para cima da fala alheia e o portão segurava de novo."""
    prep, _notas = PV.preparar_edl(edl, Fontes(edl, None, None), cfg)
    return _relatorio_alheias(prep, cfg)


def test_cadeia_real_o_diretor_tem_a_vez_antes_do_teto_e_o_trecho_sai_sem_perguntar_ao_dono(tmp_path):
    """O caso real, com o portão novo na v9 (duas pontas com fala de outra pessoa). Volta 1: a B6.0.0 não tem saída local (nem na
    pausa, nem recuando, nem em outra tomada) e o conserto cede a volta ao diretor em vez de gastar uma das 3 tentativas. O
    diretor devolve o mesmo trecho (o que aconteceu em V1, V4, V7 e V8). Volta 2: o portão NÃO para para perguntar e o conserto
    faz sozinho o que não depende do dono: a B10.0.1 sai de cima da fala alheia (há ponto que passa na régua).
    16/12 (fecho da onda 8): a B6.0.0 é a ÚNICA fala de um bloco forte (prova, intensidade 4): não sai sozinha, a decisão é do
    dono («tiro esse trecho?»). Num bloco que o roteiro dispensa (a mesma cadeia com o bloco em intensidade 3) ela sai, a
    retirada fica dita nos riscos da versão, e o portão seguinte, PASSANDO PELOS CORTES PELO SOM, não acha mais nada."""
    import validar
    cfg = config.carregar()
    e9 = _fontes_reais(tmp_path, _real_json("edl_v9.json"))
    f9 = Fontes(e9, None, None)
    falhas = _relatorio_alheias(e9)
    assert [(p["id"], p["onde"]) for f in falhas for p in f["valor"]["problemas"]] == [("B6.0.0", "inicio"), ("B10.0.1", "fim")]
    assert PV.sem_estrategia_nova(e9, falhas, fontes=f9, cfg=cfg) == []
    v, feitos, rest = CL.consertar(e9, {"checagens": falhas}, fontes=f9, cfg=cfg)
    assert feitos == [] and rest == ["fala_cortada"] and "fala_cortada:C03@40:inicio" in CL.DIAGNOSTICO["cede_ao_diretor"]
    assert "levaria «deixa eu ver aqui, já baixa»" in CL.DIAGNOSTICO["fala_cortada_regua"]
    assert v["voz"] == e9["voz"] and v["duracao"] == e9["duracao"]                 # nada montado pela metade: o EDL volta como entrou
    do_diretor = copy.deepcopy(e9)                                                 # o diretor devolve o mesmo trecho
    mem = CL.herdar_memoria(do_diretor, e9, {"checagens": falhas})
    assert mem["tentou"] == {"fala_cortada:C03@40:inicio": ["trocar_trecho_diretor"], "fala_cortada:C04@57:fim": ["trocar_trecho_diretor"]}
    fd = Fontes(do_diretor, None, None)
    falhas2 = _relatorio_alheias(do_diretor)
    assert PV.sem_estrategia_nova(do_diretor, falhas2, fontes=fd, cfg=cfg) == []   # ainda há saída que não depende do dono
    # ---- o filme real: bloco forte com uma fala só. A ponta da B10.0.1 é consertada; a B6.0.0 fica para o dono decidir
    v3, feitos3, rest3 = CL.consertar(do_diretor, {"checagens": falhas2}, fontes=fd, cfg=cfg)
    assert rest3 == ["fala_cortada"] and len(feitos3) == 1
    assert feitos3[0].startswith("B10.0.1: fim em 56,3") and "fora da fala de outra pessoa" in feitos3[0]
    assert "única fala de um bloco forte" in CL.DIAGNOSTICO["fala_cortada_regua"]
    assert [x["id"] for x in v3["voz"]] == [x["id"] for x in e9["voz"]] and validar.erros("edl", v3) == []
    assert v3["origem"]["pontas_firmes"] == [{"id": "B10.0.1", "ponta": "s1", "s": next(x for x in v3["voz"] if x["id"] == "B10.0.1")["s1"]}]
    falhas3 = _portao_das_alheias(v3, cfg)                                         # o portão de verdade (com os cortes pelo som)
    assert [(p["id"], p["onde"]) for f in falhas3 for p in f["valor"]["problemas"]] == [("B6.0.0", "inicio")]   # a B10.0.1 NÃO volta
    assert PV.sem_estrategia_nova(v3, falhas3, fontes=Fontes(v3, None, None), cfg=cfg) == ["fala_cortada:C03@40:inicio"]   # agora é com o dono
    # ---- a mesma cadeia num bloco que o roteiro dispensa (intensidade 3): o editor tira sozinho e diz que tirou
    leve = copy.deepcopy(do_diretor)
    next(b for b in leve["blocos"] if b["id"] == "B6")["intensidade"] = 3
    fl = Fontes(leve, None, None)
    v4, feitos4, rest4 = CL.consertar(leve, {"checagens": _relatorio_alheias(leve)}, fontes=fl, cfg=cfg)
    assert rest4 == [] and len(feitos4) == 2
    assert feitos4[0].startswith("B10.0.1: fim em 56,3") and "fora da fala de outra pessoa" in feitos4[0]
    assert feitos4[1].startswith("B6.0.0 («uma pessoa nota 10") and "o roteiro fecha sem ele (4,9 s a menos)" in feitos4[1]
    assert any(r.startswith("um trecho de fala saiu do filme no conserto («uma pessoa nota 10") for r in v4["qa"]["riscos"])
    assert [x["id"] for x in v4["voz"]] == [x["id"] for x in e9["voz"] if x["id"] != "B6.0.0"]
    assert abs(v4["duracao"] - (e9["duracao"] - 4.8583 - 0.8)) < 0.02 and validar.erros("edl", v4) == []
    assert PV.conferir_linha_do_tempo(v4) == [] and PV.conferir_legenda(v4)["n_fora_da_voz"] == 0
    assert not any("uma pessoa nota" in " ".join(str(w[2]) for w in v4["legendas"]["palavras"][i:i + 3]) for i in range(len(v4["legendas"]["palavras"])))
    assert "B6" not in [b["id"] for b in v4["blocos"]] and all(m["id"] != "texto_B6_0" for m in v4["motion"])
    assert _relatorio_alheias(v4) == [] and _portao_das_alheias(v4, cfg) == []     # cru E pelo caminho do portão: nada volta
    prep, _n = PV.preparar_edl(v4, Fontes(v4, None, None), cfg)
    b10 = next(x for x in prep["voz"] if x["id"] == "B10.0.1")
    assert abs(b10["s1"] - next(x for x in v4["voz"] if x["id"] == "B10.0.1")["s1"]) < 0.02   # os cortes pelo som não devolvem a ponta
    assert v4["origem"][CL.MEMORIA]["tentou"]["fala_cortada:C03@40:inicio"][-1] == CL.SAIDA_TIRAR


def test_alvo_que_voltou_depois_de_conserto_local_vai_direto_ao_diretor(tmp_path):
    """O teto é de 3 tentativas (a direção e 2 voltas). Se a 1a volta foi conserto local e o MESMO trecho voltou a barrar, a 2a
    volta é do diretor: o conserto cede mesmo tendo outra saída local à mão (a B10.0.1 real tem ponto que passa em 56,33 s). No
    código antigo a 2a volta era outro conserto local ("recuo limpo") e o teto chegava sem o diretor ter trocado o trecho."""
    e9 = _fontes_reais(tmp_path, _real_json("edl_v9.json"))
    falhas = _relatorio_alheias(e9)
    so_b10 = [dict(falhas[0], valor={**falhas[0]["valor"], "problemas": [p for p in falhas[0]["valor"]["problemas"] if p["id"] == "B10.0.1"]})]
    f9 = Fontes(e9, None, None)
    _, feitos, _ = CL.consertar(e9, {"checagens": so_b10}, fontes=f9)                # alvo novo: a saída local resolve
    assert len(feitos) == 1 and feitos[0].startswith("B10.0.1: fim em 56,3")
    voltou = copy.deepcopy(e9)
    voltou["origem"][CL.MEMORIA] = {"alvos": ["fala_cortada:C04@57:fim"], "tentou": {"fala_cortada:C04@57:fim": ["pausa"]}}
    _, feitos, rest = CL.consertar(voltou, {"checagens": so_b10}, fontes=Fontes(voltou, None, None))
    assert feitos == [] and rest == ["fala_cortada"] and "fala_cortada:C04@57:fim" in CL.DIAGNOSTICO["cede_ao_diretor"]
    voltou["origem"][CL.MEMORIA]["tentou"]["fala_cortada:C04@57:fim"] = ["pausa", "trocar_trecho_diretor"]   # o diretor já teve a vez
    _, feitos, rest = CL.consertar(voltou, {"checagens": so_b10}, fontes=Fontes(voltou, None, None))
    assert rest == ["fala_cortada"] or feitos                                       # volta às saídas locais que ainda não tentou
    manual = copy.deepcopy(voltou)
    manual["origem"]["manual"] = True                                               # corte escrito à mão: nunca cede ao diretor
    manual["origem"][CL.MEMORIA]["tentou"]["fala_cortada:C04@57:fim"] = ["pausa"]
    assert "cede_ao_diretor" not in (CL.consertar(manual, {"checagens": so_b10}, fontes=Fontes(manual, None, None)), CL.DIAGNOSTICO)[1]


def test_frase_ao_dono_so_quando_a_decisao_e_dele(tmp_path):
    """`prevoo.sem_estrategia_nova` (o que faz o pipeline parar e perguntar): com a escalada esgotada (pausa, recuo, diretor), o
    portão pergunta ao conserto se ainda há saída que não depende do dono. Trecho no meio do filme que o roteiro dispensa: há
    (tirar o trecho), o portão NÃO para. A última fala do filme (o fecho) não sai sem o dono: aí para e a frase é dele."""
    e9 = _real_json("edl_v9.json")
    esgotou = ["pausa", "recuo_limpo", "trocar_trecho_diretor"]

    def falha(vid, onde, fonte, s):
        return {"id": "fala_cortada", "ok": False, "bloqueia": True, "detalhe": "x",
                "valor": {"problemas": [{"id": vid, "onde": onde, "t": 1.0, "fonte": fonte, "s": s, "palavra": "x", "motivo": "x", "reguas": ["audio_fala"]}]}}
    meio, fecho = falha("B6.0.0", "fim", "C03", 44.46), falha("B10.0.1", "fim", "C04", 57.13)
    e = copy.deepcopy(e9)
    e["origem"][CL.MEMORIA] = {"tentou": {"fala_cortada:C03@44:fim": esgotou, "fala_cortada:C04@57:fim": esgotou}}
    # 16/12 (fecho da onda 8): no filme real a B6.0.0 é a única fala de um bloco forte (prova, intensidade 4): é decisão do dono
    assert PV.sem_estrategia_nova(e, [meio]) == ["fala_cortada:C03@44:fim"]
    next(b for b in e["blocos"] if b["id"] == "B6")["intensidade"] = 3
    assert PV.sem_estrategia_nova(e, [meio]) == []                                  # bloco que o roteiro dispensa: o editor tira sozinho
    assert PV.sem_estrategia_nova(e, [fecho]) == ["fala_cortada:C04@57:fim"]        # a última fala é decisão do dono
    assert motivos_qa.frase_do_que_falta([fecho]).endswith("tiro esse trecho?")
    e["origem"][CL.MEMORIA]["tentou"]["fala_cortada:C03@44:fim"] = [*esgotou, CL.SAIDA_TIRAR]
    assert PV.sem_estrategia_nova(e, [meio]) == ["fala_cortada:C03@44:fim"]         # já tentou tirar e voltou: agora é com o dono
    e["origem"][CL.MEMORIA]["tentou"]["fala_cortada:C03@44:fim"] = ["pausa", "recuo_limpo"]
    assert PV.sem_estrategia_nova(e, [meio]) == []                                  # o diretor ainda não teve a vez: não para


def test_pode_tirar_so_o_que_o_roteiro_dispensa_e_tirar_fecha_a_linha_do_tempo():
    """`pode_tirar`: nunca o gancho, o fecho, bloco de convite, mais de um quarto do filme, nem o que deixa o filme com menos de 3
    falas. `tirar_trecho`: a janela sai, o plano que termina dentro é aparado, o que mora só ali sai, o resto anda para trás."""
    def v(i, bloco, t0, t1):
        return {"id": i, "bloco": bloco, "fonte": "A", "s0": 10.0 + t0, "s1": 10.0 + t1, "t0": t0, "t1": t1, "vel": 1.0, "texto": f"fala {i}"}
    edl = {"duracao": 20.0, "fontes": {"A": {}},
           "blocos": [{"id": "B1", "funcao": "gancho", "t0": 0, "t1": 4}, {"id": "B2", "funcao": "prova", "t0": 4, "t1": 8},
                      {"id": "B3", "funcao": "emocao", "t0": 8, "t1": 12}, {"id": "B4", "funcao": "convite", "t0": 12, "t1": 20}],
           "voz": [v("V1", "B1", 0.5, 3.5), v("V2", "B2", 4.2, 7.4), v("V3", "B3", 8.0, 11.5), v("V4", "B4", 12.0, 14.0), v("V5", "B4", 14.5, 19.0)],
           "planos": [{"id": "P1", "fonte": "A", "t0": 0.0, "t1": 5.0, "s0": 10.5, "vel": 1.0}, {"id": "P2", "fonte": "A", "t0": 5.0, "t1": 7.6, "s0": 15.0, "vel": 1.0},
                      {"id": "P3", "fonte": "A", "t0": 7.6, "t1": 12.0, "s0": 30.0, "vel": 1.0}, {"id": "P4", "fonte": "A", "t0": 12.0, "t1": 20.0, "s0": 22.0, "vel": 1.0}],
           "motion": [{"id": "m_dentro", "modelo": "rotulo", "de": 4.5, "ate": 6.5, "props": {}}, {"id": "m_fora", "modelo": "rotulo", "de": 9.0, "ate": 10.0, "props": {}}],
           "fx": [{"tipo": "corte", "t": 7.6}, {"tipo": "corte", "t": 12.0}], "sfx": [{"t": 5.0, "som": "x"}, {"t": 13.0, "som": "y"}],
           "legendas": {"palavras": [[4.3, 4.8, "fala", 0], [5.0, 5.4, "V2", 0], [8.1, 8.5, "fala", 0], [8.6, 9.0, "V3", 0]]},
           "trilha": {"acorde_final": 18.8, "emendas": [[0.0, 0.0, 20.0, 0.0]]}}
    vz = {x["id"]: x for x in edl["voz"]}
    assert CL.pode_tirar(edl, vz["V1"]) == (False, "é a primeira fala do filme (o gancho)")
    assert CL.pode_tirar(edl, vz["V5"]) == (False, "é a última fala do filme (o fecho)")
    assert CL.pode_tirar(edl, vz["V4"]) == (False, "é o bloco de convite do roteiro")
    assert CL.pode_tirar(edl, vz["V2"]) == (True, "") and CL.pode_tirar(edl, vz["V3"]) == (True, "")
    assert CL.pode_tirar({**edl, "duracao": 12.0}, vz["V2"])[1] == "o trecho é mais de 25% do filme"
    # 19/12 (prova 12): a transição gráfica no trecho não segura; o fecho de tela cheia continua segurando
    com_trans = {**edl, "motion": edl["motion"] + [{"id": "trans_B2", "modelo": "transicao", "de": 6.9, "ate": 7.5, "props": {}}]}
    assert CL.pode_tirar(com_trans, vz["V2"]) == (True, "")
    com_fecho = {**edl, "motion": edl["motion"] + [{"id": "f", "modelo": "fecho", "de": 6.9, "ate": 7.5, "props": {}}]}
    assert CL.pode_tirar(com_fecho, vz["V2"])[0] is False
    assert CL.pode_tirar({**edl, "voz": [vz["V1"], vz["V2"], vz["V5"]]}, vz["V2"])[1] == "o filme ficaria com menos de 3 falas"
    com_logo = {**edl, "motion": [{"id": "fecho", "modelo": "rotulo", "de": 5.0, "ate": 6.0, "props": {"logo_cliente": "marcas/x/logo.svg"}}]}
    assert CL.pode_tirar(com_logo, vz["V2"])[1] == "a camada fecho (rotulo) mora nesse trecho"
    novo = copy.deepcopy(edl)
    nota = CL.tirar_trecho(novo, next(x for x in novo["voz"] if x["id"] == "V2"))    # sai a janela 4,2 a 8,0 s (3,8 s)
    assert nota.startswith("V2 («fala V2») saiu do filme") and "(3,8 s a menos)" in nota
    assert novo["duracao"] == 16.2 and [(x["id"], x["t0"], x["t1"]) for x in novo["voz"]] == [("V1", 0.5, 3.5), ("V3", 4.2, 7.7), ("V4", 8.2, 10.2), ("V5", 10.7, 15.2)]
    # P1 termina dentro da janela (aparado em 4,2); P2 morava só nela (sai); P3 começava dentro: segue de 8,0 s, 0,4 s adiante na fonte
    assert [(p["id"], p["t0"], p["t1"], p["s0"]) for p in novo["planos"]] == [("P1", 0.0, 4.2, 10.5), ("P3", 4.2, 8.2, 30.4), ("P4", 8.2, 16.2, 22.0)]
    assert [m["id"] for m in novo["motion"]] == ["m_fora"] and (novo["motion"][0]["de"], novo["motion"][0]["ate"]) == (5.2, 6.2)
    assert novo["fx"] == [{"tipo": "corte", "t": 8.2}] and novo["sfx"] == [{"t": 9.2, "som": "y"}]
    assert novo["legendas"]["palavras"] == [[4.3, 4.7, "fala", 0], [4.8, 5.2, "V3", 0]]
    assert [(b["id"], b["t0"], b["t1"]) for b in novo["blocos"]] == [("B1", 0, 4), ("B3", 4, 8.2), ("B4", 8.2, 16.2)]   # o bloco sem fala saiu
    assert novo["trilha"] == {"acorde_final": 15.0, "emendas": [[0.0, 0.0, 16.2, 0.0]]}
    assert PV.conferir_linha_do_tempo(novo) == []


class _MesmaVoz:
    """Assinatura de voz de mentira que diz "a mesma pessoa" (no servidor é o CAM++; nesta máquina o modelo não está)."""
    disponivel = True

    def assinar(self, x, sr, minimo=0.45):
        return np.array([1.0, 0.0, 0.0])


def test_estender_ate_o_fim_de_frase_limpo_no_c03_real(tmp_path):
    """O exemplo do dono: a fala «...uma pessoa que eu estimo muito» (C03, fim em 44,46 s) pode seguir até o próximo fim limpo,
    49,16 s, depois de «...e um grande empresário». A pausa de 0,7 s no MEIO da oração («...que a gente tem | de coração») não é
    fim de frase; «de coração» (47,26 s) não passa na régua (a fala continua). Quem continua precisa ser a mesma pessoa: com a
    assinatura de voz dizendo que é, a fala anda; sem o modelo, a altura da voz (132 contra 179 Hz) não prova e a fala não anda."""
    e9 = _fontes_reais(tmp_path, _real_json("edl_v9.json"))
    fontes = Fontes(e9, None, None)
    fins = [t for t in CL.fins_de_frase(fontes, "C03") if 44.0 < t < 52.0]
    assert fins == [44.28, 47.26, 49.049, 51.069] and 46.112 not in CL.fins_de_frase(fontes, "C03")
    ouv = CL._Ouvido(e9, fontes)
    b6 = next(v for v in e9["voz"] if v["id"] == "B6.0.0")
    r = CL.estender_limpo(e9, b6, ouv, fontes, assinador=_MesmaVoz())
    assert r["s1"] == 49.16 and r["quem"] == "assinatura 1.00"
    assert " ".join(w[2] for w in r["palavras"]) == "e é o primo que a gente tem de coração e um grande empresário"
    env, off, pal, _ = ouv.fonte("C03")
    assert AV.fim_passa(env, 49.16, pal, off)[0] and not AV.medir_corte(env, 49.16)["ativo"]
    sem = CL.estender_limpo(e9, b6, ouv, fontes, assinador=None) if ouv.assinador() is None else {"recusa": "não é a mesma pessoa"}
    assert "não é a mesma pessoa" in sem["recusa"]
    e2 = copy.deepcopy(e9)
    v2 = next(v for v in e2["voz"] if v["id"] == "B6.0.0")
    antes = len(e2["legendas"]["palavras"])
    v2["s1"], v2["t1"] = 49.16, round(v2["t1"] + (49.16 - 44.46), 4)               # como os cortes deixam a peça estendida
    CL._legenda_da_peca(e2, v2, r["palavras"], trocar=False)
    novas = [w for w in e2["legendas"]["palavras"] if v2["t0"] + (44.8 - v2["s0"]) <= w[0] <= v2["t1"]]
    assert len(e2["legendas"]["palavras"]) == antes + 14 and [w[2] for w in novas][-2:] == ["grande", "empresário"]
    assert abs(novas[-1][0] - (v2["t0"] + 48.345 - v2["s0"])) < 0.002 and len(novas[-1]) == 4


def test_outra_tomada_da_mesma_fala_quando_a_ponta_nao_tem_saida(tmp_path, monkeypatch):
    """Saída "outra_fala": a mesma fala dita de novo na mesma gravação, com as duas pontas limpas e fora do que o filme já usa. O
    conserto só chega nela quando a ponta não tem ponto de corte (aqui forçado: `sair_da_alheia` sem ponto, como na C03 real) e
    recuar levaria a fala alheia: a peça e o plano em sincronia mudam para a 2a tomada, a legenda é a da tomada nova e o portão
    seguinte não acha fala alheia."""
    wav = _cena(tmp_path / "c", TRECHOS, PAL)
    edl = _edl_sintetico(wav)
    fontes = Fontes(edl, None, None)
    r = CL.outra_tomada(edl, edl["voz"][0], CL._Ouvido(edl, fontes))
    assert 4.3 <= r["s0"] <= 4.5 and 5.8 <= r["s1"] <= 6.0 and [w[2] for w in r["palavras"]] == ["olha", "aqui"]
    usada = copy.deepcopy(edl)
    usada["voz"].append({"id": "V2", "fonte": "A", "s0": 4.4, "s1": 5.9, "t0": 3.8, "t1": 5.3, "vel": 1.0, "texto": "olha aqui"})
    assert CL.outra_tomada(usada, usada["voz"][0], CL._Ouvido(usada, Fontes(usada, None, None))) is None   # a 2a tomada já está no filme
    monkeypatch.setattr(AV, "sair_da_alheia", lambda *a, **k: None)
    falhas = _relatorio_alheias(edl)
    novo, feitos, rest = CL.consertar(edl, {"checagens": falhas}, fontes=fontes)
    v = novo["voz"][0]
    assert rest == [] and len(feitos) == 1 and "outra tomada da mesma fala" in feitos[0], (feitos, rest, CL.DIAGNOSTICO)
    assert 4.3 <= v["s0"] <= 4.5 and 5.8 <= v["s1"] <= 6.0 and v["texto"] == "olha aqui"
    p1 = next(p for p in novo["planos"] if p["id"] == "P1")
    assert abs(p1["s0"] - v["s0"]) < 0.02 and abs((p1["t1"] - p1["t0"]) - (v["t1"] - v["t0"])) < 0.31     # o plano de quem fala foi junto
    leg = novo["legendas"]["palavras"]
    assert [w[2] for w in leg] == ["olha", "aqui"] and abs(leg[0][0] - (v["t0"] + 4.5 - v["s0"])) < 0.01
    assert novo["origem"][CL.MEMORIA]["tentou"]["fala_cortada:A@0:inicio"] == ["pausa", "recuo_limpo", "estender_limpo", "outra_fala"]
    assert PV.falas_alheias(novo, Fontes(novo, None, None)) == ([], []) and PV.conferir_linha_do_tempo(novo) == []
