// Sessão do Editor creat.MTT: senha única (scrypt) + cookie HttpOnly assinado (HMAC-SHA256).
// Formato do hash (EDITOR_SENHA_HASH): scrypt:N:r:p:salBase64:hashBase64  (gere com `pnpm senha`).
// Cookie: v1.<expira-em-segundos>.<nonce>.<assinatura base64url> — sem estado no servidor.
import { createHmac, randomBytes, scrypt as scryptCb, timingSafeEqual, type ScryptOptions } from 'node:crypto';
import { cookies, headers } from 'next/headers';
import { redirect } from 'next/navigation';

export const COOKIE = 'ec_sessao';
const DURACAO_S = 30 * 24 * 3600; // 30 dias: o dono usa no celular e não quer digitar senha toda hora

function scrypt(senha: string, sal: Buffer, tamanho: number, opcoes: ScryptOptions): Promise<Buffer> {
  return new Promise((ok, falha) => scryptCb(senha, sal, tamanho, opcoes, (e, k) => (e ? falha(e) : ok(k))));
}

// 03/12: três logins (pedido do dono): Marcos Creat, Ruan Creat e Xande Creat (creat com T, sem E; "Create" também entra), cada um com os próprios projetos. EDITOR_USUARIOS_HASH =
// JSON {"marcos": "scrypt:...", "ruan": "...", "xande": "..."} (gere cada hash com `pnpm senha`). Sem ele, vale a senha
// única antiga (EDITOR_SENHA_HASH) e quem entra é o Marcos.
export const USUARIOS: Record<string, string> = { marcos: 'Marcos', ruan: 'Ruan', xande: 'Xande' };

/** "Marcos Creat", "marcos create", "MARCOS" -> "marcos"; "Juan Creat" -> "ruan" (o dono fala Juan, escreve Ruan). */
export function normalizarUsuario(bruto: unknown): string | null {
  if (typeof bruto !== 'string' || bruto.length > 80) return null;
  const t = bruto.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/creat(e)?(\.?\s*mtt)?/g, ' ').replace(/[^a-z]+/g, ' ').trim().split(' ')[0] ?? '';
  const id = t === 'juan' ? 'ruan' : t;
  return id in USUARIOS ? id : null;
}

function hashesUsuarios(): Record<string, string> | null {
  const bruto = (process.env.EDITOR_USUARIOS_HASH ?? '').trim();
  if (!bruto) return null;
  try {
    const d = JSON.parse(bruto) as Record<string, unknown>;
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(d)) if (k in USUARIOS && typeof v === 'string') out[k] = v;
    return Object.keys(out).length ? out : null;
  } catch {
    return null;
  }
}

export function configuracaoPronta(): { ok: boolean; falta: string[] } {
  const falta: string[] = [];
  if (!lerHash() && !hashesUsuarios()) falta.push('EDITOR_SENHA_HASH');
  if ((process.env.EDITOR_SEGREDO_SESSAO ?? '').length < 32) falta.push('EDITOR_SEGREDO_SESSAO (32+ caracteres)');
  return { ok: falta.length === 0, falta };
}

function lerHash(bruto = (process.env.EDITOR_SENHA_HASH ?? '').trim()) {
  const p = bruto.split(':');
  if (p.length !== 6 || p[0] !== 'scrypt') return null;
  const [N, r, pp] = p.slice(1, 4).map(Number);
  if (![N, r, pp].every(Number.isInteger)) return null;
  return { N, r, p: pp, sal: Buffer.from(p[4], 'base64'), hash: Buffer.from(p[5], 'base64') };
}

export async function gerarHash(senha: string): Promise<string> {
  const N = 32768, r = 8, p = 1;
  const sal = randomBytes(16);
  const k = await scrypt(senha, sal, 32, { N, r, p, maxmem: 64 * 1024 * 1024 });
  return ['scrypt', N, r, p, sal.toString('base64'), k.toString('base64')].join(':');
}

/** Login por nome: devolve o id do usuário ou null. Com EDITOR_USUARIOS_HASH, cada um com a sua senha; sem ele, a senha
 *  única antiga vale para o Marcos. */
export async function conferirLogin(usuario: unknown, senha: string): Promise<string | null> {
  const lista = hashesUsuarios();
  if (!lista) return (await conferirSenha(senha)) ? 'marcos' : null;
  const id = normalizarUsuario(usuario);
  const h = id ? lerHash(lista[id]) : null;
  if (!id || !h || typeof senha !== 'string' || !senha || senha.length > 256) return null;
  const k = await scrypt(senha, h.sal, h.hash.length, { N: h.N, r: h.r, p: h.p, maxmem: 256 * 1024 * 1024 });
  return k.length === h.hash.length && timingSafeEqual(k, h.hash) ? id : null;
}

export async function conferirSenha(senha: string): Promise<boolean> {
  const h = lerHash();
  if (!h || typeof senha !== 'string' || senha.length === 0 || senha.length > 256) return false;
  const k = await scrypt(senha, h.sal, h.hash.length, { N: h.N, r: h.r, p: h.p, maxmem: 256 * 1024 * 1024 });
  return k.length === h.hash.length && timingSafeEqual(k, h.hash);
}

function segredo(): string {
  const s = process.env.EDITOR_SEGREDO_SESSAO ?? '';
  if (s.length < 32) throw new Error('EDITOR_SEGREDO_SESSAO ausente ou curto (mínimo 32 caracteres)');
  return s;
}

