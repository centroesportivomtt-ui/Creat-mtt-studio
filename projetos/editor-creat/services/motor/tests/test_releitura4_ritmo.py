"""Releitura, onda 4, frente de ritmo (16/12): energia por segundo, fecho curto, música entrando no auge e fala a 1,0.

Cada teste falha no código de antes (as funções, os campos do relatório e o padrão novo não existiam; a régua de 1,1x deixava a fala
a 1,1 passar calada) e passa no novo. Sem rede e sem API: EDL, música e filme sintéticos.
"""
import subprocess
import types

import numpy as np
import pytest

SR = 48000


# ------------------------------------------------------------------ apoio
def _edl(**kw):
    e = {"versao": "1", "projeto": "p_teste", "formato": {"w": 108, "h": 192, "fps": 30}, "duracao": 8.0, "vel_fala": 1.0,
         "blocos": [], "fontes": {}, "voz": [], "planos": [], "motion": [], "legendas": {"modelo": "legenda", "palavras": []},
         "fx": [], "trilha": {"chave": None}, "sfx": [], "master": {"lufs": -14, "tp": -1.0}, "origem": {"ritmo_onda4": True}, "qa": {}}
    e.update(kw)
    return e


def _conf(tmp_path, edl, final=None, **kw):
    from motor.etapas import qa
    return qa.Conferencia(final or tmp_path / "nao_existe.mp4", edl, types.SimpleNamespace(dados=str(tmp_path), threads=2),
                          evidencias=tmp_path / "ev", **kw)


