#!/usr/bin/env python3
"""
Package the two AgentCore runtimes and upload them for the SAM template.

AgentCore Runtime runs Python code from a .zip in Amazon S3 on Linux ARM64. This
script builds one .zip per runtime (source code plus dependencies installed for
manylinux aarch64 / Python 3.13), uploads it to the stack's data bucket, and
prints the template parameters that point at the uploads:

    AgentCodeKey=runtimes/agent/<hash>.zip McpServerCodeKey=runtimes/neptune-mcp/<hash>.zip

The S3 key contains a hash of the inputs, so changing the code or dependencies
produces a new key and `sam deploy` updates the runtime.

Prerequisites: uv (https://docs.astral.sh/uv/), boto3, and a first `sam deploy`
so the data bucket exists.

USAGE:
    python agentcore/package_runtimes.py --region us-east-1
    python agentcore/package_runtimes.py --region us-east-1 --stack-name my-stack
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parent
PYTHON_VERSION = "3.13"  # Must match Runtime: PYTHON_3_13 in template.yaml
PLATFORMS = ["aarch64-manylinux2014", "aarch64-manylinux_2_17", "aarch64-manylinux_2_28"]

# name -> (source directory, {path in zip: source path relative to the directory})
RUNTIMES = {
    "agent": (
        ROOT / "network_operations_agent",
        {"main.py": "src/main.py", "config.test.json": "config.test.json", "config.prod.json": "config.prod.json"},
    ),
    "neptune-mcp": (
        ROOT / "neptune_mcp_runtime",
        {"main.py": "main.py"},
    ),
}
PARAMETER_NAMES = {"agent": "AgentCodeKey", "neptune-mcp": "McpServerCodeKey"}


def log(message: str) -> None:
    print(message, file=sys.stderr)


def requirements_for(name: str, source: Path, work: Path) -> Path:
    """Return a requirements file with pinned versions for the runtime."""
    if name == "agent":
        # The agent's dependencies are locked in uv.lock; export them without dev tools.
        requirements = work / "requirements.txt"
        subprocess.run(
            ["uv", "export", "--frozen", "--no-dev", "--no-hashes", "--no-emit-project",
             "--project", str(source), "--output-file", str(requirements)],
            check=True, capture_output=True, text=True,
        )
        return requirements
    return source / "requirements.txt"


def install_dependencies(requirements: Path, target: Path) -> None:
    """Install Linux ARM64 wheels into target, trying the manylinux tags in turn."""
    last_error = ""
    for platform in PLATFORMS:
        result = subprocess.run(
            ["uv", "pip", "install", "--quiet", "--target", str(target), "--python-version", PYTHON_VERSION,
             "--python-platform", platform, "--only-binary", ":all:", "-r", str(requirements)],
            capture_output=True, text=True,
        )
        if result.returncode == 0:
            return
        last_error = result.stderr
    raise RuntimeError(f"Could not install dependencies for Linux ARM64:\n{last_error}")


def build_zip(name: str, work: Path) -> tuple[Path, str]:
    """Build the runtime .zip and return it with a hash of its inputs."""
    source, files = RUNTIMES[name]
    requirements = requirements_for(name, source, work)

    digest = hashlib.sha256(PYTHON_VERSION.encode())
    digest.update(requirements.read_bytes())
    for arcname, relative in sorted(files.items()):
        digest.update(arcname.encode())
        digest.update((source / relative).read_bytes())

    package = work / "package"
    log(f"[{name}] installing dependencies for Linux ARM64, Python {PYTHON_VERSION}...")
    install_dependencies(requirements, package)
    for arcname, relative in files.items():
        shutil.copyfile(source / relative, package / arcname)

    archive = work / f"{name}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(package.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                zf.write(path, path.relative_to(package).as_posix())
    log(f"[{name}] built {archive.stat().st_size / 1_048_576:.1f} MB")
    return archive, digest.hexdigest()[:16]


def data_bucket(cloudformation, stack_name: str) -> str:
    try:
        outputs = cloudformation.describe_stacks(StackName=stack_name)["Stacks"][0].get("Outputs", [])
    except ClientError as error:
        raise SystemExit(f"Stack {stack_name} not found. Run the first sam deploy before packaging. ({error})")
    for output in outputs:
        if output["OutputKey"] == "NeptuneDataBucketName":
            return output["OutputValue"]
    raise SystemExit(f"Stack {stack_name} has no NeptuneDataBucketName output")


def upload(s3, bucket: str, key: str, archive: Path) -> None:
    try:
        s3.head_object(Bucket=bucket, Key=key)
        log(f"s3://{bucket}/{key} already exists, skipping upload")
        return
    except ClientError:
        pass
    log(f"uploading to s3://{bucket}/{key}")
    s3.upload_file(str(archive), bucket, key)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--region", default=os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION"))
    parser.add_argument("--stack-name", default="nw-england-network")
    args = parser.parse_args()
    if not args.region:
        parser.error("--region is required (or set AWS_REGION)")
    if not shutil.which("uv"):
        parser.error("uv is required: https://docs.astral.sh/uv/getting-started/installation/")

    session = boto3.Session(region_name=args.region)
    bucket = data_bucket(session.client("cloudformation"), args.stack_name)
    s3 = session.client("s3")

    overrides = []
    for name in RUNTIMES:
        with tempfile.TemporaryDirectory() as tmp:
            archive, content_hash = build_zip(name, Path(tmp))
            key = f"runtimes/{name}/{content_hash}.zip"
            upload(s3, bucket, key, archive)
        overrides.append(f"{PARAMETER_NAMES[name]}={key}")

    print(" ".join(overrides))
    return 0


if __name__ == "__main__":
    sys.exit(main())
