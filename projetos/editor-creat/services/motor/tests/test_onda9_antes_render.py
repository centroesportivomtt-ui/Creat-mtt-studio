"""16/12 (onda 9, frente "o que dá para ver antes de renderizar, e a legenda sem palavra inexistente").

Super Kal, "filme do Léo" (p_89aa45e10e): o ajuste do dono levou 11 tentativas internas (v13 a v21). A v16 e a v17 foram seguradas
por cobertura_sintonia só DEPOIS do render inteiro (P24 e P38: o take mostra a própria fala deslocada, +0,39 s e -0,62 s; P31: a voz
de B5.0.1 fala no take mostrado, altura 188 x 178 Hz). A v22 passou com legendas de palavra inexistente («as pessoas ervam em
vida», «o copo Deus abençoe»), com o rótulo «DEUS ABENÇOE» saindo por uma cortina que deixava «BENÇOE» no último quadro (74,6 s) e
com o aviso de retenção "fecho parado por 1,5 s". Aqui:
(1) a sincronia de boca no PORTÃO (prevoo.sintonia_antes_do_render -> qa.cobertura_sintonia.checar_antes_do_render), com o EDL real
    da v16, as análises e o áudio real das fontes: segura P24, P31 e P38 sem render; v12, v22 e v23 (aprovadas) passam;
(2) a checagem legenda_palavras e o conserto na raiz (qa.legenda_palavras): «ervam» e «copo» reais reprovam; tirar a palavra não
    mexe no tempo de nenhuma outra; v23 sem nenhum falso positivo (v12 só com o mesmo «copo», que estava lá);
(3) o rótulo nunca mostra pedaço de palavra na saída (render real do kit, medida dos pixels);
(4) o cartão do fecho tem movimento até o fim (render real do kit, a régua da conferência: retencao.diferencas_imagem).
Os testes com dado real (/tmp/claude-0/onda7 e /tmp/claude-0/sk) e os de render (node + Chromium do kit) pulam onde o material ou o
navegador não está."""
from __future__ import annotations

import copy
import json
import pathlib
import shutil
import subprocess

import pytest

from motor import config
from motor.etapas import prevoo as PV
from motor.etapas import qa as QA
from motor.etapas.qa import cobertura_sintonia as CS
from motor.etapas.qa import legenda_palavras as LP

REAL = pathlib.Path("/tmp/claude-0/onda7")
SK = pathlib.Path("/tmp/claude-0/sk")
KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"


# ------------------------------------------------------------------ dado real
def _edl(v: str) -> dict:
    arq = SK / v / "edl.json"
    if not arq.exists():
        pytest.skip(f"sem {arq}: dado real do Super Kal fora desta máquina")
    return json.loads(arq.read_text(encoding="utf-8"))


def _analises() -> dict:
    out = {}
    for i in range(1, 5):
        arq = REAL / "analises" / f"a00{i}_analise.json"
        if not arq.exists():
            pytest.skip(f"sem {arq}: análise real fora desta máquina")
        out[f"C0{i}"] = json.loads(arq.read_text(encoding="utf-8"))
    return out


def _palavras_reais() -> dict:
    from motor.etapas.resolvedor import palavras_do_arquivo
    return {fid: palavras_do_arquivo(a) for fid, a in _analises().items()}


def _com_fontes_reais(tmp_path: pathlib.Path, edl: dict) -> dict:
    """O EDL real apontando para o áudio real das fontes, cada uma numa pasta com a análise ao lado (onde Fontes/palavras leem)."""
    edl = copy.deepcopy(edl)
    for fid, f in edl["fontes"].items():
        n = fid[1:].zfill(3)
        wav, ana = REAL / "fontes" / f"a{n}.wav", REAL / "analises" / f"a{n}_analise.json"
        if not wav.exists() or not ana.exists():
            pytest.skip(f"sem o áudio ou a análise real de {fid}")
        d = tmp_path / "fontes" / fid
        if not d.exists():
            d.mkdir(parents=True)
            (d / "audio.wav").symlink_to(wav)
            (d / "analise.json").write_bytes(ana.read_bytes())
        f["audio"] = f["chave"] = str(d / "audio.wav")
    return edl


