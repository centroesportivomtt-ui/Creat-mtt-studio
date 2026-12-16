"""ROTEADOR DE FERRAMENTAS (16/12, onda 6): para cada função do editor, qual ferramenta usar, e por quê.

Regra do dono (16/12): para cada função, a ferramenta de MELHOR qualidade; entre as de mesmo nível, a mais barata
(aberta/local > plataforma com crédito > paga por uso); nunca entrega menos; confere saldo antes de gastar; registra cada uso
e custo.

Os dados ficam em `ferramentas_registro.json` (ao lado): por função (transcrição, voz, música, efeito sonoro, b-roll, recorte de
pessoa, upscale, câmera lenta, grafismo, legenda, cor, e as três que o garimpo mediu: batida, quem fala, detecção de voz), cada
ferramenta com tipo, nota de qualidade e a FONTE da nota, custo por uso, como checar o saldo e como saber se está disponível.

Como escolhe (`escolher(função, piso)`):
1. a nota vale para o uso pedido (`qualidade_por_uso`; ex.: Parakeet vale mais que o Whisper só no trecho com música alta);
2. nota sem medição vale 1 ponto a menos (PENALIDADE_SEM_MEDIDA) até ser medida: estimativa nunca tira do lugar o que foi provado;
3. ranking: a maior nota primeiro; entre as de MESMO NÍVEL (diferença até 0,25), a mais barata (local, depois conector/app do
   PC, depois paga por uso; no mesmo tipo, o menor custo);
4. desce o ranking até achar a primeira que roda AGORA no servidor e passa do piso. Conector do dono ou app do PC (Filmit) que
   aparece antes dela é atendido fora do servidor: o editor grava o pedido na fila de geração (motor/ferramentas/fila_geracao.py)
   e segue com a próxima opção. Ferramenta melhor que não está na imagem vira aviso ("instalar");
5. API paga (custo > 0 ou preço ainda não conferido): só entra com o SALDO CONFERIDO. Sem `saldo_fn`, com saldo que não
   responde, saldo zero ou negativo, ou saldo menor que o custo, ela sai da vez e o editor desce para a próxima
   (16/12, fechamento da onda 6, achado do revisor: o padrão nunca gasta sem conferir). API grátis (custo 0) não precisa;
6. nada acima do piso: fica a ferramenta ATUAL do motor, com aviso. Nunca quebra o filme.

16/12 (onda 8, ordem do dono: "é para usar tudo... de forma que a gente não tenha que gastar"): o roteador passou a ser
perguntado PELO FLUXO (`no_fluxo`), e não só por comando. Cada ponto do filme que tinha ferramenta fixa (transcrição e segunda
opinião, batida da música, recorte de pessoa, upscale do master, câmera lenta, música e voz) chama `no_fluxo(cfg, função, piso)`:
- devolve `usar` = o id que roda AGORA no servidor, ou o `padrao` de quem chamou (o comportamento de antes) quando nada
  melhor está disponível ou qualquer coisa falha (nunca levanta, nunca derruba a montagem);
- API paga só entra com as três travas: EDITOR_FERRAMENTAS_PAGAS=1 (padrão: desligado, nada pago roda sozinho), saldo
  conferido e positivo (`conferir_saldo`) e custo dentro do que ainda cabe no TETO DA VERSÃO (EDITOR_FERRAMENTAS_TETO_USD,
  padrão US$ 0,50; `gasto_da_versao` soma o que a versão já gastou em ferramentas_usos.jsonl). Preço não conferido não entra;
- conector e app do PC do dono NUNCA são chamados pelo servidor: viram sugestão registrada para o dono
  (<dados>/ferramentas_sugestoes.jsonl) e, quando quem chama passa `arm` e `pedido`, um pedido na fila de geração;
- cada uso é registrado com o custo por quem usou (`registrar_uso`).

O texto `porque` é curto e vai para a tela. Nada aqui importa modelo nem faz rede, a não ser `conferir_saldo` (GET de saldo,
grátis) quando chamado. Ferramentas desligadas à mão: EDITOR_FERRAMENTAS_DESLIGADAS="id1,id2".

uso: python -m motor.ferramentas_registro [função] [--piso N] [--uso trecho_com_musica]
"""
from __future__ import annotations

import calendar
import importlib.util
import json
import logging
import os
import pathlib
import shutil
import time
import urllib.request

log = logging.getLogger("motor.ferramentas_registro")

