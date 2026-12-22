"""MASTER 4K vertical (09/12): depois que o dono aprova uma versão, a MESMA EDL é remontada a partir das gravações originais em
2160x3840 e gravada em `saidas/<p>/<v>/master_4k.mp4`, ao lado do filme 1080 que foi aprovado (que não muda).

Como sai (o mesmo motor do filme, sem atalho):
- planos: o mesmo render (cor, estabilização, enquadre, reframe, limpeza no escuro) no formato 2160x3840, com intermediário sem
  perda (UT Video). Fonte menor que a janela de saída sobe na DECODIFICAÇÃO pelo lanczos do ffmpeg (`formato.subir`), e cada
  plano que subiu fica registrado (`subidas`: fator e resolução da fonte);
- overlay (legendas e motion): a cena do kit continua no formato do EDL (1080x1920, a régua dos modelos) e o Chromium desenha
  com deviceScaleFactor 2 (`--escala 2`, overlay.renderizar): texto e vetores nativos em 4K, nunca um PNG ampliado;
- composição: UMA codificação com perda do vídeo, H.264 High 8 bits, CRF 14, preset medium, GOP de 2 s, bt709. Por que H.264
  e não HEVC: o master vai para o Instagram/TikTok, para o Premiere do estúdio e para a pré-visualização no navegador, e o
  H.264 High em 4K (nível 5.1) decodifica em hardware em todos; o HEVC economizaria ~40% de arquivo, mas o libx265 gasta de 4 a
  8x mais CPU na mesma qualidade, e o master não pode prender a fila no contêiner de 4 vCPU. A cadeia inteira (intermediário,
  overlay) é de 8 bits: o HEVC 10 bits não teria o que preservar. CRF 14 em 4K: cada artefato tem 1/4 da área do mesmo artefato
  no 1080 (que sai em CRF 17); EDITOR_MASTER_CRF e EDITOR_MASTER_PRESET trocam;
- áudio: o fluxo AAC do filme aprovado é COPIADO (-c:a copy): o som do master é bit a bit o que o dono aprovou.

Disco: antes de qualquer render a conta do que o master ocupa (intermediário sem perda em 4K, buffer do maior plano, PNG do
overlay, filme) é conferida contra o espaço livre de cada disco, mais a reserva da montagem; faltando, o job é recusado com a
frase do que falta (nada começa e o volume nunca enche no meio). As pastas de trabalho e o cache de planos 4K são apagados no
fim, com sucesso ou não.

Fila: prioridade 9 (a última: montagem, conferência e entregas passam na frente), nice mais alto que o da montagem e metade dos
processos de plano; um master por vez (o segundo volta para a fila).
"""
from __future__ import annotations

import copy
import json
import os
import pathlib
import shutil
import subprocess
import time

from motor.etapas import _REGISTRO, ErroDefinitivo
from motor.etapas.montagem import comp as COMP
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import planos as PL
from motor.etapas.montagem.comum import Fontes, gravar_json, hash_obj, meta, nucleos, quadro

VERSAO = "mk1"
FATOR = 2
CRF_PADRAO = 14
PRESET_PADRAO = "medium"
PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower")
NOME = "master_4k.mp4"
PRIORIDADE = 9
# estimativas de disco (altas de propósito: recusar cedo é melhor que encher o volume no meio)
MB_POR_S_FINAL_4K = 15.0            # H.264 CRF 14 em 2160x3840 com o grão da composição: ~120 Mb/s no pior caso
MB_POR_QUADRO_OVERLAY_4K = 1.5      # PNG RGBA 2160x3840 de legenda: 0,17 MB medidos (09/12); cartão de tela cheia pesa mais
FOLGA_REGIAO = 1.6                  # região de trabalho do plano ~ (1 + 2 x 0,12)^2 da janela de saída
ESTADOS = ("na_fila", "renderizando", "pronto", "recusado", "erro")


class SemEspaco(ErroDefinitivo):
    """Disco sem lugar para o master: recusado antes de começar (não adianta tentar de novo sem liberar espaço)."""


def crf() -> int:
    try:
        return min(23, max(8, int(os.environ.get("EDITOR_MASTER_CRF") or CRF_PADRAO)))
    except ValueError:
        return CRF_PADRAO


