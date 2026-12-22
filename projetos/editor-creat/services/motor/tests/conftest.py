import pathlib
import sys

import pytest

AQUI = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
sys.path.insert(0, str(AQUI.parents[2] / "packages" / "schemas" / "py"))

SCRATCH = pathlib.Path("/tmp/claude-0/-home-user/419713a1-4270-5c49-aaae-4d19936ab01f/scratchpad/drako")


VARS_NUVEM = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "R2_BACKUP_BUCKET", "R2_ENTREGAS_BUCKET",
              "R2_ENTREGAS_PUBLICO", "R2_MIDIA_BUCKET", "EDITOR_ESPELHO", "EDITOR_ESPELHO_TETO_GB", "EDITOR_ENTREGAS")


@pytest.fixture(autouse=True)
def _sem_nuvem_real(monkeypatch):
    """Nenhum teste fala com o Cloudflare de verdade: as chaves reais do R2 desta máquina somem do ambiente de todo teste
    (quem precisa liga variáveis falsas no próprio teste e injeta um cliente S3 falso)."""
    for n in VARS_NUVEM:
        monkeypatch.delenv(n, raising=False)
    # o ouvido fino (onda 4) nunca carrega o Whisper grande na suíte: quem testa o passo liga no próprio teste, com filho falso
    monkeypatch.setenv("EDITOR_WHISPER_MODELO_FINO", "0")
    # bloco 3 (03/12): o padrão da visão virou "auto" (Gemini quando há EDITOR_VERTEX_KEY). Uma chave real nesta máquina nunca
    # faz a suíte gastar: todo teste começa na visão local, e quem testa o Gemini liga no próprio teste (com _gerar falso).
    monkeypatch.setenv("EDITOR_VISAO", "local")
    monkeypatch.setenv("EDITOR_ELEMENTOS", "1")                   # 22/12: desligados no servidor até a correção entrar; os testes valem ligados
    monkeypatch.setenv("EDITOR_APOIO_EXTERNO", "1")
    monkeypatch.delenv("EDITOR_GEMINI_PENSAR", raising=False)     # 21/12: o nível de raciocínio do servidor não vaza para o teste
    # 17/12 (frente de tempo): os caches do processo (análises do projeto, busca de b-roll por frase, «existe» do acervo no R2)
    # nunca passam de um teste para o outro (nomes de projeto e de balde se repetem entre testes)
    try:
        from motor import biblioteca
        from motor.etapas import broll_frase, direcao
        monkeypatch.setattr(biblioteca, "_EXISTE", {})
        monkeypatch.setattr(broll_frase, "_MEMO", {})
        monkeypatch.setattr(direcao, "_PREPARO", {})
    except Exception:  # noqa: BLE001
        pass
    # 09/12: o descanso por cota (429) do Gemini vale para o processo todo; um teste não deixa modelo "descansando" para o outro
    try:
        from motor.cerebro import gemini_vertex
        monkeypatch.setattr(gemini_vertex.CerebroGemini, "_descanso", {})
        monkeypatch.setattr(gemini_vertex.CerebroGemini, "_fora_do_ar", {})
        monkeypatch.setattr(gemini_vertex.CerebroGemini, "_sem_pensar", set())
    except Exception:  # noqa: BLE001 - sem o módulo, nada a isolar
        pass
    # 21/12: o «Claude sem crédito» vale para o processo; um teste não deixa o Claude marcado para o outro
    try:
        from motor.cerebro import escolha
        monkeypatch.setattr(escolha, "_claude_sem_credito_em", 0.0)
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture()
def dados(tmp_path, monkeypatch):
    monkeypatch.setenv("EDITOR_DADOS", str(tmp_path / "dados"))
    monkeypatch.setenv("EDITOR_NICE", "0")
    for n in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "R2_BACKUP_BUCKET"):
        monkeypatch.delenv(n, raising=False)                  # chaves reais do R2 na máquina não vazam para o teste
    monkeypatch.setenv("EDITOR_SONDAR_LINK", "0")             # a rota de importar não confere o link na internet (test_sondar usa servidor local)
    monkeypatch.setenv("EDITOR_MODELOS_BAIXAR", "0")         # teste nunca baixa modelo da internet (quem precisa, liga no próprio teste)
    return tmp_path / "dados"


@pytest.fixture()
def material_real():
    # o scratchpad é apagado sem aviso (reinício, limpeza de disco): só roda com o material inteiro
    faltando = [n for n in ("cat.json", "seg/indice.json", "V2/edl.json", "V1/edl.json") if not (SCRATCH / n).exists()]
    if not SCRATCH.exists() or faltando:
        pytest.skip(f"material real do scratchpad incompleto nesta máquina (falta: {', '.join(faltando) or 'tudo'})")
    return SCRATCH