ARQ = pathlib.Path(__file__).with_name("ferramentas_registro.json")
TIPOS = ("local", "api", "conector", "app_pc")
FORA_DO_SERVIDOR = ("conector", "app_pc")
FUNCOES_DO_EDITOR = ("transcricao", "voz", "musica", "efeito_sonoro", "broll", "recorte_pessoa", "upscale", "camera_lenta",
                     "grafismo", "legenda", "cor")
PENALIDADE_SEM_MEDIDA = 1.0
MESMO_NIVEL = 0.25
ORDEM_CUSTO = {"local": 0, "conector": 1, "app_pc": 1, "api": 2}
NOME_TIPO = {"local": "aberta e local, grátis", "conector": "plataforma do dono (créditos)", "app_pc": "app do PC do dono",
             "api": "paga por uso"}
FAL_SALDO = "https://api.fal.ai/v1/account/billing?expand=credits"

_CACHE: dict = {}


# ------------------------------------------------------------------ dados
def carregar(arq: pathlib.Path | None = None) -> dict:
    """O registro (lido uma vez por mudança do arquivo)."""
    arq = pathlib.Path(arq or ARQ)
    try:
        chave = (str(arq), arq.stat().st_mtime_ns)
    except OSError:
        chave = (str(arq), 0)
    if _CACHE.get("chave") != chave:
        _CACHE.update(chave=chave, reg=json.loads(arq.read_text(encoding="utf-8")))
    return _CACHE["reg"]


def funcoes(reg: dict | None = None) -> list[str]:
    return list((reg or carregar())["funcoes"])


def ferramentas(funcao: str, reg: dict | None = None) -> list[dict]:
    reg = reg or carregar()
    if funcao not in reg["funcoes"]:
        raise KeyError(f"função desconhecida no registro: {funcao}")
    return list(reg["funcoes"][funcao].get("ferramentas") or [])


def achar(fid: str, reg: dict | None = None) -> tuple[str, dict] | None:
    """(função, ferramenta) pelo id; None se não existe."""
    reg = reg or carregar()
    for fn, d in reg["funcoes"].items():
        for f in d.get("ferramentas") or []:
            if f.get("id") == fid:
                return fn, f
    return None


def _num(x: float) -> str:
    return f"{float(x):.1f}".replace(".", ",")


def nota(f: dict, uso: str | None = None) -> float:
    """A nota que vale para o uso pedido (sem a penalidade de estimativa)."""
    por = f.get("qualidade_por_uso") or {}
    return float(por.get(uso, f.get("qualidade", 0)) if uso else f.get("qualidade", 0))


def nota_efetiva(f: dict, uso: str | None = None) -> float:
    return nota(f, uso) - (0.0 if f.get("medida") else PENALIDADE_SEM_MEDIDA)


def desligadas() -> set[str]:
    return {x.strip() for x in os.environ.get("EDITOR_FERRAMENTAS_DESLIGADAS", "").split(",") if x.strip()}


def _custo_ordem(f: dict) -> float:
    c = f.get("custo_usd")
    return float(c) if isinstance(c, (int, float)) else 1e6     # preço a conferir fica atrás no mesmo tipo


def entra(f: dict, uso: str | None) -> bool:
    """A ferramenta concorre neste uso? (referência nunca; `usos` restringe; desligada à mão, não)."""
    if f.get("so_referencia") or f.get("id") in desligadas():
        return False
    usos = f.get("usos")
    return not usos or (uso in usos)


def ranking(funcao: str, uso: str | None = None, reg: dict | None = None) -> list[dict]:
    """Ordem da regra do dono: maior nota efetiva; dentro do mesmo nível (MESMO_NIVEL), a mais barata."""
    resto = [f for f in ferramentas(funcao, reg) if entra(f, uso)]
    out = []
    while resto:
        topo = max(nota_efetiva(f, uso) for f in resto)
        nivel = [f for f in resto if nota_efetiva(f, uso) >= topo - MESMO_NIVEL - 1e-9]
        nivel.sort(key=lambda f: (ORDEM_CUSTO.get(f.get("tipo"), 9), _custo_ordem(f), -nota_efetiva(f, uso)))
        out += nivel
        resto = [f for f in resto if f not in nivel]
    return out