function assinar(corpo: string): string {
  return createHmac('sha256', segredo()).update(corpo).digest('base64url');
}

export function criarToken(agora = Date.now(), usuario = 'marcos'): { valor: string; maxAge: number } {
  const u = usuario in USUARIOS ? usuario : 'marcos';
  const corpo = `v2.${Math.floor(agora / 1000) + DURACAO_S}.${randomBytes(9).toString('base64url')}.${u}`;
  return { valor: `${corpo}.${assinar(corpo)}`, maxAge: DURACAO_S };
}

export function tokenValido(valor: string | undefined | null, agora = Date.now()): boolean {
  return usuarioDoToken(valor, agora) !== null;
}

/** Quem está na sessão: "marcos" | "ruan" | "xande", ou null se o cookie não vale. Token v1 (antes de 03/12) = Marcos. */
export function usuarioDoToken(valor: string | undefined | null, agora = Date.now()): string | null {
  if (!valor || valor.length > 200) return null;
  const i = valor.lastIndexOf('.');
  if (i < 0) return null;
  const corpo = valor.slice(0, i);
  const assinatura = Buffer.from(valor.slice(i + 1));
  const [versao, expira, , quem] = corpo.split('.');
  if (!(versao === 'v1' || versao === 'v2') || !/^\d+$/.test(expira ?? '')) return null;
  const usuario = versao === 'v1' ? 'marcos' : quem;
  if (!usuario || !(usuario in USUARIOS)) return null;
  let esperado: Buffer;
  try {
    esperado = Buffer.from(assinar(corpo));
  } catch {
    return null;
  }
  if (assinatura.length !== esperado.length || !timingSafeEqual(assinatura, esperado)) return null;
  return Number(expira) * 1000 > agora ? usuario : null;
}

/** Usuário da sessão em Server Components (null sem sessão). */
export async function usuarioAtual(): Promise<string | null> {
  const c = await cookies();
  return usuarioDoToken(c.get(COOKIE)?.value);
}

/** Para Server Components e rotas: há sessão válida no cookie? */
export async function temSessao(): Promise<boolean> {
  const c = await cookies();
  return tokenValido(c.get(COOKIE)?.value);
}

/** Página que exige senha: sem sessão, vai a /entrar e volta para `volta` depois da senha (o endereço aberto direto, num
 *  link antigo ou depois de a sessão vencer). `volta` é sempre um caminho do próprio site, montado pelo código. */
export async function exigirSessao(volta: string): Promise<void> {
  if (!(await temSessao())) redirect(`/entrar?volta=${encodeURIComponent(volta)}`);
}

/** Para rotas que recebem Request diretamente (tus, proxy). */
export function sessaoDaRequisicao(req: Request): boolean {
  return usuarioDaRequisicao(req) !== null;
}

export function usuarioDaRequisicao(req: Request): string | null {
  const bruto = req.headers.get('cookie') ?? '';
  for (const parte of bruto.split(';')) {
    const [k, ...v] = parte.trim().split('=');
    if (k === COOKIE) return usuarioDoToken(decodeURIComponent(v.join('=')));
  }
  return null;
}

/** Cookie seguro só quando a página chegou por HTTPS (atrás do proxy de produção). */
export async function cookieSeguro(): Promise<boolean> {
  const h = await headers();
  return (h.get('x-forwarded-proto') ?? '').split(',')[0].trim() === 'https';
}

/** Bloqueia POST vindo de outro site (além do SameSite=Lax do cookie). */
export function mesmaOrigem(req: Request): boolean {
  const origem = req.headers.get('origin');
  if (!origem) return true; // navegadores mandam Origin em POST; ferramentas de linha de comando não têm cookie de sessão
  const host = (req.headers.get('x-forwarded-host') ?? req.headers.get('host') ?? '').split(',')[0].trim();
  try {
    return new URL(origem).host === host;
  } catch {
    return false;
  }
}

// IP para os limites de tentativa. O PRIMEIRO valor do X-Forwarded-For é do cliente (ele escolhe o que quiser):
// girando o cabeçalho, o limite virava infinito. Vale o que o proxy de produção põe: x-real-ip, ou o ÚLTIMO salto
// do X-Forwarded-For (quem acrescentou foi o nosso proxy).
export function ipDe(req: { headers: Headers }): string {
  const real = (req.headers.get('x-real-ip') ?? '').trim();
  if (real) return real;
  const saltos = (req.headers.get('x-forwarded-for') ?? '').split(',').map((s) => s.trim()).filter(Boolean);
  return saltos.at(-1) || 'local';
}

// Tentativas de senha por IP (memória do processo): 8 a cada 10 min.
const tentativas = new Map<string, number[]>();
export function podeTentar(ip: string, limite = 8, agora = Date.now()): boolean {
  const janela = 10 * 60 * 1000;
  const lista = (tentativas.get(ip) ?? []).filter((t) => agora - t < janela);
  tentativas.set(ip, lista);
  if (tentativas.size > 5000) { const g = tentativas.get('*todas*'); tentativas.clear(); if (g) tentativas.set('*todas*', g); }
  return lista.length < limite;
}
export function registrarTentativa(ip: string, agora = Date.now()) {
  tentativas.set(ip, [...(tentativas.get(ip) ?? []), agora]);
}
export function limparTentativas(ip: string) {
  tentativas.delete(ip);
}
