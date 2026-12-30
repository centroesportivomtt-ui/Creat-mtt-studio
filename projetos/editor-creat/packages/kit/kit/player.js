// Ponte entre a página e o renderizador: window.__mk.montar(comp, {alfa}) e window.__mk.seek(t).
import { criarPalco } from "./nucleo.js";
import { carregarCortes } from "./fontes.js";
import fundo from "./modelos/fundo.js";
import gancho from "./modelos/gancho.js";
import legenda from "./modelos/legenda.js";
import chip from "./modelos/chip.js";
import transicao from "./modelos/transicao.js";
import hud from "./modelos/hud.js";
import fecho from "./modelos/fecho.js";
import heroi from "./modelos/heroi.js";
import abas from "./modelos/abas.js";
import gancho2 from "./modelos/gancho2.js";
import selo from "./modelos/selo.js";
import checklist from "./modelos/checklist.js";
import rotulo from "./modelos/rotulo.js";
import camadas from "./modelos/camadas.js";
import stats from "./modelos/stats.js";
import pilha from "./modelos/pilha.js";
import fecho2 from "./modelos/fecho2.js";
// linguagem "Em Revelação" (laboratório fotográfico)
import revelacao from "./modelos/revelacao.js";
import legenda_revelada from "./modelos/legenda_revelada.js";
import laboratorio from "./modelos/laboratorio.js";
import papel from "./modelos/papel.js";
// agenda da semana (reunião de alinhamento, 24/11)
import semana from "./modelos/semana.js";
// Maryna Biscoitos (25/11): legenda adesivo, carimbo do júri, ficha de receita e vitrine de produto
import legenda_adesivo from "./modelos/legenda_adesivo.js";
import carimbo from "./modelos/carimbo.js";
import receita from "./modelos/receita.js";
import vitrine from "./modelos/vitrine.js";
// formato tipografia cinética (referência estudada em 01/12): legenda cinética, cartão tipográfico e moldura de cartão
import legenda_cinetica from "./modelos/legenda_cinetica.js";
import cartao_tipo from "./modelos/cartao_tipo.js";
import moldura_cartao from "./modelos/moldura_cartao.js";
// formato "podcast dentro do cinema" (referência estudada em 01/12): legenda de duas vozes e chip de série
import legenda_cinema from "./modelos/legenda_cinema.js";
import chip_serie from "./modelos/chip_serie.js";
// formato "problema que é dom" (referência estudada em 01/12): cartões de número e relógio, palavra na tela, contorno e cores
import cartao_numero from "./modelos/cartao_numero.js";
import cartao_relogio from "./modelos/cartao_relogio.js";
import palavra_tela from "./modelos/palavra_tela.js";
import palavra_contorno from "./modelos/palavra_contorno.js";
import palavra_cores from "./modelos/palavra_cores.js";
// GSAP 3.15.1 (01/12): exemplo mínimo de SplitText por caractere
import legenda_letra from "./modelos/legenda_letra.js";
// formato "vida em jogo" (referência estudada em 01/12): minimapa da rota, interface de jogo da casa
import minimapa from "./modelos/minimapa.js";
// vinheta de assinatura (02/12): logo da creat.MTT animado (letras sobem, .MTT escrito, batida) + CTA
import fecho_logo from "./modelos/fecho_logo.js";
import gps_rota from "./modelos/gps_rota.js";
import segue_perfil from "./modelos/segue_perfil.js";
// onda 5 (16/12): blocos de fora reescritos (21st.dev, MIT: corte vertical, marca-texto, contador) e produto na palavra
import corte_vertical from "./modelos/corte_vertical.js";
import marca_texto from "./modelos/marca_texto.js";
import contador from "./modelos/contador.js";
import produto_palavra from "./modelos/produto_palavra.js";
// 22/12: elementos na tela com cara de editor humano (emoji, seta, círculo/sublinhado/risco, foto com moldura, adesivo, ícone)
import emoji from "./modelos/emoji.js";
import seta from "./modelos/seta.js";
import destaque from "./modelos/destaque.js";
import foto_flutuante from "./modelos/foto_flutuante.js";
import adesivo from "./modelos/adesivo.js";
import icone_linha from "./modelos/icone_linha.js";
// 22/12: receita gráfica do filme do açougue (coração, máscara de coração, texto de trás do balcão, lista escrita à mão)
import coracao from "./modelos/coracao.js";
import mascara_coracao from "./modelos/mascara_coracao.js";
import texto_balcao from "./modelos/texto_balcao.js";
import lista_mao from "./modelos/lista_mao.js";
// 22/12: contador de itens e cronômetro do filme de desafio, contagem ou lista numerada
import placar from "./modelos/placar.js";
import quadro_pedido from "./modelos/quadro_pedido.js";   // 30/12: o grafismo que o dono descreveu no pedido

const modelos = { fundo, gancho, legenda, chip, transicao, hud, fecho, heroi, abas, gancho2, selo, checklist, rotulo, camadas, stats, pilha, fecho2, revelacao, legenda_revelada, laboratorio, papel, semana, legenda_adesivo, carimbo, receita, vitrine, legenda_cinetica, cartao_tipo, moldura_cartao, legenda_cinema, chip_serie };
Object.assign(modelos, { cartao_numero, cartao_relogio, palavra_tela, palavra_contorno, palavra_cores, legenda_letra });
Object.assign(modelos, { minimapa });
Object.assign(modelos, { fecho_logo });
Object.assign(modelos, { gps_rota, segue_perfil });
Object.assign(modelos, { corte_vertical, marca_texto, contador, produto_palavra });
Object.assign(modelos, { emoji, seta, destaque, foto_flutuante, adesivo, icone_linha });
Object.assign(modelos, { coracao, mascara_coracao, texto_balcao, lista_mao });
Object.assign(modelos, { placar });
Object.assign(modelos, { quadro_pedido });

async function fontes() {
  await Promise.all([
    document.fonts.load('100px "Anton"'),
    document.fonts.load('500 40px "Inter"'),
    document.fonts.load('900 40px "Inter"'),
    document.fonts.load('300 40px "Inter Fino"', "ÇÃÉ"),
    document.fonts.load('400 40px "Inter Fino"', "ÇÃÉ"),
    document.fonts.load('700 40px "JetBrains Mono"'),
    document.fonts.load('900 40px "Montserrat"'),
    document.fonts.load('400 68px "Instrument Serif"', "çãé"),
    document.fonts.load('italic 400 68px "Instrument Serif"', "çãé"),
    document.fonts.load('400 38px "Special Elite"', "çãé"),
    document.fonts.load('400 60px "Caveat Brush"', "çãé"),
    document.fonts.load('400 60px "Lilita One"', "çãéÚ"),
    document.fonts.load('400 60px "Kaushan Script"', "çãé"),
  ]);
  await document.fonts.ready;
}

let palco = null;
window.__mk = {
  async montar(comp, opcoes = {}) {
    await fontes();
    await carregarCortes(comp);                  // 22/12: fontes pedidas por nome (props.fonte); cena sem elas não carrega nada
    palco = await criarPalco(comp, modelos, opcoes);
    palco.seek(0);
    return { duracao: palco.duracao, fps: palco.fps, w: palco.W, h: palco.H, cues: palco.cues, qa: palco.qa, zona: palco.zona };
  },
  seek(t) { palco.seek(t); },
};
window.__mkPronto = true;
