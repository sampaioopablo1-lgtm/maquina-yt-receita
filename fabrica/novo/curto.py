# -*- coding: utf-8 -*-
"""Short vertical no formato que roda no feed: b-roll real em tela cheia,
corte a cada frase, legenda grande palavra a palavra com a palavra-chave
destacada, narracao edge-tts e trilha baixa por baixo.

Uso: python3 fabrica/novo/curto.py roteiro.json saida.mp4

roteiro.json:
{
  "voz": "pt-BR-AntonioNeural", "rate": "+8%",
  "trilha": "caminho/ou/url.mp3",            (opcional)
  "linhas": [
    {"fala": "Voce chega em casa esgotado?", "clip": "https://...mp4",
     "destaque": ["esgotado"], "hook": "ESGOTADO TODO DIA?"},  hook so na 1a
    ...
  ]
}
"""
import asyncio, json, os, re, subprocess, sys, tempfile, urllib.request

W, H, FPS = 1080, 1920, 30
FONTE = "Inter ExtraBold"


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(cmd[:4]) + "\n" + r.stderr[-1500:])
    return r.stdout


def dur(p):
    return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", p]).strip())


async def _tts(texto, voz, rate, mp3):
    import edge_tts
    kw = {"proxy": os.environ["HTTPS_PROXY"]} if os.environ.get("HTTPS_PROXY") else {}
    c = edge_tts.Communicate(texto, voz, rate=rate, boundary="WordBoundary", **kw)
    palavras = []
    with open(mp3, "wb") as f:
        async for ch in c.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                palavras.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
    return palavras


def tts(texto, voz, rate, mp3):
    for i in range(3):
        try:
            return asyncio.run(_tts(texto, voz, rate, mp3))
        except Exception:
            if i == 2:
                raise


def baixa(url, dest):
    if os.path.exists(url):
        return url
    if not os.path.exists(dest):
        sh(["curl", "-sfL", "-A", "Mozilla/5.0", "-o", dest, url])
    return dest


