#!/usr/bin/env python3
"""Axıcılıq ölçüsü (sahib, 24 Dek 2026 — daimi; docs/SES_STANDARTI.md): sözlərin yeri və sözlər arasındakı fasilələr.

Səsi yaradan model (Qwen3) burada iştirak etmir: sözlər facebook/wav2vec2-base-960h ilə yerinə bağlanır (forced alignment).
Qiymət vermir — hədlərə görə qərarı scripts/lib/voice-flow.cjs verir.

  python3 scripts/voice/axin.py siyahi.json axin.json [i/n]   — siyahi: [{fayl, rol, metn}], çıxış sha1-ə görə
"""
import hashlib, json, os, re, sys
os.environ.setdefault('OMP_NUM_THREADS', '1')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from olc import SR, load, pitch

MODEL, REV = 'facebook/wav2vec2-base-960h', '22aad52d435eb6dbaf354bdad9b0da84ce7d6156'
_m = {}


def words_of(text):
    """mətnin sözləri və hər sözdən sonrakı durğu işarəsi: [(söz, işarə)]"""
    return [(w, p.strip()[:1]) for w, p in re.findall(r"([A-Za-z][A-Za-z'’\-]*)([^A-Za-z]*)", text)]


def model():
    import torch
    from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor
    if 'm' not in _m:
        torch.set_num_threads(1)
        _m['p'] = Wav2Vec2Processor.from_pretrained(MODEL, revision=REV); _m['m'] = Wav2Vec2ForCTC.from_pretrained(MODEL, revision=REV).eval(); _m['v'] = _m['p'].tokenizer.get_vocab()


def literal(a):
    """eşidilən səslər hərf-hərf, dil bilgisi olmadan (“THIS COAT IS CHEAPER”)"""
    import librosa, torch
    model(); x = librosa.resample(np.asarray(a).astype('float32'), orig_sr=SR, target_sr=16000); x = (x - x.mean()) / (x.std() + 1e-7)
    with torch.no_grad(): L = _m['m'](torch.tensor(x)[None]).logits
    return _m['p'].batch_decode(L.argmax(-1))[0]


def align(a, words):
    """hər sözün (başlanğıc, son, əminlik) — saniyə; mətn səsə sığmırsa None"""
    import librosa, torch, torchaudio.functional as F
    model(); V = _m['v']; x = librosa.resample(np.pad(a, int(.2 * SR)).astype('float32'), orig_sr=SR, target_sr=16000); x = (x - x.mean()) / (x.std() + 1e-7)
    with torch.no_grad(): L = _m['m'](torch.tensor(x)[None]).logits.log_softmax(-1)
    ids, spans = [], []
    for w in words:
        c = [V[ch] for ch in w.upper().replace('’', "'") if ch in V and ch != '|']
        if not c: return None
        if ids: ids.append(V['|'])
        spans.append((len(ids), len(ids) + len(c))); ids += c
    if len(ids) >= L.shape[1]: return None
    path, sc = F.forced_align(L, torch.tensor([ids], dtype=torch.int32), blank=V['<pad>'])
    T = F.merge_tokens(path[0], sc[0].exp(), blank=V['<pad>']); k = x.shape[0] / 16000 / L.shape[1]
    return [(T[i].start * k - .2, T[j - 1].end * k - .2, float(np.mean([t.score for t in T[i:j]]))) for i, j in spans]


def edges(a, d):
    """kesik: səs hələ güclü ikən fayl bitir (son 10 ms-in gücü, pikə görə dB); qirpma: ardıcıl eyni zirvə nümunələri (clipping)"""
    top = np.abs(a).max(); hot = np.abs(a) >= top * .999; run = best = 0
    for x in hot if top > .9 else []:
        run = run + 1 if x else 0; best = max(best, run)
    return dict(kesik=round(float(d[-1] - d.max())), qirpma=int(best))


def language(a):
    """dil: çoxdilli Whisper (base) bu səsi hansı dildə sayır və ingiliscəyə nə qədər inanır (yalnız 3+ sözlü cümlədə mənalıdır)"""
    import librosa
    from faster_whisper import WhisperModel
    if 'w' not in _m: _m['w'] = WhisperModel('base', device='cpu', compute_type='int8', cpu_threads=1)
    l, p, every = _m['w'].detect_language(np.pad(librosa.resample(a.astype('float32'), orig_sr=SR, target_sr=16000), (4000, 4000)))
    return dict(dil=l, en=round(float(dict(every).get('en', 0)), 2))


def flow(a, text):
    """{araliq: [[söz, işarə, növbəti söz, sükut s]], soz_esit: ən zəif sözün əminliyi, ...}"""
    W = words_of(text)
    if not W: return None
    al = align(a, [w for w, _ in W])
    if not al: return None
    w = int(.01 * SR); d = 20 * np.log10(np.array([np.sqrt((a[i:i + w] ** 2).mean() + 1e-12) for i in range(0, max(1, len(a) - w), w)])); quiet = d < d.max() - 32; mute = d < d.max() - 55
    gaps = []
    for i in range(len(W) - 1):
        # sükut iki sözün ortası arasında axtarılır: hərfin dəqiq sərhədinə ehtiyac qalmır
        lo, hi = [int(max(0, (al[j][0] + al[j][1]) / 2) / .01) for j in (i, i + 1)]; best = run = 0; end = lo
        # “fifth floor”: iki zəif küylü samit (θ, f) 0,17 s −40…−50 dB-dir, fasilə deyil (25 Dek 2026); orada yalnız həqiqi sükut sayılır
        q = mute if re.search(r'(?:th|f|ff|gh|ph)$', W[i][0], re.I) and re.match(r'(?:f|th|ph)', W[i + 1][0], re.I) else quiet
        for t in range(lo, min(hi, len(quiet))):
            run = run + 1 if q[t] else 0
            if run > best: best, end = run, t
        gaps.append([W[i][0], W[i][1], W[i + 1][0], round(best * .01, 2)])
    X, P = pitch(a); f = P[P > 0]; mid = float(np.median(f)) if len(f) else 0; tone = []
    for s, e, _ in al:
        q = P[(X >= s - .03) & (X <= e + .05) & (P > 0)]; tone.append(round(float(12 * np.log2(np.median(q) / mid)), 1) if len(q) > 2 else None)
    return dict(araliq=gaps, soz=[[w, round(s, 2), round(e, 2), round(p, 2)] for (w, _), (s, e, p) in zip(W, al)], ton=tone,
                danisiq=round(al[-1][1] - al[0][0], 2), **edges(a, d))


def full(path, role, text):
    """bir faylın tam axıcılıq qeydi"""
    a = load(path); x = flow(a, text) or {}
    if len(text.split()) >= 3: x.update(language(a))
    return dict(sha1=hashlib.sha1(open(path, 'rb').read()).hexdigest(), rol=role, metn=text, **x)


if __name__ == '__main__':
    # siyahı: [{fayl, rol, metn}] (node scripts/ses.cjs yaradır); çıxış sha1-ə görə açılır
    L, out = json.load(open(sys.argv[1], encoding='utf-8')), sys.argv[2]; i, n = map(int, (sys.argv[3] if len(sys.argv) > 3 else '0/1').split('/')); R = {}
    for v in L[i::n]:
        r = full(v['fayl'], v['rol'], v['metn']); R[r['sha1']] = r
    json.dump(R, open(out + (f'.pay{i}' if n > 1 else ''), 'w', encoding='utf-8'), ensure_ascii=False); print('ölçüldü:', len(R))