def _filme(tmp_path, dur, parado_de, nome="final.mp4"):
    """Vídeo 108x192: imagem que mexe (testsrc2) até `parado_de` e cinza parado depois."""
    out = tmp_path / nome
    partes = ["-f", "lavfi", "-i", f"testsrc2=s=108x192:r=30:d={parado_de}", "-f", "lavfi", "-i", f"color=c=gray:s=108x192:r=30:d={dur - parado_de}"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *partes, "-filter_complex", "[0][1]concat=n=2:v=1:a=0", "-c:v", "libx264",
                    "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def _wav(tmp_path, nome, dur, trechos, db=-14.0):
    import soundfile as sf
    t = np.arange(int(dur * SR)) / SR
    x = np.zeros_like(t)
    for a, b in trechos:
        m = (t >= a) & (t < b)
        x[m] = 10 ** (db / 20) * np.sqrt(2) * np.sin(2 * np.pi * 220 * t[m])
    p = tmp_path / nome
    sf.write(str(p), x.astype(np.float32), SR)
    return p


# ------------------------------------------------------------------ (a) energia por segundo
def test_energia_pura_buraco_de_mais_de_1s_fora_da_pausa():
    from motor.etapas.qa import retencao as R
    n = 32                                                   # 8 s em janelas de 0,25 s
    diffs = np.r_[np.full(8, 0.05), np.full(24, 0.001)]      # mexe até 2 s, parado depois
    fala = np.zeros(n, bool)
    som = np.zeros(n, bool)
    som[16:18] = True                                        # um efeito em 4,0-4,5 s
    e = R.energia_por_janela(n, diffs, fala, som)
    assert e["viva"][:8].all() and not e["viva"][8:16].any()
    b = R.buracos_de_energia(e["viva"])
    assert [(g["t0"], g["t1"]) for g in sorted(b, key=lambda g: g["t0"])] == [(2.0, 4.0), (4.5, 8.0)]
    # exatamente 1 s parado não é buraco (a regra é "mais de 1 s"); pausa declarada e fecho saem da conta
    assert R.buracos_de_energia(np.r_[np.ones(4, bool), np.zeros(4, bool), np.ones(4, bool)]) == []
    assert R.buracos_de_energia(e["viva"], excluir=[(2.0, 4.0), (4.5, 8.0)]) == []
    # sem stem: a fala e os efeitos vêm do EDL
    edl = _edl(voz=[{"id": "v0", "t0": 0.2, "t1": 2.0}], sfx=[{"t": 4.0, "som": "pop"}])
    assert R.fala_do_edl(edl, n)[:8].all() and not R.fala_do_edl(edl, n)[8:].any()
    assert list(np.flatnonzero(R.som_do_edl(edl, n))) == [16, 17]


def test_retencao_acusa_buraco_de_energia_no_filme_montado_sem_segurar(tmp_path, monkeypatch):
    from motor.etapas.qa import _rodar
    from motor.etapas.qa import retencao as R
    edl = _edl(voz=[{"id": "v0", "t0": 0.2, "t1": 2.0}], sfx=[{"t": 4.0, "som": "pop"}],
               blocos=[{"id": "B1", "funcao": "convite", "t0": 0.2, "t1": 8.0, "intensidade": 3}])
    final = _filme(tmp_path, 8.0, 2.0)
    voz = _wav(tmp_path, "voz.wav", 8.0, [(0.2, 2.0)])
    sfx = _wav(tmp_path, "sfx.wav", 8.0, [(4.0, 4.5)])
    item = _rodar("retencao", _conf(tmp_path, edl, final=final, stems={"voz": str(voz), "sfx": str(sfx)}))
    en = item["valor"]["energia"]
    assert en["fala_pelo"] == "stem" and en["som_pelo"] == "stem"
    assert sorted((g["t0"], g["t1"]) for g in en["buracos"]) == [(2.0, 4.0), (4.5, 8.0)]
    assert item["bloqueia"] is False and "reprovação candidata" in item["detalhe"]
    # pausa declarada pelo diretor cobre o silêncio: sem buraco
    pausa = dict(edl, qa={"pausas": [[2.0, 8.0]]})
    item = _rodar("retencao", _conf(tmp_path, pausa, final=final, stems={"voz": str(voz), "sfx": str(sfx)}))
    assert item["valor"]["energia"]["buracos"] == []
    # com a régua ligada (depois do gabarito), o buraco segura
    monkeypatch.setattr(R, "ENERGIA_BLOQUEIO_LIGADO", True)
    item = _rodar("retencao", _conf(tmp_path, edl, final=final, stems={"voz": str(voz), "sfx": str(sfx)}))
    assert item["bloqueia"] is True and "energia: 2 buraco(s)" in item["detalhe"]


def test_retencao_energia_filme_que_mexe_nao_tem_buraco(tmp_path):
    from motor.etapas.qa import _rodar
    edl = _edl(voz=[{"id": "v0", "t0": 0.2, "t1": 2.0}], blocos=[{"id": "B1", "funcao": "convite", "t0": 0.2, "t1": 8.0}])
    item = _rodar("retencao", _conf(tmp_path, edl, final=_filme(tmp_path, 8.0, 7.95, "mexe.mp4")))
    assert item["valor"]["energia"]["buracos"] == [] and item["valor"]["energia"]["fala_pelo"] == "EDL"


# ------------------------------------------------------------------ (b) fecho curto e com movimento
def _fecho(de, ate):
    return {"id": "fecho", "modelo": "fecho", "de": de, "ate": ate, "props": {"cta": ["SIGA"]}}


def test_fecho_de_mais_de_2s_e_parado_avisa():
    from motor.etapas.qa import retencao as R
    longo = _edl(duracao=10.0, motion=[_fecho(6.4, 10.0)])                 # o fecho padrão do ar: 3,6 s
    f = R.medir_fecho(longo, np.full(14, 0.001))
    assert f["dur"] == 3.6 and f["longo"] and f["parado"] and f["parado_s"] == 3.5
    curto = R.medir_fecho(_edl(duracao=10.0, motion=[_fecho(8.0, 10.0)]), np.r_[np.full(4, 0.05), np.full(4, 0.001)])
    assert not curto["longo"] and not curto["parado"]                      # 2 s, mexe e segura 1 s no fim: passa
    assert R.medir_fecho(_edl(), None) is None                             # sem fecho, sem régua


def test_retencao_avisa_fecho_longo_mesmo_sem_o_filme(tmp_path):
    from motor.etapas.qa import _rodar
    edl = _edl(duracao=10.0, voz=[{"id": "v0", "t0": 0.2, "t1": 6.4}], motion=[_fecho(6.4, 10.0)],
               sfx=[{"t": 6.4, "som": "pop"}])
    item = _rodar("retencao", _conf(tmp_path, edl))
    assert "fecho de 3.6 s (máximo 2 s)" in item["detalhe"] and item["bloqueia"] is False
    assert item["valor"]["fecho"]["longo"] is True


def test_retencao_fecho_parado_no_filme(tmp_path):
    from motor.etapas.qa import _rodar
    edl = _edl(duracao=8.0, voz=[{"id": "v0", "t0": 0.2, "t1": 6.0}], motion=[_fecho(6.0, 8.0)])
    item = _rodar("retencao", _conf(tmp_path, edl, final=_filme(tmp_path, 8.0, 6.2, "fecho.mp4")))
    assert item["valor"]["fecho"]["parado"] is True and "fecho parado" in item["detalhe"]


# ------------------------------------------------------------------ (c) música entrando no auge
def test_auge_do_filme_riser_funcao_e_intensidade():
    from motor.etapas.montagem import trilha as T
    blocos = [{"id": "B1", "funcao": "gancho", "intensidade": 3, "t0": 0.0, "t1": 8.0},
              {"id": "B2", "funcao": "prova", "intensidade": 5, "t0": 8.0, "t1": 14.0},
              {"id": "B3", "funcao": "climax", "intensidade": 4, "t0": 14.0, "t1": 20.0}]
    # 16/12 (fechamento): o bloco do drop marcado pelo diretor (efeito impacto de força 1,0 no corte) vem antes de tudo; depois a
    # função clímax; o riser (há um em todo bloco de intensidade 5) só quando não há nenhum dos dois
    ris = [{"t": 9.5, "som": "riser", "transicao": {"tipo": "riser"}}]
    assert T.auge_do_filme(_edl(blocos=blocos, sfx=ris, fx=[{"tipo": "impacto", "t": 14.0, "dur": 0.2, "forca": 1.0}]))["bloco"] == "B3"
    assert T.auge_do_filme(_edl(blocos=blocos, sfx=ris))["bloco"] == "B3"         # função clímax vem antes do riser
    assert T.auge_do_filme(_edl(blocos=blocos))["bloco"] == "B3"                    # função clímax vem antes da intensidade
    sem_funcao = [dict(b, funcao="prova") for b in blocos]
    assert T.auge_do_filme(_edl(blocos=sem_funcao, sfx=ris))["t"] == 9.5
    assert T.auge_do_filme(_edl(blocos=sem_funcao))["bloco"] == "B2"
    plana = [dict(b, funcao="prova", intensidade=3) for b in blocos]
    assert T.auge_do_filme(_edl(blocos=plana)) is None


@pytest.mark.parametrize("dur,td,v,t_auge,bpm", [
    (60, 79, 27.273, 10.0, 88),      # intro mais longa que o antes do auge: pula a intro
    (60, 79, 27.273, 30.0, 88),      # virada antes do auge: entrada atrasada
    (60, 79, 27.273, 40.0, 88),      # atraso grande: a intro repete por compassos
    (90, 79, 27.273, 10.0, 88),      # a música acaba antes do filme a partir do ponto casado (o resolvedor desistia): volta por compasso
    (200, 79, 27.273, 10.0, 88),     # muito mais curta: várias voltas
    (60, 79, 27.273, 10.0, None),    # sem bpm: casa exato, sem grade
])
def test_planejar_auge_poe_a_virada_a_menos_de_meia_batida_e_cobre_o_filme(dur, td, v, t_auge, bpm):
    from motor.etapas.montagem import trilha as T
    em, rel = T.planejar_auge(dur, td, v, t_auge, bpm)
    assert em is not None, rel
    meia = 30.0 / bpm if bpm else 0.05
    assert abs(rel["erro_s"]) <= meia + 1e-6 and abs(T.virada_no_filme(em, v, dur) - t_auge) <= meia + 1e-6
    fim = em[0][0]
    for tf, sa, sb, _ in em:                                 # cada trecho começa onde o anterior acaba e cabe na música
        assert abs(tf - fim) < 0.01 and 0 <= sa < sb <= td + 1e-6
        if bpm:                                              # a grade dos cortes continua: o salto é de batidas inteiras
            k = (sa - tf) / (60.0 / bpm)
            assert abs(k - round(k)) < 0.02
        fim = tf + sb - sa
    assert fim >= dur - 0.01


def _musica(tmp_path, dur=30.0, virada=20.0, bpm=120.0):
    """Música sintética: batida em `bpm`, baixinha até `virada` e 18 dB mais alta depois (uma virada clara)."""
    import soundfile as sf
    t = np.arange(int(dur * SR)) / SR
    b = 60.0 / bpm
    pulso = np.exp(-((t % b) / 0.03)) * np.sin(2 * np.pi * 110 * t)
    x = pulso * np.where(t < virada, 10 ** (-24 / 20), 10 ** (-6 / 20))
    p = tmp_path / "musica.wav"
    sf.write(str(p), np.stack([x, x], 1).astype(np.float32), SR)
    return p


def _rms_db(x, a, b):
    seg = x[int(a * SR):int(b * SR)].mean(1)
    return 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9)