def preset() -> str:
    p = (os.environ.get("EDITOR_MASTER_PRESET") or PRESET_PADRAO).strip().lower()
    return p if p in PRESETS else PRESET_PADRAO


def formato_master(fmt: dict, fator: int = FATOR) -> dict:
    return {"w": int(fmt.get("w", 1080)) * fator, "h": int(fmt.get("h", 1920)) * fator, "fps": float(fmt.get("fps", 30))}


def _planos_e_fundos(edl: dict) -> list[dict]:
    out = []
    for p in edl.get("planos") or []:
        out.append(p)
        f = PL.plano_de_fundo(p)
        if f is not None:
            out.append(f)
    return out


def estimar_disco(edl: dict, fator: int = FATOR, workers: int = 1) -> dict:
    """MB que o master ocupa, por item (o intermediário usa o mesmo fator do planos.escolher_intermediario)."""
    f4 = formato_master(edl.get("formato") or {}, fator)
    W, H, fps = f4["w"], f4["h"], f4["fps"]
    qs = [max(0, quadro(p["t1"], fps) - quadro(p["t0"], fps)) for p in _planos_e_fundos(edl)]
    q_filme = quadro(float(edl["duracao"]), fps)
    esc = (fator / 2.0) ** 2
    planos = sum(qs) * W * H * 3 * PL.FATOR_SEM_PERDA / 1e6
    maiores = sorted(qs, reverse=True)[:max(1, int(workers))]
    buffer = sum(q * W * H * 3 * FOLGA_REGIAO * 2 for q in maiores) / 1e6   # 2x: o vidstab grava um buffer novo lendo o antigo
    overlay = q_filme * MB_POR_QUADRO_OVERLAY_4K * esc * (2 if any(m.get("atras") for m in edl.get("motion") or []) else 1)
    final = float(edl["duracao"]) * MB_POR_S_FINAL_4K * esc * 2                 # vídeo da composição + o master com o áudio
    return {"planos_mb": round(planos), "buffer_mb": round(buffer), "overlay_mb": round(overlay), "final_mb": round(final),
            "w": W, "h": H}


def _disco_de(pasta) -> tuple[int | None, pathlib.Path]:
    p = pathlib.Path(pasta)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return os.stat(p).st_dev, p
    except OSError:
        return None, p


def conferir_disco(edl: dict, pastas: dict, fator: int = FATOR, workers: int = 1) -> dict:
    """`pastas` = {"planos", "buffer", "trabalho"}. Soma o que cai em cada disco e confere contra o livre menos a reserva da
    montagem. Faltando, SemEspaco com a frase do dono (quanto precisa, quanto há e onde)."""
    est = estimar_disco(edl, fator, workers)
    por_disco: dict = {}
    for item, pasta in (("planos_mb", pastas["planos"]), ("buffer_mb", pastas["buffer"]), ("overlay_mb", pastas["trabalho"]),
                        ("final_mb", pastas["trabalho"])):
        dev, raiz = _disco_de(pasta)
        d = por_disco.setdefault(dev if dev is not None else str(raiz), {"raiz": str(raiz), "precisa_mb": 0.0, "itens": []})
        d["precisa_mb"] += est[item]
        d["itens"].append(item[:-3])
    reserva = PL.reserva_disco_mb()
    discos = []
    for d in por_disco.values():
        livre = PL.livre_mb(d["raiz"])
        d.update(precisa_mb=round(d["precisa_mb"] + reserva), livre_mb=None if livre is None else round(livre))
        discos.append(d)
        if livre is not None and livre < d["precisa_mb"]:
            raise SemEspaco(
                f"Master 4K recusado: falta espaço no disco do editor. Precisa de {d['precisa_mb'] / 1000:.1f} GB livres "
                f"({', '.join(d['itens'])} em 4K + reserva de {reserva / 1000:.1f} GB) e há {livre / 1000:.1f} GB. "
                "Libere espaço e aprove a versão de novo para tentar.")
    return {"estimativa": est, "discos": discos, "reserva_mb": round(reserva)}