# ------------------------------------------------------------------ disponibilidade
def disponivel(f: dict, cfg=None) -> tuple[bool, str]:
    """(roda agora no servidor?, motivo curto). Conector e app do PC nunca rodam aqui (vão para a fila)."""
    if f.get("tipo") in FORA_DO_SERVIDOR:
        return False, "atendida fora do servidor (fila de geração)"
    if f.get("id") in desligadas():
        return False, "desligada em EDITOR_FERRAMENTAS_DESLIGADAS"
    ch = f.get("checar") or {}
    if ch.get("nao_instalado"):
        return False, f"não está na imagem ({ch['nao_instalado']})"
    for m in ch.get("modulo") or []:
        try:
            if importlib.util.find_spec(m) is None:
                return False, f"falta o pacote {m} na imagem"
        except (ImportError, ValueError):
            return False, f"falta o pacote {m} na imagem"
    for b in ch.get("binario") or []:
        if shutil.which(b) is None:
            return False, f"falta o programa {b}"
    if ch.get("arquivo_dados"):
        try:
            dados = pathlib.Path(getattr(cfg, "dados", None) or os.environ.get("EDITOR_DADOS") or "")
        except TypeError:
            dados = pathlib.Path("")
        if not str(dados) or not any((dados / a).exists() for a in ch["arquivo_dados"]):
            return False, f"falta o modelo {ch['arquivo_dados'][0]}"
    if ch.get("um_dos_arquivos"):
        # 16/12 (fechamento da onda 6): basta UM dos caminhos (absoluto da imagem, ex. /opt/hyperframes, ou dentro do kit)
        from motor import config
        cands = [pathlib.Path(a) for a in ch.get("arquivo") or []] + [config.KIT / a for a in ch.get("arquivo_kit") or []]
        if not any(c.exists() for c in cands):
            return False, f"falta {(ch.get('arquivo') or ch.get('arquivo_kit') or ['?'])[0]}"
    elif ch.get("arquivo_kit"):
        from motor import config
        if not any((config.KIT / a).exists() for a in ch["arquivo_kit"]):
            return False, f"falta {ch['arquivo_kit'][0]} no kit"
    envs = ch.get("env_algum") or []
    if envs and not any(os.environ.get(e, "").strip() for e in envs):
        return False, f"sem chave ({' ou '.join(envs)})"
    return True, "disponível"


# ------------------------------------------------------------------ escolha
def _rotulo(f: dict, uso: str | None) -> str:
    return f"{f.get('nome', f.get('id'))} ({_num(nota(f, uso))}{'' if f.get('medida') else ' sem medição'})"


