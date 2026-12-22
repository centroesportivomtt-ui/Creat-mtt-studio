"""Fechamento da onda 6 (16/12/2026): os achados dos revisores das 4 frentes (roteador, ouvido, visão, HyperFrames), o que a
imagem precisa e o que baixa no boot. Cada teste falha no código de antes do fechamento (comportamento errado ou função que
não existia) e passa no novo. Sem rede, sem modelo grande, sem gasto.
"""
import json
import os
import pathlib
import subprocess
import sys
import time

import numpy as np
import pytest

SR = 16000


# ================================================================== OUVIDO: o Silero só entra no EDL novo
def _fala_grito(dur=5.0):
    """Fala sintética 0,5-2,0 s e um grito (som alto, voz que o Silero perde) 3,0-4,0 s."""
    from scipy.signal import butter, sosfilt
    rng = np.random.default_rng(5)
    t = np.arange(int(dur * SR)) / SR
    voz = sosfilt(butter(2, [300, 3000], "bp", fs=SR, output="sos"), rng.normal(0, 1, len(t)))
    sil = 0.5 * (1 + np.sin(2 * np.pi * 4 * t))
    x = np.zeros_like(t)
    m = ((t >= 0.5) & (t < 2.0)) | ((t >= 3.0) & (t < 4.0))
    x[m] = (0.3 * voz * sil)[m]
    return x.astype(np.float32)


def test_envelope_sem_pedir_e_o_volume_de_antes(monkeypatch):
    """Antes do fechamento o Silero entrava em TODO envelope (padrão ligado), mudando corte e conferência de filme antigo."""
    from motor import audio_fala as AF
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    chamou = []
    monkeypatch.setattr(AF, "trechos_de_voz", lambda x, sr, **k: chamou.append(1) or [(0.4, 2.1)])
    env = AF.envelope(_fala_grito(), SR)
    assert not chamou and "vad" not in env


def test_contrato_onda6_so_com_a_marca_e_a_chave_geral(monkeypatch):
    from motor import audio_fala as AF
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    assert AF.contrato_onda6({"origem": {"ouvido_onda6": True}}) is True
    assert AF.contrato_onda6({"origem": {"ritmo_onda4": True}}) is False          # EDL de antes: volume
    assert AF.contrato_onda6(None) is False
    monkeypatch.setenv("EDITOR_VAD_FALA", "0")
    assert AF.contrato_onda6({"origem": {"ouvido_onda6": True}}) is False         # chave geral desliga tudo


def test_peca_com_grito_nao_vira_surda_com_o_silero(monkeypatch):
    """Achado alto do revisor: o Silero perdeu o grito e a conferência julgava a peça "surda" (bloqueia). A peça surda agora é
    julgada no volume: o detector de voz só deixa a conferência mais tolerante."""
    from motor import audio_fala as AF
    from motor.etapas.qa import fala_cortada as FC
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    monkeypatch.setattr(AF, "trechos_de_voz", lambda x, sr, **k: [(0.4, 2.1)])
    env = AF.envelope(_fala_grito(), SR, vad=True)
    assert env["vad"]["usado"] is True
    peca = [{"id": "v2", "fonte": "f1", "s0": 3.0, "s1": 4.0, "t0": 1.5, "t1": 2.5}]
    assert FC.nao_ouvidas(peca, {"f1": env}) == []
    assert AF.so_volume(env)["db"] is env["db_volume"]


def test_quem_corta_e_quem_confere_leem_a_marca_do_edl(monkeypatch):
    from motor import audio_fala as AF
    from motor.etapas.montagem import cortes as C
    from motor.etapas.qa import fala_cortada as FC
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    pedidos = []
    monkeypatch.setattr(AF, "envelope", lambda x, sr, vad=None, **k: pedidos.append(vad) or {"db": np.zeros(10)})
    import motor.etapas.montagem.comum as COM
    monkeypatch.setattr(COM, "ler_audio", lambda *a, **k: np.zeros(1600, np.float32))

    class F:
        def audio(self, fid):
            return "x.wav"

        def offset(self, fid):
            return 0.0
    voz = [{"fonte": "f1", "s0": 0, "s1": 1, "t0": 0, "t1": 1}]
    C.envelopes({"voz": voz}, F())
    C.envelopes({"voz": voz, "origem": {"ouvido_onda6": True}}, F())
    assert pedidos == [False, True]

    class Conf:
        def __init__(self, edl):
            self.edl, self.memo = edl, {}

        def audio_fonte(self, fid, sr):
            return np.zeros(1600, np.float32), 0.0
    FC.envelope_fonte(Conf({"origem": {}}), "f1")
    FC.envelope_fonte(Conf({"origem": {"ouvido_onda6": True}}), "f1")
    assert pedidos[-2:] == [False, True]


