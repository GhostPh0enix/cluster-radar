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
    ("predmluva", "fade", [
        ("B01", "karty/predmluva-1.png", 0, 0, {"layout": "velka", "hold": 0.4}),
        ("B02", "karty/predmluva-2.png", 0, 0, {"layout": "velka", "hold": 0.4}),
        ("B03", "karty/predmluva-3.png", 0, 0, {"layout": "velka", "hold": 0.6}),
    ]),
    ("platby", "fade", [
        ("J01", "out/platby.webm", 3, 6, {}),
        ("A01", "out/platby.webm", 6, 9, {}),
        ("A02", "out/platby.webm", 9, 12, {}),
        ("J02", "out/platby.webm", 12, 19, {}),
        ("A03", "out/platby.webm", 19, 56, {}),
        ("A04", "out/platby.webm", 56.5, 64, {"hold": 2.0}),
        ("J03", "out/platby.webm", 64, 72, {"hold": 1.2}),
    ]),
    ("titul", "fade", [("A05", "karty/uvod.png", 0, 0, {"hold": 2.0})]),
    ("certifikat", "smoothleft", [
        ("J04", "out/certifikat.webm", 0, 5, {}),
        ("A06", "out/certifikat.webm", 5.5, 9, {"chibi": "anna"}),
        ("J05", "out/certifikat.webm", 9, 15, {"chibi": "nikdo"}),
        ("A07", "out/certifikat.webm", 59.5, 71, {"hold": 1.5}),
    ]),
    ("porucha", "fade", [
        ("J06", "out/porucha.webm", 0, 4, {}),
        ("A08", "out/porucha.webm", 4, 7, {}),
        ("J07", "out/porucha.webm", 7, 12, {}),
        ("A09", "out/porucha.webm", 44, 66, {"hold": 2.0}),
        (None, "karty/mezi.png", 0, 0, {"silent": 1.6}),
        ("A10", "out/porucha.webm", 274, 280, {"hold": 1.0}),
        ("J08", "out/porucha.webm", 280, 283, {"hold": 0.6}),
    ]),
    ("stav", "fadeblack", [
        ("A11", "karty/stav.png", 0, 0, {"box": ["hotovo", "moduly"], "hold": 0.8}),
        ("A12", "karty/stav.png", 0, 0, {"box": ["graf"], "hold": 0.8}),
        ("A13", "karty/stav.png", 0, 0, {"box": ["testovani"], "hold": 0.8}),
        ("A14", "karty/stav.png", 0, 0, {"box": ["pristi"], "hold": 0.8}),
    ]),
    ("konec", None, [("A15", "karty/konec.png", 0, 0, {"hold": 2.0})]),
]


# Chibi (video/chibi.md): obrázek k replice. Kdo nemluví, drží poslední obrázek a je ztlumený (out/chibi/*-tlum.png).
CHIBI = {
    "B01": ("jana", 4), "B02": ("jana", 2), "B03": ("jana", 1),
    "J01": ("jana", 1), "J02": ("jana", 2), "J03": ("jana", 3), "J04": ("jana", 1), "J05": ("jana", 2),
    "J06": ("jana", 1), "J07": ("jana", 2), "J08": ("jana", 4),
    "A01": ("anna", 2), "A02": ("anna", 1), "A03": ("anna", 2), "A04": ("anna", 2), "A05": ("anna", 4),
    "A06": ("anna", 1), "A07": ("anna", 2), "A08": ("anna", 1), "A09": ("anna", 2), "A10": ("anna", 3),
    "A11": ("anna", 4), "A12": ("anna", 4), "A13": ("anna", 2), "A14": ("anna", 1), "A15": ("anna", 4),
}
# V předmluvě mluví Anna (B), ale obrázek Jany se mění podle toho, co Anna o Janě říká.
PROLOG_ANNA = 1


def png_size(path):
    with open(ROOT / path, "rb") as f:
        head = f.read(24)
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def frame(src, opt):
    return opt.get("frame", False)  # rámeček 70 % (dnes nepoužité, stránky jdou přes celou obrazovku)


def chibi_layer(state, speaker, layout):
    """Vrstvy chibi: Jana vlevo, Anna vpravo. Mluvčí plně, druhá postava ztlumená a menší (zarovnané dolů)."""
    tag = {"obsah-male": "roh"}.get(layout, layout if layout in ("velka", "ramec", "obsah") else "roh")
    out = []
    for who in ("jana", "anna"):
        active = who == speaker or tag == "velka"  # v předmluvě jsou vidět obě naplno
        path = f"out/chibi/{who}-{state[who]}-{tag}{'' if active else '-tlum'}.png"
        w, h = png_size(path)
        if tag == "velka":
            x = 90 if who == "jana" else 1920 - w - 90
            y = 1080 - h - 10
        elif layout in ("obsah", "obsah-male"):
            # stránka přes celou obrazovku: dole v prázdné části obsahu, Jana vpravo od menu, Anna vlevo od chatu
            x = 290 if who == "jana" else 1420 - w
            y = 1080 - h
        elif tag == "ramec":
            # pod zmenšeným obrazem (konec rámečku y=776): nic důležitého nezakrývají
            x = 14 if who == "jana" else 1920 - w - 14
            y = 1080 - 4 - h
        else:
            x = 14 if who == "jana" else 1920 - w - 16
            y = 1080 - 8 - h
        out.append((path, x, y))
    return out


