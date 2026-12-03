"""GL: transições por shader (gl-transitions 3.5.0, vendorizado em shaders/, e as da casa) como FX `gl` do motor.

EDL: fx[] = {"tipo": "gl", "nome": "<apelido da casa ou nome do gl-transitions>", "t": corte, "dur": 0.3, "params": {...}}
- janela centrada no corte t, como whip/salto/pixelado; progresso p = (tt − a)/(b − a), de 0 a 1 dentro da janela;
- antes do corte: A = quadro ao vivo do plano que sai, B = 1º quadro do plano seguinte (vizinhos["seguinte"]);
  depois do corte: A = último quadro do plano anterior (vizinhos["anterior"]), B = quadro ao vivo do plano que entra.
  É o mesmo contrato do salto (fx.py). Sem o vizinho, o próprio quadro faz os dois papéis: nunca entra preto.
- dois motores com o MESMO resultado visual (conferido contra o GLSL no WebGL2: ver shaders/ORIGEM.md):
  "numpy": porte em numpy/OpenCV dos 6 apelidos da casa (+ Fade). Na CPU é 3 a 40 vezes mais rápido que o GLSL num
           rasterizador por software (os shaders de borrão fazem 24 a 82 leituras de textura por pixel);
  "gl": moderngl + EGL (Mesa llvmpipe na CPU, ou GPU se houver). Roda qualquer um dos 447 shaders vendorizados + os da casa.
  EDITOR_GL = auto (padrão: porte numpy quando existe; senão gl; senão dissolve) | gl (tudo no GL; erro se não abrir) |
  numpy (nunca abre o GL). Shader sem porte e sem GL vira Fade (dissolve) com aviso no log: o filme sai, nunca quebra.

Os 6 apelidos (escolhidos para Reels de bastidor; parâmetros afinados para 1080x1920):
- chicote   = WhipPan: chicote por deslocamento, as duas imagens correm juntas com rastro de movimento; `dir` ±1 = sentido
              em que a imagem corre (mesmo sentido do whip do fx.py); params.direction [x, y] para vertical;
- zoom_blur = CrossZoom: dissolve por dentro de um zoom com borrão radial;
- luma      = LumaWipe: o plano novo "acende" pelas luzes dele (mapa = brilho do 1º quadro do plano que entra);
              params.mapa = luz (padrão) | sombra | radial | vertical | horizontal;
- pixelize  = Pixelize: os dois viram mosaico, trocam e voltam nítidos (bloco quadrado no 9:16);
- glitch    = StripDatamoshGlitch: datamosh com faixas rasgadas, cor separada e ruído de linha;
- pessoa    = creat/PessoaRevela (da casa): a máscara RVM da pessoa (etapas/pessoa.py) revela o próximo plano. Com
              params.quem = "entra" (padrão) a pessoa do plano novo aparece primeiro, recortada sobre o plano velho, e o
              resto do plano chega do contorno dela para fora, com o aro em vermelho Aba 71; com "sai" o mundo troca atrás
              da pessoa do plano que sai e ela é a última a trocar. Sem o modelo RVM, o mapa vira radial (íris) e segue.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import time
import types
from functools import lru_cache
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

PASTA = Path(__file__).parent / "shaders"
GLT = PASTA / "gl-transitions"
CASA = PASTA / "creat"

# apelido -> shader + parâmetros da casa (o EDL sobrescreve com `params`) + duração padrão (s)
CATALOGO: dict[str, dict] = {
    "chicote": {"shader": "WhipPan", "params": {"blur": 0.5}, "dur": 0.30},
    "zoom_blur": {"shader": "CrossZoom", "params": {"strength": 0.4}, "dur": 0.40},
    "luma": {"shader": "LumaWipe", "params": {"mapa": "luz"}, "dur": 0.45},
    "pixelize": {"shader": "Pixelize", "params": {}, "dur": 0.40},
    "glitch": {"shader": "StripDatamoshGlitch", "params": {}, "dur": 0.35},
    "pessoa": {"shader": "creat/PessoaRevela", "params": {"quem": "entra"}, "dur": 0.55},
}
DUR_PADRAO = 0.4
PARAMS_HOST = {"mapa", "quem"}                       # parâmetros que o motor resolve (não são uniform do shader)
MAPAS = ("luz", "sombra", "radial", "vertical", "horizontal", "pessoa")


# ---------------------------------------------------------------- catálogo e fontes
@lru_cache(maxsize=1)
def indice() -> dict:
    """Índice do gl-transitions vendorizado: nome -> {tipos, padrao, texturas, licenca, autor, ...}."""
    return json.loads((GLT / "indice.json").read_text(encoding="utf-8"))["transicoes"]


def shader_de(nome: str | None) -> str:
    """Apelido da casa ou nome do gl-transitions -> nome do shader ('creat/...' para os da casa). Erro se não existe."""
    n = (nome or "").strip()
    if n in CATALOGO:
        return CATALOGO[n]["shader"]
    if n.startswith("creat/") and (CASA / f"{n[6:]}.glsl").is_file():
        return n
    if n in indice():
        return n
    raise KeyError(f"transição gl '{nome}' não existe (apelidos: {', '.join(CATALOGO)}; ou um dos {len(indice())} do gl-transitions)")


def existe(nome: str | None) -> bool:
    try:
        shader_de(nome)
        return True
    except KeyError:
        return False


def dur_padrao(nome: str | None) -> float:
    return float((CATALOGO.get(nome or "") or {}).get("dur", DUR_PADRAO))


@lru_cache(maxsize=64)
def fonte(shader: str) -> str:
    """Texto GLSL ES 3.00 do shader (contrato do gl-transitions: uniforms + vec4 transition(vec2 uv))."""
    if shader.startswith("creat/"):
        return (CASA / f"{shader[6:]}.glsl").read_text(encoding="utf-8")
    return (GLT / "glsl3" / f"{shader}.glsl").read_text(encoding="utf-8")


_UNIFORM = re.compile(r"^\s*uniform\s+(\w+)\s+(\w+)\s*;\s*(?://\s*=\s*(.+))?$", re.M)


def numeros(val: str) -> list[float]:
    """Números do comentário `// = valor` de um uniform: '.7', '0.', 'vec4(0.,0.,0.,.6)', 'ivec2(20)'."""
    sem_nomes = re.sub(r"[A-Za-z_]\w*", " ", val.split("//")[0])         # tira vec4(...), ivec2(...)
    return [float(x) for x in re.findall(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", sem_nomes)]


@lru_cache(maxsize=64)
def assinatura(shader: str) -> tuple[dict, dict, tuple]:
    """(tipos, padrões, texturas extras) do shader. gl-transitions: do índice; da casa: lidos do `// = valor` da fonte."""
    if not shader.startswith("creat/"):
        it = indice()[shader]
        return dict(it["tipos"]), dict(it["padrao"]), tuple(it["texturas"])
    tipos, padrao, tex = {}, {}, []
    for tp, nome, val in _UNIFORM.findall(fonte(shader)):
        if tp == "sampler2D":
            tex.append(nome)
            continue
        tipos[nome] = tp
        if val:
            nums = numeros(val)
            n = int(tp[-1]) if tp[-1].isdigit() else 1
            if tp == "bool":
                padrao[nome] = val.strip().startswith("true")
            elif n == 1:
                padrao[nome] = nums[0]
            else:
                padrao[nome] = nums * n if len(nums) == 1 else nums[:n]
    return tipos, padrao, tuple(tex)


def params_finais(nome: str, params: dict | None, w: int, h: int, dir_: float | None = None) -> tuple[str, dict, dict]:
    """(shader, uniforms, opções do motor). Ordem: padrão do shader < apelido da casa < EDL `params` < `dir`."""
    shader = shader_de(nome)
    tipos, padrao, _ = assinatura(shader)
    p = dict(padrao)
    p.update((CATALOGO.get(nome) or {}).get("params", {}))
    if shader == "Pixelize" and "squaresMin" not in (params or {}):
        n = int((p.get("squaresMin") or [20])[0])          # bloco quadrado no quadro em pé: (20, 36) no 1080x1920
        p["squaresMin"] = [n, max(1, int(round(n * h / max(1, w))))]
    p.update(params or {})
    if shader == "WhipPan" and dir_ and "direction" not in (params or {}):
        p["direction"] = [1.0 if float(dir_) > 0 else -1.0, 0.0]
    opc = {k: p.pop(k) for k in list(p) if k in PARAMS_HOST}
    return shader, {k: v for k, v in p.items() if k in tipos}, opc


def problemas_fx(e: dict, onde: str, fps: float) -> list[str]:
    """Erros de EDL de um fx gl que o schema não pega (o validar_edl reprova com eles)."""
    out = []
    nome = e.get("nome")
    if not existe(nome):
        return [f"{onde}: nome '{nome}' não existe (apelidos: {', '.join(CATALOGO)}; ou um nome do gl-transitions)"]
    shader = shader_de(nome)
    tipos, _, _ = assinatura(shader)
    for k in (e.get("params") or {}):
        if k not in tipos and k not in PARAMS_HOST:
            out.append(f"{onde}: params.{k} não é parâmetro de {shader} ({', '.join(sorted(tipos)) or 'nenhum'})")
    m = (e.get("params") or {}).get("mapa")
    if m is not None and m not in MAPAS:
        out.append(f"{onde}: params.mapa '{m}' (use {', '.join(MAPAS)})")
    q = (e.get("params") or {}).get("quem")
    if q is not None and q not in ("entra", "sai"):
        out.append(f"{onde}: params.quem '{q}' (use entra ou sai)")
    d = float(e.get("dur") or dur_padrao(nome))
    if d * fps < 3:
        out.append(f"{onde}: dur {d:g} menor que 3 quadros: a transição só pisca")
    return out


# ---------------------------------------------------------------- mapas (textura `luma`) e a máscara da pessoa
_REC = None
_REC_TENTOU = False


def _recortador():
    """Recortador RVM próprio (não mexe na memória temporal do da composição). Carrega uma vez por processo."""
    global _REC, _REC_TENTOU
    if _REC is None and not _REC_TENTOU:
        _REC_TENTOU = True
        try:
            from motor import config
            from motor.etapas import pessoa as PESSOA
            r = PESSOA.Recortador(types.SimpleNamespace(dados=str(config.carregar().dados)))
            _REC = r if r.disponivel else None
        except Exception as ex:  # noqa: BLE001 - sem modelo: o mapa vira radial e a transição segue
            log.warning("gl pessoa: recortador indisponível (%s); mapa radial", ex)
    return _REC


def alfa_pessoa(bgr: np.ndarray) -> np.ndarray | None:
    """Máscara pequena (lado maior 640) float32 0..1 da pessoa num quadro parado. O RVM é temporal: 4 passadas no mesmo
    quadro, com a memória zerada, fazem o estado convergir como se o plano já estivesse rodando."""
    rec = _recortador()
    if rec is None:
        return None
    rec.novo_plano()
    a = None
    for _ in range(4):
        a = rec.alfa_pequena(bgr)
    return a.astype(np.float32) / 255.0


@lru_cache(maxsize=8)
def _grade(h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    """u (1, w) e v (h, 1) no centro de cada pixel, na convenção GL (v = 1 no topo do quadro)."""
    u = ((np.arange(w, dtype=np.float32) + 0.5) / w)[None, :]
    v = (1.0 - (np.arange(h, dtype=np.float32) + 0.5) / h)[:, None]
    return u, v


def _normaliza(m: np.ndarray) -> np.ndarray:
    lo, hi = np.percentile(m, 1.0), np.percentile(m, 99.0)
    return np.clip((m - lo) / max(1e-6, hi - lo), 0.0, 1.0).astype(np.float32)


def mapa(tipo: str, ref: np.ndarray | None, w: int, h: int, quem: str = "entra") -> np.ndarray:
    """Textura `luma` (float32 0..1, lado maior 640, linha 0 = topo do quadro): onde o plano novo chega primeiro (0) e por
    último (1). `ref` é o quadro que dá o mapa (o que entra, ou o que sai no 'pessoa' com quem='sai')."""
    import cv2
    esc = 640.0 / max(w, h)
    pw, ph = max(16, int(round(w * esc))), max(16, int(round(h * esc)))
    u, v = _grade(ph, pw)
    if tipo in ("luz", "sombra") and ref is not None:
        g = cv2.cvtColor(cv2.resize(ref, (pw, ph), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
        # borrão grande (6% do lado maior): só as manchas de luz contam, nunca olho e barba (rosto não fura);
        # metade do mapa é a descida de cima para baixo, para a frente ter sentido (a luz "escorre" pelo quadro)
        g = _normaliza(cv2.GaussianBlur(g, (0, 0), 0.0625 * max(pw, ph)))
        g = (1.0 - g) if tipo == "luz" else g              # luz: o mais claro chega primeiro
        return _normaliza(0.5 * g + 0.5 * np.broadcast_to(1.0 - v, (ph, pw)))
    if tipo == "vertical":
        return np.broadcast_to(1.0 - v, (ph, pw)).astype(np.float32).copy()   # de cima para baixo
    if tipo == "horizontal":
        return np.broadcast_to(u, (ph, pw)).astype(np.float32).copy()         # da esquerda para a direita
    if tipo == "pessoa" and ref is not None:
        a = alfa_pessoa(ref)
        if a is not None and float((a > 0.5).mean()) > 0.003:
            a = cv2.resize(a, (pw, ph), interpolation=cv2.INTER_LINEAR)
            fora = (a <= 0.5).astype(np.uint8)
            d = cv2.distanceTransform(fora, cv2.DIST_L2, 5)
            dn = (d / max(1e-6, float(d.max()))) ** 0.85
            if quem == "sai":                              # o fundo troca do contorno para fora; a pessoa por último
                m = a * 1.0 + (1.0 - a) * (0.85 * dn)
            else:                                          # a pessoa primeiro (o meio-tom do cabelo logo atrás); o resto depois
                m = (1.0 - a) * (0.2 + 0.8 * dn)
            return np.clip(cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.5), 0.0, 1.0)
        tipo = "radial"
    # radial: do centro para os cantos (íris)
    r = np.sqrt(((u - 0.5) * w) ** 2 + ((v - 0.5) * h) ** 2)
    return (r / float(r.max())).astype(np.float32)


# cache do mapa de cada transição: o mapa nasce do 1º quadro que a transição vê e vale até o fim da janela
_MAPAS: dict = {}


def _mapa_cache(chave, tipo, ref, w, h, quem, tt, dur, estatico) -> np.ndarray:
    import cv2
    fp = cv2.resize(ref, (8, 8), interpolation=cv2.INTER_AREA).tobytes() if (estatico and ref is not None) else None
    ent = _MAPAS.get(chave)
    ok = ent is not None and 0.0 <= tt - ent["tt"] <= dur + 1e-3 and (fp is None or ent["fp"] is None or ent["fp"] == fp)
    if not ok:
        if len(_MAPAS) > 16:
            _MAPAS.clear()
        ent = {"mapa": mapa(tipo, ref, w, h, quem), "fp": fp, "tt": tt}
        _MAPAS[chave] = ent
    ent["tt"] = tt
    return ent["mapa"]


# ---------------------------------------------------------------- motor GL (moderngl + EGL / llvmpipe)
_VERT = """
out vec2 _uv;
void main() {
  // triângulo que cobre a tela; _uv.y = 1 na linha 0 lida de volta (o topo do quadro): sem virar a imagem na CPU
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  _uv = vec2(p.x, 1.0 - p.y);
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""
_FRAG = """
in vec2 _uv;
out vec4 _cor;
uniform sampler2D from, to;
uniform float progress, ratio;
// os quadros sobem com a linha 0 = topo; o shader pensa em GL (v = 1 no topo): vira só a coordenada
vec4 getFromColor(vec2 uv) { return texture(from, vec2(uv.x, 1.0 - uv.y)); }
vec4 getToColor(vec2 uv) { return texture(to, vec2(uv.x, 1.0 - uv.y)); }
#line 1
%s
// saída em BGR pré-multiplicado sobre preto: a leitura já devolve o quadro do OpenCV
void main() { vec4 c = transition(_uv); _cor = vec4(c.b * c.a, c.g * c.a, c.r * c.a, 1.0); }
"""
_CABECALHOS = ("#version 330\n", "#version 300 es\nprecision highp float;\nprecision highp int;\n")


class MotorGL:
    """Contexto EGL sem janela + programas por shader + texturas/FBO por tamanho. Um por processo."""

    def __init__(self):
        import moderngl
        os.environ.setdefault("EGL_PLATFORM", "surfaceless")
        self.mgl = moderngl
        self.ctx = moderngl.create_context(standalone=True, backend="egl")
        self.vao_vazio = {}
        self.progs: dict = {}
        self.alvos: dict = {}
        self.extras: dict = {}
        self.info = dict(self.ctx.info)

    def programa(self, shader: str):
        if shader not in self.progs:
            erro = None
            for cab in _CABECALHOS:
                try:
                    pr = self.ctx.program(vertex_shader=cab + _VERT, fragment_shader=cab + (_FRAG % fonte(shader)))
                    self.progs[shader] = (pr, self.ctx.vertex_array(pr, []))
                    break
                except Exception as ex:  # noqa: BLE001 - tenta o próximo cabeçalho
                    erro = ex
            else:
                raise RuntimeError(f"shader {shader} não compilou: {erro}")
        return self.progs[shader]

    def _alvo(self, w: int, h: int):
        if (w, h) not in self.alvos:
            ctx = self.ctx
            texs = []
            for _ in range(2):
                t = ctx.texture((w, h), 3, alignment=1)
                t.swizzle = "BGR1"                          # os bytes são BGR: o shader lê RGB de verdade
                t.repeat_x = t.repeat_y = False
                t.filter = (self.mgl.LINEAR, self.mgl.LINEAR)
                texs.append(t)
            fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])
            self.alvos[(w, h)] = (texs, fbo)
        return self.alvos[(w, h)]

    def _extra(self, nome: str, m: np.ndarray):
        ph, pw = m.shape[:2]
        chave = (nome, pw, ph)
        if chave not in self.extras:
            t = self.ctx.texture((pw, ph), 1, dtype="f4", alignment=1)
            t.repeat_x = t.repeat_y = False
            t.filter = (self.mgl.LINEAR, self.mgl.LINEAR)
            self.extras[chave] = t
        t = self.extras[chave]
        t.write(np.ascontiguousarray(m[::-1], dtype=np.float32).tobytes())   # textura extra: GL puro (linha 0 = base)
        return t

    def render(self, shader: str, a: np.ndarray, b: np.ndarray, p: float, uni: dict, texturas: dict) -> np.ndarray:
        h, w = a.shape[:2]
        pr, vao = self.programa(shader)
        (ta, tb), fbo = self._alvo(w, h)
        ta.write(np.ascontiguousarray(a).tobytes())
        tb.write(np.ascontiguousarray(b).tobytes())
        ta.use(0)
        tb.use(1)
        unidade = 2
        for nome, m in texturas.items():
            if pr.get(nome, None) is not None:
                self._extra(nome, m).use(unidade)
                pr[nome].value = unidade
                unidade += 1
        for nome, val in (("from", 0), ("to", 1), ("progress", float(p)), ("ratio", w / h)):
            if pr.get(nome, None) is not None:
                pr[nome].value = val
        tipos, _, _ = assinatura(shader)
        for nome, val in uni.items():
            if pr.get(nome, None) is not None:        # uniform que o compilador tirou (não usado) fica de fora
                tp = tipos.get(nome, "float")
                if tp.startswith("ivec"):
                    val = tuple(int(x) for x in val)
                elif tp.startswith("vec"):
                    val = tuple(float(x) for x in val)
                elif tp == "int":
                    val = int(val)
                elif tp == "bool":
                    val = bool(val)
                else:
                    val = float(val)
                pr[nome].value = val
        fbo.use()
        fbo.viewport = (0, 0, w, h)
        vao.render(self.mgl.TRIANGLES, vertices=3)
        return np.frombuffer(fbo.read(components=3, alignment=1), np.uint8).reshape(h, w, 3).copy()


