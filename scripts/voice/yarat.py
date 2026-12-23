#!/usr/bin/env python3
import hashlib, json, os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('SES_ROOT') or os.path.dirname(os.path.dirname(HERE))


def key(role, say):
    return role + '_' + hashlib.sha1(say.encode()).hexdigest()[:10]


def spoken(s, names):
    """modelə verilən yazılış: adlar adlar.json-dakı “modelə” kimi; tək söz böyük hərflə və nöqtə ilə (sakit deyilir)"""
    s = s.strip()
    for v in names.values(): s = s.replace(v['manifestdə'], v['modelə'])
    return s if len(s.split()) > 1 else s[0].upper() + s[1:].rstrip('.') + '.'


if __name__ == '__main__':
    import numpy as np, soundfile as sf, torch
    from qwen_tts import Qwen3TTSModel
    P = json.load(open(os.path.join(HERE, 'parametrler.json'), encoding='utf-8')); NAMES = {k: v for k, v in json.load(open(os.path.join(HERE, 'adlar.json'), encoding='utf-8')).items() if isinstance(v, dict) and 'modelə' in v}
    lines, out = json.load(open(sys.argv[1], encoding='utf-8')), sys.argv[2]; os.makedirs(out, exist_ok=True)
    seeds = [int(x) for x in sys.argv[3].split(',')] if len(sys.argv) > 3 else P['yaratma']['toxumlar']; wav = lambda r: os.path.join(ROOT, 'assets', 'voices', f'{r}.wav')
    for r, v in P['nümunə'].items():
        if hashlib.sha1(open(wav(r), 'rb').read()).hexdigest() != v['sha1']: sys.exit(f'{r}: nümunə səs təsdiqlənmiş fayl deyil ({wav(r)}) — dayandım.')
    quick = any(f in open('/proc/cpuinfo').read() for f in ('avx512_bf16', 'amx_bf16')); print('float', 16 if quick else 32, flush=True)
    m = Qwen3TTSModel.from_pretrained(P['model'], revision=P['versiya'], device_map='cpu', dtype=torch.bfloat16 if quick else torch.float32, low_cpu_mem_usage=True)   # 16 GB machine: never two copies at load
    voice = {r: m.create_voice_clone_prompt(ref_audio=wav(r), ref_text=v['mətn'], x_vector_only_mode=False)[0] for r, v in P['nümunə'].items()}
    U = sorted({(v['role'], v['say']) for v in lines}, key=lambda v: (len(v[1]), v)); n = P['yaratma']['dəstə'] if quick else 4
    path = lambda v, s: f'{out}/{key(*v)}__{s}.wav'
    for s in seeds:
        todo = [v for v in U if not os.path.exists(path(v, s))]
        for b in range(0, len(todo), n):
            q = todo[b:b + n]; z = s * 7919 + b + 1; random.seed(z); np.random.seed(z); torch.manual_seed(z); t = time.time()
            w, sr = m.generate_voice_clone(text=[spoken(v[1], NAMES) for v in q], language=['English'] * len(q), voice_clone_prompt=[voice[v[0]] for v in q], non_streaming_mode=True, max_new_tokens=P['yaratma']['max_new_tokens'])
            for v, x in zip(q, w): sf.write(path(v, s) + '.part', x, sr, format='WAV'); os.replace(path(v, s) + '.part', path(v, s))
            print('dəstə', s, b, len(q), round(time.time() - t, 1), 's', flush=True)
    print('BİTDİ', flush=True)
