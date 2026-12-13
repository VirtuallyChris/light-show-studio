"""The OpenMP library (libomp) XGBoost needs, on the Mac build machines, at Homebrew's place (/usr/local/opt/libomp or
/opt/homebrew/opt/libomp), where XGBoost and lightshow.spec look for it.

Apple Silicon: Homebrew's. Intel: Homebrew has no prebuilt one for Intel Macs any more, and building it (and cmake)
from source ran past the build machine's time limit from 2026-12-13 on, so no release published. There it comes
from conda-forge instead: a pinned build, its checksum checked. (It has ___kmpc_dispatch_deinit, which XGBoost needs.)

Needs the zstandard package (pip install zstandard): the conda package is zstd-compressed."""
import hashlib
import io
import os
import platform
import subprocess
import tarfile
import urllib.request
import zipfile

URL = "https://conda.anaconda.org/conda-forge/osx-64/llvm-openmp-23.1.7-h6158462_0.conda"
SHA256 = "127c799086f485fb6d742cd15d6c0645b490d5ceb49da0a007a6822578f38fc1"
DEST = "/usr/local/opt/libomp"


def main() -> None:
    if platform.machine() != "x86_64":
        subprocess.run(["brew", "install", "libomp"], check=True)
        return
    import zstandard
    data = urllib.request.urlopen(URL, timeout=120).read()
    got = hashlib.sha256(data).hexdigest()
    if got != SHA256:
        raise SystemExit(f"libomp package checksum {got}, expected {SHA256}")
    pkg = zipfile.ZipFile(io.BytesIO(data))
    inner = pkg.read(next(n for n in pkg.namelist() if n.startswith("pkg-")))
    tar = tarfile.open(fileobj=io.BytesIO(zstandard.ZstdDecompressor().decompress(inner, max_output_size=100_000_000)))
    os.makedirs(DEST, exist_ok=True)
    tar.extractall(DEST, filter="data")
    print("libomp from conda-forge:", os.path.join(DEST, "lib", "libomp.dylib"))


if __name__ == "__main__":
    main()