def escolher(funcao: str, piso: float = 0.0, *, uso: str | None = None, cfg=None, reg: dict | None = None,
             disponivel_fn=None, saldo_fn=None, orcamento_usd: float | None = None) -> dict:
    """A ferramenta que roda agora para a função, obedecendo a regra do dono. Nunca levanta por ferramenta ausente.

    disponivel_fn(f) -> (bool, motivo): troca a checagem do disco (testes, painel). saldo_fn(servico) -> {"saldo_usd": x}:
    confere o saldo das APIs pagas (sem ele, a escolha diz que falta conferir).
    16/12 (onda 8): `orcamento_usd` = o que ainda cabe no teto da versão. API paga que custa mais que isso, ou com preço ainda
    não conferido, sai da vez (None = sem teto, como antes).
    Devolve {funcao, uso, piso, id, ferramenta, tipo, nota, custo_usd, melhor, fila, pedido_para, porque, avisos,
    abaixo_do_piso, saldo_conferido, preco_a_conferir, ranking}."""
    reg = reg or carregar()
    dfn = disponivel_fn or (lambda f: disponivel(f, cfg))
    rk = ranking(funcao, uso, reg)
    avisos: list[str] = []
    fila_para = None
    pulos: list[str] = []
    escolhida = None
    saldo_conferido = None
    for f in rk:
        if nota_efetiva(f, uso) < piso - 1e-9:
            continue
        if f.get("tipo") in FORA_DO_SERVIDOR:
            if fila_para is None and escolhida is None:
                fila_para = f
            continue
        ok, motivo = dfn(f)
        if not ok:
            pulos.append(f"{f.get('nome', f['id'])}: {motivo}")
            continue
        if f.get("tipo") == "api":
            serv = (f.get("saldo") or {}).get("servico")
            custo = f.get("custo_usd")
            paga = not (isinstance(custo, (int, float)) and custo <= 0)      # preço desconhecido conta como pago
            nome_f = f.get("nome", f["id"])
            if paga:
                # 16/12 (fechamento da onda 6, achados do revisor): API paga só entra com o saldo conferido e positivo
                if saldo_fn is None or not serv:
                    pulos.append(f"{nome_f}: saldo não conferido ({(f.get('saldo') or {}).get('como', 'sem consulta')})")
                    continue
                try:
                    s = saldo_fn(serv) or {}
                except Exception as e:  # noqa: BLE001 - saldo que não responde não derruba a escolha (só tira a paga da vez)
                    s = {"saldo_usd": None, "erro": type(e).__name__}
                sv = s.get("saldo_usd")
                if not isinstance(sv, (int, float)):
                    pulos.append(f"{nome_f}: saldo {serv} não respondeu")
                    continue
                if sv <= 0 or (isinstance(custo, (int, float)) and sv < custo):
                    pulos.append(f"{nome_f}: saldo {serv} de US$ {sv:.2f} não cobre"
                                 + (f" US$ {custo:.3f}" if isinstance(custo, (int, float)) else " o uso"))
                    continue
                if orcamento_usd is not None and not (isinstance(custo, (int, float)) and custo <= float(orcamento_usd) + 1e-9):
                    pulos.append(f"{nome_f}: fora do teto da versão (cabe US$ {max(0.0, float(orcamento_usd)):.2f}"
                                 + (f", custa US$ {custo:.3f})" if isinstance(custo, (int, float)) else ", preço não conferido)"))
                    continue
                saldo_conferido = True
        escolhida = f
        break
    abaixo = False
    meta = reg["funcoes"][funcao]
    if escolhida is None:
        atual = next((f for f in ferramentas(funcao, reg) if f.get("id") == meta.get("atual")), None)
        if atual is not None and (atual.get("tipo") not in FORA_DO_SERVIDOR) and dfn(atual)[0]:
            escolhida, abaixo = atual, nota_efetiva(atual, uso) < piso - 1e-9
            avisos.append(f"nenhuma ferramenta acima do piso {_num(piso)} roda agora: fica a atual ({atual.get('nome')})")
        else:
            avisos.append("nenhuma ferramenta roda agora para esta função: o filme segue como está"
                          + (f" ({meta.get('nota_atual')})" if meta.get("nota_atual") else ""))
    if pulos:
        avisos.append("pulada: " + "; ".join(pulos[:4]))
    if escolhida is not None and escolhida.get("tipo") == "api":
        if not isinstance(escolhida.get("custo_usd"), (int, float)):
            avisos.append("preço por uso ainda não conferido: confira na tabela do serviço antes de gastar")
    porque = _porque(escolhida, fila_para, pulos, rk, uso, abaixo, meta)
    return {"funcao": funcao, "uso": uso, "piso": piso,
            "id": escolhida.get("id") if escolhida else None, "ferramenta": escolhida,
            "tipo": escolhida.get("tipo") if escolhida else None,
            "nota": nota(escolhida, uso) if escolhida else None,
            "custo_usd": escolhida.get("custo_usd") if escolhida else None,
            "melhor": (rk[0]["id"] if rk else None), "fila": fila_para is not None,
            "pedido_para": fila_para, "porque": porque, "avisos": avisos, "abaixo_do_piso": abaixo,
            "saldo_conferido": saldo_conferido,
            "preco_a_conferir": bool(escolhida and escolhida.get("tipo") == "api" and not isinstance(escolhida.get("custo_usd"), (int, float))),
            "ranking": [f["id"] for f in rk]}


def _porque(esc, fila_para, pulos, rk, uso, abaixo, meta) -> str:
    """Texto curto da tela: o que vai, por quê, e o que ficou para trás."""
    partes = []
    if fila_para is not None:
        partes.append(f"{_rotulo(fila_para, uso)}, {NOME_TIPO[fila_para['tipo']]}, vai pela fila de geração")
    if esc is None:
        partes.append("nenhuma ferramenta roda agora: segue como está")
        return _curto(partes)
    base = f"{_rotulo(esc, uso)}, {NOME_TIPO.get(esc.get('tipo'), esc.get('tipo'))}"
    if abaixo:
        partes.append(f"vai {base}: nada acima do piso roda agora")
    elif fila_para is not None:
        partes.append(f"agora vai {base}")
    else:
        empate = [f for f in rk if f is not esc and abs(nota_efetiva(f, uso) - nota_efetiva(esc, uso)) <= MESMO_NIVEL + 1e-9]
        if pulos:
            partes.append(f"{base}: a melhor que roda agora")
        elif empate:
            partes.append(f"{base}: mesma nota de {empate[0].get('nome')}, e mais barata")
        else:
            partes.append(f"{base}: a melhor nota")
    if pulos:
        partes.append("fora da vez: " + pulos[0])
    return _curto(partes)


