'use client';
// O projeto nas telas do lápis: ouve o motor e troca de tela sozinho quando o estado muda. Uma tela por estado:
//   recebendo → Pedir · trabalhando, conferindo → Editando · pronta, aprovado, entregue → Filme · precisa, parou, esperando → Parada
// Parada com filme pronto oferece "Ver o filme pronto": o Filme abre por cima, e o voltar do celular traz a Parada de volta.
import { useEffect, useState } from 'react';
import AtualizaLista from '@/componentes/AtualizaLista';
import { useCamada } from '@/lib/camada';
import type { Projeto as TProjeto } from '@/lib/estados';
import { useProjetoVivo } from '@/lib/useProjetoVivo';
import Casca from './Casca';
import Editando from './Editando';
import Filme from './Filme';
import Icone from './Icone';
import Link from 'next/link';
import Parada from './Parada';
import Pedir from './Pedir';

export default function ProjetoLapis({ inicial, parteMB, usuario }: { inicial: TProjeto; parteMB: number; usuario?: string }) {
  const vivo = useProjetoVivo(inicial);
  const { tela, versao } = vivo.et;
  const parada = tela === 'precisa' || tela === 'parou' || tela === 'esperando';
  const [vendo, setVendo] = useState(false);
  useEffect(() => { if (!parada) setVendo(false); }, [parada]);
  const porCima = parada && vendo && Boolean(versao?.video);
  useCamada(porCima, () => setVendo(false));

  // «recebendo» também é a sobra do estado: filme entregue que perdeu o vídeo não volta a ser pedido, e a tela Filme diz o que houve
  if (tela === 'recebendo' && vivo.p.estado !== 'entregue') return <Pedir inicial={vivo.p} parteMB={parteMB} usuario={usuario} />;
  if (tela === 'trabalhando' || tela === 'conferindo') return <Editando vivo={vivo} usuario={usuario} />;
  if (parada && !porCima) return <Parada vivo={vivo} aoVerFilme={versao?.video ? () => setVendo(true) : undefined} />;
  return <Filme vivo={vivo} usuario={usuario} />;
}

/** O projeto não abriu (servidor reiniciando ou sem rede): tenta de novo sozinho, a cada 6 s. */
export function SemResposta() {
  return (
    <Casca tela="pedir">
      <AtualizaLista aCada={6} />
      <div className="lp-topo"><Link className="lp-leve" href="/projetos"><Icone nome="volta" />Filmes</Link></div>
      <div className="lp-rolo" style={{ padding: '24px 16px' }} role="alert">
        <h1 className="lp-titulo">Não consegui abrir este filme.</h1>
        <p style={{ marginTop: 8 }}>Tentando de novo sozinho.</p>
      </div>
    </Casca>
  );
}
