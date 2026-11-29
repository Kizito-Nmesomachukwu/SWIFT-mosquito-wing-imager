#!/bin/sh
# Render all frames at 12 fps, then interpolate to 24 fps and encode.
set -e
python slide_loader_anim.py frames 1280 720 10 12
ffmpeg -y -framerate 12 -i frames/f%04d.png \
  -vf "minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:vsbmc=1,format=yuv420p" \
  -c:v libx264 -preset veryfast -crf 20 slide_loader_animation.mp4
