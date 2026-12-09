# novidades.py: compara a lista de modelos da API do Higgsfield com a última foto salva e mostra o que entrou e o que saiu.
# Uso: python3 docs/inteligencia/higgsfield/novidades.py   (a chave entra sozinha pelo proxy do ambiente; nunca escreva a chave aqui)
import json, glob, os, datetime, urllib.request
AQUI = os.path.dirname(os.path.abspath(__file__))
req = urllib.request.Request("https://platform.higgsfield.ai/models?limit=500", headers={"Authorization": "Key proxy-injected:proxy-injected"})
atual = json.loads(urllib.request.urlopen(req, timeout=60).read())["items"]
fotos = sorted(glob.glob(os.path.join(AQUI, "modelos-*.json")))
antes = {m["slug"] for m in json.load(open(fotos[-1]))} if fotos else set()
agora = {m["slug"]: m for m in atual}
novos, saiu = sorted(set(agora) - antes), sorted(antes - set(agora))
print(f"{len(agora)} modelos hoje; novos: {len(novos)}; saíram: {len(saiu)}")
for s in novos: print("  + ", s, "·", agora[s]["title"], "·", ",".join(agora[s].get("operation_type") or []))
for s in saiu: print("  - ", s)
if novos or saiu:
    hoje = datetime.date.today().isoformat()
    json.dump(sorted([{"slug": m["slug"], "titulo": m["title"], "tipo": m.get("operation_type")} for m in atual], key=lambda x: x["slug"]),
              open(os.path.join(AQUI, f"modelos-{hoje}.json"), "w"), ensure_ascii=False, indent=0)