def _curto(partes: list[str], limite: int = 280) -> str:
    """Junta as partes sem cortar palavra no meio: o que não cabe fica de fora (a primeira parte sempre entra, cortada se preciso)."""
    out = ""
    for p in partes:
        cand = f"{out}; {p}" if out else p
        if len(cand) > limite:
            if not out:
                out = p[:limite - 1].rsplit(" ", 1)[0] + "…"
            break
        out = cand
    return out


# ------------------------------------------------------------------ saldo e custo
def _http_json(url: str, *, cabecalhos: dict, corpo: dict | None = None, timeout: float = 15) -> dict:
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(url, data=dados, headers={**cabecalhos, **({"Content-Type": "application/json"} if dados else {})},
                                 method="POST" if dados else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


def conferir_saldo(servico: str, *, http=None, modelo: str | None = None, parametros: dict | None = None) -> dict:
    """Confere o saldo ANTES de gastar (nunca gera nada). fal: GET de billing (grátis). Higgsfield: POST /estimate/<modelo>
    (grátis; devolve o custo, o saldo só se lê no console ou na resposta da API). Conector: fora do servidor (a sessão que
    atende a fila confere). Devolve {servico, ok, saldo_usd, custo_estimado_usd?, como, erro?}."""
    http = http or _http_json
    if servico == "fal":
        chave = os.environ.get("FAL_KEY", "").strip() or "proxy-injected:proxy-injected"
        try:
            d = http(FAL_SALDO, cabecalhos={"Authorization": f"Key {chave}"})
            sv = float(((d or {}).get("credits") or {}).get("current_balance"))
            return {"servico": "fal", "ok": True, "saldo_usd": round(sv, 4), "como": FAL_SALDO}
        except Exception as e:  # noqa: BLE001
            return {"servico": "fal", "ok": False, "saldo_usd": None, "como": FAL_SALDO, "erro": f"{type(e).__name__}: {str(e)[:120]}"}
    if servico == "higgsfield":
        base = os.environ.get("EDITOR_HIGGSFIELD_URL", "https://platform.higgsfield.ai").rstrip("/")
        como = "POST /estimate/<modelo> (grátis); saldo só pelo console ou pela resposta da API"
        if not modelo:
            return {"servico": "higgsfield", "ok": False, "saldo_usd": None, "como": como, "erro": "o estimate precisa do modelo e dos parâmetros"}
        chave = os.environ.get("HIGGSFIELD_API_KEY", "").strip() or "proxy-injected:proxy-injected"
        try:
            d = http(f"{base}/estimate/{modelo}", cabecalhos={"Authorization": f"Key {chave}"}, corpo=parametros or {})
            custo = next((d[k] for k in ("cost_usd", "cost", "price", "usd") if isinstance((d or {}).get(k), (int, float))), None)
            return {"servico": "higgsfield", "ok": custo is not None, "saldo_usd": None, "custo_estimado_usd": custo, "como": como,
                    "resposta": {k: d[k] for k in list(d)[:8]} if isinstance(d, dict) else None}
        except Exception as e:  # noqa: BLE001
            return {"servico": "higgsfield", "ok": False, "saldo_usd": None, "como": como, "erro": f"{type(e).__name__}: {str(e)[:120]}"}
    return {"servico": servico, "ok": False, "saldo_usd": None, "fora_do_servidor": True,
            "como": "a sessão do Claude que atende a fila confere no conector do dono"}


# ------------------------------------------------------------------ 16/12 (onda 8): o roteador perguntado pelo fluxo
TETO_VERSAO_USD = 0.50            # teto de gasto com ferramenta paga por versão (EDITOR_FERRAMENTAS_TETO_USD)
SALDO_VALE_S = 300.0              # o saldo conferido vale 5 min no processo (o GET é grátis, mas não a cada plano)
_SALDOS: dict = {}


def ligado() -> bool:
    """EDITOR_ROTEADOR=0 = saída de emergência: todo ponto do fluxo volta à ferramenta fixa de antes."""
    return os.environ.get("EDITOR_ROTEADOR", "1").strip() != "0"


def pagas_ligadas() -> bool:
    """Ferramenta paga só roda sozinha com o "pode" do dono na variável (padrão: nada pago entra no fluxo)."""
    return os.environ.get("EDITOR_FERRAMENTAS_PAGAS", "").strip() in ("1", "sim", "true")


def teto_versao() -> float:
    try:
        return max(0.0, float(os.environ.get("EDITOR_FERRAMENTAS_TETO_USD", "") or TETO_VERSAO_USD))
    except ValueError:
        return TETO_VERSAO_USD


SEM_VERSAO_VALE_S = 6 * 3600.0     # gasto do projeto lançado sem versão conta no teto da versão em curso por 6 h


def gasto_da_versao(cfg, projeto: str | None, versao: str | None, agora: float | None = None) -> float:
    """O que a versão já gastou com ferramenta (linhas com custo em ferramentas_usos.jsonl). Sem projeto: 0.
    16/12 (fecho da onda 8, achado do revisor): o gasto do PROJETO lançado sem versão (a música gerada na direção, antes de a
    versão ter número) também conta, enquanto é recente (SEM_VERSAO_VALE_S): antes ele ficava de fora e o teto dizia que
    cabia o valor inteiro de novo. Linha sem data legível conta (na dúvida, não gasta)."""
    if not projeto or cfg is None:
        return 0.0
    try:
        t = time.time() if agora is None else float(agora)

        def recente(u: dict) -> bool:
            try:
                return t - calendar.timegm(time.strptime(str(u.get("quando")), "%Y-%m-%dT%H:%M:%SZ")) <= SEM_VERSAO_VALE_S
            except (TypeError, ValueError):
                return True
        return round(sum(float(u.get("custo_usd") or 0.0) for u in ler_usos(cfg)
                         if u.get("projeto") == projeto and (versao is None or u.get("versao") == versao
                                                             or (not u.get("versao") and float(u.get("custo_usd") or 0.0) > 0 and recente(u)))), 5)
    except Exception:  # noqa: BLE001 - livro ilegível: conta como teto cheio (não gasta às cegas)
        return float("inf")


def saldo_do_fluxo(servico: str) -> dict:
    """`saldo_fn` do fluxo: confere de verdade (GET grátis), com o resultado guardado por SALDO_VALE_S."""
    ant = _SALDOS.get(servico)
    if ant and time.time() - ant[0] < SALDO_VALE_S:
        return ant[1]
    r = conferir_saldo(servico)
    _SALDOS[servico] = (time.time(), r)
    return r


def _arq_sugestoes(cfg) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "ferramentas_sugestoes.jsonl"


def ler_sugestoes(cfg) -> list[dict]:
    arq = _arq_sugestoes(cfg)
    if not arq.exists():
        return []
    out = []
    for ln in arq.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict):
            out.append(d)
    return out


