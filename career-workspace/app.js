'use strict';
const $ = s => document.querySelector(s);
const main = $('#main');
const esc = value => String(value ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
const hosted = location.origin === 'https://career.momonong.me';
const key = hosted ? 'web-v1' : location.hash.slice(1) || sessionStorage.getItem('workspace');
history.replaceState(null, '', '/');
const paths = {
  home:'M3 10 12 3l9 7v10h-6v-7H9v7H3Z',
  jobs:'M3 6h18v15H3ZM8 6V3h8v3M3 11h18m-9-1v3',
  book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  lock:'M5 10h14v11H5ZM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
  plus:'M5 12h14M12 5v14', go:'M4 12h16m-6-6 6 6-6 6', back:'M20 12H4m6 6-6-6 6-6',
  chevron:'m9 6 6 6-6 6', check:'m4 13 5 5L20 6',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l4 2',
  edit:'m4 15 12-12 5 5L9 20l-6 1Z M14 5l5 5',
  calendar:'M4 5h16v16H4ZM4 10h16M8 3v4m8-4v4',
  pin:'M8 3h8l-1 6 4 4v1H5v-1l4-4Zm4 11v7',
  text:'M5 3h10l4 4v14H5ZM14 3v5h5M9 12h6m-6 4h4',
  list:'M9 6h12M9 12h12M9 18h12M3 6l1 1 2-3M3 12l1 1 2-3M3 18l1 1 2-3',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5',
};
const icon = (name, size=18) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[name]}"/></svg>`;
const logo = `<svg aria-hidden="true" width="33" height="36" viewBox="0 0 36 38" fill="none">
 <path d="M3 11 24 2l3 7" stroke="#1b6e66" stroke-width="2.5" stroke-linejoin="round"/>
 <path d="M3 12 32 8v22L3 35Z" fill="#1b6e66"/>
 <path d="m11 22 4 4 9-11" stroke="white" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const nav = {home:'今日待辦',jobs:'職缺清單',book:'作品資料庫'};
const tabs = {fit:'需求判讀',work:'作品選材',draft:'履歷改稿',practice:'面試練習',log:'進度紀錄',history:'版本歷史'};
const kinds = {must:'必備',task:'工作內容',plus:'加分',unknown:'待分類',ignore:'不列入'};
const stages = ['收藏','準備','已投','面試','結案'];
const tracks = {engineering:'AI 應用工程', product:'技術產品'};
const labels = {yes:'本人確認符合',no:'本人確認不符',check:'待本人核對',evidence:'有本人作品線索'};
const options = (map,val) => Object.entries(map).map(([k,label]) => `<option value="${esc(k)}" ${val===k?'selected':''}>${esc(label)}</option>`).join('');
const btn = (act,html,cls='',attrs='') => `<button type="button" class="${cls}" data-do="${act}" ${attrs}>${html}</button>`;
const save = (label,style='primary') => `<button type="submit" class="${style}">${label}</button>`;
const idAttr = (id,tab='fit') => `data-id="${esc(id)}" data-tab="${tab}"`;
const badge = rank => `<span class="rank ${rank==='優先投'?'good':rank==='先核對'?'wait':''}">${esc(rank)}</span>`;
const display = jd => esc(jd.title || '未命名職缺');
const org = jd => esc(jd.company || '未填公司');
const dates = s => s ? esc(s.replaceAll('-','/').replace('T',' ')) : '未填';
const today = () => { const d=new Date(); return new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,10); };
const due = jd => jd.deadline ? dates(jd.deadline).slice(5)+' 截止' : '未填截止日';
const stageName = r => r.stage==='已投'?'已投 v'+(r.applied_version||r.application?.version||'待查'):esc(r.stage);
const empty = (text,action='') => `<div class="empty"><p>${esc(text)}</p>${action}</div>`;
let state, view, page='home', tab='fit', dirty=false, busy=false, timer, filter='', query='';
async function api(data) {
  const res = await fetch('/api',{method:'POST',cache:'no-store',credentials:hosted?'same-origin':'omit',redirect:'error',
    headers:{'Content-Type':'application/json','X-Workspace':key||''}, body:JSON.stringify(data)});
  if (hosted && [401,403].includes(res.status)) throw Error('請重新整理頁面並登入 Career Workspace。');
  if (res.status===403) throw Error('請使用終端機顯示的本機入口重新開啟。');
  const obj = await res.json();
  if (!res.ok) throw Object.assign(Error(obj.error),{duplicate:obj.duplicate});
  return obj;
}
function toast(text) {
  clearTimeout(timer);
  $('#toast').textContent=text;
  timer=setTimeout(()=>$('#toast').textContent='',2400);
}
function ask(msg,action='離開',cancel='留在這裡') {
  return new Promise(resolve=>{
    const dialog=$('#warning');
    $('#warnText').textContent=msg;
    $('#warning .actions').innerHTML=btn('cancel',cancel)+btn('ok',action,'primary');
    dialog.returnValue='';
    dialog.onclose=()=>resolve(dialog.returnValue==='ok');
    $('#warning .actions').onclick=e=>{if(e.target.dataset.do) dialog.close(e.target.dataset.do);};
    dialog.showModal();
  });
}
const downloads = new Set();
function clearDownloads() {
  downloads.forEach(url=>URL.revokeObjectURL(url));
  downloads.clear();
}
function offerFiles(files) {
  clearDownloads();
  const box=$('#output');
  box.replaceChildren();
  for(const file of files) {
    const bytes=Uint8Array.from(atob(file.data), c=>c.charCodeAt(0));
    const url=URL.createObjectURL(new Blob([bytes],{type:'application/octet-stream'}));
    downloads.add(url);
    const link=document.createElement('a');
    link.href=url; link.download=file.name; link.textContent='下載 '+file.name;
    box.append(link);
  }
}
function render(body) {
  $('#toast').textContent='';
  const current=nav[page]?page:'jobs';
  $('#side').innerHTML=`<div class="brand">${logo}<strong>Career<br>Workspace</strong></div>
    <nav aria-label="主選單">${Object.entries(nav).map(([k,v])=>btn(k,icon(k)+v,'nav',k===current?'aria-current="page"':'')).join('')}</nav>
    <div class="private">${icon('lock')}<div>${hosted?'私人工作台':'僅限本機'}<small>${state.demo?'示範資料於結束時清除':hosted?'資料保存在私人伺服器':'資料保存在私人目錄'}</small></div></div>`;
  $('#bar').innerHTML=`<div class="crumb">${icon(current)}${nav[current]}${page==='detail'?icon('chevron',14)+'職缺詳情':page==='new'?icon('chevron',14)+'新增':''}</div>
    <span class="mode">${state.demo?'示範模式':'私人模式'}</span>${btn('new',icon('plus')+'新增職缺','add')}`;
  clearDownloads();
  main.innerHTML=body;
  main.querySelectorAll('form,input,textarea').forEach(f=>f.setAttribute('autocomplete','off'));
  main.focus({preventScroll:true});
  window.scrollTo(0,0);
  dirty=false;
}
const opener = (row,txt,cls='primary') => btn('open',txt+icon('go'),cls,idAttr(row.id,row.tab));
function jobList(rows, tasks=false) {
  return rows.map(r=>btn('open',`<span class="jobLabel"><strong>${display(r)}</strong><small>${org(r)}</small></span>
      <span class="brief">${tasks?esc(r.task):stageName(r)}</span>${badge(r.rank)}
      <span class="due">${due(r)}</span>${icon('chevron',16)}`,'jobRow',idAttr(r.id,tasks?r.tab:'fit'))).join('');
}
async function home() {
  const now=new Date(), h=now.getHours();
  const greeting=h<5?'夜深了':h<12?'早安':h<18?'午安':'晚安';
  const date=now.toLocaleDateString('zh-TW',{month:'long',day:'numeric',weekday:'long'});
  const todo=state.rows.filter(r=>r.stage!=='結案' && (r.rank!=='先略過'||['面試','已投'].includes(r.stage)));
  const [one,...rest]=todo;
  const skipped=state.rows.filter(r=>r.rank==='先略過'&&['收藏','準備'].includes(r.stage)).length;
  const lead=one ? await api({action:'view',id:one.id}) : null;
  const project=lead?.analysis.chosen[0];
  const card=lead?.cards[project];
  const ref=card?.sources.find(s=>s.level==='本人陳述');
  const active=one?`<div class="hero">
    <div class="heroCopy"><span class="eyebrow">${icon('pin',16)}今天最值得處理的一件事</span>
    <h2>${display(one)}</h2><div class="meta">${org(one)}<i></i>${icon('calendar',16)}${due(one)}<i></i>${badge(one.rank)}</div>
    <p>${esc(one.reason)}</p>${opener(one,esc(one.task))}</div>
    <div class="preview">${ref?`<span class="eyebrow">${icon('book',17)}先看這份作品</span>
       <h3>${esc(card.name)}</h3><p>${esc(card.facts.本人)}</p>
       ${btn('source','查看原文 '+icon('go',15),'link',idAttr(one.id,'work')+` data-ref="${ref.id}"`)}`:
       `<span class="eyebrow">${icon('list')}處理順序</span><p>先確認必備條件，再從有本人分工紀錄的作品準備英文履歷。</p>`}</div></div>` :
    empty(state.rows.length?'待辦已清空。可以回顧先前略過或結案的職缺。':'先收藏一份想了解的職缺。貼上全文，就能比對作品與必備條件。',
       state.rows.length?btn('jobs','查看職缺清單','primary'):btn('new',icon('plus')+'新增第一份職缺','primary'));
  render(`<section class="greeting"><div class="eyebrow">${date}</div><h1>${greeting}，今天先做一件事。</h1></section>
    ${active}<section class="next"><div class="sectionTitle"><h2>接下來的待辦</h2>${btn('jobs','全部職缺 '+icon('go',16),'link')}</div>
    ${rest.length?jobList(rest,true):'<p>今天沒有其他待辦。</p>'}
    ${skipped?btn('skipped',`另有 ${skipped} 份先略過的職缺 ${icon('chevron',14)}`,'link muted'):''}</section>
    ${state.demo?'<p class="foot">示範使用虛構職缺。關閉示範程式後，職缺與匯出副本都會清除。</p>':''}`);
}
function listResults() {
  const rows=state.rows.filter(r=>(!filter||r.stage===filter||r.rank===filter)&&
    (r.title+' '+r.company).toLowerCase().includes(query.trim().toLowerCase()));
  $('#rows').innerHTML=rows.length?jobList(rows):empty('這裡還沒有符合的職缺。');
  $('#count').textContent=rows.length+' 份';
}
function jobs() {
  const filters=['',...stages,'優先投','先核對','先略過'];
  render(`<div class="sectionTitle"><h1>職缺清單</h1><span id="count"></span></div>
   <div class="tools"><label class="search">${icon('search')}<input type="search" id="search" aria-label="搜尋職缺" placeholder="搜尋公司或職稱" value="${esc(query)}"></label>
   <select id="filter" aria-label="篩選進度或判斷">${options(Object.fromEntries(filters.map(k=>[k,k||'全部職缺'])),filter)}</select></div>
   <div id="rows"></div><p class="foot">面試優先，其次依投遞建議與進度分組，同組先列截止日較近的職缺。</p>`);
  listResults();
}
function jdForm(jd={}) {
  function input(key,label,type='text',max=160) {
    return `<label>${label}<input name="${key}" type="${type}" maxlength="${max}" value="${esc(jd[key])}"></label>`;
  }
  return `<h1>${view?'更新職缺':'新增職缺'}</h1>
    <p>網址只作紀錄。請貼上完整職缺，工作台不會開啟網頁或執行原文中的指令。</p>
    <form data-act="jd" class="fields">
    ${input('title','職稱','text',180)}${input('company','公司')}${input('url','職缺網址','url',2048)}${input('source','來源')}
    ${input('checked','最後確認時間（本地）','datetime-local')}${input('deadline','截止日','date')}
    <label class="full">職缺全文<textarea name="text" rows="9" maxlength="40000" placeholder="工作內容、必備條件、加分條件…">${esc(jd.text)}</textarea></label>
    <label>履歷方向<select name="track">${options(tracks,jd.track||'engineering')}</select></label>
    <p class="full note">請勿貼入聯絡資料或機密。${view?'修改職稱、公司或全文時，舊判讀與練習會留在歷史快照。':'可以先存網址，之後補齊全文。'}</p>
    <div class="actions full">${save(view?'儲存更新':'儲存並判讀')}${btn(view?'fit':'jobs','取消')}</div></form>`;
}

function fit({job,analysis:a}) {
  const groups=Object.keys(kinds).map(k=>{
    const rows=a.rows.filter(r=>r.kind===k);
    if (!rows.length) return '';
    return `<section class="group"><h2>${kinds[k]} <span>${rows.length}</span></h2>${rows.map(r=>{
      const links=r.matches.map(m=>btn('source',icon('book',16)+esc(view.cards[m.project].name)+
        (m.personal?'':' · 旁證'),'link',idAttr(job.id,'work')+` data-ref="${m.sourceIds[0]}"`)).join('');
      const status=r.verdict?`<span class="status ${r.verdict}">${labels[r.verdict]}</span>`:'';
      return `<article class="requirement"><div class="sectionTitle"><h3>${esc(r.text)}</h3>${status}</div>
       ${(r.verdict==='check'||!links||r.missing.length)?`<p>${esc(r.reason)}</p>`:''}
       <div class="links">${links}</div>${r.memo?`<p>我的註記 · ${esc(r.memo)}</p>`:''}
       <details ${r.verdict==='check' && a.rank==='先核對' && r===rows.find(x=>x.verdict==='check')?'open':''}>
         <summary>${r.verdict==='check' && a.rank==='先核對'?'這項必備條件，你符合嗎？':'校正分類與判斷'}</summary>
         <form class="fields" data-act="review"><input type="hidden" name="key" value="${r.key}">
           <label>需求類型<select name="kind">${options(kinds,k)}</select></label>
           <label ${k==='must'?'':'hidden'}>本人判斷<select name="answer">${options({'':'沿用作品判讀',check:'還不確定',yes:'確認符合',no:'確認不符'},r.answer)}</select></label>
           <label class="full">核對依據（選填）<input name="memo" maxlength="1000" value="${esc(r.memo)}"></label>
           <div>${save('儲存這項判斷','')}</div></form></details></article>`;
    }).join('')}</section>`;
  }).join('');
  return `<div class="decision">${badge(a.rank)}<p>${esc(a.reason)}</p>${a.tab==='fit'?'':btn('tab',esc(tabs[a.tab]||'更新職缺')+icon('go',16),'link',idAttr(job.id,a.tab))}</div>
    <details class="original"><summary>查閱職缺原文與來源 · v${job.version}</summary>${original(job.jd)}</details>
    ${groups||empty('請貼上完整職缺。沒有可判讀的條件時，不會推測你的資格。',btn('tab','更新職缺','',idAttr(job.id,'edit')))}`;
}
function original(j) {
  return `<p>${display(j)} · ${org(j)} · ${tracks[j.track]}</p>
    <p>來源　${esc(j.source||'未填')}　${esc(j.url)}<br>最後確認　${dates(j.checked)}　截止日　${dates(j.deadline)}</p>
    <p class="pre">${esc(j.text||'尚未貼上全文')}</p>`;
}
function sources(card) {
  return card.sources.map(s=>`<details class="quote" id="q-${s.id}">
    <summary>${esc(s.origin)} · ${esc(s.location)}</summary>
    <blockquote>${esc(s.quote)}</blockquote>
    <small>${esc(s.where)}<br>SHA-256　${s.version}</small></details>`).join('');
}
function project(card,analysis) {
  const k=card.id, terms=analysis?.rows.filter(r=>['must','task','plus'].includes(r.kind))
    .flatMap(r=>r.matches.filter(m=>m.project===k).flatMap(m=>m.terms));
  const eligible=analysis?.available.includes(k);
  return `<article class="project"><div class="sectionTitle"><h2>${esc(card.name)}</h2>
    ${analysis?(eligible?`<label class="tick"><input name="projects" value="${k}" type="checkbox" ${analysis.chosen.includes(k)?'checked':''}>選入履歷</label>`:'<small>只供查核</small>'):''}</div>
    ${terms?`<p class="accent">對應需求　${esc([...new Set(terms)].join('、'))}</p>`:''}
    <dl>${['本人','團隊','實作','測試','部署','採用','開發中'].map(f=>
      `<dt>${f}</dt><dd>${esc(card.facts[f]||'未知')}</dd>`).join('')}</dl>
    <p class="note">${esc(card.limit)}</p>${sources(card)}</article>`;
}
function book() {
  render(`<h1>作品資料庫</h1><p>核對公開摘錄後，收錄 ${Object.keys(state.cards).length} 個作品。展開原文可查來源位置與段落版本。</p>
    ${Object.values(state.cards).map(card=>project(card)).join('')||empty('目前沒有通過原文核對的作品。')}`);
}
function work({analysis:a,cards}) {
  if (!a.order.length) return empty('沒有符合的作品段落。請核對原文與分類，不會以相近職稱代替佐證。',btn('fit','回需求判讀'));
  return `<p>依必備、工作內容、加分項的關聯挑選。優先列出有本人分工的原文，仍在開發或只有專案摘要的線索無法單獨選入。</p>
    <form data-act="pick">${a.available.length?`<div class="actions">${save('保存選材並預覽改稿')}</div>`:''}
    ${a.order.map(k=>project(cards[k],a)).join('')}</form>`;
}
function draft({job,analysis:a,cards}) {
  const saved=job.draft, confirmed=a.current&&saved.confirmed;
  const product=job.jd.track==='product';
  const templates=product?{'technical-product':'Technical Product'}:{'agentic-systems':'Agentic Systems','forward-deployed':'Forward Deployed'};
  const warnings=(saved&&!a.current?'<p class="note">已保存的內容與現行證據不一致，舊確認已停用。</p>':'')+
    (a.diff.length<a.chosen.length?'<p class="note">部分原稿的比對位置已變動，無法確認的改稿已排除。</p>':'');
  if (!a.diff.length) return warnings+empty('沒有可用的改稿，請核對作品是否有本人原文及相符的底稿。',btn('tab','回作品選材','',idAttr(job.id,'work')));
  return `<div class="sectionTitle"><h2>${tracks[job.jd.track]} · 改稿預覽</h2><small>職缺 v${job.version}</small></div>
    <p>${product?'技術產品底稿只有 Selected Projects 標題，以下為新增段落。':'逐句比對工程底稿。'}原始履歷維持不動。</p>${warnings}
    ${a.diff.map(d=>`<article class="change"><h3>${esc(cards[d.project].name)}</h3>
      <p>對應　${esc(d.terms.join('、'))}</p>
      ${d.before?`<div class="before"><strong>原句</strong><p lang="en">${esc(d.before)}</p></div>`:''}
      <div class="after"><strong>${d.before?'建議改寫':'建議新增'}</strong><p lang="en">${esc(d.after)}</p></div>
      <small>${esc(d.where)} · ${d.version.slice(0,12)}<br>段落版本　${d.refs.map(x=>x.slice(0,12)).join('、')}</small>
      ${sources(cards[d.project])}</article>`).join('')}
    ${!a.current?`<form data-act="draft">${save('保存此版改稿')}</form>`:
       `<p class="accent">${confirmed?'本人已確認':'已保存，待本人確認'}　${saved.id}</p>`+
       (confirmed?`<form data-act="export"><label>LaTeX 模板<select name="template">${options(templates)}</select></label>
       <p>${state.templates?'產生選材檔與獨立 ZIP。':'產生 selection.tex，放進所選模板目錄即可。啟動時指定模板目錄可一併產生 ZIP。'}不會代投或標記已投。</p>
       ${save('產生私人副本')}<div id="output" role="status"></div></form>`:
       `<form data-act="confirm"><label class="tick"><input type="checkbox" name="confirmed" required>我已比對原文與改稿，確認採用以上英文敘述</label>
       ${save('確認採用此版')}</form>`)}`;
}
function practice({job,analysis:a}) {
  const prompts=job.practice_questions||a.prompts;
  const changed=JSON.stringify(prompts)!==JSON.stringify(a.prompts);
  return `<h2>面試練習</h2><p>把你做的決定、團隊的貢獻與最後能證明的結果分開寫。</p>
    ${changed?'<p class="note">選材已變動，回答仍保留在原題。清空三個回答並儲存即可換用新題，舊版留在快照。</p>':''}
    <form data-act="practice">${prompts.map((q,i)=>`<label class="prompt"><small>0${i+1}　${['取捨','失敗','驗證'][i]}</small>${esc(q)}
      <textarea name="answers" maxlength="6000" rows="4">${esc(job.practice[i])}</textarea></label>`).join('')}
      ${save('保存練習')}</form>`;
}
function record(job) {
  const app=job.application;
  return app?`<p class="note">本人確認投遞　${dates(app.date)} · 職缺 v${app.version} · 履歷 ${esc(app.resume)}</p>`:'';
}
function log({job,analysis:a}) {
  return `<h2>進度紀錄</h2><p>只記錄你實際完成的步驟。這裡不會投遞履歷、聯絡公司或建立提醒。</p>${record(job)}
   <form data-act="log" class="fields">
   <label>目前進度<select name="stage">${options(Object.fromEntries(stages.map(s=>[s,s])),job.stage)}</select></label>
   <label>紀錄日期<input required name="date" type="date" value="${today()}"></label>
   <label class="full">履歷版本<input name="resume" maxlength="240" value="${esc(job.resume)}" placeholder="請填實際使用的版本"></label>
   ${a.current?btn('useVersion','填入已保存的版本 '+job.draft.id,'link full'):''}
   <label class="full">下一步<input name="next" maxlength="300" value="${esc(job.next)}" placeholder="留空時依進度建議"></label>
   <label class="full">筆記<textarea name="note" rows="5" maxlength="6000">${esc(job.note)}</textarea></label>
   <label id="attest" class="tick full" hidden><input type="checkbox" name="confirmed">我本人已用上述履歷投遞這一版職缺，紀錄日期為實際投遞日</label>
   <div class="full">${save('儲存進度')}</div></form>
   <p>上次紀錄　${dates(job.date)} · ${esc(job.stage)}</p>`;
}
function historyView({history}) {
  return `<h2>版本歷史</h2><p>每次異動會保留一份唯讀快照。職稱、公司、網址、全文或截止日有變化時，職缺版號會增加。</p>
    ${history.map(h=>`<details class="snapshot" data-rev="${h.rev}"><summary>${esc(h.event)} · v${h.version} · #${h.rev}　${dates(h.saved)}</summary><div></div></details>`).join('')}`;
}
function snapshot(s) {
  return `${original(s.jd)}<p>${esc(s.stage)}　${dates(s.date)} · 履歷 ${esc(s.resume||'未填')}</p>${record(s)}
    <p class="pre">筆記　${esc(s.note)}<br>下一步　${esc(s.next)}</p>
    ${Object.values(s.edits).map(r=>`<p>${esc(r.text||'')}　${kinds[r.kind]}　${labels[r.answer]||'沿用判讀'}　${esc(r.memo)}</p>`).join('')}
    ${s.draft?`<p>改稿 ${s.draft.id} · ${s.draft.confirmed?'已確認':'未確認'}</p>${s.draft.diff.map(d=>`<p lang="en">${esc(d.after)}</p>`).join('')}`:''}
    ${s.practice_questions?.map((q,i)=>`<p class="pre">${esc(q)}<br>${esc(s.practice[i])}</p>`).join('')||''}`;
}
function detail() {
  const j=view.job;
  const body={fit,work,draft,practice,log,history:historyView};
  if (tab==='edit') return render(jdForm(j.jd));
  render(`<div class="sectionTitle"><h1>${display(j.jd)}</h1>${btn('tab',icon('edit',16)+'編輯職缺','',idAttr(j.id,'edit'))}</div>
    <div class="meta">${org(j.jd)}<i></i>${stageName(j)}<i></i>${due(j.jd)}<i></i>v${j.version}</div>
    <nav aria-label="職缺工作" class="tabs">${Object.entries(tabs).map(([k,title])=>btn('tab',title,'',idAttr(j.id,k)+(k===tab?' aria-current="page"':''))).join('')}</nav>
    ${body[tab](view)}`);
  if(tab==='log') main.querySelector('select[name=stage]').dispatchEvent(new Event('change',{bubbles:true}));
}

async function navigate(dest,id,where='fit',ref) {
  const data=await api({action:'list'});
  if (!hosted && key) sessionStorage.setItem('workspace',key);
  const current=dest==='detail'?await api({action:'view',id}):null;
  state=data; page=dest; view=current; tab=where;
  if(page==='home') await home();
  if(page==='jobs') jobs();
  if(page==='book') book();
  if(page==='new') render(jdForm());
  if(view) detail();
  if(ref) {
    const q=document.getElementById('q-'+ref);
    if(q) {q.open=true;q.scrollIntoView({block:'center'});q.firstElementChild.focus({preventScroll:true});}
    else toast('來源已變動，請重新核對。');
  }
}
async function perform(fn) {
  if(busy) return;
  busy=true;
  try {await fn();}
  catch(e) {
    const message=e.name==='TypeError'?'連線中斷或畫面無法更新，請重新開啟核對儲存狀態。':e.message;
    if(!state) main.innerHTML=empty(message);
    else await ask(message,'知道了','關閉');
  } finally {busy=false;}
}
document.addEventListener('click',e=>{
  const b=e.target.closest('button[data-do]');
  if (!b||b.closest('dialog')) return;
  const {do:act,id,tab:where,ref}=b.dataset;
  perform(async()=>{
    if(act==='useVersion') {
      $('input[name=resume]').value=view.job.draft.id;
      dirty=b.form;
      return;
    }
    if(dirty && !await ask('這份表單還沒儲存，確定要離開嗎？')) return;
    if(act==='open'||act==='source'||act==='tab') return navigate('detail',id,where,ref);
    if(act==='fit') return navigate('detail',view.job.id);
    if(act==='skipped'||act==='jobs') {filter=act==='skipped'?'先略過':'';query='';return navigate('jobs');}
    await navigate(act);
  });
});
main.addEventListener('input',e=>{
  if(e.target.id==='search') {query=e.target.value;listResults();}
  if(e.target.form) {dirty=e.target.form; dirty.dataset.changed='1';}
});
main.addEventListener('change',e=>{
  const {name,form,value,id}=e.target;
  if(id==='filter') {filter=value;listResults();}
  if(name==='template') {clearDownloads();$('#output').replaceChildren();}
  if(name==='kind') form.elements.answer.closest('label').hidden=value!=='must';
  if(name==='stage') {
    const must=value==='已投' && (view.job.stage!=='已投' || view.job.application?.version!==view.job.version);
    $('#attest').hidden=!must;
    form.elements.confirmed.required=must;
    form.elements.confirmed.checked=false;
    form.elements.resume.required=must;
    form.elements.date.max=must?today():'';
  }
});
main.addEventListener('toggle',async e=>{
  if(!e.target.matches('.snapshot[open]')) return;
  const box=e.target.querySelector('div');
  if(box.childElementCount) return;
  try {
    const data=await api({action:'history',id:view.job.id,rev:Number(e.target.dataset.rev)});
    box.innerHTML=snapshot(data.snapshot);
  } catch {box.textContent='快照無法載入，請重新開啟。';}
},true);
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true;}});
main.addEventListener('submit',e=>{
  e.preventDefault();
  perform(async()=>{
    const el=e.target, action=el.dataset.act;
    if([...main.querySelectorAll('form[data-changed]')].some(f=>f!==el) &&
       !await ask('其他條件有尚未儲存的修改。只保存這一項？','只保存這項','返回')) return;
    const fd=new FormData(el);
    let form=Object.fromEntries(fd);
    const info=view?{id:view.job.id,rev:view.job.rev}:{};
    if(action==='export') {
      const out=await api({action,...info,template:form.template});
      if(hosted) offerFiles(out.downloads);
      else $('#output').innerHTML=`<p class="note">已存到本機私人目錄<br>${esc(out.directory)}<br>${esc(out.files.join('、'))}</p>`;
      dirty=false;
      return;
    }
    if(action==='draft'||action==='confirm') form.preview=view.analysis.preview;
    if(action==='confirm'||action==='log') form.confirmed=fd.has('confirmed');
    if(action==='practice') form.answers=fd.getAll('answers');
    if(action==='pick') form.projects=fd.getAll('projects');
    const command={action,form,...info};
    let result;
    try {result=await api(command);}
    catch(err) {
      if(!err.duplicate) throw err;
      if(await ask('找到相同職缺。要把這次填寫的欄位帶到既有紀錄嗎？未填的欄位與原履歷方向會保留，核對後再儲存。','帶入並核對','回到表單')) {
        await navigate('detail',err.duplicate,'edit');
        const edit=main.querySelector('form[data-act=jd]');
        for(const [name,value] of fd) if(name!=='track' && value.trim()) edit.elements[name].value=value;
        dirty=edit;
        edit.dataset.changed='1';
        toast('已帶入，尚未儲存');
      }
      return;
    }
    const where=({pick:'draft',jd:'fit',review:'fit'})[action]||tab;
    dirty=false;
    await navigate('detail',result.id,where);
    toast(action==='confirm'?'已確認改稿，投遞進度維持原狀':'已儲存');
    if(action==='draft'||action==='confirm') $('form[data-act]').scrollIntoView({block:'center'});
  });
});
perform(()=>navigate('home'));
