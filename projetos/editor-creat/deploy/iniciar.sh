#!/usr/bin/env bash
# Sobe motor (API), worker(s) e site no mesmo contêiner. Se um cair, o contêiner sai e a hospedagem reinicia.
# O dono só precisa definir: EDITOR_SENHA (a senha da casa), EDITOR_ANTHROPIC_KEY e EDITOR_CEREBRO=anthropic.
# Os segredos internos (token motor<->site, segredo da sessão) são gerados no primeiro boot e guardados em /dados.
set -euo pipefail
DADOS="${EDITOR_DADOS:-/dados}"; mkdir -p "$DADOS"; chmod 700 "$DADOS"
SEG="$DADOS/.segredos"
if [ ! -f "$SEG" ]; then
  umask 077
  { echo "MOTOR_TOKEN=$(head -c 32 /dev/urandom | base64 | tr -d '/+=\n')"; echo "EDITOR_SEGREDO_SESSAO_GERADO=$(head -c 32 /dev/urandom | base64 | tr -d '/+=\n')"; } > "$SEG"
fi
set -a; . "$SEG"; set +a
MOTOR_PORTA="${MOTOR_PORTA:-8787}"
export EDITOR_AMBIENTE=producao   # o cérebro falso da conversa nunca vale aqui (motor/config.py)
export MOTOR_URL="http://127.0.0.1:${MOTOR_PORTA}" MOTOR_TOKEN="${MOTOR_TOKEN}" EDITOR_SEGREDO_SESSAO="${EDITOR_SEGREDO_SESSAO:-$EDITOR_SEGREDO_SESSAO_GERADO}" MOTOR_HOST=127.0.0.1
if [ -z "${EDITOR_SENHA_HASH:-}" ]; then
  : "${EDITOR_SENHA:?defina EDITOR_SENHA (a senha da casa, 10+ caracteres) nas variáveis da hospedagem}"
  EDITOR_SENHA_HASH="$(cd /app/projetos/editor-creat/apps/web && node scripts/gerar-senha.mjs "$EDITOR_SENHA" | sed -n 's/^EDITOR_SENHA_HASH=//p')"
  export EDITOR_SENHA_HASH
fi
unset EDITOR_SENHA
cd /app/projetos/editor-creat/services/motor
# A memória da casa (regras que o dono ensinou, casos aprovados, estudos de caso) mora no volume e sobrevive a cada deploy.
# A do git (imagem) é juntada a cada boot. Se a junção falhar, o motor sobe com a memória do git e avisa no log.
export EDITOR_MEMORIA="${EDITOR_MEMORIA:-$DADOS/memoria}"
# Threads do BLAS/OpenMP: UMA por processo (21/12). Com o EDITOR_THREADS (8) aqui, o OpenBLAS pedia 8 threads em cada Python, o
# contêiner (teto de 1000 processos/threads) recusava e a limpeza de voz travava para sempre. Whisper, onnxruntime e a escuta
# passam o número delas explicitamente.
BLAS_T="${EDITOR_BLAS_THREADS:-1}"
export OPENBLAS_NUM_THREADS="$BLAS_T" OMP_NUM_THREADS="$BLAS_T" NUMEXPR_NUM_THREADS="$BLAS_T"
# O MKL é só do Whisper (CTranslate2), e o número de threads dele vem DAQUI, não do cpu_threads: com 1 a transcrição ficava 2x mais lenta.
export MKL_NUM_THREADS="${EDITOR_THREADS:-2}"
# Thread de OpenMP que espera dorme em vez de girar: com a cota de CPU do contêiner, girar gasta a cota de quem trabalha.
export OMP_WAIT_POLICY="${OMP_WAIT_POLICY:-passive}"
# Cada job num processo próprio, com vigia de travamento e reserva de tarefas (motor/isolado.py, 21/12).
export EDITOR_JOB_ISOLADO="${EDITOR_JOB_ISOLADO:-1}"
python -m motor.memoria.semear || { echo "AVISO: não consegui juntar a memória no volume; usando a do repositório nesta subida" >&2; unset EDITOR_MEMORIA; }
(python -m motor.modelos || echo "AVISO: modelos locais não baixaram agora; o editor tenta de novo no primeiro filme" >&2) & disown   # recorte de pessoa e voz; disown: o "wait -n" do fim não pode contar este (ele termina e derrubaria o contêiner)
EDITOR_BACKUP_AGENDAR=1 uvicorn motor.api.app:criar --factory --host 127.0.0.1 --port "$MOTOR_PORTA" --no-access-log &   # sem log de acesso: o caminho do link do cliente leva o token
for i in $(seq 1 60); do curl -fsS -o /dev/null -H "authorization: Bearer $MOTOR_TOKEN" "http://127.0.0.1:${MOTOR_PORTA}/v1/saude" && break; sleep 0.5; done   # banco criado antes dos workers
# Espelho do material ligado (EDITOR_ESPELHO=1, só com o "pode" do dono): um worker só para ele, e os da edição não o pegam.
# Assim um upload de GB para o Cloudflare nunca segura montagem nem ingest.
if [ "${EDITOR_ESPELHO:-0}" = "1" ]; then
  for i in $(seq 1 "${EDITOR_WORKERS:-2}"); do python -m motor.worker --sem espelho & done
  nice -n 10 python -m motor.worker --etapas espelho &
else
  for i in $(seq 1 "${EDITOR_WORKERS:-2}"); do python -m motor.worker & done
fi
cd /app/projetos/editor-creat/apps/web
npx next start -H 0.0.0.0 -p "${PORT:-3000}" &
wait -n
exit 1
