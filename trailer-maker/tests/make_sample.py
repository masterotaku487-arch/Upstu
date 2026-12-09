"""Gera um vídeo de teste de 80 s: 8 cenas bem diferentes, com áudio de intensidades variadas."""
import subprocess, sys
SRC = ["testsrc2=s=640x360:r=24", "mandelbrot=s=640x360:r=24", "smptebars=s=640x360:r=24", "life=s=640x360:r=24:mold=10:ratio=0.1:death_color=#C83232:life_color=#00ff00",
       "rgbtestsrc=s=640x360:r=24", "cellauto=s=640x360:r=24", "testsrc=s=640x360:r=24", "mandelbrot=s=640x360:r=24:end_scale=0.01"]
def make(out, seg=10):
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for i, s in enumerate(SRC):
        cmd += ["-f", "lavfi", "-t", str(seg), "-i", s, "-f", "lavfi", "-t", str(seg), "-i", f"sine=f={220 + 90 * i}:r=48000,volume={0.1 + 0.12 * (i % 5)}"]
    f = "".join(f"[{2*i}:v]format=yuv420p,setsar=1[v{i}];[{2*i+1}:a]aformat=channel_layouts=stereo[a{i}];" for i in range(len(SRC)))
    f += "".join(f"[v{i}][a{i}]" for i in range(len(SRC))) + f"concat=n={len(SRC)}:v=1:a=1[v][a]"
    subprocess.run(cmd + ["-filter_complex", f, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", out], check=True)
if __name__ == "__main__":
    make(sys.argv[1])
