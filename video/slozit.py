"""Složí finální video: scény ze záběrů (klipy out/*.webm, karty karty/*.png) a replik (Hlas/*.mp3), mezi scénami
prolínačky.

  python slozit.py          # najde repliky v nahrávkách (ticho), vygeneruje out/build/build.sh a spustí ffmpeg
  python slozit.py --plan   # jen spočítá délky, nic nerenderuje

Každý záběr = úsek obrazu + jedna replika (nebo ticho). Obraz se přizpůsobí délce repliky: delší úsek se zrychlí
(čekání na agenta), kratší se na konci podrží. Potřebuje Docker a image jrottenberg/ffmpeg:7.1-ubuntu.
"""
import glob
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
FFMPEG_IMAGE = "jrottenberg/ffmpeg:7.1-ubuntu"
PAD_BEFORE, PAD_AFTER = 0.15, 0.4
XFADE = 0.6  # délka prolínačky mezi scénami (s)

# Karta stavu projektu: oblasti ke zvýraznění (x, y, w, h) podle karty/stav.html.
AREAS = {
    "graf": (80, 170, 1060, 480), "moduly": (1170, 170, 670, 148), "dotazy": (1170, 336, 670, 148),
    "hotovo": (80, 680, 568, 300), "testovani": (676, 680, 568, 300), "pristi": (1272, 680, 568, 300),
}

# Scény: (název, přechod do další scény, záběry). Záběr: (replika nebo None, zdroj, od, do, volby).
# Zdroj = klip v out/ nebo karta v karty/. Volby: hold (s navíc), silent (délka bez hlasu), box (oblasti karty).
SCENES = [
    ("platby", "fade", [
        ("J01", "out/platby.webm", 3, 6, {}),
        ("A01", "out/platby.webm", 6, 9, {}),
        ("A02", "out/platby.webm", 9, 12, {}),
        ("J02", "out/platby.webm", 12, 19, {}),
        ("A03", "out/platby.webm", 19, 56, {}),
        ("A04", "out/platby.webm", 56.5, 64, {}),
        ("J03", "out/platby.webm", 64, 72, {"hold": 0.6}),
    ]),
    ("titul", "fade", [("A05", "karty/uvod.png", 0, 0, {"hold": 1.2})]),
    ("certifikat", "smoothleft", [
        ("J04", "out/certifikat.webm", 0, 5, {}),
        ("A06", "out/certifikat.webm", 5.5, 9, {}),
        ("J05", "out/certifikat.webm", 9, 15, {}),
        ("A07", "out/certifikat.webm", 59.5, 71, {"hold": 0.5}),
    ]),
    ("porucha", "fade", [
        ("J06", "out/porucha.webm", 0, 4, {}),
        ("A08", "out/porucha.webm", 4, 7, {}),
        ("J07", "out/porucha.webm", 7, 12, {}),
        ("A09", "out/porucha.webm", 44, 66, {"hold": 2.0}),
        (None, "karty/mezi.png", 0, 0, {"silent": 1.6}),
        ("A10", "out/porucha.webm", 274, 280, {}),
        ("J08", "out/porucha.webm", 280, 283, {"hold": 0.6}),
    ]),
    ("stav", "fadeblack", [
        ("A11", "karty/stav.png", 0, 0, {"box": ["hotovo", "moduly"]}),
        ("A12", "karty/stav.png", 0, 0, {"box": ["graf"]}),
        ("A13", "karty/stav.png", 0, 0, {"box": ["testovani"]}),
        ("A14", "karty/stav.png", 0, 0, {"box": ["pristi"]}),
    ]),
    ("konec", None, [("A15", "karty/konec.png", 0, 0, {"hold": 2.0})]),
]


ENC = "-c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -r 30 -c:a aac -b:a 160k -ar 48000 -ac 2"


def docker(args, capture=False):
    cmd = ["docker", "run", "--rm", "--entrypoint", "sh", "-v", f"{ROOT.resolve()}:/w", "-w", "/w", FFMPEG_IMAGE, "-c", args]
    return subprocess.run(cmd, capture_output=capture, text=True, env={"MSYS_NO_PATHCONV": "1", **__import__("os").environ})


def voices():
    files = {Path(f).stem.lower(): f for f in glob.glob(str(ROOT / "Hlas" / "*.mp3"))}
    jana = next((v for k, v in files.items() if k.startswith(("jana", "iana", "j"))), None)
    anna = next((v for k, v in files.items() if k.startswith(("anna", "a"))), None)
    if not jana or not anna:
        sys.exit(f"chybí nahrávky v Hlas/ (našel jsem {list(files)})")
    return {"J": Path(jana).relative_to(ROOT).as_posix(), "A": Path(anna).relative_to(ROOT).as_posix()}


def expected_ids():
    ids = re.findall(r"^\| ([JA]\d\d) \|", (ROOT / "scenar.md").read_text(encoding="utf-8"), re.M)
    return [i for i in ids if i[0] == "J"], [i for i in ids if i[0] == "A"]


