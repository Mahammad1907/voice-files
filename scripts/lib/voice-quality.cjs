const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const ROOT = path.join(__dirname, '..', '..');
const readJson = (f, empty) => (fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : empty);
const NAME_FILE = readJson(path.join(ROOT, 'scripts', 'voice', 'adlar.json'), {});
const NAMES = Object.fromEntries(Object.entries(NAME_FILE).filter(([, v]) => v && v['modelə']));
const INTRO = NAME_FILE['təqdim'] || {};
const WHO = { girl: 'İlora', boy: 'Lamir', friend: 'Tessa', mascot: 'Bili', strangerF: 'Nora' };

const LIMIT = {
  h: { ms: 30, eh: .8 },                    // H: −45 dB-dən güclü ən azı 30 ms və fonem tanıyanın əminliyi
  suret: [[5, 14.6], [3, 17.5]],            // A1: 5+ sözlü cümlə ən çox 14,6 hərf/s, 3–4 sözlü 17,5 (fasiləsiz danışıq vaxtı)
  nefes: -51,                               // cümlələr arasındakı boşluqda ən yüksək səs (danışığın pikinə görə dB)
  vurgu: { boy: 18, mascot: 18, girl: 20, friend: 20, narrator: 20, strangerF: 20 }, // ton aralığı (yarımton), 3+ sözlü cümlədə
  lufs: [-17.3, -14.7], pik: -.5,           // −16 LUFS; pik −1 dB hədəfdir, ölçü fərqi üçün 0,5
  fasile: .15,                              // iki cümlə arasında ən az fasilə (s)
  kim: { oz: .3, qisa: 0 },                 // öz nümunəsinə oxşarlıq (3+ söz / qısa söz); həm də heç kimə daha çox oxşamamalıdır
  bas: .16, son: .3,                        // əvvəldə və sonda sükut (s)
  ilora: 2000, lamir: { f2: 1850, r: .15 }, // adın saiti (F2, Hz) və Lamirin r-i (F3-ün düşməsi)
};
const plain = s => s.toLowerCase().replace(/’/g, "'").replace(/[^a-z' ]/g, ' ').replace(/'/g, '').replace(/\s+/g, ' ').trim();
const SAME = { em: 'm', too: 'two', to: 'two', oh: 'zero', goodnight: 'good night', okay: 'ok', 'o k': 'ok', 'good bye': 'goodbye', high: 'hi', bye: 'bye', by: 'bye', buy: 'bye', no: 'no', know: 'no' };
const ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(' ');

const unmark = (s, whole) => s.replace(/@/g, ' at ').replace(/\.(?=com\b)/gi, ' dot ')
  .replace(/\d+/g, g => ` ${whole && g.length < 3 && +g < 20 && g[0] !== '0' ? ONES[+g] : [...g].map(d => ONES[+d]).join(' ')} `);

function same(heard, text) {
  const norm = (s, whole) => {
    let t = ` ${plain(unmark(s, whole))} `;
    for (const [n, v] of Object.entries(NAMES)) for (const h of [...(v['eşidilən'] || []), plain(v['manifestdə'] || n)]) t = t.replaceAll(` ${h} `, ` ${plain(v['manifestdə'])} `);
    for (const [a, b] of Object.entries(SAME)) t = t.replaceAll(` ${a} `, ` ${b} `);
    return t.trim();
  };
  return [true, false].some(whole => { const h = norm(heard, whole), t = norm(text, whole); return h === t || h.replace(/ /g, '') === t.replace(/ /g, ''); });
}


function problemsOf(m) {
  const out = []; const add = (k, t) => out.push([k, t]);
  const words = m.metn.split(/\s+/).length; const L = LIMIT;
  if (!same(m.esit || '', m.metn)) add('söz', `nitq tanıyan “${m.esit}” eşidir`);
  if (/^h(?!our|onest)/i.test(m.metn) && (!m.H || m.H.ms < L.h.ms || m.H.eh < L.h.eh)) add('h', `əvvəldəki H aydın deyil (${m.H ? `${m.H.ms} ms, əminlik ${m.H.eh}` : 'ölçülməyib'})`);
  const pace = L.suret.find(([n]) => words >= n); if (pace && m.suret > pace[1]) add('sürət', `${words} sözlü cümlə ${m.suret} hərf/s deyilir, hədd ${pace[1]}`);
  if (m.nefes !== undefined && m.nefes > L.nefes) add('nəfəs', `cümlələr arasında səs var (${m.nefes} dB, hədd ${L.nefes})`);
  if (words >= 3 && m.vurgu > (L.vurgu[m.rol] ?? 20)) add('vurğu', `ton aralığı ${m.vurgu} yarımton, hədd ${L.vurgu[m.rol] ?? 20}`);
  const stops = (m.metn.match(/[.?!](?=\s)/g) || []).length;
  if (stops && m.fasile && m.fasile.length === stops && Math.min(...m.fasile) < L.fasile) add('fasilə', `cümlələr arasında ${Math.min(...m.fasile)} s fasilə var, ən azı ${L.fasile}`);
  if (!m.kim || m.kim.basqa > m.kim.oz || m.kim.oz < (words >= 3 ? L.kim.oz : L.kim.qisa)) add('kim', m.kim ? `səs ${WHO[m.rol] || 'Diktor'} (${m.kim.oz}) deyil, ${WHO[m.kim.rol] || 'Diktor'} (${m.kim.basqa}) kimidir` : 'kimin səsi olduğu ölçülməyib');
  if (m.lufs < L.lufs[0] || m.lufs > L.lufs[1]) add('güc', `${m.lufs} LUFS, hədəf −16`);
  if (m.pik > L.pik) add('güc', `pik ${m.pik} dB`);
  if (m.bas > L.bas || m.son > L.son) add('kənar', `əvvəldə ${m.bas} s, sonda ${m.son} s sükut`);
  if (/\bIlora\b/.test(m.metn) && !(m.ad?.F2 >= L.ilora)) add('ad', `“İlora” i-LO-ra deyilmir (sait ${m.ad?.sait ?? '—'}, F2 ${m.ad?.F2 ?? '—'})`);
  if (/\bLamir\b/.test(m.metn) && !/\bIlora\b/.test(m.metn) && !(m.ad?.F2 >= L.lamir.f2 && m.ad?.r >= L.lamir.r)) add('ad', `“Lamir” la-MİR deyilmir (F2 ${m.ad?.F2 ?? '—'}, r ${m.ad?.r ?? '—'})`);
  return out;
}


function whoProblems(role, say, intro = {}) {
  const me = WHO[role]; const m = say.match(new RegExp(`\\b(I'm|I am|My name is|My name's|This is|It's) (${Object.values(NAMES).map(v => v['manifestdə']).join('|')})\\b`));
  if (!me || !m || m[2] === NAMES[me]?.['manifestdə']) return [];
  if (/^(This is|It's)$/.test(m[1])) return (intro[`${role}|${say}`] || '').length >= 10 ? [] : [['kimlik', `${me} “${say}” deyir: başqasını təqdim edir — tapşırıq bunu istəyirsə səbəbini adlar.json “təqdim”ə yaz, yoxsa sətri dəyiş`]];
  return [['kimlik', `${me} özünü başqasının adı ilə təqdim edir: “${say}”`]];
}


const bare = t => t.replace(/’/g, "'").replace(/[.!,\s]+$/, '').toLowerCase();
const sha = f => crypto.createHash('sha1').update(fs.readFileSync(f)).digest('hex');
const LOCKS = path.join(ROOT, 'audio', 'v3-voices');            // <dil>-b<bölmə>.json: hər səsin mənşəyi və kilidi
const lockFile = (lang, unit) => path.join(LOCKS, `${lang}-b${unit}.json`);

const audioPath = (id, lang, unit) => [path.join(ROOT, 'assets', 'audio', `${id}.m4a`), path.join(ROOT, 'audio-remote', lang, `v3-unit${unit}`, `${id}.m4a`)].find(f => fs.existsSync(f));


function setProblems(lines, lock, shaOf, olcu, istisna = {}) {
  const errors = []; const used = new Set(); const need = new Set(lines.map(e => e.id)); const twins = new Map();
  for (const e of lines) {
    const v = lock[e.id]; const s = shaOf(e.id); const who = WHO[e.role] || 'Diktor'; const at = `${e.id} (${who}) “${e.say}”`;
    if (!s) { errors.push(`${at} — səsi yoxdur`); continue; }
    if (!v) { errors.push(`${at} — faylın mənşəyi yazılmayıb: köhnə səs və ya yoxlanmamış fayl çalınır`); continue; }
    if (v.rol !== e.role || v.metn !== e.say) { errors.push(`${at} — kiliddə başqa rol və ya mətn yazılıb: ${v.rol} “${v.metn}”`); continue; }
    if (!String(v.cehd).startsWith(`${e.role}_`)) { errors.push(`${at} — səs ${v.cehd} cəhdindəndir: başqa personajın səsi`); continue; }
    if (v.sha1 !== s) { errors.push(`${at} — fayl kiliddən sonra dəyişib${v.tesdiq ? ' (sahibin təsdiqlədiyi səsdir)' : ''}`); continue; }
    const m = olcu[s]; const k = `${e.role}|${e.say}`;
    if (!m || m.rol !== e.role || bare(m.metn) !== bare(e.say)) { errors.push(`${at} — ölçülməyib (python3 scripts/voice/olc.py)`); continue; }
    if (twins.has(k) && twins.get(k) !== s) errors.push(`${at} — eyni cümlə başqa yerdə başqa səslə gəlir`); twins.set(k, s);
    for (const [rule, text] of [...(v.tesdiq ? problemsOf(m).filter(([r]) => r === 'kim') : problemsOf(m)), ...whoProblems(e.role, e.say, INTRO)]) {
      const why = istisna[k]?.[rule];
      if (typeof why === 'string' && why.trim().length >= 10) { used.add(`${k}|${rule}`); continue; }
      errors.push(`${at} — ${rule}: ${text}`);
    }
  }
  for (const id of Object.keys(lock)) if (!need.has(id)) errors.push(`${id} — kiliddə artıq səs var: bölmədə bu sətir yoxdur (“${lock[id].metn}”)`);
  return { errors, used };
}
module.exports = { ROOT, NAMES, WHO, LIMIT, LOCKS, readJson, same, problemsOf, whoProblems, lockFile, audioPath, setProblems, sha, bare };