def test_montar_trilha_casa_a_virada_no_auge_quando_o_resolvedor_desistiu(tmp_path):
    from motor.etapas.montagem import trilha as T
    arq = _musica(tmp_path)
    edl = _edl(duracao=20.0, trilha={"chave": "musica.wav", "bpm": 120.0, "fase": 0.0, "emendas": [[0.0, 0.0, 20.0, 0.0]]},
               blocos=[{"id": "B1", "funcao": "gancho", "intensidade": 3, "t0": 0.0, "t1": 8.0},
                       {"id": "B2", "funcao": "prova", "intensidade": 5, "t0": 8.0, "t1": 20.0}])
    out, rel = T.montar_trilha(edl, arq)
    au = rel["auge"]
    assert au["casada"] is True and au["auge"]["t"] == 8.0 and abs(au["virada_musica"] - 20.0) <= 0.25
    assert abs(au["erro_s"]) <= au["meia_batida_s"] and rel["emendas_novas"][0][1] > 0       # pulou a intro
    assert _rms_db(out, 8.3, 12.0) - _rms_db(out, 4.0, 7.7) > 12                            # a música explode no auge
    # já casada pelas emendas do EDL: nada muda
    casado = dict(edl, trilha=dict(edl["trilha"], emendas=[[0.0, 12.0, 30.0, 0.05]]), duracao=18.0)
    _, rel2 = T.montar_trilha(casado, arq)
    assert rel2["auge"]["casada"] and "já põem" in rel2["auge"]["como"] and "emendas_novas" not in rel2


