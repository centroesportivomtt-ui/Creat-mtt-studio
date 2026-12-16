"""Onda 7, frente de áudio (16/12): a raiz dos 3 bloqueios de áudio do Super Kal (p_89aa45e10e), que reprovaram V1, V4, V7, V8 e V9
pelos MESMOS pontos. Ordem do dono de 16/12: defeito que a conferência sabe medir é medido ANTES de existir versão, com a MESMA
régua; e se a régua mede errado, conserta-se a régua, provado no filme real. Cada teste falha no código anterior e passa no novo.

1. fala_cortada «muito» (C03 44,37/44,46 s): (a) quem corta não aplicava a régua 4 da conferência (voz ativa no corte + palavra
   não ouvida no mix); (b) fecho de 16/12: a régua 2 dizia "voz ativa" numa PAUSA só com o barulho da loja (janela sem contraste:
   fala baixa em lugar barulhento). Com o piso da fonte inteira (p10 do envelope de 10 ms do arquivo: -37,1 dBFS) o corte em
   44,46 s é calmo; o mix real da V9 (áudio do v9.mp4) passa na fala_cortada da conferência. O envelope embutido abaixo é o REAL
   de C03 (40,0 a 47,5 s; `audio_vales.envelope` do áudio da fonte, 0,1 dB).
2. fala colada em OUTRA pessoa (diálogo): o resolvedor conhece a régua do diálogo da conferência (`colada_em_outra`).
3. voz_externa: apoio com conversa no som direto entra mudo, decidido no resolvedor com a régua 1b da conferência (também no filme
   sem fala; no diálogo "varias" não, a conferência aceita o som da própria cena).
4. tom_sala_sem_voz (fecho de 16/12): a régua media a automação de nível da cama (6,84 dB na V9) e o ronco grave do carro (2,71 dB
   parado) como se fossem sílaba. A régua nova (`qa.modulacao_db`) mede a modulação de sílaba: banda de fala e sem o nível lento.
   A cama NÃO é mais mexida para caber na régua (a 1a versão subia a cama 10 a 20 dB sob as fontes silenciosas).
Os testes `*_real` usam o áudio da fonte baixado em /tmp/claude-0/onda7 (só leitura do projeto real) e são pulados sem ele."""
from __future__ import annotations

import json
import pathlib

import numpy as np
import pytest

from motor.etapas import audio_vales as AV
from motor.etapas.qa import fala_cortada as FC

REAL = pathlib.Path("/tmp/claude-0/onda7")
SR16 = 16000

