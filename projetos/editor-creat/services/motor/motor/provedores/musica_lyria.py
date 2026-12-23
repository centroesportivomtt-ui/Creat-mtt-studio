"""Trilha original por IA com o Google Lyria (linha 8 do estudo docs/stack-ferramentas-2026.md, 01/12/2026).

Recebe o que a direção já decide (`trilha.clima`, `trilha.curva`, BPM alvo e duração), escreve o pedido no formato que o
Lyria entende (estrutura com [mm:ss - mm:ss], BPM e "Intensity: n/10" por parte) e devolve um arquivo de áudio. O registro
na biblioteca (`gerar_e_registrar`) entra como licença `gerada_ia`, com modelo, rota, pedido e custo anotados na ficha.

Fatos conferidos na documentação pública em 01/12/2026 (fontes no fim):
- `lyria-3-pro-preview` (Pro): até 184 s, 1 faixa por pedido, MP3 44,1 kHz 192 kbps, controles Duration/BPM/Intensity
  ESCRITOS NO TEXTO (não há campo na API), "instrumental" no texto tira a voz, sem negative prompt. Preview, região global.
  Uso comercial: o aviso de pré-GA diz que o cliente pode usar em produção ou comercialmente, sob os termos do Google Cloud.
  Marca d'água de áudio (SynthID) e Content Credentials (C2PA) em toda saída. US$ 0,08 por faixa (Clip, 30 s: US$ 0,04).
- No Vertex o Lyria 3 só é servido pela Interactions API (`/v1/projects/{p}/locations/global/interactions`), que RECUSA chave
  de API: "API keys are not supported by this API" (medido em 01/12/2026 com chave falsa; a rota de modelo aceita chave).
  Logo a chave expressa `EDITOR_VERTEX_KEY` não chega ao Lyria 3 Pro: ele precisa de projeto + token OAuth.
- Com a chave expressa sobra o `lyria-002` (`:predict`): 30 s, WAV 48 kHz, só instrumental, pedido em inglês, US$ 0,06.
  Antes dele a rota expressa ainda tenta `lyria-3-pro-preview:generateContent` (resposta 4xx não é cobrada).
- Na API do Gemini (AI Studio) o Lyria vem pela Interactions API com `x-goog-api-key` (`GEMINI_API_KEY`): `lyria-3.5`
  (faixa inteira, US$ 0,08) e `lyria-3-clip-preview`.

Rotas, na ordem (a primeira que tem credencial e responde):
  1. "vertex"      lyria-3-pro-preview, Interactions no Vertex: EDITOR_VERTEX_PROJETO + (EDITOR_VERTEX_TOKEN ou google-auth/ADC)
  2. "gemini_api"  lyria-3.5, Interactions na API do Gemini: GEMINI_API_KEY
  3. "expressa"    EDITOR_VERTEX_KEY: lyria-3-pro-preview:generateContent e, se a conta não servir, lyria-002:predict
A chave vai sempre no cabeçalho `x-goog-api-key`, nunca na URL (não aparece em log nem em mensagem de erro).

Fontes (lidas em 01/12/2026):
  https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/lyria/lyria-3
  https://docs.cloud.google.com/vertex-ai/generative-ai/docs/music/generate-music
  https://docs.cloud.google.com/vertex-ai/generative-ai/docs/music/music-gen-prompt-guide
  https://docs.cloud.google.com/vertex-ai/generative-ai/docs/model-reference/lyria-music-generation (lyria-002)
  https://cloud.google.com/vertex-ai/generative-ai/pricing (Lyria 3 Pro US$ 0,08/faixa, Lyria 3 US$ 0,04, Lyria 2 US$ 0,06)
  https://aistudio.google.com/docs/music-generation (Interactions, x-goog-api-key, SynthID)
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import time
import urllib.error
import urllib.request

VERTEX = "https://aiplatform.googleapis.com/v1"
GEMINI_API = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_API_REVISAO = "2026-05-20"
MODELO_PRO = "lyria-3-pro-preview"
MODELO_GEMINI_API = "lyria-3.5"
MODELO_LYRIA2 = "lyria-002"
PRECO_USD = {MODELO_PRO: 0.08, "lyria-3-clip-preview": 0.04, MODELO_GEMINI_API: 0.08, MODELO_LYRIA2: 0.06}
MAX_S = {MODELO_PRO: 184.0, "lyria-3-clip-preview": 30.0, MODELO_GEMINI_API: 180.0, MODELO_LYRIA2: 30.0}
TERMOS = {"vertex": "https://cloud.google.com/terms/service-terms", "expressa": "https://cloud.google.com/terms/service-terms",
          "gemini_api": "https://ai.google.dev/gemini-api/terms"}
TEMPO_LIMITE = 300

# clima da direção (pt-BR, texto livre) -> descrição musical em inglês (o lyria-002 só aceita inglês; o Pro entende melhor)
CLIMAS = {
    "energia": "energetic, driving modern pop-electronic groove, punchy drums, bright synths",
    "animado": "upbeat, happy, bouncy pop groove, claps, bright plucks",
    "alegre": "joyful, warm, feel-good acoustic pop, light percussion",
    "emocionante": "cinematic, emotional, building strings and piano, big uplifting climax",
    "emocao": "cinematic, emotional, building strings and piano, big uplifting climax",
    "inspirador": "inspiring corporate-cinematic build, piano ostinato, soaring strings, hopeful",
    "epico": "epic cinematic trailer music, huge drums, brass and choir pads, powerful",
    "tensao": "suspenseful, tense, pulsing low synth, ticking percussion, dark atmosphere",
    "suspense": "suspenseful, tense, pulsing low synth, ticking percussion, dark atmosphere",
    "calmo": "calm, soft ambient, warm pads, gentle piano, relaxed",
    "suave": "soft, intimate lo-fi, mellow keys, light vinyl texture",
    "luxo": "elegant, premium, minimal deep house, smooth bass, refined",
    "premium": "elegant, premium, minimal deep house, smooth bass, refined",
    "urbano": "urban hip-hop beat, deep 808 bass, crisp hi-hats, confident",
    "trap": "modern trap beat, 808 bass, rolling hi-hats, confident and bold",
    "funk": "brazilian funk inspired groove, tamborzao percussion, heavy bass, party energy",
    "tecnologia": "futuristic tech, glitchy synth arpeggios, clean electronic beat, innovative",
    "divertido": "playful, quirky, fun pizzicato and marimba, comedic timing",
    # 23/12 (pedido do dono): ritmos do Nordeste e do samba, que quase não existem com licença livre
    "forro": "traditional Brazilian forro pe de serra, accordion lead (sanfona), zabumba drum and steel triangle, swinging xote-baiao groove, joyful",
    "piseiro": "Brazilian piseiro, catchy electronic keyboard lead, programmed forro drums with punchy kick, bouncy party dance groove",
    "arrocha": "Brazilian arrocha from Bahia, romantic electric keyboard and clean guitar, slow sensual bolero-like beat, warm bass",
    "samba": "Brazilian samba, cavaquinho, seven-string guitar, pandeiro, surdo and tamborim, live roda de samba feel, festive",
    "nostalgico": "nostalgic, warm retro synthwave, soft drums, bittersweet",
    "dramatico": "dramatic cinematic, deep percussion hits, swelling strings, intense",
}
_INTENSIDADE = {1: 2, 2: 4, 3: 6, 4: 8, 5: 10}       # curva 1..5 da direção -> "Intensity: n/10" do guia do Lyria


class SemRota(RuntimeError):
    """Nenhuma credencial de música por IA nesta máquina (nada foi chamado nem cobrado)."""


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def descrever_clima(clima: str | None) -> str:
    """Texto em inglês para o clima; palavras desconhecidas entram como estão (o Pro entende português)."""
    c = _norm(clima or "").strip() or "energia"
    achados = [v for k, v in CLIMAS.items() if k in c]
    return "; ".join(dict.fromkeys(achados)) if achados else f"mood: {clima.strip()[:80]}"


def _mmss(t: float) -> str:
    t = max(0, int(round(t)))
    return f"{t // 60}:{t % 60:02d}"


def montar_prompt(clima: str | None, bpm: float | None, duracao_s: float, curva: list[int] | None = None, *,
                  estrutura: bool = True) -> str:
    """Pedido do Lyria a partir dos campos da direção. `estrutura` (só no Pro e no 3.5): uma parte por bloco da curva."""
    dur = max(10, int(round(duracao_s)))
    bpm_txt = f" at {int(round(bpm))} BPM" if bpm else ""
    linhas = [f"Create a {dur}-second instrumental track{bpm_txt} for a vertical social-media video ad.",
              f"Style: {descrever_clima(clima)}.",
              "Instrumental only, no vocals, no singing, no spoken words. Steady tempo, clean mix that leaves room for a voice-over."]
    niveis = [int(min(5, max(1, int(v)))) for v in (curva or []) if isinstance(v, (int, float))]
    if estrutura and niveis:
        # partes iguais por bloco; blocos vizinhos com a mesma energia viram uma parte só
        passo = dur / len(niveis)
        partes: list[list] = []
        for i, n in enumerate(niveis):
            if partes and partes[-1][2] == n:
                partes[-1][1] = (i + 1) * passo
            else:
                partes.append([i * passo, (i + 1) * passo, n])
        topo = max(niveis)
        for a, b, n in partes:
            papel = "climax, the drop hits here" if n == topo and topo >= 4 else ("intro" if a == 0 else "build" if n >= 3 else "breathing space")
            linhas.append(f"[{_mmss(a)} - {_mmss(b)}] {papel}. Intensity: {_INTENSIDADE[n]}/10.")
        linhas.append(f"[{_mmss(dur)}] clean final hit with a short natural tail, no fade-out loop.")
    else:
        linhas.append("Clear musical arc: intro, build, one strong climax around two thirds, short clean ending.")
    return "\n".join(linhas)


# ---------------------------------------------------------------- transporte (os testes trocam _post)
def _post(url: str, corpo: dict, cabecalhos: dict) -> dict:
    rq = urllib.request.Request(url, data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json", **cabecalhos})
    with urllib.request.urlopen(rq, timeout=TEMPO_LIMITE) as f:
        return json.loads(f.read())


class ErroHTTP(RuntimeError):
    def __init__(self, codigo: int, texto: str):
        super().__init__(f"HTTP {codigo}: {texto[:300]}")
        self.codigo = codigo


def _chamar(url: str, corpo: dict, cabecalhos: dict) -> dict:
    ultimo: Exception | None = None
    for tentativa in range(3):
        try:
            return _post(url, corpo, cabecalhos)
        except urllib.error.HTTPError as e:
            try:
                txt = e.read().decode(errors="replace")
            except Exception:  # noqa: BLE001
                txt = ""
            ultimo = ErroHTTP(e.code, txt)
            if e.code not in (429, 500, 502, 503, 504):
                raise ultimo from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            ultimo = e
        time.sleep(3 * (2 ** tentativa))
    raise RuntimeError(f"Lyria não respondeu: {ultimo}")


def _audio_de(d) -> tuple[bytes, str] | None:
    """Acha o áudio em qualquer formato de resposta: steps[].content[] (Interactions), predictions[].audioContent (lyria-002),
    candidates[].content.parts[].inlineData (generateContent)."""
    if isinstance(d, dict):
        tipo = str(d.get("type") or "")
        if tipo == "audio" and isinstance(d.get("data"), str):
            return base64.b64decode(d["data"]), str(d.get("mime_type") or d.get("mimeType") or "audio/mpeg")
        # 23/12: a documentação diz `audioContent`, a API responde `bytesBase64Encoded`. As 4 primeiras faixas pagas foram jogadas fora aqui
        for campo in ("audioContent", "bytesBase64Encoded"):
            if isinstance(d.get(campo), str) and d[campo] and not str(d.get("mimeType") or "audio").startswith(("image", "video")):
                return base64.b64decode(d[campo]), str(d.get("mimeType") or "audio/wav")
        inl = d.get("inlineData") or d.get("inline_data")
        if isinstance(inl, dict) and str(inl.get("mimeType") or inl.get("mime_type") or "").startswith("audio") and inl.get("data"):
            return base64.b64decode(inl["data"]), str(inl.get("mimeType") or inl.get("mime_type"))
        for v in d.values():
            r = _audio_de(v)
            if r:
                return r
    elif isinstance(d, list):
        for v in d:
            r = _audio_de(v)
            if r:
                return r
    return None


def _extensao(mime: str) -> str:
    m = mime.lower()
    return ".wav" if "wav" in m else ".flac" if "flac" in m else ".mp3"


def _token_oauth() -> str | None:
    t = os.environ.get("EDITOR_VERTEX_TOKEN", "").strip()
    if t:
        return t
    try:                                                  # opcional: google-auth com ADC/conta de serviço, se instalado
        import google.auth
        import google.auth.transport.requests
        cred, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        cred.refresh(google.auth.transport.requests.Request())
        return cred.token
    except Exception:  # noqa: BLE001
        return None


def rotas_disponiveis() -> list[str]:
    out = []
    if os.environ.get("EDITOR_VERTEX_PROJETO", "").strip() and (os.environ.get("EDITOR_VERTEX_TOKEN", "").strip() or _tem_google_auth()):
        out.append("vertex")
    if os.environ.get("GEMINI_API_KEY", "").strip():
        out.append("gemini_api")
    if os.environ.get("EDITOR_VERTEX_KEY", "").strip():
        out.append("expressa")
    return out


def _tem_google_auth() -> bool:
    try:
        import google.auth  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def estimar(rota: str | None = None) -> dict:
    """Custo antes de gerar (preço público por faixa; não chama nada)."""
    rota = rota or (rotas_disponiveis() or [None])[0]
    modelo = {"vertex": MODELO_PRO, "gemini_api": MODELO_GEMINI_API, "expressa": MODELO_PRO}.get(rota or "", None)
    return {"rota": rota, "modelo": modelo, "custo_usd": PRECO_USD.get(modelo or "", 0.0),
            "obs": "na rota expressa, se o Pro não servir, cai no lyria-002 (US$ 0,06, 30 s)" if rota == "expressa" else None}


class MusicaLyria:
    """gerar(clima, bpm, duracao_s, curva, destino_dir) -> dict com arquivo, modelo, rota, prompt, custo_usd."""
    nome = "lyria"

    def __init__(self, cfg=None, rotas: list[str] | None = None):
        self.cfg = cfg
        self.rotas = rotas if rotas is not None else rotas_disponiveis()
        if not self.rotas:
            raise SemRota("música por IA desligada: falta credencial (EDITOR_VERTEX_PROJETO + token OAuth, GEMINI_API_KEY ou EDITOR_VERTEX_KEY)")

    # --- uma função por rota; cada uma devolve (bytes, mime, modelo) ou levanta
    def _vertex(self, prompt: str) -> tuple[bytes, str, str]:
        proj = os.environ["EDITOR_VERTEX_PROJETO"].strip()
        token = _token_oauth()
        if not token:
            raise SemRota("rota vertex sem token OAuth")
        d = _chamar(f"{VERTEX}/projects/{proj}/locations/global/interactions",
                    {"model": MODELO_PRO, "input": [{"type": "user_input", "content": [{"type": "text", "text": prompt}]}]},
                    {"Authorization": f"Bearer {token}"})
        a = _audio_de(d)
        if not a:
            raise RuntimeError(f"o Lyria respondeu sem áudio (status {d.get('status') if isinstance(d, dict) else '?'})")
        return a[0], a[1], MODELO_PRO

    def _gemini_api(self, prompt: str) -> tuple[bytes, str, str]:
        d = _chamar(GEMINI_API, {"model": MODELO_GEMINI_API, "input": prompt},
                    {"x-goog-api-key": os.environ["GEMINI_API_KEY"].strip(), "Api-Revision": GEMINI_API_REVISAO})
        a = _audio_de(d)
        if not a:
            raise RuntimeError("a API do Gemini respondeu sem áudio")
        return a[0], a[1], MODELO_GEMINI_API

    def _expressa(self, prompt: str, prompt_curto: str) -> tuple[bytes, str, str]:
        cab = {"x-goog-api-key": os.environ["EDITOR_VERTEX_KEY"].strip()}
        try:
            d = _chamar(f"{VERTEX}/publishers/google/models/{MODELO_PRO}:generateContent",
                        {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                         "generationConfig": {"responseModalities": ["AUDIO"]}}, cab)
            a = _audio_de(d)
            if a:
                return a[0], a[1], MODELO_PRO
        except ErroHTTP as e:
            if e.codigo not in (400, 404):              # 401/403 = chave ruim: não adianta tentar o lyria-002
                raise
        d = _chamar(f"{VERTEX}/publishers/google/models/{MODELO_LYRIA2}:predict",
                    {"instances": [{"prompt": prompt_curto, "negative_prompt": "vocals, singing, speech, lyrics"}],
                     "parameters": {"sample_count": 1}}, cab)
        a = _audio_de(d)
        if not a:
            forma = sorted(d)[:6] if isinstance(d, dict) else type(d).__name__      # só os nomes dos campos: diz o que veio, sem o conteúdo
            raise RuntimeError(f"o lyria-002 respondeu sem áudio (veio {forma}; pode ter sido cobrado)")
        return a[0], a[1], MODELO_LYRIA2

    def gerar(self, clima: str | None, bpm: float | None, duracao_s: float, curva: list[int] | None = None, *,
              destino_dir: pathlib.Path | str, nome: str = "trilha_ia") -> dict:
        duracao_s = float(min(max(duracao_s, 10.0), MAX_S[MODELO_PRO]))
        prompt = montar_prompt(clima, bpm, duracao_s, curva, estrutura=True)
        prompt_curto = montar_prompt(clima, bpm, min(duracao_s, 30.0), None, estrutura=False)   # lyria-002: 30 s, sem timeline
        erros = []
        for rota in self.rotas:
            t0 = time.monotonic()
            try:
                if rota == "vertex":
                    dados, mime, modelo = self._vertex(prompt)
                elif rota == "gemini_api":
                    dados, mime, modelo = self._gemini_api(prompt)
                elif rota == "expressa":
                    dados, mime, modelo = self._expressa(prompt, prompt_curto)
                else:
                    continue
            except Exception as e:  # noqa: BLE001 - tenta a próxima rota; o motivo volta no erro final
                erros.append(f"{rota}: {str(e)[:240]}")
                continue
            if len(dados) < 2000:
                erros.append(f"{rota}: áudio vazio ({len(dados)} bytes)")
                continue
            destino = pathlib.Path(destino_dir)
            destino.mkdir(parents=True, exist_ok=True)
            arq = destino / f"{nome}{_extensao(mime)}"
            arq.write_bytes(dados)
            return {"arquivo": str(arq), "mime": mime, "modelo": modelo, "rota": rota, "custo_usd": PRECO_USD.get(modelo, 0.0),
                    "prompt": prompt if modelo != MODELO_LYRIA2 else prompt_curto, "clima": clima, "bpm_alvo": bpm,
                    "dur_pedida": round(duracao_s, 1), "curva": list(curva or []), "s": round(time.monotonic() - t0, 1),
                    "marca_dagua": "SynthID (Google) embutida no áudio"}
        raise RuntimeError("nenhuma rota do Lyria gerou a trilha: " + " | ".join(erros))


def licenca_de(geracao: dict) -> dict:
    """Ficha de licença `gerada_ia` para a biblioteca (biblioteca.problema_licenca aceita)."""
    modelo, rota = geracao.get("modelo"), geracao.get("rota")
    onde = "API do Gemini" if rota == "gemini_api" else "Vertex AI"
    return {"tipo": "gerada_ia", "fonte": f"Google Lyria ({modelo}, {onde})", "autor": "gerada por IA (Google Lyria) para a creat.MTT",
            "termos_url": TERMOS.get(rota or "", TERMOS["vertex"]),
            "atribuicao": "Sem atribuição exigida; áudio leva marca d'água SynthID. Modelo em pré-GA (termos de ofertas pré-GA do Google Cloud).",
            "uso_comercial": True}


def gerar_e_registrar(cfg, arm, *, clima: str | None, bpm: float | None, duracao_s: float, curva: list[int] | None = None,
                      titulo: str | None = None, projeto: str | None = None, provedor: MusicaLyria | None = None) -> dict:
    """Gera, registra na biblioteca (`gerada_ia`, com a ficha da geração) e lança o custo no livro de gastos."""
    import tempfile

    from motor import biblioteca
    prov = provedor or MusicaLyria(cfg)
    with tempfile.TemporaryDirectory() as d:
        g = prov.gerar(clima, bpm, duracao_s, curva, destino_dir=d)
        try:                                                # antes do registro: faixa gerada já foi cobrada, mesmo que a biblioteca falhe
            from motor.cerebro import gastos
            gastos.registrar(cfg, "musica_ia", {"modelo": g["modelo"], "custo_usd": g["custo_usd"], "estimado": True},
                             projeto=projeto, servico="google")
        except Exception:  # noqa: BLE001 - livro de gastos nunca derruba quem chamou
            pass
        tit = titulo or f"IA {(clima or 'trilha').strip()[:30]} {int(round(bpm)) if bpm else ''} bpm".replace("  ", " ")
        item = biblioteca.registrar(cfg, arm, pathlib.Path(g["arquivo"]), tipo="trilha", titulo=tit, licenca=licenca_de(g),
                                    clima=clima, geracao={k: v for k, v in g.items() if k != "arquivo"})
    try:
        # 16/12 (onda 8, regra do dono: todo uso de ferramenta registrado com o custo): a linha de uso do roteador (conta no
        # teto da versão). O livro de gastos já foi lançado acima: `livro=False` não lança de novo.
        from motor import ferramentas_registro as R
        R.registrar_uso(cfg, "lyria_3_pro", projeto=projeto, custo_usd=float(g.get("custo_usd") or 0.0), livro=False,
                        detalhe=f"música gerada ({g.get('modelo')}, rota {g.get('rota')}), {float(duracao_s):.0f} s")
    except Exception:  # noqa: BLE001, S110
        pass
    return item
