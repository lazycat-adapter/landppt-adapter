"""Prepare LandPPT's bind mounts, then launch the upstream process as UID 10001."""

import base64
import os
import runpy
import sys
from pathlib import Path

install_queue_backport = runpy.run_path(
    str(Path(__file__).resolve().with_name("queue_backport.py"))
)["install"]

UID = 10001
APP = Path("/app")
RUNTIME_DIRS = ("data", "uploads", "research_reports", "temp", "lib", "config", "pptx-render-spool")


def prepare_mounts():
    for name in RUNTIME_DIRS:
        directory = APP / name
        os.chown(directory, UID, UID, follow_symlinks=False)
        os.chmod(directory, 0o700)

    os.setgroups([])
    os.setgid(UID)
    os.setuid(UID)
    os.umask(0o077)
    # Keep one writable settings file shared by the web and queue processes.
    # The image .env contains example keys and would override edited settings.
    settings = APP / "config" / ".env"
    settings.touch(mode=0o600)
    env_file = APP / ".env"
    env_file.unlink(missing_ok=True)
    env_file.symlink_to(settings)


def ensure_bucket():
    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    client = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT_URL"],
        region_name=os.environ["S3_REGION"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
        config=Config(s3={"addressing_style": "path"}, retries={"mode": "standard"}),
    )
    bucket = os.environ["S3_BUCKET"]
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        client.create_bucket(Bucket=bucket)


def main():
    if sys.argv[1:] not in (["web"], ["worker"]):
        raise SystemExit("Usage: start.py {web|worker}")
    role = sys.argv[1]
    prepare_mounts()
    install_queue_backport(APP / "src" / "landppt")
    python = "/opt/venv/bin/python"
    if role == "web":
        password = base64.b64decode(os.environ.pop("INITIAL_PASSWORD_B64"), validate=True).decode()
        if not password:
            raise ValueError("Set the initial admin password during installation")
        os.environ["LANDPPT_BOOTSTRAP_ADMIN_PASSWORD"] = password
        ensure_bucket()
        command = [python, "run.py"]
    else:
        command = [python, "-m", "landppt.cli", "worker", "--queue", "default"]
    entrypoint = "/usr/local/bin/docker-entrypoint.sh"
    os.chdir(APP)
    os.execv(entrypoint, [entrypoint, *command])


if __name__ == "__main__":
    main()
