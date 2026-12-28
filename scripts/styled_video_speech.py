import subprocess, sys
sys.argv=['x','none']
exec(open('make.py').read().split("which = sys.argv")[0])
I="/tmp/claude-0/s/858120509165/scratchpad/in3"
# v2 — намаз
overlay_png("""
 <div class=box style="top:150px"><div class=lab>намаз</div><div class=orn></div>
 <div class=t style="font-size:50px">Когда намаз не спадает</div></div>
 <div class=box style="top:1430px"><div class=orn></div>
 <div class=q style="font-size:36px">«Молись стоя; если не можешь — сидя; если не можешь — лёжа на боку»</div>
 <div class=src>Сахих аль-Бухари, 1117</div>
 <div class=p style="font-size:24px;margin-top:22px;opacity:.85">Также намаз не совершают женщины в дни месячных и послеродового очищения — и не возмещают его</div></div>""", f"{OUT}/nm_ov.png")
f=(f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=12:2,eq=brightness=-0.25:saturation=0.85,fps=30[bg];"
   f"[1:v]scale={W}:{H},fps=30,format=gbrp[fg];[bg]format=gbrp[bg2];[bg2][fg]blend=all_mode=lighten,format=yuv420p,"
   f"colorbalance=rs=0.04:bs=-0.04,vignette=PI/4.5[g];[g][2:v]overlay=0:0[v]")
subprocess.run(["ffmpeg","-v","error","-stream_loop","-1","-i",f"{FR}/clip3.mp4","-i",f"{I}/v2.mp4","-loop","1","-i",f"{OUT}/nm_ov.png",
  "-filter_complex",f,"-map","[v]","-map","1:a","-shortest","-c:v","libx264","-crf","20","-preset","medium","-c:a","aac","-b:a","160k",
  "-movflags","+faststart","-y",f"{OUT}/10_namaz.mp4"],check=True); print("ok namaz")
# v1 — предопределение
overlay_png("""
 <div class=box style="top:170px"><div class=lab>вера в предопределение</div><div class=orn></div>
 <div class=ar style="font-size:46px">إِنَّا كُلَّ شَيْءٍ خَلَقْنَاهُ بِقَدَرٍ</div>
 <div class=q>«Воистину, Мы сотворили всё по предопределению»</div><div class=src>Сура «Аль-Камар», 54:49</div></div>""", f"{OUT}/qd_ov.png")
f=(f"[0:v]crop=616:470:52:405,fps=30,split[a][b];"
   f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,eq=brightness=-0.22:saturation=0.8,curves=all=0/0 1/0.45[bg];"
   f"[b]delogo=x={316-52}:y={826-405}:w=92:h=20,scale=960:-2,pad=iw+6:ih+6:3:3:color=0xD9B77A[win];"
   f"[bg][win]overlay=(W-w)/2:720,colorbalance=rs=0.04:bs=-0.04,vignette=PI/5[g];[g][1:v]overlay=0:0,format=yuv420p[v]")
subprocess.run(["ffmpeg","-v","error","-i",f"{I}/v1.mp4","-loop","1","-i",f"{OUT}/qd_ov.png","-filter_complex",f,"-map","[v]","-map","0:a",
  "-shortest","-c:v","libx264","-crf","20","-preset","medium","-c:a","aac","-b:a","160k","-movflags","+faststart","-y",f"{OUT}/11_qadar.mp4"],check=True); print("ok qadar")