def registrar_sugestao(cfg, escolha: dict, *, projeto: str | None = None, versao: str | None = None, pedido: str | None = None) -> bool:
    """Conector ou app do PC do dono que seria melhor que a ferramenta do servidor: o servidor NÃO chama; fica a sugestão para
    o dono (uma linha por função, ferramenta e projeto: a remontagem não repete). True se a linha entrou agora."""
    try:
        f = escolha.get("pedido_para") or {}
        if cfg is None or not f.get("id"):
            return False
        chave = [escolha.get("funcao"), f.get("id"), projeto]
        if any([s.get("funcao"), s.get("ferramenta"), s.get("projeto")] == chave for s in ler_sugestoes(cfg)):
            return False
        linha = {"quando": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "funcao": escolha.get("funcao"), "ferramenta": f.get("id"),
                 "nome": f.get("nome"), "tipo": f.get("tipo"), "plataforma": f.get("plataforma"), "projeto": projeto, "versao": versao,
                 "seguiu_com": escolha.get("id"), "nota": nota(f, escolha.get("uso")), "medida": bool(f.get("medida")),
                 "saldo": (f.get("saldo") or {}).get("como"),
                 "frase": (f"{f.get('nome', f.get('id'))} faria melhor ({escolha.get('funcao')}); roda fora do servidor, pela sua conta: "
                           "o filme seguiu com " + str((escolha.get("ferramenta") or {}).get("nome") or escolha.get("id") or "o de sempre")),
                 **({"pedido": str(pedido)[:200]} if pedido else {})}
        arq = _arq_sugestoes(cfg)
        arq.parent.mkdir(parents=True, exist_ok=True)
        with open(arq, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(linha, ensure_ascii=False) + "\n")
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("sugestão de ferramenta não foi registrada: %s", e)
        return False


