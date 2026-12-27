#!/bin/bash
# cut.sh in.mp4 out.mp4 a-b a-b ...   joins pieces of the film; every cut is on a beat, so the music holds together
i=$1;o=$2;shift 2;f="";l="";n=0
for s in "$@";do a=${s%-*};b=${s#*-};d=$(python3 -c "print($b-$a-.008)")
f+="[0:v]trim=$a:$b,setpts=PTS-STARTPTS[v$n];[0:a]atrim=$a:$b,asetpts=PTS-STARTPTS,afade=in:d=0.008,afade=out:st=$d:d=0.008[a$n];";l+="[v$n][a$n]";n=$((n+1));done
ffmpeg -y -loglevel error -i "$i" -filter_complex "$f${l}concat=n=$n:v=1:a=1[v][a]" -map "[v]" -map "[a]" -c:v libx264 -preset medium -crf 17 -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -c:a aac -b:a 256k -movflags +faststart "$o"
