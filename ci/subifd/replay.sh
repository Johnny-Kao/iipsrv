#!/usr/bin/env bash
set -euo pipefail
mode=$1
source_dir=$(realpath "$2")
root=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
read -ra cflags <<< "$(pkg-config --cflags libtiff-4)"
read -ra libs <<< "$(pkg-config --libs libtiff-4)"
flags=(-DVERSION='"1.4"' -std=c++11 -O2 -g -DHAVE_GLOB_H=1 -DHAVE_CHRONO=1 -DHAVE_SYS_TIME_H=1 -DHAVE_TIFF_GPS=1 -I"$source_dir/src")
if [[ "$mode" == sanitizer ]]; then
  flags+=(-O1 -fsanitize=address,undefined -fno-omit-frame-pointer -fno-pie -no-pie)
fi
for unit in TPTImage IIPImage EXIF; do
  g++ "${flags[@]}" "${cflags[@]}" -c "$source_dir/src/$unit.cc" -o "$unit.o"
done
g++ "${flags[@]}" "${cflags[@]}" "$root/subifd_replay.cc" ./*.o -Wl,--wrap=TIFFSetDirectory -Wl,--wrap=TIFFSetSubDirectory "${libs[@]}" -o replay
for codec in none lzw deflate; do
  set +e
  ./replay "$codec" > "replay-$codec.log" 2>&1
  rc=$?
  set -e
  cat "replay-$codec.log"
  grep -E '^CONTROL checks=[1-9][0-9]* errors=0$' "replay-$codec.log"
  if [[ "$mode" == baseline ]]; then
    test "$rc" -eq 1
    grep -E '^SUBIFD checks=[1-9][0-9]* errors=[1-9][0-9]*$' "replay-$codec.log"
  else
    test "$rc" -eq 0
    grep -E '^SUBIFD checks=[1-9][0-9]* errors=0$' "replay-$codec.log"
  fi
done
