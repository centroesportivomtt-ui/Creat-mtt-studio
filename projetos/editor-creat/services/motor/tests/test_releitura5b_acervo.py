"""Releitura do editor, onda 5b (16/12/2026), frente «o acervo novo entra no filme».

O acervo ganhou filtros de cor (.cube) e texturas (grão, poeira, vazamento de luz, papel). Agora:
(a) a direção escolhe um filtro e uma textura por id da biblioteca, para o filme (`acervo`) ou por bloco (`bloco.acervo`);
    sem escolha, a linguagem pode ter um padrão, que só entra se o item existe na biblioteca; id que não existe vira aviso e
    o filme segue sem ele;
(b) a montagem aplica o filtro (lut3d do ffmpeg) DEPOIS da cor por ambiente (que já mora no arquivo do plano), misturado com a
    identidade e com a pele protegida na própria tabela (a pele não sai da faixa do vetorscópio nem estoura a luz), e a textura
    por cima da imagem em mistura suave (4 a 12%), por baixo de legenda e grafismos do kit.

Cada teste de mudança falha no código de antes (cor.cube_misturado, comp.Acervo, edl.acervo e o campo da direção não
existiam) e passa no novo. Os de compatibilidade guardam o que não pode mudar: EDL sem o campo = filme igual ao de hoje.
Sem rede e sem API.
"""
import copy
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import catalogo, resolvedor
from motor.etapas import cor as COR
from motor.etapas import linguagens as LING
from motor.etapas.montagem import comp as C
from motor.ferramentas import acervo_gerar as GER
from motor.memoria.loja import Loja

W, H, FPS = 180, 320, 30

# tons de pele do mais claro ao mais escuro (BGR 8 bits), todos dentro da máscara de pele da casa (cor.mascara_pele)
PELES_BGR = [(150, 180, 232), (118, 150, 210), (90, 125, 185), (62, 92, 150), (45, 66, 110)]


# ---------------------------------------------------------------- auxiliares
def _cube(pasta: Path, ident: str, tab: np.ndarray | None = None) -> str:
    arq = pasta / f"{ident}.cube"
    if tab is not None:
        COR.gravar_cube(tab, arq, ident)
    else:
        arq.write_text(GER.gerar_cube(ident, 17), encoding="utf-8")
    return str(arq)


def _lut_que_estraga(pasta: Path) -> str:
    """Filtro «neon» de propósito ruim para pele: puxa tudo para ciano-verde e clareia +0,18. Aplicado inteiro, a pele sai da
    faixa do vetorscópio e estoura; é o pior caso que a proteção precisa segurar."""
    ident = COR.identidade_cube(17)
    r, g, b = ident[..., 0], ident[..., 1], ident[..., 2]
    tab = np.stack([r * 0.55, g * 0.95 + 0.18, b * 0.9 + 0.25], axis=-1)
    return _cube(pasta, "neon-ruim", np.clip(tab, 0, 1))


def _quadro_pele() -> np.ndarray:
    """Quadro sintético 160x100: 5 faixas de pele em cima, cinza e azul embaixo (o que o filtro pode mexer à vontade)."""
    img = np.zeros((160, 100, 3), np.uint8)
    for i, c in enumerate(PELES_BGR):
        img[i * 20:(i + 1) * 20] = c
    img[100:130] = (128, 128, 128)
    img[130:160] = (180, 90, 40)
    return img


def _lut3d_ffmpeg(img_bgr: np.ndarray, cube: str) -> np.ndarray:
    """Aplica o .cube com o MESMO filtro da montagem (lut3d tetraédrica do ffmpeg) num quadro BGR."""
    h, w = img_bgr.shape[:2]
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-i", "-",
                        "-vf", f"lut3d=file={C._escapar_filtro(cube)}:interp=tetrahedral", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                       input=img_bgr.tobytes(), capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3)


def _pele_ok(antes_bgr, depois_bgr) -> list[str]:
    """Problemas da pele depois do filtro: ângulo fora de PELE_FAIXA, luz que subiu mais de 0,10 ou passou de 0,92."""
    prob = []
    for i in range(len(PELES_BGR)):
        a = antes_bgr[i * 20 + 5:i * 20 + 15].reshape(-1, 3).mean(0)[::-1] / 255.0
        d = depois_bgr[i * 20 + 5:i * 20 + 15].reshape(-1, 3).mean(0)[::-1] / 255.0
        ang = COR.angulo_rgb(d)
        ya, yd = (float(np.dot(x, [0.299, 0.587, 0.114])) for x in (a, d))
        if not COR.PELE_FAIXA[0] <= ang <= COR.PELE_FAIXA[1]:
            prob.append(f"pele {i}: ângulo {ang:.0f}")
        if yd > ya + 0.10 or (yd > 0.92 and ya <= 0.92):
            prob.append(f"pele {i}: luz {ya:.2f} -> {yd:.2f}")
    return prob


