"""Busca no meio do plano (01/12): o leitor ffmpeg com `-ss` de 4 casas arredondava n/fps para cima (20/30 vira 0,6667 >
0,66667) e, com busca exata, descartava o próprio quadro n: todo trecho que não começa no início de um plano saía UM QUADRO
ADIANTADO. A composição em partes já começava cada parte meio quadro antes; agora a mesma conta vale para o caminho de um
processo só: a janela (prévia de um trecho), a passada prévia do texto de trás (a máscara ficava 1 quadro defasada da imagem)
e os planos sobrepostos (o de cima entra no meio do seu arquivo).

Prova: o trecho composto com `janela` tem de começar no MESMO quadro que o filme inteiro mostra naquele instante (diferença
média de pixel < 1, no padrão de test_comp_partes). O material aqui alterna quadros em negativo (vizinhos diferem em > 100 níveis):
com o degradê lento de test_comp_partes o quadro errado passaria no limite de 1 nível. Não havia teste de md5 "N=1 idêntico ao antigo"; a saída do
N=1 muda de propósito só onde havia busca no meio do plano, e test_comp_partes continua provando partes == inteiro."""
import pathlib
import subprocess

import numpy as np
import pytest

from motor.etapas.montagem import comp as C

W, H, FPS = 180, 320, 30


def _plano(arq, i, dur=1.0):
    """Padrão de teste em preto e branco com um quadro sim, um não, em negativo: vizinhos diferem em > 100 níveis (um quadro
    deslocado nunca passa no limite de 1) e k e k+2 em > 4 (o quadro certo é o único abaixo de 1). Sem cor: a comparação com
    o arquivo do plano não depende da matriz (bt709 no compositor, a do ffmpeg na leitura), e o negativo é feito em RGB, antes
    do yuv de faixa tv (o negativo do Y 16..235 sairia da faixa e o compositor cortaria). Cada plano espelhado de um jeito."""
    espelho = ("" if i % 4 == 0 else ",vflip" if i % 4 == 1 else ",hflip" if i % 4 == 2 else ",vflip,hflip")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r={FPS}:d={dur}",
                    "-vf", "format=rgb24,hue=s=0,negate=enable='mod(n\\,2)'" + espelho, "-pix_fmt", "yuv420p", str(arq)], check=True)
    return str(arq)


def _material(tmp_path, n=3, dur=1.0):
    planos, res = [], {}
    for i in range(n):
        planos.append({"id": f"P{i}", "t0": i * dur, "t1": (i + 1) * dur})
        res[f"P{i}"] = {"arquivo": _plano(tmp_path / f"p{i}.mp4", i, dur)}
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": n * dur, "planos": planos, "fx": []}
    return edl, res


def _cinza(arq):
    """Todos os quadros decodificados, em cinza."""
    b = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(arq), "-vsync", "0", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                       capture_output=True, check=True).stdout
    return np.frombuffer(b, np.uint8).reshape(-1, H, W).astype(np.int16)


def _dif(a, b) -> float:
    return float(np.abs(a - b).mean())


def _vizinhos_distintos(q):
    """O material serve de prova: um quadro deslocado tem de ficar longe do limite de 1 nível."""
    assert min(_dif(q[i], q[i + 1]) for i in range(len(q) - 1)) >= 10


def _filme(tmp_path, nome, planos, res, **kw):
    """Filme de referência pela MESMA cadeia (leitor bt709, grão, x264): a cadeia escurece ~2 níveis em qualquer material, então a
    comparação com o arquivo cru do plano nunca ficaria abaixo de 1; filme contra filme fica (como em test_comp_partes)."""
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": max(p["t1"] for p in planos), "planos": planos, "fx": []}
    C.compor(edl, res, None, None, tmp_path / nome, partes=1, nice=0, crf=10, **kw)
    return _cinza(tmp_path / nome)


# ---------------------------------------------------------------- janela
# 20/30 e 35/30 arredondam para cima na 4ª casa (o caso do bug); 10/30 arredonda para baixo (já saía certo) e 0 é o começo
@pytest.mark.parametrize("q0", [20, 35, 10, 0])
def test_janela_comeca_no_mesmo_quadro_do_filme_inteiro(tmp_path, q0):
    edl, res = _material(tmp_path)
    C.compor(edl, res, None, None, tmp_path / "todo.mp4", partes=1, nice=0, crf=10)
    C.compor(edl, res, None, None, tmp_path / "janela.mp4", partes=1, nice=0, crf=10, janela=(q0 / FPS, edl["duracao"]))
    todo, jan = _cinza(tmp_path / "todo.mp4"), _cinza(tmp_path / "janela.mp4")
    _vizinhos_distintos(todo)
    assert len(todo) == 3 * FPS and len(jan) == len(todo) - q0
    difs = [_dif(todo[i], jan[0]) for i in range(len(todo))]
    assert int(np.argmin(difs)) == q0, f"a janela começou no quadro {int(np.argmin(difs))} do filme, não no {q0}"
    assert difs[q0] < 1.0, difs[q0]
    # e segue igual até o fim (não só o primeiro quadro)
    assert max(_dif(todo[q0 + i], jan[i]) for i in range(0, len(jan), 7)) < 1.0


