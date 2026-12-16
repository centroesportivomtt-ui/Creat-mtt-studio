// Proposta creat.MTT: quiz por toque, equipe reagindo ao vivo, estimativa com piso de R$ 1.500 e envio à creat.MTT.
(function () {
  "use strict";
  const CONFIG = {
    base44App: "6b108bad9b6befd9f2fb0f35",
    base44Api: "https://app.base44.com/api/apps/6b108bad9b6befd9f2fb0f35/entities/PedidoProposta",
    whatsappMarcos: "5575981151202",
    versaoLgpd: "v3-2026-12-03",
  };
  // Texto exato do consentimento (vai junto com cada resposta gravada). Mudou o texto, sobe a versão.
  const TEXTO_LGPD = "Autorizo a creat.MTT a guardar estas respostas para preparar a minha proposta e falar comigo pelo WhatsApp que informei. " +
    "Os dados ficam guardados por até 12 meses em serviços que a creat.MTT contrata para hospedar o app e as respostas (Vercel, Base44 e o aviso interno ntfy, com servidores fora do Brasil), " +
    "não são vendidos nem usados para outra finalidade. Posso pedir para ver, corrigir ou apagar meus dados a qualquer momento pelo WhatsApp (75) 98115-1202.";
  const P = window.PRECOS;
  const $ = (s, el = document) => el.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const reais = (v) => "R$\u00a0" + Number(v).toLocaleString("pt-BR");
  const espera = (ms) => new Promise((r) => setTimeout(r, ms));
  const reduzido = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---------------- a equipe ----------------
  const EQUIPE = [
    { id: "nimbus", nome: "Nimbus", cargo: "direção", cor: "#7c8cff", ini: "N" },
    { id: "faisca", nome: "Faísca", cargo: "criação", cor: "#ff5a3c", ini: "F" },
    { id: "verbo",  nome: "Verbo",  cargo: "roteiro", cor: "#e9a400", ini: "V" },
    { id: "paleta", nome: "Paleta", cargo: "arte",    cor: "#b45cff", ini: "P" },
    { id: "orbita", nome: "Órbita", cargo: "edição",  cor: "#17b5a5", ini: "Ó" },
    { id: "eco",    nome: "Eco",    cargo: "som",     cor: "#3d9bff", ini: "E" },
    { id: "balcao", nome: "Balcão", cargo: "atendimento", cor: "#ff4d6d", ini: "B" },
  ];
  const ag = (id) => EQUIPE.find((a) => a.id === id);

  // ---------------- conteúdo ----------------
  const RAMOS = [
    { v: "alimentos", ico: "🍪", t: "Alimentos e bebidas", s: "Fábrica, padaria, doces, biscoitos, bebidas" },
    { v: "industria", ico: "🏭", t: "Indústria e fábrica", s: "Produção, distribuição, atacado" },
    { v: "restaurante", ico: "🍔", t: "Restaurante e delivery", s: "Lanchonete, pizzaria, açaí, marmita" },
    { v: "academia", ico: "💪", t: "Academia e saúde", s: "Academia, estúdio, clínica, nutrição" },
    { v: "loja", ico: "🛍️", t: "Loja e varejo", s: "Moda, mercado, utilidades, calçados" },
    { v: "beleza", ico: "💈", t: "Beleza e estética", s: "Salão, barbearia, estética, unhas" },
    { v: "servicos", ico: "🧰", t: "Serviços", s: "Oficina, construção, escritório, eventos" },
    { v: "outro", ico: "✨", t: "Outro ramo", s: "A gente adapta ao seu negócio" },
  ];
  const REACAO_RAMO = {
    alimentos: "Comida se vende pelo olho, e revendedor compra prova de que o produto sai. Já estou vendo o forno abrindo e o pacote fechando em câmera lenta.",
    industria: "Linha de produção é cinema: máquina, ritmo e gente de verdade. E é a prova que o revendedor quer ver antes de comprar.",
    restaurante: "Fumaça subindo, queijo puxando e o som da chapa. Vamos dar fome em quem está rolando a tela.",
    academia: "Academia se vende por energia: luz dura, suor de verdade e legenda no meio da tela.",
    loja: "Loja cheia no vídeo dá vontade de entrar. Vamos mostrar o movimento real da casa.",
    beleza: "Antes e depois tem que ter suspense até o último segundo. Deixa comigo.",
    servicos: "Serviço se vende por confiança: bastidor real e o rosto de quem faz.",
    outro: "Gosto de ramo diferente: dá para fazer o que ninguém no seu nicho fez ainda.",
  };
  const IDEIAS = {
    alimentos: ["Do forno ao pacote: a massa crua virando produto embalado em 15 segundos, com o som crocante lá na frente.",
      "Quem faz: o rosto da equipe da produção e a receita que não muda há anos.",
      "A primeira mordida de quem compra, em câmera lenta, com a reação real."],
    industria: ["A máquina como protagonista: um plano de cada etapa, cortado no ritmo da música.",
      "Bastidor do turno: quem faz acontecer, com nome e função na tela.",
      "Do pedido à entrega: o caminhão saindo cheio para a próxima cidade."],
    restaurante: ["O prato mais pedido montado em 10 segundos.", "Chapa, fumaça e som: o vídeo que dá fome às 11h da manhã.", "O dono contando por que a receita é assim."],
    academia: ["Transformação real de um aluno, com a autorização dele.", "Um treino de 20 segundos que qualquer pessoa quer tentar.", "O horário de pico com a casa cheia."],
    loja: ["Chegou novidade: a peça saindo da caixa.", "Monte o kit em 15 segundos.", "Casa cheia: o movimento real da loja num sábado."],
    beleza: ["Antes e depois com suspense até o último segundo.", "O ritual do atendimento, do café ao espelho.", "O erro comum que a cliente comete em casa, e o jeito certo."],
    servicos: ["O serviço do começo ao fim, em 20 segundos.", "A pergunta que todo cliente faz, respondida sem enrolação.", "O cliente contando o resultado com as próprias palavras."],
  };
  IDEIAS.outro = IDEIAS.servicos;

  const OBJETIVOS = [
    { v: "vender", ico: "💰", t: "Vender mais", s: "Mais pedidos, encomendas e clientes chamando" },
    { v: "revenda", ico: "🚚", t: "Conquistar revendedores e atacado", s: "Mercados, lojas e distribuidores querendo o seu produto" },
    { v: "marca", ico: "📣", t: "Ser lembrado na região", s: "Virar referência na cidade e nas vizinhas" },
    { v: "lancar", ico: "🚀", t: "Lançar produto ou unidade", s: "Fazer barulho numa novidade" },
    { v: "equipe", ico: "🤝", t: "Atrair gente boa para trabalhar", s: "Mostrar a empresa por dentro" },
  ];
  const REACAO_OBJ = {
    vender: ["verbo", "Então todo roteiro termina num próximo passo claro: chamar no WhatsApp ou fazer o pedido."],
    revenda: ["verbo", "Revendedor compra prova de que o produto sai. Vamos mostrar volume, produção e prateleira girando."],
    marca: ["faisca", "Lembrança vem de assinatura: a mesma cara, o mesmo som e a mesma cor em todo vídeo."],
    lancar: ["faisca", "Lançamento pede contagem regressiva e bastidor. Já tenho três ganchos aqui."],
    equipe: ["verbo", "Gente boa quer ver onde vai trabalhar. Bastidor sincero atrai mais que anúncio de vaga."],
  };
  const VISOES = [
    { v: "comecar", ico: "🌱", t: "Sei que preciso, mas ainda não uso direito", s: "O digital ainda não traz cliente para nós" },
    { v: "sem_estrategia", ico: "🎯", t: "Já uso, mas sem estratégia", s: "Posto quando dá, sem plano e sem medir" },
    { v: "canal_venda", ico: "💰", t: "Quero que seja um canal de venda", s: "Pedido, encomenda e revendedor chegando pelo digital" },
    { v: "outras_cidades", ico: "🗺️", t: "Quero chegar em outras cidades", s: "Ser conhecido além da região" },
    { v: "marca_forte", ico: "👑", t: "Quero virar a referência do meu ramo", s: "Ser lembrado primeiro quando pensam no produto" },
  ];
  const REACAO_VISAO = {
    comecar: ["nimbus", "Começar certo vale mais que começar rápido. A gente monta a base e o ritmo para vocês."],
    sem_estrategia: ["verbo", "Sem plano, o post vira sorte. Cada mês terá tema, gancho e meta para medir."],
    canal_venda: ["verbo", "Então cada vídeo termina num próximo passo: pedir, encomendar, chamar no WhatsApp."],
    outras_cidades: ["eco", "Vídeo viaja sozinho. Com tráfego pago, chega em cidade que vocês nunca visitaram."],
    marca_forte: ["paleta", "Referência tem assinatura: a mesma cara, a mesma cor e o mesmo som em todo vídeo."],
  };
  const DORES = [
    { v: "tempo", ico: "⏳", t: "Não tenho tempo de gravar e postar" },
    { v: "amador", ico: "📱", t: "Os vídeos parecem amadores" },
    { v: "nao_vende", ico: "📉", t: "Posto, mas não vira venda" },
    { v: "ideia", ico: "💭", t: "Não sei o que gravar" },
    { v: "constancia", ico: "🔁", t: "Começo e paro, sem constância" },
    { v: "longe", ico: "🗺️", t: "Quem é de fora não me conhece" },
  ];
  const REACAO_DOR = {
    tempo: ["nimbus", "Seu tempo fica para aprovar pelo celular. Gravar, editar e postar é com a gente."],
    amador: ["orbita", "Amador nunca mais: cor tratada, legenda animada, som desenhado e logo animada em cada vídeo."],
    nao_vende: ["verbo", "Vídeo bonito que não vende é enfeite. Cada Reel nasce com um gancho e um pedido no final."],
    ideia: ["faisca", "Ideia é o que não falta aqui. Você recebe o calendário do mês pronto para aprovar."],
    constancia: ["nimbus", "Constância vira contrato: o mês fica planejado e entregue, faça chuva ou faça sol."],
    longe: ["eco", "Vídeo bom viaja. A sua marca chega em cidade que você nunca visitou."],
  };
  const MOMENTOS = [
    { v: "comecando", ico: "🌱", t: "Começando agora", s: "Quero fazer do jeito certo desde o início" },
    { v: "crescendo", ico: "📈", t: "Crescendo", s: "Já vendo bem e quero acelerar" },
    { v: "estabelecido", ico: "🏆", t: "Já sou referência", s: "Quero escalar e ir para outras cidades" },
    { v: "virada", ico: "🔄", t: "Mudando a marca", s: "Novo nome, nova fase ou novo público" },
  ];
  const REELS = [
    { v: 4, ico: "🎬", t: "4 Reels por mês", s: "Um por semana: presença constante" },
    { v: 8, ico: "🎬🎬", t: "8 Reels por mês", s: "Dois por semana: o perfil sempre vivo" },
    { v: 12, ico: "🔥", t: "12 Reels por mês", s: "Três por semana: para crescer rápido" },
    { v: 16, ico: "🚀", t: "16 ou mais", s: "Para dominar o seu nicho na região" },
    { v: "indica", ico: "🤝", t: "Não sei, me indiquem", s: "A equipe recomenda a partir do que você já respondeu" },
  ];
  // indicação: quem quer vender ou chegar no revendedor precisa de frequência (2 por semana); o resto começa com 1 por semana
  const recomendarReels = () => (["vender", "revenda"].includes(r.objetivo) || r.momento === "estabelecido" ? 8 : 4);
  const CAPTACOES = [
    { v: "imersao", ico: "🎥", t: "Imersão creat", s: "A equipe vai até a empresa e grava o mês em um ou dois dias, sem parar a produção" },
    { v: "misto", ico: "🔀", t: "Misto", s: "Uma imersão por trimestre e o resto vocês gravam com a nossa direção" },
    { v: "cliente", ico: "📲", t: "Vocês gravam, a creat edita", s: "Vocês recebem roteiro e direção de cada vídeo; a edição é nossa" },
  ];
  const EXTRAS_OP = [
    { v: "gestao", ico: "🗓️", t: "Gestão do perfil", s: "Posts, stories, legendas e agenda do mês" },
    { v: "trafego", ico: "🎯", t: "Tráfego pago", s: "Anúncios para quem ainda não te conhece (verba à parte)" },
    { v: "fotos", ico: "📸", t: "Fotos de produto", s: "Para catálogo, cardápio e revendedor" },
    { v: "vinheta", ico: "✍️", t: "Logo animada e vinheta", s: "A assinatura da sua marca no fim de cada vídeo" },
  ];
  const ORCAMENTOS = Object.entries(P.ORCAMENTO).map(([v, o]) => ({ v, t: o.nome, ico: v === "indica" ? "🤔" : "💳" }));
  const ORCAMENTOS_AVULSO = Object.entries(P.ORCAMENTO_AVULSO).map(([v, o]) => ({ v, t: o.nome, ico: v === "indica" ? "🤔" : "💳" }));
  const orcamentos = () => (avulso() ? ORCAMENTOS_AVULSO : ORCAMENTOS);
  const nomeDe = (lista, v) => (lista.find((o) => o.v === v) || {}).t || "";

  const PROJETOS = [
    { v: "mensal", ico: "📅", t: "Gestão mensal da marca", s: "Cronograma do mês, Reels premium, criação, edição e Instagram" },
    { v: "video", ico: "🎞️", t: "Vídeo avulso ou edição", s: "Um Reels, um anúncio, vídeo institucional ou logo animada" },
    { v: "ia", ico: "🤖", t: "Vídeo com inteligência artificial", s: "Comercial, mascote da marca, produto em cenário impossível" },
    { v: "evento", ico: "🎉", t: "Cobertura de evento", s: "Lançamento, inauguração, evento corporativo ou festa" },
    { v: "site", ico: "🌐", t: "Site ou página de vendas", s: "Do cardápio com pedido no WhatsApp à loja virtual" },
    { v: "nao_sei", ico: "💬", t: "Ainda não sei, quero orientação", s: "Conte o seu momento e a equipe indica o caminho" },
  ];
  const REACAO_PROJETO = {
    mensal: ["nimbus", "Presença todo mês é o que faz a marca ser lembrada. Vamos montar o seu ritmo."],
    video: ["orbita", "Uma peça com padrão cinema: cor, legenda animada e som desenhado. Já estou na ilha de edição."],
    ia: ["faisca", "Vídeo com IA é onde a gente faz o impossível parecer filmado. Já estou com ideias."],
    evento: ["eco", "Evento bom merece filme. Vou separar microfones e a trilha do aftermovie."],
    site: ["paleta", "Site com a cara da marca e o botão do WhatsApp no lugar certo. Bora desenhar."],
    nao_sei: ["nimbus", "Perfeito: conta o seu momento que a equipe indica o melhor caminho."],
  };
  const VID_TIPOS = [
    { v: "edicao", ico: "✂️", t: "Reels editado a partir do seu material", s: "Você manda o que gravou; a gente transforma em cinema" },
    { v: "gravado", ico: "🎥", t: "Reels com gravação da equipe", s: "Roteiro, gravação e edição premium" },
    { v: "anuncio", ico: "📣", t: "Anúncio em vídeo", s: "Roteiro de venda e versões para testar no tráfego pago" },
    { v: "institucional", ico: "🏛️", t: "Vídeo institucional", s: "A história da empresa em até 2 minutos" },
    { v: "logo", ico: "✍️", t: "Logo animada ou vinheta", s: "A assinatura da marca para fechar todo vídeo" },
  ];
  const VID_QTDS = [
    { v: 1, ico: "1️⃣", t: "1 vídeo", s: "Para uma necessidade pontual" },
    { v: 3, ico: "3️⃣", t: "Pacote com 3", s: "Preço melhor por vídeo" },
    { v: 5, ico: "5️⃣", t: "Pacote com 5", s: "O melhor preço por vídeo" },
  ];
  const IA_TIPOS = [
    { v: "comercial", ico: "📺", t: "Comercial ou anúncio com IA", s: "Peça de impacto para Reels, anúncio ou TV" },
    { v: "mascote", ico: "🧸", t: "Mascote ou personagem da marca", s: "Criamos o personagem e ele vira a cara dos seus vídeos" },
    { v: "produto", ico: "🪐", t: "Produto em cenário impossível", s: "Seu produto num lugar que nenhuma câmera alcança" },
    { v: "abertura", ico: "✨", t: "Abertura, vinheta ou clipe", s: "Logo animada, abertura de canal, clipe curto" },
  ];
  const IA_DURACOES = [
    { v: "d15", ico: "⚡", t: "Até 15 segundos", s: "Direto ao ponto, ideal para anúncio" },
    { v: "d30", ico: "🎞️", t: "Até 30 segundos", s: "Tempo para contar uma pequena história" },
    { v: "d60", ico: "🎬", t: "Até 60 segundos", s: "Filme completo com começo, meio e fim" },
  ];
  const IA_QTDS = [
    { v: 1, ico: "1️⃣", t: "1 vídeo", s: "Uma peça para testar e brilhar" },
    { v: 3, ico: "3️⃣", t: "Pacote com 3", s: "Mais variedade e preço melhor por vídeo" },
    { v: 5, ico: "5️⃣", t: "Pacote com 5", s: "Campanha completa com o melhor preço por vídeo" },
  ];
  const EV_TIPOS = [
    { v: "lancamento", ico: "🚀", t: "Lançamento ou inauguração", s: "Produto novo, loja nova, unidade nova" },
    { v: "corporativo", ico: "🏢", t: "Evento corporativo ou convenção", s: "Equipe, parceiros, premiação" },
    { v: "feira", ico: "🎪", t: "Feira, congresso ou exposição", s: "Estande, palestras, bastidores" },
    { v: "social", ico: "🎤", t: "Show, festa ou evento social", s: "Energia, público e momentos únicos" },
  ];
  const EV_DURACOES = [
    { v: "ate4", ico: "⏱️", t: "Até 4 horas", s: "Cobertura de um turno" },
    { v: "dia", ico: "☀️", t: "Um dia inteiro", s: "Do começo ao fim do evento" },
    { v: "dias", ico: "📅", t: "Dois dias ou mais", s: "Evento com programação extensa" },
  ];
  const EV_ENTREGAS = [
    { v: "reels_dia", ico: "⚡", t: "Reels editados no mesmo dia", s: "Para postar enquanto o evento acontece" },
    { v: "fotos", ico: "📸", t: "Fotos tratadas do evento", s: "Para redes, imprensa e site" },
    { v: "stories", ico: "📲", t: "Stories ao vivo", s: "A equipe posta durante o evento" },
    { v: "depoimentos", ico: "🎙️", t: "Depoimentos e entrevistas", s: "Convidados e parceiros falando da marca" },
  ];
  const SITE_TIPOS = [
    { v: "rapido", ico: "⚡", t: "Site rápido com a cara da marca", s: "Pronto em horas, para começar a ser encontrado hoje" },
    { v: "landing", ico: "🎯", t: "Página de vendas (landing page)", s: "Uma página focada em fazer o cliente chamar" },
    { v: "catalogo", ico: "📖", t: "Catálogo ou cardápio com pedido no WhatsApp", s: "O cliente escolhe e o pedido chega pronto" },
    { v: "institucional", ico: "🏛️", t: "Site institucional", s: "Quem somos, serviços, prova e contato" },
    { v: "loja", ico: "🛒", t: "Loja virtual", s: "Vender com pagamento online" },
  ];
  const SITE_EXTRAS = [
    { v: "conteudo", ico: "✍️", t: "Textos e fotos feitos pela creat", s: "Você não precisa escrever nem fotografar" },
    { v: "whatsapp", ico: "💬", t: "WhatsApp e agendamento integrados", s: "Botões e pedidos chegando no seu número" },
    { v: "video", ico: "🎬", t: "Vídeo de apresentação na página", s: "O vídeo que vende antes da primeira linha" },
  ];
  const IDEIAS_PROJETO = {
    video: ["Gancho nos 2 primeiros segundos, legenda no meio da tela e o produto como protagonista.", "Bastidor real com cor de cinema: o que ninguém mostra vira o seu diferencial.", "Fechamento com a logo animada e um pedido claro para chamar no WhatsApp."],
    ia: ["Seu produto atravessando um cenário de cinema, impossível de filmar, em 15 segundos.", "Um mascote da marca que apresenta as novidades toda semana.", "A abertura com a sua logo nascendo em 3D, para usar em todo vídeo."],
    evento: ["Aftermovie de 60 segundos com os melhores momentos e a trilha da noite.", "Reels no mesmo dia, para o evento bombar enquanto acontece.", "Bastidores e depoimentos que viram conteúdo para o mês seguinte."],
    site: ["Página que abre com o vídeo da marca e o botão do WhatsApp no primeiro toque.", "Catálogo com foto bonita e pedido montado direto no seu WhatsApp.", "Provas reais (antes e depois, números, clientes) no lugar certo para quem chega de anúncio."],
  };
  const avulso = () => ["video", "ia", "evento", "site"].includes(r.projeto);
  const mensalOuGuia = () => !avulso();

  // ---------------- passos ----------------
  const PARTES = ["Sobre você", "O seu negócio", "O serviço", "Investimento"];
  const PASSOS = [
    { id: "quem", parte: 0, titulo: "Para começar, como podemos te chamar?", ajuda: "A equipe já vai abrir uma pasta com o nome da sua empresa.",
      tipo: "campos", campos: [
        { k: "nome", rot: "Seu nome", ph: "Ex.: Ana", req: true, ac: "given-name" },
        { k: "empresa", rot: "Nome da empresa", ph: "Ex.: Biscoitos da Serra", req: true, ac: "organization" }],
      reage: (r) => ["nimbus", `Prazer, ${r.nome}! Abri a pasta “${r.empresa}” aqui na sala. Equipe, chega mais.`] },
    { id: "projeto", parte: 0, titulo: "O que {empresa} quer construir com a gente?", ajuda: "Escolha o que está mais perto. Dá para combinar outras coisas na conversa.",
      tipo: "um", campo: "projeto", opcoes: PROJETOS, reage: (r) => REACAO_PROJETO[r.projeto] },
    { id: "ramo", parte: 0, titulo: "Qual é o ramo do seu negócio?", tipo: "um", campo: "ramo", opcoes: RAMOS, grade: true,
      livre: { k: "negocio_txt", rot: "Conte em uma frase o que vocês fazem", ph: "Ex.: fábrica de biscoitos caseiros, vendemos para mercados da região" },
      reage: (r) => ["faisca", REACAO_RAMO[r.ramo]] },
    { id: "contato", parte: 0, titulo: "Onde fica a empresa e como falamos com você?", ajuda: "Atendemos de perto mesmo quando a empresa é de outra cidade.",
      tipo: "campos", campos: [
        { k: "cidade", rot: "Cidade e estado", ph: "Ex.: Feira de Santana, BA", req: true, ac: "address-level2" },
        { k: "instagram", rot: "Instagram da empresa", ph: "@suaempresa", nota: "Opcional. Se tiver, a equipe já dá uma olhada.", req: false },
        { k: "whatsapp", rot: "Seu WhatsApp", ph: "(75) 99999-9999", req: true, tel: true, ac: "tel" }],
      reage: (r) => r.instagram ? ["paleta", `Abrindo o ${r.instagram} para estudar as cores e a cara da marca.`] : ["paleta", "Sem Instagram por enquanto? Ótimo: começamos do jeito certo, sem nada para desfazer."] },
    { id: "objetivo", parte: 1, so: ["mensal", "nao_sei"], titulo: "O que você mais quer conquistar com vídeo?", tipo: "um", campo: "objetivo", opcoes: OBJETIVOS,
      reage: (r) => REACAO_OBJ[r.objetivo] },
    { id: "visao", parte: 1, so: ["mensal", "nao_sei", "site"], titulo: "Como você enxerga o digital no crescimento da empresa?", tipo: "um", campo: "visao", opcoes: VISOES,
      livre: { k: "visao_txt", rot: "Onde você quer que a empresa esteja daqui a 1 ano?", ph: "Ex.: vendendo em 3 cidades novas e com o perfil gerando pedidos" },
      reage: (r) => REACAO_VISAO[r.visao] },
    { id: "dor", parte: 1, titulo: "O que mais pesa hoje?", ajuda: "Marque até 3.", tipo: "varios", campo: "dores", max: 3, opcoes: DORES, minimo: 1,
      livre: { k: "dor_txt", rot: "Ou conte com suas palavras", ph: "Ex.: o pessoal vê o produto no mercado e não sabe quem somos" },
      reage: (r) => REACAO_DOR[r.dores[0]] },
    { id: "momento", parte: 1, so: ["mensal", "nao_sei"], titulo: "Em que momento está o seu negócio?", tipo: "um", campo: "momento", opcoes: MOMENTOS,
      reage: (r) => ["nimbus", r.momento === "comecando" ? "Começar com vídeo premium coloca vocês na frente de quem já está no mercado há anos." :
        r.momento === "estabelecido" ? "Quem já é referência precisa de vídeo à altura. É aí que a gente brilha." :
        r.momento === "virada" ? "Mudança de marca pede estreia. Vamos fazer a nova fase parecer filme." : "Hora certa: vídeo bom acelera o que já funciona."] },
    { id: "modos", parte: 2, so: ["mensal"], titulo: "Antes de escolher: como a creat.MTT trabalha", tipo: "info",
      reage: () => ["nimbus", "É assim que a creat.MTT trabalha com cada cliente. Agora monte o seu pacote."] },
    { id: "reels", parte: 2, so: ["mensal"], titulo: "Quantos Reels por mês você quer?", ajuda: "Cada um com roteiro, direção, edição premium, legenda animada, cor e som.",
      tipo: "um", campo: "reels", opcoes: REELS,
      reage: (r) => r.reelsIndicado ? ["orbita", r.reels === 8 ? "Pelo que você contou, a equipe indica 8 Reels: dois por semana mostram ao comprador e ao revendedor que o produto sai." : "Pelo que você contou, a equipe indica começar com 4 Reels, um por semana, e subir quando o retorno aparecer."] : ["orbita", r.reels >= 12 ? `${r.reels} Reels: já reservei a ilha de edição para ${r.empresa}.` : `${r.reels} Reels no mês, todos no padrão cinema. Anotado.`] },
    { id: "captacao", parte: 2, so: ["mensal"], titulo: "Quem grava?", tipo: "um", campo: "captacao", opcoes: CAPTACOES,
      reage: (r) => r.captacao === "imersao" ? ["eco", "Imersão! Vou levar o microfone de lapela e captar o som real da produção."] :
        r.captacao === "misto" ? ["faisca", "Misto é esperto: na imersão a gente grava o que é difícil; no dia a dia vocês seguem o roteiro."] :
        ["verbo", "Vocês recebem o roteiro de cada vídeo com o enquadramento desenhado. Fica fácil gravar."] },
    { id: "extras", parte: 2, so: ["mensal"], titulo: "Mais alguma coisa para {empresa}?", ajuda: "Opcional. Marque o que fizer sentido.", tipo: "varios", campo: "extras", opcoes: EXTRAS_OP, minimo: 0,
      livre: { k: "demanda_txt", rot: "Precisa de algo que não está aqui?", ph: "Ex.: vídeo para o lançamento de um sabor novo, catálogo para revendedor" },
      reage: (r) => r.extras.includes("trafego") ? ["nimbus", "Com tráfego pago, os vídeos chegam em quem ainda não te conhece, inclusive em outras cidades."] :
        r.extras.length ? ["paleta", "Anotado. Tudo com a mesma identidade, para a marca ser reconhecida de longe."] : ["nimbus", "Perfeito, foco total nos vídeos."] },
    { id: "vid_tipo", parte: 2, so: ["video"], titulo: "Que vídeo você precisa?", tipo: "um", campo: "vid_tipo", opcoes: VID_TIPOS,
      livre: { k: "vid_txt", rot: "Conte o que o vídeo precisa mostrar", ph: "Ex.: o lançamento do biscoito de chocolate, para postar na sexta" },
      reage: (r) => ["orbita", r.vid_tipo === "edicao" ? "Manda o material bruto que eu cuido do resto: corte, cor, legenda e som." : "Peça anotada. Já estou pensando no gancho dos primeiros segundos."] },
    { id: "vid_qtd", parte: 2, so: ["video"], titulo: "Quantos vídeos?", tipo: "um", campo: "vid_qtd", numero: true, opcoes: VID_QTDS,
      reage: (r) => ["nimbus", r.vid_qtd > 1 ? "Pacote sai melhor: mesma identidade em todas as peças, preço menor por vídeo." : "Um vídeo para começar. Se gostar, vira série."] },
    { id: "ia_tipo", parte: 2, so: ["ia"], titulo: "Que tipo de vídeo com IA?", tipo: "um", campo: "ia_tipo", opcoes: IA_TIPOS,
      livre: { k: "ia_txt", rot: "Se já tiver uma ideia, conte aqui", ph: "Ex.: o biscoito caindo em câmera lenta num mar de chocolate" },
      reage: (r) => ["faisca", r.ia_tipo === "mascote" ? "Mascote é investimento que se paga: ele aparece em todo vídeo depois." : "Isso vai parar a rolagem de qualquer um. Anotado."] },
    { id: "ia_duracao", parte: 2, so: ["ia"], titulo: "Qual a duração de cada vídeo?", tipo: "um", campo: "ia_duracao", opcoes: IA_DURACOES,
      reage: () => ["orbita", "Duração anotada. Já sei quantas cenas vou montar."] },
    { id: "ia_qtd", parte: 2, so: ["ia"], titulo: "Quantos vídeos?", tipo: "um", campo: "ia_qtd", numero: true, opcoes: IA_QTDS,
      reage: (r) => ["nimbus", r.ia_qtd > 1 ? "Pacote é mais inteligente: a mesma direção de arte em todas as peças, com preço melhor." : "Um vídeo para começar. Se gostar, a gente transforma em série."] },
    { id: "ev_tipo", parte: 2, so: ["evento"], titulo: "Que evento é?", tipo: "um", campo: "ev_tipo", opcoes: EV_TIPOS,
      livre: { k: "ev_txt", rot: "Data, cidade e público aproximado", ph: "Ex.: 15 de março, Feira de Santana, umas 200 pessoas" },
      reage: () => ["eco", "Evento anotado. Vou planejar onde fica cada câmera e cada microfone."] },
    { id: "ev_duracao", parte: 2, so: ["evento"], titulo: "Quanto tempo de cobertura?", ajuda: "O filme do evento (aftermovie) já vem incluído.", tipo: "um", campo: "ev_duracao", opcoes: EV_DURACOES,
      reage: () => ["nimbus", "Escala da equipe montada para esse tempo."] },
    { id: "ev_entregas", parte: 2, so: ["evento"], titulo: "Além do filme do evento, quer mais alguma entrega?", ajuda: "Opcional.", tipo: "varios", campo: "ev_entregas", opcoes: EV_ENTREGAS, minimo: 0,
      reage: (r) => ["orbita", r.ev_entregas.includes("reels_dia") ? "Reels no mesmo dia: deixo a ilha de edição montada no evento." : "Perfeito, foco total no filme."] },
    { id: "site_tipo", parte: 2, so: ["site"], titulo: "Que tipo de site?", tipo: "um", campo: "site_tipo", opcoes: SITE_TIPOS,
      livre: { k: "site_txt", rot: "Algum site que você admira? Cole o endereço ou descreva", ph: "Ex.: gosto de site escuro, com vídeo no topo" },
      reage: () => ["paleta", "Já estou rascunhando a primeira tela."] },
    { id: "site_extras", parte: 2, so: ["site"], titulo: "O que mais o site precisa?", ajuda: "Opcional.", tipo: "varios", campo: "site_extras", opcoes: SITE_EXTRAS, minimo: 0,
      reage: (r) => ["verbo", r.site_extras.includes("conteudo") ? "Deixa os textos comigo: escritos para vender." : "Anotado. Tudo pensado para o cliente chamar no WhatsApp."] },
    { id: "orcamento", parte: 3, titulo: (r) => avulso() ? "Quanto você pode investir neste projeto?" : "Quanto você pode investir por mês hoje?", ajuda: "Seja sincero: se for menos do que o ideal, a gente mostra o melhor começo possível.",
      tipo: "um", campo: "orcamento", opcoes: () => orcamentos(),
      reage: (r) => ["balcao", r.orcamento === "indica" ? "Combinado: a equipe indica o melhor caminho e você decide com calma." :
        ["ate500", "ate1500"].includes(r.orcamento) ? "Fica tranquilo: a gente monta o melhor começo para esse valor e cresce junto com o resultado." :
        "Ótimo. Com isso dá para fazer bem feito, sem cortar o que importa."] },
    { id: "lgpd", parte: 3, titulo: "Última coisa, e a equipe entrega a proposta.", tipo: "lgpd",
      reage: () => ["balcao", "Obrigado pela confiança. Já estou preparando o seu resumo para a equipe da creat.MTT."] },
  ];

  function passos() { const t = r.projeto || "mensal"; return PASSOS.filter((p) => !p.so || p.so.includes(t)); }

  // ---------------- mesa da equipe: os agentes usando os dados ao vivo ----------------
  // Para cada resposta: o cartão que entra na ficha e as tarefas que os agentes pegam com aquele dado.
  const curto = (t, n = 38) => { t = String(t || "").trim(); return t.length > n ? t.slice(0, n - 1) + "…" : t; };
  const MESA = {
    quem: (r) => ({ ficha: [["🏷️", r.empresa]], tarefas: [["nimbus", `Abrindo a pasta “${curto(r.empresa, 24)}”`], ["verbo", `Anotando: falar com ${curto(r.nome, 16)}`]] }),
    ramo: (r) => ({ ficha: [["🧭", nomeDe(RAMOS, r.ramo)]], tarefas: [["faisca", `Buscando referências de ${nomeDe(RAMOS, r.ramo).toLowerCase()}`], ["paleta", "Separando paleta e luz para o ramo"], ...(r.negocio_txt.trim() ? [["verbo", `Lendo: “${curto(r.negocio_txt, 30)}”`]] : [])] }),
    contato: (r) => ({ ficha: [["📍", r.cidade], ...(r.instagram ? [["📸", r.instagram]] : [])], tarefas: [r.instagram ? ["paleta", `Estudando o perfil ${r.instagram}`] : ["paleta", "Desenhando a identidade do zero"], ["nimbus", `Planejando o acompanhamento em ${curto(r.cidade, 22)}`]] }),
    objetivo: (r) => ({ ficha: [["🎯", nomeDe(OBJETIVOS, r.objetivo)]], tarefas: [["verbo", "Escrevendo o fim de cada roteiro para esse objetivo"], ["faisca", "Escolhendo o gancho certo"]] }),
    visao: (r) => ({ ficha: [["🚀", nomeDe(VISOES, r.visao)]], tarefas: [["nimbus", "Montando o plano de 12 meses"], ...(r.visao_txt.trim() ? [["verbo", `Meta anotada: “${curto(r.visao_txt, 28)}”`]] : [["eco", "Pensando a trilha da marca"]])] }),
    dor: (r) => ({ ficha: r.dores.map((v) => ["🩹", nomeDe(DORES, v)]), tarefas: [["orbita", "Separando o que resolve cada dor"], ...(r.dor_txt.trim() ? [["verbo", `Lendo com atenção: “${curto(r.dor_txt, 28)}”`]] : [["faisca", "Transformando a dor em roteiro"]])] }),
    momento: (r) => ({ ficha: [["📈", nomeDe(MOMENTOS, r.momento)]], tarefas: [["nimbus", "Ajustando o ritmo de entrega ao momento"]] }),
    modos: () => ({ ficha: [], tarefas: [["nimbus", "Abrindo a tabela de pacotes"]] }),
    reels: (r) => ({ ficha: [["🎬", `${r.reels}${r.reels === 16 ? "+" : ""} Reels/mês${r.reelsIndicado ? " (indicação)" : ""}`]], tarefas: [["orbita", `Reservando a ilha de edição: ${r.reels} vídeos`], ["eco", "Separando trilhas e efeitos"]] }),
    captacao: (r) => ({ ficha: [["🎥", nomeDe(CAPTACOES, r.captacao)]], tarefas: [r.captacao === "cliente" ? ["verbo", "Preparando o roteiro com enquadramento"] : ["nimbus", `Encaixando a imersão na agenda`], ["eco", "Checando microfones para a gravação"]] }),
    extras: (r) => ({ ficha: [...r.extras.map((v) => ["➕", nomeDe(EXTRAS_OP, v)]), ...(r.demanda_txt.trim() ? [["✍️", curto(r.demanda_txt, 30)]] : [])], tarefas: [["paleta", "Juntando tudo na mesma identidade"], ...(r.demanda_txt.trim() ? [["nimbus", "Avaliando o pedido extra"]] : [])] }),
    projeto: (r) => ({ ficha: [["🧩", nomeDe(PROJETOS, r.projeto)]], tarefas: [["nimbus", `Separando a equipe certa para: ${nomeDe(PROJETOS, r.projeto).toLowerCase()}`]] }),
    vid_tipo: (r) => ({ ficha: [["🎞️", nomeDe(VID_TIPOS, r.vid_tipo)], ...(r.vid_txt.trim() ? [["💡", curto(r.vid_txt, 30)]] : [])], tarefas: [["orbita", "Reservando a ilha de edição"], ["verbo", "Rascunhando o roteiro"]] }),
    vid_qtd: (r) => ({ ficha: [["🎬", nomeDe(VID_QTDS, r.vid_qtd)]], tarefas: [["eco", "Separando a trilha"]] }),
    ia_tipo: (r) => ({ ficha: [["🤖", nomeDe(IA_TIPOS, r.ia_tipo)], ...(r.ia_txt.trim() ? [["💡", curto(r.ia_txt, 30)]] : [])], tarefas: [["faisca", "Desenhando o conceito visual"], ["paleta", "Montando o quadro de referências"]] }),
    ia_duracao: (r) => ({ ficha: [["⏱️", nomeDe(IA_DURACOES, r.ia_duracao)]], tarefas: [["orbita", "Planejando as cenas"]] }),
    ia_qtd: (r) => ({ ficha: [["🎞️", nomeDe(IA_QTDS, r.ia_qtd)]], tarefas: [["eco", "Escolhendo a trilha da série"]] }),
    ev_tipo: (r) => ({ ficha: [["🎉", nomeDe(EV_TIPOS, r.ev_tipo)], ...(r.ev_txt.trim() ? [["📅", curto(r.ev_txt, 30)]] : [])], tarefas: [["nimbus", "Reservando a equipe para a data"], ["eco", "Planejando som ambiente e entrevistas"]] }),
    ev_duracao: (r) => ({ ficha: [["⏱️", nomeDe(EV_DURACOES, r.ev_duracao)]], tarefas: [["orbita", "Montando a escala de câmeras"]] }),
    ev_entregas: (r) => ({ ficha: r.ev_entregas.map((v) => ["➕", nomeDe(EV_ENTREGAS, v)]), tarefas: [["verbo", "Escrevendo o roteiro do aftermovie"]] }),
    site_tipo: (r) => ({ ficha: [["🌐", nomeDe(SITE_TIPOS, r.site_tipo)], ...(r.site_txt.trim() ? [["⭐", curto(r.site_txt, 30)]] : [])], tarefas: [["paleta", "Rascunhando a primeira tela"], ["verbo", "Escrevendo o título que vende"]] }),
    site_extras: (r) => ({ ficha: r.site_extras.map((v) => ["➕", nomeDe(SITE_EXTRAS, v)]), tarefas: [["nimbus", "Fechando o escopo do site"]] }),
    orcamento: (r) => ({ ficha: [["💳", nomeDe(orcamentos(), r.orcamento)]], tarefas: [["orbita", "Fechando a faixa de referência"], ["balcao", "Preparando a melhor forma de começar"]] }),
  };
  const ficha = new Map(); // id do passo -> cartões
  function pintarFicha(novo) {
    const ul = $("#ficha"); if (!ul) return;
    const itens = [];
    const ativos = new Set(passos().map((p) => p.id));
    for (const [id, cartoes] of ficha) if (ativos.has(id)) for (const [ico, t] of cartoes) if (t) itens.push({ id, ico, t });
    const est = estimativaAoVivo();
    if (est) itens.push({ id: "preco", ico: "💰", t: `Referência: ${reais(est.min)} a ${reais(est.max)}${est.unico ? "" : "/mês"}` });
    ul.innerHTML = itens.map((x) => `<li class="${x.id === novo || x.id === "preco" && novo ? "novo" : ""}${x.id === "preco" ? " preco" : ""}"><span aria-hidden="true">${x.ico}</span>${esc(curto(x.t, 44))}</li>`).join("");
    $("#fichaNome").textContent = r.empresa || "sua empresa";
    requestAnimationFrame(() => { ul.scrollLeft = ul.scrollWidth; });
  }
  function calc(orcamento) {
    if (avulso()) return P.calcularProjeto({ ...r, orcamento });
    return P.calcular({ reels: r.reels || 4, extras: r.extras, captacao: r.captacao, orcamento });
  }
  function estimativaAoVivo() {
    if (r.projeto === "video" && !r.vid_tipo) return null;
    if (r.projeto === "ia" && !r.ia_duracao) return null;
    if (r.projeto === "evento" && !r.ev_duracao) return null;
    if (r.projeto === "site" && !r.site_tipo) return null;
    if (!avulso() && !r.reels) return null;
    return calc("indica");
  }
  let vivoSeq = 0;
  async function trabalhar(tarefas) {
    const ul = $("#vivo"); if (!ul || !tarefas.length) return;
    const meu = ++vivoSeq;
    ul.innerHTML = tarefas.slice(0, 3).map(([id, t]) => { const a = ag(id); return `<li style="--cor:${a.cor}"><span class="mini">${AVATAR(a.id, a.cor)}</span><span class="txt"><b>${a.nome}</b> ${esc(t)}</span><span class="st" aria-hidden="true"></span></li>`; }).join("");
    const lis = [...ul.children];
    for (const li of lis) {
      await espera(reduzido ? 0 : 900 + Math.random() * 700);
      if (meu !== vivoSeq) return;
      li.classList.add("ok");
    }
  }
  function registrarMesa(p) {
    const m = MESA[p.id]; if (!m) return;
    const { ficha: cartoes, tarefas } = m(r);
    ficha.set(p.id, cartoes);
    pintarFicha(p.id);
    trabalhar(tarefas);
  }

  // ---------------- estado ----------------
  const r = { nome: "", empresa: "", ramo: "", cidade: "", instagram: "", whatsapp: "", objetivo: "", dores: [], momento: "", reels: 0, captacao: "", extras: [], orcamento: "", lgpd: false, negocio_txt: "", visao: "", visao_txt: "", dor_txt: "", demanda_txt: "", obs_txt: "", projeto: "", vid_tipo: "", vid_qtd: 0, vid_txt: "", ia_tipo: "", ia_duracao: "", ia_qtd: 0, ia_txt: "", ev_tipo: "", ev_duracao: "", ev_entregas: [], ev_txt: "", site_tipo: "", site_extras: [], site_txt: "", hp: "" };
  let inicio = 0;
  let i = 0;
  let avanco = 0;
  const ref = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
  let refeito = false;
  const origem = (() => { try { const u = new URL(location.href); return (u.searchParams.get("c") || u.searchParams.get("utm_source") || "link direto").slice(0, 60); } catch (_) { return "link direto"; } })();

  // ---------------- telas ----------------
  function mostrar(id) {
    document.querySelectorAll(".tela").forEach((t) => t.classList.toggle("ativa", t.id === id));
    window.scrollTo(0, 0);
  }

  // ---------------- som ----------------
  const bSom = $("#som");
  function pintarSom() {
    bSom.setAttribute("aria-pressed", String(SOM.ligado));
  }
  bSom.addEventListener("click", () => { SOM.alternar(); pintarSom(); });
  pintarSom();

  // ---------------- abertura ----------------
  let aberturaFeita = false;
  async function abertura() {
    const tela = $("#abertura");
    LOGO.carregar().catch(() => {});
    if (reduzido) { await LOGO.animar($("#logoAbertura")).catch(() => {}); fimAbertura(); return; }
    await espera(300);
    if (aberturaFeita) return;
    tela.classList.add("aberta");
    $(".c1").classList.add("vis");
    await espera(1700);
    if (aberturaFeita) return;
    $(".c2").classList.add("vis");
    await espera(2000);
    if (aberturaFeita) return;
    await LOGO.animar($("#logoAbertura"), { som: true, vivo: () => !aberturaFeita }).catch(() => {});
    fimAbertura();
  }
  function fimAbertura() {
    if (aberturaFeita) return;
    aberturaFeita = true;
    $("#abertura").classList.add("aberta");
    document.querySelectorAll(".cartela").forEach((c) => c.remove());
    if (!$("#logoAbertura svg")) LOGO.animar($("#logoAbertura"), { som: false, rapido: true }).catch(() => {});
    const el = $("#elenco");
    if (el && !el.children.length) el.innerHTML = EQUIPE.map((a, k) => `<li style="--cor:${a.cor};--k:${k}"><span class="rosto">${AVATAR(a.id, a.cor)}</span><b>${a.nome}</b><small>${a.cargo}</small></li>`).join("");
    $(".abertura-cta").classList.add("vis");
    $("#pular").hidden = true;
  }
  $("#pular").addEventListener("click", () => { SOM.destravar(); fimAbertura(); });
  // o som do navegador só destrava com um toque: o primeiro toque na abertura liga o áudio
  $("#abertura").addEventListener("pointerdown", () => SOM.destravar(), { once: true });
  $("#comecar").addEventListener("click", () => {
    SOM.destravar(); SOM.passar();
    inicio = Date.now(); mostrar("quiz"); montarEquipe(); render();
    falar("nimbus", "Oi! Sou o Nimbus, da direção. A equipe vai montar a sua proposta enquanto você responde.");
  });

  // ---------------- sala da equipe ----------------
  function montarEquipe() {
    $("#equipe").innerHTML = EQUIPE.map((a) =>
      `<li class="agente" data-ag="${a.id}" style="--cor:${a.cor}"><span class="rosto">${AVATAR(a.id, a.cor)}</span><span class="nome">${a.nome}</span></li>`).join("");
  }
  let falaSeq = 0;
  async function falar(id, texto) {
    if (!id || !texto) return;
    const a = ag(id); const meu = ++falaSeq;
    const el = $("#fala");
    document.querySelectorAll(".agente").forEach((x) => x.classList.toggle("trabalha", x.dataset.ag === id));
    el.innerHTML = `<div class="msg" style="--cor:${a.cor}"><b>${a.nome}</b><span class="digita" aria-hidden="true"><span></span><span></span><span></span></span></div>`;
    await espera(reduzido ? 0 : 650);
    if (meu !== falaSeq) return;
    SOM.agente();
    el.innerHTML = `<div class="msg" style="--cor:${a.cor}"><b>${a.nome}</b><span>${esc(texto)}</span></div>`;
    setTimeout(() => { if (meu === falaSeq) document.querySelectorAll(".agente").forEach((x) => x.classList.remove("trabalha")); }, 2200);
  }

  // ---------------- render ----------------
  const preencher = (t) => t.replace(/\{(\w+)\}/g, (_, k) => r[k] || "sua empresa");
  function opcaoHTML(o, sel, multi) {
    return `<button type="button" class="opcao" data-v="${esc(o.v)}" role="${multi ? "checkbox" : "radio"}" aria-checked="${sel}">
      ${o.ico ? `<span class="ico" aria-hidden="true">${o.ico}</span>` : ""}
      <span class="txt"><strong>${esc(o.t)}</strong>${o.s ? `<small>${esc(o.s)}</small>` : ""}</span><span class="marca-sel" aria-hidden="true"></span></button>`;
  }
  let navegou = false;
  function livreHTML(l) {
    return `<label class="campo livre"><span>${esc(l.rot)} <em>(opcional)</em></span>
      <textarea name="${l.k}" rows="2" maxlength="300" placeholder="${esc(l.ph)}">${esc(r[l.k])}</textarea></label>`;
  }
  function render() {
    const lista = passos();
    const p = lista[i];
    const f = $("#pergunta");
    const pct = Math.round((i / lista.length) * 100);
    $(".barra span").style.width = pct + "%";
    $(".barra").setAttribute("aria-valuenow", String(pct));
    $("#etapa").textContent = `Parte ${p.parte + 1} de 4 · ${PARTES[p.parte]}`;
    $("#voltar").style.visibility = i === 0 ? "hidden" : "visible";
    $("#seguir").textContent = p.tipo === "lgpd" ? "Ver minha proposta" : p.tipo === "varios" && p.minimo === 0 && !r[p.campo].length ? "Pular" : "Continuar";
    let h = `<h2>${esc(preencher(typeof p.titulo === "function" ? p.titulo(r) : p.titulo))}</h2>${p.ajuda ? `<p class="ajuda">${esc(preencher(p.ajuda))}</p>` : ""}`;
    if (p.tipo === "campos") {
      h += p.campos.map((c) => `<label class="campo" data-k="${c.k}"><span>${esc(c.rot)}${c.req ? "" : " (opcional)"}</span>
        <input type="${c.tel ? "tel" : "text"}" name="${c.k}" value="${esc(r[c.k])}" placeholder="${esc(c.ph)}" ${c.ac ? `autocomplete="${c.ac}"` : ""} ${c.tel ? 'inputmode="tel"' : ""} maxlength="${c.tel ? 20 : 80}" enterkeyhint="next">
        ${c.nota ? `<small>${esc(c.nota)}</small>` : ""}<span class="msg-erro" role="alert">${c.tel ? "Confira o número com DDD." : "Preencha para continuar."}</span></label>`).join("");
    } else if (p.tipo === "um" || p.tipo === "varios") {
      const multi = p.tipo === "varios";
      h += `<div class="opcoes ${p.grade ? "grade" : ""}" role="${multi ? "group" : "radiogroup"}">` +
        (typeof p.opcoes === "function" ? p.opcoes() : p.opcoes).map((o) => opcaoHTML(o, multi ? r[p.campo].includes(o.v) : r[p.campo] === o.v, multi)).join("") + `</div>`;
      if (p.livre) h += livreHTML(p.livre);
    } else if (p.tipo === "info") {
      h += `<div class="modos">
        <div class="modo"><h3>🎬 Pacotes por quantidade de vídeos</h3><p>4, 8, 12 ou mais Reels por mês. Cada um com roteiro, direção, edição premium, legenda animada, cor tratada, som e logo animada.</p></div>
        <div class="modo destaque"><h3>🧠 Gestão completa</h3><p>A gente pensa o mês, grava, edita, posta e mede. Você aprova pelo celular e cuida de vender.</p></div>
        <div class="modo"><h3>📍 Imersão creat</h3><p>A equipe entra na sua empresa e grava o mês em um ou dois dias. Bastidor real, gente real, sem encenação.</p></div>
        <div class="modo"><h3>📡 De perto, de qualquer cidade</h3><p>Reunião por vídeo toda semana, pasta compartilhada com tudo, aprovação pelo celular e relatório do mês. Se a empresa é longe, a imersão vai até vocês com o deslocamento combinado.</p></div>
      </div>`;
    } else if (p.tipo === "lgpd") {
      h += `<label class="hp" aria-hidden="true">Não preencha<input name="hp" tabindex="-1" autocomplete="off"></label>`;
      h += livreHTML({ k: "obs_txt", rot: "Algo mais que a equipe precisa saber?", ph: "Prazo, datas importantes, produto que quer destacar, o que não gostou em trabalhos anteriores" });
      h += `<label class="lgpd"><input type="checkbox" id="lgpd" ${r.lgpd ? "checked" : ""}>
        <span>${TEXTO_LGPD.replace("Autorizo a creat.MTT a guardar estas respostas", "<b>Autorizo a creat.MTT a guardar estas respostas</b>")}</span></label>`;
    }
    f.innerHTML = h;
    f.style.animation = "none"; void f.offsetWidth; f.style.animation = "";
    ligar(p);
    atualizarSeguir();
    window.scrollTo(0, 0);
    const prim = f.querySelector("input");
    if (prim && p.tipo === "campos" && matchMedia("(min-width: 760px)").matches) prim.focus();
    else if (navegou) { const t = f.querySelector("h2"); t.tabIndex = -1; t.focus({ preventScroll: true }); }
  }

  function mascaraTel(v) {
    const d = v.replace(/\D/g, "").replace(/^55(?=\d{10,11}$)/, "").slice(0, 11);
    if (d.length <= 2) return d.length ? `(${d}` : "";
    if (d.length <= 6) return `(${d.slice(0, 2)}) ${d.slice(2)}`;
    if (d.length <= 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
    return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
  }

  function ligar(p) {
    const f = $("#pergunta");
    f.querySelectorAll("textarea").forEach((t) => t.addEventListener("input", () => { r[t.name] = t.value; }));
    const hp = f.querySelector('input[name="hp"]'); if (hp) hp.addEventListener("input", () => { r.hp = hp.value; });
    if (p.tipo === "campos") {
      f.querySelectorAll("input").forEach((inp) => {
        inp.addEventListener("input", () => {
          if (inp.name === "whatsapp") inp.value = mascaraTel(inp.value);
          r[inp.name] = inp.value;
          inp.closest(".campo").classList.remove("erro"); inp.removeAttribute("aria-invalid");
          atualizarSeguir();
        });
        inp.addEventListener("keydown", (e) => {
          if (e.key !== "Enter") return;
          e.preventDefault();
          const ins = [...f.querySelectorAll("input")]; const k = ins.indexOf(inp);
          if (k < ins.length - 1) ins[k + 1].focus(); else seguir();
        });
      });
    } else if (p.tipo === "um") {
      f.querySelectorAll(".opcao").forEach((b) => b.addEventListener("click", (ev) => {
        if (p.campo === "reels") r.reelsIndicado = b.dataset.v === "indica";
        const v = p.campo === "reels" ? (b.dataset.v === "indica" ? recomendarReels() : Number(b.dataset.v)) : p.numero ? Number(b.dataset.v) : b.dataset.v;
        r[p.campo] = v; SOM.escolha();
        f.querySelectorAll(".opcao").forEach((x) => x.setAttribute("aria-checked", String(x === b)));
        atualizarSeguir();
        if (ev.detail > 0 && !p.livre) { const meu = ++avanco; setTimeout(() => { if (passos()[i] === p && meu === avanco) seguir(); }, reduzido ? 0 : 340); }
      }));
    } else if (p.tipo === "varios") {
      f.querySelectorAll(".opcao").forEach((b) => b.addEventListener("click", () => {
        const lista = r[p.campo]; const v = b.dataset.v; const k = lista.indexOf(v);
        if (k >= 0) lista.splice(k, 1);
        else { if (p.max && lista.length >= p.max) lista.shift(); lista.push(v); }
        SOM.toque();
        f.querySelectorAll(".opcao").forEach((x) => x.setAttribute("aria-checked", String(lista.includes(x.dataset.v))));
        atualizarSeguir();
        $("#seguir").textContent = p.minimo === 0 && !lista.length ? "Pular" : "Continuar";
      }));
    } else if (p.tipo === "lgpd") {
      $("#lgpd").addEventListener("change", (e) => { r.lgpd = e.target.checked; SOM.toque(); atualizarSeguir(); });
    }
  }

  function telOk(v) { const d = String(v).replace(/\D/g, ""); if (!/^[1-9][1-9]/.test(d)) return false; return d.length === 10 || (d.length === 11 && d[2] === "9"); }
  function valido(p, marcar = false) {
    if (p.tipo === "campos") {
      let ok = true;
      for (const c of p.campos) {
        const v = String(r[c.k] || "").trim();
        const bom = c.tel ? telOk(v) : (!c.req || v.length >= 2);
        if (!bom) { ok = false; if (marcar) { const cp = $(`.campo[data-k="${c.k}"]`); cp.classList.add("erro"); cp.querySelector("input").setAttribute("aria-invalid", "true"); } }
      }
      return ok;
    }
    if (p.tipo === "um") return !!r[p.campo];
    if (p.tipo === "varios") return r[p.campo].length >= (p.minimo || 0);
    if (p.tipo === "lgpd") return r.lgpd;
    return true;
  }
  function atualizarSeguir() {
    const p = passos()[i];
    // campos: o botão fica ativo e aponta o que falta ao tocar; nos outros, só ativa quando válido
    $("#seguir").disabled = p.tipo === "campos" ? false : !valido(p);
  }

  function normalizar() {
    r.nome = r.nome.trim().replace(/\s+/g, " ");
    r.empresa = r.empresa.trim().replace(/\s+/g, " ");
    r.cidade = r.cidade.trim().replace(/\s+/g, " ");
    const ig = r.instagram.trim().replace(/^(https?:\/\/)?(www\.)?instagram\.com\//i, "").replace(/[/?#].*$/, "").replace(/^@+/, "").replace(/[^\w.]/g, "");
    r.instagram = ig ? "@" + ig.slice(0, 30) : "";
  }

  function seguir() {
    const p = passos()[i];
    if (!valido(p, true)) { SOM.toque(); const e = $(".campo.erro input"); if (e) e.focus(); return; }
    if (p.tipo === "campos") normalizar();
    if (p.reage) { const [quem, txt] = p.reage(r) || []; falar(quem, txt); }
    registrarMesa(p);
    if (i === passos().length - 1) return enviar();
    i++; avanco++; SOM.passar(); history.pushState({ passo: i }, ""); navegou = true; render();
  }
  $("#seguir").addEventListener("click", seguir);
  function voltar() { if (i > 0) { i--; avanco++; SOM.toque(); navegou = true; render(); } }
  $("#voltar").addEventListener("click", () => { if (i > 0) history.back(); });
  window.addEventListener("popstate", () => { if ($("#quiz").classList.contains("ativa")) voltar(); });

  // ---------------- envio ----------------
  function textoExtras() { return r.extras.map((v) => nomeDe(EXTRAS_OP, v)).join(", ") || "nenhum por agora"; }
  function resumoZap(c) {
    return [
      `Olá, creat.MTT! Aqui é ${r.nome}, da empresa ${r.empresa}.`,
      "Montei minha proposta no app da creat.MTT:",
      "",
      `• Projeto: ${nomeDe(PROJETOS, r.projeto)}`,
      `• Ramo: ${nomeDe(RAMOS, r.ramo)}`,
      `• Cidade: ${r.cidade}`,
      `• Instagram: ${r.instagram || "ainda não tenho"}`,
      r.negocio_txt.trim() ? `• O que fazemos: ${r.negocio_txt.trim()}` : null,
      r.objetivo ? `• Objetivo: ${nomeDe(OBJETIVOS, r.objetivo)}` : null,
      r.visao ? `• Visão do digital: ${nomeDe(VISOES, r.visao)}${r.visao_txt.trim() ? ` (${r.visao_txt.trim()})` : ""}` : null,
      `• O que mais pesa hoje: ${r.dores.map((v) => nomeDe(DORES, v)).join("; ")}${r.dor_txt.trim() ? ` (${r.dor_txt.trim()})` : ""}`,
      r.momento ? `• Momento: ${nomeDe(MOMENTOS, r.momento)}` : null,
      ...linhasProjeto(),
      r.demanda_txt.trim() ? `• Preciso também: ${r.demanda_txt.trim()}` : null,
      `• Quanto posso investir hoje: ${nomeDe(orcamentos(), r.orcamento)}`,
      r.obs_txt.trim() ? `• Observações: ${r.obs_txt.trim()}` : null,
      "",
      `Faixa de referência do app: ${reais(c.min)} a ${reais(c.max)}${c.unico ? " (valor do projeto)" : " por mês"}.`,
      c.cabe ? `Versão que cabe no meu orçamento: ${reais(c.cabe.min)} a ${reais(c.cabe.max)} por mês (${c.cabe.linhas.map((l) => l.nome).join("; ")}).` : null,
      "Quero conversar para fechar.",
    ].filter((l) => l !== null).filter((l, k, a) => l !== "" || (a[k - 1] !== "" && k > 0)).join("\n");
  }

  function linhasProjeto() {
    if (r.projeto === "mensal") return [
      `• Reels por mês: ${r.reels}${r.reels === 16 ? " ou mais" : ""}${r.reelsIndicado ? " (indicação da equipe)" : ""}`,
      `• Gravação: ${nomeDe(CAPTACOES, r.captacao)}`, `• Extras: ${textoExtras()}`];
    if (r.projeto === "video") return [`• Vídeo: ${nomeDe(VID_TIPOS, r.vid_tipo)} · ${nomeDe(VID_QTDS, r.vid_qtd)}`, r.vid_txt.trim() ? `• O que precisa mostrar: ${r.vid_txt.trim()}` : null];
    if (r.projeto === "ia") return [`• Vídeo com IA: ${nomeDe(IA_TIPOS, r.ia_tipo)} · ${nomeDe(IA_DURACOES, r.ia_duracao)} · ${nomeDe(IA_QTDS, r.ia_qtd)}`, r.ia_txt.trim() ? `• Ideia: ${r.ia_txt.trim()}` : null];
    if (r.projeto === "evento") return [`• Evento: ${nomeDe(EV_TIPOS, r.ev_tipo)} · ${nomeDe(EV_DURACOES, r.ev_duracao)}`, `• Entregas extras: ${r.ev_entregas.map((v) => nomeDe(EV_ENTREGAS, v)).join(", ") || "só o filme do evento"}`, r.ev_txt.trim() ? `• Data e local: ${r.ev_txt.trim()}` : null];
    if (r.projeto === "site") return [`• Site: ${nomeDe(SITE_TIPOS, r.site_tipo)}`, `• Extras do site: ${r.site_extras.map((v) => nomeDe(SITE_EXTRAS, v)).join(", ") || "nenhum"}`, r.site_txt.trim() ? `• Referência: ${r.site_txt.trim()}` : null];
    return ["• Quero orientação da equipe sobre o melhor caminho"];
  }
  function detalhesProjeto() { return linhasProjeto().filter(Boolean).map((l) => l.replace(/^• /, "")).join(" | ").slice(0, 300); }

  // devolve "ok", "recusado" (4xx que não adianta repetir) ou "falhou" (rede, tempo, 5xx, 408, 429)
  async function gravar(registro) {
    const ctrl = new AbortController(); const t = setTimeout(() => ctrl.abort(), 12000);
    try {
      const resp = await fetch(CONFIG.base44Api, { method: "POST", headers: { "Content-Type": "application/json", "X-App-Id": CONFIG.base44App }, body: JSON.stringify(registro), signal: ctrl.signal });
      if (resp.ok) return "ok";
      return resp.status >= 400 && resp.status < 500 && resp.status !== 408 && resp.status !== 429 ? "recusado" : "falhou";
    } catch (_) { return "falhou"; } finally { clearTimeout(t); }
  }
  // o que não foi na primeira tentativa fica no aparelho por até 24 h e vai na próxima visita; depois disso é apagado
  const VALIDADE = 24 * 3600 * 1000;
  function pendentes(add) {
    try {
      const agora = Date.now();
      const lista = JSON.parse(localStorage.getItem("creat_pendentes") || "[]").filter((p) => p && p.em && p.reg && agora - p.em < VALIDADE);
      if (add) lista.push({ em: agora, reg: add });
      localStorage.setItem("creat_pendentes", JSON.stringify(lista.slice(-3)));
      return lista;
    } catch (_) { return []; }
  }
  (async function reenviar() {
    const lista = pendentes(); if (!lista.length) return;
    const feitos = new Set();
    for (const p of lista) if ((await gravar(p.reg)) !== "falhou") feitos.add(p.reg.ref);
    // relê no fim e tira só o que foi resolvido: não apaga o que entrou nesse meio-tempo
    try { localStorage.setItem("creat_pendentes", JSON.stringify(pendentes().filter((p) => !feitos.has(p.reg.ref)))); } catch (_) {}
  })();

  async function enviar() {
    const c = calc(r.orcamento);
    const robo = !!r.hp || Date.now() - inicio < 15000; // armadilha preenchida ou tudo respondido em menos de 15 s
    const registro = {
      tipo_projeto: nomeDe(PROJETOS, r.projeto), detalhes_projeto: detalhesProjeto(),
      nome: r.nome, empresa: r.empresa, ramo: nomeDe(RAMOS, r.ramo), cidade: r.cidade, instagram: r.instagram,
      whatsapp: r.whatsapp.replace(/\D/g, ""), objetivo: nomeDe(OBJETIVOS, r.objetivo), dor: [r.dores.map((v) => nomeDe(DORES, v)).join("; "), r.dor_txt.trim()].filter(Boolean).join(" · ").slice(0, 300),
      negocio_descricao: r.negocio_txt.trim().slice(0, 300), visao_digital: [nomeDe(VISOES, r.visao), r.visao_txt.trim()].filter(Boolean).join(" · ").slice(0, 300),
      demanda_extra: r.demanda_txt.trim().slice(0, 300), observacoes: r.obs_txt.trim().slice(0, 300),
      momento: nomeDe(MOMENTOS, r.momento), ...(r.projeto === "mensal" ? { reels_mes: r.reels } : {}), extras: r.extras.map((v) => nomeDe(EXTRAS_OP, v)),
      captacao: nomeDe(CAPTACOES, r.captacao), orcamento: nomeDe(orcamentos(), r.orcamento),
      plano_sugerido: nomeDe(PROJETOS, r.projeto), faixa_min: c.min, faixa_max: c.max, plano_que_cabe: c.cabe ? `${reais(c.cabe.min)} a ${reais(c.cabe.max)}/mês: ${c.cabe.linhas.map((l) => l.nome).join("; ")}`.slice(0, 80) : "",
      resumo: resumoZap(c), consentimento_lgpd: true,
      consentimento_texto: `${CONFIG.versaoLgpd} · ${new Date().toISOString()} · ${TEXTO_LGPD}`, origem: `${origem}${refeito ? " · refeito" : ""}`.slice(0, 60), ref, status: "novo",
    };
    mostrar("montagem");
    $("#mEmpresa").textContent = r.empresa;
    const envio = robo ? Promise.resolve("ok") : gravar(registro);
    // aviso automático no WhatsApp do Marcos (função do servidor; se estiver desligada, nada muda para o cliente)
    if (!robo) try { fetch("/api/aviso", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ref, resumo: registro.resumo, curto: `${r.nome} · ${r.empresa} · ${nomeDe(RAMOS, r.ramo)} · ${r.cidade} · ${reais(registro.faixa_min)} a ${reais(registro.faixa_max)}${c.unico ? "" : "/mês"} · ${nomeDe(PROJETOS, r.projeto)}` }), keepalive: true }).catch(() => {}); } catch (_) {}
    await montagem();
    const res = await envio;
    const ok = res === "ok";
    if (res === "falhou") pendentes(registro);
    resultado(c, ok);
  }

  async function montagem() {
    const tarefas = [
      ["nimbus", `Lendo as respostas de ${r.empresa}`],
      ["faisca", r.projeto === "video" ? "Escolhendo o gancho do vídeo" : r.projeto === "site" ? "Desenhando a primeira tela do site" : r.projeto === "evento" ? "Planejando os momentos do filme" : r.projeto === "ia" ? "Fechando o conceito do vídeo com IA" : "Escolhendo o gancho dos primeiros Reels"],
      ["verbo", "Escrevendo as 3 primeiras ideias para vocês"],
      ["paleta", "Separando a cor e a tipografia da marca"],
      ["eco", "Afinando a trilha e os sons"],
      ["orbita", "Fechando a faixa de referência"],
      ["balcao", `Escrevendo um recado para ${r.nome}`],
    ];
    const ul = $("#tarefas");
    ul.innerHTML = tarefas.map(([id, t]) => { const a = ag(id); return `<li class="tarefa" style="--cor:${a.cor}"><span class="rosto">${AVATAR(a.id, a.cor)}</span><p><b>${a.nome}</b> · ${esc(t)}</p><span class="ok" aria-hidden="true"></span></li>`; }).join("");
    const lis = [...ul.children];
    const pct = $("#mPct"), barra = $("#mBarra");
    for (let k = 0; k < lis.length; k++) {
      const li = lis[k];
      li.classList.add("fazendo"); SOM.agente();
      const de = Math.round((k / lis.length) * 100), ate = Math.round(((k + 1) / lis.length) * 100);
      const passos = reduzido ? 1 : 14;
      for (let p = 1; p <= passos; p++) {
        await espera(reduzido ? 60 : 40);
        const v = Math.round(de + ((ate - de) * p) / passos);
        if (pct) pct.textContent = v + "%";
        if (barra) barra.style.width = v + "%";
      }
      li.classList.remove("fazendo"); li.classList.add("feita");
    }
    await espera(reduzido ? 0 : 300);
  }

  // ---------------- resultado ----------------
  const ICO_ZAP = '<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 3a13 13 0 0 0-11.2 19.6L3 29l6.6-1.7A13 13 0 1 0 16 3zm0 23.6c-2 0-4-.5-5.7-1.6l-.4-.2-3.9 1 1-3.8-.3-.4A10.6 10.6 0 1 1 16 26.6zm5.8-7.9c-.3-.2-1.9-.9-2.2-1s-.5-.2-.7.2-.8 1-1 1.2-.4.2-.7 0a8.7 8.7 0 0 1-4.3-3.8c-.3-.6.3-.5.9-1.7.1-.2 0-.4 0-.5l-1-2.4c-.3-.6-.5-.5-.7-.5h-.6a1.2 1.2 0 0 0-.9.4 3.6 3.6 0 0 0-1.1 2.7 6.3 6.3 0 0 0 1.3 3.3 14.4 14.4 0 0 0 5.5 4.9c2 .9 2.8.9 3.8.8a3.3 3.3 0 0 0 2.2-1.5 2.7 2.7 0 0 0 .2-1.5c-.1-.2-.3-.3-.5-.4z"/></svg>';

  // o recado do atendimento: acolhe a dor, mostra o próximo passo e tira o medo do valor (sem pressão e sem promessa que a casa não faz)
  function recadoBalcao(c) {
    const dor = r.dores.length ? nomeDe(DORES, r.dores[0]).toLowerCase() : "";
    const abre = dor ? `${r.nome}, “${dor}” é mais comum do que parece, e é exatamente o que a equipe resolve todo dia.` : `${r.nome}, obrigado por contar sobre ${r.empresa}.`;
    const valor = c.cabe || (c.unico && c.cabeNoOrcamento === false)
      ? "O valor acima é a proposta completa; se hoje ele aperta, a gente começa pela parte que dá resultado mais rápido e completa depois."
      : "O valor acima é referência: na conversa ele se ajusta ao que fizer mais sentido para vocês agora.";
    const passo = avulso() ? "Toque no botão do WhatsApp: a creat.MTT recebe tudo e a equipe já separa a agenda para o seu projeto." : "Toque no botão do WhatsApp: a creat.MTT recebe tudo e vocês desenham o primeiro mês juntos.";
    return `${abre} ${valor} ${passo}`;
  }

  function resultado(c, gravou) {
    const zap = `https://wa.me/${CONFIG.whatsappMarcos}?text=${encodeURIComponent(resumoZap(c))}`;
    const ehMensal = r.projeto === "mensal";
    const ideias = avulso() ? IDEIAS_PROJETO[r.projeto] : (IDEIAS[r.ramo] || IDEIAS.servicos);
    const tituloIdeias = r.projeto === "video" ? "3 ideias para o vídeo de" : r.projeto === "ia" ? "3 ideias de vídeo com IA para" : r.projeto === "evento" ? "3 ideias para o filme do evento de" : r.projeto === "site" ? "3 ideias para o site de" : "3 Reels que a equipe já imaginou para";
    const temTrafego = r.extras.includes("trafego");
    const orc = nomeDe(orcamentos(), r.orcamento);
    const unidade = c.unico ? "valor do projeto" : "por mês";
    const el = $("#resultado");
    el.innerHTML = `
      <div class="res-topo">
        <p class="sobre">${esc(nomeDe(PROJETOS, r.projeto))} · ${esc(r.empresa)} · ${esc(r.cidade)}</p>
        <h1>${esc(r.nome)}, este é o caminho que a equipe montou para vocês.</h1>
      </div>
      <section class="preco" aria-label="Faixa de referência">
        <div class="rotulo">Faixa de referência</div>
        <div class="valor"><span style="white-space:nowrap">${reais(c.min)} a</span> <span style="white-space:nowrap">${reais(c.max)}</span> <small>${unidade}</small></div>
        <p class="nota">${c.unico ? "Valores-base: o valor final acompanha o tamanho da entrega. " : ""}Não é um orçamento fechado: é o ponto de partida da conversa. A equipe ajusta com você o que entra, o prazo e a forma de pagamento.${temTrafego ? " A verba dos anúncios é paga direto à Meta, à parte." : ""}${r.projeto === "evento" ? " Se o evento for em outra cidade, o deslocamento é combinado à parte." : ""}${r.projeto === "site" ? " O domínio (o endereço do site) fica no seu nome." : ""}</p>
        <ul>${c.linhas.map((l) => `<li>${esc(l.nome)}</li>`).join("")}${ehMensal ? "<li>Relatório do mês e aprovação de tudo pelo celular</li>" : ""}</ul>
      </section>
      ${c.cabe ? `<section class="cabe" aria-label="Versão que cabe no orçamento">
        <h3>Uma versão que cabe em “${esc(orc)}”</h3>
        <p>A mesma proposta, enxugada para começar agora: <b>${reais(c.cabe.min)} a ${reais(c.cabe.max)} por mês</b>. Quando o retorno aparecer, a gente completa o resto.</p>
        <ul>${c.cabe.linhas.map((l) => `<li>${esc(l.nome)}</li>`).join("")}</ul></section>` : ""}
      ${c.unico && c.cabeNoOrcamento === false ? `<section class="cabe" aria-label="Começar menor">
        <h3>Cabe no seu momento</h3>
        <p>Dá para começar por uma versão menor do projeto e completar depois. Na conversa, a equipe mostra o melhor recorte para “${esc(orc)}”.</p></section>` : ""}
      <section class="bloco recado" aria-label="Recado do atendimento" style="--cor:#ff4d6d">
        <div class="recado-topo"><span class="rosto">${AVATAR("balcao", "#ff4d6d")}</span><div><b>Balcão</b><small>atendimento da creat.MTT</small></div></div>
        <p>${esc(recadoBalcao(c))}</p>
      </section>
      <section class="bloco passos3" aria-label="Como seguimos">
        <h3>Como seguimos, sem compromisso</h3>
        <ol class="ideias">
          <li>Você toca no botão abaixo e o resumo chega à creat.MTT pelo WhatsApp.</li>
          <li>Uma conversa rápida para ajustar o que entra, o prazo e o investimento.</li>
          <li>Você recebe a proposta final por escrito e só começa quando aprovar.</li>
        </ol>
      </section>
      <a class="zap" id="zap" href="${esc(zap)}" target="_blank" rel="noopener">${ICO_ZAP}Falar com a creat.MTT no WhatsApp</a>
      <p class="zap-nota">O WhatsApp abre com o seu resumo já escrito. É só tocar em enviar. Na conversa, a equipe mostra trabalhos já entregues pela casa.</p>
      <section class="bloco">
        <h3>${tituloIdeias} ${esc(r.empresa)}</h3>
        <p>${["alimentos", "industria"].includes(r.ramo) && !avulso() ? "Revendedor e mercado compram prova de que o produto sai. Estes vídeos são essa prova." : "Do Faísca e do Verbo, a partir das suas respostas."}</p>
        <ol class="ideias">${ideias.map((t) => `<li>${esc(t)}</li>`).join("")}</ol>
      </section>
      ${ehMensal ? `<section class="bloco">
        <h3>Como a creat acompanha, de perto</h3>
        <p>Calendário do mês para você aprovar, reunião por vídeo toda semana, pasta compartilhada com todos os arquivos e relatório no fim do mês. ${r.captacao === "cliente" ? "Vocês gravam com roteiro e enquadramento desenhados por nós." : "Na imersão, a equipe vai até vocês; se for outra cidade, o deslocamento é combinado antes."}</p>
      </section>` : ""}
      ${avulso() ? `<section class="bloco">
        <h3>Depois do projeto, presença todo mês</h3>
        <p>Quem começa com um projeto costuma seguir com a gestão mensal: cronograma do mês, Reels premium, criação, edição e o Instagram cuidado de perto. Dá para incluir isso na mesma conversa.</p>
      </section>` : ""}
      <section class="bloco tambem" aria-label="Também fazemos">
        <h3>A creat.MTT também faz</h3>
        <ul class="chips">${PROJETOS.filter((x) => x.v !== "nao_sei" && x.v !== r.projeto).map((x) => `<li><span aria-hidden="true">${x.ico}</span>${esc(x.t)}</li>`).join("")}</ul>
      </section>
      <p class="aviso-envio">${gravou ? "✓ Suas respostas chegaram à equipe." : "Não consegui enviar daqui agora; o botão do WhatsApp leva tudo à creat.MTT."}</p>
      <div class="fecho">
        <div class="logo-fecho" id="logoFecho" role="img" aria-label="creat.MTT STUDIO"></div>
        <p>Vídeos com cara de cinema para negócios de verdade.</p>
      </div>
      <button class="refazer" id="refazer" type="button">Refazer com outras escolhas</button>`;
    mostrar("resultado");
    SOM.pronto();
    $("#zap").addEventListener("click", () => SOM.escolha());
    const fecho = $("#logoFecho");
    const io = new IntersectionObserver((ent) => {
      if (ent.some((e) => e.isIntersecting)) { io.disconnect(); LOGO.animar(fecho, { som: true }).catch(() => {}); }
    }, { threshold: 0.6 });
    io.observe(fecho);
    $("#refazer").addEventListener("click", () => { io.disconnect(); refeito = true; i = passos().findIndex((p) => p.id === "projeto"); history.pushState({ passo: i }, ""); mostrar("quiz"); render(); });
  }

  abertura();
})();