def _sonda(arq) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name,profile,width,height,pix_fmt,level,bit_rate,color_space:format=duration,size",
                          "-of", "json", str(arq)], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(f"ffprobe falhou no master: {out.stderr[-300:]}")
    j = json.loads(out.stdout or "{}")
    v = next((s for s in j.get("streams") or [] if s.get("codec_type") == "video"), {})
    a = next((s for s in j.get("streams") or [] if s.get("codec_type") == "audio"), None)
    return {"w": v.get("width"), "h": v.get("height"), "codec": v.get("codec_name"), "perfil": v.get("profile"),
            "pix_fmt": v.get("pix_fmt"), "nivel": v.get("level"), "audio": (a or {}).get("codec_name"),
            "duracao": round(float((j.get("format") or {}).get("duration") or 0), 3),
            "tamanho_mb": round(int((j.get("format") or {}).get("size") or 0) / 1e6, 1)}


def _tem_audio(arq) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0",
                        str(arq)], capture_output=True, text=True, timeout=60)
    return r.returncode == 0 and bool(r.stdout.strip())


def _juntar_audio(video: pathlib.Path, final_entregue, saida: pathlib.Path, nice: int) -> str:
    """Vídeo do master + o AAC do filme aprovado, só copiando os fluxos (nenhuma recodificação). Devolve a origem do som."""
    tmp = saida.with_name(saida.stem + ".tmp.mp4")
    pre = ["nice", "-n", str(nice)] if nice else []
    if final_entregue and pathlib.Path(final_entregue).exists() and _tem_audio(final_entregue):
        cmd = pre + ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video), "-i", str(final_entregue), "-map", "0:v:0",
                     "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", str(tmp)]
        origem = "copiado do filme aprovado"
    else:
        cmd = pre + ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video), "-map", "0:v:0", "-c", "copy",
                     "-movflags", "+faststart", str(tmp)]
        origem = "sem áudio (o filme aprovado não tem)"
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"juntar o áudio ao master falhou: {r.stderr[-500:]}")
    os.replace(tmp, saida)
    return origem


def fontes_abaixo(edl: dict, fontes: Fontes, fator: int = FATOR) -> list[dict]:
    """Fontes usadas cuja resolução é menor que a do master (lado curto < largura 4K): vão subir em lanczos."""
    f4 = formato_master(edl.get("formato") or {}, fator)
    out, vistas = [], set()
    for p in _planos_e_fundos(edl):
        fid = p["fonte"]
        if fid in vistas:
            continue
        vistas.add(fid)
        try:
            m = meta(fontes.video(fid))
        except Exception:  # noqa: BLE001 - fonte ilegível aparece no erro do plano, não aqui
            continue
        if min(m.w, m.h) < min(f4["w"], f4["h"]):
            out.append({"fonte": fid, "w": int(m.w), "h": int(m.h)})
    return out