def test_montar_trilha_diz_por_que_nao_casou(tmp_path):
    from motor.etapas.montagem import trilha as T
    arq = _musica(tmp_path)
    plana = _edl(duracao=20.0, trilha={"chave": "musica.wav", "bpm": 120.0, "emendas": [[0.0, 0.0, 20.0, 0.0]]},
                 blocos=[{"id": "B1", "intensidade": 3, "t0": 0.0, "t1": 20.0}])
    _, rel = T.montar_trilha(plana, arq)
    assert rel["auge"]["casada"] is False and "não marca auge" in rel["auge"]["por_que"]
    import soundfile as sf
    sem_virada = tmp_path / "reta.wav"
    t = np.arange(int(30 * SR)) / SR
    x = 0.1 * np.sin(2 * np.pi * 110 * t)
    sf.write(str(sem_virada), np.stack([x, x], 1).astype(np.float32), SR)
    com_auge = dict(plana, blocos=[{"id": "B1", "intensidade": 3, "t0": 0.0, "t1": 8.0}, {"id": "B2", "intensidade": 5, "t0": 8.0, "t1": 20.0}])
    _, rel = T.montar_trilha(com_auge, sem_virada)
    assert rel["auge"]["casada"] is False and "não tem virada clara" in rel["auge"]["por_que"]


def test_automacao_da_trilha_pela_curva_de_intensidade():
    from motor.etapas.montagem import mix as M
    blocos = [{"id": "B1", "intensidade": 3, "t0": 0.0, "t1": 4.0}, {"id": "B2", "intensidade": 5, "t0": 4.0, "t1": 8.0},
              {"id": "B3", "intensidade": 4, "t0": 8.0, "t1": 12.0}]
    g, rel = M.automacao_trilha(_edl(duracao=12.0, blocos=blocos), 12 * SR)
    db = 20 * np.log10(g)
    assert rel["automacao"] == {"B1": -3.0, "B2": 0.0, "B3": -1.5}
    assert abs(db[int(2 * SR)] + 3.0) < 0.01 and abs(db[int(6 * SR)]) < 0.01 and abs(db[int(10 * SR)] + 1.5) < 0.01
    assert abs(db[int(4.1 * SR)]) < 0.01                    # a subida para o pico é seca (o drop cai no corte)
    assert -1.5 < db[int(8.3 * SR)] < 0                     # a descida é lenta (0,6 s)
    assert M.automacao_trilha(_edl(blocos=[dict(b, intensidade=3) for b in blocos]), SR)[0] is None   # curva plana
    assert M.automacao_trilha(_edl(blocos=[{"id": "B1", "t0": 0, "t1": 1}]), SR)[0] is None            # EDL antigo sem intensidade


