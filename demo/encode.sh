#!/bin/sh
set -eu
frames=$1
out=$2
ffmpeg=${FFMPEG:-ffmpeg}
palette=$(mktemp -d)/palette.png
filters="fade=t=in:st=0:d=0.3:color=0xefe6db,fade=t=out:st=13.1:d=0.35:color=0xefe6db,scale=1200:-1:flags=lanczos"
"$ffmpeg" -y -v error -framerate 20 -i "$frames/%04d.png" -vf "$filters,palettegen=max_colors=160:stats_mode=full" -update 1 "$palette"
"$ffmpeg" -y -v error -framerate 20 -i "$frames/%04d.png" -i "$palette" -t 13.5 -lavfi "$filters[v];[v][1:v]paletteuse=dither=none:diff_mode=rectangle" "$out"
