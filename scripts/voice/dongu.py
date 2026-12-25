#!/usr/bin/env python3
"""Yarat → yoxla → səbəbə görə yenidən yarat, ən çox 3 cəhd (sahib, 24 Dek 2026 — daimi; docs/SES_STANDARTI.md §6).

  python3 scripts/voice/dongu.py <dest.json> <iş qovluğu> [dövr]

dövr: 2, 3 … — səbəb tapılıb düzəldiləndən sonra, sahibin yeni icazəsi ilə keçməyənlərin yeni 3 cəhdi (yeni toxum, yeni qovluq).

dest.json-u node scripts/voice/dest.cjs yaradır (icazəsiz işləmir). Hər sətir: bir cəhd → sec.py emalı → ölçü (olc.py + axin.py,
yaradandan ayrı modellər) → qərar (voice-quality.cjs + voice-flow.cjs). Keçməyəndə səbəbə görə mətnin durğusu və ya temperatur
dəyişir. 3 cəhddən sonra: insan.siyahi.json, tətbiqə qoşulmur. Eyni problem sətirlərin 40%-dən çoxundadırsa, dayanır (kod 3).
Çıxış: <iş>/secim.json (qos.cjs üçün), <iş>/insan.siyahi.json, <iş>/tarixce.jsonl (hər cəhd). Yarımçıq iş davam edir.
"""
import json, os, random, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); LIB = os.path.join(os.path.dirname(HERE), 'lib')
sys.path.insert(0, HERE); sys.dont_write_bytecode = True


def ask(what, data):
    """qərarı node verir: hədlər bir yerdədir"""
    js = """const F=require(process.argv[1]+'/voice-flow.cjs'),Q=require(process.argv[1]+'/voice-quality.cjs');let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const a=JSON.parse(s);
const f={qerar:a=>a.map(x=>[...Q.problemsOf(x.olcu),...Q.whoProblems(x.olcu.rol,x.olcu.metn,Q.INTRO??{}),...F.flowProblems(x.axin,x.olcu)]),novbeti:a=>a.map(x=>F.nextTry(x.say,x.tarix)),toplu:a=>F.systemic(a),iz:a=>a.map(x=>F.mechanism(x.role,x.say,undefined,x.uzun)),insan:a=>a.map(x=>F.earReasons(x.role,x.say))};console.log(JSON.stringify(f[process.argv[2]](a)))})"""
    return json.loads(subprocess.run(['node', '-e', js, LIB, what], input=json.dumps(data), capture_output=True, text=True, check=True).stdout)