# envelope REAL de C03 (Super Kal 15/12) de 40,0 a 47,5 s, com as palavras alinhadas da análise (41,0 a 47,3 s)
ENV_C03 = json.loads(
    '{"db":[-28.2,-34.7,-34.7,-37.4,-37.4,-36.3,-40.3,-37.6,-39.1,-38.2,-36.3,-38.5,-37.8,-39.4,-37.2,-35.0,-37.3,-37.9,-'
    '38.0,-36.6,-36.1,-36.4,-39.3,-38.9,-37.3,-33.5,-21.1,-18.8,-18.1,-19.0,-17.8,-17.2,-20.1,-20.6,-19.3,-17.3,-16.0,-17'
    '.2,-16.8,-16.9,-18.5,-18.8,-19.6,-21.2,-20.9,-21.2,-20.7,-20.0,-21.0,-20.5,-20.2,-20.6,-21.1,-21.6,-21.3,-21.4,-20.6'
    ',-20.3,-20.2,-19.8,-19.0,-18.5,-20.1,-20.7,-22.7,-23.7,-21.9,-22.9,-23.2,-24.5,-26.6,-27.4,-28.4,-31.1,-29.0,-25.9,-'
    '22.9,-23.6,-30.0,-35.9,-37.0,-38.2,-40.0,-40.5,-41.7,-39.4,-24.3,-20.1,-20.5,-19.7,-22.4,-24.3,-27.7,-26.3,-26.3,-27'
    '.0,-24.7,-24.9,-32.7,-36.0,-39.5,-37.9,-31.7,-25.7,-22.6,-22.8,-21.5,-25.8,-27.8,-31.7,-35.8,-38.1,-29.5,-25.9,-22.3'
    ',-21.4,-21.0,-19.6,-21.1,-31.1,-34.4,-35.4,-35.2,-34.7,-33.3,-28.8,-23.3,-20.5,-20.0,-20.0,-21.5,-22.4,-23.3,-23.6,-'
    '23.6,-25.4,-24.7,-25.2,-25.2,-26.1,-28.7,-32.8,-35.6,-38.6,-39.0,-38.8,-40.3,-41.0,-38.3,-35.8,-29.4,-27.2,-25.0,-20'
    '.7,-20.1,-21.0,-20.1,-19.7,-20.6,-24.5,-33.6,-35.1,-35.5,-42.0,-39.8,-40.5,-39.0,-40.6,-37.5,-27.7,-24.2,-22.8,-25.8'
    ',-24.1,-26.8,-27.0,-27.3,-29.0,-32.8,-37.1,-37.8,-40.0,-39.0,-41.0,-38.7,-38.8,-39.7,-33.7,-37.7,-24.8,-23.4,-20.9,-'
    '20.2,-19.8,-17.2,-19.2,-20.1,-20.6,-23.2,-24.8,-28.8,-25.9,-25.4,-24.8,-24.4,-21.3,-18.6,-19.3,-20.4,-19.4,-27.7,-35'
    '.3,-34.0,-36.8,-40.1,-37.1,-36.3,-29.8,-25.3,-20.8,-21.0,-21.8,-22.3,-24.1,-34.4,-31.6,-33.4,-32.3,-33.0,-34.3,-31.5'
    ',-21.6,-18.0,-16.9,-16.9,-16.4,-15.8,-16.5,-18.2,-19.0,-19.7,-18.8,-18.2,-20.2,-21.3,-22.0,-22.3,-22.4,-24.8,-25.1,-'
    '25.0,-25.7,-26.0,-25.3,-27.4,-27.2,-30.6,-32.2,-34.8,-36.7,-35.7,-40.1,-38.8,-37.9,-39.6,-39.1,-40.4,-34.7,-32.7,-28'
    '.3,-29.4,-26.6,-26.1,-25.7,-25.4,-30.6,-38.2,-40.7,-41.8,-41.8,-40.8,-39.1,-39.9,-29.5,-28.5,-25.2,-25.0,-23.6,-25.0'
    ',-26.4,-27.4,-27.6,-31.5,-37.0,-37.3,-38.7,-37.4,-38.0,-37.6,-37.8,-38.8,-38.2,-30.8,-30.9,-25.5,-24.9,-24.6,-24.6,-'
    '25.5,-24.4,-23.8,-26.2,-28.0,-29.7,-32.6,-35.2,-36.1,-38.1,-35.2,-38.0,-36.3,-32.6,-31.2,-26.7,-27.6,-29.2,-27.9,-30'
    '.5,-27.2,-26.9,-27.1,-28.1,-29.8,-28.8,-28.3,-27.8,-30.3,-34.5,-33.2,-34.6,-34.3,-34.4,-36.5,-36.2,-37.2,-35.1,-35.3'
    ',-38.5,-37.9,-36.9,-35.7,-33.8,-28.5,-26.4,-26.8,-27.2,-27.2,-29.0,-29.1,-28.3,-28.9,-27.9,-26.6,-27.5,-27.7,-26.3,-'
    '28.3,-28.5,-27.2,-29.1,-29.6,-30.2,-30.5,-29.7,-27.7,-27.3,-27.1,-26.6,-27.5,-27.7,-27.0,-26.7,-27.0,-27.8,-26.7,-28'
    '.0,-26.7,-28.3,-29.7,-29.3,-32.0,-32.8,-33.7,-35.4,-35.0,-32.7,-34.5,-35.0,-34.5,-33.0,-31.9,-28.9,-29.0,-30.4,-29.1'
    ',-31.3,-27.3,-28.9,-30.1,-33.2,-32.8,-35.1,-31.9,-34.4,-34.9,-35.3,-32.0,-35.6,-36.7,-37.2,-36.5,-36.2,-38.7,-38.9,-'
    '36.8,-36.0,-37.2,-34.2,-35.0,-37.7,-34.7,-35.5,-36.7,-35.3,-36.5,-34.5,-33.4,-33.5,-36.7,-36.5,-35.0,-35.9,-34.1,-33'
    '.5,-34.0,-35.2,-33.5,-33.2,-35.6,-34.3,-35.5,-35.0,-34.1,-36.1,-33.6,-34.9,-35.3,-37.3,-33.9,-35.9,-36.3,-34.4,-35.1'
    ',-33.5,-35.5,-32.9,-34.7,-35.6,-36.0,-36.4,-35.6,-35.7,-34.9,-35.7,-34.8,-35.4,-33.5,-35.6,-34.8,-34.2,-34.1,-32.3,-'
    '35.9,-32.4,-31.0,-30.1,-28.9,-27.1,-26.7,-26.2,-26.7,-25.9,-26.6,-26.8,-24.6,-22.4,-20.7,-18.4,-15.9,-15.7,-17.3,-17'
    '.5,-20.1,-23.5,-24.8,-27.3,-27.9,-27.0,-24.8,-24.5,-21.9,-23.2,-29.1,-32.6,-32.1,-32.6,-34.3,-32.5,-32.0,-32.2,-34.4'
    ',-32.9,-33.6,-31.9,-24.9,-24.4,-25.5,-25.1,-24.6,-23.4,-24.1,-23.9,-30.0,-28.8,-25.3,-26.8,-27.5,-27.4,-26.5,-26.8,-'
    '28.3,-29.6,-30.2,-30.6,-32.1,-32.2,-33.4,-33.0,-32.5,-33.0,-26.5,-25.5,-24.3,-28.4,-23.7,-24.8,-23.5,-23.1,-22.6,-21'
    '.0,-19.6,-19.6,-18.0,-18.6,-18.9,-21.3,-23.5,-27.1,-25.8,-30.7,-27.4,-27.5,-30.5,-30.1,-30.7,-31.8,-28.8,-32.1,-29.3'
    ',-27.6,-28.1,-29.4,-23.7,-19.3,-18.0,-16.3,-14.9,-15.9,-18.7,-20.6,-19.0,-18.8,-20.0,-18.7,-19.0,-18.9,-20.5,-18.4,-'
    '18.9,-20.5,-21.3,-21.5,-23.5,-26.6,-25.2,-23.2,-26.5,-20.9,-20.5,-23.0,-25.8,-28.0,-27.7,-28.1,-29.0,-30.0,-29.3,-30'
    '.4,-29.5,-29.8,-29.6,-27.3,-30.5,-29.6,-31.0,-29.5,-30.4,-28.0,-28.6,-27.2,-29.3,-29.0,-30.1,-32.4,-28.5,-28.9,-30.0'
    ',-31.8,-30.0,-28.4,-30.6,-27.0,-29.4,-28.9,-30.7,-29.7,-28.3,-29.3,-30.5,-29.4,-31.0,-28.9,-27.7,-32.6,-29.7,-28.2,-'
    '28.5,-27.4,-29.9,-28.9,-29.5,-27.5,-27.9,-29.1,-27.8,-29.6,-27.1,-28.6,-28.4,-30.0,-28.3,-30.7,-27.4,-29.8,-27.9,-26'
    '.6,-27.7,-28.9,-28.6,-27.7,-27.5,-27.0,-27.4,-24.1,-22.9,-22.9,-22.3,-24.8,-27.6,-28.6,-25.5,-26.3,-28.6,-27.7,-29.7'
    ',-23.0,-20.9,-16.6,-13.4,-14.5,-14.8,-14.7,-14.1,-16.1,-16.8,-15.4,-13.7,-11.9,-11.6,-14.2,-14.0,-15.8,-15.7,-19.5,-'
    '25.4,-25.8,-28.2,-24.7,-27.3,-27.8,-26.5,-24.7,-24.2,-23.7,-23.5,-21.0,-17.2,-18.1,-19.1,-20.6,-17.9,-17.1,-18.9,-19'
    '.4,-18.9,-18.3,-20.0,-20.5,-19.1,-19.9,-18.9,-20.3,-20.3,-21.5,-23.0,-22.0,-24.7,-24.5,-24.6,-23.1],"db_hf":[-45.1,-'
    '47.6,-47.4,-50.5,-49.1,-50.5,-52.7,-50.7,-53.3,-52.0,-52.3,-49.6,-50.4,-51.5,-50.2,-48.7,-49.1,-48.1,-47.9,-48.7,-47'
    '.4,-48.2,-51.3,-50.4,-48.8,-42.4,-38.1,-37.7,-37.9,-34.3,-30.5,-33.0,-37.6,-41.1,-38.1,-34.1,-30.3,-30.5,-34.8,-33.0'
    ',-33.2,-34.6,-33.5,-36.7,-39.0,-33.6,-31.5,-31.9,-32.0,-32.5,-32.8,-30.5,-34.1,-39.7,-37.0,-32.6,-33.3,-33.3,-33.7,-'
    '38.1,-33.0,-33.0,-31.8,-33.9,-33.3,-34.4,-35.9,-38.3,-38.1,-47.1,-52.7,-53.2,-51.8,-50.1,-45.7,-40.7,-37.1,-42.5,-43'
    '.7,-46.1,-46.0,-45.1,-45.9,-46.8,-49.1,-50.6,-36.1,-36.1,-38.8,-47.9,-48.8,-46.4,-41.9,-43.5,-44.0,-40.0,-38.8,-49.8'
    ',-54.7,-55.2,-55.2,-54.7,-51.2,-42.0,-40.0,-37.5,-38.0,-41.1,-43.0,-44.1,-41.4,-44.1,-48.5,-41.5,-36.6,-31.7,-33.9,-'
    '35.7,-45.5,-54.5,-55.5,-55.4,-56.1,-56.0,-54.7,-48.9,-41.2,-36.6,-35.5,-36.2,-36.1,-36.6,-33.4,-33.8,-34.0,-34.9,-35'
    '.2,-35.7,-36.2,-38.3,-47.7,-54.3,-54.5,-53.4,-47.0,-48.2,-47.9,-51.0,-47.2,-50.3,-50.4,-47.9,-49.7,-48.8,-46.5,-44.6'
    ',-44.5,-44.6,-46.5,-50.7,-53.6,-56.3,-55.0,-55.2,-54.5,-56.5,-54.9,-54.7,-53.5,-44.6,-47.6,-42.0,-48.0,-43.2,-47.1,-'
    '49.0,-50.5,-51.3,-48.8,-48.1,-48.3,-50.5,-50.1,-50.2,-49.2,-50.4,-52.3,-53.6,-56.2,-50.2,-49.0,-49.4,-45.9,-45.9,-45'
    '.4,-42.7,-41.1,-43.9,-45.8,-47.8,-48.2,-48.2,-45.8,-44.5,-46.0,-45.4,-43.2,-45.5,-45.4,-48.9,-53.0,-55.5,-52.9,-54.4'
    ',-55.3,-53.4,-51.9,-52.1,-46.7,-45.2,-45.1,-43.0,-41.8,-46.7,-53.9,-52.9,-55.4,-56.2,-55.7,-55.6,-52.2,-38.5,-33.2,-'
    '33.4,-33.8,-34.0,-30.6,-33.2,-34.0,-34.6,-35.7,-34.4,-31.2,-33.6,-33.3,-35.1,-35.2,-37.4,-37.7,-40.6,-40.0,-42.8,-42'
    '.3,-40.6,-42.5,-41.3,-51.0,-52.4,-50.1,-47.9,-48.4,-48.2,-48.1,-49.6,-52.7,-52.7,-53.0,-53.1,-49.5,-47.1,-54.9,-49.7'
    ',-48.4,-50.1,-47.9,-54.1,-55.5,-55.9,-57.5,-56.4,-54.0,-54.1,-56.1,-47.2,-47.3,-44.2,-42.3,-41.1,-41.8,-44.4,-47.4,-'
    '50.9,-51.6,-50.1,-51.5,-49.0,-50.0,-50.9,-51.1,-51.8,-52.5,-53.9,-51.9,-49.7,-50.1,-47.4,-46.8,-47.3,-45.7,-45.4,-45'
    '.2,-44.8,-46.4,-52.5,-53.1,-53.8,-55.3,-54.7,-47.3,-51.3,-52.7,-49.1,-48.5,-45.2,-45.8,-49.4,-47.3,-50.0,-46.6,-47.1'
    ',-46.7,-47.4,-48.4,-48.9,-48.5,-48.7,-46.3,-45.1,-43.3,-40.1,-41.9,-42.3,-42.4,-41.3,-49.2,-52.3,-49.7,-52.3,-50.8,-'
    '51.5,-52.7,-49.0,-46.4,-41.7,-41.0,-47.4,-51.0,-51.4,-50.9,-50.6,-50.1,-51.1,-48.9,-49.9,-50.4,-49.3,-51.7,-50.6,-52'
    '.1,-51.9,-50.5,-52.5,-52.3,-51.1,-49.6,-49.3,-52.2,-49.7,-49.3,-50.4,-49.4,-50.9,-48.9,-49.0,-48.3,-48.7,-46.3,-42.9'
    ',-44.5,-44.4,-44.5,-42.8,-43.5,-44.6,-43.4,-42.1,-43.5,-45.1,-46.4,-46.6,-46.0,-45.1,-44.0,-47.3,-46.1,-44.9,-45.2,-'
    '47.9,-47.6,-46.2,-45.5,-44.9,-47.6,-49.4,-50.1,-48.9,-45.5,-50.5,-52.1,-53.1,-53.7,-54.4,-54.2,-52.7,-53.0,-53.0,-53'
    '.7,-52.8,-53.8,-53.1,-53.0,-52.4,-52.7,-51.7,-51.6,-52.4,-50.6,-51.4,-51.8,-51.4,-52.5,-52.5,-51.7,-51.8,-52.2,-52.6'
    ',-42.8,-48.7,-51.3,-52.1,-51.8,-47.8,-51.8,-52.3,-51.6,-51.6,-51.9,-52.2,-50.9,-52.7,-52.5,-53.4,-51.2,-50.3,-51.8,-'
    '51.6,-52.1,-51.0,-50.5,-46.9,-50.2,-52.3,-50.0,-50.4,-50.1,-52.2,-53.0,-52.3,-52.0,-51.1,-50.1,-50.7,-50.1,-50.2,-50'
    '.5,-51.7,-50.2,-47.5,-42.2,-43.8,-43.2,-43.3,-41.8,-39.3,-39.7,-38.1,-38.4,-38.4,-36.6,-37.0,-38.7,-39.4,-43.8,-46.4'
    ',-47.4,-47.1,-46.4,-44.4,-48.3,-48.1,-47.1,-46.1,-47.8,-48.4,-49.3,-49.2,-49.8,-50.5,-49.2,-49.6,-50.3,-50.0,-48.7,-'
    '48.3,-41.0,-41.6,-40.2,-41.3,-42.5,-41.6,-41.3,-44.4,-47.8,-48.3,-46.9,-48.0,-47.4,-46.9,-46.5,-47.2,-47.6,-48.0,-47'
    '.2,-47.1,-48.1,-46.8,-48.0,-48.5,-44.1,-47.6,-45.7,-44.2,-44.0,-45.0,-44.6,-44.4,-38.6,-36.8,-38.9,-40.2,-41.2,-39.5'
    ',-41.0,-42.3,-43.8,-43.4,-45.1,-45.2,-45.4,-45.6,-45.7,-46.4,-45.7,-46.0,-45.3,-46.3,-46.3,-45.2,-45.7,-44.9,-44.6,-'
    '44.1,-39.7,-34.6,-32.7,-31.7,-33.5,-32.3,-32.3,-35.3,-34.1,-34.8,-35.9,-35.8,-35.1,-37.4,-39.3,-40.1,-41.0,-41.9,-42'
    '.1,-41.3,-44.3,-44.5,-43.9,-42.3,-42.9,-43.7,-44.2,-42.8,-44.1,-46.9,-46.8,-47.8,-47.3,-47.2,-47.1,-46.1,-46.3,-47.3'
    ',-47.0,-45.4,-47.1,-45.9,-46.4,-47.1,-47.2,-46.5,-46.2,-43.8,-47.6,-47.2,-46.6,-47.0,-48.2,-47.0,-47.6,-46.7,-46.6,-'
    '46.6,-46.9,-46.6,-44.8,-46.8,-46.7,-46.3,-46.5,-46.6,-46.5,-46.3,-45.7,-46.2,-45.9,-45.6,-45.5,-45.6,-46.1,-45.9,-46'
    '.1,-45.9,-46.3,-45.7,-45.0,-46.1,-44.2,-45.6,-46.5,-44.2,-46.6,-45.0,-45.2,-45.5,-44.8,-45.2,-45.3,-44.5,-45.6,-45.4'
    ',-44.6,-45.0,-45.5,-44.0,-42.8,-41.5,-39.8,-39.3,-40.2,-43.6,-44.7,-43.7,-43.7,-44.1,-43.6,-45.3,-44.3,-44.1,-40.7,-'
    '40.1,-39.5,-40.5,-37.7,-38.6,-36.6,-37.9,-39.0,-37.5,-37.5,-35.1,-35.8,-36.2,-36.9,-37.3,-41.0,-40.6,-41.1,-40.7,-39'
    '.5,-39.6,-40.4,-40.6,-40.3,-38.9,-41.1,-41.9,-41.9,-41.0,-41.0,-39.6,-39.7,-40.4,-41.3,-38.3,-38.9,-40.3,-39.9,-40.3'
    ',-41.9,-41.8,-42.5,-41.7,-43.6,-42.8,-42.1,-43.1,-43.8,-44.1,-44.5,-43.8,-44.4,-43.3],"db_cheio":[-27.7,-32.3,-34.0,'
    '-36.6,-35.2,-35.5,-37.3,-36.0,-38.1,-37.5,-34.1,-34.8,-34.5,-35.6,-35.8,-34.8,-36.2,-37.1,-37.2,-35.5,-35.1,-33.8,-3'
    '8.4,-38.5,-36.3,-32.4,-20.5,-18.4,-17.6,-18.2,-17.9,-16.9,-18.7,-20.3,-18.8,-16.7,-15.7,-16.9,-16.4,-16.4,-18.2,-17.'
    '9,-19.0,-20.2,-19.3,-19.2,-20.0,-18.4,-19.8,-19.9,-19.4,-19.5,-20.5,-20.4,-20.0,-20.8,-19.5,-19.0,-19.2,-19.0,-18.6,'
    '-17.8,-19.8,-19.4,-22.4,-22.3,-20.5,-21.6,-22.1,-22.4,-24.0,-24.9,-26.2,-27.7,-27.1,-25.1,-22.1,-22.1,-26.6,-32.5,-3'
    '3.3,-36.1,-39.4,-38.4,-38.1,-35.1,-23.4,-19.4,-20.0,-19.2,-21.8,-22.3,-26.7,-24.2,-24.3,-25.1,-23.7,-23.1,-27.6,-30.'
    '9,-36.0,-33.5,-28.8,-24.7,-21.3,-21.8,-19.8,-24.2,-23.0,-27.4,-34.3,-35.2,-27.7,-22.2,-21.6,-20.8,-20.2,-18.6,-20.6,'
    '-26.9,-32.2,-31.5,-30.3,-32.2,-31.5,-28.4,-22.6,-20.0,-19.5,-20.1,-21.2,-21.9,-22.7,-22.4,-22.5,-24.7,-24.5,-24.8,-2'
    '5.0,-25.3,-27.2,-27.3,-31.1,-31.5,-35.4,-36.3,-36.9,-36.8,-35.1,-34.7,-28.8,-26.7,-24.1,-19.5,-20.0,-20.7,-19.9,-19.'
    '3,-20.5,-23.9,-31.4,-31.6,-33.8,-39.1,-36.9,-38.3,-36.4,-37.4,-36.2,-27.4,-23.5,-22.5,-25.3,-23.6,-26.4,-26.4,-27.2,'
    '-28.1,-31.1,-35.3,-35.9,-36.4,-36.7,-38.6,-37.9,-36.6,-37.4,-32.2,-36.2,-24.1,-23.0,-20.6,-20.0,-19.6,-16.9,-19.0,-1'
    '9.8,-20.4,-22.9,-24.2,-27.7,-25.0,-24.4,-24.3,-23.8,-21.0,-18.4,-19.2,-20.2,-19.2,-27.4,-33.2,-33.5,-35.1,-39.5,-34.'
    '8,-34.4,-28.7,-25.3,-20.3,-21.1,-21.6,-21.7,-23.9,-33.9,-30.1,-31.5,-30.9,-31.2,-32.2,-29.8,-21.2,-17.9,-16.7,-16.9,'
    '-16.3,-15.7,-16.4,-18.3,-18.8,-19.2,-18.9,-18.2,-19.9,-21.1,-21.6,-22.1,-22.1,-24.5,-24.0,-24.8,-25.0,-25.6,-24.7,-2'
    '6.5,-26.9,-29.5,-30.9,-31.3,-35.8,-33.8,-38.9,-38.0,-36.2,-40.1,-37.7,-39.2,-33.3,-31.6,-27.8,-28.9,-26.3,-25.6,-25.'
    '1,-25.1,-29.8,-36.3,-40.2,-41.4,-40.8,-40.5,-37.3,-38.6,-29.2,-27.6,-25.1,-24.7,-22.9,-25.2,-25.9,-26.9,-27.1,-31.3,'
    '-34.6,-36.2,-38.4,-36.8,-37.4,-36.9,-37.0,-36.9,-36.2,-28.8,-29.8,-24.9,-24.2,-24.2,-24.3,-25.1,-23.8,-22.7,-25.8,-2'
    '7.2,-28.2,-29.5,-31.0,-33.7,-35.8,-31.4,-35.3,-34.2,-31.5,-30.0,-25.6,-27.3,-28.2,-27.7,-30.0,-26.9,-26.7,-25.9,-26.'
    '0,-28.3,-24.4,-28.5,-25.7,-28.3,-30.4,-25.7,-31.6,-30.1,-28.0,-34.0,-32.6,-32.8,-29.1,-28.4,-35.2,-33.6,-32.7,-30.8,'
    '-30.6,-26.7,-25.3,-25.3,-25.8,-25.8,-26.6,-26.8,-25.1,-27.7,-24.9,-26.1,-26.3,-26.0,-24.9,-27.7,-27.3,-24.8,-26.6,-2'
    '8.4,-28.3,-29.4,-28.0,-25.6,-26.3,-26.0,-25.3,-27.8,-27.1,-23.9,-26.4,-25.3,-23.6,-26.9,-26.7,-25.9,-27.3,-27.9,-28.'
    '3,-31.3,-31.3,-33.1,-34.1,-32.8,-30.9,-32.0,-30.2,-30.4,-29.6,-29.6,-27.4,-28.5,-26.9,-27.5,-29.4,-25.8,-27.7,-28.9,'
    '-31.6,-29.3,-32.2,-28.7,-32.7,-33.6,-32.9,-31.0,-34.0,-35.4,-35.3,-32.2,-36.0,-36.4,-36.8,-33.5,-33.5,-35.3,-31.8,-3'
    '3.5,-32.6,-28.7,-31.8,-33.6,-34.2,-33.2,-33.0,-31.1,-28.7,-29.0,-28.9,-31.2,-30.5,-31.8,-31.0,-30.5,-29.0,-31.8,-32.'
    '3,-33.5,-32.2,-30.6,-31.6,-32.7,-32.4,-29.1,-33.6,-34.1,-34.3,-33.0,-33.4,-35.2,-31.6,-33.6,-31.5,-31.5,-29.3,-32.5,'
    '-32.9,-33.0,-33.4,-33.3,-34.6,-34.5,-32.8,-32.6,-30.2,-32.6,-33.6,-33.4,-32.9,-31.4,-27.8,-35.1,-31.5,-29.8,-28.5,-2'
    '7.2,-26.1,-26.0,-25.2,-25.6,-24.9,-24.8,-26.2,-23.6,-21.7,-20.2,-18.3,-15.8,-15.6,-17.1,-17.4,-19.5,-23.0,-24.5,-26.'
    '8,-27.0,-25.9,-23.8,-24.1,-21.2,-22.3,-27.6,-30.0,-30.5,-30.3,-32.8,-30.8,-29.6,-28.5,-30.7,-28.8,-32.6,-29.3,-23.3,'
    '-22.7,-24.6,-24.2,-23.6,-22.7,-22.4,-23.2,-28.9,-28.5,-24.5,-25.4,-25.9,-26.4,-25.5,-26.3,-27.6,-28.7,-29.9,-28.0,-3'
    '0.6,-30.9,-30.7,-30.1,-30.5,-31.2,-25.3,-24.9,-23.3,-27.7,-23.0,-23.1,-22.8,-22.8,-22.1,-20.5,-18.9,-19.1,-17.1,-18.'
    '4,-18.2,-20.9,-22.0,-26.1,-24.4,-29.3,-26.3,-26.2,-29.4,-28.6,-29.2,-30.2,-28.1,-29.0,-28.5,-24.2,-26.3,-28.5,-22.4,'
    '-19.3,-17.7,-16.2,-14.7,-15.4,-18.6,-20.2,-18.7,-18.0,-19.3,-18.2,-18.5,-18.2,-19.1,-18.3,-18.2,-19.5,-20.4,-20.2,-2'
    '1.4,-26.0,-23.5,-22.1,-26.0,-19.2,-19.9,-22.2,-25.1,-26.2,-25.9,-25.1,-28.4,-26.9,-26.5,-29.4,-26.1,-27.9,-27.5,-25.'
    '6,-29.8,-28.0,-29.1,-29.3,-29.2,-25.8,-28.9,-25.3,-28.4,-26.4,-28.6,-32.4,-26.4,-27.9,-28.7,-31.1,-28.8,-25.6,-28.7,'
    '-25.0,-28.0,-28.1,-28.2,-28.1,-27.1,-28.3,-29.0,-27.6,-27.9,-27.6,-27.1,-29.9,-27.4,-26.0,-27.3,-26.8,-28.4,-28.2,-2'
    '7.7,-26.7,-27.2,-28.3,-23.7,-27.1,-24.9,-27.0,-25.0,-28.7,-26.5,-27.5,-26.9,-28.4,-27.0,-24.7,-26.4,-28.0,-27.3,-26.'
    '0,-25.4,-26.6,-26.5,-23.0,-20.9,-21.5,-21.5,-23.1,-26.1,-26.8,-24.1,-25.2,-26.5,-25.5,-27.7,-20.3,-20.4,-15.8,-12.9,'
    '-14.4,-14.3,-14.0,-14.0,-15.4,-15.3,-14.4,-13.5,-11.5,-11.6,-14.0,-13.9,-15.7,-14.8,-17.1,-23.7,-24.2,-26.1,-21.8,-2'
    '5.4,-25.6,-23.1,-23.4,-21.3,-21.5,-22.9,-20.3,-16.7,-17.6,-17.7,-19.7,-17.3,-16.4,-17.6,-18.1,-18.8,-16.8,-18.5,-19.'
    '6,-16.8,-17.8,-17.9,-18.0,-19.9,-20.1,-21.3,-20.9,-21.1,-21.5,-20.1,-21.2],"piso":-38.33,"alto":-18.11,"limiar":-29.'
    '23,"limiar_hf":-47.2,"de":40.0,"pal":[[41.12,41.2,"já"],[41.2,41.48,"baixa"],[41.5,41.61,"uma"],[41.66,42.0,"pessoa"'
    '],[42.0,42.24,"nota"],[42.3,42.63,"10,"],[42.67,42.76,"uma"],[42.83,43.14,"pessoa"],[43.14,43.27,"que"],[43.27,43.37'
    ',"eu"],[43.37,43.7,"estimo"],[43.7,44.28,"muito"],[44.87,44.91,"e"],[44.91,45.05,"é"],[45.07,45.13,"o"],[45.23,45.41'
    ',"primo"],[45.49,45.59,"que"],[45.59,45.65,"a"],[45.65,46.01,"gente"],[46.01,46.11,"tem"],[46.83,46.88,"de"],[46.94,'
    '47.26,"coração"]]}'
)


