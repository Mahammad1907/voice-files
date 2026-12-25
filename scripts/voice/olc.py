#!/usr/bin/env python3
"""Səs keyfiyyəti ölçüləri (sahib, 22 Dek 2026 — daimi; qaydalar: docs/SESLENDIRME.md “Səs keyfiyyəti qaydaları”).

Hazır səs faylını ölçür və <qovluq>/olcu.json yazır; qiymət vermir — hədlərə görə qərarı scripts/check-voice-quality.cjs verir.
Fayl dəyişəndə (sha1) yenidən ölçülür, dəyişməyənin ölçüsü qalır.

  python3 scripts/voice/olc.py audio/qwen3-b1              — ölçülməmiş fayllar
  python3 scripts/voice/olc.py audio/qwen3-b1 --pay 0/3    — üçdə biri (üç proses yanaşı işləyə bilər), sonra --yig
  python3 scripts/voice/olc.py audio/qwen3-b1 --yig        — payları olcu.json-a yığ

Qovluqda: <id>.m4a və siyahi.json {id: {rol, metn}}. Lazımdır: ffmpeg və numpy, scipy, praat-parselmouth, torch, transformers,
faster-whisper (hamısı pulsuz, kompüterdə işləyir; quraşdırma: scripts/voice/README.md).
"""
import glob, hashlib, json, os, re, subprocess, sys
os.environ.setdefault('OMP_NUM_THREADS', '1')
import numpy as np, parselmouth
from scipy.signal import butter, sosfiltfilt

ROOT = os.environ.get('LINGUA_ROOT') or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SR = 24000
VOWELS = set('ə ʌ ɐ a ɑ aː ɑː æ ɛ e eː eɪ ɪ i iː ᵻ ɔ ɔː oː oʊ o u uː ʊ ɚ ɪɹ ɔːɹ oːɹ ɑːɹ aɪ aʊ ʉ'.split())
LO = {'ɔ', 'ɔː', 'oː', 'ɔːɹ', 'oːɹ'}
FORMANT = dict(boy=5000, mascot=5000)  # ən yüksək formant (Hz): kişi səsi 5000, qadın 5500


def load(path, rate=SR):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', str(rate), '-f', 'f32le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype='float32').astype('float64')


