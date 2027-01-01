// Optional browser smoke test; requires locally installed Playwright and Chromium.
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {join,normalize} from 'node:path';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const {chromium}=createRequire(import.meta.url)('playwright');
import {cfg,result} from './fixture.mjs';
const root=fileURLToPath(new URL('../',import.meta.url));
const types={'.html':'text/html','.mjs':'text/javascript','.css':'text/css','.json':'application/json'};
const server=createServer(async(req,res)=>{
  try{
    if(req.url==='/rpc'){
      let body='';for await(const chunk of req)body+=chunk;
      const q=JSON.parse(body);res.setHeader('content-type','application/json');return res.end(JSON.stringify({jsonrpc:'2.0',id:q.id,result:result(q.method,q.params)}));
    }
    const p=normalize(join(root,req.url==='/'?'index.html':req.url));
    if(!p.startsWith(root))throw Error('outside path');
    res.setHeader('content-type',types[p.slice(p.lastIndexOf('.'))]||'application/octet-stream');res.end(await readFile(p));
  }catch{res.statusCode=404;res.end();}
});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
let browser;
try{
  browser=await chromium.launch({...(process.env.CHROMIUM?{executablePath:process.env.CHROMIUM}:{}),headless:true});
  const page=await browser.newPage({viewport:{width:1360,height:1000}});
  const failures=[];page.on('pageerror',e=>failures.push(e.message));
  const url='http://127.0.0.1:'+server.address().port;
  await page.goto(url);await page.locator('#rpcUrl').fill(url+'/rpc');await page.locator('#observatory').fill(cfg.observatory);
  await page.getByRole('button',{name:'Connect',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('#nav').textContent==='900.00');
  assert.equal(await page.locator('#share').textContent(),'1.049999');
  assert.equal(await page.locator('#liquid').textContent(),'420.00');
  assert.equal(await page.locator('#positions tr').count(),3);
  assert.equal(await page.locator('#samples').textContent(),'1 samples');
  await page.getByRole('button',{name:'Refresh',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('Block '));
  assert.equal(await page.locator('#samples').textContent(),'1 samples');
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'Export JSON'}).click();assert.equal((await download).suggestedFilename(),'treasury-observations.json');
  if(process.env.SCREENSHOT)await page.screenshot({path:process.env.SCREENSHOT,fullPage:true});
  await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
  await page.getByRole('button',{name:'Settings'}).click();await page.getByRole('button',{name:'Disconnect'}).click();assert.equal(await page.locator('#nav').textContent(),'—');
  assert.deepEqual(failures,[]);console.log('PASS: browser RPC, presentation, IndexedDB deduplication, export, responsive layout and disconnect.');
}finally{await browser?.close();server.close();}
