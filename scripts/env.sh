# Puts the project-local toolchain on PATH, if it has been installed.
_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
[ -d "$_ROOT/.tools/node/bin" ] && export PATH="$_ROOT/.tools/node/bin:$PATH"
export UV_PYTHON_INSTALL_DIR="$_ROOT/.tools/python" UV_CACHE_DIR="$_ROOT/.tools/uv-cache"
export PLAYWRIGHT_BROWSERS_PATH="$_ROOT/.tools/playwright"
