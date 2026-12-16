import os
import uuid

from flask import current_app, redirect, send_file


class S3Storage:
    """Stores files in a private, versioned S3 bucket (used on the AWS server)."""

    def __init__(self, bucket, region):
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self.client = boto3.client("s3", region_name=region, config=Config(signature_version="s3v4"))

    def save(self, key, data, content_type):
        response = self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
        return response.get("VersionId", "null")

    def download_response(self, key, version_id, filename, inline=False):
        disposition = "inline" if inline else "attachment"
        params = {
            "Bucket": self.bucket,
            "Key": key,
            "ResponseContentDisposition": f'{disposition}; filename="{filename}"',
        }
        if version_id and version_id != "null":
            params["VersionId"] = version_id
        # Temporary link that stops working after 5 minutes
        url = self.client.generate_presigned_url("get_object", Params=params, ExpiresIn=300)
        return redirect(url)

    def delete_versions(self, key, version_ids):
        for version_id in version_ids:
            if version_id and version_id != "null":
                self.client.delete_object(Bucket=self.bucket, Key=key, VersionId=version_id)
            else:
                self.client.delete_object(Bucket=self.bucket, Key=key)


class LocalStorage:
    """Stores files on local disk. Used on your laptop and in automated tests only."""

    def __init__(self, base_path):
        self.base_path = base_path
        os.makedirs(base_path, exist_ok=True)

    def _path(self, key, version_id):
        return os.path.join(self.base_path, key.replace("/", "_") + "__" + version_id)

    def save(self, key, data, content_type):
        version_id = uuid.uuid4().hex
        with open(self._path(key, version_id), "wb") as f:
            f.write(data)
        return version_id

    def download_response(self, key, version_id, filename, inline=False):
        return send_file(self._path(key, version_id), as_attachment=not inline, download_name=filename)

    def delete_versions(self, key, version_ids):
        for version_id in version_ids:
            path = self._path(key, version_id)
            if os.path.exists(path):
                os.remove(path)


def make_storage(config):
    if config["STORAGE_BACKEND"] == "s3":
        return S3Storage(config["S3_BUCKET"], config["AWS_REGION"])
    return LocalStorage(config["LOCAL_STORAGE_PATH"])


def get_storage():
    return current_app.extensions["storage"]
