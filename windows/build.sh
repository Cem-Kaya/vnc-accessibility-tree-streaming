#!/bin/bash
set -eu
cd "$(dirname "$0")"
out=$(realpath -m "$1")
mkdir -p "$out"
flags=(-std=c++17 -Wall -Wextra -O2 -s -static -Wl,--no-insert-timestamp)
compiler=x86_64-w64-mingw32-g++
"$compiler" "${flags[@]}" stream.cpp -o "$out/stream.exe" -ladvapi32
"$compiler" "${flags[@]}" -mwindows -municode reader.cpp -o "$out/reader.exe" -ladvapi32 -lole32 -loleaut32 -luuid -luser32 -ldwmapi