def montar_master(edl: dict, trabalho: pathlib.Path, fontes: Fontes, cfg, *, final_entregue=None, fator: int = FATOR,
                  progresso=None, cache_planos: pathlib.Path | None = None, workers_pl: int | None = None,
                  workers_ov: int | None = None, conferir: bool = True, regioes: list | None = None) -> dict:
    """EDL aprovado -> `trabalho/master_4k.mp4` + relatório. Não grava no armazenamento (quem chama grava)."""
    from motor.etapas import montagem as M
    from motor.etapas import pessoa as PESSOA
    from motor.etapas.montagem import reframe as RF
    M.validar_edl(edl)
    edl = copy.deepcopy(edl)
    trabalho = pathlib.Path(trabalho)
    trabalho.mkdir(parents=True, exist_ok=True)
    cache_planos = pathlib.Path(cache_planos) if cache_planos else trabalho / "planos"
    prog = progresso or (lambda p, m=None: None)
    f4 = formato_master(edl["formato"], fator)
    edl4 = copy.deepcopy(edl)
    edl4["formato"] = {**f4, "subir": "lanczos"}         # fora do schema de propósito: só o render dos planos lê
    nice = min(19, int(getattr(cfg, "nice", 5) or 0) + 5)
    pl = workers_pl or max(1, M.paralelismo(cfg)[0] // 2)
    ov = workers_ov or max(1, min(3, nucleos() // 2))
    disco = conferir_disco(edl, {"planos": cache_planos, "buffer": PL.pasta_buffer(), "trabalho": trabalho}, fator, pl) \
        if conferir else None
    tempos: dict = {}
    t_ini = time.time()
    abaixo = fontes_abaixo(edl, fontes, fator)
    prog(0.02, f"Master 4K: planos em {f4['w']}x{f4['h']}" + (f" ({len(abaixo)} fonte(s) abaixo de 4K sobem em lanczos)" if abaixo else ""))
    t = time.time()
    est_pl: dict = {}
    res_pl = PL.renderizar(edl4, fontes, cache_planos, workers=pl, nice=nice, estatisticas=est_pl, rostos=RF.modelo_rostos(cfg),
                           progresso=lambda p, m=None: prog(0.05 + 0.45 * p, m and f"Master 4K: {m}"))
    tempos["planos"] = round(time.time() - t, 2)
    inter = M.intermediario_planos(est_pl, res_pl)
    prog(0.5, "Master 4K: legendas e motion em escala 2")
    t = time.time()
    tem_atras = any(m.get("atras") for m in edl.get("motion") or [])
    res_ov = OV.renderizar(edl, fontes, trabalho / "overlay", workers=ov, nice=nice, atras=False if tem_atras else None, escala=fator)
    res_at = OV.renderizar(edl, fontes, trabalho / "overlay", workers=max(1, ov // 2), nice=nice, atras=True, escala=fator) \
        if tem_atras else {}
    tempos["overlay"] = round(time.time() - t, 2)
    prog(0.6, f"Master 4K: composição e a única codificação (H.264 High, CRF {crf()}, {preset()})")
    t = time.time()
    video = trabalho / "video_4k.mp4"
    if any(e.get("tipo") == "janela_tela" and not e.get("quad") for e in edl4.get("efeitos") or []):
        try:                                                 # 18/12: a mesma região do filme (a visão já está no cache)
            from motor.etapas.montagem import janela_visao as JV
            JV.completar_regioes(edl4, res_pl, cfg, camadas={"dir": res_ov.get("dir")}, prontas=regioes or [])
        except Exception:  # noqa: BLE001, S110 - sem região, o trecho sai como gravado (como no filme)
            pass
    res_comp = COMP.compor(edl4, res_pl, res_ov.get("dir"), None, video, partes=1, crf=crf(), preset=preset(),
                           threads=max(2, nucleos() // 2), nice=nice, so_video=True, dir_overlay_atras=res_at.get("dir"),
                           recortador=PESSOA.recortador_para(edl4, cfg),
                           progresso=lambda p, m=None: prog(0.6 + 0.37 * p, m and f"Master 4K: {m}"))
    tempos["composicao"] = round(time.time() - t, 2)
    saida = trabalho / NOME
    origem_audio = _juntar_audio(video, final_entregue, saida, nice)
    video.unlink(missing_ok=True)
    sonda = _sonda(saida)
    if (sonda["w"], sonda["h"]) != (f4["w"], f4["h"]):
        raise RuntimeError(f"master saiu {sonda['w']}x{sonda['h']}, esperado {f4['w']}x{f4['h']}")
    tempos["total"] = round(time.time() - t_ini, 2)
    subidas = {k: v["info"]["subida"] for k, v in res_pl.items() if (v.get("info") or {}).get("subida")}
    rel = {
        "versao": VERSAO, "edl_hash": hash_obj(edl), "kit": OV._versao_kit(), "fator": fator, "formato": f4,
        "codificacao": {"video": "libx264", "perfil": "high", "crf": crf(), "preset": preset(), "pix_fmt": "yuv420p",
                        "cor": "bt709 tv", "gop_s": 2, "codificacoes_com_perda": inter["codificacoes_com_perda"],
                        "intermediario": inter["codec"], "audio": origem_audio},
        "saida": sonda, "final": str(saida),
        "subidas": subidas, "fontes_abaixo_4k": abaixo,
        "avisos": ([f"{len(subidas)} plano(s) com fonte abaixo de 4K: subiram em lanczos (" +
                    ", ".join(f"{k} x{v['fator']}" for k, v in list(subidas.items())[:6]) + ")"] if subidas else [])
                  + ([inter["aviso"]] if inter.get("aviso") else []),
        "limpeza_imagem": sorted(k for k, v in res_pl.items() if v.get("limpeza")),
        "overlay": {"quadros": (res_ov.get("stats") or {}).get("quadros"), "escala": fator,
                    "captura": (res_ov.get("stats") or {}).get("captura")},
        "composicao": {k: res_comp.get(k) for k in ("quadros", "quadros_sem_plano", "s", "ms_quadro")},
        "disco": disco, "tempos": tempos,
        "paralelismo": {"planos": pl, "overlay": ov, "nice": nice},
    }
    gravar_json(trabalho / "master.json", rel)
    prog(1.0, "Master 4K pronto")
    return rel


# ---------------------------------------------------------------- etapa (fila)
def marcar(con, projeto: str, versao: str, estado: str, **extra) -> None:
    """projetos.dados.master_4k[versao]: o que a API das versões mostra (com o estado do job por cima)."""
    from motor import banco

    def mexer(d):
        m = d.setdefault("master_4k", {}).setdefault(versao, {})
        if estado in ("na_fila", "renderizando", "pronto") and "motivo" not in extra:
            m.pop("motivo", None)
        m.update(estado=estado, em=banco.agora_iso(), **extra)
    banco.atualizar_dados(con, projeto, mexer)


def _frase(e: BaseException) -> str:
    from motor.etapas import passos
    c = passos.causa(e)
    return c or f"{type(e).__name__}: {str(e)[:200]}"


PISO_UPSCALE = 5.0           # 16/12 (onda 8): o lanczos (6,0 sem medição = 5,0 na escolha) é o piso; melhor só entra se rodar AGORA no servidor


def ferramenta_do_upscale(cfg, projeto: str | None = None, versao: str | None = None) -> dict:
    """16/12 (onda 8): o upscale do master pergunta ao roteador (motor/ferramentas_registro.no_fluxo). O render dos planos
    só sabe ampliar em lanczos: qualquer outra resposta (API paga com saldo e teto, por exemplo) ainda não tem quem a rode
    aqui, então o master segue em lanczos e a escolha fica no relatório. Conector do dono (DaVinci AI, Higgsfield) nunca é
    chamado pelo servidor: vira sugestão registrada. Nunca levanta."""
    try:
        from motor import ferramentas_registro as R
        e = R.no_fluxo(cfg, "upscale", PISO_UPSCALE, padrao="lanczos", projeto=projeto, versao=versao)
        if e.get("usar") != "lanczos":
            e.setdefault("avisos", []).append(f"{e.get('usar')} ainda não roda no render do master: ficou o lanczos")
            e["usar"] = "lanczos"
        return e
    except Exception as ex:  # noqa: BLE001
        return {"usar": "lanczos", "padrao": "lanczos", "erro": f"{type(ex).__name__}: {str(ex)[:120]}"}


def etapa_master(ctx) -> dict:
    con, arm, p, v = ctx.con, ctx.armazenamento, ctx.projeto, ctx.alvo
    if arm is None:
        raise ErroDefinitivo("armazenamento indisponível")
    if not v:
        raise ErroDefinitivo("master sem versão")
    r = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (p, v)).fetchone()
    dados = json.loads((con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone() or {"dados": "{}"})["dados"] or "{}")
    if r is None or r["estado"] != "entregue" or v not in (dados.get("aprovadas") or {}):
        msg = f"Master 4K recusado: a {v.upper()} não está aprovada (só a versão aprovada pelo dono ganha master)."
        marcar(con, p, v, "recusado", motivo=msg)
        raise ErroDefinitivo(msg)
    base = f"saidas/{p}/{v}"
    if not arm.existe(f"{base}/edl.json"):
        msg = f"Master 4K recusado: a {v.upper()} não tem o EDL guardado."
        marcar(con, p, v, "recusado", motivo=msg)
        raise ErroDefinitivo(msg)
    edl = json.loads(pathlib.Path(arm.caminho_local(f"{base}/edl.json")).read_text(encoding="utf-8"))
    chave, chave_rel = f"{base}/{NOME}", f"{base}/master_4k.json"
    if arm.existe(chave) and arm.existe(chave_rel):
        try:
            ant = json.loads(pathlib.Path(arm.caminho_local(chave_rel)).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ant = {}
        if ant.get("edl_hash") == hash_obj(edl) and ant.get("versao") == VERSAO and ant.get("fator") == FATOR \
                and (ant.get("codificacao") or {}).get("crf") == crf():
            marcar(con, p, v, "pronto", tamanho_mb=(ant.get("saida") or {}).get("tamanho_mb"))
            return {"versao": v, "master": chave, "reaproveitado": True}
    outro = con.execute("SELECT 1 FROM jobs WHERE etapa='master' AND id<>? AND estado='rodando' AND aluguel_ate>=?",
                        (ctx.job.get("id"), time.time())).fetchone()
    if outro:                                   # um master por vez: o segundo volta para a fila (a exceção comum re-tenta)
        raise RuntimeError("outro master 4K está renderizando agora; este volta para a fila")
    # 22/12: apoio de fora que saiu na limpeza (versão substituída que o dono aprovou depois) baixa de novo. Não veio: o master não sai com
    # um plano a menos do que o filme aprovado
    from motor.etapas import broll_frase
    if broll_frase.garantir_apoio(arm, ctx, edl):
        msg = f"Master 4K recusado: uma imagem de banco da {v.upper()} não está mais disponível."
        marcar(con, p, v, "recusado", motivo=msg)
        raise ErroDefinitivo(msg)
    marcar(con, p, v, "renderizando")
    upscale = ferramenta_do_upscale(ctx.cfg, p, v)        # 16/12 (onda 8): pergunta ao roteador; hoje a resposta que roda é o lanczos
    dados_dir = pathlib.Path(ctx.cfg.dados)
    trabalho = dados_dir / "tmp" / "master" / p / v
    cache_planos = PL.pasta_cache(dados_dir) / "_master" / p / v
    final = arm.caminho_local(f"{base}/final.mp4") if arm.existe(f"{base}/final.mp4") else None
    try:
        try:                                               # 22/12: o cartão de vídeo no mesmo lugar do filme aprovado
            regioes = arm.ler_json(f"{base}/montagem.json").get("regioes_janela") or []
        except Exception:  # noqa: BLE001 - relatório antigo ou ausente: o filme aprovado não tem cartão
            regioes = []
        rel = montar_master(edl, trabalho, Fontes(edl, arm, dados_dir), ctx.cfg, final_entregue=final, progresso=ctx.progresso,
                            cache_planos=cache_planos, regioes=regioes)
        try:
            arm.gravar(chave, pathlib.Path(rel["final"]), mover=True)
        except TypeError:
            arm.gravar(chave, pathlib.Path(rel["final"]))
        import io
        rel["chave"] = chave
        arm.gravar(chave_rel, io.BytesIO(json.dumps(rel, ensure_ascii=False, indent=1).encode("utf-8")))
    except SemEspaco as e:
        marcar(con, p, v, "recusado", motivo=str(e))
        raise
    except ErroDefinitivo as e:
        marcar(con, p, v, "erro", motivo=str(e)[:400])
        raise
    except Exception as e:
        marcar(con, p, v, "erro", motivo=_frase(e)[:400])
        raise
    finally:
        shutil.rmtree(trabalho, ignore_errors=True)            # 4K sem perda: nada disso fica no disco
        shutil.rmtree(cache_planos, ignore_errors=True)
    s = rel["saida"]
    try:                                                   # 16/12 (onda 8): uso registrado com o custo (US$ 0: lanczos do ffmpeg, local)
        from motor import ferramentas_registro as R
        R.usou(ctx.cfg, "lanczos", projeto=p, versao=v, custo_usd=0.0, segundos=rel["tempos"]["total"],
               detalhe=f"master {s['w']}x{s['h']}, {len(rel['subidas'])} fonte(s) ampliada(s)"
                       + (f"; {upscale['porque']}" if upscale.get("porque") else ""))
    except Exception:  # noqa: BLE001, S110 - o registro nunca derruba o master
        pass
    marcar(con, p, v, "pronto", w=s["w"], h=s["h"], tamanho_mb=s["tamanho_mb"], subidas=len(rel["subidas"]),
           s=rel["tempos"]["total"])
    return {"versao": v, "master": chave, "w": s["w"], "h": s["h"], "tamanho_mb": s["tamanho_mb"], "tempos": rel["tempos"]}


# "master" não está em etapas.ORDEM/FUNDO (fora deste módulo): o registro é direto, carregado junto com a montagem
_REGISTRO["master"] = etapa_master