# ---------------------------------------------------------------- (b) o filtro não estoura a pele
def test_lut_que_estraga_a_pele_sai_misturado_com_a_pele_na_faixa(tmp_path):
    img = _quadro_pele()
    cru = _lut3d_ffmpeg(img, _lut_que_estraga(tmp_path))
    assert _pele_ok(img, cru), "o filtro de prova precisa estragar a pele quando entra inteiro"
    cube, med = COR.cube_misturado(_lut_que_estraga(tmp_path), 1.0, tmp_path / "luts")
    fora = _lut3d_ffmpeg(img, cube)
    assert _pele_ok(img, fora) == [], _pele_ok(img, fora)
    assert med["recuos"] >= 1 and med["pele_w_media"] <= 0.5
    # e o filtro continua agindo no que não é pele (o azul do fundo muda de verdade)
    assert np.abs(fora[135:155].astype(int) - img[135:155].astype(int)).mean() > 20


@pytest.mark.parametrize("ident", ["cinema-quente", "teal-laranja-suave", "neon-urbano", "verao-vivo", "noturno", "bleach-bypass"])
def test_filtros_do_acervo_na_intensidade_da_linguagem_nao_tiram_a_pele_da_faixa(tmp_path, ident):
    img = _quadro_pele()
    cube, _ = COR.cube_misturado(_cube(tmp_path, ident), 0.5, tmp_path / "luts")
    assert _pele_ok(img, _lut3d_ffmpeg(img, cube)) == []


def test_intensidade_zero_e_identidade_e_pb_tira_a_cor_da_pele_junto(tmp_path):
    img = _quadro_pele()
    zero, _ = COR.cube_misturado(_cube(tmp_path, "neon-urbano"), 0.0, tmp_path / "luts")
    assert np.abs(_lut3d_ffmpeg(img, zero).astype(int) - img.astype(int)).max() <= 1
    pb, med = COR.cube_misturado(_cube(tmp_path, "pb-contrastado"), 1.0, tmp_path / "luts")
    assert med["monocromatica"] is True                # P&B: pele colorida num filme P&B seria defeito, não proteção
    out = _lut3d_ffmpeg(img, pb).astype(int)
    assert np.abs(out[:100, :, 2] - out[:100, :, 0]).mean() < 12


def test_cube_ruim_vira_erro_legivel(tmp_path):
    arq = tmp_path / "ruim.cube"
    arq.write_text("LUT_1D_SIZE 4\n0 0 0\n", encoding="utf-8")
    with pytest.raises(ValueError):
        COR.ler_cube(arq)


# ---------------------------------------------------------------- (a) a direção escolhe, a linguagem tem padrão
ACERVO_SERVIDOR = {
    "lut": [{"id": "cinema-quente", "chave": "biblioteca/luts/cinema-quente.cube", "intensidade": 1.0},
            {"id": "pb-contrastado", "chave": "biblioteca/luts/pb-contrastado.cube", "intensidade": 0.8}],
    "textura": [{"id": "grao-fino", "chave": "biblioteca/texturas/grao-fino.png", "mistura": "overlay", "midia": "imagem"},
                {"id": "poeira-viva", "chave": "biblioteca/texturas/poeira-viva.mp4", "mistura": "screen", "midia": "video"}],
}


@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _resolver(base, d, **kw):
    an, cat, loja = base
    return resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), TRILHAS, vocabulario=loja.vocabulario(), **kw)


def _nova(linguagem="bastidor_vivo"):
    d = direcao()
    d["linguagem"] = linguagem
    d["vel_fala"] = 1.0
    d["blocos"][1]["texto_tela"] = [{"texto": "AUTOMAÇÃO", "na_palavra": "automação"}]
    d["blocos"][1]["cobertura"][0]["na_palavra"] = "inteligência"
    return d