def _env_c03() -> tuple[dict, list]:
    d = ENV_C03
    n = 5600
    env = {}
    for k in ("db", "db_hf", "db_cheio"):
        arr = np.full(n, d["piso"] - 10.0)
        a = int(round(d["de"] * 100))
        arr[a:a + len(d[k])] = d[k]
        env[k] = arr
    env.update({k: d[k] for k in ("piso", "alto", "limiar", "limiar_hf")})
    env["piso_r2"] = PISO_FONTE_C03       # o p10 do envelope de 10 ms no ARQUIVO inteiro (a003.wav), medido em 16/12
    return env, [[a, b, w, 1.0] for a, b, w in d["pal"]]


PISO_FONTE_C03 = -37.12                   # fala_cortada.piso_da_fonte(envelope_db(a003.wav)): o barulho da loja


# ================================================================ 1. fala cortada: a régua 2 e a régua 4 do lado de quem corta
@pytest.mark.parametrize("corte,versoes,no_corte", [(44.37, "V8", -6.7), (44.46, "V9 (conserto)", -4.5)])
def test_regua2_pausa_da_loja_nao_e_voz_ativa(corte, versoes, no_corte):
    """C03 «estimo muito | e é o primo»: 0,59 s de loja entre as palavras, sem F0 de 44,22 a 44,62 s. A janela de 1,6 s tem só
    8,4 dB de contraste (fala baixa em lugar barulhento) e a régua 2 supunha "fala corrida": voz ATIVA (o -6,7 / -4,5 dB que a
    conferência gravou). Com o piso da fonte inteira (-37,1 dBFS) o corte é calmo. Sem o piso (a régua de antes): ativo."""
    env, pal = _env_c03()
    antes = dict(env, piso_r2=None)
    m0 = AV.medir_corte(antes, corte)
    assert m0["ativo"] is True and m0["no_corte_db"] == pytest.approx(no_corte, abs=0.6), m0      # o número da conferência
    m = AV.medir_corte(env, corte)
    assert m["ativo"] is False and m["piso_fonte_db"] == pytest.approx(-37.1, abs=0.05), (versoes, m)
    assert AV.fim_passa(env, corte, pal)[0], versoes                       # passa nas 4 réguas (a 4 pessimista incluída)
    assert not AV.fim_passa(antes, corte, pal)[0]                          # a de antes reprovava pela régua 4