class _SemFontes:
    """Conferência mínima: só o EDL (cruzamentos e `mesmo_trecho` não precisam de mais nada)."""
    fontes = None
    W, H = 1080, 1920

    def __init__(self, edl):
        self.edl = edl


# ================================================================== (1) sincronia de boca antes do render
def test_v16_o_portao_segura_p24_e_p38_so_com_o_edl_e_a_analise():
    """O take que mostra a própria fala deslocada se vê no EDL: P24 (C03, +0,39 s) e P38 (C04, -0,62 s) da v16, com o rosto pelos
    quadros-chave da análise da fonte (100% das amostras com rosto nos dois, como a conferência mediu no filme: 62% e 100%)."""
    r = CS.checar_antes_do_render(_SemFontes(_edl("v16")), analises=_analises())
    assert r["ok"] is False and r["valor"]["reprovados"] == ["P24", "P38"]
    assert r["valor"]["antes_do_render"] is True
    assert "B4,1,0 deslocado (+0,39 s)" in r["detalhe"] and "B6,0,0 deslocado (-0,62 s)" in r["detalhe"]
    cob = r["valor"]["coberturas"]
    # a mesma decisão de pessoa na tela da conferência (que mediu nos quadros do filme pronto)
    assert cob["P01"]["fracao_rosto"] < CS.FRACAO_ROSTO_MIN and cob["P11"]["fracao_rosto"] == 0.0
    assert all(cob[i]["fracao_rosto"] == 1.0 for i in ("P13", "P20", "P24", "P31", "P35", "P38", "P40"))


def test_v16_o_portao_segura_as_tres_da_conferencia_com_o_audio_das_fontes(tmp_path):
    """Com o áudio real das fontes, a voz no take também se mede antes do render: P31 (C03 12,65 s, voz de B5.0.1 da C04 falando
    no take, 188 x 178 Hz, a mesma medida da conferência no filme pronto). O item tem o id e o valor da conferência."""
    from motor.etapas.montagem.comum import Fontes
    edl = _com_fontes_reais(tmp_path, _edl("v16"))
    it = PV.sintonia_antes_do_render(edl, Fontes(edl), config.carregar(), tmp_path / "portao")
    assert it["id"] == "cobertura_sintonia" and it["ok"] is False and it["bloqueia"] is True
    assert it["valor"]["reprovados"] == ["P24", "P31", "P38"]
    assert "a voz de B5,0,1 fala no take mostrado (0,5 s, altura da voz 188 x 178 Hz)" in it["detalhe"]
    # apoio com outra pessoa (ou ninguém falando) continua valendo, como na conferência
    ft = it["valor"]["fala_na_tela"]
    assert {i for i, x in ft.items() if not x["fala"]} == {"P13", "P20", "P35", "P40"}


@pytest.mark.parametrize("v", ["v12", "v22", "v23"])
def test_versoes_aprovadas_passam_na_sintonia_do_portao(tmp_path, v):
    from motor.etapas.montagem.comum import Fontes
    edl = _com_fontes_reais(tmp_path, _edl(v))
    it = PV.sintonia_antes_do_render(edl, Fontes(edl), config.carregar(), tmp_path / "portao")
    assert it is not None and it["ok"] is True and it["valor"]["reprovados"] == []