def detect(voice, ids):
    """Najde repliky v nahrávce podle ticha (≥ 0,7 s pod -40 dB) a přiřadí je k číslům replik v pořadí."""
    out = docker(f"ffmpeg -hide_banner -i {voice} -af silencedetect=noise=-40dB:d=0.7 -f null - 2>&1", capture=True).stdout
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out).groups()
    total = int(h) * 3600 + int(m) * 60 + float(s)
    ends = [(float(e), float(d)) for e, d in re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", out)]
    segs, start = [], 0.0
    for e, d in ends:
        if e - d - start > 0.3:
            segs.append((start, e - d))
        start = e
    if total - start > 0.3:
        segs.append((start, total))
    if len(segs) != len(ids):
        sys.exit(f"{voice}: našel jsem {len(segs)} replik, scénář jich má {len(ids)}. Zkontroluj pauzy v nahrávce.")
    return {i: (round(a, 3), round(b, 3)) for i, (a, b) in zip(ids, segs)}


def shot(n, line, src, a, b, opt, lines, voice):
    hold = opt.get("hold", 0)
    if line:
        la, lb = lines[line]
        dur = round(PAD_BEFORE + (lb - la) + PAD_AFTER + hold, 3)
    else:
        dur = opt["silent"]
    if src.endswith(".png"):
        vin = f"-loop 1 -t {dur} -i {src}"
        vf = "scale=1920:1080,format=yuv420p"
        for name in opt.get("box", []):
            x, y, w, h = AREAS[name]
            vf += f",drawbox=x={x - 6}:y={y - 6}:w={w + 12}:h={h + 12}:color=0xa594f9@0.95:t=6"
    else:
        length = b - a
        vin = f"-ss {a} -t {length} -i {src}"
        speed = length / dur
        vf = (f"setpts=PTS/{speed:.4f}" if speed > 1 else
              f"setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={dur - length + 0.5:.3f}")
        vf += ",scale=1920:1080,fps=30"
    if line:
        ain = f"-i {voice[line[0]]}"
        af = (f"[1:a]atrim={la}:{lb},asetpts=PTS-STARTPTS,adelay={int(PAD_BEFORE * 1000)}:all=1,apad,atrim=0:{dur},"
              f"loudnorm=I=-16:TP=-1.5:LRA=11[a]")
    else:
        ain = "-f lavfi -t {d} -i anullsrc=r=48000:cl=stereo".format(d=dur)
        af = f"[1:a]atrim=0:{dur}[a]"
    out = f"out/build/{n:02d}-{line or 'ticho'}.mp4"
    cmd = (f'ffmpeg -y -hide_banner -loglevel error {vin} {ain} -filter_complex '
           f'"[0:v]{vf},trim=0:{dur},setpts=PTS-STARTPTS[v];{af}" -map "[v]" -map "[a]" -t {dur} {ENC} {out}')
    return cmd, out, dur


def main():
    plan_only = "--plan" in sys.argv
    jids, aids = expected_ids()
    voice = voices()
    lines = {**detect(voice["J"], jids), **detect(voice["A"], aids)}
    (ROOT / "out/repliky.json").write_text(json.dumps(lines, indent=0))

    build = ROOT / "out/build"
    build.mkdir(parents=True, exist_ok=True)
    sh, scene_files, scene_durs, n = ["set -e"], [], [], 0
    for name, _, shots in SCENES:
        outs, total = [], 0.0
        for line, src, a, b, opt in shots:
            cmd, out, dur = shot(n, line, src, a, b, opt, lines, voice)
            sh += [f'echo "{n:02d} {name} {line or "-"} {dur}s"', cmd]
            outs.append(out)
            total += dur
            n += 1
        lst = build / f"scena-{name}.txt"
        lst.write_text("".join(f"file '{Path(o).name}'\n" for o in outs), newline="\n")
        sf = f"out/build/scena-{name}.mp4"
        sh.append(f"ffmpeg -y -hide_banner -loglevel error -f concat -safe 0 -i {lst.relative_to(ROOT).as_posix()} -c copy {sf}")
        scene_files.append(sf)
        scene_durs.append(total)

    # Prolínačky mezi scénami (xfade obraz, acrossfade zvuk).
    inputs = " ".join(f"-i {f}" for f in scene_files)
    fv, fa, offset, prev_v, prev_a = [], [], 0.0, "0:v", "0:a"
    for i in range(1, len(scene_files)):
        trans = SCENES[i - 1][1] or "fade"
        offset += scene_durs[i - 1] - XFADE
        fv.append(f"[{prev_v}][{i}:v]xfade=transition={trans}:duration={XFADE}:offset={offset:.3f}[v{i}]")
        fa.append(f"[{prev_a}][{i}:a]acrossfade=d={XFADE}[a{i}]")
        prev_v, prev_a = f"v{i}", f"a{i}"
    total = sum(scene_durs) - XFADE * (len(scene_files) - 1)
    fv.append(f"[{prev_v}]fade=t=out:st={total - 1.2:.3f}:d=1.2[vout]")
    sh.append(f'ffmpeg -y -hide_banner -loglevel error {inputs} -filter_complex "{";".join(fv + fa)}" '
              f'-map "[vout]" -map "[{prev_a}]" {ENC} -movflags +faststart out/cluster-radar.mp4')
    sh.append('echo "hotovo: out/cluster-radar.mp4"')
    (build / "build.sh").write_text("\n".join(sh) + "\n", newline="\n")
    for (name, _, _), d in zip(SCENES, scene_durs):
        print(f"  {name:11s} {d:5.1f} s")
    print(f"celkem {total:.1f} s ({int(total // 60)}:{int(total % 60):02d})")
    if not plan_only:
        docker("sh out/build/build.sh")


if __name__ == "__main__":
    main()