def test_direcao_escolhe_filtro_e_textura_por_id_e_o_edl_leva_chave_e_forca(base):
    d = direcao()
    d["acervo"] = {"lut": {"id": "cinema-quente", "intensidade": 0.6}, "textura": {"id": "grao-fino", "opacidade": 0.08}}
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d, acervo=ACERVO_SERVIDOR)
    a = edl["acervo"]
    assert a["lut"] == {"id": "cinema-quente", "chave": "biblioteca/luts/cinema-quente.cube", "intensidade": 0.6, "de": "direcao"}
    assert a["textura"]["chave"].endswith("grao-fino.png") and a["textura"]["opacidade"] == 0.08
    assert a["textura"]["mistura"] == "overlay" and a["textura"]["de"] == "direcao"
    assert validar.erros("edl", edl) == []


def test_opacidade_fora_da_faixa_vira_aviso_e_teto_da_ficha_limita_o_filtro(base):
    d = direcao()
    d["acervo"] = {"lut": {"id": "pb-contrastado", "intensidade": 1.0}, "textura": {"id": "grao-fino", "opacidade": 0.2}}
    r = resolvedor.Resolvedor(d, *_args(base), acervo=ACERVO_SERVIDOR)
    edl = r.resolver()
    assert edl["acervo"]["textura"]["opacidade"] == LING.TEXTURA_OPACIDADE[1]          # 0,12: grão que se sente e não se vê
    assert edl["acervo"]["lut"]["intensidade"] == 0.8                                  # a ficha do P&B limita a 0,8
    assert any("opacidade 0.2" in a for a in r.avisos)


def _args(base):
    an, cat, loja = base
    return cat, {an["arquivo"]["id"]: an}, loja.modelo("evento-reel"), TRILHAS


def test_id_que_nao_existe_no_servidor_vira_aviso_e_o_filme_segue_sem_ele(base):
    d = direcao()
    d["acervo"] = {"lut": {"id": "nao-existe"}}
    r = resolvedor.Resolvedor(d, *_args(base), acervo=ACERVO_SERVIDOR)
    edl = r.resolver()
    assert "acervo" not in edl
    assert any("nao-existe" in a and "não está no acervo" in a for a in r.avisos)


def test_direcao_antiga_sem_campo_e_sem_linguagem_sai_igual_a_de_hoje(base):
    d = direcao()
    velho = _resolver(base, copy.deepcopy(d))
    com_biblioteca = _resolver(base, copy.deepcopy(d), acervo=ACERVO_SERVIDOR)
    assert "acervo" not in velho and "acervo" not in com_biblioteca
    assert velho == com_biblioteca


def test_linguagem_tem_padrao_so_se_o_item_existe_na_biblioteca(base):
    # 16/12 (fechamento): o padrão vale para a direção do contrato 5b (com o campo `acervo`, mesmo vazio, ou a nova)
    edl = _resolver(base, {**_nova("bastidor_vivo"), "acervo": {}}, acervo=ACERVO_SERVIDOR)
    pad = LING.acervo_padrao(LING.obter("bastidor_vivo"))
    assert edl["acervo"]["lut"]["id"] == pad["lut"]["id"] == "cinema-quente" and edl["acervo"]["lut"]["de"] == "linguagem"
    assert edl["acervo"]["lut"]["intensidade"] == pad["lut"]["intensidade"]
    assert edl["acervo"]["textura"]["id"] == "grao-fino" and edl["acervo"]["textura"]["opacidade"] == pad["textura"]["opacidade"]
    # biblioteca vazia (o acervo ainda não subiu): nada entra e nada quebra
    assert "acervo" not in _resolver(base, {**_nova("bastidor_vivo"), "acervo": {}}, acervo={})
    # linguagem que não usa (comunicado: imagem limpa)
    assert "acervo" not in _resolver(base, {**_nova("comunicado_claro"), "acervo": {}}, acervo=ACERVO_SERVIDOR)


# ---------------------------------------------------------------- fechamento da 5b (16/12): achados do revisor
def test_direcao_da_onda5_ja_entregue_nao_ganha_filtro_quando_o_acervo_sobe(base):
    """Direção com `linguagem` e sem `acervo` (onda 5, no ar) re-resolvida depois que o acervo subiu: a imagem não muda
    sozinha. No código da frente ela ganhava o filtro e o grão do padrão da linguagem."""
    d = _nova("bastidor_vivo")
    sem_biblioteca = _resolver(base, copy.deepcopy(d), acervo={})
    com_biblioteca = _resolver(base, copy.deepcopy(d), acervo=ACERVO_SERVIDOR)
    assert "acervo" not in com_biblioteca
    assert sem_biblioteca == com_biblioteca


