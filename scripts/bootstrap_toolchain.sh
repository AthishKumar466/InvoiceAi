#!/usr/bin/env bash
# Installs a project-local toolchain into ./.tools with no sudo and no changes
# to the shell profile. Delete .tools to undo it completely.
#
#   Node.js   official tarball from nodejs.org, checksum verified
#   Python    CPython 3.12, managed by uv
#   Tesseract conda-forge, via micromamba (OCR for scanned invoices)
#   Postgres  conda-forge, only used to test PostgreSQL compatibility locally
#
# Skip this script if you already have node >= 20, python >= 3.11 and tesseract
# on your PATH. Everything else in the project works with those directly.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOLS="$ROOT/.tools"
NODE_VERSION="v24.22.2"
PYTHON_VERSION="3.12"

case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)  NODE_ARCH="darwin-arm64"; MAMBA_ARCH="osx-arm64" ;;
  Darwin-x86_64) NODE_ARCH="darwin-x64";   MAMBA_ARCH="osx-64" ;;
  Linux-x86_64)  NODE_ARCH="linux-x64";    MAMBA_ARCH="linux-64" ;;
  Linux-aarch64) NODE_ARCH="linux-arm64";  MAMBA_ARCH="linux-aarch64" ;;
  *) echo "Unsupported platform: $(uname -s)-$(uname -m)" >&2; exit 1 ;;
esac

mkdir -p "$TOOLS/downloads"

# --- Node.js -----------------------------------------------------------------
if [ ! -x "$TOOLS/node/bin/node" ]; then
  echo "==> Installing Node.js $NODE_VERSION"
  FILE="node-$NODE_VERSION-$NODE_ARCH.tar.gz"
  BASE="https://nodejs.org/dist/$NODE_VERSION"
  curl -fsSL "$BASE/$FILE" -o "$TOOLS/downloads/$FILE"
  curl -fsSL "$BASE/SHASUMS256.txt" -o "$TOOLS/downloads/SHASUMS256.txt"
  EXPECTED="$(grep " $FILE\$" "$TOOLS/downloads/SHASUMS256.txt" | awk '{print $1}')"
  ACTUAL="$(shasum -a 256 "$TOOLS/downloads/$FILE" | awk '{print $1}')"
  if [ -z "$EXPECTED" ] || [ "$EXPECTED" != "$ACTUAL" ]; then
    echo "Node.js checksum mismatch" >&2; exit 1
  fi
  mkdir -p "$TOOLS/node"
  tar -xzf "$TOOLS/downloads/$FILE" -C "$TOOLS/node" --strip-components=1
fi

# --- uv + Python -------------------------------------------------------------
if [ ! -x "$TOOLS/uvenv/bin/uv" ]; then
  echo "==> Installing uv"
  python3 -m venv "$TOOLS/uvenv"
  "$TOOLS/uvenv/bin/pip" -q install --upgrade pip uv
fi
export UV_PYTHON_INSTALL_DIR="$TOOLS/python"
export UV_CACHE_DIR="$TOOLS/uv-cache"
echo "==> Ensuring Python $PYTHON_VERSION"
"$TOOLS/uvenv/bin/uv" python install --no-bin "$PYTHON_VERSION"

# --- Tesseract + Postgres ----------------------------------------------------
if [ ! -x "$TOOLS/bin/micromamba" ]; then
  echo "==> Installing micromamba"
  mkdir -p "$TOOLS/micromamba-dl"
  curl -fsSL "https://micro.mamba.pm/api/micromamba/$MAMBA_ARCH/latest" -o "$TOOLS/downloads/micromamba.tar.bz2"
  tar -xjf "$TOOLS/downloads/micromamba.tar.bz2" -C "$TOOLS/micromamba-dl" bin/micromamba
  mkdir -p "$TOOLS/bin"
  mv "$TOOLS/micromamba-dl/bin/micromamba" "$TOOLS/bin/micromamba"
  rm -rf "$TOOLS/micromamba-dl"
fi
if [ ! -x "$TOOLS/conda/bin/tesseract" ]; then
  echo "==> Installing Tesseract and PostgreSQL from conda-forge"
  MAMBA_ROOT_PREFIX="$TOOLS/mamba" "$TOOLS/bin/micromamba" create -y -q \
    -p "$TOOLS/conda" -c conda-forge --override-channels tesseract postgresql
fi

echo
echo "Toolchain ready in $TOOLS"
"$TOOLS/node/bin/node" --version
"$TOOLS/conda/bin/tesseract" --version 2>&1 | head -1