def test_pre_voo_leva_a_origem_para_quem_corta(monkeypatch):
    from motor.etapas import prevoo as PV
    from motor.etapas.montagem import cortes as C
    vistos = []
    monkeypatch.setattr(C, "envelopes", lambda sub, fontes, cfg=None: vistos.append(sub.get("origem")) or ({"f1": {}}, {"f1": 0.0}))
    monkeypatch.setattr(C, "palavras", lambda fontes, fid: [])
    PV.ouvir_fontes({"voz": [{"fonte": "f1"}], "origem": {"ouvido_onda6": True}}, object())
    assert vistos == [{"ouvido_onda6": True}]


def test_curva_do_cortador_com_silero_mora_em_outro_arquivo(tmp_path, monkeypatch):
    """Achado do revisor: o cortador lia do cache a curva de volume enquanto a conferência ouvia com o Silero."""
    from motor.etapas import audio_vales as AV
    assert AV.chave_cache("derivados/p/a.wav", True) != AV.chave_cache("derivados/p/a.wav", False)
    assert AV.chave_cache("derivados/p/a.wav") == AV.chave_cache("derivados/p/a.wav", False)     # a de volume não mudou
    import soundfile as sf
    arq = tmp_path / "a.wav"
    sf.write(str(arq), _fala_grito(), SR)
    modos = []
    monkeypatch.setattr(AV, "envelope", lambda x, sr=SR, vad=False: modos.append(vad) or {"db": np.zeros(5)})
    ouvir = AV.ouvido(None, None)
    assert ouvir.vad is False
    ouvir(str(arq))
    ouvir.vad = True
    ouvir(str(arq))
    ouvir(str(arq))                                      # memo por modo
    assert modos == [False, True]


def test_variavel_invalida_nao_derruba_a_importacao(monkeypatch):
    monkeypatch.setenv("EDITOR_VAD_SOM_MIN_S", "meio segundo")
    import importlib
    from motor import audio_fala as AF
    importlib.reload(AF)
    assert AF.VAD_SOM_MIN_S == 0.5
    monkeypatch.delenv("EDITOR_VAD_SOM_MIN_S")
    importlib.reload(AF)


def test_chiado_da_musica_fora_da_voz_nao_e_s(monkeypatch):
    from motor import audio_fala as AF
    monkeypatch.delenv("EDITOR_VAD_FALA", raising=False)
    rng = np.random.default_rng(1)
    t = np.arange(int(5 * SR)) / SR
    x = np.zeros_like(t)
    x[(t >= 0.5) & (t < 1.5)] = 0.3 * rng.normal(0, 1, int(SR))
    x[t >= 2.0] = 0.5 * rng.normal(0, 1, int((t >= 2.0).sum()))        # chimbal/prato: ruído largo, longo, fora da voz
    monkeypatch.setattr(AF, "trechos_de_voz", lambda y, sr, **k: [(0.4, 1.6)])
    env = AF.envelope(x.astype(np.float32), SR, vad=True)
    k = int(3.0 / AF.PASSO)
    assert env["db_hf"][k] < env["limiar_hf"] < env["db_hf_volume"][k]


# ================================================================== OUVIDO: Parakeet não apaga fala que só não ouviu
def _pal(t0, texto, passo=0.4):
    return [[round(t0 + i * passo, 2), round(t0 + i * passo + 0.3, 2), w, 0.9] for i, w in enumerate(texto.split())]


def _tr(*segs):
    return {"provedor": "faster-whisper", "modelo": "small", "idioma": "pt", "vad": False,
            "segmentos": [{"s": s[0][0], "e": s[-1][1], "texto": " ".join(w[2] for w in s), "palavras": s} for s in segs]}


def test_parakeet_vazio_nao_apaga_a_janela_de_fala():
    from motor.provedores import segunda_opiniao as SO
    tr = _tr(_pal(1.0, "Fala guerreiro aqui é o brabo"))
    rel = SO.comparar(tr, [{"start": 0, "end": 22, "texto": "", "palavras": []}], [False])
    assert rel["retirar"] == []
    nova, tiradas = SO.aplicar(tr, rel["retirar"])
    assert tiradas == [] and nova["segmentos"]