# ---------------------------------------------------------------- planos sobrepostos
def test_plano_sobreposto_entra_no_quadro_certo_do_seu_arquivo(tmp_path):
    """B começa em 1,0 s mas só aparece quando A acaba (50/30 s): o filme tem de mostrar o quadro 20 do arquivo de B
    (50 - 30), lido com busca no meio do plano."""
    a, b = _plano(tmp_path / "a.mp4", 0, 2.0), _plano(tmp_path / "b.mp4", 1, 2.0)
    edl = {"formato": {"w": W, "h": H, "fps": FPS}, "duracao": 3.0, "fx": [],
           "planos": [{"id": "A", "t0": 0.0, "t1": 50 / FPS}, {"id": "B", "t0": 1.0, "t1": 3.0}]}
    res = {"A": {"arquivo": a}, "B": {"arquivo": b}}
    r = C.compor(edl, res, None, None, tmp_path / "f.mp4", partes=1, nice=0, crf=10)
    assert r["quadros"] == 90 and r["quadros_sem_plano"] == 0
    filme = _cinza(tmp_path / "f.mp4")
    so_a = _filme(tmp_path, "a.ref.mp4", [{"id": "A", "t0": 0.0, "t1": 50 / FPS}], res)      # cada arquivo lido do começo
    so_b = _filme(tmp_path, "b.ref.mp4", [{"id": "B", "t0": 0.0, "t1": 2.0}], res)
    _vizinhos_distintos(so_b)
    assert _dif(filme[49], so_a[49]) < 1.0                              # último quadro de A
    difs = [_dif(so_b[i], filme[50]) for i in range(len(so_b))]
    assert int(np.argmin(difs)) == 20 and difs[20] < 1.0, f"B entrou no seu quadro {int(np.argmin(difs))}, não no 20"
    assert max(_dif(filme[50 + i], so_b[20 + i]) for i in range(0, 40, 7)) < 1.0   # e segue alinhado até o fim


# ---------------------------------------------------------------- texto de trás: a máscara no mesmo quadro da imagem
class RecortadorQueAnota:
    """'Pessoa' = retângulo central (cobre 8% de uma faixa de largura inteira: fica atrás), e anota cada quadro que recebe.
    16/12 (onda 4): era 24%; o título atrás agora exige 90% das letras visíveis em todo quadro, e 24% coberto vai para a frente."""
    disponivel = True

    def __init__(self):
        self.vistos: list = []

    def novo_plano(self):
        pass

    def alfa(self, bgr):
        self.vistos.append(bgr[:, :, 1].astype(np.int16).copy())
        h, w = bgr.shape[:2]
        a = np.zeros((h, w), np.float32)
        a[int(0.25 * h):, int(0.46 * w):int(0.54 * w)] = 1.0
        return a


def _faixa_de_texto(d: pathlib.Path, ks):
    """PNG RGBA do kit (uma faixa opaca de largura inteira em 40..50% da altura) para os quadros `ks`."""
    import cv2
    d.mkdir()
    png = np.zeros((H, W, 4), np.uint8)
    png[int(0.40 * H):int(0.50 * H)] = (255, 255, 255, 255)
    for k in ks:
        cv2.imwrite(str(d / f"quadro_{k:05d}.png"), png)
    return str(d)


def test_mascara_do_texto_de_tras_e_do_mesmo_quadro_que_a_imagem(tmp_path):
    """A janela do texto de trás começa no quadro 20 do plano (busca no meio): a passada prévia e a composição têm de ver
    os MESMOS quadros, na mesma ordem (antes a passada prévia via o quadro k+1 e a máscara saía 1 quadro defasada)."""
    edl, res = _material(tmp_path, n=1)
    ks = list(range(20, 28))
    atras = _faixa_de_texto(tmp_path / "atras", ks)
    rec = RecortadorQueAnota()
    r = C.compor(edl, res, None, None, tmp_path / "f.mp4", partes=1, nice=0, crf=10, dir_overlay_atras=atras, recortador=rec)
    assert r["pessoa"]["atras_quadros"] == len(ks) and r["pessoa"]["quadros_mascara"] == 2 * len(ks)
    assert len(r["pessoa"]["janelas_atras"]) == 1 and r["pessoa"]["janelas_atras"][0]["deslocamento"] == 0.0
    previa, comp = rec.vistos[:len(ks)], rec.vistos[len(ks):]
    assert len(comp) == len(ks)
    _vizinhos_distintos(comp)
    for i in range(len(ks)):
        assert _dif(previa[i], comp[i]) < 1.0, f"quadro {ks[i]}: a passada prévia viu outro quadro (dif {_dif(previa[i], comp[i]):.1f})"
    # o texto está atrás: a 'pessoa' fica igual ao filme sem texto, e a faixa fora dela fica clara (o texto aparece)
    filme, sem = _cinza(tmp_path / "f.mp4"), _filme(tmp_path, "sem.mp4", edl["planos"], res)
    pessoa = (slice(int(0.40 * H), int(0.50 * H)), slice(int(0.46 * W) + 3, int(0.54 * W) - 3))   # 16/12: miolo da pessoa estreita (sem a borda do codec)
    fora = (slice(int(0.40 * H), int(0.50 * H)), slice(0, int(0.30 * W)))
    assert _dif(filme[24][pessoa], sem[24][pessoa]) < 3.0          # 16/12: faixa estreita, o anel do codec pesa mais na média (texto vazado daria > 20)
    assert filme[24][fora].mean() > 200 and _dif(filme[24][fora], sem[24][fora]) > 20