def no_fluxo(cfg, funcao: str, piso: float = 0.0, *, padrao: str | None = None, uso: str | None = None,
             projeto: str | None = None, versao: str | None = None, arm=None, pedido: dict | None = None,
             disponivel_fn=None, saldo_fn=None, reg: dict | None = None) -> dict:
    """A pergunta que cada ponto do filme faz ANTES de usar a ferramenta fixa. Nunca levanta.

    Devolve a escolha de `escolher` com mais: `usar` (o id que roda agora; o `padrao` de quem chamou quando nada melhor roda,
    quando a escolhida é a de sempre ou quando algo falhou), `mudou` (usar != padrao), `padrao`, `sugestao` (True quando um
    conector ou app do PC ficou registrado como sugestão para o dono), `teto` ({teto_usd, gasto_usd, cabe_usd} quando há paga
    em jogo) e `erro` (texto, quando caiu no padrão por falha do próprio roteador).
    `pedido` = {prompt, formato, onde_entra, prazo?}: com `arm`, a sugestão também vira pedido na fila de geração."""
    base = {"funcao": funcao, "uso": uso, "piso": piso, "id": padrao, "usar": padrao, "padrao": padrao, "mudou": False,
            "sugestao": False, "fila": False, "avisos": [], "porque": None, "ferramenta": None, "tipo": None}
    if not ligado():
        return {**base, "erro": "roteador desligado (EDITOR_ROTEADOR=0)"}
    try:
        orc = None
        sfn = saldo_fn
        teto = None
        if pagas_ligadas():
            sfn = sfn or saldo_do_fluxo
            gasto = gasto_da_versao(cfg, projeto, versao)
            teto = {"teto_usd": teto_versao(), "gasto_usd": gasto, "cabe_usd": round(max(0.0, teto_versao() - gasto), 5)}
            orc = teto["cabe_usd"]
        else:
            sfn = None                                   # sem o "pode" na variável, nenhuma paga entra (nem com saldo)
        e = escolher(funcao, piso, uso=uso, cfg=cfg, reg=reg, disponivel_fn=disponivel_fn, saldo_fn=sfn, orcamento_usd=orc)
        e["padrao"] = padrao
        e["usar"] = e.get("id") or padrao
        e["mudou"] = bool(padrao) and e["usar"] != padrao
        e["teto"] = teto
        e["sugestao"] = False
        if e.get("fila") and e.get("pedido_para"):
            e["sugestao"] = registrar_sugestao(cfg, e, projeto=projeto, versao=versao, pedido=(pedido or {}).get("prompt"))
            if arm is not None and pedido:
                try:
                    from motor.ferramentas import fila_geracao as FG
                    p = FG.gravar(arm, funcao=funcao, ferramenta=e["pedido_para"]["id"], prompt=pedido.get("prompt", ""),
                                  formato=pedido.get("formato"), onde_entra=pedido.get("onde_entra"), prazo=pedido.get("prazo"),
                                  projeto=projeto, versao=versao, seguiu_com=e.get("usar"), porque=e.get("porque"),
                                  interna=bool(pedido.get("interna")))
                    e.update(pedido_fila=p["id"], pedido_estado=p.get("estado"), pedido_arquivo=p.get("arquivo"))
                except Exception as ex:  # noqa: BLE001 - a fila é a mais; o filme segue com a escolha de agora
                    e.setdefault("avisos", []).append(f"pedido não foi para a fila: {type(ex).__name__}")
        return e
    except Exception as ex:  # noqa: BLE001 - registro ilegível, função desconhecida: o ponto do filme segue como antes
        log.warning("roteador de ferramentas não respondeu para %s (%s): fica %s", funcao, ex, padrao)
        return {**base, "erro": f"{type(ex).__name__}: {str(ex)[:160]}"}


def usou(cfg, escolha: dict | str, *, projeto: str | None = None, versao: str | None = None, custo_usd: float | None = None,
         detalhe: str | None = None, segundos: float | None = None) -> bool:
    """`registrar_uso` para os pontos do fluxo: aceita a escolha de `no_fluxo` (registra o id de `usar`) e o tempo medido."""
    try:
        if isinstance(escolha, dict) and escolha.get("usar") and escolha.get("usar") != escolha.get("id"):
            escolha = str(escolha["usar"])                # caiu no padrão de quem chamou: registra o que rodou de fato
        det = detalhe
        if segundos is not None:
            det = f"{detalhe + '; ' if detalhe else ''}{float(segundos):.1f} s"
        if cfg is None:
            return False
        return registrar_uso(cfg, escolha, projeto=projeto, versao=versao, custo_usd=custo_usd, detalhe=det)
    except Exception:  # noqa: BLE001
        return False


def _arq_usos(cfg) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "ferramentas_usos.jsonl"


