"""FX "gl": transições por shader (gl-transitions 3.5.0 vendorizado + PessoaRevela da casa), motor/etapas/montagem/gl.py.

O porte numpy roda sempre (sem moderngl); o caminho GL só é testado se moderngl abrir um contexto EGL nesta máquina.
O teste central compõe dois quadros sintéticos e confere que o meio de cada transição mistura os dois."""
import copy
import json

import numpy as np
import pytest

from motor import config
from motor.etapas.montagem import fx as FX
from motor.etapas.montagem import gl as GL

H, W = 192, 108
SEIS = ("chicote", "zoom_blur", "luma", "pixelize", "glitch", "pessoa")


@pytest.fixture(autouse=True)
def _sem_modelo(monkeypatch):
    """Sem rede e sem RVM nos testes: a máscara da pessoa vem do teste (ou falta, e o mapa vira radial)."""
    monkeypatch.setattr(GL, "alfa_pessoa", lambda bgr: None)
    GL._MAPAS.clear()


def _quadros():
    """A: vermelho com listras verticais; B: azul com listras horizontais (BGR). Qualquer mistura fica entre os dois."""
    yy, xx = np.mgrid[0:H, 0:W]
    a = np.zeros((H, W, 3), np.uint8)
    a[..., 2] = 200
    a[..., 1] = np.where((xx // 6) % 2 == 0, 40, 90).astype(np.uint8)
    b = np.zeros((H, W, 3), np.uint8)
    b[..., 0] = 210
    b[..., 1] = np.where((yy // 8) % 2 == 0, 60, 120).astype(np.uint8)
    b[..., 2] = 30
    return a, b


def _alfa(out, a, b) -> float:
    """Peso de B no quadro (mínimos quadrados de out ≈ (1 − α)·A + α·B): 0 = só A, 1 = só B."""
    o, x, y = (z.astype(np.float64).ravel() for z in (out, a, b))
    d = y - x
    return float(np.dot(o - x, d) / np.dot(d, d))


# ---------------------------------------------------------------- o pedido: o meio mistura os dois
@pytest.mark.parametrize("nome", SEIS)
def test_meio_da_transicao_mistura_os_dois_quadros(nome):
    a, b = _quadros()
    out = GL.transicao(a, b, 0.5, nome, motor="numpy")
    assert out.shape == a.shape and out.dtype == np.uint8
    al = _alfa(out, a, b)
    assert 0.15 < al < 0.85, (nome, al)
    assert not np.array_equal(out, a) and not np.array_equal(out, b)
    # nas pontas: 0 = o quadro que sai, 1 = o que entra (o luma deixa no A o 1% de pixels com mapa = 1 em p = 1)
    assert _alfa(GL.transicao(a, b, 0.0, nome, motor="numpy"), a, b) < 0.03, nome
    assert _alfa(GL.transicao(a, b, 1.0, nome, motor="numpy"), a, b) > 0.97, nome


@pytest.mark.parametrize("nome", SEIS)
def test_progresso_anda_de_a_para_b(nome):
    a, b = _quadros()
    al = [_alfa(GL.transicao(a, b, p, nome, motor="numpy"), a, b) for p in (0.1, 0.5, 0.9)]
    assert al[0] < al[1] < al[2], (nome, al)


def test_deterministico():
    a, b = _quadros()
    for nome in SEIS:
        x = GL.transicao(a, b, 0.42, nome, motor="numpy")
        y = GL.transicao(a, b, 0.42, nome, motor="numpy")
        assert np.array_equal(x, y), nome


# ---------------------------------------------------------------- no EDL, pelo fx.aplicar (contrato do salto)
def test_janela_centrada_no_corte_com_a_duracao_do_apelido():
    e = {"tipo": "gl", "nome": "pixelize", "t": 1.0}
    assert "gl" in FX.CENTRADOS
    assert FX.janela(e) == pytest.approx((0.8, 1.2))                     # pixelize: 0,40 s
    assert FX.janela({**e, "dur": 0.3}) == pytest.approx((0.85, 1.15))   # o EDL manda
    assert FX.janela({**e, "nome": "pessoa"}) == pytest.approx((0.725, 1.275))
    assert FX.meio(e) == pytest.approx(1.0)
    assert FX.janelas_escuras([e]) == []
    assert FX.ativos([e], 1.0) and not FX.ativos([e], 0.79) and not FX.ativos([e], 1.2)


def test_fx_aplicar_usa_o_vizinho_de_cada_lado_do_corte():
    a, b = _quadros()
    e = {"tipo": "gl", "nome": "pixelize", "t": 1.0, "dur": 0.4}
    # antes do corte: o quadro ao vivo é o A, o seguinte é o B
    antes = FX.aplicar(a.copy(), 0.99, [e], [], {"seguinte": lambda: b})
    # depois do corte: o quadro ao vivo é o B, o anterior é o A
    depois = FX.aplicar(b.copy(), 1.01, [e], [], {"anterior": lambda: a})
    assert 0.35 < _alfa(antes, a, b) < 0.65 and 0.35 < _alfa(depois, a, b) < 0.65
    p_antes = (0.99 - 0.8) / 0.4
    assert np.array_equal(antes, GL.transicao(a, b, p_antes, "pixelize", motor="numpy"))
    # fora da janela o quadro passa intacto
    for tt in (0.5, 0.79, 1.2, 2.0):
        assert np.array_equal(FX.aplicar(a.copy(), tt, [e], [], {"seguinte": lambda: b}), a), tt


def test_sem_vizinho_nunca_entra_preto():
    a, _ = _quadros()
    out = FX.aplicar(a.copy(), 0.99, [{"tipo": "gl", "nome": "chicote", "t": 1.0}], [], None)
    assert out.mean() > 0.8 * a.mean()


# ---------------------------------------------------------------- pessoa: a máscara faz o mapa
def test_mapa_pessoa_nasce_do_contorno(monkeypatch):
    disco = np.zeros((640, 360), np.float32)
    yy, xx = np.mgrid[0:640, 0:360]
    disco[(yy - 400) ** 2 + (xx - 180) ** 2 < 90 ** 2] = 1.0
    monkeypatch.setattr(GL, "alfa_pessoa", lambda bgr: disco)
    a, b = _quadros()
    m = GL.mapa("pessoa", b, 1080, 1920, "entra")
    assert m.shape == (640, 360)
    assert m[400, 180] < 0.05                                          # a pessoa chega primeiro
    assert m[400, 290] < m[400, 340] and m[200, 180] < m[20, 180]       # e a frente anda do contorno para fora
    s = GL.mapa("pessoa", b, 1080, 1920, "sai")
    assert s[400, 180] > 0.95 and s[400, 290] < 0.2                     # 'sai': o fundo troca primeiro, a pessoa por último


def test_pessoa_sem_modelo_vira_radial_e_segue():
    a, b = _quadros()
    m = GL.mapa("pessoa", b, W, H)
    r = GL.mapa("radial", None, W, H)
    assert np.allclose(m, r)
    out = GL.transicao(a, b, 0.5, "pessoa", motor="numpy")
    assert 0.15 < _alfa(out, a, b) < 0.85


# ---------------------------------------------------------------- EDL: problemas e schema
def test_problemas_do_edl():
    base = {"formato": {"fps": 30}, "planos": [], "motion": []}
    ok = [{"tipo": "gl", "nome": n, "t": 1.0 + i} for i, n in enumerate(SEIS)]
    ok += [{"tipo": "gl", "nome": "CrossWarp", "t": 9.0}, {"tipo": "gl", "nome": "luma", "t": 10.0, "params": {"mapa": "radial"}},
           {"tipo": "gl", "nome": "pessoa", "t": 11.0, "params": {"quem": "sai", "brilho": 0.2}},
           {"tipo": "gl", "nome": "chicote", "t": 12.0, "dir": 1, "params": {"blur": 0.7}}]
    assert FX.problemas({**base, "fx": ok}) == []
    ruins = [{"tipo": "gl", "nome": "Mosaico", "t": 1.0}, {"tipo": "gl", "t": 2.0},
             {"tipo": "gl", "nome": "luma", "t": 3.0, "params": {"mapa": "nuvem"}},
             {"tipo": "gl", "nome": "pixelize", "t": 4.0, "params": {"tamanho": 3}},
             {"tipo": "gl", "nome": "pessoa", "t": 5.0, "params": {"quem": "todos"}},
             {"tipo": "gl", "nome": "glitch", "t": 6.0, "dur": 0.05}]
    pr = FX.problemas({**base, "fx": ruins})
    assert len(pr) == 6, pr
    assert any("Mosaico" in x for x in pr) and any("nuvem" in x for x in pr) and any("tamanho" in x for x in pr)
    assert any("pisca" in x for x in pr) and any("todos" in x for x in pr)


def test_schema_do_edl_aceita_gl():
    from validar import erros
    esquema = json.loads((config.SCHEMAS / "edl.schema.json").read_text(encoding="utf-8"))
    assert "gl" in esquema["properties"]["fx"]["items"]["properties"]["tipo"]["enum"]
    exemplo = json.loads((config.SCHEMAS / "exemplos" / "edl.json").read_text(encoding="utf-8"))
    edl = copy.deepcopy(exemplo)
    edl["fx"] = list(edl.get("fx") or []) + [{"tipo": "gl", "nome": "pessoa", "t": 1.0, "dur": 0.55,
                                               "params": {"quem": "entra", "brilho": 0.4, "borda": [0.9, 0.14, 0.1, 1.0]}}]
    assert erros("edl", edl) == []
    edl["fx"][-1]["params"] = {"brilho": {"x": 1}}
    assert erros("edl", edl) != []
    edl["fx"][-1] = {"tipo": "shader", "t": 1.0}
    assert erros("edl", edl) != []


# ---------------------------------------------------------------- vendor: 447 shaders, licença, índice
def test_vendor_completo_e_licencas():
    glsl = sorted((GL.GLT / "glsl3").glob("*.glsl"))
    assert len(glsl) == 447
    idx = GL.indice()
    assert set(idx) == {p.stem for p in glsl}
    lic = [v["licenca"] for v in idx.values()]
    assert lic.count("MIT") == 445 and sorted(x for x in lic if x != "MIT") == ["BSD 2 Clause", "BSD 3 Clause"]
    for nome in ("InvertedPageCurl", "StereoViewer"):                   # BSD: o aviso fica no arquivo
        assert "Redistributions of source code must retain" in GL.fonte(nome)
    assert "Permission is hereby granted" in (GL.GLT / "LICENSE").read_text(encoding="utf-8")
    origem = (GL.PASTA / "ORIGEM.md").read_text(encoding="utf-8")
    assert "993fcf82fd4e47edb018483e645be2aff45f102a" in origem and "3.5.0" in origem
    assert "Permission is hereby granted" in origem
    for n in SEIS:
        GL.fonte(GL.shader_de(n))                                        # todo apelido tem o arquivo


def test_padroes_lidos_da_fonte_batem_com_o_indice():
    """O leitor de `// = valor` (usado nos shaders da casa) devolve os mesmos padrões que o índice oficial nos 447."""
    for nome, it in GL.indice().items():
        lidos = {}
        for tp, un, val in GL._UNIFORM.findall(GL.fonte(nome)):
            if tp == "sampler2D" or not val or un not in it["padrao"]:
                continue
            lidos[un] = (tp, GL.numeros(val), it["padrao"][un])
        for un, (tp, nums, esp) in lidos.items():
            if isinstance(esp, bool):
                continue
            esp = esp if isinstance(esp, list) else [esp]
            got = nums * len(esp) if len(nums) == 1 else nums[:len(esp)]
            assert np.allclose(got, esp), (nome, un, got, esp)
    tipos, padrao, tex = GL.assinatura("creat/PessoaRevela")
    assert tex == ("luma",) and padrao["borda"] == [0.898, 0.137, 0.106, 1.0] and padrao["suavidade"] == 0.06


# ---------------------------------------------------------------- motor: queda segura e GL quando houver
def test_sem_porte_e_sem_gl_sai_dissolve(monkeypatch):
    monkeypatch.setenv("EDITOR_GL", "numpy")
    a, b = _quadros()
    out = GL.transicao(a, b, 0.5, "CrossWarp")
    assert np.abs(out.astype(int) - GL._np_fade(a, b, 0.5, {}, {}).astype(int)).max() <= 1


def test_editor_gl_exige_o_contexto(monkeypatch):
    if GL.motor_gl() is not None:
        pytest.skip("moderngl abriu: o caminho GL tem teste próprio")
    monkeypatch.setenv("EDITOR_GL", "gl")
    a, b = _quadros()
    with pytest.raises(RuntimeError):
        GL.transicao(a, b, 0.5, "pixelize")


@pytest.mark.parametrize("nome", ("luma", "pixelize", "pessoa", "zoom_blur", "chicote"))
def test_gl_igual_ao_porte(nome):
    """Só roda onde moderngl + EGL abrem: o GLSL vendorizado e o porte numpy dão o mesmo quadro (critério do gl-transitions)."""
    if GL.motor_gl() is None:
        pytest.skip(f"sem contexto GL: {GL.estado()['motivo']}")
    rng = np.random.default_rng(1)
    a = np.clip(np.repeat(np.repeat(rng.integers(0, 256, (24, 14, 3)), 8, 0), 8, 1), 0, 255).astype(np.uint8)[:H, :W]
    b = a[::-1, ::-1].copy()
    tex = {"luma": GL.mapa("radial", None, W, H)}
    g = GL.transicao(a, b, 0.4, nome, motor="gl", texturas=tex)
    n = GL.transicao(a, b, 0.4, nome, motor="numpy", texturas=tex)
    assert (np.abs(g.astype(int) - n.astype(int)).max(axis=2) > 16).mean() <= 0.01