def test_regua2_fala_que_segue_depois_do_corte_continua_ativa():
    """O piso da fonte não abre buraco: corte DENTRO da fala na mesma janela sem contraste (dentro de «muito», 44,00 e 44,10 s; no
    começo de «é», 45,00 s) continua ativo, com o piso da fonte emprestado (a mesma janela que deixou 44,46 s calmo)."""
    env, _pal = _env_c03()
    for t in (44.00, 44.10, 45.00):
        m = AV.medir_corte(env, t)
        assert m["ativo"] is True and "piso_fonte_db" in m, (t, m)


def test_fim_em_muito_fica_onde_esta_e_ok():
    """O fim pedido em «muito» (V8: 44,37 s) agora passa como está: "ok" (antes da régua 2 consertada: `colada`, sem vale)."""
    env, pal = _env_c03()
    r = AV.ajustar_fim(env, 44.37, piso=44.28 - AV.PALAVRA_DENTRO, pal=pal, estender=True, prox=44.87)
    assert r["como"] == "ok" and r["s"] == pytest.approx(44.37), r
    assert AV.motivos_do_fim(env, 44.37, pal) == []


def test_pontos_de_fim_que_passam_em_c03_voltam():
    """O revisor contou: com a régua 4 pessimista e a régua 2 de antes, de 40,10 a 47,39 s só 1 fim passava (quase todo corte de
    loja virava `colada`). Com o piso da fonte, a régua 4 pessimista quase não perde ponto contra a régua 4 desligada."""
    env, pal = _env_c03()
    ks = [k / 100 for k in range(4010, 4740)]
    desligada = sum(AV.fim_passa(env, t, pal, ouvida=None)[0] for t in ks)
    agora = sum(AV.fim_passa(env, t, pal)[0] for t in ks)
    antes = sum(AV.fim_passa(dict(env, piso_r2=None), t, pal)[0] for t in ks)
    assert antes <= 2 and agora >= 0.85 * desligada and agora >= 40, (antes, agora, desligada)     # medido: 1 -> 49 (de 54)