def test_direcao_nova_grava_o_padrao_e_a_remontagem_sai_igual(base):
    """A direção recém-escrita (exigir_ancora=True, o sinal de direção nova) recebe o padrão e ele fica GRAVADO nela: a
    direção guardada, re-resolvida como ajuste (sem exigir), dá o mesmo filtro e a mesma textura, com a origem «linguagem»."""
    d = _nova("bastidor_vivo")
    nova = _resolver(base, d, acervo=ACERVO_SERVIDOR, exigir_ancora=True)
    pad = LING.acervo_padrao(LING.obter("bastidor_vivo"))
    assert d["acervo"]["lut"] == {"id": "cinema-quente", "intensidade": pad["lut"]["intensidade"]}
    assert d["acervo"]["textura"]["id"] == "grao-fino"
    assert validar.erros("direcao", d) == []
    guardada = _resolver(base, copy.deepcopy(d), acervo=ACERVO_SERVIDOR)
    assert guardada["acervo"] == nova["acervo"] and guardada["acervo"]["lut"]["de"] == "linguagem"
    # o acervo ainda não tinha subido quando o filme nasceu: fica gravado «nenhum» e a remontagem continua sem filtro
    d2 = _nova("bastidor_vivo")
    _resolver(base, d2, acervo={}, exigir_ancora=True)
    assert d2["acervo"] == {"lut": {"id": "nenhum"}, "textura": {"id": "nenhum"}}
    assert "acervo" not in _resolver(base, copy.deepcopy(d2), acervo=ACERVO_SERVIDOR)


def test_intensidade_que_nao_e_numero_vira_aviso_e_nao_derruba(base):
    d = direcao()
    d["acervo"] = {"lut": {"id": "cinema-quente", "intensidade": None}, "textura": {"id": "grao-fino", "opacidade": "forte"}}
    r = resolvedor.Resolvedor(d, *_args(base), acervo=ACERVO_SERVIDOR)
    edl = r.resolver()
    assert edl["acervo"]["lut"]["intensidade"] == LING.LUT_INTENSIDADE_PADRAO
    assert edl["acervo"]["textura"]["opacidade"] == LING.TEXTURA_OPACIDADE_PADRAO
    assert sum("não é número" in a for a in r.avisos) == 2


def test_arquivo_do_acervo_que_faltou_ou_sumiu_e_procurado_de_novo(tmp_path, monkeypatch):
    """A falta (R2 fora do ar um instante) não fica guardada para sempre, e o caminho apagado pela limpeza do cache local é
    procurado de novo. No código da frente os dois ficavam guardados até reiniciar o processo."""
    from motor import config as CONFIG
    from motor import provedores as PROV
    arq = tmp_path / "cache" / "x.cube"
    estado = {"no_ar": False}

    class Arm:
        def existe(self, chave):
            return estado["no_ar"]

        def caminho_local(self, chave):
            arq.parent.mkdir(exist_ok=True)
            arq.write_text("x", encoding="utf-8")
            return arq
    monkeypatch.setattr(CONFIG, "Config", lambda: None)
    monkeypatch.setattr(PROV, "armazenamento_de", lambda cfg: Arm())
    monkeypatch.setattr(C, "_ARQ_ACERVO", {})
    assert C._arquivo_acervo("biblioteca/luts/x.cube") is None
    estado["no_ar"] = True
    assert C._arquivo_acervo("biblioteca/luts/x.cube") == str(arq)
    arq.unlink()                                         # a limpeza do cache local apagou o arquivo
    assert C._arquivo_acervo("biblioteca/luts/x.cube") == str(arq) and arq.exists()


def test_cube_subido_de_novo_com_a_mesma_chave_refaz_as_partes(tmp_path):
    res = {"P0": {"arquivo": _plano(tmp_path / "p0.mp4")}}
    cube = Path(_cube(tmp_path, "cinema-quente"))
    e = _edl({"lut": {"id": "a", "chave": str(cube), "intensidade": 0.4}})
    k1 = C.chaves_partes(e, res, None, None, [(0, FPS)], crf=17, threads=2)[0]
    cube.write_text(GER.gerar_cube("pb-contrastado", 17), encoding="utf-8")
    k2 = C.chaves_partes(e, res, None, None, [(0, FPS)], crf=17, threads=2)[0]
    assert k1 != k2


