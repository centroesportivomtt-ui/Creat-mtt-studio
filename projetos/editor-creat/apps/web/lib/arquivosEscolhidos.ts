// Os vídeos escolhidos no botão «Novo filme» (tela Filmes) atravessam para a tela Pedir por aqui: o arquivo do celular só existe na
// memória da página, e a troca de tela dentro do site não recarrega nada. Recarregou no meio: a tela Pedir abre vazia e pede de novo.
let escolhidos: File[] = [];

export function guardarEscolhidos(l: File[]): void { escolhidos = l; }
/** devolve e esvazia: cada escolha entra num filme só */
export function pegarEscolhidos(): File[] { const l = escolhidos; escolhidos = []; return l; }

// O primeiro quadro de cada vídeo, tirado da miniatura de Pedir: enquanto o editor ainda não abriu o material, a tela Editando mostra
// o vídeo dele, e não um quadro preto. Só na memória da página; a chave é o nome com o tamanho, os mesmos que o editor registra.
const quadros = new Map<string, string>();
const MAX_QUADROS = 12;
const LADO = [270, 480];
export function guardarQuadro(f: File, v: HTMLVideoElement): void {
  const k = `${f.name}|${f.size}`;
  if (quadros.has(k) || quadros.size >= MAX_QUADROS || !v.videoWidth) return;
  try {
    const c = document.createElement('canvas'), [w, h] = LADO, z = Math.max(w / v.videoWidth, h / v.videoHeight);
    c.width = w; c.height = h;
    c.getContext('2d')!.drawImage(v, (w - v.videoWidth * z) / 2, (h - v.videoHeight * z) / 2, v.videoWidth * z, v.videoHeight * z);
    quadros.set(k, c.toDataURL('image/jpeg', 0.78));
  } catch { /* o celular não deixou desenhar: a tela espera o quadro do editor */ }
}
export const quadroDoAparelho = (nome: string, bytes?: number | null): string | null => quadros.get(`${nome}|${bytes}`) ?? null;
