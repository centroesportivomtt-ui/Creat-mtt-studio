// Proxy autenticado site -> motor. Só quem tem sessão passa; o MOTOR_TOKEN fica no servidor.
// Repassa Range (player) e SSE (status ao vivo) em streaming, sem bufferizar.
import { NextResponse } from 'next/server';
import { MOTOR_URL, cabecalhosMotor } from '@/lib/motor';
import { mesmaOrigem, usuarioDaRequisicao } from '@/lib/sessao';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

// onda 3: apagar uma regra, conferência ou palavra do Caderno (só as que nasceram de ajuste do dono; o formato do id já filtra)
// Cada pedaço do caminho começa com letra, número, "_" ou "-" (nunca "."), então ".." não passa nem escondido: o Next
// decodifica "..%2F" dentro de UM pedaço, e o fetch normalizaria o caminho para fora da lista (revisão da onda 3).
// onda 4: marca do cliente (logo e poses do mascote) no Caderno. A versão segurada (/projetos/<p>/versoes/<v>/segurada[/video])
// já cabe no padrão de projetos. O corpo de 8 MB vale SÓ para o envio da imagem; o resto continua com 1 MB.
const MARCA = '[a-z0-9][a-z0-9_-]{0,39}';
const POSE = '(espiada|placa|moto|carro|aceno)';
const ROTA_MARCAS = `marcas|marcas\\/${MARCA}\\/(logo|logo\\/apagar|mascote\\/${POSE}|mascote\\/${POSE}\\/apagar)`;
const ENVIO_IMAGEM = new RegExp(`^v1\\/marcas\\/${MARCA}\\/(logo|mascote\\/${POSE})$`);
const LIMITE = 1_000_000;
const LIMITE_IMAGEM = 8 * 1024 * 1024;
// 09/12: avisos no celular (Web Push): a chave pública, a assinatura deste aparelho (POST grava, DELETE com corpo apaga),
// a lista de aparelhos e o aviso de teste. O motor confere método e corpo; o site só deixa estes 4 caminhos passarem.
const ROTA_AVISOS = 'avisos\\/(chave|assinatura|assinaturas|teste)';
// 15/12 (onda 3, acervo grande): o pacote do acervo sobe em partes direto ao R2 (motor/ferramentas/acervo_enviar.py chama
// iniciar, estado, partes e concluir; DELETE aborta). Só o id de sessão do motor (a_ + 16 hex) passa. Retirar vale também para
// os tipos novos (filtro de cor, textura, estilo de legenda e b-roll).
// 23/12: gerar música por IA (biblioteca/gerar) é paga; o motor segura o teto do dia (EDITOR_MUSICA_IA_DIA, 4 faixas).
const ROTA_ACERVO = 'biblioteca\\/acervo\\/envio\\/(iniciar|a_[0-9a-f]{16}(\\/(partes|concluir))?)';
const PERMITIDAS = new RegExp(String.raw`^v1\/(saude|${ROTA_AVISOS}|cerebro\/escolha|bancos\/chaves|atualizacoes|atualizacoes\/buscar|atualizacoes\/r_auto_[0-9]{8}_[0-9]{1,4}\/desfazer|conversa|${ROTA_MARCAS}|memoria|memoria\/(regras\/r_dono_|checagens\/c_dono_|vocabulario\/v_)[0-9a-f]{8}\/apagar|referencias|backup|backup\/config|backup\/rodar|gastos|entregas\/clientes|clientes|clientes\/lc_[a-f0-9]{12}\/(revogar|tratar)|biblioteca|biblioteca\/gerar|biblioteca\/(trilha|sfx)\/[a-z0-9_-]{2,41}\/ouvir|biblioteca\/(trilha|sfx|lut|textura|legenda|broll)\/[a-z0-9_-]{2,41}\/retirar|${ROTA_ACERVO}|projetos|projetos\/p_[a-z0-9]{4,40}(\/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*|arquivos(\/[A-Za-z0-9_-][A-Za-z0-9_.-]*)+)$`);
// onda 5: o botão "Testar agora" da tela Sistema (pergunta curta a cada cérebro). Só leitura: GET, nunca POST/PUT/DELETE.
// 16/12 (onda 8): as telas novas leem o acervo por família, o painel de ferramentas e a fila de geração. Também só GET.
const SO_GET = /^v1\/(cerebro\/teste|acervo|ferramentas|geracao\/fila)$/;
const ENTRA = ['content-type', 'range', 'if-range', 'last-event-id', 'accept'];
const SAI = ['content-type', 'content-length', 'content-range', 'accept-ranges', 'cache-control', 'last-modified', 'etag', 'content-disposition',
  'x-content-type-options', 'x-robots-tag', 'content-security-policy', 'referrer-policy'];