def test_o_portao_segura_a_v16_e_o_conserto_le_o_relatorio(tmp_path, monkeypatch):
    """O portão inteiro com o EDL real da v16 (áudio e checagens de áudio trocados por nada: aqui só a régua nova) não aprova,
    e o relatório que ele grava (qa.json da tentativa) leva `reprovados` no formato da conferência: o conserto local
    ressincroniza o P38 no lugar (o P24 atravessa a emenda B4.1.0|B4.1.1 e fica para a saída nova da outra frente)."""
    from motor.etapas import conserto_local as CL
    from motor.etapas.montagem.comum import Fontes
    edl = _com_fontes_reais(tmp_path, _edl("v16"))
    monkeypatch.setattr(PV, "montar_audio", lambda e, f, c, p: {"mix": str(tmp_path / "mix.wav"), "stems": {}, "s": 0.0})
    monkeypatch.setattr(QA, "conferir_audio", lambda *a, **k: [])
    monkeypatch.setattr(PV, "falas_alheias", lambda *a, **k: ([], []))
    rel = PV.portao(edl, Fontes(edl), config.carregar(), tmp_path / "portao", preparado=True)
    assert rel["aprovado"] is False
    cs = next(x for x in rel["checagens"] if x["id"] == "cobertura_sintonia")
    assert cs["valor"]["reprovados"] == ["P24", "P31", "P38"]
    rq = PV.relatorio_portao("p_89aa45e10e", "v16", rel)
    reprov = next(c for c in rq["checagens"] if c["id"] == "cobertura_sintonia")["valor"]["reprovados"]
    novo = copy.deepcopy(edl)
    notas, _sem = CL.ressincronizar_cobertura(novo, reprov)
    assert any(n.startswith("P38:") for n in notas)
    p38 = next(p for p in novo["planos"] if p["id"] == "P38")
    assert abs(p38["s0"] - (41.25 + 0.62)) < 0.02                   # a boca volta para a voz B6.0.0
    assert CS.checar_antes_do_render(_SemFontes(novo), analises=_analises())["valor"]["reprovados"] == ["P24"]


def test_filme_sem_cobertura_nao_ganha_item_no_portao():
    edl = {"planos": [{"id": "P1", "fonte": "A", "s0": 1.0, "t0": 0.0, "t1": 2.0, "vel": 1.0}],
           "voz": [{"id": "V1", "fonte": "A", "s0": 1.0, "s1": 3.0, "t0": 0.0, "t1": 2.0, "vel": 1.0}], "origem": {}}
    assert PV.sintonia_antes_do_render(edl, None, None, "/tmp/nao-usado") is None


def test_rosto_da_analise_vale_no_quadro_do_filme_com_zoom_e_janela():
    """Puro: a caixa da análise (normalizada na fonte) vira a medida do quadro do filme. Fonte 9:16 em tela cheia, zoom 1,14
    no início do plano; janela 0,84 x 0,42 (PiP do P31 da v16) cobre a caixa da janela: o rosto vale 0,84 do tamanho."""
    midia = {"w": 2160, "h": 3840}
    p = {"t0": 10.0, "t1": 12.0, "s0": 5.0, "vel": 1.0, "enquadre": [[0, 1.14, 0.5, 0.35], [1, 1.0, 0.5, 0.35]]}
    fh, fw = CS.escala_no_filme(p, 10.0, midia, 1080, 1920)
    assert abs(fh - 1.14) < 1e-6 and abs(fw - 1.14) < 1e-6
    pj = dict(p, janela={"x": 0.08, "y": 0.2, "w": 0.84, "h": 0.42})
    fh, fw = CS.escala_no_filme(pj, 12.0, midia, 1080, 1920)
    assert abs(fh - 0.84) < 1e-6 and abs(fw - 0.84) < 1e-6
    deitada = CS.escala_no_filme(dict(p, enquadre=[]), 11.0, {"w": 1920, "h": 1080}, 1080, 1920)
    assert abs(deitada[0] - 1.0) < 1e-6 and abs(deitada[1] - (16 / 9) / (9 / 16)) < 1e-6   # a altura enche, a largura sobra
    an = {"midia": midia, "derivados": {"quadros_chave": [{"t": 5.0}, {"t": 6.0}, {"t": 9.0}]},
          "sinais": {"rostos": [{"t": 5.0, "caixas": [[0.4, 0.3, 0.06, 0.045, 0.9]]}, {"t": 6.0, "caixas": [[0.4, 0.3, 0.3, 0.3, 0.9]]}]}}
    m = CS.rosto_pela_analise(dict(p, enquadre=[]), [10.0, 11.0, 12.5], an, 1080, 1920)
    # 10 s -> fonte 5 s (rosto 0,045 < 0,05); 11 s -> 6 s (0,3); 12,5 s -> 7,5 s: nenhum quadro-chave a até 0,6 s (não lido)
    assert m["fracao"] == 0.5 and m["larguras"] == [0.06, 0.3]