def test_mixar_aplica_a_automacao_e_o_ducking_continua(tmp_path):
    from motor.etapas.montagem import mix as M
    dur = 12.0
    N = int(dur * SR)
    rng = np.random.default_rng(3)
    trilha = (0.05 * rng.standard_normal((N, 2))).astype(np.float32)
    voz = np.zeros(N, np.float32)
    blocos = [{"id": "B1", "intensidade": 3, "t0": 0.0, "t1": 6.0}, {"id": "B2", "intensidade": 5, "t0": 6.0, "t1": 12.0}]
    edl = _edl(duracao=dur, blocos=blocos, trilha={"chave": "x", "ganho_db": -14, "ducking": {"db": 10, "desce": 0.4, "sobe": 0.55}})
    rel = M.mixar(edl, voz, trilha, np.zeros((N, 2), np.float32), None, tmp_path / "a", codec=lambda a: a)
    import soundfile as sf
    st, _ = sf.read(rel["stems"]["trilha"], dtype="float32", always_2d=True)
    assert rel["automacao"] == {"B1": -3.0, "B2": 0.0}
    assert abs((_rms_db(st, 7.0, 11.0) - _rms_db(st, 1.0, 5.0)) - 3.0) < 0.3


# ------------------------------------------------------------------ (d) fala a 1,0
def test_padrao_de_velocidade_e_1_0_e_o_diretor_decide():
    from motor.etapas import direcao as D
    assert D.com_padrao_de_velocidade({"blocos": []})["vel_fala"] == 1.0
    assert D.com_padrao_de_velocidade({"vel_fala": 1.15})["vel_fala"] == 1.15
    assert D.vel_decidida({"vel_fala": None}) is None and D.vel_decidida({"vel_fala": "x"}) is None


def _resolvedor_falso(chamadas):
    """Imita o resolvedor: fala de 40 s a 1x + 8 s fixos; `vel_fala or 1.1` e acelera até 1,2x quando passa de +10% do alvo."""
    def r(d):
        chamadas.append(dict(d))
        vel = float(d.get("vel_fala") or 1.1)
        alvo = float(d["duracao_alvo"])
        avisos = []
        dur = 8.0 + 40.0 / vel
        if dur > alvo * 1.10 and vel < 1.2:
            vel2 = min(1.2, max(vel, 40.0 / max(1.0, alvo * 1.05 - 8.0)))
            if vel2 > vel + 0.005:
                avisos.append(f"fala acelerada de {vel:.2f}x para {vel2:.2f}x para caber no alvo de {alvo:.0f} s")
                vel = round(vel2, 3)
                dur = 8.0 + 40.0 / vel
        if abs(dur - alvo) > 0.1 * alvo:
            avisos.append(f"duração {dur:.1f} s fora de ±10% do alvo {alvo:.0f} s")
        edl = {"duracao": round(dur, 3), "vel_fala": vel, "voz": [{"id": "v0", "t0": 8.0, "t1": round(dur, 3), "vel": vel}],
               "origem": {"vel_aplicada": vel, "avisos": avisos}, "qa": {"riscos": list(avisos)}}
        return edl, []
    return r