def test_musica_sozinha_marca_mas_nao_apaga_o_que_o_parakeet_confirmou_em_parte():
    from motor.provedores import segunda_opiniao as SO
    w = _pal(1.0, "hoje tem promoção de carne no açougue do super")
    p = _pal(1.0, "hoje tem promoção de carne no")                     # 6 de 9 confirmadas (67%): não discordam
    rel = SO.comparar(_tr(w), [{"start": 0, "end": 22, "texto": " ".join(x[2] for x in p), "palavras": p}], [True])
    j = rel["janelas"][0]
    assert j["marcada"] and "música por baixo" in j["motivos"] and rel["retirar"] == []


def test_ingles_inventado_sob_a_musica_continua_saindo():
    from motor.provedores import segunda_opiniao as SO
    tr = _tr(_pal(26.0, "Oography class is the best"))
    rel = SO.comparar(tr, [{"start": 24, "end": 40, "texto": "", "palavras": []}], [True])
    assert len(rel["retirar"]) == 5


def test_nome_parakeet_onnx_sem_modelo_cai_para_o_whisper(tmp_path, monkeypatch):
    from motor.provedores import segunda_opiniao as SO
    from motor.provedores.transcricao_fw import FasterWhisper
    monkeypatch.setenv("EDITOR_PARAKEET_ONNX_DIR", str(tmp_path / "vazio"))
    monkeypatch.setattr(FasterWhisper, "__init__", lambda self, cfg, **k: None)
    cfg = type("C", (), {"dados": str(tmp_path), "threads": 1})()
    assert isinstance(SO.parakeet_ou_whisper(cfg), FasterWhisper)
    from motor.provedores import MAPA
    assert MAPA["transcricao"]["parakeet-onnx"].endswith(":parakeet_ou_whisper")


def test_parakeet_nao_poe_hf_offline_no_ambiente_e_solta_a_memoria(monkeypatch):
    from motor.provedores import segunda_opiniao as SO
    import inspect
    assert "environ.setdefault(\"HF_HUB_OFFLINE\"" not in inspect.getsource(SO.ParakeetOnnx._carregar)
    SO._MODELOS["x"] = object()
    monkeypatch.delenv("EDITOR_PARAKEET_MANTER", raising=False)
    SO.liberar()
    assert SO._MODELOS == {}


# ================================================================== OUVIDO: batidas sem contradizer o andamento
def _grade(bpm):
    from motor.ferramentas import batidas as BT
    ib = 60.0 / bpm
    return BT.grade([0.5 + i * ib for i in range(32)], [(i % 4) + 1 for i in range(32)])


def test_meio_tempo_contra_a_ficha_nao_grava_batidas():
    from motor.ferramentas import batidas as BT
    out = BT.escolher((None, 0.07), _grade(65.0), 130.0)
    assert out == {"bpm": 130.0, "bpm_medido": True, "fase": 0.07}


def test_montagem_ignora_batidas_que_contradizem_o_bpm_declarado():
    from motor.etapas.montagem import trilha as T
    g = _grade(65.0)
    tr = {"bpm": 130.0, "bpm_medido": True, "fase": 0.07, "batidas": g["batidas"], "tempos_fortes": g["tempos_fortes"]}
    assert T.grade_gravada(tr) == (130.0, 0.07)
    tr_ok = {**tr, "bpm": 65.0}
    assert T.grade_gravada(tr_ok)[0] == pytest.approx(65.0, abs=0.05)


def test_beat_this_roda_fora_da_trava_do_acervo(tmp_path, dados, monkeypatch):
    """Achado do revisor: medir a trilha (minutos, processo com torch) segurava a trava do acervo inteiro."""
    from motor import biblioteca as B
    from motor import config
    from motor.ferramentas import batidas as BT
    from motor.provedores import armazenamento_de
    import soundfile as sf
    travado = []
    monkeypatch.setattr(BT, "medir", lambda wav, dur=None: travado.append(getattr(B._NA_TRAVA, "n", 0) > 0) or None)
    sr = 48000
    t = np.arange(int(10 * sr)) / sr
    x = (0.3 * np.exp(-((t % 0.5) / 0.03)) * np.sin(2 * np.pi * 110 * t)).astype(np.float32)
    arq = tmp_path / "f.wav"
    sf.write(str(arq), np.stack([x, x], 1), sr)
    cfg = config.carregar()
    lic = {"tipo": "propria", "fonte": "creat.MTT", "autor": "casa", "termos_url": "https://creatmtt.com.br", "uso_comercial": True}
    it = B.registrar(cfg, armazenamento_de(cfg), arq, tipo="trilha", titulo="Faixa fora da trava", licenca=lic)
    assert travado == [False] and it["id"] and any(i["id"] == it["id"] for i in B.ler(cfg, "trilha"))