def test_mudar_a_mistura_do_filtro_em_cor_py_refaz_as_partes(monkeypatch):
    real = Path.read_bytes
    monkeypatch.setattr(C, "_IMPRESSAO", [])
    h1 = C._impressao_codigo()

    def outra(self):
        b = real(self)
        return b + b"# mudou" if self.name == "cor.py" else b
    monkeypatch.setattr(Path, "read_bytes", outra)
    monkeypatch.setattr(C, "_IMPRESSAO", [])
    assert C._impressao_codigo() != h1


def test_composicao_em_partes_leva_os_avisos_do_acervo(tmp_path):
    """Filme longo (composição em partes): o aviso do filtro sem arquivo chega ao relatório final, como no filme inteiro."""
    res = {f"P{i}": {"arquivo": _plano(tmp_path / f"p{i}.mp4")} for i in range(4)}
    sem = {"lut": {"id": "x", "chave": "/nao/existe.cube", "intensidade": 0.5}}
    r = C.compor(_edl(sem, n=4), res, None, None, tmp_path / "f.mp4", partes=2, nice=0, threads=3)
    assert len(r.get("partes") or []) == 2
    assert r["acervo"]["avisos"] and all("segue sem" in a for a in r["acervo"]["avisos"])
    assert len(r["acervo"]["avisos"]) == 1                   # o mesmo aviso das duas partes aparece uma vez


def test_quadro_segurado_no_comeco_da_parte_leva_o_grao_uma_vez_so(tmp_path, monkeypatch):
    """Parte que começa no meio de um plano cuja leitura falha ali: o quadro segurado vem do vizinho (um_quadro) SEM textura
    e o grão entra uma vez. Antes vinha já com grão e levava o grão de novo (no código da frente, desvio ~2x maior)."""
    res = {"P0": {"arquivo": _plano(tmp_path / "p0.mp4", "0x808080")}}
    e = _edl({"textura": {"id": "g", "chave": _grao(tmp_path), "mistura": "overlay", "opacidade": 0.12}}, n=1)
    C.compor(e, res, None, None, tmp_path / "a.mp4", partes=1, nice=0, crf=6)
    real = C.leitor

    def falha_no_meio(arq, w, h, ss=0.0, **kw):          # a leitura a partir do quadro 19/20 falha; a do fim (27) funciona
        if 0.6 < float(ss) < 0.66:
            return (q for q in ())                       # gerador vazio (tem close, como o leitor de verdade)
        return real(arq, w, h, ss, **kw)
    monkeypatch.setattr(C, "leitor", falha_no_meio)
    C.compor(e, res, None, None, tmp_path / "b.mp4", partes=1, nice=0, crf=6, quadros=(20, FPS))
    a, b = _quadros(tmp_path / "a.mp4"), _quadros(tmp_path / "b.mp4")
    assert len(b) == FPS - 20
    assert abs(b.std(axis=(1, 2, 3)).mean() - a[20:].std(axis=(1, 2, 3)).mean()) < 0.6
    assert np.abs(a[20:] - b).mean() < 1.5


def test_todo_padrao_de_linguagem_fica_nas_faixas():
    usam = 0
    for lid in LING.ids():
        p = LING.acervo_padrao(LING.obter(lid))
        usam += bool(p.get("lut") or p.get("textura"))
        if p.get("lut"):
            assert LING.LUT_INTENSIDADE[0] <= p["lut"]["intensidade"] <= 0.5, lid       # vem por cima da cor por ambiente
        if p.get("textura"):
            assert 0.04 <= p["textura"]["opacidade"] <= 0.12, lid
    assert usam >= 6                                   # quase todas têm a sua cara; o comunicado fica limpo


def test_bloco_vence_o_filme_e_nenhum_desliga_ali(base):
    d = direcao()
    d["acervo"] = {"lut": {"id": "cinema-quente"}, "textura": {"id": "grao-fino"}}
    d["blocos"][1]["acervo"] = {"lut": {"id": "nenhum"}, "textura": {"id": "poeira-viva", "opacidade": 0.1}}
    assert validar.erros("direcao", d) == []
    edl = _resolver(base, d, acervo=ACERVO_SERVIDOR)
    b2 = edl["acervo"]["blocos"]["B2"]
    assert b2["lut"] is None and b2["textura"]["id"] == "poeira-viva" and b2["textura"]["midia"] == "video"
    assert validar.erros("edl", edl) == []


