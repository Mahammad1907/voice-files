const fs = require('node:fs'), path = require('node:path');
const [from, to] = process.argv.slice(2); fs.mkdirSync(to, { recursive: true });
const file = path.join(to, 'secim.json'), all = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {}, bad = [];
let ok = 0;
for (const d of fs.readdirSync(from).sort()) {
  const s = path.join(from, d, 'secim.json'); if (!fs.existsSync(s)) { console.log(`⚠ ${d}: secim.json yoxdur`); continue; }
  for (const [k, v] of Object.entries(JSON.parse(fs.readFileSync(s, 'utf8')))) {
    if (!v.cehd || v.problem.length) { bad.push({ role: v.rol, say: v.metn, cehd: v.cehd, problem: v.problem }); continue; }
    fs.copyFileSync(path.join(from, d, `${v.cehd}.m4a`), path.join(to, `${v.cehd}.m4a`)); all[k] = v; ok++;
  }
}
fs.writeFileSync(file, `${JSON.stringify(all)}\n`); fs.writeFileSync(path.join(to, 'kecmeyen.json'), `${JSON.stringify(bad, null, 1)}\n`);
console.log(`keçən ${ok}, keçməyən ${bad.length}`);