def test_checkpoint_do_beat_this_no_volume_vai_para_o_comando(tmp_path, monkeypatch):
    from motor.ferramentas import batidas as BT
    monkeypatch.delenv("EDITOR_BEAT_THIS_MODELO", raising=False)
    monkeypatch.setenv("EDITOR_DADOS", str(tmp_path))
    assert BT._modelo_no_volume() == ""
    ck = tmp_path / "modelos" / "beat_this" / "final0.ckpt"
    ck.parent.mkdir(parents=True)
    ck.write_bytes(b"x")
    assert BT._modelo_no_volume() == str(ck)


# ================================================================== ROTEADOR: nunca gasta sem conferir
def test_preco_desconhecido_com_saldo_negativo_sai_da_vez():
    from motor import ferramentas_registro as R
    tudo = lambda f: (f["tipo"] not in R.FORA_DO_SERVIDOR, "")
    for fn in ("upscale", "camera_lenta"):
        e = R.escolher(fn, disponivel_fn=tudo, saldo_fn=lambda s: {"saldo_usd": -3.07})
        assert e["tipo"] != "api" and any("não cobre" in a for a in e["avisos"]), (fn, e["id"])


def test_padrao_sem_saldo_conferido_nao_escolhe_api_paga():
    from motor import ferramentas_registro as R
    tudo = lambda f: (f["tipo"] not in R.FORA_DO_SERVIDOR, "")
    assert R.escolher("musica", disponivel_fn=tudo)["id"] == "acervo_biblioteca"         # antes: lyria_3_pro
    assert R.escolher("upscale", disponivel_fn=tudo)["id"] == "lanczos"                  # antes: topaz_fal
    # saldo que não responde (Vertex não tem consulta) também tira a paga
    assert R.escolher("musica", disponivel_fn=tudo, saldo_fn=lambda s: {"saldo_usd": None})["id"] != "lyria_3_pro"
    # API grátis (custo 0) continua sem precisar de saldo
    reg = {"funcoes": {"f": {"atual": "a", "ferramentas": [
        {"id": "g", "nome": "g", "tipo": "api", "qualidade": 9, "medida": True, "custo_usd": 0.0},
        {"id": "a", "nome": "a", "tipo": "local", "qualidade": 5, "medida": True, "custo_usd": 0.0}]}}}
    assert R.escolher("f", reg=reg, disponivel_fn=lambda f: (True, ""))["id"] == "g"


def test_preco_de_tabela_entra_como_estimado(tmp_path, monkeypatch):
    from motor import ferramentas_registro as R
    from motor.cerebro import gastos
    vistos = []
    monkeypatch.setattr(gastos, "registrar", lambda cfg, etapa, uso, **k: vistos.append(uso))
    cfg = type("C", (), {"dados": str(tmp_path)})()
    assert R.registrar_uso(cfg, "lyria_3_pro", projeto="p1")
    assert vistos and vistos[0]["estimado"] is True
    assert R.ler_usos(cfg)[-1].get("estimado") is True
    vistos.clear()
    R.registrar_uso(cfg, "lyria_3_pro", custo_usd=0.08)                                    # cobrança medida: sem a marca
    assert "estimado" not in vistos[0]


def test_hyperframes_na_imagem_conta_como_disponivel(tmp_path, monkeypatch):
    from motor import ferramentas_registro as R
    _, f = R.achar("hyperframes")
    ok, motivo = R.disponivel(f)
    assert ok == pathlib.Path("/opt/hyperframes/node_modules/hyperframes/package.json").exists() or ok
    falso = {**f, "checar": {"arquivo": [str(tmp_path / "pkg.json")], "arquivo_kit": ["nao/existe.json"], "um_dos_arquivos": True}}
    assert R.disponivel(falso)[0] is False
    (tmp_path / "pkg.json").write_text("{}")
    assert R.disponivel(falso)[0] is True


def test_pedido_cancelado_nao_reabre_na_remontagem(dados):
    from motor import config
    from motor.ferramentas import fila_geracao as FG
    from motor.provedores import armazenamento_de
    arm = armazenamento_de(config.carregar())
    kw = dict(funcao="musica", ferramenta="elevenlabs_musica", prompt="trilha leve", formato="mp3 60 s", onde_entra="fundo", projeto="p1")
    p = FG.gravar(arm, **kw)
    FG.cancelar(arm, p["id"], "dono não quer")
    de_novo = FG.gravar(arm, **kw)
    assert de_novo["id"] == p["id"] and de_novo["estado"] == "cancelado"


