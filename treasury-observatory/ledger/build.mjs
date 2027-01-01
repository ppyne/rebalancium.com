import {build} from 'esbuild';
import {mkdir} from 'node:fs/promises';
const out=new URL('../vendor/',import.meta.url);
await mkdir(out,{recursive:true});
await build({entryPoints:[new URL('./entry.mjs',import.meta.url).pathname],outfile:new URL('ledger-readonly.mjs',out).pathname,bundle:true,format:'esm',platform:'browser',target:'es2022',minify:true,legalComments:'linked',define:{'process.env.NODE_ENV':'"production"'},logLevel:'info'});