# ================================================================== (2) legenda sem palavra inexistente
def test_a_regua_com_os_numeros_reais_da_a004():
    """«ervam» (17,42 s, 0,49) e «copo» (54,119 s, 0,45) saem; palavra comum de confiança baixa fica («acho» 0,24, «que» 0,25,
    «Deus» 0,01), e nome da casa também (Kal 0,00, Drako 0,19: a regra de 30/11 continua)."""
    lex = LP.corpus(_palavras_reais())
    nomes = LP.nomes_do_projeto({"origem": {"marca": {"nome": "Super Kal", "slug": "super-kal"}}})
    assert LP.julgar("ervam", 0.49, lex=lex, nomes=nomes)[0] is False
    assert LP.julgar("copo", 0.45, lex=lex, nomes=nomes)[0] is False
    for w, c in (("acho", 0.24), ("que", 0.25), ("Deus", 0.01), ("Kal", 0.0), ("Drako", 0.19), ("pessoas", 1.0)):
        assert LP.julgar(w, c, lex=lex, nomes=nomes)[0] is True, w
    _, porque = LP.julgar("copo", 0.45, lex=lex, nomes=nomes)
    assert "confiança 0,45" in porque and "«copo» sem confirmação" in porque


def test_v22_reprova_ervam_e_copo_reais():
    pr = LP.problemas(_edl("v22"), _palavras_reais())
    assert [(p["texto"], p["fonte"], p["s"], p["conf"]) for p in pr] == [
        ("ervam", "C04", 17.42, 0.49), ("esportar", "C04", 28.16, 0.47), ("copo", "C04", 54.119, 0.45)]
    assert [p["t0"] for p in pr] == [49.752, 59.329, 72.441]


def test_v23_aprovada_sem_falso_positivo_e_v12_so_com_o_mesmo_copo():
    """Das 228 palavras da v23 (aprovada com as duas legendas corrigidas), nenhuma sai. A v12 (84 palavras) só tem «copo» em
    27,56 s: é o MESMO «o copo Deus abençoe» da fonte C04 54,119 s (estava lá; ninguém tinha visto)."""
    pp = _palavras_reais()
    assert LP.problemas(_edl("v23"), pp) == []
    pr = LP.problemas(_edl("v12"), pp)
    assert [(p["texto"], p["t0"], p["fonte"], p["s"]) for p in pr] == [("copo", 27.556, "C04", 54.119)]


def test_o_conserto_na_raiz_tira_a_palavra_sem_mexer_no_tempo_das_outras():
    edl = _edl("v22")
    pr = LP.problemas(edl, _palavras_reais())
    novo, notas = LP.corrigir_legenda(edl, pr)
    antes, depois = edl["legendas"]["palavras"], novo["legendas"]["palavras"]
    assert len(depois) == len(antes) - 3 and {"ervam", "esportar", "copo"}.isdisjoint(str(w[2]) for w in depois)
    tirados = {(p["t0"], p["texto"]) for p in pr}
    assert depois == [w for w in antes if (round(float(w[0]), 3), str(w[2])) not in tirados]   # as outras, idênticas
    assert [w[2] for w in depois if 49.0 < w[0] < 50.6] == ["que", "as", "pessoas", "em", "vida"]
    assert any("«copo» em 72,44 s saiu" in n for n in notas)
    assert edl["legendas"]["palavras"] == antes                    # o EDL de entrada não muda
    assert LP.problemas(novo, _palavras_reais()) == []


