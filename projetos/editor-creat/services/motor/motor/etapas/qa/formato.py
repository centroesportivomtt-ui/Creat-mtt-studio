"""formato: o tamanho do EDL, 30 fps, H.264 high, yuv420p, AAC 48 kHz e faststart (moov antes do mdat).

15/12 (releitura, item 11): o formato virou campo do pedido (9:16, 4:5, 1:1, 16:9). Além do tamanho do EDL, a conferência
agora segura o filme que sai numa PROPORÇÃO diferente da pedida (`edl.origem.formato_pedido`, gravado pelo resolvedor): o
pedido «Manter 4:5» saía 1080x1920 e passava, porque o arquivo batia com o EDL, que já nascia errado.
"""
ID, BLOQUEIA = "formato", True


def _faststart(arq) -> bool:
    import struct
    with open(arq, "rb") as f:
        pos = 0
        while True:
            f.seek(pos)
            h = f.read(16)
            if len(h) < 8:
                return False
            tam, tipo = struct.unpack(">I4s", h[:8])
            if tam == 1:
                tam = struct.unpack(">Q", h[8:16])[0]
            if tipo == b"moov":
                return True
            if tipo == b"mdat" or tam < 8:
                return False
            pos += tam


def checar(c):
    v, a = c.stream("video"), c.stream("audio")
    if v is None:
        return {"ok": False, "detalhe": "sem trilha de vídeo"}
    num, den = v.get("r_frame_rate", "0/1").split("/")
    fps = float(num) / float(den or 1)
    val = {"w": v.get("width"), "h": v.get("height"), "fps": round(fps, 3), "codec": v.get("codec_name"), "perfil": v.get("profile"),
           "pix_fmt": v.get("pix_fmt"), "audio": a.get("codec_name") if a else None, "sr": int(a.get("sample_rate", 0)) if a else None,
           "faststart": _faststart(c.final)}
    erros = []
    from motor.etapas.montagem import formatos as FMT
    val["razao"] = FMT.razao(val["w"], val["h"]) if val["w"] and val["h"] else None
    if (val["w"], val["h"]) != (c.W, c.H):
        erros.append(f"tamanho {val['w']}x{val['h']} (pedido {c.W}x{c.H})")
    pedido = FMT.normalizar(((c.edl or {}).get("origem") or {}).get("formato_pedido"))
    if pedido and val["razao"] != pedido:
        w_p, h_p = FMT.FORMATOS[pedido]
        erros.append(f"o pedido é {pedido} ({w_p}x{h_p}) e o filme saiu {val['razao'] or str(val['w']) + 'x' + str(val['h'])}")
    if abs(fps - c.FPS) > 0.01:
        erros.append(f"{fps:.2f} fps (pedido {c.FPS:g})")
    if val["codec"] != "h264" or val["perfil"] != "High":
        erros.append(f"vídeo {val['codec']} {val['perfil']} (pedido H.264 High)")
    if val["pix_fmt"] != "yuv420p":
        erros.append(f"pix_fmt {val['pix_fmt']}")
    if val["audio"] != "aac" or val["sr"] != 48000:
        erros.append(f"áudio {val['audio']} {val['sr']} Hz (pedido AAC 48 kHz)")
    if not val["faststart"]:
        erros.append("sem faststart (moov depois do mdat)")
    return {"ok": not erros, "valor": val,
            "detalhe": "; ".join(erros) or f"{val['w']}x{val['h']} ({val['razao'] or 'sem razão da tabela'}) {fps:g} fps H.264 High "
                                           "yuv420p AAC 48 kHz faststart"}