def env(a, win=.02, hop=.005):
    w, h = int(SR * win), int(SR * hop)
    n = max(1, (len(a) - w) // h + 1)
    return 20 * np.log10(np.array([np.sqrt((a[i * h:i * h + w] ** 2).mean() + 1e-12) for i in range(n)])), hop


def pitch(a):
    p = parselmouth.Sound(a, SR).to_pitch_ac(time_step=.005, pitch_floor=70, pitch_ceiling=500, voicing_threshold=.45)
    return p.xs(), p.selected_array['frequency']


def tone(a, step=.005):
    """tonun iki mərhələli ölçüsü: əvvəl səsin öz tonu tapılır, sonra hədlər ona görə qoyulur (hədləri özümüz sınaqla seçmişik).
    Tək 70–500 Hz hədlə cümlə sonunun boğuq hissəsi bir oktava aşağı oxunurdu: 25 Dek 2026-da “vurğu” sayılan 300 səsdən 281-i belə yalan
    çıxdı. Sınaq: qəsdən şişirdilmiş tonu köhnəsi qədər tutur (32/33 və 56/67; köhnə 28/35 və 57/67)."""
    run = lambda lo, hi: parselmouth.Sound(a, SR).to_pitch_ac(time_step=step, pitch_floor=lo, pitch_ceiling=hi, voicing_threshold=.45)
    f = run(70, 600).selected_array['frequency']; f = f[f > 0]
    if len(f) < 5: return pitch(a)
    lo, hi = np.percentile(f, [35, 65]); p = run(max(60, .6 * lo), min(700, 2.5 * hi)); return p.xs(), p.selected_array['frequency']


def loudness(path):
    """-16 LUFS yoxlaması: process-audio.py-nin öz ölçüsü (0,4 saniyədən qısa fayl 4 dəfə ardıcıl ölçülür)"""
    def one(loops):
        run = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-stream_loop', str(loops), '-i', path, '-af', 'loudnorm=I=-16:TP=-1:print_format=json', '-f', 'null', '-'], capture_output=True, text=True, check=True)
        d = json.loads(re.search(r'\{[^{}]*"input_i"[^{}]*\}', run.stderr).group(0))
        return float(d['input_i']), float(d['input_tp'])
    v = one(0)
    return v if v[0] > -70 else one(3)


# ── nitq hissələri və fasilələr ──
def islands(d, h, gap=.10, below=30):
    on = np.where(d > d.max() - below)[0]
    out = [[on[0], on[0]]]
    for j in on[1:]:
        if (j - out[-1][1]) * h > gap: out.append([j, j])
        else: out[-1][1] = j
    return [(x * h, y * h + .02) for x, y in out]


def no_tail(p, h):
    """sözün sönən sonu (“five” — v) nəfəs deyil: boşluğun əvvəlində fasiləsiz enən hissə (ən çox 0,1 s) atılır. Nəfəs enib yenidən qalxır, ona görə qalır (25 Dek 2026)"""
    k = 0
    while k + 1 < len(p) and k * h < .1 and p[k + 1] < p[k] - .2: k += 1
    return p[k:]


def onset_h(a):
    """H: ilk saitdən əvvəlki 160 ms-də 1–8 kHz səsin 10 ms-lik izi (saitin gücünə görə dB); neçə ardıcıl 10 ms −45 dB-dən güclüdür"""
    w = int(SR * .01)
    e = lambda y: 20 * np.log10(np.array([np.sqrt((y[i:i + w] ** 2).mean() + 1e-12) for i in range(0, len(y) - w, w)]))
    full = e(a); X, F = pitch(a); peak = full.max()
    k = int(next(x for x, f in zip(X, F) if f > 0 and full[min(len(full) - 1, int(x / .01))] > peak - 14) / .01)
    hi = e(sosfiltfilt(butter(4, [1000, 8000], 'band', fs=SR, output='sos'), a)); vowel = full[k + 1:k + 7].mean()
    trace = [round(float(x - vowel)) for x in hi[max(0, k - 16):k + 1]]
    n = 0
    for x in trace[-2::-1]:
        if x < -45: break
        n += 1
    return dict(ms=n * 10, db=int(max(trace[-1 - n:-1], default=-99)), iz=trace[-9:])


# ── fonem tanıyan: eyni səsin nümunəsi qabağa qoyulur ki, model dili və səsi tanısın ──
_m = {}
def phonemes(a16, role):
    import torch, librosa
    from transformers import Wav2Vec2ForCTC
    from huggingface_hub import hf_hub_download
    if 'm' not in _m:
        name = 'facebook/wav2vec2-lv-60-espeak-cv-ft'
        _m['v'] = json.load(open(hf_hub_download(name, 'vocab.json'))); _m['i'] = {i: p for p, i in _m['v'].items()}; _m['m'] = Wav2Vec2ForCTC.from_pretrained(name).eval()
    if role not in _m:
        r = load(os.path.join(ROOT, 'assets', 'voices', f'{role}.wav')); d, h = env(r, .03, .01); q = d < d.max() - 30
        cut = next((i for i in range(int(1.2 / h), min(len(q) - 12, int(4 / h))) if q[i:i + 12].all()), int(2.2 / h))
        _m[role] = librosa.resample(r.astype('float32'), orig_sr=SR, target_sr=16000)[:int(cut * h * 16000)]
    c = _m[role]; x = a16 * np.sqrt((c ** 2).mean()) / max(1e-6, np.sqrt((a16 ** 2).mean())); n0 = len(c) + 6400
    y = np.concatenate([c, np.zeros(6400, 'float32'), x, np.zeros(4000, 'float32')]).astype('float32'); y = (y - y.mean()) / (y.std() + 1e-7)
    with torch.no_grad(): L = _m['m'](torch.tensor(y)[None]).logits[0].softmax(-1).numpy()
    st = .02; L = L[int((n0 / 16000 - .1) / st):]; ids = L.argmax(-1); out = []; prev = None; pad = _m['v'].get('<pad>', 0)
    for t, i in enumerate(ids):
        if i != pad and i != prev: out.append((_m['i'][i], round(t * st - .1, 2)))
        prev = i
    hs = [_m['v'][s] for s in ('h', 'ɦ') if s in _m['v']]; first = next((t for p, t in out if p not in ('h', 'ɦ')), .3); k = int((first + .1) / st)
    return out, round(float(L[max(0, k - 14):k + 1][:, hs].sum(-1).max()), 2)


def name_shape(a, role, ph, who):
    """Lamir: 2-ci sait [i] (F2 yuxarı) və sonda r (F3 düşür) · İlora: 1-ci sait [i] (F2 yuxarı; [ə]/[a] olanda aşağı)"""
    seq = [p for p, _ in ph]; hit = None
    for i, p in enumerate(seq):
        if p != 'l': continue
        if who == 'Lamir' and i + 3 < len(seq) and seq[i + 1] in VOWELS and seq[i + 2] == 'm': hit = (i + 1, i + 3)
        if who == 'İlora' and 0 < i < len(seq) - 1 and seq[i - 1] in VOWELS and seq[i + 1] in VOWELS: 
            if hit is None or seq[i + 1] in LO or seq[hit[1]] not in LO: hit = (i - 1, i + 1)   # adda l-dən sonra [ɔ]: “color”, “hello” ad deyil (25 Dek 2026)
    if not hit: return None
    s = parselmouth.Sound(a, SR); I = s.to_intensity(75, time_step=.005)
    F = s.to_formant_burg(time_step=.005, max_number_of_formants=5, maximum_formant=FORMANT.get(role, 5500), window_length=.025); P = s.to_pitch(time_step=.005, pitch_floor=70, pitch_ceiling=500)
    t = np.arange(0, s.duration, .005); g = lambda f: np.nan_to_num(np.array([f(x) or 0 for x in t], float)); med = lambda v: np.array([np.median(v[max(0, i - 3):i + 4]) for i in range(len(v))])
    lev, voiced = g(I.get_value), g(P.get_value_at_time) > 0; f2, f3 = [med(g(lambda x, k=k: F.get_value_at_time(k, x))) for k in (2, 3)]; ok = voiced & (lev > lev.max() - 30)
    x, y = ph[hit[0]][1], ph[hit[1]][1]
    if who == 'Lamir':
        nxt = [q for p, q in ph[hit[1] + 1:] if p not in ('ɹ', 'ɚ', 'ɪɹ', 'ɾ')]; e = min(nxt[0] if nxt else t[-1], y + .5); ix = np.where(ok & (t >= y - .02) & (t < e + .05))[0]
        if len(ix) < 8: return None
        pk = ix[np.argmax(f2[ix[:max(6, int(len(ix) * .7))]])]; near = ix[(ix >= pk - 4) & (ix <= pk + 4)]; last = ix[ix >= pk]
        return dict(ad=who, F2=int(np.median(f2[near])), r=round(1 - float(np.percentile(f3[last], 8) / np.median(f3[near])), 2))
    ix = np.where(ok & (t >= x - .05) & (t < y - .06))[0]
    if len(ix) < 4: return None
    pk = ix[np.argmax(f2[ix])]; near = ix[(ix >= pk - 3) & (ix <= pk + 3)]
    return dict(ad=who, F2=int(np.median(f2[near])), sait=seq[hit[0]])


# ── kimin səsidir: 6 personajın təsdiqlənmiş nümunə səsi ilə müqayisə ──
CAST = ('narrator', 'mascot', 'girl', 'boy', 'friend', 'strangerF')
def voiceprint(a):
    import torch, librosa, onnxruntime, torchaudio.compliance.kaldi as kaldi
    from huggingface_hub import hf_hub_download
    if 'k' not in _m:
        o = onnxruntime.SessionOptions(); o.intra_op_num_threads = 1
        _m['k'] = onnxruntime.InferenceSession(hf_hub_download('inclusionAI/Ming-3.0-tts-0.5B', 'campplus.onnx'), sess_options=o, providers=['CPUExecutionProvider'])
    x = librosa.resample(a.astype('float32'), orig_sr=SR, target_sr=16000)
    if len(x) < 48000: x = np.tile(x, 48000 // len(x) + 1)[:48000]  # qısa söz 3 saniyəyə qədər təkrarlanır
    f = kaldi.fbank(torch.tensor(x)[None], num_mel_bins=80, dither=0, sample_frequency=16000); f = f - f.mean(0, keepdim=True)
    v = np.array(_m['k'].run(None, {_m['k'].get_inputs()[0].name: f[None].numpy()})[0]).flatten(); return v / np.linalg.norm(v)


def likeness(a, role):
    """öz nümunəsinə oxşarlıq, başqalarından ən yaxını və onun rolu"""
    if 'ref' not in _m: _m['ref'] = {r: voiceprint(load(os.path.join(ROOT, 'assets', 'voices', f'{r}.wav'))) for r in CAST}
    # sahibin dinlədiyi personajlar bir nümunə ilə yox, təsdiqlənmiş səslərin ortası ilə tanınır (kimlik.py)
    if 'iz' not in _m:
        f = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kimlik.json'); K = json.load(open(f, encoding='utf-8')) if os.path.exists(f) else dict(rollar={}, iz={}); _m['iz'] = {r: np.array(v) for r, v in K['iz'].items()}; _m['rollar'] = K['rollar']
    ref = _m['iz'] if role in _m['rollar'] else _m['ref']
    z = voiceprint(a); c = {r: float(z @ v) for r, v in ref.items()}; o = max((r for r in CAST if r != role), key=c.get)
    return round(c[role], 2), round(c[o], 2), o


def heard(a16):
    if 'w' not in _m:
        from faster_whisper import WhisperModel
        _m['w'] = WhisperModel('small.en', device='cpu', compute_type='int8', cpu_threads=1)
    seg, _ = _m['w'].transcribe(np.pad(a16, (8000, 8000)), beam_size=5, language='en')
    return ' '.join(x.text.strip() for x in seg)


def measure(path, role, text):
    import librosa
    a = load(path); a16 = librosa.resample(a.astype('float32'), orig_sr=SR, target_sr=16000); d, h = env(a); top = d.max(); A = islands(d, h)
    pause = [no_tail(d[int((x[1] + .03) / h):int((y[0] - .09) / h)] - top, h) for x, y in zip(A, A[1:])]; pause = [p for p in pause if len(p) > 3]
    talk = sum(y - x for x, y in A); f = tone(a)[1]; f = f[f > 0]; st = 12 * np.log2(f / np.median(f)); loud = d[d > top - 25]; lufs, tp = loudness(path)
    on = np.where(d > top - 40)[0]
    m = dict(sha1=hashlib.sha1(open(path, 'rb').read()).hexdigest(), rol=role, metn=text, uzun=round(len(a) / SR, 2), danisiq=round(talk, 2),
             soz=len(text.split()), suret=round(len(re.sub(r"[^A-Za-z0-9]", '', text)) / talk, 1), bas=round(on[0] * h, 2), son=round(len(a) / SR - on[-1] * h - .02, 2),
             lufs=round(lufs, 1), pik=round(tp, 1), ton_hz=round(float(np.median(f))), vurgu=round(float(np.percentile(st, 95) - np.percentile(st, 5)), 1), guc=round(float(np.percentile(loud, 95) - np.percentile(loud, 50)), 1))
    if pause: m['nefes'] = round(float(max(p.max() for p in pause)))
    if len(A) > 1: m['fasile'] = [round(y[0] - x[1], 2) for x, y in zip(A, A[1:])]
    who = next((k for k, v in NAMES.items() if k in ('İlora', 'Lamir') and v['manifestdə'] in text), None); is_h = bool(re.match(r"h(?!our|onest)", text, re.I))
    if who or is_h:
        ph, prob = phonemes(a16, role)
        if is_h: m['H'] = dict(onset_h(a), eh=prob)
        if who: m['ad'] = name_shape(a, role, ph, who)
    own, other, who = likeness(a, role); m['kim'] = dict(oz=own, basqa=other, rol=who)
    m['esit'] = heard(a16)
    import axin; m['herf'] = axin.literal(a)   # ikinci tanıyan: hərf-hərf (voice-quality.cjs reads)
    return m


if __name__ == '__main__':
    NAMES = {k: v for k, v in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'adlar.json'), encoding='utf-8')).items() if isinstance(v, dict) and 'modelə' in v}
    folder = sys.argv[1].rstrip('/'); opt = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    out = os.path.join(folder, 'olcu.json'); have = json.load(open(out, encoding='utf-8')) if os.path.exists(out) else {}
    lines = json.load(open(os.path.join(folder, 'siyahi.json'), encoding='utf-8')); sha = lambda p: hashlib.sha1(open(p, 'rb').read()).hexdigest()
    part = lambda i: f'{out}.pay{i}'
    save = lambda p, d: open(p, 'w', encoding='utf-8').write('{\n' + ',\n'.join(f'{json.dumps(k)}: {json.dumps(d[k], ensure_ascii=False)}' for k in sorted(d)) + '\n}\n')
    if '--yig' in sys.argv:
        for p in sorted(glob.glob(out + '.pay*')): have.update(json.load(open(p, encoding='utf-8'))); os.remove(p)
        save(out, {k: v for k, v in have.items() if k in lines}); print('ölçü yığıldı:', len(have)); sys.exit()
    i, n = map(int, (opt('--pay') or '0/1').split('/')); only = set((opt('--yalniz') or '').split(',')) - {''}
    files = {k: os.path.join(folder, k + '.m4a') for k in sorted(lines)}; groups = {}
    for k, p in files.items():
        s = sha(p) if os.path.exists(p) else None
        if s and (not only or k in only) and have.get(k, {}).get('sha1') != s: groups.setdefault((s, lines[k]['rol'], lines[k]['metn']), []).append(k)
    new = {}
    for (s, role, text), ids in sorted(groups.items(), key=lambda x: x[1])[i::n]:
        m = measure(files[ids[0]], role, text)
        for k in ids: new[k] = m
    if n > 1: save(part(i), new)
    else: have.update(new); save(out, {k: v for k, v in have.items() if k in lines})
    print(f'ölçüldü: {len(new)} fayl ({i + 1}/{n})')