def test_nunca_acelera_para_caber_no_tempo():
    from motor.etapas import direcao as D
    chamadas = []
    edl, prob = D.sem_acelerar_para_caber(D.com_padrao_de_velocidade({"duracao_alvo": 30}), _resolvedor_falso(chamadas))
    assert prob == [] and len(chamadas) == 2 and chamadas[0]["vel_fala"] == 1.0
    assert edl["vel_fala"] == 1.0 and edl["voz"][0]["vel"] == 1.0 and edl["duracao"] == 48.0
    av = edl["origem"]["avisos"]
    assert any("não cabe no alvo de 30 s" in a and "corte fala" in a for a in av), av
    assert not any(D._PARA_CABER.search(a) for a in av) and not any("fora de ±10%" in a for a in av)
    assert any("corte fala" in a for a in edl["qa"]["riscos"]) and edl["origem"]["vel_padrao"] == 1.0
    # cabe sem acelerar: uma passada só
    chamadas.clear()
    edl, _ = D.sem_acelerar_para_caber(D.com_padrao_de_velocidade({"duracao_alvo": 48}), _resolvedor_falso(chamadas))
    assert len(chamadas) == 1 and edl["vel_fala"] == 1.0
    # o diretor decidiu 1,1: vale 1,1, mas também não acelera além disso para caber
    chamadas.clear()
    edl, _ = D.sem_acelerar_para_caber(D.com_padrao_de_velocidade({"duracao_alvo": 30, "vel_fala": 1.1}), _resolvedor_falso(chamadas))
    assert edl["vel_fala"] == 1.1 and any("a fala a 1.10x não cabe" in a for a in edl["origem"]["avisos"])


def test_resolver_uma_manda_1_0_ao_resolvedor_e_marca_a_decisao(monkeypatch):
    from motor.etapas import direcao as D
    chamadas = []
    monkeypatch.setattr(D, "resolver", lambda d, *a, **k: _resolvedor_falso(chamadas)(d)[0])
    loja = types.SimpleNamespace(vocabulario=list, modelo_com_modo=lambda m, modo: {"id": m})
    base = {"modelo": "evento-reel", "duracao_alvo": 48}
    # 16/12 (fechamento): o padrão de 1,0 é da direção NOVA (nova=True); a guardada re-resolve como foi entregue
    edl, _ = D._resolver_uma(base, catalogo={"projeto": "p"}, analises={}, loja=loja, pedido={}, trilhas=[], nova=True)
    assert chamadas[-1]["vel_fala"] == 1.0 and edl["vel_fala"] == 1.0 and "vel_diretor" not in edl["origem"]
    assert edl["origem"]["ritmo_onda4"] is True
    assert "vel_fala" not in base                                           # _resolver_uma não mexe na direção recebida
    edl, _ = D._resolver_uma(dict(base, vel_fala=1.15), catalogo={"projeto": "p"}, analises={}, loja=loja, pedido={}, trilhas=[], nova=True)
    assert edl["origem"]["vel_diretor"] == 1.15


def test_direcao_guardada_de_antes_re_resolve_como_foi_entregue(monkeypatch):
    """Ajuste direto, troca de música e conserto re-resolvem a direção guardada. Sem `vel_fala` (antes de 16/12), ela foi entregue
    pelo padrão de então: a fala não passa a 1,0 e o filme não muda inteiro num pedido pontual; nem a montagem rearranja a
    música (sem `ritmo_onda4`)."""
    from motor.etapas import direcao as D
    chamadas = []
    monkeypatch.setattr(D, "resolver", lambda d, *a, **k: _resolvedor_falso(chamadas)(d)[0])
    loja = types.SimpleNamespace(vocabulario=list, modelo_com_modo=lambda m, modo: {"id": m})
    edl, _ = D._resolver_uma({"modelo": "evento-reel", "duracao_alvo": 48}, catalogo={"projeto": "p"}, analises={}, loja=loja,
                             pedido={}, trilhas=[])
    assert "vel_fala" not in chamadas[-1] and "ritmo_onda4" not in edl["origem"]
    # guardada já no contrato de 16/12 (o caminho da direção nova grava vel_fala 1,0 nela): mesma conta da entrega
    edl, _ = D._resolver_uma({"modelo": "evento-reel", "duracao_alvo": 48, "vel_fala": 1.0}, catalogo={"projeto": "p"}, analises={},
                             loja=loja, pedido={}, trilhas=[])
    assert chamadas[-1]["vel_fala"] == 1.0 and edl["origem"]["ritmo_onda4"] is True
    # guardada nova em que o diretor decidiu acelerar (1,15): a âncora na palavra diz que é do contrato de 16/12
    anc = {"modelo": "evento-reel", "duracao_alvo": 48, "vel_fala": 1.15,
           "blocos": [{"id": "B1", "texto_tela": [{"texto": "X", "na_palavra": "x"}]}]}
    edl, _ = D._resolver_uma(anc, catalogo={"projeto": "p"}, analises={}, loja=loja, pedido={}, trilhas=[])
    assert edl["origem"]["ritmo_onda4"] is True


