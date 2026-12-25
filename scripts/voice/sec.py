#!/usr/bin/env python3
"""Yeni səslər üçün: hər sətrin cəhdlərindən ən yaxşısını seçir, son hala gətirir və ölçür (sahib, 22 Dek 2026 — daimi).

  python3 scripts/voice/sec.py <siyahi.json> <cəhdlər qovluğu> <çıxış qovluğu> [--pay i/n] [--mos mos.json]

siyahi.json: [{role, say}]; cəhdlər: <açar>__<toxum>.wav (yarat.py). Çıxış: <açar>.m4a və secim.json[.payi].
Sıra: 1) xam cəhd: sözlər düzdürmü, cümlənin tonu (nəqli enir, sual qalxır/enir), səs öz nümunəsinə oxşayırmı, təmizlik;
2) son hal: H zəifdirsə qaldırılır, cümlələr arası fasilə 0,2–0,5 s, oradakı nəfəs susdurulur, sürət (parametrler.json), sonra
process-audio.py (kəsmə, −16 LUFS, m4a); 3) hazır fayl olc.py ilə ölçülür — problemsiz ilk cəhd götürülür, heç biri problemsiz
deyilsə ən yaxşısı “problem” ilə yazılır (yenidən yaradılmalıdır). Hədlər: scripts/lib/voice-quality.cjs (node ilə çağırılır).
"""
import glob, hashlib, importlib.util, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('KOK') or os.path.dirname(os.path.dirname(HERE))
sys.dont_write_bytecode = True
os.environ.setdefault('OMP_NUM_THREADS', '1')
sys.path.insert(0, HERE)
import numpy as np, soundfile as sf, parselmouth
from scipy.signal import butter, sosfiltfilt
import olc
from olc import SR, env, islands, load, pitch
from yarat import key

P = json.load(open(os.path.join(HERE, 'parametrler.json'), encoding='utf-8'))
COMMA, LIST = [json.load(open(os.path.join(HERE, 'qaydalar.json'), encoding='utf-8'))['fasile'][k] - .04 for k in ('vergul', 'siyahi')]
LISTED = re.compile(r'\b(?:[A-Z]|zero|one|two|three|four|five|six|seven|eight|nine), (?=(?:double )?(?:[A-Z]\b|zero\b|one\b|two\b|three\b|four\b|five\b|six\b|seven\b|eight\b|nine\b))')   # hərf və rəqəm sırası; “Number nine, Here you are” sıra deyil
RISE = {'sorry', 'yes', 'no', 'ok', 'and you', 'lamir', 'ilora', 'tessa', 'bili', 'nora'}
sents = lambda t: [x.strip() for x in re.findall(r'[^.?!]+[.?!]?', t.replace('Mr.', 'Mr').replace('Ms.', 'Ms')) if x.strip()]


def kind(s):
    b = re.sub(r"[^a-z ]", '', s.lower()).strip()
    if not s.endswith('?'): return 'fall'
    if b in RISE or re.match(r'(is|are|am|do|does|can)\b', b): return 'echo' if re.search(r'\bor\b', b) else 'rise'   # seçim sualı (“Are you hungry or thirsty?”) sonda enir
    # “My wallet?”, “And your friend?”: sual sözü yoxdur, səs qalxa da, enə də bilər (25 Dek 2026: 8 yarımtonluq “what” həddi bunlara səhv tətbiq olunurdu)
    return 'wh' if re.search(r'\b(what|whats|where|wheres|who|whos|whose|when|which|why|how|hows|or)\b', b) else 'echo'


def slope(a, t0, t1, step=.01):
    """yarımton: sonuncu ~60 ms-in tonu ilə ondan əvvəlkinin fərqi; None = ölçülmür"""
    x, f = olc.tone(a, step); f = f[(x >= t0) & (x <= t1) & (f > 0)]
    if len(f) < 10: return None
    s = 12 * np.log2(f / np.median(f)); return float(np.median(s[-6:]) - np.median(s[max(0, len(s) - 22):-8] if len(s) > 22 else s[:-6]))


def tone_cost(a, say, step=.01, gap=.14):
    """tonun qiyməti: nəqli cümlə sonda enməli, “Sorry?” qalxmalı, “What's …?” çox qalxmamalı"""
    d, h = env(a); A = islands(d, h, gap); S = sents(say)
    if len(A) != len(S): A = [(A[0][0], A[-1][1])]; S = S[-1:]
    c = 0; why = []
    for s, (x, y) in zip(S, A):
        k = kind(s); v = slope(a, x, y, step)
        if v is None: c += 1
        elif k == 'rise': c += max(0, 3 - v) * 2 + max(0, v - 12)
        elif k == 'fall': c += max(0, v + .5) * 2.2
        elif k == 'echo': c += max(0, v - 12)
        else: c += max(0, v - 3) * 1.2
        if v is not None and ((k == 'rise' and v < 0) or (k == 'fall' and v > 2.5) or (k == 'wh' and v > 8) or (k == 'echo' and v > 14)): why.append(f'ton: “{s}” {v:+.1f}')
    return c, why


