#!/usr/bin/env python3
"""Lesson audio, step 3–5 of docs/SESLENDIRME.md (5 Dec 2026).

Takes the .wav files made in Colab (colab/ses_yarat.ipynb) and writes assets/audio/<id>.m4a:
  1. silence and breath noise at the start and the end are cut (a tap plays at once): below -40 dB over 30 ms,
     0.08 s kept at the start and 0.1 s at the end so no sound is clipped;
  2. every file gets the same loudness, -16 LUFS: the loudness is measured (ffmpeg loudnorm, pass 1; a clip shorter
     than the 0.4 s meter window is measured played 4 times in a row) and one plain gain is applied, so the voice is not
     pumped; when a peak would pass -1 dBTP a fast limiter takes off at most 6 dB, beyond that the gain is lowered;
     the finished .m4a is measured again and made quieter if AAC pushed a peak over -1 dBFS;
  3. mono AAC .m4a, 44.1 kHz (plays on iPhone and Android): 96 kbps since 5 Dec 2026 (64 kbps before; less hiss).
  0. first each role is slowed to ~140 words a minute (TEMPO, rubberband: pitch unchanged).

Usage: python3 scripts/process-audio.py <folder with wav/ and audio_manifest.json> [--only id1,id2]
Needs ffmpeg. Prints a short report; files whose loudness could not reach -16 LUFS are listed.
"""
import json
import os
import re
import subprocess
import sys

import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get('AUDIO_OUT') or os.path.join(ROOT, 'assets', 'audio')
# Speed per role (5 Dec 2026, user: “too fast”). The model speaks at ~170–230 words a minute; A1 learners need ~140;
# at 140 the user found it too slow (5 Dec), so ~155 for narrator and strangers.
# rubberband slows the voice down without changing its pitch. 1 = as generated.
# DNSMOS check (5 Dec): girl/boy/friend at 0.7–0.78 lost clarity (signal 2.95 → 2.14 for boy); at ~0.9 nothing is lost,
# so they are slowed only a little (user's choice) — the 0.75x button in the app is for slower listening.
# New İlora / Lamir / Tessa voices (5 Dec 2026): DNSMOS of their lines drops below tempo 0.85 (girl 2.70 → 2.47 at 0.85),
# so girl/boy 0.9 and friend 0.85 (Tessa speaks fastest).
TEMPO = {'mascot': 0.94, 'girl': 0.90, 'boy': 0.90, 'friend': 0.85, 'narrator': 0.94, 'strangerF': 0.92, 'strangerM': 0.85, 'strangerM2': 0.85}
if os.environ.get('AUDIO_TEMPO'):
    TEMPO = {role: float(os.environ['AUDIO_TEMPO']) for role in TEMPO}
TARGET = -16.0
PEAK = -1.0
# Cut by loudness over 30 ms (rms), not by single samples: Chirp 3 HD wavs start with ~0.5 s of breath/noise at
# about -44 dB, which a -50 dB sample-peak cut kept (6 Dec 2026: files were ~40% longer than speech).
TRIM = ('silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.08:detection=rms:window=0.03,'
        'areverse,silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.1:detection=rms:window=0.03,areverse')


MAX_LIMIT = 6.0
LIMITER = 'alimiter=limit=0.79:attack=2:release=40:level=0'  # 0.79 ≈ -2 dBFS sample peak ≈ -1 dBTP after AAC


def measure(path, loops=0):
    run = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-stream_loop', str(loops), '-i', path, '-af',
                          f'{TRIM},loudnorm=I={TARGET}:TP={PEAK}:print_format=json', '-f', 'null', '-'],
                         capture_output=True, text=True, check=True)
    data = json.loads(re.search(r'\{[^{}]*"input_i"[^{}]*\}', run.stderr).group(0))
    return float(data['input_i']), float(data['input_tp'])


def file_peak(path):
    """Sample peak of the decoded .m4a, as a player sees it (ebur128; astats missed AAC overshoot, 5 Dec 2026)."""
    run = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af', 'ebur128=peak=sample', '-f', 'null', '-'],
                         capture_output=True, text=True, check=True)
    return float(re.findall(r'Peak:\s+(-?[\d.]+|-inf) dBFS', run.stderr)[-1].replace('-inf', '-200'))


def slow(src, role, tmp):
    tempo = TEMPO.get(role, 1)
    if tempo >= 0.999:
        return src
    subprocess.run(['ffmpeg', '-hide_banner', '-v', 'error', '-y', '-i', src, '-af', f'rubberband=tempo={tempo}:detector=soft:window=long',
                    tmp], check=True)
    return tmp


def process(src, dst, role=''):
    tmp = os.path.join(tempfile.gettempdir(), 'ses_slow.wav')
    src = slow(src, role, tmp)
    loud, peak = measure(src)
    if loud == float('-inf') or loud < -70:
        loud, peak = measure(src, loops=3)
    gain = TARGET - loud
    over = peak + gain - PEAK
    limited = over > MAX_LIMIT
    if limited:
        gain -= over - MAX_LIMIT
    # AAC can add a little to a peak: the finished file is measured, and if it passes -1 dBFS it is made again quieter.
    for _ in range(4):
        chain = f'{TRIM},volume={gain:.2f}dB' + (f',{LIMITER}' if peak + gain > PEAK else '')
        subprocess.run(['ffmpeg', '-hide_banner', '-v', 'error', '-y', '-i', src, '-af', chain,
                        '-ac', '1', '-ar', '44100', '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', dst],
                       check=True)
        out = file_peak(dst)
        if out <= PEAK:
            break
        gain -= out - PEAK + 0.2
        limited = True
    # The finished file's own loudness (15 Dec 2026: 134 files had come out at -18 … -21.9 LUFS unnoticed; the report
    # showed only the loudness of the source, before the gain — scripts/relevel-audio.py fixed them).
    final = measure(dst)[0]
    if final == float('-inf') or final < -70:
        final = measure(dst, loops=3)[0]
    return loud, gain, limited, final


def main():
    src = sys.argv[1]
    only = None
    if '--only' in sys.argv:
        only = set(sys.argv[sys.argv.index('--only') + 1].split(','))
    manifest = json.load(open(os.path.join(src, 'audio_manifest.json'), encoding='utf-8'))
    os.makedirs(OUT, exist_ok=True)
    done, limited, missing, quiet = 0, [], [], []
    for e in manifest['entries']:
        if only and e['id'] not in only:
            continue
        wav = os.path.join(src, 'wav', e['id'] + '.wav')
        if not os.path.exists(wav):
            missing.append(e['id'])
            continue
        loud, gain, lim, final = process(wav, os.path.join(OUT, e['id'] + '.m4a'), e['role'])
        if lim:
            limited.append(f"{e['id']} (mənbə {loud:.1f} → hazır {final:.1f} LUFS, {gain:+.1f} dB) {e['text']}")
        if final < -17:
            quiet.append(f"{e['id']} ({final:.1f} LUFS) {e['text']}")
        done += 1
        if done % 200 == 0:
            print(done, flush=True)
    print(f'hazır: {done}, wav yoxdur: {len(missing)}, pik səbəbindən bir az sakit qalan: {len(limited)}')
    for row in limited:
        print('  ', row)
    for m in missing:
        print('   yoxdur:', m)
    if quiet:
        print(f'⚠ hazır faylı -17 LUFS-dən sakit olan: {len(quiet)} (düzəlt: python3 scripts/relevel-audio.py --below -17 --dry, sonra --dry olmadan)')
        for row in quiet:
            print('  ', row)


if __name__ == '__main__':
    main()
