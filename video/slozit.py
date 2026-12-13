"""Složí finální video ze záběrů (klipy out/*.webm, karty karty/*.png) a replik (Hlas/*.mp3).

Každý záběr = úsek obrazu + jedna replika. Obraz se přizpůsobí délce repliky: delší úsek se zrychlí (čekání na agenta),
kratší se na konci podrží. Výstup: out/build/build.sh pro kontejner jrottenberg/ffmpeg, pak out/cluster-radar.mp4.

  python slozit.py          # vygeneruje build.sh a repliky
  docker run ... sh out/build/build.sh   (viz README)
"""
import json
from pathlib import Path

ROOT = Path(__file__).parent
VOICE = {"J": "Hlas/Iana.mp3", "A": "Hlas/Anna.mp3"}
LINES = json.loads((ROOT / "out/repliky.json").read_text())  # id -> [start, end] v nahrávce (silencedetect)
PAD_BEFORE, PAD_AFTER = 0.15, 0.45

# Karta stavu projektu: sloupce (x, šířka) podle karty/stav.html, y 172–1016.
COLS = {"hotovo": (80, 643), "testovani": (751, 503), "budoucnost": (1282, 558)}

# (id repliky, zdroj, od, do, extra)  zdroj = klip v out/ nebo karta v karty/
SHOTS = [
    ("A01", "karty/uvod.png", 0, 0, {}),
    ("A02", "out/uvod.webm", 0, 9, {}),
    ("J01", "out/metriky.webm", 3, 7, {}),
    ("A03", "out/metriky.webm", 7, 12, {}),
    ("A04", "out/metriky.webm", 12, 15, {}),
    ("J02", "out/metriky.webm", 15, 24, {}),
    ("A05", "out/metriky.webm", 24, 36, {}),
    ("A06", "out/metriky.webm", 36, 45, {}),
    ("A07", "out/metriky.webm", 45, 48, {}),
    ("J03", "out/metriky.webm", 48, 49, {}),
    ("J04", "out/certifikat.webm", 0, 5, {}),
    ("A08", "out/certifikat.webm", 5.5, 9, {}),
    ("J05", "out/certifikat.webm", 9, 15, {}),
    ("A09", "out/certifikat.webm", 15, 59, {}),
    ("A10", "out/certifikat.webm", 59.5, 66.5, {}),
    ("A11", "out/certifikat.webm", 66.5, 70, {}),
    ("J06", "out/certifikat.webm", 70, 71, {}),
    ("J07", "out/porucha.webm", 0, 4, {}),
    ("A12", "out/porucha.webm", 4, 7, {}),
    ("J08", "out/porucha.webm", 7, 12, {}),
    ("A13", "out/porucha.webm", 12, 48.5, {}),
    ("A14", "out/porucha.webm", 48.5, 57, {}),
    ("A15", "out/porucha.webm", 57, 61, {}),
    ("J09", "out/porucha.webm", 61, 66, {}),
    ("A16", "karty/stav.png", 0, 0, {"col": "hotovo"}),
    ("A17", "karty/stav.png", 0, 0, {"col": "hotovo"}),
    ("A18", "karty/stav.png", 0, 0, {"col": "hotovo"}),
    ("A19", "karty/stav.png", 0, 0, {"col": "testovani"}),
    ("A20", "karty/stav.png", 0, 0, {"col": "budoucnost"}),
    ("A21", "karty/stav.png", 0, 0, {"col": "budoucnost"}),
    ("A22", "karty/konec.png", 0, 0, {"hold": 1.5}),
]

ENC = "-c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -r 30 -c:a aac -b:a 160k -ar 48000 -ac 2"


def shot_cmd(n, line, src, a, b, extra):
    la, lb = LINES[line]
    voice = VOICE[line[0]]
    dur = round(PAD_BEFORE + (lb - la) + PAD_AFTER + extra.get("hold", 0), 3)
    if src.endswith(".png"):
        vin = f"-loop 1 -t {dur} -i {src}"
        vf = "scale=1920:1080,format=yuv420p"
        if "col" in extra:
            x, w = COLS[extra["col"]]
            vf += f",drawbox=x={x - 6}:y=166:w={w + 12}:h=856:color=0xa594f9@0.9:t=6"
    else:
        length = b - a
        vin = f"-ss {a} -t {length} -i {src}"
        speed = length / dur
        if speed > 1:
            vf = f"setpts=PTS/{speed:.4f}"
        else:
            vf = f"setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={dur - length + 0.5:.3f}"
        vf += ",scale=1920:1080,fps=30"
    af = (f"atrim={la}:{lb},asetpts=PTS-STARTPTS,adelay={int(PAD_BEFORE * 1000)}:all=1,"
          f"apad,atrim=0:{dur},loudnorm=I=-16:TP=-1.5:LRA=11")
    out = f"out/build/{n:02d}-{line}.mp4"
    return (f'ffmpeg -y -hide_banner -loglevel error {vin} -i {voice} '
            f'-filter_complex "[0:v]{vf},trim=0:{dur},setpts=PTS-STARTPTS[v];[1:a]{af}[a]" '
            f'-map "[v]" -map "[a]" -t {dur} {ENC} {out}'), out, dur


def main():
    build = ROOT / "out/build"
    build.mkdir(parents=True, exist_ok=True)
    lines, outs, total = ["set -e"], [], 0.0
    for n, (line, src, a, b, extra) in enumerate(SHOTS):
        cmd, out, dur = shot_cmd(n, line, src, a, b, extra)
        lines += [f'echo "{n:02d} {line} {dur}s"', cmd]
        outs.append(out)
        total += dur
    (build / "list.txt").write_text("".join(f"file '{Path(o).name}'\n" for o in outs), newline="\n")
    lines.append("ffmpeg -y -hide_banner -loglevel error -f concat -safe 0 -i out/build/list.txt -c copy out/cluster-radar.mp4")
    lines.append('echo "hotovo: out/cluster-radar.mp4"')
    (build / "build.sh").write_text("\n".join(lines) + "\n", newline="\n")
    print(f"{len(SHOTS)} záběrů, celkem {total:.1f} s ({int(total // 60)}:{int(total % 60):02d})")


if __name__ == "__main__":
    main()
