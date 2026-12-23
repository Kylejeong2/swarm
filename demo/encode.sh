#!/bin/sh
set -eu
frames=$1
out=$2
ffmpeg=${FFMPEG:-ffmpeg}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"$ffmpeg" -y -v error -framerate 30 -i "$frames/%04d.png" -vf palettegen=max_colors=256:stats_mode=full -update 1 "$work/palette.png"
"$ffmpeg" -y -v error -framerate 30 -i "$frames/%04d.png" -i "$work/palette.png" -lavfi "[0:v][1:v]paletteuse=dither=none:diff_mode=rectangle" "$out"
