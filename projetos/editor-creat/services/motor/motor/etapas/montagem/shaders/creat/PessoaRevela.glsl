// PessoaRevela — GLSL ES 3.00, shader da casa (creat.MTT), mesmo contrato do gl-transitions (transition(uv), getFromColor, getToColor)
// Author: Prisma (Creat Nuvem), derivado do LumaWipe de gre (gl-transitions 3.5.0, MIT; ver ../ORIGEM.md)
// License: MIT
// Description: A pessoa revela o próximo plano: o mapa `luma` (feito da máscara RVM da pessoa) diz onde o plano novo chega primeiro;
//              a frente anda do recorte da pessoa para fora, com uma borda que brilha no vermelho Aba 71
// Tags: wipe, luma, mask, person

// mapa de chegada: 0 = chega primeiro (a pessoa), 1 = chega por último (o canto mais longe dela)
uniform sampler2D luma;
// @range(0.001, 0.3) meia largura da frente, em unidades do mapa
uniform float suavidade; // = 0.06
// cor do aro da frente (vermelho Aba 71, #E5231B); alfa 0 desliga
uniform vec4 borda; // = vec4(0.898, 0.137, 0.106, 1.0)
// @range(0, 1) quanto o aro tinge a imagem no meio da frente
uniform float brilho; // = 0.55

vec4 transition(vec2 uv) {
  // onde este ponto está no mapa de chegada
  float l = texture(luma, uv).r;
  // a frente começa inteira antes de 0 e termina inteira depois de 1: sem pulo nas pontas
  float p = progress * (1.0 + 2.0 * suavidade) - suavidade;
  // 1 = o plano novo já chegou aqui
  float k = smoothstep(l - suavidade, l + suavidade, p);
  vec4 c = mix(getFromColor(uv), getToColor(uv), k);
  // aro: 1 no meio da frente, 0 longe dela
  float aro = 1.0 - abs(2.0 * k - 1.0);
  c.rgb = mix(c.rgb, borda.rgb, aro * aro * brilho * borda.a);
  return c;
}