def _edl_export():
    return {"versao": "1", "projeto": "p_abc123", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 4.0,
            "origem": {"versao": "v2"},
            "fontes": {"f1": {"chave": "derivados/p_abc123/trecho_01.mp4"}},
            "planos": [{"id": "pl1", "fonte": "f1", "t0": 0.0, "t1": 4.0, "s0": 0.0, "s1": 4.0}],
            "voz": [{"id": "v1", "fonte": "f1", "t0": 0.0, "t1": 4.0, "s0": 0.0, "s1": 4.0, "texto": "oi"}],
            "motion": [], "legendas": {}, "fx": [], "trilha": {}, "sfx": []}


def test_projeto_editavel_sem_marca_da_casa_nem_codigo_interno(tmp_path):
    from motor import exportar_editavel as X
    r = X.exportar(_edl_export(), tmp_path)
    fcp = pathlib.Path(r["arquivos"]["fcpxml"]).read_text()
    leia = pathlib.Path(r["arquivos"]["leia"]).read_text()
    assert "creat" not in fcp.lower() and "creat" not in leia.lower()
    assert "p_abc123" not in pathlib.Path(r["arquivos"]["fcpxml"]).name
    assert "(trecho)" in leia and "pedacos ja cortados" in leia
    r2 = X.exportar(_edl_export(), tmp_path / "b", nome="Super Kal - Natal")
    assert '<event name="Super Kal - Natal"' in pathlib.Path(r2["arquivos"]["fcpxml"]).read_text()


# ================================================================== JÚRI CEGO: só compara o que foi medido nas duas
def _qa(checagens):
    return {"checagens": checagens}


def test_versao_antiga_sem_checagem_nao_ganha_no_neutro():
    from motor.etapas.qa import juri_cego as J
    edl = {"duracao": 20.0, "motion": [{"id": "gancho", "modelo": "gancho", "de": 0, "ate": 2, "props": {"linhas": ["oferta de hoje"]}}]}
    ret = {"id": "retencao", "ok": True, "valor": {"primeiro_estimulo_s": 0.4, "maior_trecho": {"dur": 2.0}, "convite": {"ok": True},
                                                   "trechos_longos": [], "energia": {}, "fecho": {}}}
    nova = _qa([ret, {"id": "pedido_atendido", "ok": False, "valor": {"itens": [
        {"texto": "a", "estado": "atendido"}, {"texto": "b", "estado": "atendido"}, {"texto": "c", "estado": "nao_atendido"}]}},
        {"id": "marca_da_peca", "ok": False, "bloqueia": False}])
    velha = _qa([ret])
    res = J.julgar({"edl": edl, "qa": nova, "rotulo": "v3"}, {"edl": edl, "qa": velha, "rotulo": "v1"})
    assert "aderencia" in res["fora"] and "verdade" in res["fora"] and "novidade" in res["fora"]
    assert res["vencedor_rotulo"] == "empate"
    assert "PERDEU" not in J.aviso(res, "v3", "v1")


def test_aderencia_contra_pedidos_diferentes_nao_compara():
    from motor.etapas.qa import juri_cego as J
    edl = {"duracao": 10.0, "motion": []}
    a = _qa([{"id": "pedido_atendido", "valor": {"itens": [{"texto": "música mais alta", "estado": "atendido"}]}}])
    b = _qa([{"id": "pedido_atendido", "valor": {"itens": [{"texto": "tirar a logo", "estado": "nao_atendido"}]}}])
    res = J.julgar({"edl": edl, "qa": a, "rotulo": "v2"}, {"edl": {**edl, "x": 1}, "qa": b, "rotulo": "v1"})
    assert "aderencia" not in res["comparados"]
    mesmo = _qa([{"id": "pedido_atendido", "valor": {"itens": [{"texto": "música mais alta", "estado": "nao_atendido"}]}}])
    res2 = J.julgar({"edl": edl, "qa": a, "rotulo": "v2"}, {"edl": {**edl, "x": 1}, "qa": mesmo, "rotulo": "v1"})
    assert "aderencia" in res2["comparados"] and res2["por_criterio"]["aderencia"] == "v2"