def t_ass(s):
    cs = int(round(s * 100))
    return "%d:%02d:%02d.%02d" % (cs // 360000, cs // 6000 % 60, cs // 100 % 60, cs % 100)


def norm(w):
    return re.sub(r"[^\wÀ-ÿ]", "", w.lower())


def ass(linhas_palavras, hook, total):
    """Legenda em blocos de ate 3 palavras; a palavra falada fica amarela e
    cresce, as destacadas ficam amarelas o tempo todo."""
    cab = """[Script Info]
ScriptType: v4.00+
PlayResX: %d
PlayResY: %d
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,%s,112,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,9,4,5,60,60,0,1
Style: Hook,%s,104,&H00000000,&H00000000,&H0000E5FF,&H0000E5FF,1,0,0,0,100,100,0,0,3,22,0,8,70,70,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (W, H, FONTE, FONTE)
    ev = []
    if hook:
        ev.append("Dialogue: 1,%s,%s,Hook,,0,0,0,,{\\fad(0,200)}%s" % (t_ass(0), t_ass(2.2), hook.upper()))
    for palavras, destaque, ini in linhas_palavras:
        dest = set(norm(d) for d in destaque)
        blocos = [palavras[i:i + 2] for i in range(0, len(palavras), 2)]
        for bi, b in enumerate(blocos):
            fim_bloco = (blocos[bi + 1][0][0] if bi + 1 < len(blocos) else b[-1][1] + 0.25) + ini
            for wi, (a, z, _) in enumerate(b):
                s = a + ini
                e = (b[wi + 1][0] + ini) if wi + 1 < len(b) else fim_bloco
                partes = []
                for wj, (_, _, txt) in enumerate(b):
                    t = txt.upper()
                    if wj == wi:
                        partes.append("{\\c&H0000E5FF&\\fscx112\\fscy112}%s{\\r}" % t)
                    elif norm(txt) in dest:
                        partes.append("{\\c&H0000E5FF&}%s{\\r}" % t)
                    else:
                        partes.append(t)
                pop = "{\\pos(%d,%d)\\t(0,80,\\fscx104\\fscy104)\\t(80,160,\\fscx100\\fscy100)}" % (W // 2, int(H * 0.62)) if wi == 0 else "{\\pos(%d,%d)}" % (W // 2, int(H * 0.62))
                ev.append("Dialogue: 0,%s,%s,Cap,,0,0,0,,%s%s" % (t_ass(s), t_ass(e), pop, " ".join(partes)))
    return cab + "\n".join(ev) + "\n"


def main(roteiro, saida):
    R = json.load(open(roteiro, encoding="utf-8"))
    voz = R.get("voz", "pt-BR-AntonioNeural")
    rate = R.get("rate", "+8%")
    tmp = tempfile.mkdtemp(prefix="curto_")
    segs, auds, lp = [], [], []
    t = 0.0
    for i, L in enumerate(R["linhas"]):
        mp3 = os.path.join(tmp, "a%02d.mp3" % i)
        palavras = tts(L["fala"], voz, rate, mp3)
        d = dur(mp3) + 0.08
        clip = baixa(L["clip"], os.path.join(tmp, "c%02d.mp4" % i))
        cd = dur(clip)
        ss = max(0.0, min(L.get("inicio", 0.5), cd - d - 0.05)) if cd > d else 0.0
        seg = os.path.join(tmp, "v%02d.mp4" % i)
        zoom = "1.0+0.06*t/%.3f" % d
        vf = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
              "scale=w='trunc(%d*(%s)/2)*2':h='trunc(%d*(%s)/2)*2':eval=frame,"
              "crop=%d:%d,eq=contrast=1.08:saturation=1.1:brightness=-0.03,"
              "fps=%d,format=yuv420p") % (W, H, W, H, W, zoom, H, zoom, W, H, FPS)
        sh(["ffmpeg", "-y", "-v", "error", "-ss", "%.2f" % ss, "-stream_loop", "-1", "-i", clip,
            "-t", "%.3f" % d, "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", seg])
        segs.append(seg)
        auds.append((mp3, d))
        lp.append((palavras, L.get("destaque", []), t))
        t += d
    total = t
    lista = os.path.join(tmp, "l.txt")
    open(lista, "w").write("".join("file '%s'\n" % s for s in segs))
    base = os.path.join(tmp, "base.mp4")
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lista, "-c", "copy", base])
    # narracao com o pequeno respiro de cada linha
    voz_f = os.path.join(tmp, "voz.wav")
    inp, fl = [], []
    for k, (mp3, d) in enumerate(auds):
        inp += ["-i", mp3]
        fl.append("[%d:a]apad,atrim=0:%.3f[x%d]" % (k, d, k))
    fl.append("".join("[x%d]" % k for k in range(len(auds))) + "concat=n=%d:v=0:a=1[o]" % len(auds))
    sh(["ffmpeg", "-y", "-v", "error"] + inp + ["-filter_complex", ";".join(fl), "-map", "[o]", voz_f])
    legenda = os.path.join(tmp, "c.ass")
    open(legenda, "w", encoding="utf-8").write(ass(lp, R["linhas"][0].get("hook", ""), total))
    tri = R.get("trilha")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", base, "-i", voz_f]
    if tri:
        cmd += ["-stream_loop", "-1", "-i", baixa(tri, os.path.join(tmp, "m.mp3"))]
        af = ("[1:a]volume=1.0[v];[2:a]volume=0.10,afade=t=out:st=%.2f:d=1.2[m];"
              "[v][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=7[a]") % (total - 1.2)
    else:
        af = "[1:a]loudnorm=I=-14:TP=-1.5:LRA=7[a]"
    cmd += ["-filter_complex", af + ";[0:v]ass=%s[v]" % legenda, "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-c:a", "aac", "-b:a", "192k",
            "-ar", "48000", "-t", "%.3f" % total, "-movflags", "+faststart", saida]
    sh(cmd)
    print("ok", saida, "%.1fs" % total, "%d cortes" % len(segs))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