def test_indice_velho_nao_apaga_a_palavra_errada():
    edl = {"legendas": {"palavras": [[0.1, 0.3, "o", 0], [0.3, 0.6, "copo", 0], [0.7, 1.0, "Deus", 1]]}}
    novo, _ = LP.corrigir_legenda(edl, [{"i": 0, "t0": 0.3, "texto": "copo", "forma": None}])
    assert novo["legendas"]["palavras"] == [[0.1, 0.3, "o", 0], [0.7, 1.0, "Deus", 1]]


def test_segunda_transcricao_so_confirma_com_certeza_e_troca_pela_forma_confirmada():
    """Medido com o Whisper small da conferência na janela da fonte: ele repete «copo» com 0,37 (não confirma: sai). Se ele
    ouvisse outra palavra com certeza no mesmo ponto, a legenda troca por ela; se ouvisse a mesma com certeza, ela fica."""
    edl, pp = _edl("v22"), _palavras_reais()
    def ouvindo(txt, conf):
        return lambda fid, a, b: [[54.0, 54.11, "o", 0.9], [54.13, 54.38, txt, conf], [54.4, 54.5, "Deus", 0.46]]
    so_copo = [p for p in LP.problemas(edl, pp, segunda=ouvindo("copo!", 0.37)) if p["texto"] == "copo"]
    assert so_copo and so_copo[0]["forma"] is None
    corpo = [p for p in LP.problemas(edl, pp, segunda=ouvindo("corpo", 0.82)) if p["texto"] == "copo"]
    assert corpo[0]["forma"] == "corpo"
    novo, _ = LP.corrigir_legenda(edl, corpo)
    assert [w[2] for w in novo["legendas"]["palavras"] if abs(w[0] - 72.441) < 1e-3] == ["corpo"]
    assert not [p for p in LP.problemas(edl, pp, segunda=ouvindo("copo", 0.91)) if p["texto"] == "copo"]


def test_a_checagem_na_conferencia_reprova_a_v22_e_aprova_a_v23(tmp_path, monkeypatch):
    from motor.etapas.montagem.comum import Fontes
    monkeypatch.setenv("EDITOR_LEGENDA_SEGUNDA", "0")
    for v, ok in (("v22", False), ("v23", True)):
        edl = _com_fontes_reais(tmp_path, _edl(v))
        c = type("C", (), {"edl": edl, "fontes": Fontes(edl)})()
        r = LP.checar(c)
        assert r["ok"] is ok, (v, r["detalhe"])
    assert "«ervam» em 49,75 s (fonte C04 17,42 s, confiança 0,49)" in LP.checar(
        type("C", (), {"edl": _com_fontes_reais(tmp_path, _edl("v22")), "fontes": Fontes(_com_fontes_reais(tmp_path, _edl("v22")))})())["detalhe"]


def test_filtro_da_peca_para_o_resolvedor_e_o_conserto_e_nome_proprio_vai_para_riscos():
    pal = [[16.62, 16.74, "falar", 0.99], [17.04, 17.18, "as", 0.95], [17.18, 17.42, "pessoas", 1.0], [17.42, 17.72, "ervam", 0.49],
           [17.72, 17.92, "em", 0.96], [17.92, 18.16, "vida.", 1.0], [18.2, 18.4, "Pivu", 0.3], [18.4, 18.6, "Kal", 0.0]]
    fica, sai = LP.filtrar_peca(pal, fonte="C04", nomes=LP.nomes_do_projeto())
    assert [p[2] for p in fica] == ["falar", "as", "pessoas", "em", "vida.", "Kal"]
    assert [(x["texto"], x["nome"]) for x in sai] == [("ervam", False), ("Pivu", False)]   # «Pivu» abre frase (depois de ponto)
    pal[6][2] = "pivu"
    pal.insert(6, [18.16, 18.2, "o", 0.9])
    pal[7][2] = "Pivu"
    _, sai = LP.filtrar_peca(pal, fonte="C04", nomes=LP.nomes_do_projeto())
    assert ("Pivu", True) in [(x["texto"], x["nome"]) for x in sai]
    av = LP.avisos(sai, "C04")
    assert any(a.startswith("legenda: nome próprio incerto «Pivu» (C04 18,20 s, confiança 0,30)") for a in av)