_GL: MotorGL | None = None
_GL_TENTOU = False
_GL_MOTIVO = ""


def motor_gl() -> MotorGL | None:
    """O contexto GL, ou None (com o motivo em `estado()`). EDITOR_GL=numpy desliga; =gl exige (erro se não abrir)."""
    global _GL, _GL_TENTOU, _GL_MOTIVO
    modo = os.environ.get("EDITOR_GL", "auto").strip().lower() or "auto"
    if modo == "numpy":
        _GL_MOTIVO = "EDITOR_GL=numpy"
        return None
    if _GL is None and not _GL_TENTOU:
        _GL_TENTOU = True
        try:
            _GL = MotorGL()
            _GL_MOTIVO = f"{_GL.info.get('GL_RENDERER', '?')} / {_GL.info.get('GL_VERSION', '?')}"
        except Exception as ex:  # noqa: BLE001 - sem moderngl/EGL: porte numpy
            _GL_MOTIVO = f"{type(ex).__name__}: {ex}"
            log.warning("gl: contexto GL indisponível (%s); transições pelo porte numpy", _GL_MOTIVO)
    if _GL is None and modo == "gl":
        raise RuntimeError(f"EDITOR_GL=gl, mas o contexto GL não abriu: {_GL_MOTIVO}")
    return _GL


