// Selo do estado único (editando · precisa de você · pronta · aprovado · parou): mono 13 em caixa alta, com uma forma além
// da cor (ponto, mão, check, quadrado), para quem não distingue cor. Mesmo selo no início, no projeto e nas gavetas.
// Uso: <SeloEstado estado={estadoDoProjeto(p)} />  ou  <SeloEstado estado="pronta" texto="PRONTA" />
import { Check, Hand } from 'lucide-react';
import { NOME_DA_CHAVE, SELO_DA_CHAVE, type ChaveEstado, type EstadoUnico } from '@/lib/estadoUnico';

type Props = {
  estado: EstadoUnico | ChaveEstado;
  /** troca o texto do selo (ex.: "SEGURADA 17/21" na gaveta Versões); o leitor de tela ouve o mesmo texto */
  texto?: string;
  teste?: string;
  className?: string;
};

export default function SeloEstado({ estado, texto, teste, className }: Props) {
  const chave: ChaveEstado = typeof estado === 'string' ? estado : estado.chave;
  const vivo = typeof estado === 'string' ? false : estado.vivo;
  const rotulo = texto ?? (typeof estado === 'string' ? SELO_DA_CHAVE[chave] : estado.selo);
  return (
    <span className={`selo selo--${chave}${className ? ` ${className}` : ''}`} data-chave={chave} data-vivo={vivo || undefined} data-teste={teste}
      title={texto ? NOME_DA_CHAVE[chave] : undefined}>
      {chave === 'precisa' ? <Hand className="selo__icone" aria-hidden="true" strokeWidth={2} />
        : chave === 'aprovado' ? <Check className="selo__icone" aria-hidden="true" strokeWidth={2.5} />
        : <span className="selo__forma" aria-hidden="true" />}
      {rotulo}
    </span>
  );
}