def test_registro_so_entra_quando_o_contrato_aceita_e_roda_no_portao(monkeypatch):
    """A checagem nova entra na conferência pela porta das da onda 3 (só com o id no qa.schema.json, que é de outro escritor) e
    está na lista do portão (só áudio e análises, sem o vídeo)."""
    assert "legenda_palavras" in QA.CHECAGENS_AUDIO and "legenda_palavras" in QA.NOVAS_ONDA9
    com = QA.registradas(QA._BASE, QA.NOVAS_ONDA3 + QA.NOVAS_ONDA9, (QA.ids_do_schema() or set()) | {"legenda_palavras"})
    assert com[-3:] == ("legenda_palavras", "duracao_pedida", "olho_ia")   # 19/12: duracao_pedida (prova 11)
    sem = QA.registradas(QA._BASE, QA.NOVAS_ONDA3 + QA.NOVAS_ONDA9, (QA.ids_do_schema() or set()) - {"legenda_palavras"})
    assert "legenda_palavras" not in sem
    chamadas = []
    monkeypatch.setattr(QA, "CHECAGENS", com)
    monkeypatch.setattr(QA, "_rodar", lambda nome, c: chamadas.append(nome) or {"id": nome, "ok": True, "bloqueia": True, "detalhe": ""})
    QA.conferir_audio({"voz": [], "legendas": {"palavras": []}}, None, mix="/tmp/nao-existe.wav", stems={},
                      evidencias=pathlib.Path("/tmp") / "onda9_evid")
    assert chamadas[-1] == "legenda_palavras"


def test_prevoo_lista_as_duvidosas_da_v22():
    leg = PV.conferir_legenda(_edl("v22"), _palavras_reais())
    assert leg["n_duvidosas"] == 3 and [d["texto"] for d in leg["duvidosas"]] == ["ervam", "esportar", "copo"]
    assert "n_duvidosas" not in PV.conferir_legenda(_edl("v22"))          # sem as análises: como antes


# ================================================================== (3) e (4) o kit
def _render(tmp_path: pathlib.Path, comp: dict, *extra) -> pathlib.Path:
    if shutil.which("node") is None or shutil.which("ffmpeg") is None or not pathlib.Path("/opt/pw-browsers").exists():
        pytest.skip("sem node, ffmpeg ou o Chromium do kit nesta máquina")
    tmp_path.mkdir(parents=True, exist_ok=True)
    arq = tmp_path / "comp.json"
    arq.write_text(json.dumps(comp), encoding="utf-8")
    out = tmp_path / ("saida" + ("" if "--alfa" in extra else ".mp4"))
    r = subprocess.run(["node", "ferramentas/render.cjs", str(arq), "--out", str(out), *extra], cwd=KIT, capture_output=True,
                       text=True, timeout=300, check=False)
    if r.returncode != 0:
        pytest.skip(f"render do kit não rodou aqui: {r.stderr[-300:]}")
    return out