@pytest.mark.skipif(not (REAL / "fontes" / "a003.wav").exists(), reason="sem o caso real baixado")
def test_regua2_no_audio_real_de_c03():
    """No áudio REAL da fonte (a003.wav, 16 kHz), com a função da conferência (`medir_fim`): o piso da fonte é -37,1 dBFS e os
    cortes da V8 (44,37 s) e da V9 (44,46 s) ficam calmos; sem o piso, ativos (o que a conferência gravou no qa_v9)."""
    from motor.etapas.montagem.comum import ler_audio
    x = ler_audio(REAL / "fontes" / "a003.wav", sr=SR16)
    x = x.mean(1) if x.ndim == 2 else x
    pf = FC.piso_da_fonte(FC.envelope_db(np.asarray(x, np.float32), SR16))
    assert pf == pytest.approx(PISO_FONTE_C03, abs=0.05)
    for t, nc in ((44.37, -6.7), (44.46, -4.5)):
        m0, m = FC.medir_fim(x, SR16, t), FC.medir_fim(x, SR16, t, pf)
        assert m0["ativo"] and m0["no_corte_db"] == pytest.approx(nc, abs=0.05) and not m["ativo"], (t, m0, m)


# ================================================================ 2. diálogo: a régua da conferência do lado de quem corta
def _dois_falantes(tmp_path):
    """A fala com voz grave (120 Hz) até 2,00 s; 30 ms depois (menos que os 150 ms da régua 1) a outra pessoa (230 Hz) começa."""
    from tests.test_qa_fala import _voz
    rng = np.random.default_rng(3)
    x = (0.0005 * rng.standard_normal(int(5.0 * SR16))).astype(np.float32)
    for a, d, f0 in ((0.50, 1.50, 120.0), (2.03, 1.60, 230.0)):
        v = _voz(d, f0, 0.3, SR16)
        x[int(a * SR16):int(a * SR16) + len(v)] += v
    pal = [[0.50, 1.20, "olha", 1.0], [1.25, 2.00, "aqui", 1.0], [2.03, 2.80, "verdade", 1.0], [2.85, 3.63, "sim", 1.0]]
    return x, pal


