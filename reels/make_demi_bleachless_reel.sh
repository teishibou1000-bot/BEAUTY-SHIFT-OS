set -e
U=/root/.claude/uploads/6985eeaf-fd93-531a-93a8-d5b17f7894d2
A=$U/7ad3844b-IMG_3114.MOV; B=$U/643277d8-IMG_3115.MOV; D=$U/5f2f90d7-IMG_3117.MOV
C=$(ls /mnt/user-data/uploads/*/IMG_3116.MOV)
F=/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf; [ -f $F ] || F=$(fc-match -f '%{file}' IPAGothic)
seg(){ # n src start dur big small
  printf '%s' "$5" > t$1a.txt; printf '%s' "$6" > t$1b.txt
  ffmpeg -v error -y -ss $3 -t $4 -i "$2" -an -vf "scale=1080:1920,setsar=1,fps=30,
drawtext=fontfile=$F:textfile=t$1b.txt:fontsize=50:fontcolor=white:borderw=4:bordercolor=black@0.7:x=(w-tw)/2:y=h*0.12,
drawtext=fontfile=$F:textfile=t$1a.txt:fontsize=96:fontcolor=white:borderw=6:bordercolor=black@0.75:x=(w-tw)/2:y=h*0.12+80,
fade=t=in:d=0.25,fade=t=out:st=$(echo "$4-0.25"|bc):d=0.25" -c:v libx264 -preset medium -crf 19 -pix_fmt yuv420p s$1.mp4
  echo "file s$1.mp4" >> list.txt; }
: > list.txt
seg 1 $D 0   3.0 "ここまで明るく。" "ブリーチなしで"
seg 2 $B 0 3.2 "ブリーチレスライン" "使ったのは DEMI"
seg 3 $B 3.3 3.2 "ブリーチ 0回" "毛束で見ても"
seg 4 $C 8   4.0 "なりたい明るさを相談" "カウンセリングで"
seg 5 $D 6   7.0 "ツヤのある明るさに" "ブリーチなしでも"
seg 6 $A 3   4.5 "プロフィールから" "ご予約・ご相談は"
ffmpeg -v error -y -f concat -safe 0 -i list.txt -f lavfi -t 24.9 -i anullsrc=r=44100:cl=stereo -c:v copy -c:a aac -shortest -movflags +faststart reel.mp4
ffprobe -v error -show_entries format=duration -of csv=p=0 reel.mp4