# ================================================================== VISÃO
class _Vz:
    escala, vies = 10.0, -5.0

    def imagens(self, arquivos):
        import cv2
        out = [cv2.imread(a).reshape(-1, 3).mean(0)[::-1] for a in arquivos]
        v = np.asarray(out, np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def textos(self, frases):
        return np.asarray([[1, 0, 0] for _ in frases], np.float32)


def _kf(pasta, cores):
    import cv2
    pasta.mkdir(parents=True, exist_ok=True)
    out = []
    for i, (t, bgr) in enumerate(cores):
        f = pasta / f"{i:04d}.jpg"
        cv2.imwrite(str(f), np.full((60, 90, 3), bgr, np.uint8))
        out.append((t, str(f)))
    return out


def test_acervo_nao_expulsa_o_material_do_projeto(tmp_path):
    from motor.etapas import broll_busca as BR
    from motor.etapas.armazem_b import Armazem
    from motor.etapas.catalogo import texto_broll
    arm = Armazem(dados=tmp_path / "dados")
    cfg = type("C", (), {"dados": str(tmp_path / "dados"), "threads": 1})()
    v = tmp_path / "a.mp4"
    v.write_bytes(b"x")
    proj = [{"id": "a01", "caminho": str(v), "dur": 6.0, "quadros": _kf(tmp_path / "k1", [(t, (40, 40, 200)) for t in range(6)]),
             "cenas": [(0.0, 6.0)]}]
    BR.indexar(cfg, arm, proj, BR.prefixo_projeto("p1"), vetorizador=_Vz(), projeto="p1")
    acervo = []
    for n in range(3):
        vv = tmp_path / f"b{n}.mp4"
        vv.write_bytes(b"y" * (n + 2))
        acervo.append({"id": f"b{n}", "caminho": str(vv), "dur": 12.0, "origem": "acervo",
                       "quadros": _kf(tmp_path / f"kb{n}", [(t, (0, 0, 255)) for t in range(12)]), "cenas": [(0.0, 6.0), (6.0, 12.0)]})
    BR.indexar(cfg, arm, acervo, BR.CHAVE_ACERVO, vetorizador=_Vz())
    r = BR.buscar(cfg, arm, ["vermelho"], projeto="p1", acervo=True, k=5, vetorizador=_Vz())
    origens = [h["origem"] for h in r["vermelho"]]
    assert "projeto" in origens and origens.count("acervo") <= 5
    assert texto_broll(r, [{"arquivo": "a01", "id": "C01"}]).count("C01") >= 1


def test_falha_do_broll_nao_fica_gravada_no_cache_do_catalogo():
    from motor.etapas import catalogo as CAT
    import inspect
    src = inspect.getsource(CAT)
    assert "if sec is None:" in src and 'broll="")' in src
    assert CAT.broll_para_diretor.__annotations__.get("return") in ("str | None",)


def test_secao_de_broll_cabe_no_orcamento():
    from motor.etapas.catalogo import caber_broll, estimar_tokens
    txt = "x " * 400
    sec = "### B-roll\n" + "\n".join(f'- "palavra {i}": C01 0-6 s (nota 0.90)' for i in range(12))
    lim = estimar_tokens(txt.rstrip() + "\n\n" + "### B-roll\n" + '- "palavra 0": C01 0-6 s (nota 0.90)' + "\n") + 2
    out = caber_broll(txt, sec, lim)
    assert out.startswith("### B-roll") and 1 <= out.count("\n- ") + out.startswith("- ") <= 2
    assert caber_broll(txt, sec, 10) == ""
    assert caber_broll(txt, sec, None) == sec


def test_timeout_do_broll_vazio_vale_o_padrao(monkeypatch):
    from motor.etapas import broll_busca as BR
    monkeypatch.setenv("EDITOR_BROLL_TIMEOUT_S", "")
    assert BR._timeout_s() == BR.TIMEOUT_S
    monkeypatch.setenv("EDITOR_BROLL_TIMEOUT_S", "xx")
    assert BR._timeout_s() == BR.TIMEOUT_S


def test_cache_de_arquivo_sai_da_conta_da_memoria(tmp_path):
    from motor.etapas import pessoa as P
    st = tmp_path / "memory.stat"
    st.write_text("anon 100\nfile 900\ninactive_file 700\nactive_file 200\n")
    assert P._cache_liberavel(str(st), "inactive_file") == 700
    assert P._cache_liberavel(str(tmp_path / "nao"), "inactive_file") == 0


def test_modo_qualidade_nao_baixa_no_meio_do_render():
    from motor.etapas import pessoa as P
    import inspect
    assert inspect.signature(P.recorte_qualidade).parameters["baixar"].default is False


# ================================================================== HYPERFRAMES
def _edl_hf(modelo="hf_leg_destaque", **kw):
    pal = [[0.5 + 0.4 * i, 0.8 + 0.4 * i, w] for i, w in enumerate("hoje tem oferta no super kal".split())]
    return {"projeto": "p", "duracao": 6.0, "formato": {"w": 1080, "h": 1920, "fps": 30}, "motion": kw.get("motion", []),
            "legendas": {"modelo": modelo, "palavras": pal, "y": kw.get("y", 0.62), **kw.get("lg", {})}}


def test_marca_com_fronteira_de_palavra_e_nas_variaveis(monkeypatch):
    from motor import marca as MARCA
    from motor.etapas.montagem import overlay as OV
    monkeypatch.setattr(MARCA, "dona_do_edl", lambda edl: MARCA.CLIENTE)
    m = {"id": "t", "modelo": "hf_tr_flash", "de": 1.0, "ate": 2.0, "props": {"texto": "Create sua oferta", "variaveis": {"a": "creat.MTT", "b": "ok"}}}
    ped = OV._hf_pedido(_edl_hf(), m, 1.0, 1)
    assert ped["texto"] == "Create sua oferta" and ped["variaveis"] == {"a": "", "b": "ok"}
    m2 = {**m, "props": {"texto": "Creat Nuvem"}}
    assert OV._hf_pedido(_edl_hf(), m2, 1.0, 1)["texto"] == ""


def test_parede_sem_texto_do_filme_nao_inventa_oferta():
    from motor.etapas import linguagens as LG
    from motor.etapas.montagem import overlay as OV
    rec = OV.hf_blocos("transicao")["hf_tr_parede"]
    assert rec.get("requer_texto") and "texto_padrao" not in rec
    with pytest.raises(RuntimeError):
        OV._hf_pedido(_edl_hf(), {"id": "t", "modelo": "hf_tr_parede", "de": 1, "ate": 3.4, "props": {}}, 1.0, 1, rec)
    assert LG.camada_transicao_hf("hf_tr_parede", 5.0, lid="oferta_varejo") is None
    assert LG.camada_transicao_hf("hf_tr_parede", 5.0, lid="oferta_varejo", texto="CARNE")["props"]["texto"] == "CARNE"


def test_transicao_que_falha_volta_a_de_sempre(monkeypatch, tmp_path):
    from motor.etapas import linguagens as LG
    from motor.etapas.montagem import overlay as OV
    monkeypatch.setattr(OV, "_hf_disponivel", lambda: "HyperFrames não está nesta máquina")
    reserva = {"id": "tr_kit", "modelo": "transicao", "de": 4.8, "ate": 5.2, "props": {"tipo": "whip", "corte": 5.0}}
    c = LG.camada_transicao_hf("hf_tr_flash", 5.0, reserva=reserva)
    assert c["props"]["reserva"]["modelo"] == "transicao" and set(c) == {"id", "modelo", "de", "ate", "props"}   # schema da camada
    edl = _edl_hf("legenda_cinetica", motion=[c])
    cena, prontos, avisos = OV._hf_preparar(edl, OV.cena_do_edl(edl), tmp_path, 1.0, 1)
    assert any(x["modelo"] == "transicao" for x in cena["camadas"]) and any("de sempre" in a for a in avisos)


def test_master_renderiza_a_legenda_a_1x_e_amplia_no_mesmo_estilo():
    from motor.etapas.montagem import overlay as OV
    rec_leg = OV.hf_blocos("legenda")["hf_leg_destaque"]
    rec_tr = OV.hf_blocos("transicao")["hf_tr_flash"]
    m = {"id": "l", "modelo": "hf_leg_destaque", "de": 0.0, "ate": 3.0, "props": {"palavras": [{"p": "oi", "i": 0.1, "f": 0.4}], "paginas": [[0, 0]]}}
    ped = OV._hf_pedido(_edl_hf(), m, 2.0, 1, rec_leg)
    assert ped["escala"] == 1.0 and ped["ampliar"] == 2.0
    pt = OV._hf_pedido(_edl_hf(), {"id": "t", "modelo": "hf_tr_flash", "de": 1, "ate": 2, "props": {}}, 2.0, 1, rec_tr)
    assert pt["escala"] == 2.0 and "ampliar" not in pt
    assert 300 <= ped["timeout_s"] <= 3600


def test_legenda_hf_vai_para_a_altura_da_regua_da_casa():
    from motor.etapas.montagem import overlay as OV
    edl = _edl_hf(y=0.5, lg={"y_trechos": [[2.5, 6.0, 0.4]]})
    cam = OV.camadas_legenda(edl)
    assert cam and cam[0]["props"]["y"] == 0.5 and cam[0]["props"]["yPaginas"]
    b = {"modelo": "hf_leg_destaque", "y": 285, "tinta": [1000, 1100], "props": cam[0]["props"]}
    dy = OV._hf_dy(b, 0.6, 1920)
    assert abs((285 + 1050 + dy) - 0.5 * 1920) < 1e-6                       # centro da tinta no y da régua
    longe = {**b, "props": {"y": 0.05, "yPaginas": []}}
    assert 285 + 1000 + OV._hf_dy(longe, 0.6, 1920) >= 285 - 1e-6          # presa na zona segura


def test_render_que_estoura_o_tempo_mata_o_grupo(tmp_path, monkeypatch):
    from motor.etapas.montagem import overlay as OV
    monkeypatch.setattr(OV, "HF_MARGEM_S", 0.0)
    filhos = []
    real = subprocess.Popen

    def popen(cmd, **kw):
        p = real([sys.executable, "-c", "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); time.sleep(60)"], **kw)
        filhos.append(p)
        return p
    monkeypatch.setattr(OV.subprocess, "Popen", popen)
    t0 = time.time()
    with pytest.raises(RuntimeError, match="cancelado"):
        OV._hf_render({"bloco": "hf_tr_flash", "timeout_s": 1}, tmp_path)
    assert time.time() - t0 < 20 and filhos[0].poll() is not None
    time.sleep(0.5)
    vivos = []                                           # ninguém do grupo vivo (zumbi esperando o init não conta)
    for st in pathlib.Path("/proc").glob("[0-9]*/stat"):
        try:
            campos = st.read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        if int(campos[2]) == filhos[0].pid and campos[0] != "Z":
            vivos.append(st.parent.name)
    assert not vivos


def test_cache_do_bloco_muda_com_a_ponte_e_o_kit_nao(tmp_path, monkeypatch):
    from motor.etapas.montagem import overlay as OV
    antes_kit = OV._versao_kit()
    hf = tmp_path / "hyperframes"
    hf.mkdir()
    (hf / "ponte.cjs").write_text("a")
    monkeypatch.setattr(OV, "HF_DIR", hf)
    v1 = OV._versao_hf()
    (hf / "ponte.cjs").write_text("ab")
    assert OV._versao_hf() != v1
    assert OV._versao_kit() == antes_kit
    import inspect
    assert '"hyperframes"' in inspect.getsource(OV._versao_kit)


# ================================================================== MODELOS NO BOOT
def test_sha1_de_blob_igual_ao_do_git(tmp_path):
    from motor import modelos_onda6 as M
    p = tmp_path / "a.txt"
    p.write_bytes(b"ola\n")
    git = subprocess.run(["git", "hash-object", str(p)], capture_output=True, text=True)
    if git.returncode != 0:
        pytest.skip("git ausente")
    assert M._sha1_blob(p) == git.stdout.strip()
    assert M._confere(p, 4, None, git.stdout.strip()) and not M._confere(p, 5, None, None)


def test_boot_sem_nada_ligado_nao_baixa_nem_quebra(tmp_path, monkeypatch):
    from motor import modelos_onda6 as M
    monkeypatch.delenv("EDITOR_TRANSCRICAO", raising=False)
    monkeypatch.delenv("EDITOR_PARAKEET_BAIXAR", raising=False)
    monkeypatch.delenv("EDITOR_BIREFNET_BAIXAR", raising=False)
    monkeypatch.setenv("EDITOR_BEAT_THIS", str(tmp_path / "nao"))
    monkeypatch.setenv("EDITOR_TORCH_PY", str(tmp_path / "sem_torch"))
    cfg = type("C", (), {"dados": str(tmp_path), "threads": 1})()
    out = M.baixar(cfg)
    assert set(out) == {"beat_this", "parakeet", "birefnet", "siglip2"} and not any(v.get("ok") for v in out.values())
    assert json.loads((tmp_path / "modelos" / "onda6.json").read_text())["parakeet"]["ok"] is False


def test_parakeet_pede_os_4_arquivos_da_pasta_que_o_provedor_le(tmp_path):
    from motor import modelos_onda6 as M
    from motor.provedores import segunda_opiniao as SO
    assert set(M.PARAKEET_ARQS) == set(SO.ARQUIVOS_INT8)
    cfg = type("C", (), {"dados": str(tmp_path)})()
    assert SO.dir_modelo(cfg).name == M.PARAKEET_PASTA