def loop(lines, make, test, out, batch=12, say=print, uzun=False):
    """make([(sətir, ayar, cəhd nömrəsi)]) → [cəhd adı]; test(sətir, cəhd adı) → {olcu, axin, suret, ton: [[bənd, izah]]}. Qayıdır: (secim, insan, dayandı)"""
    from yarat import key
    LOG = os.path.join(out, 'tarixce.jsonl'); H = {}
    if os.path.exists(LOG):
        for r in map(json.loads, open(LOG, encoding='utf-8')): H.setdefault(r['acar'], []).append(r)
    K = {key(v['role'], v['say']): v for v in lines}; done = lambda k: any(not r['problem'] for r in H.get(k, []))
    first = [r[0] for k, r in H.items() if k in K]; stop = ask('toplu', first)
    while not stop:
        # əvvəl hamının 1-ci cəhdi: ümumi səhv 2-ci cəhdə vaxt getmədən görünsün
        todo = sorted((k for k in K if not done(k) and len(H.get(k, [])) < 3), key=lambda k: (len(H.get(k, [])), len(K[k]['say']), k))[:batch]
        if not todo: break
        level = len(H.get(todo[0], [])); todo = [k for k in todo if len(H.get(k, [])) == level]
        sets = ask('novbeti', [dict(say=K[k]['say'], tarix=H.get(k, [])) for k in todo]); t = time.time()
        names = make([(K[k], s, level + 1) for k, s in zip(todo, sets)]); res = [test(K[k], n) for k, n in zip(todo, names)]
        bad = ask('qerar', [r for r in res]); f = open(LOG, 'a', encoding='utf-8')
        for k, s, n, r, b in zip(todo, sets, names, res, bad):
            row = dict(acar=k, rol=K[k]['role'], metn=K[k]['say'], cehd_no=level + 1, cehd=n, modele=s['modele'], temperatur=s.get('temperatur'), sebeb=s['sebeb'], problem=b + r.get('ton', []), suret=r['suret'], olcu=r['olcu'], axin=r['axin'], vaxt=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
            H.setdefault(k, []).append(row); f.write(json.dumps(row, ensure_ascii=False) + '\n')
            say('✓' if not row['problem'] else '✗', level + 1, K[k]['role'], '|', K[k]['say'], '|', '; '.join(p[1] for p in row['problem']))
        f.close(); say(f'— {sum(map(done, K))}/{len(K)} keçdi, dəstə {time.time() - t:.0f} s')
        first = [r[0] for k, r in H.items() if k in K]; stop = ask('toplu', first)
    ears = dict(zip(K, ask('insan', [dict(role=v['role'], say=v['say']) for v in K.values()]))); iz = dict(zip(K, ask('iz', [dict(role=v['role'], say=v['say'], uzun=v.get('ref') or uzun) for v in K.values()]))); S, I = {}, []
    for k, v in K.items():
        rows = H.get(k, []);
        if not rows: continue
        b = min(rows, key=lambda r: (len(r['problem']), r['cehd_no'])); ok = not b['problem']
        S[k] = dict(rol=v['role'], metn=v['say'], cehd=b['cehd'], suret=b['suret'], problem=b['problem'], olcu=b['olcu'], axin=b['axin'], mex=iz[k], cehd_sayi=len(rows))
        if (not ok and len(rows) >= 3) or ears[k]: I.append(dict(rol=v['role'], metn=v['say'], cehd=b['cehd'], cehd_sayi=len(rows), sebeb=[p[1] for p in b['problem']] + ears[k], qosulur=ok))
    json.dump(S, open(out + '/secim.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0); json.dump(I, open(out + '/insan.siyahi.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return S, I, stop


if __name__ == '__main__':
    from yarat import icaze, spoken, key
    icaze(sys.argv[1])
    import numpy as np, soundfile as sf, torch, importlib.util
    from qwen_tts import Qwen3TTSModel
    import olc, sec, axin, hashlib
    P = sec.P; lines = json.load(open(sys.argv[1], encoding='utf-8')); out = sys.argv[2].rstrip('/'); os.makedirs(out + '/xam', exist_ok=True)
    NAMES = olc.NAMES = {k: v for k, v in json.load(open(os.path.join(HERE, 'adlar.json'), encoding='utf-8')).items() if isinstance(v, dict) and 'modelə' in v}; wav = lambda r: os.path.join(sec.ROOT, 'assets', 'voices', f'{r}.wav')
    for r, v in P['nümunə'].items():
        if hashlib.sha1(open(wav(r), 'rb').read()).hexdigest() != v['sha1']: sys.exit(f'{r}: nümunə səs təsdiqlənmiş fayl deyil — dayandım.')
    DOVR = int(sys.argv[3]) if len(sys.argv) > 3 else 1; UZUN = DOVR >= 3   # 3-cü dövr: hər sətir uzun nümunədən
    HREF = {r: v for r, v in P.get('nümunə uzun' if UZUN else 'nümunə H', {}).items() if isinstance(v, dict)}
    for r, v in HREF.items():
        if hashlib.sha1(open(os.path.join(sec.ROOT, v['fayl']), 'rb').read()).hexdigest() != v['sha1']: sys.exit(f'{r}: “H” nümunəsi təsdiqlənmiş fayl deyil — dayandım.')
    sp = importlib.util.spec_from_file_location('pa', os.path.join(sec.ROOT, 'scripts', 'process-audio.py')); sec.PA = importlib.util.module_from_spec(sp); sp.loader.exec_module(sec.PA); sec.PA.TEMPO = {}
    quick = any(f in open('/proc/cpuinfo').read() for f in ('avx512_bf16', 'amx_bf16'))
    m = Qwen3TTSModel.from_pretrained(P['model'], revision=P['versiya'], device_map='cpu', dtype=torch.bfloat16 if quick else torch.float32, low_cpu_mem_usage=True)
    LINES = json.load(open(sys.argv[1], encoding='utf-8'))
    voice = {r: m.create_voice_clone_prompt(ref_audio=wav(r), ref_text=v['mətn'], x_vector_only_mode=False)[0] for r, v in P['nümunə'].items()}; hv = {r: m.create_voice_clone_prompt(ref_audio=os.path.join(sec.ROOT, v['fayl']), ref_text=v['mətn'], x_vector_only_mode=False)[0] for r, v in HREF.items()}; yv = {r: m.create_voice_clone_prompt(ref_audio=os.path.join(sec.ROOT, v['fayl']), ref_text=v['mətn'], x_vector_only_mode=False)[0] for r, v in P.get('nümunə yavaş', {}).items() if isinstance(v, dict) and any(x.get('ref') == 'yavaş' and x['role'] == r for x in LINES)}; pick = lambda v: yv[v['role']] if v.get('ref') == 'yavaş' else voice[v['role']] if v.get('ref') == 'esas' else hv[v['role']] if v['role'] in hv and (UZUN or v['say'][:1] in 'Hh') else voice[v['role']]; sha1 = lambda p: hashlib.sha1(open(p, 'rb').read()).hexdigest(); B = [0]

    def make(q):
        names = [f"{key(v['role'], v['say'])}__{P['yaratma']['toxumlar'][n - 1] + (100 * DOVR if UZUN else 0)}" for v, _, n in q]; groups = {}
        for i, (_, s, _) in enumerate(q): groups.setdefault(s.get('temperatur'), []).append(i)
        for temp, ix in groups.items():
            B[0] += 1; z = (DOVR - 1) * 104729 + q[ix[0]][2] * 7919 + B[0]; random.seed(z); np.random.seed(z); torch.manual_seed(z); torch.set_num_threads(os.cpu_count())
            w, sr = m.generate_voice_clone(text=[spoken(q[i][1]['modele'], NAMES, q[i][2] if UZUN else 1) for i in ix], language=['English'] * len(ix), voice_clone_prompt=[pick(q[i][0]) for i in ix], non_streaming_mode=True, max_new_tokens=P['yaratma']['max_new_tokens'], **({'temperature': temp, 'subtalker_temperature': temp} if temp else {}))
            for i, x in zip(ix, w): sf.write(f'{out}/xam/{names[i]}.wav', x, sr)
        return names

    def test(v, name):
        a = olc.load(f'{out}/xam/{name}.wav'); dst = f'{out}/{name}.m4a'; short = len(v['say'].split()) == 1
        try: why = [] if short else sec.tone_cost(a, v['say'])[1]; t = sec.finish(a, v['role'], v['say'], dst); return dict(olcu=olc.measure(dst, v['role'], v['say']), axin=axin.full(dst, v['role'], v['say']), suret=t, ton=[['ton', x] for x in why])
        except (subprocess.CalledProcessError, ValueError, IndexError) as e: return dict(olcu=dict(rol=v['role'], metn=v['say'], suret=0, lufs=0, pik=0, bas=0, son=0, vurgu=0), axin=dict(metn=v['say']), suret=None, ton=[['pozuq', f'cəhd ölçülmür ({type(e).__name__})']])

    S, I, stop = loop(lines, make, test, out, P['yaratma']['dəstə'] if quick else 4, lambda *x: print(*x, flush=True), UZUN)
    print(f"BİTDİ: {sum(not v['problem'] for v in S.values())}/{len(lines)} keçdi, insan siyahısı {len(I)}")
    if stop: print(f"DAYANDI: “{stop['bend']}” problemi {stop['say']}/{stop['cem']} sətirdədir — əsas səbəb araşdırılmalıdır, kütləvi yaratma davam etmir"); sys.exit(3)
