#!/usr/bin/env bash
# Publica o Ouvido GPU no Cloud Run (L4, escala a zero). Roda no Cloud Shell do dono.
set -euo pipefail
P=editor-creat; R=us-east4; S=creat-ouvido-gpu
gcloud config set project "$P" >/dev/null
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
if ! gcloud secrets describe ouvido-token >/dev/null 2>&1; then
  openssl rand -hex 32 | tr -d '\n' | gcloud secrets create ouvido-token --data-file=- --replication-policy=automatic
fi
NUM=$(gcloud projects describe "$P" --format='value(projectNumber)')
gcloud secrets add-iam-policy-binding ouvido-token --member="serviceAccount:${NUM}-compute@developer.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor >/dev/null
gcloud run deploy "$S" --source . --region "$R" --gpu 1 --gpu-type nvidia-l4 --no-gpu-zonal-redundancy \
  --cpu 4 --memory 16Gi --min-instances 0 --max-instances 1 --concurrency 1 --timeout 1800 \
  --allow-unauthenticated --set-secrets OUVIDO_TOKEN=ouvido-token:latest --quiet
URL=$(gcloud run services describe "$S" --region "$R" --format='value(status.url)')
echo "OUVIDO_GPU_URL=$URL"
curl -s "$URL/saude"; echo
