// Offline, serial smoke test. Run with the host's browser load guard.
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {createRequire} from 'node:module';
import {createInterface} from 'node:readline';
import {dirname,join,resolve,relative,sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {homedir} from 'node:os';
import {existsSync,readFileSync,readdirSync,mkdirSync,realpathSync,statSync,writeFileSync} from 'node:fs';
import {randomBytes} from 'node:crypto';
import assert from 'node:assert/strict';
const require=createRequire(import.meta.url);
const here=dirname(fileURLToPath(import.meta.url));
function playwright(){
  for(const name of ['playwright','playwright-core']) {
    try {return require(name);} catch {}
  }
  const links=join(homedir(),'.cache/ms-playwright/.links');
  if(existsSync(links)) for(const f of readdirSync(links)) {
    const dir=readFileSync(join(links,f),'utf8').trim();
    if(!existsSync(join(dir,'package.json'))) continue;
    const meta=JSON.parse(readFileSync(join(dir,'package.json'),'utf8'));
    if(meta.name==='playwright-core' && meta.version==='1.51.1') return require(dir);
  }
  throw Error('Please install Playwright and its matching headless Chromium for the smoke test.');
}
const {chromium}=playwright();
process.umask(0o077);
assert(process.argv[2],'Specify a new, private evidence directory outside the repo');
const out=resolve(process.argv[2]);
assert.equal(realpathSync(dirname(out)),dirname(out));
assert(relative(dirname(here),out).startsWith('..'+sep));
mkdirSync(out,{mode:0o700});
const report={checks:[],screens:[]};
const marker=randomBytes(16).toString('hex');
let errors=0,external=0,logs='',browser;
const server=spawn('python3',['-B','app.py','--demo'],{cwd:here,stdio:['ignore','pipe','pipe']});
const finished=once(server,'exit');
server.stderr.on('data',s=>{logs+=s;});
server.stdout.on('data',s=>{logs+=s;});
const input=createInterface({input:server.stdout});
let step='start';
try {
  const [url]=await Promise.race([once(input,'line'),finished]);
  assert(url?.startsWith('file:///tmp/career-demo-'));
  const opener=fileURLToPath(url);
  assert.equal(statSync(opener).mode&0o777,0o600);
  const origin='http://127.0.0.1:'+opener.match(/open-(\d+)\.html$/)[1];
  browser=await chromium.launch({headless:true,chromiumSandbox:false,args:[
    '--disable-gpu','--disable-software-rasterizer','--disable-background-networking',
    '--disable-default-apps','--disable-sync','--disable-component-update','--disable-breakpad',
    '--disable-webgl','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
  ]});
  const sys=await browser.newBrowserCDPSession();
  const {gpu}=await sys.send('SystemInfo.getInfo');
  report.renderer={compositing:gpu.featureStatus?.gpu_compositing,webgl:gpu.featureStatus?.webgl,
                  gl:gpu.auxAttributes?.glRenderer||'disabled'};
  assert(!String(report.renderer.compositing).startsWith('enabled'));
  const context=await browser.newContext({locale:'zh-TW',serviceWorkers:'block',viewport:{width:1440,height:960}});
  await context.route('**/*',r=>{
    const x=r.request().url();
    if(x===url||x.startsWith(origin+'/')) return r.continue();
    external++;return r.abort();
  });
  const p=await context.newPage();
  p.setDefaultTimeout(5500);
  p.on('pageerror',()=>errors++);
  const btn=name=>p.getByRole('button',{name,exact:true});
  const click=name=>btn(name).first().click();
  const see=selector=>p.locator(selector).first().waitFor();
  const field=name=>p.locator('[name="'+name+'"]').first();
  const fill=(name,v)=>field(name).fill(v);
  async function shot(name) {
    await p.locator('#toast:not(:empty)').waitFor({state:'hidden'});
    await p.evaluate(()=>document.fonts.ready);
    const layout=await p.evaluate(()=>({
      width:innerWidth,content:document.documentElement.scrollWidth,
      overflow:[...document.querySelectorAll('main button,main select,main summary,header button')].filter(el=>{
        const b=el.getBoundingClientRect();return b.width>0 && (b.right>innerWidth+1||b.left<0||el.scrollWidth>el.clientWidth+2);
      }).map(el=>el.tagName),
      minButton:Math.min(...[...document.querySelectorAll('button,summary')].map(e=>e.getBoundingClientRect().height).filter(Boolean)),
      font:document.fonts.check('16px Instrument')
    }));
    report.screens.push({name,...layout});
    await p.screenshot({path:join(out,name+'.png'),fullPage:true,animations:'disabled'});
    assert(layout.content<=layout.width && !layout.overflow.length && layout.font);
    if(layout.width<=768) assert(layout.minButton>=44);
  }
  step='open demo';
  await p.goto(url,{waitUntil:'commit'});
  await see('.hero');
  assert.equal(new URL(p.url()).hash,'');
  await shot('desktop');
  await click('檢視作品選材');
  await see('form[data-act=pick]');
  await shot('desktop-work');
  await click('需求判讀');
  await see('.requirement');
  await p.locator('.requirement .links button').first().click();
  await see('.quote[open]');
  report.checks.push('job requirement to source');
  step='tablet';
  await click('今日待辦');
  await see('.hero');
  await p.setViewportSize({width:768,height:1024});
  await shot('tablet');
  step='mobile';
  await p.setViewportSize({width:390,height:844});
  await shot('mobile');
  await p.locator('.jobRow').filter({hasText:'核對必備條件'}).click();
  await see('form[data-act=review] select[name=answer]');
  await shot('mobile-check');
  await p.locator('details[open] select[name=answer]').first().selectOption('yes');
  await click('儲存這項判斷');
  await see('.status.yes');
  await click('職缺清單');
  await see('.jobRow');
  await shot('mobile-list');
  await click('新增職缺');
  await see('form[data-act=jd]');
  await shot('mobile-new');
  step='new synthetic job';
  await fill('company','溪岸實驗室');
  await fill('title','檢索應用工程師');
  await fill('url','https://example.invalid/demo-2027');
  await fill('source','虛構說明');
  await fill('checked','2026-12-28T10:30');
  await fill('text','工作內容\n檢索評估\n必備條件\nGraphRAG\n加分條件\nRust');
  await click('儲存並判讀');
  await see('.decision .good');
  await shot('mobile-fit');
  await p.locator('.requirement .links button').first().click();
  await see('.quote[open]');
  await shot('mobile-evidence');
  await click('保存選材並預覽改稿');
  await see('form[data-act=draft]');
  await shot('mobile-draft');
  assert(await p.locator('.change .before').count());
  await click('保存此版改稿');
  await see('form[data-act=confirm]');
  await field('confirmed').check();
  await click('確認採用此版');
  await see('form[data-act=export]');
  await click('產生私人副本');
  await see('#output p');
  const dest=(await p.locator('#output').innerText()).split('\n')[1];
  assert(dest.startsWith(dirname(opener)+'/exports/'));
  const selection=readFileSync(join(dest,'selection.tex'),'utf8');
  assert(selection.startsWith('\\SelectedEntry{') && !selection.includes('溪岸'));
  assert((await p.locator('main .meta').innerText()).includes('收藏'));
  report.checks.push('add, assess, choose, compare, confirm, export without submission');
  step='practice';
  await click('面試練習');
  await see('.prompt');
  await shot('mobile-practice');
  await fill('answers','測試回答');
  await click('保存練習');
  await see('#toast');
  await p.locator('form[data-changed]').waitFor({state:'detached'});
  await click('進度紀錄');
  await see('form[data-act=log]');
  await field('stage').selectOption('已投');
  await fill('resume','demo-v1');
  await shot('mobile-status');
  await click('儲存進度');
  assert(await field('confirmed').evaluate(x=>!x.checkValidity()));
  await field('stage').selectOption('準備');
  await fill('note',marker+'<img src="https://example.invalid/pixel" onerror="alert(0)">');
  await click('儲存進度');
  await p.locator('form[data-changed]').waitFor({state:'detached'});
  step='reopen';
  await p.reload();
  await see('.hero');
  await click('職缺清單');
  await see('.jobRow');
  await p.locator('.jobRow').filter({hasText:'溪岸'}).click();
  await click('面試練習');
  assert.equal(await field('answers').inputValue(),'測試回答');
  await click('進度紀錄');
  assert.equal(await field('stage').inputValue(),'準備');
  assert((await field('note').inputValue()).startsWith(marker));
  await click('版本歷史');
  await p.locator('.snapshot summary').first().click();
  await see('.snapshot[open] .pre');
  assert.equal(await p.locator('img').count(),0);
  report.checks.push('practice and note restored after reload; explicit confirmation guard; literal HTML');
  step='product';
  await click('職缺清單');
  await p.locator('.jobRow').filter({hasText:'技術產品專員'}).click();
  await click('履歷改稿');
  await see('.change');
  assert.equal(await p.locator('.before').count(),0);
  assert(await p.locator('.after').count());
  report.checks.push('product insert and mobile history');
  step='duplicate and revision';
  await click('新增職缺');
  await fill('url','https://example.invalid/demo-2027?utm_source=demo');
  await fill('text','必備條件\nGraphRAG\n工作內容\n資料匯入');
  await click('儲存並判讀');
  await click('帶入並核對');
  await btn('儲存更新').waitFor();
  await see('form[data-changed]');
  assert.equal(await field('company').inputValue(),'溪岸實驗室');
  await click('儲存更新');
  await see('.decision');
  assert((await p.locator('main .meta').innerText()).includes('v2'));
  await click('履歷改稿');
  await see('form[data-act=draft]');
  assert.equal(await p.locator('form[data-act=export]').count(),0);
  await click('版本歷史');
  await p.locator('.snapshot').nth(1).locator('summary').click();
  await see('.snapshot[open] .pre');
  assert((await p.locator('.snapshot[open]').innerText()).includes('檢索評估'));
  report.checks.push('duplicate merged by preview, new version invalidated export, previous snapshot intact');
  assert.equal(errors,0);
  assert.equal(external,0);
  report.externalRequests=external;report.pageErrors=errors;
  await context.close();
} catch(e) {
  console.error('Verification stopped at',step,e.name,String(e.stack).split('\n').filter(x=>x.includes('verify_browser.mjs')).at(-1));
  process.exitCode=1;
} finally {
  if(browser) await browser.close();
  if(server.exitCode===null) server.kill('SIGINT');
  await finished;
  assert(!logs.includes(marker) && logs.trim().split('\n').length===1);
  report.serverLog='only opener path';
  report.result=process.exitCode?'failed':'pass';
  writeFileSync(join(out,'checks.json'),JSON.stringify(report,null,2)+'\n');
  console.log(report.result,report.screens.length,'screens',report.renderer);
}
