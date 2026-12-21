"""Motor do Editor creat.MTT: fila de jobs e etapas ingest -> analise -> catalogo -> direcao -> montagem -> qa -> entrega."""
__version__ = "0.1.0"

import os as _os

# 21/12 (prova 16, v49): a montagem roda planos (ffmpeg), camadas (Chromium) e voz (numpy + onnx) ao mesmo tempo; o OpenBLAS do
# numpy tentou abrir 8 linhas, o contêiner recusou ("pthread_create failed ... Resource temporarily unavailable") e a limpeza de
# voz travou para sempre. O BLAS do processo fica numa linha só (as contas grandes já vão para processos filhos com a sua conta).
for _k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    _os.environ.setdefault(_k, "1")
