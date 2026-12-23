"""23/12: o servidor instalou o OpenCV 5 e os testes rodavam com o 4.12. A versão travada e o que o código usa são conferidos."""
import pathlib
import types

from motor import prova_libs as P

DEPLOY = pathlib.Path(__file__).resolve().parents[3] / "deploy"


def test_ambiente_da_bateria_e_o_travado_e_tem_o_que_o_codigo_usa():
    assert P.versoes_diferentes(P.travadas()) == [] and P.faltas(P.usos()) == []


def test_acusa_biblioteca_que_perdeu_uma_funcao_ou_mudou_de_versao():
    usos = P.usos()
    assert "cv2.CascadeClassifier" in usos and "cv2.data.haarcascades" in usos
    sem = types.SimpleNamespace(data=types.SimpleNamespace(haarcascades=""))
    ruins = P.faltas({k: v for k, v in usos.items() if k in ("cv2.CascadeClassifier", "cv2.data.haarcascades")}, importar=lambda m: sem)
    assert len(ruins) == 1 and "cv2.CascadeClassifier" in ruins[0] and "direcao.py" in ruins[0]
    assert P.versoes_diferentes({"numpy": "0.0.1", "nao-instalada": "1"})[0].startswith("numpy: instalado")


def test_a_imagem_instala_as_travadas_e_confere_antes_de_ir_ao_ar():
    for nome in ("Dockerfile.tudo", "Dockerfile.motor"):
        linha = next(x for x in (DEPLOY / nome).read_text(encoding="utf-8").splitlines() if "/opt/venv/bin/pip install" in x)
        assert "-c ./services/motor/versoes.txt" in linha and "-m motor.prova_libs" in linha
