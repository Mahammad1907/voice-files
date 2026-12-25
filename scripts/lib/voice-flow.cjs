// Səs standartının qərar hissəsi (sahib, 24 Dek 2026 — daimi; docs/SES_STANDARTI.md): sətrin növü, axıcılıq problemləri,
// keçməyən cəhdin səbəbi və növbəti cəhd, kütləvi yaratmanın dayanması, model və nümunə səsin izi.
// Ölçünü scripts/voice/axin.py edir (yaradan modeldən ayrı proqramlar). Hədlər: scripts/voice/qaydalar.json — yumşaldılmır.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const V = path.join(__dirname, '..', 'voice');
const read = f => JSON.parse(fs.readFileSync(path.join(V, f), 'utf8'));
const R = read('qaydalar.json'), NAMEFILE = read('adlar.json'), PRON = read('teleffuz.json'), PARAM = read('parametrler.json');
const CAST = Object.values(NAMEFILE).filter(v => v && v['modelə']).map(v => v['manifestdə']);
const NAMES = new Set([...CAST, 'Bili', 'İlora', ...Object.keys(PRON.adlar)]);
const low = s => s.toLowerCase().replace(/’/g, "'").replace(/[^a-z' ]/g, ' ').replace(/\s+/g, ' ').trim();

const DIGIT = 'zero|oh|one|two|three|four|five|six|seven|eight|nine';
const MONTH = 'january|february|march|april|june|july|august|september|october|november|december';
/** Sətrin növü (danışıq aktı): qaydalar.json “nov”. Bir neçə cümləlik sətirdə sonuncu mənalı cümlə qərar verir, hərf/rəqəm/e-poçt isə harada olsa. */
function kindOf(say) {
  const t = say.trim();
  if (/ at \w+ dot |\bdot com\b/i.test(t)) return 'e-poçt';
  if (/(?:^|[ :])(?:(?:double )?[A-Z](?:, |[.?]|$)){2,}/.test(t) || /\b[A-Z], (?:\w+, )*(?:double )?[A-Z]\b/.test(t)) return 'hərfləmə';
  if (new RegExp(`(?:\\b(?:${DIGIT})\\b[, ]*){3,}`, 'i').test(t) || new RegExp(`\\b[A-Z], (?:${DIGIT})\\b`).test(t)) return 'rəqəm';
  if (/\b(?:dollars?|manats?|cents?|euros?|pounds?)\b/i.test(t) && !/\?$/.test(t)) return 'qiymət';
  const parts = t.match(/[^.?!]+[.?!]?/g).map(x => x.trim()).filter(Boolean); const s = parts[parts.length - 1], b = low(s);
  if (/^(?:oh|wow|really|great|no way)\b/.test(b) && b.split(' ').length <= 3) return 'təəccüb';
  if (/^(?:sorry|i'm sorry|excuse me)\b/.test(b)) return 'üzr';
  if (/^(?:thank you|thanks|yes thank|no thank|you're welcome)/.test(b)) return 'təşəkkür';
  if (/\?$/.test(s)) return 'sual';
  if (/\bplease\b/.test(b)) return /^(?:yes|no) please$/.test(b) ? 'qısa cavab' : 'xahiş';
  if (/^(?:hi|hello|hey|bye|goodbye|good (?:morning|afternoon|evening|night)|see you|nice to meet|have a (?:nice|good))\b/.test(b)) return 'salam';
  if (new RegExp(`\\b(?:o'clock|half past|quarter (?:past|to)|${MONTH})\\b`).test(b) || /\bat (?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\b/.test(b)) return 'saat-tarix';
  if (b.split(' ').length === 1) return 'söz';
  if (/^(?:yes|no|ok)\b/.test(b) || b.split(' ').length <= 3) return 'qısa cavab';
  return 'adi';
}
/** Harada səslənir: mənbə tapşırığının id-si və ekranı */
function placeOf(role, sources = [], screen = '') {
  const s = sources.join(' ');
  if (/_exam\//.test(s)) return 'imtahan';
  if (/^L1\.xeber|elan/i.test(screen)) return 'elan';
  if (/zeng|telefon|tap$/i.test(screen)) return 'telefon';
  if (/^L1/.test(screen)) return 'dinləmə';
  if (role !== 'narrator') return 'dialoq';
  return /vocabulary|words/.test(s) ? 'ifadə kartı' : 'diktor nümunəsi';
}

/** İki söz arasındakı yerə aid hədd: [hədd (s), adı]. words — sətrin sözləri, i — aralığın sırası */
function limitAt(gaps, i, kind) {
  const F = R.fasile, [a, mark, b] = gaps[i]; const inList = /^(?:hərfləmə|rəqəm|e-poçt)$/.test(kind);
  if (/[.?!:]/.test(mark)) return [F.cumle, 'cümlələr arası'];
  if (inList) return [F.siyahi, 'siyahı'];
  if (!mark) return [F.isaresiz, 'cümlənin içi'];
  // vergül: cümlənin əvvəlindəki və sonundakı sözlər
  let from = i; while (from > 0 && !/[.?!:]/.test(gaps[from - 1][1])) from--; let to = i; while (to < gaps.length - 1 && !/[.?!:]/.test(gaps[to + 1]?.[1] ?? '.')) to++;
  const sentence = [gaps[from][0], ...gaps.slice(from, to + 1).map(g => g[2])];
  const at = i - from; if ([2, 3, 4].some(n => at < n - 1 && R.butov.includes(low(sentence.slice(0, n).join(' '))))) return [F.butov, 'bütöv ifadə'];
  const left = at + 1, right = sentence.slice(left);
  if (right.length === 1 && (NAMES.has(b) || /^(?:please|thanks|too|sir|madam)$/i.test(b))) return [F.ad, NAMES.has(b) ? 'ad cümləyə bağlıdır' : 'cümləyə bağlı söz'];
  if (/^(?:thanks|thank|please)$/i.test(b)) return [F.ad, 'cümləyə bağlı söz'];
  return [F.vergul, 'vergül'];
}
/** Bir səsin axıcılıq problemləri: [[bənd, izah]] — sərt (səs keçmir). m — axin.py qeydi, extra — olc.py ölçüsü (vurgu) */
function flowProblems(m, extra = {}) {
  const out = []; if (!m || !m.araliq) return [['axın', 'sözlərin yeri ölçülməyib']];
  const kind = kindOf(m.metn), words = m.metn.split(/\s+/).length;
  m.araliq.forEach((g, i) => { const [lim, why] = limitAt(m.araliq, i, kind); if (g[3] > lim) out.push(['axın', `“${g[0]}${g[1]} [${g[3]} s] ${g[2]}”: ${why}, hədd ${lim} s`, i]); });
  if (m.kesik > R.kesik) out.push(['kəsik', `səs güclü ikən fayl bitir (${m.kesik} dB)`]);
  if (m.qirpma > R.qirpma) out.push(['təhrif', `səs qırpılıb: ardıcıl ${m.qirpma} zirvə nümunəsi`]);
  if (m.dil && words >= R.dil.soz && !/^(?:hərfləmə|rəqəm)$/.test(kind) /* hərf sırası heç bir dilin cümləsi deyil; hərfləri nitq tanıyan yoxlayır (25 Dek 2026) */ && (m.dil !== 'en' || m.en < R.dil.en)) out.push(['dil', `dil tanıyan “${m.dil}” deyir (ingiliscəyə inam ${m.en})`]);
  if (extra.vurgu !== undefined && words >= R.monoton.soz && extra.vurgu < R.monoton['en az'] && !/^(?:hərfləmə|rəqəm|e-poçt)$/.test(kind)) out.push(['monoton', `ton aralığı ${extra.vurgu} yarımton, ən az ${R.monoton['en az']}`]);
  return out;
}
/** Maşının qərar verə bilmədiyi, insanın dinləməli olduğu səbəblər */
function earReasons(role, say) {
  const out = []; for (const [n, v] of Object.entries(PRON.adlar)) if (v.hal === 'gözləyir' && new RegExp(`\\b${n}\\b`).test(say)) out.push(`“${n}” adının tələffüzü hələ təsdiqlənməyib`);
  for (const w of Object.keys(PRON.omoqraf)) if (new RegExp(`\\b${w}\\b`, 'i').test(say) && say.split(/\s+/).length === 1) out.push(`“${w}” iki cür oxunur, tək söz kimi yoxlanmalıdır`);
  return out;
}
/** Modelə gedə bilməyən yazılış: rəqəm, saat, valyuta işarəsi */
const unreadable = say => (/[\d$₼€£@]/.test(say) ? 'rəqəm və ya işarə sözlə yazılmayıb' : /[əğışçöüİ]/i.test(say.replace(/i/gi, '')) ? 'Azərbaycan hərfi var' : null);

/** Keçməyən cəhddən sonra növbəti cəhdin ayarı. tarix — əvvəlki cəhdlər [{problem: [[bənd, izah, yer]], modele}] */
function nextTry(say, tarix) {
  if (tarix.length >= R.cehd) return null;                                   // insan siyahısı
  const set = { modele: say, temperatur: undefined, sebeb: [] }; const skip = new Set();
  for (const t of tarix) for (const [k, , at] of t.problem) { if (k === 'axın' && at !== undefined) skip.add(at); if (!set.sebeb.includes(k)) set.sebeb.push(k); }
  const last = tarix[tarix.length - 1]?.problem ?? []; const temps = last.map(([k]) => R.sebeb[k]?.temperatur).filter(x => x !== undefined); if (temps.length) set.temperatur = temps.includes(1) && temps.length > 1 ? .9 : Math.min(...temps);
  if (skip.size) { let n = -1; set.modele = say.replace(/([A-Za-z][A-Za-z'’\-]*)([^A-Za-z]*)/g, (all, w, p) => { n++; return skip.has(n) && /^,\s*$/.test(p) ? `${w} ` : all; }); }
  return set;
}
/** Eyni problem çox sətirdə: kütləvi yaratma dayanır. rows — birinci cəhdin nəticələri [{problem}] */
function systemic(rows) {
  if (rows.length < R.toplu['en az setir']) return null; const n = {};
  for (const r of rows) for (const k of new Set(r.problem.map(p => p[0]))) n[k] = (n[k] ?? 0) + 1;
  const [k, c] = Object.entries(n).sort((a, b) => b[1] - a[1])[0] ?? []; return k && c / rows.length > R.toplu.pay ? { bend: k, say: c, cem: rows.length } : null;
}
/** Səsin mexanizm izi: model, versiya və personajın nümunə səsi. Biri dəyişəndə həmin səslər yenidən yoxlanmalıdır. */
const mechanism = (role, say = '', P = PARAM, uzun = false) => { const h = uzun ? P[`nümunə ${uzun === true ? 'uzun' : uzun}`]?.[role] : /^h/i.test(say) ? P['nümunə H']?.[role] : undefined, ref = h ?? P['nümunə'][role];   // “H” cümləsi: personajın öz uzun nümunəsi (sahib, 25 Dek 2026)
  return crypto.createHash('sha1').update([P.model, P.versiya, ref?.sha1, ref?.['mətn']].join('|')).digest('hex').slice(0, 12); };
module.exports = { R, PRON, PARAM, NAMES, kindOf, placeOf, limitAt, flowProblems, earReasons, unreadable, nextTry, systemic, mechanism, low };