ENC = "-c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -r 30 -c:a aac -b:a 160k -ar 48000 -ac 2"


def docker(args, capture=False):
    cmd = ["docker", "run", "--rm", "--entrypoint", "sh", "-v", f"{ROOT.resolve()}:/w", "-w", "/w", FFMPEG_IMAGE, "-c", args]
    return subprocess.run(cmd, capture_output=capture, text=True, env={"MSYS_NO_PATHCONV": "1", **__import__("os").environ})


def voices():
    files = {Path(f).stem.lower(): f for f in glob.glob(str(ROOT / "Hlas" / "*.mp3"))}
    jana = next((v for k, v in files.items() if k.startswith(("jana", "iana"))), None)
    anna = next((v for k, v in files.items() if k.startswith("anna") and "predmluva" not in k), None)
    prolog = next((v for k, v in files.items() if "predmluva" in k), None)
    if not jana or not anna or not prolog:
        sys.exit(f"chybí nahrávky v Hlas/ (našel jsem {list(files)})")
    rel = lambda f: Path(f).relative_to(ROOT).as_posix()
    return {"J": rel(jana), "A": rel(anna), "B": rel(prolog)}


def expected_ids():
    ids = re.findall(r"^\| ([JAB]\d\d) \|", (ROOT / "scenar.md").read_text(encoding="utf-8"), re.M)
    return {k: [i for i in ids if i[0] == k] for k in "JAB"}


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


def shot(n, line, src, a, b, opt, lines, voice, layers):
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
        # fps=30 před tpad: klipy z Playwrightu mají proměnnou snímkovou frekvenci, tpad by jinak nedržel snímek.
        vf = (f"setpts=(PTS-STARTPTS)/{speed:.4f},fps=30" if speed > 1 else
              f"setpts=PTS-STARTPTS,fps=30,tpad=stop_mode=clone:stop_duration={dur - length + 0.5:.3f}")
        vf += ",scale=1920:1080"
        if "zoom" in opt:  # přiblížení oblasti (x, y, w, h) v souřadnicích nahrávky 1920×1080
            zx, zy, zw, zh = opt["zoom"]
            vf += f",crop={zw}:{zh}:{zx}:{zy},scale=1920:1080"
    if line:
        ain = f"-i {voice[line[0]]}"
        af = (f"[1:a]atrim={la}:{lb},asetpts=PTS-STARTPTS,adelay={int(PAD_BEFORE * 1000)}:all=1,apad,atrim=0:{dur},"
              f"loudnorm=I=-16:TP=-1.5:LRA=11[a]")
    else:
        ain = "-f lavfi -t {d} -i anullsrc=r=48000:cl=stereo".format(d=dur)
        af = f"[1:a]atrim=0:{dur}[a]"
    out = f"out/build/{n:02d}-{line or 'ticho'}.mp4"
    cin = " ".join(f"-i {p}" for p, _, _ in layers)
    if frame(src, opt):
        # Obraz zmenšený na 70 % v rámečku nahoře uprostřed, pod ním a po stranách místo pro postavičky.
        cin += f" -loop 1 -t {dur} -i karty/pozadi.png"
        bg = 2 + len(layers)
        chain = [f"[0:v]{vf},trim=0:{dur},setpts=PTS-STARTPTS,scale=1344:756,pad=1348:760:2:2:color=0x3a3f58[ui]",
                 f"[{bg}:v]scale=1920:1080,format=yuv420p[bgv]", "[bgv][ui]overlay=286:16[b0]"]
    else:
        chain = [f"[0:v]{vf},trim=0:{dur},setpts=PTS-STARTPTS[b0]"]
    prev = "b0"
    for i, (_, x, y) in enumerate(layers):
        chain.append(f"[{prev}][{2 + i}:v]overlay={x}:{y}:format=auto[b{i + 1}]")
        prev = f"b{i + 1}"
    chain.append(f"[{prev}]format=yuv420p[v]")
    cmd = (f'ffmpeg -y -hide_banner -loglevel error {vin} {ain} {cin} -filter_complex '
           f'"{";".join(chain)};{af}" -map "[v]" -map "[a]" -t {dur} {ENC} {out}')
    return cmd, out, dur