def test_biblioteca_do_servidor_e_lida_quando_ninguem_passa_o_acervo(base, dados):
    from motor import biblioteca as BIB
    pasta = Path(dados) / "biblioteca"
    pasta.mkdir(parents=True)
    lic = {"tipo": "propria", "fonte": "creat.MTT", "uso_comercial": True}
    (pasta / "luts.json").write_text(
        '[{"id": "cinema-quente", "tipo": "lut", "chave": "biblioteca/luts/cinema-quente.cube", "ativo": true, "licenca": '
        + __import__("json").dumps(lic) + "}]", encoding="utf-8")
    assert BIB.acervo_valido(type("c", (), {"dados": dados})(), "lut")[0], "a ficha de prova precisa ser válida"
    d = direcao()
    d["acervo"] = {"lut": {"id": "cinema-quente", "intensidade": 0.4}}
    edl = _resolver(base, d)
    assert edl["acervo"]["lut"]["chave"] == "biblioteca/luts/cinema-quente.cube"


# ---------------------------------------------------------------- (b) montagem: ordem das camadas e item que falta
def _plano(arq: Path, cor_lavfi: str = "testsrc2") -> str:
    fonte = f"testsrc2=s={W}x{H}:r={FPS}:d=1" if cor_lavfi == "testsrc2" else f"color=c={cor_lavfi}:s={W}x{H}:r={FPS}:d=1"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", fonte, "-pix_fmt", "yuv420p", str(arq)], check=True)
    return str(arq)


def _edl(acervo=None, n=1):
    e = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": float(n), "fx": [],
         "planos": [{"id": f"P{i}", "t0": float(i), "t1": float(i + 1), "bloco": f"B{i + 1}"} for i in range(n)]}
    if acervo is not None:
        e["acervo"] = acervo
    return e


def _quadros(arq) -> np.ndarray:
    b = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(arq), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                       capture_output=True, check=True).stdout
    return np.frombuffer(b, np.uint8).reshape(-1, H, W, 3).astype(np.int16)


def _kit_caixa(pasta: Path, n: int) -> str:
    """PNG do kit por quadro: caixa branca opaca (a legenda) no meio, resto transparente."""
    import cv2
    pasta.mkdir()
    img = np.zeros((H, W, 4), np.uint8)
    img[140:180, 30:150] = (255, 255, 255, 255)
    cv2.imwrite(str(pasta / "quadro_00000.png"), img)
    for k in range(1, n):
        (pasta / f"quadro_{k:05d}.png").hardlink_to(pasta / "quadro_00000.png")
    return str(pasta)


def _grao(pasta: Path) -> str:
    import cv2
    rng = np.random.default_rng(7)
    g = np.clip(128 + rng.normal(0, 10, (H, W, 1)), 0, 255).astype(np.uint8).repeat(3, 2)
    arq = pasta / "grao.png"
    cv2.imwrite(str(arq), g)
    return str(arq)


def test_edl_sem_acervo_nao_muda_a_montagem(tmp_path):
    res = {"P0": {"arquivo": _plano(tmp_path / "p0.mp4")}}
    r = C.compor(_edl(), res, None, None, tmp_path / "a.mp4", partes=1, nice=0, crf=12)
    assert "acervo" not in r and C.Acervo.de(_edl(), W, H, FPS) is None
    assert C.Acervo.de(_edl({}), W, H, FPS) is None


def test_item_sem_arquivo_no_servidor_vira_aviso_e_o_filme_sai_igual(tmp_path):
    res = {"P0": {"arquivo": _plano(tmp_path / "p0.mp4")}}
    C.compor(_edl(), res, None, None, tmp_path / "a.mp4", partes=1, nice=0, crf=12)
    sem = {"lut": {"id": "x", "chave": "/nao/existe.cube", "intensidade": 0.5},
           "textura": {"id": "y", "chave": "/nao/existe.png", "mistura": "overlay", "opacidade": 0.08}}
    r = C.compor(_edl(sem), res, None, None, tmp_path / "b.mp4", partes=1, nice=0, crf=12)
    assert len(r["acervo"]["avisos"]) == 2 and all("segue sem" in a for a in r["acervo"]["avisos"])
    assert np.abs(_quadros(tmp_path / "a.mp4") - _quadros(tmp_path / "b.mp4")).mean() < 0.01