def registrar_uso(cfg, escolha: dict | str, *, projeto: str | None = None, versao: str | None = None, custo_usd: float | None = None,
                  detalhe: str | None = None, livro: bool = True) -> bool:
    """Uma linha por uso em <dados>/ferramentas_usos.jsonl (grátis também); custo > 0 entra no livro de gastos
    (motor/cerebro/gastos.py). Nunca derruba quem chamou. True se a linha entrou.
    16/12 (onda 8): `livro=False` para quem já lançou o gasto no livro por conta própria (a música gerada): a linha de uso
    entra com o custo (conta no teto da versão), sem lançar duas vezes."""
    try:
        if isinstance(escolha, str):
            ach = achar(escolha)
            fn, f = ach if ach else (None, {"id": escolha})
            escolha = {"funcao": fn, "id": f.get("id"), "ferramenta": f, "tipo": f.get("tipo"), "porque": None, "fila": False}
        f = escolha.get("ferramenta") or {}
        # 16/12 (fechamento da onda 6, achado do revisor): sem o custo medido, o preço de tabela entra marcado como ESTIMADO
        estimado = custo_usd is None and isinstance(f.get("custo_usd"), (int, float)) and f.get("custo_usd") > 0
        # 16/12 (fecho da onda 8, achado do revisor): API paga SEM preço na tabela (o Scribe) usada sem custo medido não é
        # uso grátis: a linha entra marcada (estimado + preco_a_conferir) para o livro de usos não mostrar US$ 0,00 limpo
        a_conferir = (custo_usd is None and (escolha.get("tipo") or f.get("tipo")) == "api"
                      and not isinstance(f.get("custo_usd"), (int, float)))
        custo = custo_usd if custo_usd is not None else (f.get("custo_usd") if isinstance(f.get("custo_usd"), (int, float)) else 0.0)
        custo = round(float(custo or 0.0), 5)
        linha = {"quando": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "funcao": escolha.get("funcao"), "ferramenta": escolha.get("id"),
                 "tipo": escolha.get("tipo") or f.get("tipo"), "projeto": projeto, "versao": versao, "custo_usd": custo,
                 "porque": escolha.get("porque"), "fila": bool(escolha.get("fila")), **({"estimado": True} if estimado or a_conferir else {}),
                 **({"preco_a_conferir": True} if a_conferir else {}),
                 **({"detalhe": str(detalhe)[:200]} if detalhe else {})}
        arq = _arq_usos(cfg)
        arq.parent.mkdir(parents=True, exist_ok=True)
        with open(arq, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(linha, ensure_ascii=False) + "\n")
        if custo > 0 and livro:
            from motor.cerebro import gastos
            serv = (f.get("saldo") or {}).get("servico") or f.get("tipo") or "ferramenta"
            gastos.registrar(cfg, f"ferramenta:{escolha.get('id')}", {"custo_usd": custo, "modelo": escolha.get("id"),
                                                                     **({"estimado": True} if estimado else {})},
                             projeto=projeto, versao=versao, servico=serv)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("uso de ferramenta não foi registrado: %s", e)
        return False


def ler_usos(cfg, mes: str | None = None) -> list[dict]:
    arq = _arq_usos(cfg)
    if not arq.exists():
        return []
    out = []
    for ln in arq.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and (not mes or str(d.get("quando", "")).startswith(mes)):
            out.append(d)
    return out


def painel(cfg=None, reg: dict | None = None, *, disponivel_fn=None) -> list[dict]:
    """Uma linha por função para a tela: o que vai agora, por quê e o que falta instalar."""
    out = []
    for fn in funcoes(reg):
        e = escolher(fn, cfg=cfg, reg=reg, disponivel_fn=disponivel_fn)
        out.append({"funcao": fn, "nome": (reg or carregar())["funcoes"][fn].get("nome"), "vai": e["id"], "fila": e["fila"],
                    "porque": e["porque"], "avisos": e["avisos"]})
    return out


def _main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m motor.ferramentas_registro", description="qual ferramenta o editor usa em cada função")
    ap.add_argument("funcao", nargs="?")
    ap.add_argument("--piso", type=float, default=0.0)
    ap.add_argument("--uso")
    a = ap.parse_args(argv)
    from motor import config
    cfg = config.carregar()
    if a.funcao:
        e = escolher(a.funcao, a.piso, uso=a.uso, cfg=cfg)
        e = {k: v for k, v in e.items() if k not in ("ferramenta", "pedido_para")}
        print(json.dumps(e, ensure_ascii=False, indent=1))
    else:
        print(json.dumps(painel(cfg), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
