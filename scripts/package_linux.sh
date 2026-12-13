#!/usr/bin/env bash
# Assemble a relocatable local Linux build with its exact Wasm runtime.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v patchelf >/dev/null || { echo "Install patchelf to package the Linux build." >&2; exit 1; }
case "$(go env GOOS)/$(go env GOARCH)" in
  linux/amd64) arch=x86_64 ;;
  linux/arm64) arch=aarch64 ;;
  *) echo "Expected a native Linux amd64 or arm64 build." >&2; exit 1 ;;
esac
module=github.com/CosmWasm/wasmvm/v2
lib="libwasmvm.$arch.so"
vm=$(go list -m -f '{{.Dir}}' "$module")
version=$(go list -m -f '{{.Version}}' "$module")
[[ -n "$vm" && -n "$version" && -f "$vm/internal/api/$lib" ]]
mkdir -p build
out=$(mktemp -d "$PWD/build/conclave-linux-$arch.XXXXXXXX")
install -m 644 "$vm/internal/api/$lib" "$out/"
install -m 644 "$vm/LICENSE" "$out/LICENSE.wasmvm"
install -m 644 "$vm/NOTICE" "$out/NOTICE.wasmvm"
for name in conclaved conclave-demo; do
  bin="$out/$name"
  install -m 755 "build/$name" "$bin"
  go version -m "$bin" | awk -v mod="$module" -v ver="$version" '
    $1=="dep" && $2==mod && $3==ver { ok=1 }
    END { exit !ok }'
  patchelf --set-rpath '$ORIGIN' "$bin"
  resolved=$(env -u LD_LIBRARY_PATH ldd "$bin" | awk -v lib="$lib" '$1==lib {print $3}')
  [[ "$resolved" == "$out/$lib" ]] || { echo "Failed to load bundled $lib for $name" >&2; exit 1; }
done
(
  cd "$out"
  env -u LD_LIBRARY_PATH ./conclaved version >/dev/null
  sha256sum conclaved conclave-demo "$lib" LICENSE.wasmvm NOTICE.wasmvm >SHA256SUMS
  sha256sum -c SHA256SUMS >&2
)
printf '%s\n' "$out"
