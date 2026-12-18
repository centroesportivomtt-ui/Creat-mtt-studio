"""18/12: a régua do PORTÃO no fim da resolução (`etapas/regua_portao.py`, `Resolvedor._regua_do_portao`).

Caso real (p_03f1398673, 6 provas): «gestão» em C03 termina em 126,81 s e a fala continua; o portão dizia «a fala continua depois
do corte em 126.81 s, até 127.18 s», o resolvedor não via nada a corrigir e cada direção nova (paga) escolhia o mesmo corte.
Juntar com a vizinha (127,27 s) passava no portão. Aqui o mesmo defeito em material SINTÉTICO (nada de cliente): o corte cai em
fala que continua, há um vale 0,34 s depois e a vizinha da direção começa 0,69 s depois. A régua do resolvedor é posta para "não
ver" a ponta (como na produção) e o laço novo tem de fechá-la antes do portão, sem diretor e sem tentativa."""
from __future__ import annotations

import copy
import json
import pathlib

import numpy as np
import pytest
import soundfile as sf
import validar
from b_sintetico import DIRECAO, TRILHAS, analise

from motor import config
from motor.etapas import audio_vales as AV
from motor.etapas import regua_portao as RP
from motor.etapas import resolvedor
from motor.memoria.loja import Loja
from tests.test_qa_fala import _voz

SR = 48000
CEDO = 0.05
DUR = 40.0
# (texto, início, fim real da voz). Palavras com 0 a 20 ms entre si = fala colada; 0,35 s ou mais = pausa real.
FALAS = [
    # F01.1 gancho, limpo
    [("isso", 2.00, 2.40), ("aqui", 2.55, 3.00), ("é", 3.15, 3.35), ("a", 3.50, 3.65), ("creat", 3.80, 4.40)],
    # F01.2 o caso C03: «a nossa gestão» cortada em 11,40 s; a fala CONTINUA colada («de gente», F01.3), há um vale raso (90 ms,
    # curto para a régua) 0,34 s depois do corte e a vizinha da direção (F01.4) começa 0,69 s depois do corte, colada no «e»
    [("a", 10.00, 10.20), ("nossa", 10.35, 10.80), ("gestão", 10.95, 11.40)],
    [("de", 11.42, 11.58), ("gente", 11.58, 11.74), ("e", 11.83, 12.07)],
    [("a", 12.09, 12.20), ("pessoa", 12.20, 12.70), ("que", 12.72, 13.00), ("está", 13.00, 13.50), ("com", 13.50, 13.80),
     ("você", 13.80, 14.50)],
    # F01.5 o vale de verdade: «tudo é gestão» cortada em 19,40 s, a fala segue colada até 19,74 s («de gente», F01.6) e há PAUSA
    # real de 0,35 s antes da fala seguinte (F01.7, que a direção não usa), em 20,09 s
    [("tudo", 18.00, 18.40), ("é", 18.55, 18.75), ("gestão", 18.95, 19.40)],
    [("de", 19.42, 19.58), ("gente", 19.58, 19.74)],
    [("a", 20.09, 20.20), ("gente", 20.20, 20.70), ("faz", 20.72, 21.50)],
    # F01.8 o recuo: «o lucro | gestão» (0,22 s de pausa antes de «gestão»: a fala não se parte), cortada em 25,45 s, e a fala segue
    # colada por 3 s
    [("o", 24.00, 24.15), ("lucro", 24.20, 24.78), ("gestão", 25.00, 25.45)],
    [("que", 25.47, 25.80), ("a", 25.80, 26.00), ("gente", 26.00, 26.70), ("vende", 26.70, 28.60)],
    # F01.10 fecho, limpo
    [("sigam", 32.00, 32.50), ("a", 32.65, 32.80), ("creat", 32.95, 33.60)],
]
# onde a régua do resolvedor "não vê" (como na produção): o fim cai no corte que o portão reprova
CORTES_CEGOS = ((11.30, 11.95, 11.40), (19.30, 19.95, 19.40), (25.35, 26.10, 25.45))