def estado() -> dict:
    """Qual motor roda o quê: os portes vão no numpy (salvo EDITOR_GL=gl); o resto vai no GL se ele abrir."""
    g = motor_gl()
    return {"gl": g is not None, "motivo": _GL_MOTIVO, "portes": sorted(PORTES),
            "resto": "gl" if g is not None else "dissolve (sem GL)"}


# ---------------------------------------------------------------- porte numpy (mesma matemática dos shaders)
def _cv2():
    import cv2
    return cv2


def _f(img: np.ndarray) -> np.ndarray:
    return img.astype(np.float32) * (1.0 / 255.0)


def _u8(x: np.ndarray) -> np.ndarray:
    return np.clip(x * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _fract(x):
    return x - np.floor(x)


def _smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _amostra(img: np.ndarray, uu, vv) -> np.ndarray:
    """texture(img, uv) com LINEAR e CLAMP_TO_EDGE: uv na convenção GL (v = 1 no topo)."""
    cv2 = _cv2()
    h, w = img.shape[:2]
    shp = np.broadcast_shapes(np.shape(uu), np.shape(vv))
    mx = np.broadcast_to(np.asarray(uu, np.float32) * w - 0.5, shp).astype(np.float32)
    my = np.broadcast_to((1.0 - np.asarray(vv, np.float32)) * h - 0.5, shp).astype(np.float32)
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _np_fade(a, b, p, uni, tex):
    return _cv2().addWeighted(a, 1.0 - p, b, p, 0.0)


def _np_whip(a, b, p, uni, tex):
    """WhipPan. Diferença consciente: a média de 24 amostras com jitter vira a integral contínua (borrão em caixa), sem
    o granulado das amostras; mesma posição, mesmo comprimento de rastro. Só eixo x ou y (diagonal usa o eixo maior)."""
    cv2 = _cv2()
    dx, dy = (float(x) for x in uni.get("direction", (-1.0, 0.0)))
    vertical = abs(dy) > abs(dx)
    if vertical:                                       # transposto: descer na imagem = andar para a direita
        a, b = a.transpose(1, 0, 2), b.transpose(1, 0, 2)
        s = -math.copysign(1.0, dy)
    else:
        s = math.copysign(1.0, dx) if dx != 0 else -1.0
    h, w = a.shape[:2]
    hh = 1.0 - abs(2.0 * p - 1.0)
    e = 0.5 * hh * (0.1 + 0.9 * hh * hh)
    pos = e if p < 0.5 else 1.0 - e
    comp = float(uni.get("blur", 0.4)) * hh * (0.1 + 2.7 * hh * hh) / 2.8
    if s < 0:                                          # [de | para]: a janela anda para a direita
        tira, off = cv2.hconcat([a, b]), pos * w
    else:                                              # [para | de]
        tira, off = cv2.hconcat([b, a]), w - pos * w
    k = int(round(comp * w))
    if k >= 2:
        tira = cv2.blur(tira, (k, 1), borderType=cv2.BORDER_REPLICATE)
    out = cv2.warpAffine(tira, np.float32([[1, 0, off], [0, 1, 0]]), (w, h),
                         flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
    return np.ascontiguousarray(out.transpose(1, 0, 2)) if vertical else out


def _np_crosszoom(a, b, p, uni, tex):
    """CrossZoom. O borrão radial (41 amostras com jitter, peso 4p(1−p)) vira duas cascatas de 5 passadas em escala
    logarítmica: caixa ∗ caixa = tenda com 1024 amostras efetivas, 10 warps em vez de 41, sem granulado."""
    cv2 = _cv2()
    h, w = a.shape[:2]
    if p <= 0.0:
        return a.copy()
    if p >= 1.0:
        return b.copy()
    q = p / 0.5                                        # Exponential_easeInOut(0, 1, 1, p)
    diss = 0.5 * 2.0 ** (10.0 * (q - 1.0)) if q < 1.0 else 0.5 * (-(2.0 ** (-10.0 * (q - 1.0))) + 2.0)
    forca = float(uni.get("strength", 0.4)) * 0.5 * (1.0 - math.cos(math.pi * p / 0.5))
    c = cv2.addWeighted(a, 1.0 - diss, b, diss, 0.0)   # crossFade: o dissolve vem antes do borrão (mesma coordenada)
    if forca < 1e-4:
        return c
    cx, cy = (0.25 + 0.5 * p) * w - 0.5, 0.5 * h - 0.5  # centro em px (v = 0,5 é o meio nos dois sentidos)
    passos = 5
    for _ in range(2):                                 # cada cascata cobre metade do caminho (em log)
        r = (1.0 - forca) ** (0.5 / 2 ** passos)
        for k in range(passos):
            f = r ** (2 ** k)
            M = np.float32([[f, 0, cx * (1 - f)], [0, f, cy * (1 - f)]])
            z = cv2.warpAffine(c, M, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
            c = cv2.addWeighted(c, 0.5, z, 0.5, 0.0)
    return c


def _luma_cheio(tex, w, h):
    cv2 = _cv2()
    m = tex["luma"]
    return m if m.shape[:2] == (h, w) else cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)


def _np_luma(a, b, p, uni, tex):
    """LumaWipe: mix(to, from, step(progress, luma))."""
    h, w = a.shape[:2]
    de = _luma_cheio(tex, w, h) >= p
    return np.where(de[:, :, None], a, b)


def _np_pixelize(a, b, p, uni, tex):
    """Pixelize: amostra no centro de cada bloco (LINEAR, como na GPU) e espalha o bloco."""
    cv2 = _cv2()
    h, w = a.shape[:2]
    sqx, sqy = (int(x) for x in uni.get("squaresMin", (20, 20)))
    passos = int(uni.get("steps", 50))
    d = min(p, 1.0 - p)
    dist = math.ceil(d * passos) / passos if passos > 0 else d
    if dist <= 0.0:
        return cv2.addWeighted(a, 1.0 - p, b, p, 0.0)
    u, v = _grade(h, w)
    tx, ty = 2.0 * dist / sqx, 2.0 * dist / sqy
    cu, iu = np.unique((np.floor(u[0] / tx) + 0.5) * tx, return_inverse=True)
    cv_, iv = np.unique((np.floor(v[:, 0] / ty) + 0.5) * ty, return_inverse=True)
    pa = _amostra(a, cu[None, :], cv_[:, None])
    pb = _amostra(b, cu[None, :], cv_[:, None])
    peq = cv2.addWeighted(pa, 1.0 - p, pb, p, 0.0)
    return peq[iv][:, iu]


def _h1(n):
    return _fract(np.sin(n) * np.float32(43758.5453123))


def _h2(x, y):
    return _fract(np.sin(x * np.float32(127.1) + y * np.float32(311.7)) * np.float32(43758.5453123))


ESCALA_GLITCH = 0.5          # o porte numpy do glitch roda em meia resolução (render target menor; ver medição no ORIGEM.md)


def _np_datamosh(a, b, p, uni, tex):
    """StripDatamoshGlitch, linha a linha do GLSL. O ruído de hash (sin) muda de grão entre CPU e GPU: mesma figura.
    Nas pontas (p = 0 e 1) o shader devolve A e B exatos; no meio roda em ESCALA_GLITCH e volta ao tamanho do quadro."""
    cv2 = _cv2()
    if p <= 0.0:
        return a.copy()
    if p >= 1.0:
        return b.copy()
    H, W = a.shape[:2]
    esc = float(uni.get("_escala", ESCALA_GLITCH))
    if esc < 0.999:
        tam = (max(16, int(round(W * esc))), max(16, int(round(H * esc))))
        a = cv2.resize(a, tam, interpolation=cv2.INTER_AREA)
        b = cv2.resize(b, tam, interpolation=cv2.INTER_AREA)
    h, w = a.shape[:2]
    g = lambda k, d: np.float32(uni.get(k, d))   # noqa: E731
    strength, bars, slits = g("strength", 1.0), g("horizontalBars", 42.0), g("verticalSlits", 18.0)
    tear, chroma, residue = g("tear", 0.18), g("chroma", 0.032), g("residue", 0.62)
    noise, scan_a, flash = g("noiseAmount", 0.16), g("scanAmount", 0.13), g("flashAmount", 0.20)
    ratio = np.float32(w / h)
    p = np.float32(p)
    u, v = _grade(h, w)
    b_ = np.float32(max(0.0, math.sin(float(p) * math.pi)) ** 0.42) * strength
    fr = np.float32(math.floor(float(p) * 30.0))

    def faixa_y(dens, seed, mn, mx):                  # stripeY: depende só da linha
        y = v * dens + seed * np.float32(0.137)
        i, f = np.floor(y), _fract(y)
        c = _h2(i, np.float32(seed))
        ww = mn + (mx - mn) * _h2(i + np.float32(9.17), np.float32(seed + 2.31))
        return 1.0 - _smooth(ww, ww + 0.018, np.abs(f - c))

    def portao(row, rnd, frame):                      # brokenGate
        segs = 1.0 + 8.0 * _h2(row, np.float32(frame + 44.0))
        seg = np.floor(u * segs)
        return (_h2(seg, row + np.float32(frame * 3.0) + rnd) >= 0.16).astype(np.float32)

    # horizontalMask
    r1 = np.floor((v + _h1(fr) * np.float32(0.031)) * bars * np.float32(0.38))
    r2 = np.floor((v + _h1(fr + 2) * np.float32(0.013)) * bars)
    r3 = np.floor((v + _h1(fr + 7) * np.float32(0.006)) * bars * np.float32(3.4))
    grosso = faixa_y(bars * np.float32(0.38), fr + 1, 0.035, 0.22) * (_h2(r1, fr + 10) >= 0.42)
    medio = faixa_y(bars, fr + 4, 0.014, 0.11) * (_h2(r2, fr + 20) >= 0.48)
    fio = faixa_y(bars * np.float32(3.4), fr + 9, 0.004, 0.035) * (_h2(r3, fr + 30) >= 0.62)
    grosso = grosso * portao(r1, _h2(r1, fr), fr)
    medio = medio * portao(r2, _h2(r2, fr), fr + 3)
    hm = np.clip(np.maximum(grosso, np.maximum(medio, fio)), 0, 1).astype(np.float32)
    # verticalMask
    col = np.floor((u + _h1(fr + 12) * np.float32(0.017)) * slits)
    xx = u * slits + (fr + 13) * np.float32(0.091)
    ix, fx_ = np.floor(xx), _fract(xx)
    cx = _h2(ix, fr + 13 + 41)
    wx = 0.01 + (0.075 - 0.01) * _h2(ix + np.float32(4.7), fr + 13 + np.float32(8.9))
    vm = np.clip((1.0 - _smooth(wx, wx + 0.012, np.abs(fx_ - cx))) * (_h2(col, fr + 19) >= 0.66), 0, 1).astype(np.float32)
    glitch = np.clip(np.maximum(hm, vm * 0.75), 0, 1)

    row = np.floor(v * bars)
    rrnd = _h2(row, fr + 5)
    reveal = _smooth(0.18, 0.84, p + (rrnd - 0.5) * np.float32(0.30) * hm)
    sx = chroma * b_ * (1.0 + 1.7 * glitch)
    sy = np.broadcast_to(chroma * np.float32(0.22) * b_ * vm, glitch.shape)

    def torce(dir_):                                   # distortUv
        rr = _h2(row, fr)
        cr = _h2(np.floor(u * slits), fr + 27)
        xt = (rr - 0.5) * 2.0 * tear * b_ * hm + np.sin(v * 120.0 + p * 95.0) * np.float32(0.006) * b_
        yd = (cr - 0.5) * np.float32(0.13) * b_ * vm
        micro = (_h2(row, np.floor(u * slits) + fr) - 0.5) * np.float32(0.018) * b_ * np.maximum(hm, vm)
        return u + xt * dir_ + micro, v + yd

    A = _cv2().split(a)                                # canais B, G, R (OpenCV), contíguos para o remap
    B = _cv2().split(b)

    def croma(ch, uu, vv, ssx, ssy, sinal):            # chromaFrom (sinal +1) / chromaTo (sinal −1)
        uu, vv = np.clip(uu, 0, 1), np.clip(vv, 0, 1)
        r = _amostra(ch[2], np.clip(uu + sinal * ssx, 0, 1), np.clip(vv + sinal * ssy, 0, 1))
        gg = _amostra(ch[1], uu, vv)
        bb = _amostra(ch[0], np.clip(uu - sinal * ssx, 0, 1), np.clip(vv - sinal * ssy, 0, 1))
        return cv2.merge([bb, gg, r])

    fu, fv = torce(1.0)
    tu, tv = torce(-1.0)
    cor = _blend(croma(A, fu, fv, sx, sy, 1.0), croma(B, tu, tv, sx, sy, -1.0), reveal)
    su = u + (rrnd - 0.5) * np.float32(0.46) * b_ * hm
    sv = v + (_h2(row, fr + 31) - 0.5) * np.float32(0.045) * b_ * hm
    srev = _smooth(0.28, 0.78, p + (rrnd - 0.5) * np.float32(0.22))
    fatia = _blend(croma(A, su, sv, sx * 1.65, sy * 1.65, 1.0),
                   croma(B, su - (rrnd - 0.5) * np.float32(0.18) * b_, sv, sx * 1.65, sy * 1.65, -1.0), srev)
    cor = _blend(cor, fatia, hm * b_ * residue).astype(np.float32) * np.float32(1.0 / 255.0)
    fio = faixa_y(np.float32(190.0), fr + 55, 0.002, 0.012) * (_h2(np.floor(v * 190.0), fr + 56) >= 0.70)
    cor += np.float32([1.0, 0.90, 0.72]) * (fio * b_ * np.float32(0.28))[:, :, None]   # BGR de (0.72, 0.90, 1.0)
    varre = 0.5 + 0.5 * np.sin(v * 980.0 + p * 130.0)
    cor *= (1.0 - scan_a * b_ * varre)[:, :, None]
    n = _h2(np.floor(u * 360.0 * ratio) + fr * 7.0, np.floor(v * 210.0) + fr * 13.0)
    cor += ((n - 0.5) * noise * b_ * (0.55 + glitch))[:, :, None]
    lum = cor[:, :, 2] * 0.299 + cor[:, :, 1] * 0.587 + cor[:, :, 0] * 0.114
    cor = _mix(cor, lum[:, :, None], 0.18 * b_ * glitch)
    est = float(_h2(fr, np.float32(3.14)) >= 0.78) * float(b_) ** 1.65
    cor += np.float32(est * float(flash))
    out = _u8(np.clip(cor, 0, 1))
    return out if out.shape[:2] == (H, W) else cv2.resize(out, (W, H), interpolation=cv2.INTER_LINEAR)


def _mix(x, y, k):
    k = np.asarray(k, np.float32)
    if k.ndim == 2:
        k = k[:, :, None]
    return x + (y - x) * k


@lru_cache(maxsize=4)
def _chapada(bgr: tuple, w: int, h: int) -> np.ndarray:
    out = np.empty((h, w, 3), np.uint8)
    out[:] = bgr
    return out


def _blend(x: np.ndarray, y: np.ndarray, k) -> np.ndarray:
    """mix(x, y, k) em uint8 com k (H, W) por pixel, no OpenCV (multithread)."""
    h, w = x.shape[:2]
    k = np.ascontiguousarray(np.broadcast_to(np.asarray(k, np.float32), (h, w)))
    return _cv2().blendLinear(x, y, 1.0 - k, k)


def _np_pessoa(a, b, p, uni, tex):
    """PessoaRevela (da casa): frente suave sobre o mapa + aro vermelho. A frente é calculada na resolução do mapa
    (lado maior 640) e ampliada, como a GPU faz ao ler o mapa com LINEAR (o mapa é suave: diferença < 1/255)."""
    cv2 = _cv2()
    h, w = a.shape[:2]
    s = float(uni.get("suavidade", 0.06))
    cor = [float(x) for x in uni.get("borda", (0.898, 0.137, 0.106, 1.0))]
    br = float(uni.get("brilho", 0.55))
    l = tex["luma"].astype(np.float32)
    pe = p * (1.0 + 2.0 * s) - s
    k = _smooth(l - s, l + s, np.float32(pe)).astype(np.float32)
    aro = ((1.0 - np.abs(2.0 * k - 1.0)) ** 2 * (br * cor[3])).astype(np.float32)
    if k.shape != (h, w):
        k = cv2.resize(k, (w, h), interpolation=cv2.INTER_LINEAR)
        aro = cv2.resize(aro, (w, h), interpolation=cv2.INTER_LINEAR)
    out = _blend(a, b, k)
    if float(aro.max()) > 1e-3:
        out = _blend(out, _chapada(tuple(int(round(c * 255)) for c in (cor[2], cor[1], cor[0])), w, h), aro)
    return out


PORTES = {"Fade": _np_fade, "WhipPan": _np_whip, "CrossZoom": _np_crosszoom, "LumaWipe": _np_luma,
          "Pixelize": _np_pixelize, "StripDatamoshGlitch": _np_datamosh, "creat/PessoaRevela": _np_pessoa}
_AVISOU: set = set()


# ---------------------------------------------------------------- entrada única
def transicao(a: np.ndarray, b: np.ndarray, p: float, nome: str, params: dict | None = None, dir_: float | None = None,
              motor: str | None = None, texturas: dict | None = None, ref_mapa: np.ndarray | None = None) -> np.ndarray:
    """Quadro composto (BGR uint8, tamanho de `a`) da transição `nome` no progresso p ∈ [0, 1] entre os quadros a e b.

    motor: None = o de `estado()`; "gl" ou "numpy" força. `texturas`: mapas prontos ({"luma": float32}); sem eles, os
    mapas são feitos aqui a partir de `ref_mapa` (padrão: b; ou a no 'pessoa' com quem='sai')."""
    h, w = a.shape[:2]
    if b is None or b.shape[:2] != (h, w):
        b = a
    p = min(1.0, max(0.0, float(p)))
    shader, uni, opc = params_finais(nome, params, w, h, dir_)
    _, _, extras = assinatura(shader)
    tex = dict(texturas or {})
    if "luma" in extras and "luma" not in tex:
        quem = opc.get("quem", "entra")
        tipo = opc.get("mapa") or ("pessoa" if shader == "creat/PessoaRevela" else "luz")
        ref = ref_mapa if ref_mapa is not None else (a if quem == "sai" else b)
        tex["luma"] = mapa(tipo, ref, w, h, quem)
    for x in extras:                                   # textura que ninguém deu (ex.: displacementMap): mapa radial
        tex.setdefault(x, mapa("radial", None, w, h))
    porte = PORTES.get(shader)
    forca_gl = motor == "gl" or (motor is None and os.environ.get("EDITOR_GL", "auto").strip().lower() == "gl")
    g = None
    if motor != "numpy" and (forca_gl or porte is None):
        g = motor_gl()
    if forca_gl and g is None:
        raise RuntimeError(f"motor gl indisponível: {_GL_MOTIVO}")
    if g is not None:
        return g.render(shader, a, b, p, uni, tex)
    if porte is None:
        if shader not in _AVISOU:
            _AVISOU.add(shader)
            log.warning("gl: %s sem porte numpy e sem contexto GL (%s): sai como dissolve", shader, _GL_MOTIVO)
        porte = _np_fade
    return porte(a, b, p, uni, tex)


def _pegar(viz: dict, chave: str):
    x = viz.get(chave)
    return x() if callable(x) else x


def aplicar_fx(img: np.ndarray, tt: float, e: dict, a: float, b: float, vizinhos: dict | None) -> np.ndarray:
    """Chamado pelo fx.aplicar dentro da janela [a, b): escolhe A e B pelo lado do corte e compõe."""
    t = float(e["t"])
    p = (tt - a) / max(1e-6, b - a)
    viz = vizinhos or {}
    h, w = img.shape[:2]
    if tt < t:
        qa, qb = img, _pegar(viz, "seguinte")
    else:
        qa, qb = _pegar(viz, "anterior"), img
    if qa is None or qa.shape[:2] != (h, w):
        qa = img
    if qb is None or qb.shape[:2] != (h, w):
        qb = img
    nome = e.get("nome") or "chicote"
    params = e.get("params") or {}
    shader, _, opc = params_finais(nome, params, w, h, e.get("dir"))
    _, _, extras = assinatura(shader)
    tex = None
    if "luma" in extras:                               # mapa da transição: nasce do 1º quadro que ela vê e fica
        quem = opc.get("quem", "entra")
        tipo = opc.get("mapa") or ("pessoa" if shader == "creat/PessoaRevela" else "luz")
        ref = qa if quem == "sai" else qb
        estatico = (quem == "sai") != (tt < t)        # o vizinho parado (não o quadro ao vivo)
        tex = {"luma": _mapa_cache((t, nome, tipo, quem, w, h), tipo, ref, w, h, quem, tt, b - a, estatico)}
    return transicao(qa, qb, p, nome, params, e.get("dir"), texturas=tex)


def medir(nome: str, w: int = 1080, h: int = 1920, n: int = 5, motor: str | None = None, a=None, b=None) -> dict:
    """ms por quadro da transição (média de n quadros no meio do caminho; o mapa da `luma`/`pessoa` entra pronto)."""
    rng = np.random.default_rng(3)
    a = a if a is not None else rng.integers(0, 256, (h, w, 3), np.uint8)
    b = b if b is not None else rng.integers(0, 256, (h, w, 3), np.uint8)
    shader, _, opc = params_finais(nome, None, w, h)
    _, _, extras = assinatura(shader)
    tex = {x: mapa("radial", None, w, h) for x in extras}
    transicao(a, b, 0.5, nome, motor=motor, texturas=tex)   # aquece (compila, aloca)
    t0 = time.perf_counter()
    for k in range(n):
        transicao(a, b, 0.3 + 0.4 * k / max(1, n - 1), nome, motor=motor, texturas=tex)
    usado = motor or ("numpy" if shader in PORTES and os.environ.get("EDITOR_GL", "auto") != "gl" else "gl")
    return {"nome": nome, "shader": shader, "ms": round((time.perf_counter() - t0) * 1000 / n, 1), "motor": usado,
            "tamanho": f"{w}x{h}"}