type Ctx = { params: Promise<{ rota: string[] }> };

/** Corpo lido por blocos, parando no teto: envio sem Content-Length (chunked) não enche a memória do Node antes do 413. */
async function lerAteOTeto(req: Request, teto: number): Promise<ArrayBuffer | null> {
  if (!req.body) return new ArrayBuffer(0);
  const leitor = req.body.getReader();
  const partes: Uint8Array[] = [];
  let total = 0;
  for (;;) {
    const { done, value } = await leitor.read();
    if (done) break;
    total += value.byteLength;
    if (total > teto) { await leitor.cancel().catch(() => {}); return null; }
    partes.push(value);
  }
  const tudo = new Uint8Array(total);
  let i = 0;
  for (const p of partes) { tudo.set(p, i); i += p.byteLength; }
  return tudo.buffer;
}

async function repassar(req: Request, ctx: Ctx): Promise<Response> {
  const usuario = usuarioDaRequisicao(req);
  if (!usuario) return NextResponse.json({ detail: 'entre com a senha de novo' }, { status: 401 });
  // 02/12: PUT .../versoes/<v>/legenda-post (legenda do post do diretor). 09/12: DELETE também leva corpo (DELETE
  // /avisos/assinatura {endpoint}) e passa pela mesma conferência de origem do POST.
  const comCorpo = req.method === 'POST' || req.method === 'PUT' || req.method === 'DELETE';
  if (comCorpo && !mesmaOrigem(req)) return NextResponse.json({ detail: 'origem não permitida' }, { status: 403 });
  const { rota } = await ctx.params;
  const caminho = rota.join('/');
  const soLeitura = SO_GET.test(caminho);
  if (soLeitura && req.method !== 'GET') return NextResponse.json({ detail: 'rota só de leitura' }, { status: 405 });
  if (!rota.length || rota.some((p) => !p || p.startsWith('.') || /[\/\\%\s]/.test(p)) || !(PERMITIDAS.test(caminho) || soLeitura)) {
    return NextResponse.json({ detail: 'rota do motor não permitida' }, { status: 404 });
  }
  if (soLeitura && req.method !== 'GET') return NextResponse.json({ detail: 'só leitura' }, { status: 405, headers: { allow: 'GET' } });
  const busca = new URL(req.url).search;
  const h = new Headers();
  for (const k of ENTRA) {
    const v = req.headers.get(k);
    if (v) h.set(k, v);
  }
  h.set('x-editor-usuario', usuario);      // 03/12: o motor guarda quem criou o projeto e filtra a lista
  let corpo: ArrayBuffer | undefined;
  if (comCorpo) {
    const imagem = ENVIO_IMAGEM.test(caminho);
    const teto = imagem ? LIMITE_IMAGEM : LIMITE;
    const grande = imagem ? 'imagem grande demais: mande com até 8 MB' : 'corpo grande demais';
    const tamanho = Number(req.headers.get('content-length') ?? 0);
    if (tamanho > teto) return NextResponse.json({ detail: grande }, { status: 413 });
    const lido = await lerAteOTeto(req, teto);
    if (lido === null) return NextResponse.json({ detail: grande }, { status: 413 });
    corpo = lido;
  }
  let r: Response;
  try {
    r = await fetch(`${MOTOR_URL}/${rota.map(encodeURIComponent).join('/')}${busca}`, {
      method: req.method, headers: cabecalhosMotor(h), body: corpo, cache: 'no-store', signal: req.signal, redirect: 'manual',
    });
  } catch {
    return NextResponse.json({ detail: 'o motor está fora do ar agora; tentando de novo' }, { status: 503 });
  }
  const sai = new Headers();
  for (const k of SAI) {
    const v = r.headers.get(k);
    if (v) sai.set(k, v);
  }
  if ((r.headers.get('content-type') ?? '').startsWith('text/event-stream')) {
    sai.set('cache-control', 'no-cache, no-transform');
    sai.set('x-accel-buffering', 'no');
  }
  // 204/205/304 não têm corpo: Response com corpo e um desses status quebra (DELETE /avisos/assinatura devolve 204)
  const semCorpo = req.method === 'HEAD' || r.status === 204 || r.status === 205 || r.status === 304;
  return new Response(semCorpo ? null : r.body, { status: r.status, headers: sai });
}

export const GET = repassar;
export const HEAD = repassar;
export const POST = repassar;
export const PUT = repassar;
export const DELETE = repassar;