def test_rotulo_nao_mostra_pedaco_de_palavra_na_saida(tmp_path):
    """O rótulo da v22 («DEUS ABENÇOE», 72,602-74,652 s, x 60, y 330): em todo quadro da saída em que o cartão ainda aparece, a
    largura visível é a do cartão inteiro. Antes, a cortina da esquerda para a direita deixava 142 de 320 px («BENÇOE») com o
    cartão opaco no último quadro."""
    import numpy as np
    from PIL import Image
    comp = {"nome": "rotulo-v22", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 3.0, "cor": "#0B0B0C",
            "camadas": [{"id": "texto_B7_0", "modelo": "rotulo", "de": 0.5, "ate": 2.55,
                         "props": {"titulo": "DEUS ABENÇOE", "x": 60, "y": 330, "cor": "ambar"}}]}

    def largura(f):
        a = np.asarray(Image.open(f).convert("RGBA"))[300:460, :, 3]
        cols = np.where((a > 60).any(0))[0]
        return (int(cols.max() - cols.min() + 1) if len(cols) else 0), int(a.max())
    cheio = largura(min(_render(tmp_path / "a", comp, "--alfa", "png", "--de", "1.5", "--ate", "1.54").glob("*.png")))[0]
    assert cheio > 250
    saida = [largura(f) for f in sorted(_render(tmp_path / "b", comp, "--alfa", "png", "--de", "2.2", "--ate", "2.6").glob("*.png"))]
    vistos = [w for w, a in saida if a > 60]
    assert len(vistos) >= 5 and min(vistos) >= cheio - 4, saida
    assert saida[-1][0] == 0                                         # e some de todo no fim da camada


def test_fecho_tipografico_tem_movimento_ate_o_fim(tmp_path):
    """O fecho da v22 (cartao_tipo «VEM DAR UM» / «*ALÔ NO SUPER KAL*», 2 s, tempos 0,05 e 0,4 s depois do início), medido com a
    MESMA régua da conferência (retencao.diferencas_imagem a 4 quadros/s, medir_fecho): antes, 1,25 s parado depois que a última
    parte pousava; agora nenhum trecho parado de mais de 1 s (a maior sequência parada é de 1 amostra)."""
    from motor.etapas.qa import retencao as R
    comp = {"nome": "fecho-v22", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 3.0, "cor": "#0B0B0C",
            "camadas": [{"id": "fecho", "modelo": "cartao_tipo", "de": 1.0, "ate": 2.9996,
                         "props": {"partes": ["VEM DAR UM", "*ALÔ NO SUPER KAL*"], "tempos": [1.05, 1.4], "cor": "preto", "saida": "corte"}}]}
    d = R.diferencas_imagem(_render(tmp_path, comp), ini=1.0)
    assert d is not None and len(d) >= 6
    m = R.medir_fecho({"duracao": 3.0, "motion": [{"id": "fecho", "modelo": "cartao_tipo", "de": 1.0, "ate": 3.0}]}, d)
    assert m["parado"] is False and m["parado_s"] <= 0.25, (m, [round(float(x), 4) for x in d])
    # depois do pouso (1,4 + 0,22 + 0,24 s), toda amostra mexe acima do limiar da conferência
    assert all(float(x) >= R.LIMIAR_MOV for x in d[2:-1]), [round(float(x), 4) for x in d]


def test_fecho_tipografico_continua_dentro_da_zona_segura(tmp_path):
    """O movimento novo (empurrão de 3%, deriva de 24 px) não tira nenhuma linha da zona segura: o checar do kit passa, no centro
    e na escada à esquerda."""
    if shutil.which("node") is None or not pathlib.Path("/opt/pw-browsers").exists():
        pytest.skip("sem node ou o Chromium do kit nesta máquina")
    for alinhar in ("centro", "esquerda"):
        comp = {"nome": "fecho-zona", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 3.0, "cor": "#0B0B0C",
                "camadas": [{"id": "fecho", "modelo": "cartao_tipo", "de": 1.0, "ate": 2.9996,
                             "props": {"partes": ["VEM DAR UM", "*ALÔ NO SUPER KAL*"], "tempos": [1.05, 1.4], "cor": "preto",
                                       "alinhar": alinhar}}]}
        arq = tmp_path / f"zona_{alinhar}.json"
        arq.write_text(json.dumps(comp), encoding="utf-8")
        r = subprocess.run(["node", "ferramentas/checar.cjs", str(arq)], cwd=KIT, capture_output=True, text=True, timeout=300,
                           check=False)
        assert r.returncode == 0 and "tudo dentro das regras" in r.stdout, r.stdout[-600:] + r.stderr[-300:]