def test_ajuste_direto_le_a_velocidade_gravada_na_direcao_nova():
    """«Fala mais devagar» numa versão nova: a direção guardada tem vel_fala 1,0 (gravada pelo caminho da direção nova), então o
    ajuste parte de 1,0, não do 1,1 de reserva do ajuste direto (que deixaria a fala MAIS rápida)."""
    from motor.etapas import ajuste_direto as AD
    from motor.etapas import direcao as D
    d = {"modelo": "evento-reel", "duracao_alvo": 30}
    if D.vel_decidida(d) is None:                       # o que dirigir_e_resolver.tentar faz na direção recém-escrita
        d["vel_fala"] = D.PADRAO_VEL_FALA
    assert float(d.get("vel_fala") or AD.VEL_PADRAO) == 1.0


def test_taxa_fala_regua_em_1_0_e_acelerar_para_caber_avisa_sempre():
    from motor.etapas.qa import taxa_fala as T
    voz = [{"id": f"v{k}", "bloco": "B1", "t0": k * 2.0, "t1": k * 2.0 + 1.8, "vel": 1.1} for k in range(3)]
    r = T.conferir_edl(_edl(voz=voz, vel_fala=1.1))
    assert r["ok"] is False and "acima de 1.0x" in r["detalhe"]                     # o 1,1 padrão de antes passava calado
    assert T.conferir_edl(_edl(voz=voz, vel_fala=1.1, origem={"vel_diretor": 1.1}))["ok"]
    voz1 = [dict(v, vel=1.0) for v in voz]
    assert T.conferir_edl(_edl(voz=voz1))["ok"]
    caber = {"vel_diretor": 1.2, "avisos": ["fala acelerada de 1.10x para 1.20x para caber no alvo de 30 s"]}
    r = T.conferir_edl(_edl(voz=[dict(v, vel=1.2) for v in voz], origem=caber))
    assert r["ok"] is False and "corte fala" in r["detalhe"]                       # nem com decisão: caber não é motivo


# ------------------------------------------------------------------ fechamento da onda 4 (achados do revisor, 16/12)
def test_planejar_auge_intro_repetida_nao_perde_a_virada_no_arredondamento():
    from motor.etapas.montagem import trilha as T
    em, rel = T.planejar_auge(75.94, 74.77, 45.882592, 59.376, 120, 0.5, 0.0)
    assert em is not None and abs(rel["erro_s"]) <= 0.25 + 1e-6, rel
    rng = np.random.default_rng(7)
    ruins = 0
    for _ in range(400):                                     # sorteio: atraso maior que 6 s (o ramo da intro repetida)
        v = float(rng.uniform(20, 50))
        t_auge = v + float(rng.uniform(6.5, 20))
        em, rel = T.planejar_auge(t_auge + 15, 90.0, v, t_auge, 120, float(rng.uniform(0, 0.5)), 0.0)
        if em is not None and abs(rel["erro_s"]) > 0.25 + 1e-6:
            ruins += 1
    assert ruins == 0


def test_planejar_auge_colado_no_zero_nao_comeca_depois_da_virada():
    from motor.etapas.montagem import trilha as T
    em, rel = T.planejar_auge(21.98, 70.09, 34.234, 0.19, 120, 0.1, 3.78)
    assert em is not None and rel["virada_no_filme"] is not None, rel
    assert em[0][1] <= 34.234 and abs(rel["erro_s"]) <= 0.5


def test_bpm_de_reserva_nao_vira_grade_na_montagem(tmp_path):
    from motor.etapas.montagem import trilha as T
    arq = _musica(tmp_path)
    edl = _edl(duracao=20.0, trilha={"chave": "musica.wav", "bpm": 120.0, "bpm_medido": False, "fase": 0.0,
                                     "emendas": [[0.0, 0.0, 20.0, 0.0]]},
               blocos=[{"id": "B1", "intensidade": 3, "t0": 0.0, "t1": 8.0}, {"id": "B2", "intensidade": 5, "t0": 8.0, "t1": 20.0}])
    _, rel = T.montar_trilha(edl, arq)
    assert rel["auge"]["meia_batida_s"] == 0.05                  # sem grade: a tolerância de 50 ms, não a meia batida de 120