def test_cube_ilegivel_vira_aviso_e_nao_derruba(tmp_path):
    ruim = tmp_path / "ruim.cube"
    ruim.write_text("TITLE x\nLUT_3D_SIZE 2\n0 0 0\n", encoding="utf-8")
    res = {"P0": {"arquivo": _plano(tmp_path / "p0.mp4")}}
    r = C.compor(_edl({"lut": {"id": "r", "chave": str(ruim), "intensidade": 0.5}}), res, None, None, tmp_path / "b.mp4",
                 partes=1, nice=0, crf=12)
    assert any("ilegível" in a for a in r["acervo"]["avisos"]) and len(_quadros(tmp_path / "b.mp4")) == FPS


def test_lut_entra_na_imagem_e_textura_fica_por_baixo_da_legenda(tmp_path):
    res = {"P0": {"arquivo": _plano(tmp_path / "p0.mp4", "0x3070A0")}}         # plano liso (cor por ambiente já aplicada)
    kit = _kit_caixa(tmp_path / "kit", FPS)
    pb = _cube(tmp_path, "pb-contrastado")
    C.compor(_edl(), res, kit, None, tmp_path / "a.mp4", partes=1, nice=0, crf=8)
    acv = {"lut": {"id": "pb", "chave": pb, "intensidade": 1.0},
           "textura": {"id": "g", "chave": _grao(tmp_path), "mistura": "overlay", "opacidade": 0.12}}
    r = C.compor(_edl(acv), res, kit, None, tmp_path / "b.mp4", partes=1, nice=0, crf=8)
    a, b = _quadros(tmp_path / "a.mp4"), _quadros(tmp_path / "b.mp4")
    assert r["acervo"]["planos_lut"] == 1 and r["acervo"]["quadros_textura"] == FPS
    fora = (slice(20, 120), slice(10, 170))
    # o filtro P&B tirou a cor da imagem
    assert np.abs(a[(slice(None),) + fora][..., 2] - a[(slice(None),) + fora][..., 0]).mean() > 40
    assert np.abs(b[(slice(None),) + fora][..., 2] - b[(slice(None),) + fora][..., 0]).mean() < 8
    # a textura aparece na imagem (o plano liso ganha grão) ...
    assert b[(slice(None),) + fora].std(axis=(1, 2)).mean() > a[(slice(None),) + fora].std(axis=(1, 2)).mean() + 1.0
    # ... e a legenda do kit fica limpa por cima (mesmo branco com ou sem filtro e textura)
    caixa = (slice(None), slice(146, 174), slice(36, 144))
    assert np.abs(a[caixa] - b[caixa]).mean() < 1.5 and b[caixa].std(axis=(1, 2)).mean() < 2.0


def test_bloco_desliga_o_filtro_so_nos_planos_dele(tmp_path):
    res = {f"P{i}": {"arquivo": _plano(tmp_path / f"p{i}.mp4", "0x3070A0")} for i in range(2)}
    pb = _cube(tmp_path, "pb-contrastado")
    acv = {"lut": {"id": "pb", "chave": pb, "intensidade": 1.0}, "blocos": {"B2": {"lut": None}}}
    r = C.compor(_edl(acv, n=2), res, None, None, tmp_path / "b.mp4", partes=1, nice=0, crf=10)
    q = _quadros(tmp_path / "b.mp4")
    sat = np.abs(q[..., 2] - q[..., 0]).mean(axis=(1, 2))
    assert sat[: FPS - 2].max() < 8 and sat[FPS + 2:].min() > 40 and r["acervo"]["planos_lut"] == 1


def test_trocar_o_acervo_refaz_as_partes_guardadas(tmp_path):
    res = {"P0": {"arquivo": _plano(tmp_path / "p0.mp4")}}
    eds = [_edl(), _edl({"lut": {"id": "a", "chave": "/a.cube", "intensidade": 0.4}}),
           _edl({"lut": {"id": "a", "chave": "/a.cube", "intensidade": 0.6}})]
    k = [C.chaves_partes(e, res, None, None, [(0, FPS)], crf=17, threads=2)[0] for e in eds]
    assert len(set(k)) == 3
    assert k[0] == C.chaves_partes(_edl(), res, None, None, [(0, FPS)], crf=17, threads=2)[0]   # sem o campo: a chave de hoje


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
