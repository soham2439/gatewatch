"""Fetch the named official checkpoint and publish it only after verification."""
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from gatewatch.vision import DIGEST


def main():
    target = Path(".models/openai/ViT-B-32.pt")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        with target.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() == DIGEST:
                print("Verified existing CLIP checkpoint.")
                return
    url = f"https://openaipublic.blob.core.windows.net/clip/models/{DIGEST}/ViT-B-32.pt"
    with NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as tmp:
        name = Path(tmp.name)
    try:
        digest = hashlib.sha256()
        with urlopen(url, timeout=90) as response, name.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != DIGEST:
            raise ValueError("download digest mismatch")
        os.replace(name, target)
        print(f"Verified {target}")
    finally:
        name.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