def _montar(pasta: pathlib.Path) -> tuple[dict, pathlib.Path]:
    rng = np.random.default_rng(11)
    x = (0.0005 * rng.standard_normal(int(DUR * SR))).astype(np.float32)
    for fala in FALAS:
        for _txt, a, b in fala:
            v = _voz(b - a, 210, 0.3, SR)
            i = int(round(a * SR))
            x[i:i + len(v)] += v
    wav = pasta / "c03.wav"
    sf.write(wav, x, SR)
    an = analise(falas=[(f[0][1], " ".join(w[0] for w in f)) for f in FALAS], dur=DUR)
    for seg, fala in zip(an["transcricao"]["segmentos"], FALAS):
        seg["palavras"] = [[w[1], round(w[2] - CEDO, 2), w[0], 0.95] for w in fala]
        seg["s"], seg["e"] = seg["palavras"][0][0], seg["palavras"][-1][1]
    an["arquivo"]["chave"] = str(wav)
    an["derivados"]["audio_wav"] = str(wav)
    (pasta / "analise.json").write_text(json.dumps(an, ensure_ascii=False), encoding="utf-8")
    return an, wav


def _catalogo(an: dict) -> dict:
    from motor.etapas import catalogo as CAT
    cat, _ = CAT.montar([an], {"texto": "reel"}, "p_t")
    c = cat["clipes"][0]
    modelo = c["falas"][0]
    c["falas"] = [dict(modelo, id=f"F01.{k}", t0=s["s"], t1=s["e"], texto=s["texto"])
                  for k, s in enumerate(an["transcricao"]["segmentos"], 1)]
    return cat


def _direcao(falas: list[str]) -> dict:
    """Um bloco por fala: o primeiro é o gancho, o último o convite, os do meio são prova (o roteiro dispensa)."""
    d = copy.deepcopy(DIRECAO)
    d["duracao_alvo"] = 10
    d["gancho"] = {"texto_tela": []}
    base = d["blocos"][0]
    n = len(falas)
    d["blocos"] = [dict(copy.deepcopy(base), id=f"B{i + 1}", chips=[], cobertura=[], texto_tela=[], saida="corte_batida",
                        funcao="gancho" if i == 0 else ("convite" if i == n - 1 else "prova"), intensidade=3,
                        falas=[{"id": f, "de": None, "ate": None, "corrigir": None, "imagem": "falante"}])
                   for i, f in enumerate(falas)]
    d["trilha"]["drop_em"] = None
    return d