def main():
    plan_only = "--plan" in sys.argv
    ids = expected_ids()
    voice = voices()
    lines = {}
    for k in "JAB":
        lines.update(detect(voice[k], ids[k]))
    (ROOT / "out/repliky.json").write_text(json.dumps(lines, indent=0))

    build = ROOT / "out/build"
    build.mkdir(parents=True, exist_ok=True)
    sh, scene_files, scene_durs, n = ["set -e"], [], [], 0
    state = {"jana": 4, "anna": PROLOG_ANNA}
    for name, _, shots in SCENES:
        outs, total = [], 0.0
        for line, src, a, b, opt in shots:
            speaker = None
            if line:
                who, img = CHIBI[line]
                state[who] = img
                speaker = "anna" if line[0] in "AB" else "jana"
            # Postavičky jen v předmluvě (velké) a ve scénách s rámečkem; na kartách (titul, stav, závěr) ne.
            layout = opt.get("layout", "ramec" if frame(src, opt) else ("obsah" if src.endswith(".webm") else None))
            layers = chibi_layer(state, speaker, layout) if layout else []
            # Kde by postavička zakryla důležitý obsah (seznam domén), jen jedna nebo žádná.
            only = opt.get("chibi")
            if only == "nikdo":
                layers = []
            elif only:
                layers = [l for l in layers if f"/{only}-" in l[0]]
            cmd, out, dur = shot(n, line, src, a, b, opt, lines, voice, layers)
            sh += [f'echo "{n:02d} {name} {line or "-"} {dur}s"', cmd]
            outs.append(out)
            total += dur
            n += 1
        lst = build / f"scena-{name}.txt"
        lst.write_text("".join(f"file '{Path(o).name}'\n" for o in outs), newline="\n")
        sf = f"out/build/scena-{name}.mp4"
        sh.append(f"ffmpeg -y -hide_banner -loglevel error -f concat -safe 0 -i {lst.relative_to(ROOT).as_posix()} -fflags +genpts {ENC} {sf}")
        scene_files.append(sf)
        scene_durs.append(total)

    (build / "build.sh").write_text("\n".join(sh) + "\n", newline="\n")
    for (name, _, _), d in zip(SCENES, scene_durs):
        print(f"  {name:11s} {d:5.1f} s")
    if plan_only:
        total = sum(scene_durs) - XFADE * (len(scene_files) - 1)
        print(f"celkem {total:.1f} s ({int(total // 60)}:{int(total % 60):02d})")
        return
    docker("sh out/build/build.sh")
    final(scene_files)


def probe(path):
    out = docker(f"ffprobe -v error -select_streams v -show_entries stream=duration -of csv=p=0 {path}", capture=True)
    return float(out.stdout.strip())


def final(scene_files):
    """Obraz: xfade scén po dvojicích. Zvuk: každá scéna se posune (adelay) přesně na začátek své scény ve výsledném
    obrazu a smíchá (amix), takže hlas nikdy neujede od obrazu."""
    durs = [probe(f) for f in scene_files]
    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d - XFADE
    total = t + XFADE
    sh = ["set -e", f"cp {scene_files[0]} out/build/acc-0.mp4"]
    acc = durs[0]
    for i in range(1, len(scene_files)):
        trans = SCENES[i - 1][1] or "fade"
        sh.append(f'ffmpeg -y -hide_banner -loglevel error -i out/build/acc-{i - 1}.mp4 -i {scene_files[i]} -filter_complex '
                  f'"[0:v][1:v]xfade=transition={trans}:duration={XFADE}:offset={acc - XFADE:.3f}[v]" -map "[v]" -an '
                  f'-c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -r 30 out/build/acc-{i}.mp4')
        acc = acc + durs[i] - XFADE
    ins = " ".join(f"-i {f}" for f in scene_files)
    delays = ";".join(f"[{i}:a]adelay={int(st * 1000)}:all=1[a{i}]" for i, st in enumerate(starts))
    mix = "".join(f"[a{i}]" for i in range(len(scene_files)))
    sh.append(f'ffmpeg -y -hide_banner -loglevel error {ins} -filter_complex "{delays};{mix}amix=inputs={len(scene_files)}:'
              f'normalize=0:duration=longest,atrim=0:{total:.3f}[a]" -map "[a]" -c:a aac -b:a 160k out/build/zvuk.m4a')
    last = f"out/build/acc-{len(scene_files) - 1}.mp4"
    sh.append(f'ffmpeg -y -hide_banner -loglevel error -i {last} -i out/build/zvuk.m4a -filter_complex '
              f'"[0:v]fade=t=out:st={total - 1.2:.3f}:d=1.2[v];[1:a]afade=t=out:st={total - 1.2:.3f}:d=1.2[a]" '
              f'-map "[v]" -map "[a]" -t {total:.3f} {ENC} -movflags +faststart out/cluster-radar.mp4')
    sh.append('echo "hotovo: out/cluster-radar.mp4"')
    (ROOT / "out/build/final.sh").write_text("\n".join(sh) + "\n", newline="\n")
    print(f"celkem {total:.1f} s ({int(total // 60)}:{int(total % 60):02d})")
    docker("sh out/build/final.sh")


if __name__ == "__main__":
    main()
