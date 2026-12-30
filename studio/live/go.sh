mkdir -p o_mu o_sh; rm -f o_mu/*.jpg o_sh/*.jpg
for i in 0 1 2 3; do V=sh node render.js part $i 408 & done; wait
for i in 0 1 2 3; do V=mu node render.js part $i 1728 & done; wait
for v in sh mu; do ffmpeg -v error -y -framerate 30 -i o_$v/%05d.jpg -i c_$v.wav -vf "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p" -colorspace bt709 -color_primaries bt709 -color_trc bt709 -af "volume=3.5dB,alimiter=limit=0.84:level=false" -c:v libx264 -preset veryfast -crf 21 -maxrate 5500k -bufsize 11M -c:a aac -b:a 192k -ar 44100 -shortest -movflags +faststart $v.mp4; done; echo done
