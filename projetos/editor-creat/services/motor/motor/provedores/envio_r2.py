"""Envio direto do navegador para o Cloudflare R2 (28/11): o navegador sobe o vídeo em partes por URLs pré-assinadas, sem passar
pelo servidor do editor; o servidor só abre, confere e fecha o envio (multipart do S3). Bucket de mídia: R2_MIDIA_BUCKET, ou o
mesmo bucket do backup (R2_BACKUP_BUCKET, "creat-editor-midia") se a variável não existir. Sem as chaves, `ligado()` é falso."""
from __future__ import annotations

import logging
import os
import threading

log = logging.getLogger("motor.envio_r2")

MIB = 1 << 20
PARTE_MIN, PARTE_MAX = 64 * MIB, 100 * MIB
# 09/12: o cliente pode pedir parte menor (celular: 16 MB, 2 em paralelo). 8 MiB de piso deixa folga sobre o mínimo do S3/R2
# (5 MiB por parte, menos a última); o pedido é arredondado para múltiplo de 1 MiB e nunca passa de PARTE_MAX.
PARTE_PEDIDO_MIN = 8 * MIB
MAX_PARTES = 9000
PARALELAS = 8
MAX_BYTES = 60 * (1 << 30)


ORIGEM_PADRAO = "https://creat-mtt-studio-production.up.railway.app"
# 09/12: sem CORS no bucket, o PUT do navegador é bloqueado (OPTIONS 403 "CORS not configured") e a tela ficava em 0% para sempre.
_CORS: dict = {"feito": False, "negado": False}
_CORS_TRAVA = threading.Lock()


def origens_do_site() -> list[str]:
    """EDITOR_ORIGEM_SITE (aceita várias, separadas por vírgula) ou a do Railway, mais o localhost do desenvolvimento."""
    bruto = os.environ.get("EDITOR_ORIGEM_SITE", "").strip()
    origens = [o.strip().rstrip("/") for o in bruto.split(",") if o.strip()] or [ORIGEM_PADRAO]
    return list(dict.fromkeys([*origens, "http://localhost:3000"]))


def regra_cors() -> dict:
    return {"ID": "editor-envio-direto", "AllowedOrigins": origens_do_site(), "AllowedMethods": ["PUT", "GET", "HEAD"],
            "AllowedHeaders": ["*"], "ExposeHeaders": ["ETag"], "MaxAgeSeconds": 3600}


def _codigo_erro(e: Exception) -> str:
    return str((getattr(e, "response", None) or {}).get("Error", {}).get("Code", "")) or type(e).__name__


def _mesma_regra(r: dict, alvo: dict) -> bool:
    chaves = ("AllowedOrigins", "AllowedMethods", "AllowedHeaders", "ExposeHeaders")
    return all(sorted(r.get(k) or []) == sorted(alvo[k]) for k in chaves) and int(r.get("MaxAgeSeconds") or 0) == alvo["MaxAgeSeconds"]


def garantir_cors(cliente, bucket: str) -> bool:
    """Põe no bucket a regra de CORS que o PUT do navegador precisa, uma vez por processo. Idempotente: se a regra já está lá, não
    regrava; regras de outros usos do bucket são mantidas. Sem permissão (AccessDenied, chave sem admin): guarda, avisa no log e
    segue; o site percebe o bloqueio na primeira parte e cai no tus. Devolve True se a regra está garantida."""
    if _CORS["feito"]:
        return True
    if _CORS["negado"]:
        return False
    with _CORS_TRAVA:
        if _CORS["feito"] or _CORS["negado"]:
            return _CORS["feito"]
        alvo = regra_cors()
        try:
            try:
                atuais = list(cliente.get_bucket_cors(Bucket=bucket).get("CORSRules") or [])
            except Exception as e:  # noqa: BLE001
                if _codigo_erro(e) in ("AccessDenied", "Forbidden", "403"):
                    raise
                atuais = []                                    # NoSuchCORSConfiguration: bucket sem regra nenhuma
            if any(_mesma_regra(r, alvo) for r in atuais):
                _CORS["feito"] = True
                return True
            outras = [r for r in atuais if r.get("ID") != alvo["ID"]]
            cliente.put_bucket_cors(Bucket=bucket, CORSConfiguration={"CORSRules": [*outras, alvo]})
            _CORS["feito"] = True
            log.info("CORS do bucket %s configurado para %s", bucket, ", ".join(alvo["AllowedOrigins"]))
            return True
        except Exception as e:  # noqa: BLE001 - nunca quebra o envio
            codigo = _codigo_erro(e)
            if codigo in ("AccessDenied", "Forbidden", "403"):
                _CORS["negado"] = True
                log.warning("sem permissão para configurar o CORS do bucket %s (%s): o navegador vai cair no envio tus. Configure no "
                            "painel do R2: origens %s, métodos PUT/GET/HEAD, expor ETag.", bucket, codigo, ", ".join(alvo["AllowedOrigins"]))
            else:
                log.warning("não consegui configurar o CORS do bucket %s (%s); tento de novo no próximo envio", bucket, codigo)
            return False


