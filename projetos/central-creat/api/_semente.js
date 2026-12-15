// Dados iniciais da Central (gravados uma vez, no armazenamento privado). A equipe edita tudo dentro do app.
// Os 4 clientes fixos e os modelos de checklist são pontos de partida: ajustem com o dia a dia real.
"use strict";
const crypto = require("crypto");
const id = () => crypto.randomBytes(5).toString("hex");

function dia(deslocar) {
  const d = new Date(Date.now() - 3 * 3600 * 1000 + deslocar * 86400000); // horário da Bahia
  return d.toISOString().slice(0, 10);
}
const item = (texto, area, obrigatorio) => ({ id: id(), texto, area, resp: "", prazo: "", obrigatorio: !!obrigatorio, feito: false, feitoPor: "", feitoEm: "", nota: "" });

function lista(clienteId, titulo, tipo, data, itens, obs) {
  return { id: id(), clienteId, titulo, tipo, data, hora: "", local: "", obs: obs || "Modelo inicial montado pela Central. Ajustem os itens ao que a equipe faz de verdade.", status: "aberta", criada: new Date().toISOString(), por: "Central", montadoPor: "nimbus", itens };
}
const mk = (arr) => arr.map((a) => item(a[0], a[1], a[2]));

function semente() {
  const clientes = [
    { id: "kal", nome: "Super Kal", tipo: "fixo", cor: "#ff7a1a", logo: "" },
    { id: "drako", nome: "Elite Drako Gym", tipo: "fixo", cor: "#e11d48", logo: "" },
    { id: "mtt", nome: "creat.MTT", tipo: "fixo", cor: "#7c8cff", logo: "" },
    { id: "ctmtt", nome: "CTMTT", tipo: "fixo", cor: "#10b981", logo: "" },
  ];
  const listas = [
    lista("kal", "Rotina da semana", "rotina", dia(0), mk([
      ["Alinhar a pauta da semana com o responsável do cliente", "planejamento", true],
      ["Conferir o que foi publicado e o que está agendado", "conteúdo", true],
      ["Registrar fotos e vídeos do dia", "captação", false],
      ["Conferir anúncios no ar: verba, público e resultado", "tráfego", true],
      ["Responder pendências e mensagens do cliente", "atendimento", false],
      ["Enviar o resumo da semana ao cliente", "entrega", true],
    ])),
    lista("drako", "Visita de conferência", "visita", dia(1), mk([
      ["Confirmar horário e responsável pela visita", "planejamento", true],
      ["Levar equipamento carregado (câmera, microfone, luz, cartões)", "captação", true],
      ["Conferir identidade visual e ambiente antes de gravar", "captação", false],
      ["Gravar os takes combinados na pauta", "captação", true],
      ["Anotar demandas e pedidos do cliente na hora", "atendimento", true],
      ["Subir o bruto para o Dropbox no mesmo dia", "pós", true],
      ["Combinar a data da próxima visita", "atendimento", false],
    ])),
    lista("mtt", "Operação interna da semana", "rotina", dia(3), mk([
      ["Revisar a fila de propostas recebidas", "comercial", true],
      ["Conferir a Central: checklists vencidos e sem responsável", "operação", true],
      ["Atualizar o que melhorar em cada produto", "produto", false],
      ["Fechar os vídeos em edição e entregar no Dropbox", "entrega", true],
    ]), "Rotina da própria creat.MTT."),
    lista("ctmtt", "Conferência de anúncios e conta", "rotina", dia(2), mk([
      ["Conferir cobrança e forma de pagamento da conta de anúncios", "tráfego", true],
      ["Ver o que está no ar e o que foi reprovado", "tráfego", true],
      ["Pausar o que gasta sem retorno", "tráfego", false],
      ["Registrar o resultado da semana no diário", "relatório", false],
    ])),
  ];

  const P = (idp, nome, estado, resumo, preco, url, melhorias) => ({
    id: idp, nome, estado, resumo, preco, url: url || "",
    melhorias: melhorias.map((t) => ({ id: id(), texto: t, feito: false })),
  });
  const produtos = [
    P("propostas", "Propostas", "no ar",
      "Quiz em que o cliente vê a equipe montar a proposta ao vivo e recebe uma faixa de investimento. Seis caminhos: gestão mensal, vídeo, vídeo com IA, evento, site e orientação.",
      "Gestão mensal a partir de R$ 1.500 · avulsos a partir de R$ 300 · site rápido R$ 497", "https://proposta.creatmtt.com.br",
      ["Aprovar ou ajustar os valores-base de vídeo, vídeo com IA e evento (hoje são hipótese)", "Atualizar o README do projeto e tirar dele telefone e identificadores de conta, porque o repositório é público", "Confirmar qual aviso de nova proposta está ativo (ntfy, Meta ou CallMeBot)", "Pôr o link na bio do Instagram e medir quantas propostas chegam"]),
    P("checklists", "Checklists Create", "no ar",
      "Esta Central: checklists por cliente, evento e visita, com acesso da equipe e agentes que montam e conferem as listas.",
      "Uso interno", "",
      ["Enviar os logos oficiais dos 4 clientes fixos para trocar as iniciais", "Revisar com a equipe o modelo de checklist de cada cliente fixo", "Decidir se os agentes passam a usar IA de verdade (exige chave de API e o seu pode, tem custo)", "Cadastrar cada pessoa da equipe com o código próprio"]),
    P("porta-aberta", "Porta Aberta", "pronto",
      "Site pronto para negócio local (barbearia, salão, academia): prévia pelo nome do negócio, pedido por WhatsApp, pagamento por Pix e produção pelos agentes.",
      "Abertura R$ 497 · Aberto R$ 147/mês · Vitrine R$ 297/mês", "",
      ["URGENTE: o endereço principal respondeu 'indisponível' (erro 402 do Base44) em 15/12. Conferir cobrança e plano do Base44", "Provar o caminho de pagamento por Pix de ponta a ponta (nunca foi provado)", "Anúncios pararam por falha de cobrança em novembro: religar só depois da conferência no ar", "Termos e privacidade seguem sem revisão jurídica", "docs/CLIQUES-DO-DONO.md está parado em 11/11"]),
    P("loja", "Loja de kits", "pronto",
      "Três produtos pagos e uma versão grátis: agência de 15 agentes (R$ 47), Kit Toon 3D (R$ 39), site de barbearia com WhatsApp (R$ 67) e o Lite grátis.",
      "R$ 39 a R$ 67 por kit", "",
      ["Não pode ser publicada ainda: sobram marcadores a preencher (titular, e-mail de suporte, links de pagamento, política de reembolso)", "Revisor e segurança nunca rodaram sobre o empacotador e os zips", "Decidir se a loja de kits combina com a tese do Porta Aberta (a skill consciência manda separar)", "Os links do CHECKLIST apontam para a Base44; definir onde o produto deve morar"]),
    P("barbearia", "Barbearia (demonstração)", "pronto",
      "Página de barbearia fictícia com agendamento que abre o WhatsApp com a mensagem pronta. Vitrine e base do kit de R$ 67.",
      "Faz parte da Loja", "",
      ["Trocar endereço e Instagram do config.js por dados claramente fictícios", "Tirar o comentário de QA e o relatório que iriam no zip do comprador", "Publicar um endereço de demonstração"]),
    P("agencia", "Agência de agentes", "no ar",
      "A equipe fixa de agentes do Claude Code com fluxo, skills e ganchos. É o motor interno e também o produto principal da Loja.",
      "Interno · kit a R$ 47", "",
      ["A contagem não bate: o README diz 15, a pasta tem 21 arquivos (15 mais Vento, Funil, Balcão e 3 papéis internos)", "As rotinas de segunda e quinta aparentam ter parado (últimos registros em 23 e 26/11): confirmar o agendamento", "O texto de venda do kit não acompanha o que a agência faz hoje"]),
    P("edicao", "Edição de vídeo creat.MTT", "no ar",
      "Processo de edição do bruto à entrega no Dropbox, com legenda no meio, limpeza de voz, música com ducking e portões de qualidade.",
      "Reels editado R$ 300 · com gravação da equipe R$ 650 · gestão R$ 1.500/mês", "",
      ["Provar uma entrega sem reprovação do dono depois dos portões novos", "O SKILL.md aponta o ingerir.py para outra pasta que não é este repositório", "Preencher a biblioteca de formatos de referência"]),
    P("sede", "Sede ao vivo", "pronto",
      "Painel que mostra os agentes trabalhando. É o diferencial do Porta Aberta, hoje em modo demonstração.",
      "Parte do Porta Aberta", "",
      ["A publicação ao vivo não existe: hoje é demonstração"]),
    P("impulso", "Impulso do Bairro", "ideia", "Plano mensal de presença local mais forte, previsto para a fase 3 da estratégia.", "Previsto R$ 397/mês", "", ["Só existe no papel: validar com clientes antes de construir"]),
    P("ritual", "Ritual Sob Medida", "ideia", "Entrega única personalizada de abertura, prevista na estratégia.", "Previsto R$ 697", "", ["Só existe no papel: validar com clientes antes de construir"]),
  ];
  return { rev: 1, clientes, listas, produtos, log: [{ t: new Date().toISOString(), por: "Central", txt: "Central criada com os 4 clientes fixos e o retrato dos produtos (15/12/2026)." }] };
}
module.exports = { semente };
