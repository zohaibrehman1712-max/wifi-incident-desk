import { mkdir, copyFile } from 'node:fs/promises';
await mkdir('web', {recursive:true});
await mkdir('netlify/functions', {recursive:true});
for (const file of ['index.html','desk.css','desk.js','qr.js']) {
  await copyFile(file, 'web/' + file);
}
await copyFile('desk.mjs','netlify/functions/desk.mjs');
