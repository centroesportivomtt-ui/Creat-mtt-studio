# Ouvido GPU da creat.MTT (Cloud Run + NVIDIA L4). O modelo large-v3 vai dentro da imagem: a instância liga e já ouve.
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.11/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.11/site-packages/nvidia/cudnn/lib
RUN python -c "from faster_whisper import download_model; print(download_model('large-v3', output_dir='/modelo'))"
ENV OUVIDO_CAMINHO_MODELO=/modelo OUVIDO_MODELO=large-v3
COPY app.py .
CMD exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1
