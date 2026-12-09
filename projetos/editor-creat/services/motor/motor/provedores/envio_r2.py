"""Envio direto do navegador para o Cloudflare R2 (28/11): o navegador sobe o vídeo em partes por URLs pré-assinadas, sem passar
pelo servidor do editor; o servidor só abre, confere e fecha o envio (multipart do S3). Bucket de mídia: R2_MIDIA_BUCKET, ou o
mesmo bucket do backup (R2_BACKUP_BUCKET, "creat-editor-midia") se a variável não existir. Sem as chaves, `ligado()` é falso."""
from __future__ import annotations

import os

MIB = 1 << 20
PARTE_MIN, PARTE_MAX = 64 * MIB, 100 * MIB
MAX_PARTES = 9000
PARALELAS = 8
MAX_BYTES = 60 * (1 << 30)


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


def tamanho_da_parte(total: int) -> int:
    """Arquivo de até ~5 GB sobe em partes de 64 MB; maior, em partes maiores (até 100 MB), sempre múltiplo de 1 MiB e com no máximo
    9000 partes (limite do S3 é 10000)."""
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
