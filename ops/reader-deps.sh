#!/usr/bin/env bash
# Pure Python only. Build the pure pyaes distribution with pinned build tools.
set -euo pipefail
export PIP_CONFIG_FILE=/dev/null
install_reader() {
  "$1" -I -m pip --isolated --disable-pip-version-check install --no-input \
    --index-url https://pypi.org/simple --no-cache-dir --no-compile --no-build-isolation \
    --require-hashes --no-deps -r /dev/stdin
}
install_reader "$1" <<'BUILD'
setuptools==78.1.1 --hash=sha256:c3a9c4211ff4c309edb8b8c4f1cbfa7ae324c4ba9f91ff254e3d305b9fd54561
wheel==0.45.1 --hash=sha256:708e7481cc80179af0e556bbf0cc00b8444c7321e2700b8d8580231d13017248
BUILD
install_reader "$1" <<'READER'
Telethon==1.42.0 --hash=sha256:cf361c94586bcacd6d0fc8959a2bce509d1bb37007fe6476a80c4fb4a2decc29
pyaes==1.6.1 --hash=sha256:02c1b1405c38d3c370b085fb952dd8bea3fadcee6411ad99f312cc129c536d8f
rsa==4.9.1 --hash=sha256:68635866661c6836b8d39430f97a996acbd61bfa49406748ea243539fe239762
pyasn1==0.6.5 --hash=sha256:4017b0fce125096b8573b39c989fdb1a4b19cf761e683398184550fea0e66587
READER
"$1" -I -B -m pip --isolated --disable-pip-version-check check
"$1" -I -B -c 'import telethon; assert telethon.__version__=="1.42.0"'
