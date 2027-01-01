#!/bin/zsh
set -eu
mkdir -p state/bench
ffmpeg -nostdin -hide_banner -loglevel error -f lavfi -i 'testsrc2=size=3840x2160:rate=60' -f lavfi -i 'anullsrc=r=48000:cl=stereo' -t 30 -c:v hevc_videotoolbox -b:v 86M -g 60 -tag:v hvc1 -c:a aac -movflags +faststart -n state/bench/fixture.mov
ffprobe -v error -show_entries format=duration,bit_rate,size -of compact state/bench/fixture.mov