def test_comeco_colado_em_outra_pessoa_vai_para_o_vale_do_dialogo(tmp_path):
    """Antes o começo da fala da outra pessoa (colada 30 ms depois) voltava `colada` "logo depois do vale" e a conferência
    reprovava ("fora do vale"). Agora: o corte no vale que `corte_no_vale` e `palavra_dentro` da conferência aceitam."""
    x, pal = _dois_falantes(tmp_path)
    env = AV.envelope(x, SR16)
    assert not any(AV.inicio_passa(env, k / 100)[0] for k in range(190, 210))    # régua 1: nenhum começo passa (é o caso)
    antes = AV.ajustar_inicio(env, 2.03 - 0.06, teto=2.03 + AV.PALAVRA_DENTRO, pal=pal, estender=lambda *a: False, ant=2.00)
    assert antes["como"] == "colada"                                            # sem a régua do diálogo: colada (o de antes)
    r = AV.ajustar_inicio(env, 2.03 - 0.06, teto=2.03 + AV.PALAVRA_DENTRO, pal=pal, estender=lambda *a: False, ant=2.00,
                          dialogo=lambda lado, corte: True)
    assert r["como"] == "dialogo", r
    assert FC.corte_no_vale(env, r["s"], "inicio")[0] and FC.palavra_dentro(pal, r["s"], r["s"], "inicio")[0], r
    assert 2.00 <= r["s"] <= 2.04, r


def test_vale_do_dialogo_nunca_leva_a_palavra_da_outra_pessoa():
    """C03 41,50 s («já baixa» é da outra pessoa, assinatura 0,01): o vale do diálogo mais perto que a conferência aceita, 0,45 s
    para trás, é 41,01 s, e levaria «já baixa». O piso é o fim da palavra anterior: fica colada (e com o motivo) em vez disso.
    A raiz medida: o vale real (41,44 a 41,47 s) cai 10 a 40 ms antes do fim de «baixa» no alinhador (41,48 s)."""
    env, pal = _env_c03()
    r = AV.ajustar_inicio(env, 41.50 - 0.06, teto=41.50 + AV.PALAVRA_DENTRO, pal=pal, estender=lambda *a: False, ant=41.48,
                          dialogo=lambda lado, corte: True)
    assert r["como"] == "colada" and r["s"] >= 41.48, r
    assert FC.corte_no_vale(env, 41.46, "inicio")[0] and not FC.palavra_dentro(pal, 41.46, 41.46, "inicio")[0]


def test_resolvedor_no_dialogo_corta_no_vale_e_a_conferencia_aprova(monkeypatch, tmp_path, dados):
    """Material sintético da casa (tests/vale_sintetico.py, «câmera | aqui» colados 40 ms, a outra voz pela assinatura): antes a
    peça saía `colada`; agora sai no vale do diálogo, sem colada, e a conferência `fala_cortada` de verdade aprova."""
    from tests import vale_sintetico as VS
    from tests.test_resolvedor_vale import _conferir, _dialogo
    an, wav = VS.montar(tmp_path)
    m = {"pasta": tmp_path, "an": an, "wav": wav, "cat": VS.catalogo(an), "ouvido": AV.ouvido()}
    edl = _dialogo(m, monkeypatch, False, [["F01.3"]])
    v = edl["voz"][0]
    assert v["s1"] <= 6.99 and "aqui" not in v["texto"].split() and not v.get("colada"), v
    c = _conferir(m, edl, tmp_path)
    assert c["ok"], c["detalhe"]


def test_ponta_colada_que_a_conferencia_reprova_vai_para_o_portao(tmp_path):
    """A ponta que fica colada e reprovaria na conferência sai do resolvedor em `origem.cortes_vale.reprovaveis` (fala, ponta,
    fonte, tempo e a régua), para o portão segurar antes de montar. Material sintético: F01.10 «velho», murmúrio colado 80 ms depois."""
    from b_sintetico import TRILHAS

    from motor.etapas import resolvedor
    from motor.memoria.loja import Loja
    from tests import vale_sintetico as VS
    an, _wav = VS.montar(tmp_path)
    loja = Loja()
    edl = resolvedor.resolver(VS.direcao([["F01.10"]]), VS.catalogo(an), [an], loja.modelo("evento-reel"), TRILHAS,
                              vocabulario=loja.vocabulario(), ouvido=AV.ouvido())
    rep = edl["origem"]["cortes_vale"].get("reprovaveis") or []
    assert rep and rep[0]["fala"] == "F01.10" and rep[0]["ponta"] == "fim" and "a conferência reprova" in rep[0]["motivo"], rep
    assert edl["voz"][0].get("colada")


# ================================================================ 3. som direto de apoio com conversa: mudo antes de montar
class _Ouvido:
    def __init__(self, audios):
        self.audios = audios

    def __call__(self, chave):
        return None

    def audio(self, chave):
        return self.audios.get(chave)


def _resolvedor_falso(audios, confirmados=()):
    from motor.etapas import resolvedor
    r = object.__new__(resolvedor.Resolvedor)
    r.ouvido = _Ouvido(audios)
    r.d = {"qa": {"vozes_confirmadas": list(confirmados)}} if confirmados else {}
    r.avisos = []
    r._fontes = lambda usadas: {f: {"chave": f"{f}.mov", "audio": f"{f}.wav", "offset": 0.0} for f in usadas}
    return r


def _fonte_com_conversa():
    """10 s de sala (-60 dB) com 1,2 s de conversa (voz sintética a 180 Hz) de 3,0 a 4,2 s."""
    from tests.test_qa_fala import _voz
    rng = np.random.default_rng(9)
    x = (0.001 * rng.standard_normal(10 * SR16)).astype(np.float32)
    v = _voz(1.2, 180.0, 0.05, SR16)
    x[3 * SR16:3 * SR16 + len(v)] += v
    return x