def test_edl_antigo_nao_rearranja_a_musica_nem_a_mixagem(tmp_path):
    from motor.etapas.montagem import mix as M
    from motor.etapas.montagem import trilha as T
    arq = _musica(tmp_path)
    blocos = [{"id": "B1", "funcao": "gancho", "intensidade": 3, "t0": 0.0, "t1": 8.0},
              {"id": "B2", "funcao": "prova", "intensidade": 5, "t0": 8.0, "t1": 20.0}]
    tr = {"chave": "musica.wav", "bpm": 120.0, "fase": 0.0, "emendas": [[0.0, 0.0, 20.0, 0.0]]}
    velho = _edl(duracao=20.0, trilha=dict(tr), blocos=blocos, origem={})
    _, rel = T.montar_trilha(velho, arq)
    assert "emendas_novas" not in rel and velho["trilha"]["emendas"] == [[0.0, 0.0, 20.0, 0.0]]
    novo = _edl(duracao=20.0, trilha=dict(tr), blocos=blocos)
    _, rel = T.montar_trilha(novo, arq)
    assert rel["emendas_novas"] and novo["trilha"]["emendas"] == rel["emendas_novas"]       # as emendas voltam ao EDL
    N = int(12 * SR)
    trilha = (0.05 * np.random.default_rng(3).standard_normal((N, 2))).astype(np.float32)
    b12 = [{"id": "B1", "intensidade": 3, "t0": 0.0, "t1": 6.0}, {"id": "B2", "intensidade": 5, "t0": 6.0, "t1": 12.0}]
    e = _edl(duracao=12.0, blocos=b12, trilha={"chave": "x", "ganho_db": -14}, origem={})
    assert M.mixar(e, np.zeros(N, np.float32), trilha, np.zeros((N, 2), np.float32), None, tmp_path / "v", codec=lambda a: a)["automacao"] is None


def test_automacao_so_desce_o_pico_fica_no_nivel_da_cama(tmp_path):
    """A automação entra depois do LUFS: o bloco de pico fica no nível da cama de antes (não sobe sob a voz)."""
    import soundfile as sf

    from motor.etapas.montagem import mix as M
    N = int(12 * SR)
    trilha = (0.05 * np.random.default_rng(3).standard_normal((N, 2))).astype(np.float32)
    b12 = [{"id": "B1", "intensidade": 1, "t0": 0.0, "t1": 6.0}, {"id": "B2", "intensidade": 5, "t0": 6.0, "t1": 12.0}]
    tr = {"chave": "x", "ganho_db": -14}
    sem = M.mixar(_edl(duracao=12.0, blocos=b12, trilha=tr, origem={}), np.zeros(N, np.float32), trilha,
                  np.zeros((N, 2), np.float32), None, tmp_path / "s", codec=lambda a: a)
    com = M.mixar(_edl(duracao=12.0, blocos=b12, trilha=tr), np.zeros(N, np.float32), trilha,
                  np.zeros((N, 2), np.float32), None, tmp_path / "c", codec=lambda a: a)
    a, _ = sf.read(sem["stems"]["trilha"], dtype="float32", always_2d=True)
    b, _ = sf.read(com["stems"]["trilha"], dtype="float32", always_2d=True)
    # o master (LUFS do filme) muda o ganho total; tirado ele, o pico fica no nível da cama de antes e o resto desce
    pa, pb = _rms_db(a, 7.0, 11.0) - sem["ganho_total_db"], _rms_db(b, 7.0, 11.0) - com["ganho_total_db"]
    assert abs(pb - pa) < 0.3
    assert (_rms_db(b, 1.0, 5.0) - com["ganho_total_db"]) < (_rms_db(a, 1.0, 5.0) - sem["ganho_total_db"]) - 5.5


def test_automacao_bloco_sem_id_nao_derruba():
    from motor.etapas.montagem import mix as M
    g, rel = M.automacao_trilha({"blocos": [{"t0": 0, "t1": 5, "intensidade": 2}, {"t0": 5, "t1": 9, "intensidade": 5}]}, SR * 9)
    assert g is not None and len(rel["automacao"]) == 2


def test_riser_de_ancora_fim_enche_a_janela_antes_do_corte():
    from motor.etapas.qa import retencao as R
    v = R.som_do_edl({"sfx": [{"t": 4.0, "som": "riser", "ancora": "fim"}]}, 32)
    assert v[int(3.75 / 0.25)] and not v[int(4.25 / 0.25)]