@pytest.fixture(scope="module")
def material(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("regua_portao")
    an, wav = _montar(pasta)
    ouvido = AV.ouvido()
    from motor.etapas.resolvedor import palavras_do_arquivo
    return {"an": an, "wav": wav, "cat": _catalogo(an), "ouvido": ouvido, "pasta": pasta,
            "envs": {"C01": ouvido(str(wav))}, "offs": {"C01": 0.0}, "pals": {"C01": palavras_do_arquivo(an)}}


@pytest.fixture()
def cego(monkeypatch):
    """A régua do resolvedor não vê a ponta (como em produção): nesses cortes o `ajustar_fim` devolve "ok" no ponto que o portão
    reprova. O resto do filme é cortado como sempre."""
    real = AV.ajustar_fim

    def falso(env, x, **kw):
        for a, b, s in CORTES_CEGOS:
            if a < x < b:
                return {"s": s, "como": "ok", "nota": ""}
        return real(env, x, **kw)
    monkeypatch.setattr(AV, "ajustar_fim", falso)


def _resolver(m, falas, monkeypatch=None, ligada=True):
    if monkeypatch is not None:
        monkeypatch.setenv("EDITOR_REGUA_PORTAO", "1" if ligada else "0")
    loja = Loja()
    return resolvedor.resolver(_direcao(falas), m["cat"], [m["an"]], loja.modelo("evento-reel"), TRILHAS,
                               vocabulario=loja.vocabulario(), ouvido=m["ouvido"])


def _portao(m, edl, tmp_path):
    """A fala cortada do portão: o EDL depois dos cortes pelo som (a vista que `preparar_edl` monta) e a conferência."""
    from motor.etapas import qa
    from motor.etapas.montagem.comum import Fontes
    e = RP.vista_do_portao(edl, m["envs"], m["offs"], m["pals"])
    rel = qa.conferir(tmp_path / "final.mp4", e, config.carregar(), evidencias=tmp_path / "qa", fontes=Fontes(e), so=["fala_cortada"])
    return rel["checagens"][0]


def _peca(edl, fala):
    return next((v for v in edl["voz"] if v["fala"] == fala), None)


# ---------------------------------------------------------------- o caso C03: a régua do resolvedor não vê, o portão reprova
def test_reproduz_o_defeito_com_o_laco_desligado(material, cego, monkeypatch, tmp_path, dados):
    """Sem o laço (EDITOR_REGUA_PORTAO=0) o defeito de produção aparece igual: o resolvedor não acha nada a corrigir em «gestão»
    (reprovaveis vazio) e o portão reprova «a fala continua depois do corte em 11.40 s, até ...»."""
    edl = _resolver(material, ["F01.1", "F01.2", "F01.4", "F01.10"], monkeypatch, ligada=False)
    assert _peca(edl, "F01.2")["s1"] == pytest.approx(11.40)
    assert not (edl["origem"].get("cortes_vale") or {}).get("reprovaveis")
    assert RP.ORIGEM not in edl["origem"]
    c = _portao(material, edl, tmp_path)
    assert not c["ok"] and "B2.0.0 corta o fim" in c["detalhe"] and "a fala continua depois do corte em 11.4" in c["detalhe"], c["detalhe"]


def test_vizinha_logo_depois_junta_e_o_portao_passa(material, cego, monkeypatch, tmp_path, dados):
    """(a) A vizinha da mesma gravação está logo depois no filme (0,69 s de lacuna na fonte): o laço junta as duas peças, a fala
    corre sem corte («a nossa gestão de gente e a pessoa...») e o portão passa. Registro em origem.regua_portao."""
    edl = _resolver(material, ["F01.1", "F01.2", "F01.4", "F01.10"], monkeypatch)
    rel = edl["origem"][RP.ORIGEM]
    assert [a["degrau"] for a in rel["acoes"]] == ["juntar"] and not rel["restam"], rel
    assert rel["acoes"][0]["ponta"] == "fim" and "continua depois do corte" in rel["acoes"][0]["motivo"]
    v = _peca(edl, "F01.2")
    assert v["s1"] >= 14.4 and "gestão de gente e a pessoa" in v["texto"], v
    assert _peca(edl, "F01.4") is None or _peca(edl, "F01.4")["s0"] >= v["s1"] - 0.03
    assert any("régua do portão" in a for a in edl["origem"]["avisos"])
    assert RP.reprovadas(edl, material["envs"], material["offs"], material["pals"]) == []
    from motor.etapas.montagem import cortes as C
    assert C.ja_ajustado(edl)                          # a marca: a montagem e o portão não refazem os cortes pelo som
    assert validar.erros("edl", edl) == []
    c = _portao(material, edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_sem_vizinha_sem_vale_sem_recuo_a_peca_sai(material, cego, monkeypatch, tmp_path, dados):
    """(d) Sem a vizinha no filme, a fala segue colada até 14,5 s (sem vale que passe a até 1 s do medido) e «a nossa gestão» não
    pode perder palavra («a nossa» ficaria pendurada): a peça sai, o filme emenda e qa.riscos registra. Sem diretor, sem tentativa."""
    edl = _resolver(material, ["F01.1", "F01.2", "F01.10"] + ["F01.5"], monkeypatch)
    rel = edl["origem"][RP.ORIGEM]
    degraus = [a["degrau"] for a in rel["acoes"] if a.get("fala") == "F01.2"]
    assert degraus == ["tirar"], rel
    assert _peca(edl, "F01.2") is None
    assert any("F01.2" in r and "saiu do filme antes de montar" in r for r in edl["qa"]["riscos"])
    voz = sorted(edl["voz"], key=lambda v: v["t0"])
    assert all(b["t0"] >= a["t1"] - 1e-3 for a, b in zip(voz, voz[1:]))
    assert validar.erros("edl", edl) == []
    assert not [p for p in RP.reprovadas(edl, material["envs"], material["offs"], material["pals"])]


def test_vale_real_logo_depois_estende_ate_ele(material, cego, monkeypatch, tmp_path, dados):
    """(b) «tudo é gestão» cortada em 19,40 s com a fala seguindo até 19,74 s e pausa real até 20,09 s. Num EDL que a montagem não
    reajusta (marca origem.cortes_audio, como o que sai do conserto), o laço leva o fim ao primeiro ponto que passa na régua,
    dentro da pausa, sem entrar na fala seguinte; texto e legenda levam «de gente»."""
    edl = _resolver(material, ["F01.1", "F01.5", "F01.10"], monkeypatch, ligada=False)
    RP.marcar(edl)
    rel = RP.fechar(edl, material["envs"], material["offs"], material["pals"])
    assert [a["degrau"] for a in rel["acoes"]] == ["vale"] and not rel["restam"], rel
    v = _peca(edl, "F01.5")
    assert 19.78 <= v["s1"] <= 19.97 and v["texto"].endswith("de gente"), v
    leg = [str(w[2]).lower() for w in edl["legendas"].get("palavras") or []]
    assert "gente" in leg
    c = _portao(material, edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_recuo_ate_o_vale_anterior_sem_frase_pendurada(material, cego, monkeypatch, tmp_path, dados):
    """(c) «o lucro | gestão» cortada em 25,45 s com a fala colada por 3 s (sem vale a até 2 s): a peça termina na pausa depois de
    «lucro» (fecha o sentido), perde «gestão» no texto e na legenda, e o portão passa."""
    edl = _resolver(material, ["F01.1", "F01.8", "F01.10"], monkeypatch)
    rel = edl["origem"][RP.ORIGEM]
    assert [a["degrau"] for a in rel["acoes"]] == ["recuo"] and not rel["restam"], rel
    v = _peca(edl, "F01.8")
    assert 24.78 <= v["s1"] <= 25.02 and v["texto"].endswith("lucro"), v
    assert not any("gest" in str(w[2]).lower() for w in edl["legendas"].get("palavras") or [])
    assert validar.erros("edl", edl) == []
    c = _portao(material, edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_memoria_da_linhagem_nao_impede_o_laco(material, cego, monkeypatch, tmp_path, dados):
    """A memória da linhagem dizendo que TODA saída já foi tentada nesta ponta (e o diretor também) não para o laço: ele é a régua
    do portão aplicada antes da tentativa, determinístico, e não estratégia repetida."""
    from motor.etapas import conserto_local as CL
    edl = _resolver(material, ["F01.1", "F01.5", "F01.10"], monkeypatch, ligada=False)
    RP.marcar(edl)
    v = _peca(edl, "F01.5")
    alvo = CL.alvo_fala({"id": v["id"], "fonte": v["fonte"], "s": v["s1"], "onde": "fim"})
    tudo = list(CL.SAIDAS_LOCAIS) + [CL.SAIDA_DIRETOR, CL.SAIDA_TIRAR]
    edl["origem"][CL.MEMORIA] = {"alvos": [alvo], "tentou": {alvo: tudo}, "repetidos": [alvo], "esgotados": [alvo]}
    rel = RP.fechar(edl, material["envs"], material["offs"], material["pals"])
    assert [a["degrau"] for a in rel["acoes"]] == ["vale"] and not rel["restam"], rel
    assert edl["origem"][CL.MEMORIA]["tentou"][alvo] == tudo          # o laço não lê nem reescreve a memória


def test_ponta_limpa_nao_muda_nada(material, monkeypatch, dados):
    """Filme sem ponta reprovada na vista do portão: o EDL sai do resolvedor exatamente como sairia sem o laço."""
    com = _resolver(material, ["F01.1", "F01.4", "F01.10"], monkeypatch, ligada=True)
    sem = _resolver(material, ["F01.1", "F01.4", "F01.10"], monkeypatch, ligada=False)
    assert RP.ORIGEM not in com["origem"]
    assert com["voz"] == sem["voz"] and com["duracao"] == sem["duracao"]


def test_laco_e_deterministico_e_limitado(material, cego, monkeypatch, dados):
    """Cada degrau no máximo uma vez por ponta: com `passadas=1` só o primeiro (juntar) é tentado; a ponta que sobra fica em
    `restam` e vira `reprovaveis` para o portão anotar. Duas rodadas iguais dão o mesmo EDL."""
    a = _resolver(material, ["F01.1", "F01.2", "F01.10"], monkeypatch, ligada=False)
    b = copy.deepcopy(a)
    r1 = RP.fechar(a, material["envs"], material["offs"], material["pals"], passadas=1)
    r2 = RP.fechar(b, material["envs"], material["offs"], material["pals"], passadas=1)
    assert r1 == r2 and a == b
    assert r1["acoes"] == [] and r1["restam"] and r1["restam"][0]["onde"] == "fim"
    rep = RP.para_reprovaveis(a, r1)
    assert any(r["fonte"] == "C01" and r["ponta"] == "fim" and abs(float(r["s"]) - float(r1["restam"][0]["s"])) <= 0.3 for r in rep), rep


# ---------------------------------------------------------------- diagnóstico com o EDL completo
@pytest.fixture()
def cli(dados, monkeypatch):
    pytest.importorskip("fastapi")
    import io

    from fastapi.testclient import TestClient

    from motor import banco
    from motor.api.app import criar
    from motor.provedores import armazenamento_de
    monkeypatch.delenv("MOTOR_TOKEN", raising=False)
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado) VALUES ('p1','t',?,?)", (t, t))
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v3','p1','tentativa_reprovada',?)", (t,))
    arm = armazenamento_de(cfg)
    edl = {"versao": "1", "projeto": "p1", "duracao": 4.0,
           "fontes": {"C03": {"chave": "originais/p1/c03.mov", "audio": "derivados/p1/c03.wav", "offset": 0.0}},
           "voz": [{"id": "B2.0.0", "fonte": "C03", "s0": 125.0, "s1": 126.81, "t0": 0.0, "t1": 1.81, "vel": 1.0, "texto": "gestão"}],
           "trilha": {"chave": "https://exemplo.invalido/musica.mp3"},
           "origem": {"cortes_vale": {"reprovaveis": []}, "regua_portao": {"passadas": 1, "acoes": [], "restam": []}}}
    qa = {"portao": True, "aprovado": False, "checagens": [{"id": "fala_cortada", "ok": False, "detalhe": "a fala continua", "valor": {}}]}
    arm.gravar("saidas/p1/v3/edl.json", io.BytesIO(json.dumps(edl).encode()))
    arm.gravar("saidas/p1/v3/qa.json", io.BytesIO(json.dumps(qa).encode()))
    return TestClient(criar())


def test_diagnostico_completo_devolve_o_edl_sem_link(cli):
    """?completo=1 devolve também o EDL inteiro (só JSON) para a engenharia reproduzir no portão do servidor
    (POST /projetos/{pid}/prevoo {"edl": ...}); continua sem vídeo, áudio ou link: endereço http(s) sai do EDL."""
    r = cli.get("/v1/projetos/p1/versoes/v3/diagnostico")
    assert r.status_code == 200 and "edl" not in r.json()
    assert r.json()["regua_portao"] == {"passadas": 1, "acoes": [], "restam": []}
    r = cli.get("/v1/projetos/p1/versoes/v3/diagnostico?completo=1")
    assert r.status_code == 200
    edl = r.json()["edl"]
    assert edl["voz"][0]["s1"] == 126.81 and edl["fontes"]["C03"]["offset"] == 0.0
    texto = json.dumps(r.json())
    assert "http://" not in texto and "https://" not in texto
    assert edl["trilha"]["chave"] is None
    assert "final.mp4" not in texto


# ---------------------------------------------------------------- revisão adversarial (18/12)
def test_vale_nao_deixa_frase_pendurada(material):
    """O vale que passa na régua mas cai depois de palavra que pede continuação («gestão de | a ...») não serve: a busca segue
    para depois da palavra seguinte e, sem outro vale no alcance, o degrau não age (o recuo ou o tirar decidem)."""
    env, pal = material["envs"]["C01"], material["pals"]["C01"]
    ok = RP._vale_que_fecha(env, pal, 0.0, 18.0, 19.40, 19.41, 20.40)
    assert ok is not None and 19.74 <= ok < 20.09, ok
    pendente = [list(w) for w in pal]
    for w in pendente:
        if 19.57 <= float(w[0]) <= 19.59:                 # «gente» vira «a»: a peça terminaria em «gestão de a»
            w[2] = "a"
    assert RP._vale_que_fecha(env, pendente, 0.0, 18.0, 19.40, 19.41, 20.40) is None


def test_reprovaveis_do_resolvedor_ficam():
    """`para_reprovaveis` não apaga o que a régua do resolvedor mediu (ela tem a régua 4, esta não): só sai a ponta que o laço
    mexeu (perto do ponto antigo) ou a da peça que saiu."""
    edl = {"voz": [], "origem": {"cortes_vale": {"reprovaveis": [
        {"fala": "F1", "ponta": "fim", "fonte": "C01", "s": 5.0, "motivo": "régua 4"},
        {"fala": "F2", "ponta": "fim", "fonte": "C01", "s": 9.0, "motivo": "mexida"},
        {"fala": "F3", "ponta": "inicio", "fonte": "C01", "s": 12.0, "motivo": "tirada"}]}}}
    rel = {"acoes": [{"id": "B2", "fonte": "C01", "ponta": "fim", "degrau": "vale", "de": 9.05, "para": 9.4},
                     {"id": "B3", "fonte": "C01", "ponta": "fim", "degrau": "tirar", "de": [12.0, 13.0]}],
           "restam": [{"id": "B9", "onde": "fim", "fonte": "C01", "s": 20.0, "motivo": "x"}]}
    rep = RP.para_reprovaveis(edl, rel)
    assert [r["s"] for r in rep] == [5.0, 20.0], rep


def test_degraus_contam_por_peca_nao_por_fala():
    """Duas peças da MESMA fala são pontas diferentes: a segunda não herda os degraus que a primeira gastou."""
    p = {"onde": "fim"}
    assert RP._chave({"id": "B2.0.0", "fala": "F01.2", "fonte": "C01"}, p) != RP._chave({"id": "B2.0.1", "fala": "F01.2", "fonte": "C01"}, p)


def test_juntar_no_dialogo_respeita_a_marca_de_outra_pessoa():
    """No diálogo, a fala colada que o resolvedor MEDIU como de outra pessoa (`cortes_vale.outras`) nunca entra pela régua do
    portão, mesmo que a medida da ponta diga «mesma pessoa»."""
    v = {"id": "B2.0.0", "fala": "F01.2", "fonte": "C01"}
    p = {"onde": "fim", "dialogo": "a mesma pessoa continuando (assinatura 0.80)"}
    edl = {"origem": {}}
    assert RP._mesma_pessoa_ok(edl, v, p, True)
    edl["origem"]["cortes_vale"] = {"outras": [{"fala": "F01.2", "ponta": "fim", "motivo": "outra pessoa (assinatura 0.10)"}]}
    assert not RP._mesma_pessoa_ok(edl, v, p, True)
    assert RP._mesma_pessoa_ok(edl, v, p, False)
    assert not RP._mesma_pessoa_ok({"origem": {}}, v, {"onde": "fim", "dialogo": "corte 150 ms fora do vale"}, True)


def test_aplicar_leva_os_efeitos_junto():
    """`cortes.aplicar` (usado pelo laço e pela montagem) remapeia os efeitos-assinatura como o resto do filme."""
    from motor.etapas.montagem import cortes as C
    edl = {"duracao": 10.0, "planos": [], "voz": [
        {"id": "A", "fonte": "C01", "s0": 0.0, "s1": 2.0, "t0": 0.0, "t1": 2.0, "vel": 1.0},
        {"id": "B", "fonte": "C01", "s0": 5.0, "s1": 7.0, "t0": 3.0, "t1": 5.0, "vel": 1.0}],
        "efeitos": [{"id": "E1", "de": 3.5, "ate": 4.5}]}
    vz = [dict(v, _s0=v["s0"], _s1=v["s1"], _mexeu=set(), _nota=[]) for v in edl["voz"]]
    vz[0]["_s1"], vz[0]["_mexeu"] = 2.5, {"fim"}                       # A ganha 0,5 s: B e o efeito andam 0,5 s
    novo, _rel, _av = C.aplicar(edl, vz)
    b = next(v for v in novo["voz"] if v["id"] == "B")
    assert b["t0"] == pytest.approx(3.5) and novo["efeitos"][0]["de"] == pytest.approx(4.0) and novo["efeitos"][0]["ate"] == pytest.approx(5.0)


def test_aplicar_leva_o_tempo_pedido_do_item_junto():
    """18/12 (prova 8): o efeito andava com o filme e o `quando` do item não; o fecho caía «fora do tempo pedido»."""
    from motor.etapas.montagem import cortes as C
    edl = {"duracao": 10.0, "planos": [], "voz": [
        {"id": "A", "fonte": "C01", "s0": 0.0, "s1": 2.0, "t0": 0.0, "t1": 2.0, "vel": 1.0},
        {"id": "B", "fonte": "C01", "s0": 5.0, "s1": 7.0, "t0": 3.0, "t1": 5.0, "vel": 1.0}],
        "efeitos": [{"id": "E1", "de": 3.5, "ate": 4.5}],
        "origem": {"itens_pedido": [{"id": "fecho", "efeito": "texto_objeto", "ref": "E1", "quando": [3.5, 4.5]},
                                    {"id": "so_quadro", "quando": None}]}}
    vz = [dict(v, _s0=v["s0"], _s1=v["s1"], _mexeu=set(), _nota=[]) for v in edl["voz"]]
    vz[0]["_s1"], vz[0]["_mexeu"] = 2.5, {"fim"}
    novo, _rel, _av = C.aplicar(edl, vz)
    it = novo["origem"]["itens_pedido"][0]
    assert it["quando"] == pytest.approx([novo["efeitos"][0]["de"], novo["efeitos"][0]["ate"]])
    assert novo["origem"]["itens_pedido"][1]["quando"] is None
    assert edl["origem"]["itens_pedido"][0]["quando"] == [3.5, 4.5]          # a entrada não muda
