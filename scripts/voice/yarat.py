#!/usr/bin/env python3
"""Yeni replikaları təsdiqlənmiş nümunə səslərlə yaradır (sahib, 22 Dek 2026 — daimi; pulsuz, kompüterdə işləyir).

  python3 scripts/voice/yarat.py <siyahi.json> <cəhdlər qovluğu> [toxumlar: 41,42,43]

siyahi.json: [{role, say}]. Hər (rol, mətn) üçün hər toxumla bir cəhd: <açar>__<toxum>.wav; mövcud fayl yenidən yaradılmır.
Parametrlər: parametrler.json (dəyişdirilmir). Nümunə səsin faylı dəyişibsə dayanır: personajın səsi başqa olardı.
"""
import hashlib, json, os, random, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('KOK') or os.path.dirname(os.path.dirname(HERE))


def key(role, say):
    return role + '_' + hashlib.sha1(say.encode()).hexdigest()[:10]


LETTERS = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'ay bee see dee ee eff gee aitch eye jay kay el em en oh pee cue ar ess tee you vee double-u ex why zee'.split()))


def letters(s, n=1):
    """24 Dek 2026 sınağı: cümlə tək hərflə başlayanda (“T, O, M…”) model ilk hərfi udurdu, “Ms.” isə “inz” kimi çıxırdı —
    hər cəhddə. Cümlənin əvvəlindəki hərf sırası hərfin adı ilə (“Tee, oh, em”), “Ms.” “Miz” kimi verilir; ekran mətni dəyişmir."""
    s = re.sub(r'\bMs\. ?', 'Miz ', s)
    def row(m):
        w = re.sub(r'\b[A-Z]\b', lambda x: LETTERS[x.group(0)], m.group(2)); return m.group(1) + w[0].upper() + w[1:]
    # 25 Dek 2026: “ay” yazılışını model “eye” oxuyurdu (N, A, M, E → “N I M E”): A hərf kimi qalır, sonrakı cəhdlərdə başqa yazılış;
    # tək hərf (“H”, “L, please.”, “F, five”) də udulurdu, o da hərfin adı ilə verilir
    LETTERS['A'] = ('A', 'Eh', 'ey')[(n - 1) % 3]
    if re.fullmatch(r'[A-Z]\.?', s): return LETTERS[s[0]][0].upper() + LETTERS[s[0]][1:] + '.'
    s = re.sub(r'\bHD\b', 'Aitch Dee', s)
    return re.sub(r'(^|[.?!] )(?!I, too\b)([A-Z](?:, (?:double )?[A-Z]\b)*)(?=[,?.]|$)', row, s)


def spoken(s, names, n=1):
    """modelə verilən yazılış: adlar adlar.json-dakı “modelə” kimi; tək söz böyük hərflə və nöqtə ilə (sakit deyilir)"""
    s = letters(s.strip(), n)
    for v in names.values(): s = s.replace(v['manifestdə'], ([v['modelə']] + v.get('başqa', []))[(n - 1) % (1 + len(v.get('başqa', [])))])
    s = s.replace('Hasanova', 'Hassanova')  # tək s “z” oxunurdu
    return s if len(s.split()) > 1 else s[0].upper() + s[1:].rstrip('.') + '.'


def icaze(siyahi):
    """Mənbə yoxlaması (sahib, 23 Dek 2026): siyahı yalnız `node scripts/source-check.cjs ses N siyahi.json` ilə, mətn tam yoxlanandan sonra yaranır"""
    p = siyahi + '.icaze'; sha = hashlib.sha256(open(siyahi, 'rb').read()).hexdigest()
    if not os.path.exists(p) or json.load(open(p, encoding='utf-8')).get('sha256') != sha: sys.exit('SƏSLƏNDİRMƏ BAĞLIDIR: bu siyahı mənbə yoxlamasından keçməyib və ya sonra dəyişib — node scripts/source-check.cjs ses <bölmə> ' + siyahi)


if __name__ == '__main__':
    icaze(sys.argv[1])
    import numpy as np, soundfile as sf, torch
    from qwen_tts import Qwen3TTSModel
    P = json.load(open(os.path.join(HERE, 'parametrler.json'), encoding='utf-8')); NAMES = {k: v for k, v in json.load(open(os.path.join(HERE, 'adlar.json'), encoding='utf-8')).items() if isinstance(v, dict) and 'modelə' in v}
    lines, out = json.load(open(sys.argv[1], encoding='utf-8')), sys.argv[2]; os.makedirs(out, exist_ok=True)
    seeds = [int(x) for x in sys.argv[3].split(',')] if len(sys.argv) > 3 else P['yaratma']['toxumlar']; wav = lambda r: os.path.join(ROOT, 'assets', 'voices', f'{r}.wav')
    for r, v in P['nümunə'].items():
        if hashlib.sha1(open(wav(r), 'rb').read()).hexdigest() != v['sha1']: sys.exit(f'{r}: nümunə səs təsdiqlənmiş fayl deyil ({wav(r)}) — dayandım.')
    # bfloat16 is quick only where the processor has it; elsewhere it is emulated (22 Dec 2026: 500 s a batch instead of 60)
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
