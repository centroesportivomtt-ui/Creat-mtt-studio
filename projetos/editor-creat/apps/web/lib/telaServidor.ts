// Qual tela esta página desenha (só no servidor): o endereço manda (`?tela=`), depois a preferência do aparelho (cookie ec_tela).
import { cookies } from 'next/headers';
import type { Viewport } from 'next';
import { COOKIE_TELA, telaDoAparelho, telaPedida, type ChaveDaTela } from './telaNova';

export type Busca = Promise<Record<string, string | string[] | undefined>>;

/** `pedida`: o que gravar no aparelho (null = nada). `tela`: o que desenhar. `chave`: o pedaço do endereço que atravessa a senha. */
export async function escolherTela(busca: Busca): Promise<{ pedida: ChaveDaTela | null; tela: ChaveDaTela | 'envio'; chave: string }> {
  const { tela } = await busca;
  if (tela === 'envio') return { pedida: null, tela: 'envio', chave: '?tela=envio' };
  const pedida = telaPedida(tela);
  return { pedida, tela: pedida ?? telaDoAparelho((await cookies()).get(COOKIE_TELA)?.value), chave: pedida ? `?tela=${pedida}` : '' };
}

/** Nas telas do lápis o teclado encolhe a página (o campo e o botão continuam à vista). Nas outras, nada muda. */
export const janelaDaTela = async (busca: Busca): Promise<Viewport> => ((await escolherTela(busca)).tela === 'lapis' ? { interactiveWidget: 'resizes-content' } : {});