def h_boost(a, after):
    """cümlə `after` saniyəsindən sonra başlayır: ilk saitdən əvvəlki H hissəsi zəifdirsə yalnız o hissə qaldırılır"""
    w = int(SR * .005); e_ = lambda y: 20 * np.log10(np.array([np.sqrt((y[i:i + w] ** 2).mean() + 1e-12) for i in range(0, len(y) - w, w)]))
    e = e_(a); hi = e_(sosfiltfilt(butter(4, [1000, 8000], 'band', fs=SR, output='sos'), a)); X, F = pitch(a)
    v = [x for x, f in zip(X, F) if f > 0 and x >= after and e[min(len(e) - 1, int(x / .005))] > e.max() - 16]
    if not v: return a
    k = int(v[0] / .005); V = e[k + 2:k + 14].mean(); b = k
    while b > 0 and e[b] - V > -13: b -= 1
    s = b
    while s > 0 and hi[s - 1] - V > -58 and b - s < 30: s -= 1
    n = b - s + 1
    if n < 3: return a
    top = np.sort(hi[s:b + 1])[-max(2, n // 2):].mean() - V; g = float(np.clip(P['h']['hədəf'] - top, 0, P['h']['ən çox'])); t = np.arange(len(a)) / SR
    up = np.clip((t - (s * .005 - .005)) / .008, 0, 1); dn = np.clip(((b + 1) * .005 + .006 - t) / .012, 0, 1)
    return a * 10 ** (g * (.5 - .5 * np.cos(np.pi * up)) * (.5 - .5 * np.cos(np.pi * dn)) / 20)


def tempo_of(role, say, talk):
    """təsdiqlənmiş sürət qaydası: rolun tempi, 5+ sözdə ×0,88; hələ də sürətlidirsə həddin altına (parametrler.json)"""
    n = len(say.split()); t = P['temp'][role] * (P['uzun cümlə'] if n >= 5 else 1); rate = len(re.sub(r'[^A-Za-z0-9]', '', say)) / talk
    top = next((v for w, v in P['ən çox hərf/s'] if n >= w), None)
    return round(max(P['ən az temp'], min(t, top / rate) if top else t), 3)


def finish(a, role, say, dst):
    d, h = env(a); A = islands(d, h, .16); S = sents(say)
    if len(A) != len(S) and len(S) > 1: A = islands(d, h, .08) if len(islands(d, h, .08)) == len(S) else A
    if re.match(r'H[a-z]', say): a = h_boost(a, 0)
    if len(A) == len(S):
        for s, x in zip(S[1:], A[1:]):
            if s[0] == 'H': a = h_boost(a, float(x[0]))
    t = tempo_of(role, say, sum(y - x for x, y in A)); out = [a[:int(A[0][1] * SR)]]; lo, hi = [v * t for v in P['fasilə']]
    if len(S) == 1 and not LISTED.search(say): hi = min(hi, COMMA * t)
    elif LISTED.search(say): hi = min(hi, LIST * t)  # hərf və rəqəm sırası: öz həddi
    # bir cümlənin içi: vergül fasiləsi axın həddini keçmir (24 Dek 2026: 0,5 s-ə qədər qalırdı); hərf və rəqəm sırası ayrıdır
    for i, ((x0, y0), (x1, y1)) in enumerate(zip(A[:-1], A[1:])):
        g = a[int(y0 * SR):int(x1 * SR)].copy(); L = len(g) / SR
        if L > .12:  # nəfəs və küy: fasilənin içi susdurulur, kənarları yumşaq
            tt = np.arange(len(g)) / SR; g *= 10 ** (-60 * np.clip((tt - .03) / .02, 0, 1) * np.clip((L - .05 - tt) / .02, 0, 1) / 20)
        if len(A) == len(S) and L < lo: m = len(g) // 2; g = np.concatenate([g[:m], np.zeros(int((lo - L) * SR)), g[m:]])
        if L > hi:
            m = int(hi / 2 * SR); u = int(.01 * SR); p, q = g[:m].copy(), g[-m:].copy(); f = np.linspace(0, 1, u); g = np.concatenate([p[:-u], p[-u:] * (1 - f) + q[:u] * f, q[u:]])
        out += [g, a[int(x1 * SR):int(y1 * SR)] if i < len(A) - 2 else a[int(x1 * SR):]]
    with tempfile.TemporaryDirectory() as tmp:
        w1, w2 = tmp + '/1.wav', tmp + '/2.wav'; sf.write(w1, np.concatenate(out), SR)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', w1, '-af', f'atempo={t:.4f}', w2], check=True)
        PA.process(w2, dst, '')
    return t


def judge(ms):
    """hazır faylların problemləri — qərarı yoxlamanın özü verir (voice-quality.cjs)"""
    js = "const q=require(process.argv[1]);let s='';process.stdin.on('data',d=>s+=d).on('end',()=>console.log(JSON.stringify(JSON.parse(s).map(m=>q.problemsOf(m)))))"
    return json.loads(subprocess.run(['node', '-e', js, os.path.join(os.path.dirname(HERE), 'lib', 'voice-quality.cjs')], input=json.dumps(ms), capture_output=True, text=True, check=True).stdout)


def icaze(siyahi):
    """Mənbə yoxlaması (sahib, 23 Dek 2026): siyahı yalnız `node scripts/source-check.cjs ses N siyahi.json` ilə, mətn tam yoxlanandan sonra yaranır"""
    p = siyahi + '.icaze'; sha = hashlib.sha256(open(siyahi, 'rb').read()).hexdigest()
    if not os.path.exists(p) or json.load(open(p, encoding='utf-8')).get('sha256') != sha: sys.exit('SƏSLƏNDİRMƏ BAĞLIDIR: bu siyahı mənbə yoxlamasından keçməyib və ya sonra dəyişib — node scripts/source-check.cjs ses <bölmə> ' + siyahi)


if __name__ == '__main__':
    icaze(sys.argv[1])
    sp = importlib.util.spec_from_file_location('pa', os.path.join(ROOT, 'scripts', 'process-audio.py')); PA = importlib.util.module_from_spec(sp); sp.loader.exec_module(PA); PA.TEMPO = {}
    opt = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    lines, takes, out = json.load(open(sys.argv[1], encoding='utf-8')), sys.argv[2], sys.argv[3]; os.makedirs(out, exist_ok=True); i, n = map(int, (opt('--pay') or '0/1').split('/'))
    MOS = json.load(open(opt('--mos'))) if opt('--mos') else {}; olc.NAMES = {k: v for k, v in json.load(open(os.path.join(HERE, 'adlar.json'), encoding='utf-8')).items() if isinstance(v, dict) and 'modelə' in v}; res = {}
    for v in lines[i::n]:
        role, say = v['role'], v['say']; k = key(role, say); L = []; short = len(say.split()) == 1
        for p in sorted(glob.glob(f'{takes}/{k}__*.wav')):
            a = load(p)
            if len(a) < SR * .15 or np.abs(a).max() < .01: continue
            own, other, who = olc.likeness(a, role); c, why = tone_cost(a, say); name = os.path.basename(p)[:-4]
            L.append((c * (.5 if short else 1) + (1 - own) * 14 + max(0, other - own) * 25 - MOS.get(name, 0) * 6, name, why))
        best = None
        for c, name, why in sorted(L):
            dst = f'{out}/{name}.m4a'
            try: t = finish(load(f'{takes}/{name}.wav'), role, say, dst); m = olc.measure(dst, role, say)
            except (subprocess.CalledProcessError, ValueError, IndexError) as e:  # pozulmuş cəhd: qalanlar dayanmasın, bu cəhd seçilmir
                print('⚠ cəhd pozuqdur', name, type(e).__name__, flush=True); continue
            bad = judge([m])[0] + ([['ton', x] for x in why] if not short else [])
            if best is None or len(bad) < len(best['problem']): best = dict(rol=role, metn=say, cehd=name, suret=t, problem=bad, olcu=m)
            if not bad: break
        for f in glob.glob(f'{out}/{k}__*.m4a'):
            if not best or os.path.basename(f)[:-4] != best['cehd']: os.remove(f)
        res[k] = best or dict(rol=role, metn=say, cehd=None, problem=[['yox', 'cəhd yoxdur']])
        print('✓' if best and not best['problem'] else '✗', role, '|', say, '|', (best or {}).get('cehd', '')[-3:], (best or {}).get('problem'), flush=True)
    json.dump(res, open(f'{out}/secim.json' + (f'.pay{i}' if n > 1 else ''), 'w'), ensure_ascii=False, indent=0)
