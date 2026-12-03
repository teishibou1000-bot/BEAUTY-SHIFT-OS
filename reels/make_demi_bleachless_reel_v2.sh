set -e
U=/root/.claude/uploads/6985eeaf-fd93-531a-93a8-d5b17f7894d2
A=$U/7ad3844b-IMG_3114.MOV; B=$U/643277d8-IMG_3115.MOV; D=$U/5f2f90d7-IMG_3117.MOV
C=$(ls /mnt/user-data/uploads/*/IMG_3116.MOV)
F=$(fc-match -f '%{file}' IPAGothic)
# seg n src start dur small big bigcolor punch(1/0)
seg(){
  n=${#6}; FS=$(( 960 / n )); [ $FS -gt 118 ] && FS=118
  printf '%s' "$5" > v$1a.txt; printf '%s' "$6" > v$1b.txt
  out=$(echo "$4-0.08"|bc)
  if [ "$8" = 1 ]; then Z="(1.18-0.16*min(t/0.35\,1)+0.03*t/$4)"; else Z="(1+0.05*t/$4)"; fi
  ffmpeg -v error -y -ss $3 -t $4 -i "$2" -filter_complex "[0:v]scale=1080:1920,setsar=1,fps=30,scale=w='trunc(1080*$Z/2)*2':h='trunc(1920*$Z/2)*2':eval=frame,crop=1080:1920,
drawtext=fontfile=$F:textfile=v$1a.txt:fontsize=62:fontcolor=white:borderw=5:bordercolor=black:x=(w-tw)/2:y=h*0.13,
drawtext=fontfile=$F:textfile=v$1b.txt:fontsize=$FS:fontcolor=$7:borderw=9:bordercolor=black:x=(w-tw)/2:y=h*0.13+90[v];
[0:a:0]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.06,afade=t=out:st=$out:d=0.08[a]" -map "[v]" -map "[a]" -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k w$1.mp4
  echo "file w$1.mp4" >> list2.txt; }
: > list2.txt
Y=0xFFE14D; W=white
seg 1 $D 0.0 2.0 "ブリーチなしで" "この明るさ？" $Y 1
seg 2 $B 0.0 2.5 "使ったのは DEMI" "ブリーチレスライン" $W 1
seg 3 $B 4.5 2.0 "毛束で見ても" "ブリーチ 0回" $Y 1
seg 4 $C 25.0 4.0 "カウンセリングで、なりたい" "明るさを相談" $W 0
seg 5 $D 5.0 3.0 "光が当たると" "ツヤ感がすごい" $Y 1
seg 6 $A 4.0 2.5 "ダメージが気になる人ほど" "試してほしい" $W 1
seg 7 $D 11.5 3.0 "保存して" "美容室で見せてね" $Y 1
ffmpeg -v error -y -f concat -safe 0 -i list2.txt -c:v copy -af loudnorm=I=-14:TP=-1.5:LRA=11 -c:a aac -b:a 192k -movflags +faststart reel2.mp4
ffprobe -v error -show_entries format=duration -of csv=p=0 reel2.mp4