def test_apoio_com_conversa_entra_mudo_e_o_resto_fica():
    from motor.etapas import resolvedor
    r = _resolvedor_falso({"C04.wav": _fonte_com_conversa()})
    planos = [{"id": "P00", "fonte": "C04", "t0": 0.0, "t1": 2.0, "s0": 2.5, "vel": 1.0, "som_direto_db": -20},   # pega a conversa
              {"id": "P01", "fonte": "C04", "t0": 2.0, "t1": 4.0, "s0": 6.0, "vel": 1.0, "som_direto_db": -20},   # só sala
              {"id": "P02", "fonte": "C04", "t0": 4.0, "t1": 6.0, "s0": 1.0, "vel": 1.0, "som_direto_db": None}]
    resolvedor.Resolvedor._som_direto_sem_conversa(r, planos)
    assert planos[0]["som_direto_db"] is None and planos[1]["som_direto_db"] == -20 and planos[2]["som_direto_db"] is None
    assert r._som_mudo[0]["fonte"] == "C04" and r._som_mudo[0]["voz"][0][0] == pytest.approx(3.0, abs=0.1), r._som_mudo
    assert any("entra mudo" in a for a in r.avisos)


def test_no_dialogo_o_som_da_cena_nao_e_silenciado_aqui():
    """16/12 (fecho; revisão): no diálogo ("varias") a conferência aceita o som direto da PRÓPRIA cena (cena_do_som_direto, com a
    sincronia que a montagem só mede depois). O resolvedor não silencia: quem julga é o portão (e o conserto, que deixa o apoio
    mudo se a conversa voltar). A exceção `qa.vozes_confirmadas` saiu: a direção não tem "qa" (nunca disparava em produção)."""
    from motor.etapas import resolvedor
    r = _resolvedor_falso({"C04.wav": _fonte_com_conversa()})
    r.vozes = "varias"
    planos = [{"id": "P00", "fonte": "C04", "t0": 0.0, "t1": 2.0, "s0": 2.5, "vel": 1.0, "som_direto_db": -20}]
    resolvedor.Resolvedor._som_direto_sem_conversa(r, planos)
    assert planos[0]["som_direto_db"] == -20 and not getattr(r, "_som_mudo", None)
    r.vozes = "uma"
    resolvedor.Resolvedor._som_direto_sem_conversa(r, planos)
    assert planos[0]["som_direto_db"] is None


def test_filme_sem_fala_tambem_passa_pela_regua_do_som_direto():
    """16/12 (fecho; revisão: "o conserto de raiz de voz_externa só roda dentro de `_planos`, o caminho com fala"): o EDL do filme
    sem fala (sem_fala.resolver põe som direto em todo plano com áudio) sai com o apoio de conversa mudo e a marca na origem."""
    from motor.etapas import resolvedor
    r = _resolvedor_falso({"C04.wav": _fonte_com_conversa()})
    edl = {"origem": {"avisos": r.avisos}, "planos": [
        {"id": "P00", "fonte": "C04", "t0": 0.0, "t1": 2.0, "s0": 2.5, "vel": 1.0, "som_direto_db": -18},
        {"id": "P01", "fonte": "C04", "t0": 2.0, "t1": 4.0, "s0": 6.0, "vel": 1.0, "som_direto_db": -18}]}
    out = resolvedor.Resolvedor._sem_fala_sem_conversa(r, edl)
    assert out["planos"][0]["som_direto_db"] is None and out["planos"][1]["som_direto_db"] == -18
    assert out["origem"]["som_direto_mudo"][0]["fonte"] == "C04" and any("entra mudo" in a for a in out["origem"]["avisos"])


def test_a_regua_do_som_direto_e_a_da_conferencia():
    """Mesma função, mesmo piso: `conversa_no_som_direto` devolve exatamente os trechos da régua 1b de `qa.voz_externa`."""
    from motor import audio_fala
    from motor.etapas.qa import voz_externa as VE
    x = _fonte_com_conversa()
    piso = AV.piso_f0(x)
    lv = audio_fala.f0_serie(x, SR16)[2]
    assert piso == pytest.approx(float(np.percentile(lv, 10)))
    ts, f, lv2 = audio_fala.f0_serie(VE._trecho(x, SR16, 2.5, 4.5), SR16)
    assert AV.conversa_no_som_direto(x, piso, 2.5, 2.0) == VE.voz_continua(ts, f, lv2, piso) != []


@pytest.mark.skipif(not (REAL / "edl_v9.json").exists(), reason="sem o caso real baixado")
def test_som_direto_da_v9_real_bate_com_a_conferencia():
    """Os 6 planos com som direto da V9: o resolvedor acha a conversa nos MESMOS 4 planos e nos mesmos trechos que a conferência
    (P00, P05, P11, P16) e deixa P04 e P06 com som."""
    from motor.etapas.montagem.comum import ler_audio
    edl = json.loads((REAL / "edl_v9.json").read_text())
    conferencia = {"P00": [(50.85, 51.35), (52.89, 53.41)], "P05": [(9.25, 9.67)], "P11": [(33.01, 33.51)],
                   "P16": [(70.15, 70.63), (71.95, 72.63)]}
    memo = {}
    achou = {}
    for p in edl["planos"]:
        if p.get("som_direto_db") is None:
            continue
        f = p["fonte"]
        if f not in memo:
            x = ler_audio(REAL / "fontes" / f"a00{f[-1]}.wav", sr=SR16)
            memo[f] = (x, AV.piso_f0(x))
        x, piso = memo[f]
        voz = AV.conversa_no_som_direto(x, piso, p["s0"], (p["t1"] - p["t0"]) * float(p.get("vel") or 1.0))
        if voz:
            achou[p["id"]] = [(round(p["s0"] + a, 2), round(p["s0"] + b, 2)) for a, b in voz]
    assert achou == conferencia


# ================================================================ 4. tom_sala_sem_voz: a régua mede sílaba, não o nível da cama
# a V9 real: peças de voz (id, fonte, t0, t1) e o nível que a cama queria sob cada uma (mont_v9.json audio.cama.alvos_pecas_db)
PECAS_V9 = [("B2.0.0", "C01", 2.6087, 5.3987), ("B3.0.0", "C01", 5.6522, 9.5922), ("B3.1.0", "C01", 9.6222, 12.9982),
            ("B5.0.0", "C03", 18.3209, 20.9809), ("B6.0.0", "C03", 21.2843, 25.5343), ("B7.0.0", "C04", 26.1426, 28.9026),
            ("B8.0.0", "C04", 30.4904, 37.0604), ("B9.0.0", "C04", 37.447, 39.907), ("B10.0.0", "C04", 40.4904, 41.5604),
            ("B10.0.1", "C04", 41.5604, 43.3104)]
ALVOS_V9 = {"B2.0.0": -36.0, "B3.0.0": -36.0, "B3.1.0": -36.0, "B5.0.0": -48.5, "B6.0.0": -42.5, "B7.0.0": -60.0, "B8.0.0": -54.0,
            "B9.0.0": -54.0, "B10.0.0": -54.0, "B10.0.1": -54.0}
DUR_V9, ANTES_V9 = 46.5604, -50.9


def _regua_antiga(x, sr):
    """A régua de antes de 16/12 (desvio do envelope de 50 ms em banda cheia), para provar o falso positivo."""
    x = x.mean(1) if x.ndim == 2 else x
    x = x[2 * sr:-2 * sr] if len(x) > 6 * sr else x
    h = int(0.05 * sr)
    n = len(x) // h
    return float(np.std(20 * np.log10(np.sqrt(np.mean(x[:n * h].reshape(n, h) ** 2, axis=1)) + 1e-9)))


