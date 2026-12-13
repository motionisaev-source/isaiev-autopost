// Builds www/ for the apps from the same page the website serves.
// NR_API_URL = public address of the backend, e.g. https://radar.mela.team
import { build } from 'esbuild';
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';

const api = (process.env.NR_API_URL || '').replace(/\/$/, '');
if (!/^https:\/\//.test(api)) {
  console.error('Set NR_API_URL to the https address of the backend, e.g. NR_API_URL=https://radar.example.com');
  process.exit(1);
}
rmSync('www', { recursive: true, force: true });
mkdirSync('www');
await build({ entryPoints: ['native.js'], bundle: true, minify: true, format: 'iife', outfile: 'www/native.js' });
writeFileSync('www/config.js',
  `window.NR_API=${JSON.stringify(api)};window.NR_PRODUCT=${JSON.stringify(process.env.NR_PRODUCT_ID || 'full_report')};\n`);
const html = readFileSync('../static/index.html', 'utf8');
if (!html.includes('<!--native-->')) throw new Error('marker <!--native--> not found in static/index.html');
writeFileSync('www/index.html', html.replace('<!--native-->', '<script src="config.js"></script>\n<script src="native.js"></script>'));
console.log('www/ built for', api);