def bucket_midia() -> str:
    return (os.environ.get("R2_MIDIA_BUCKET") or os.environ.get("R2_BACKUP_BUCKET") or "").strip()


def ligado() -> bool:
    if not all(os.environ.get(n, "").strip() for n in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")) or not bucket_midia():
        return False
    try:
        import boto3  # noqa: F401
    except ModuleNotFoundError:
        return False
    return True


def tamanho_da_parte(total: int, pedido_mb: int | None = None) -> int:
    """Arquivo de até ~5 GB sobe em partes de 64 MB; maior, em partes maiores (até 100 MB), sempre múltiplo de 1 MiB e com no máximo
    9000 partes (limite do S3 é 10000). `pedido_mb` (celular) pede parte menor, entre PARTE_PEDIDO_MIN e PARTE_MAX."""
    if pedido_mb:
        parte = min(PARTE_MAX, max(PARTE_PEDIDO_MIN, int(pedido_mb) * MIB))
    else:
        parte = PARTE_MIN if total <= 8 * (1 << 30) else PARTE_MAX
    if -(-total // parte) > MAX_PARTES:
        parte = -(-total // MAX_PARTES // MIB + 1) * MIB
    return parte


class EnvioR2:
    def __init__(self, cliente=None, bucket: str | None = None):
        self.bucket = bucket or bucket_midia()
        if cliente is None:
            import boto3
            from botocore.config import Config as BotoConfig
            cliente = boto3.client(
                "s3", endpoint_url=f"https://{os.environ['R2_ACCOUNT_ID'].strip()}.r2.cloudflarestorage.com",
                aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"], aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
                region_name="auto", config=BotoConfig(retries={"max_attempts": 5, "mode": "adaptive"}, signature_version="s3v4"))
        self.s3 = cliente

    def garantir_cors(self) -> bool:
        return garantir_cors(self.s3, self.bucket)

    def iniciar(self, chave: str, tipo: str) -> str:
        return self.s3.create_multipart_upload(Bucket=self.bucket, Key=chave, ContentType=tipo or "application/octet-stream")["UploadId"]

    def url_parte(self, chave: str, upload_id: str, n: int, expira_s: int = 6 * 3600) -> str:
        return self.s3.generate_presigned_url("upload_part", Params={"Bucket": self.bucket, "Key": chave, "UploadId": upload_id, "PartNumber": int(n)},
                                              ExpiresIn=expira_s)

    def partes_enviadas(self, chave: str, upload_id: str) -> list[dict]:
        out, marca = [], 0
        while True:
            r = self.s3.list_parts(Bucket=self.bucket, Key=chave, UploadId=upload_id, PartNumberMarker=marca, MaxParts=1000)
            out += [{"n": int(p["PartNumber"]), "etag": p["ETag"], "tamanho": int(p["Size"])} for p in r.get("Parts") or []]
            if not r.get("IsTruncated"):
                return out
            marca = int(r["NextPartNumberMarker"])

    def concluir(self, chave: str, upload_id: str, partes: list[dict]) -> None:
        self.s3.complete_multipart_upload(Bucket=self.bucket, Key=chave, UploadId=upload_id, MultipartUpload={
            "Parts": [{"PartNumber": int(p["n"]), "ETag": p["etag"]} for p in sorted(partes, key=lambda x: int(x["n"]))]})

    def abortar(self, chave: str, upload_id: str) -> None:
        self.s3.abort_multipart_upload(Bucket=self.bucket, Key=chave, UploadId=upload_id)

    def tamanho(self, chave: str) -> int:
        return int(self.s3.head_object(Bucket=self.bucket, Key=chave)["ContentLength"])

    def url_leitura(self, chave: str, expira_s: int = 6 * 3600) -> str:
        return self.s3.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": chave}, ExpiresIn=expira_s)

    def apagar(self, chave: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=chave)