def _ronco(n, nivel_db, seed=71):
    """Tom difuso de carro: ruído grave (passa-baixa de 45 Hz, 4a ordem: balança como o de C01) em dois canais, no nível (soma mono)."""
    from scipy.signal import butter, sosfilt

    from motor.etapas.montagem import mix as MX
    from motor.etapas.montagem.comum import SR
    rng = np.random.default_rng(seed)
    x = sosfilt(butter(4, 45, "low", fs=SR, output="sos"), rng.standard_normal((n, 2)), axis=0).astype(np.float32)
    return (x * 10 ** ((nivel_db - MX._rms_mono_db(x)) / 20)).astype(np.float32)


def _cama_v9(amb):
    """A cama da V9 como a montagem fez: o tom com a curva de nível por peça (mix._curva, os alvos relatados)."""
    from motor.etapas.montagem import mix as MX
    from motor.etapas.montagem.comum import SR
    n = len(amb)
    pecas = sorted([{"id": i, "fonte": f, "t0": t0, "t1": t1} for i, f, t0, t1 in PECAS_V9], key=lambda v: v["t0"])
    atual = MX._rms_mono_db(amb)
    alvo_t = np.maximum(MX._curva(MX._pontos_das_pecas(pecas, lambda v: ALVOS_V9.get(v["id"])), n), atual)
    assert float(alvo_t.max() - alvo_t.min()) == pytest.approx(14.9, abs=0.2)      # a faixa da curva da V9 (relatório)
    return (amb * (10 ** ((alvo_t - atual) / 20)).astype(np.float32)[:, None]).astype(np.float32), SR


def test_regua_nova_nao_confunde_o_nivel_da_cama_com_fala():
    """A curva da cama da V9 (de -50,9 a -36 dB) sobre um tom grave de carro: a régua antiga dava bem acima de 2,5 dB (a V9 real:
    6,84) e a conferência segurava; a régua nova (sílaba: banda de fala, sem o nível lento) fica abaixo de 1 dB."""
    from motor.etapas import qa as QA
    from motor.etapas.montagem.comum import SR
    amb = _ronco(int(round(DUR_V9 * SR)), ANTES_V9)
    cama, sr = _cama_v9(amb)
    assert _regua_antiga(cama, sr) > 2.5
    assert QA.modulacao_silaba(cama, sr) < 2.5 and QA.modulacao_silaba(amb, sr) < 2.5     # o C01 real: 0,38 e 0,37


def test_regua_nova_ouve_fala_inclusive_baixa_debaixo_do_tom():
    """A régua não afrouxou: fala (sílabas a ~5 por segundo na banda de fala) sozinha, e 12 dB ABAIXO do tom grave, continua
    acima de 2,5 dB (a régua antiga perdia a fala baixa: o desvio do tom grave dominava)."""
    from motor.etapas import qa as QA
    from tests.test_qa_fala import _voz
    sr = 16000
    rng = np.random.default_rng(5)
    fala = np.zeros(12 * sr, np.float32)
    t = 0.3
    while t < 11.5:                                         # sílabas de 0,12 a 0,22 s com vãos curtos: fala corrida
        d = float(rng.uniform(0.12, 0.22))
        v = _voz(d, float(rng.uniform(110, 190)), 0.3, sr)
        fala[int(t * sr):int(t * sr) + len(v)] += v
        t += d + float(rng.uniform(0.04, 0.10))
    assert QA.modulacao_silaba(fala, sr) > 2.5
    from scipy.signal import butter, sosfilt
    tom = sosfilt(butter(4, 45, "low", fs=sr, output="sos"), rng.standard_normal(len(fala))).astype(np.float32)
    tom = tom / np.sqrt(np.mean(tom ** 2)) * 0.05
    junto = tom + fala / np.sqrt(np.mean(fala ** 2)) * 0.05 * 10 ** (-12 / 20)
    assert QA.modulacao_silaba(junto, sr) > 2.5


def test_a_cama_nao_e_mais_entortada_para_caber_na_regua(monkeypatch):
    """A 1a versão da onda 7 (mix._cama_difusa) encolhia a curva para o topo e subia a cama 10 a 20 dB sob as fontes silenciosas
    (C04: -51 -> -40,9 dB, ronco de carro sob a loja). Agora a cama sai como sempre saiu: sob C04 fica no nível que o fundo dela pede."""
    from motor.etapas.montagem import mix as MX
    from motor.etapas.montagem.comum import SR
    assert not hasattr(MX, "_cama_difusa")
    fundos = {i: (a - MX.CAMA_FOLGA_DB if a < MX.TETO_CAMA_DB else -30.0) for i, a in ALVOS_V9.items()}
    monkeypatch.setattr(MX, "fundos_da_voz", lambda voz, pecas: {"pecas": fundos, "fontes": {"C01": -32.4, "C03": -49.5, "C04": -61.0}})
    n = int(round(DUR_V9 * SR))
    edl = {"duracao": DUR_V9, "voz": [{"id": i, "fonte": f, "s0": 0.0, "s1": t1 - t0, "t0": t0, "t1": t1} for i, f, t0, t1 in PECAS_V9],
           "tom_sala": {"fonte": "C01", "s0": 63.61, "s1": 65.64, "db": -48, "difuso": True}}
    nova, _rel = MX.casar_cama(_ronco(n, ANTES_V9), np.zeros(n, np.float32), edl, n)
    for i, _f, t0, t1 in PECAS_V9[5:]:                    # as peças de C04
        assert MX._rms_mono_db(nova[int((t0 + 0.2) * SR):int((t1 - 0.2) * SR)]) <= -48.0, i


@pytest.mark.skipif(not (REAL / "fontes" / "a001.wav").exists(), reason="sem o caso real baixado")
def test_cama_da_v9_real_reconstruida():
    """O tom difuso REAL (C01 63,61-65,64 s, `mix.tom_de_sala`) com a curva que a montagem da V9 relatou: 6,84 dB na régua
    antiga (o número da V9, reproduzido) e 2,71 dB o tom parado; na régua nova, 0,38 e 0,37 (limite 2,5)."""
    from motor.etapas import qa as QA
    from motor.etapas.montagem import mix as MX
    from motor.etapas.montagem.comum import SR

    class F:
        def audio(self, fid):
            return REAL / "fontes" / f"a00{fid[-1]}.wav"

        def offset(self, fid):
            return 0.0
    n = int(round(DUR_V9 * SR))
    amb, _ = MX.tom_de_sala({"duracao": DUR_V9, "tom_sala": {"fonte": "C01", "s0": 63.61, "s1": 65.64, "db": -48, "difuso": True}}, F(), n)
    cama, sr = _cama_v9(amb)
    assert _regua_antiga(amb, sr) == pytest.approx(2.71, abs=0.05) and _regua_antiga(cama, sr) == pytest.approx(6.84, abs=0.05)
    assert QA.modulacao_silaba(amb, sr) < 1.0 and QA.modulacao_silaba(cama, sr) < 1.0


@pytest.mark.skipif(not (REAL / "fontes" / "a003.wav").exists(), reason="sem o caso real baixado")
def test_regua_nova_ouve_a_fala_real_de_c03():
    """Fala REAL de C03 (40 a 52 s, a fala do Super Kal) no nível da cama: a régua nova reprova (5,3 dB), como a antiga (5,5)."""
    from motor.etapas import qa as QA
    from motor.etapas.montagem.comum import SR, ler_audio
    x = ler_audio(REAL / "fontes" / "a003.wav", sr=SR)
    x = x.mean(1) if x.ndim == 2 else x
    seg = x[40 * SR:52 * SR]
    seg = seg * (10 ** (-45 / 20) / (np.sqrt(np.mean(seg ** 2)) + 1e-9))
    assert QA.modulacao_silaba(seg, SR) > 4.0 and _regua_antiga(seg, SR) > 4.0
