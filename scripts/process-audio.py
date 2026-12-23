#!/usr/bin/env python3
import json
import os
import re
import subprocess
import sys

import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get('AUDIO_OUT') or os.path.join(ROOT, 'assets', 'audio')
TEMPO = {'mascot': 0.94, 'girl': 0.90, 'boy': 0.90, 'friend': 0.85, 'narrator': 0.94, 'strangerF': 0.92, 'strangerM': 0.85, 'strangerM2': 0.85}
if os.environ.get('AUDIO_TEMPO'):
    TEMPO = {role: float(os.environ['AUDIO_TEMPO']) for role in TEMPO}
TARGET = -16.0
PEAK = -1.0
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
