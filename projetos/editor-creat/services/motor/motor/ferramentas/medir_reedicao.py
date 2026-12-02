"""Medida da reedição (02/12): filme sintético de N segundos (1080x1920, rosto que passa por baixo da legenda, legenda do
começo ao fim, chip, gancho, fecho, whips), montado duas vezes como no editor: a V1 a frio e a V2 com UMA palavra da
legenda trocada num trecho (planos já em cache, o caso "o dono pediu um ajuste"). Depois, a conferência da V2.

    python -m motor.ferramentas.medir_reedicao --dir <pasta> [--dur 120] [--so-qa] [--qa-so zona_segura,legenda_sobre_rosto]

Sem material de cliente: o rosto é a foto "astronaut" do scikit-image (NASA, domínio público) sobre um degradê que anda.
Imprime e grava <pasta>/medida.json com os tempos da montagem (por sub-etapa e por parte) e da conferência (por checagem).
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import shutil
import subprocess
import time

import numpy as np

SR = 48000
W, H, FPS = 1080, 1920, 30


def _rosto_video(arq: pathlib.Path, dur: float = 20.0) -> None:
    """Degradê que anda + rosto de ~380 px que sobe e desce pela faixa da legenda (y 0,62) e anda de lado."""
    import cv2
    from skimage import data
    face = cv2.cvtColor(data.astronaut(), cv2.COLOR_RGB2BGR)[20:300, 120:360]
    face = cv2.resize(face, (380, int(380 * face.shape[0] / face.shape[1])))
    fh, fw = face.shape[:2]
    n = int(dur * FPS)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "2", str(arq)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    yy, xx = np.mgrid[0:H, 0:W]
    for k in range(n):
        t = k / FPS
        base = np.empty((H, W, 3), np.uint8)
        base[..., 0] = (128 + 90 * np.sin(xx / 170.0 + t * 1.3)).astype(np.uint8)
        base[..., 1] = (110 + 70 * np.sin(yy / 230.0 - t * 0.9)).astype(np.uint8)
        base[..., 2] = (100 + 60 * np.cos((xx + yy) / 300.0 + t * 0.6)).astype(np.uint8)
        cy = int(H * (0.55 + 0.16 * np.sin(2 * np.pi * t / 6.0)))      # passa por cima e por baixo da legenda
        cx = int(W * (0.5 + 0.18 * np.sin(2 * np.pi * t / 9.0)))
        y0, x0 = max(0, cy - fh // 2), max(0, cx - fw // 2)
        base[y0:y0 + fh, x0:x0 + fw] = face[: H - y0, : W - x0]
        p.stdin.write(base.tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg do rosto falhou")


def _tom(arq: pathlib.Path, dur: float, voz: bool) -> None:
    import soundfile as sf
    n = int(dur * SR)
    tt = np.arange(n) / SR
    if voz:
        env = (np.sin(2 * np.pi * 4.0 * tt) > 0.2) * ((tt % 3.0) < 2.4)
        x = 0.3 * env * (np.sin(2 * np.pi * 180 * tt) + 0.5 * np.sin(2 * np.pi * 720 * tt) + 0.3 * np.sin(2 * np.pi * 1440 * tt))
        sf.write(str(arq), x.astype(np.float32), SR, subtype="PCM_16")
        return
    beat = 60 / 104.0
    x = np.zeros(n)
    for k in range(int(dur / beat)):
        i = int(k * beat * SR)
        m = min(n - i, int(0.4 * SR))
        tl = np.arange(m) / SR
        x[i:i + m] += 0.8 * np.sin(2 * np.pi * (50 + 90 * np.exp(-tl * 30)) * tl) * np.exp(-tl * 9)
    x += 0.2 * sum(np.sin(2 * np.pi * f * tt) for f in (220.0, 277.18, 329.63)) / 3
    x = x / np.abs(x).max() * 0.8
    sf.write(str(arq), np.stack([x, x], 1).astype(np.float32), SR, subtype="PCM_16")


def material(d: pathlib.Path, dur: float) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    f = {"rosto": d / "rosto.mp4", "voz": d / "voz.wav", "trilha": d / f"trilha_{int(dur)}.wav", "sala": d / "sala.wav"}
    if not f["rosto"].exists():
        _rosto_video(f["rosto"])
    if not f["voz"].exists():
        _tom(f["voz"], 10.0, True)
    if not f["trilha"].exists():
        _tom(f["trilha"], dur + 2, False)
    if not f["sala"].exists():
        import soundfile as sf
        r = np.random.default_rng(3).standard_normal(8 * SR) * 0.004
        sf.write(str(f["sala"]), r.astype(np.float32), SR, subtype="PCM_16")
    return f


def edl(f: dict, dur: float) -> dict:
    from motor import config
    logo = str(config.KIT / "assets" / "marca" / "logo_creatMTT_studio_claro.svg")
    n_pl = int(dur // 4)
    planos = [{"id": f"P{i + 1}", "bloco": "B1", "t0": float(4 * i), "t1": float(min(dur, 4 * (i + 1)) if i < n_pl - 1 else dur),
               "fonte": "f1", "s0": float((3 * i) % 15), "vel": 1.0, "enquadre": [[0, 1.0, 0.5, 0.5]], "estab": "nao",
               "cor": ("mesa", "salao", "evento")[i % 3]} for i in range(n_pl)]
    voz = [{"id": f"V{i + 1}", "bloco": "B1", "fonte": "v1", "s0": 0.0, "s1": 8.0, "t0": float(10 * i + 0.5), "t1": float(10 * i + 8.5),
            "vel": 1.0, "texto": None} for i in range(int((dur - 6) // 10))]
    palavras = [[round(0.5 + 0.45 * i, 3), round(0.5 + 0.45 * i + 0.4, 3), f"palavra{i}", 0] for i in range(int((dur - 5.5) / 0.45))]
    return {
        "versao": "1", "projeto": "p_medida", "origem": {"cerebro": "sintetico"},
        "formato": {"w": W, "h": H, "fps": FPS}, "duracao": float(dur), "vel_fala": 1.0,
        "blocos": [{"id": "B1", "funcao": "gancho", "intensidade": 4, "t0": 0.0, "t1": float(dur)}],
        "fontes": {"f1": {"chave": str(f["rosto"]), "offset": 0, "rotacao": 0, "fps": 30}, "v1": {"chave": str(f["voz"]), "offset": 0},
                   "s1": {"chave": str(f["sala"]), "offset": 0}},
        "voz": voz, "planos": planos,
        "motion": [{"id": "gancho", "modelo": "gancho", "de": 0, "ate": 2.9, "props": {"linhas": ["NÃO É SÓ", "FILMAR."], "y": 0.40}},
                   {"id": "chip1", "modelo": "chip", "de": 10.0, "ate": 14.0, "props": {"nome": "MARCOS", "cargo": "creat.MTT"}},
                   {"id": "fecho", "modelo": "fecho", "de": dur - 4.0, "ate": dur,
                    "props": {"cta": ["MANDA NO", "*DIRECT*."], "apoio": "@creat.mtt", "logo": logo}}],
        "legendas": {"modelo": "legenda", "y": 0.62, "palavras": palavras},
        "fx": [{"tipo": "whip", "t": float(t), "dur": 0.33, "dir": 1} for t in range(20, int(dur) - 4, 20)],
        "trilha": {"chave": str(f["trilha"]), "bpm": 104, "fase": 0, "emendas": [], "ganho_db": -16,
                   "ducking": {"db": 10, "desce": 0.4, "sobe": 0.55}, "acorde_final": None},
        "sfx": [], "tom_sala": {"fonte": "s1", "s0": 0.0, "s1": 6.0, "db": -50},
        "master": {"lufs": -14, "tp": -1.0, "crf": 17},
        "qa": {"logos": [{"t": dur - 1.5, "chave": logo}], "falas_confirmadas": [], "riscos": []},
    }


def reeditar(e: dict) -> dict:
    """O ajuste típico: UMA palavra da legenda trocada perto de 70% do filme."""
    e2 = copy.deepcopy(e)
    pal = e2["legendas"]["palavras"]
    j = min(range(len(pal)), key=lambda i: abs(pal[i][0] - 0.7 * e2["duracao"]))
    pal[j][2] = "TROCADA"
    return e2


def _modelos(dados: pathlib.Path) -> None:
    dest = dados / "modelos" / "face_detection_yunet_2023mar.onnx"
    if dest.exists():
        return
    for cand in (pathlib.Path(os.environ.get("EDITOR_YUNET", "")), *pathlib.Path("/tmp/claude-0").glob("dados_c*/modelos/face_detection_yunet_2023mar.onnx")):
        if cand.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cand, dest)
            return


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--dur", type=float, default=120.0)
    ap.add_argument("--so-qa", action="store_true", help="só a conferência da V2 já montada")
    ap.add_argument("--qa-so", default="", help="checagens (vírgula); vazio = todas")
    ap.add_argument("--sem-qa", action="store_true")
    a = ap.parse_args(argv)
    base = pathlib.Path(a.dir)
    dados = base / "dados"
    os.environ["EDITOR_DADOS"] = str(dados)
    _modelos(dados)
    from motor import config
    from motor.etapas.montagem import montar
    from motor.etapas.montagem.comum import Fontes
    from motor.etapas.qa import conferir
    cfg = config.carregar()
    f = material(base / "material", a.dur)
    e1 = edl(f, a.dur)
    e2 = reeditar(e1)
    medida: dict = {"dur": a.dur, "nucleos": os.cpu_count(), "partes_env": os.environ.get("EDITOR_COMP_PARTES")}
    if not a.so_qa:
        for nome, e in (("v1", e1), ("v2", e2)):
            d = base / nome
            shutil.rmtree(d, ignore_errors=True)
            t = time.time()
            rel = montar(e, d, Fontes(e, None, dados), cfg)
            medida[nome] = {"relogio_s": round(time.time() - t, 1), "tempos": rel["tempos"],
                            "partes": [{k: p.get(k) for k in ("de", "ate", "s", "reaproveitada", "refeita")} for p in rel["composicao"].get("partes") or []],
                            "pids_pico": (rel.get("recursos") or {}).get("pids_pico"), "final": rel["final"]}
            print(nome, json.dumps(medida[nome], ensure_ascii=False))
    if not a.sem_qa:
        rel = json.loads((base / "v2" / "montagem.json").read_text())
        so = [x for x in a.qa_so.split(",") if x] or None
        t = time.time()
        q = conferir(rel["final"], e2, cfg, mix=rel["mix"], stems=rel["stems"], overlay_dir=rel["overlay_dir"], evidencias=base / "v2" / "qa",
                     fontes=Fontes(e2, None, dados), so=so, montagem=rel)
        medida["qa"] = {"relogio_s": round(time.time() - t, 1), "tempo_s": q["tempo_s"],
                        "checagens": {x["id"]: {"ok": x["ok"], "detalhe": x.get("detalhe"), "valor": x.get("valor")} for x in q["checagens"]}}
        print("qa", json.dumps({k: v for k, v in medida["qa"].items() if k != "checagens"}),
              json.dumps({k: v["detalhe"] for k, v in medida["qa"]["checagens"].items()}, ensure_ascii=False))
    (base / f"medida{'_qa' if a.so_qa else ''}.json").write_text(json.dumps(medida, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
