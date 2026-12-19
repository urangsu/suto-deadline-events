/** @OnlyCurrentDoc */
const header=['마감일','응모처','형태','이벤트명','경품','응모 링크','다츠 제출','다츠','뮤즈 제출','뮤즈','기타1','기타2'];
function onOpen(){
  SpreadsheetApp.getUi().createMenu('마감 정리').addItem('파일 가져오기','showImport').addToUi();
}
function showImport(){
  SpreadsheetApp.getUi().showSidebar(HtmlService.createHtmlOutput(`
    <p>프리티켓 MIA JSON 또는 SUTO 12열 TXT</p>
    <input type="file" multiple accept=".json,.txt,.tsv" id="pick">
    <p><button id="run">새 참여 시트 만들기</button></p><div id="msg"></div>
    <script>
    const btn=document.getElementById('run'), statusBox=document.getElementById('msg');
    function done(v){statusBox.textContent=String(v);btn.disabled=false}
    btn.onclick=async()=>{
      btn.disabled=true;
      try {
        const files=Array.from(document.getElementById('pick').files);
        if(!files.length)return done('파일을 선택하세요.');
        statusBox.textContent='읽는 중';
        const texts=await Promise.all(files.map(f=>f.text()));
        google.script.run.withSuccessHandler(done).withFailureHandler(done).importEvents(texts);
      }catch(e){done(e)}
    }
    </script>`).setTitle('마감 정리'));
}
function tickets(doc){
  const rows=[];
  for(const s of doc.selections||[]){
    const nodes=s.domSample?.nodes||[];
    for(const card of nodes.filter(n=>n.t==='article'&&n.a?.['data-deal'])){
      const block=nodes.slice(nodes.indexOf(card)+1);
      const end=block.findIndex(n=>n.d<=card.d);
      const part=end<0?block:block.slice(0,end);
      const field=c=>part.find(n=>n.a?.class?.split(/\s+/).includes(c));
      const org=field('organizer')?.v?.trim(), benefit=field('benefit');
      const gift=benefit&&part.find(n=>n.p===benefit.i&&n.t==='a');
      const step=field('row-steps')?.v||'';
      const dates=part.map(n=>n.v?.match(/(\d+)월\s*(\d+)일\s*마감/)).filter(Boolean);
      const ends=card.a['data-ends'];
      if(!org||!gift?.v||!ends||dates.length!==1||!step)continue;
      const date=new Date(Date.parse(ends)+9*3600000-1).toISOString().slice(0,10);
      if(date.slice(5)!==dates[0].slice(1).map(v=>v.padStart(2,'0')).join('-'))continue;
      const url=gift.a.href;
      if(!/^https:\/\/freeticket\.co\.kr\/deal\//.test(url))continue;
      const kind=/설문/.test(step)?'설문':/가입/.test(step)?'회원가입':/방문/.test(step)?'현장 방문':/댓글/.test(step)?'댓글':'기타';
      const channel=/전시장/.test(step)?'전시장':/홈페이지 접속/.test(step)?'홈페이지':'미확인';
      rows.push([date,channel,kind,'['+org+'] '+step,gift.v,url,'','','','','','']);
    }
  }
  return rows;
}
function groupRows(rows){
  const groups=new Map();
  for(const r of rows){
    const name=r[3].match(/^\s*\[([^\]]+)\]/)?.[1]?.normalize('NFKC').toLowerCase().replace(/\s+/g,'');
    const link=/^https?:\/\//i.test(r[5])?r[5].trim():'';
    const generic=!name||['미확인','미상','기타','이벤트','퀴즈','공공기관','공기업','지자체','정부기관','공공','설문','댓글'].includes(name);
    const key=generic?(link?'link:'+link:Symbol()):'org:'+name;
    const old=groups.get(key);
    if(!old){groups.set(key,r.slice());continue}
    if(old.slice(6).join('')||r.slice(6).join('')){
      if(JSON.stringify(old)!==JSON.stringify(r))throw Error('기록이 있는 중복 주최사: '+name+' (원본 유지, 병합 중단)');
    }
    const rank=x=>!/^https?:\/\//i.test(x[5])?3:/^https?:\/\/(www\.)?freeticket\.co\.kr\/deal\//i.test(x[5])?1:/^https?:\/\/(www\.)?suto\.co\.kr\//i.test(x[5])?2:0;
    if(r[0]<old[0]||(r[0]===old[0]&&rank(r)<rank(old)))groups.set(key,r.slice());
  }
  return [...groups.values()].sort((a,b)=>a[0].localeCompare(b[0]));
}
function importEvents(texts){
  const rows=[];
  for(const text of texts){
    const raw=text.replace(/^\uFEFF/,'').trimStart();
    if(raw.startsWith('{')){
      const batch=tickets(JSON.parse(raw));
      if(!batch.length)throw Error('프리티켓 카드의 주최사·마감일·링크를 확인하세요.');
      rows.push(...batch);
    }else{
      const lines=Utilities.parseCsv(raw,'\t');
      const start=lines.findIndex(r=>r.join('|')===header.join('|'));
      if(start<0)throw Error('12열 제목 행이 없습니다.');
      for(const row of lines.slice(start+1)){
        if(!row.join(''))continue;
        if(row.length!==12||!/^\d{4}-\d\d-\d\d$/.test(row[0]))throw Error('날짜 또는 열 개수 오류');
        rows.push(row);
      }
    }
  }
  const result=groupRows(rows);
  if(!result.length)throw Error('저장할 행이 없습니다.');
  const sheet=SpreadsheetApp.getActiveSpreadsheet().insertSheet('참여_'+Date.now());
  if(result.length+1>sheet.getMaxRows())sheet.insertRowsAfter(sheet.getMaxRows(),result.length+1-sheet.getMaxRows());
  const range=sheet.getRange(1,1,result.length+1,12);
  range.setNumberFormat('@').setValues([header,...result].map(r=>r.map(v=>/^[=+@-]/.test(v)?"'"+v:v))).setWrapStrategy(SpreadsheetApp.WrapStrategy.CLIP);
  sheet.setFrozenRows(1);
  sheet.setRowHeightsForced(1,result.length+1,21);
  sheet.getRange(1,1,1,12).setBackground('#14665b').setFontColor('white').setFontWeight('bold');
  [105,115,100,390,250,220,90,210,90,210,140,140].forEach((w,i)=>sheet.setColumnWidth(i+1,w));
  sheet.getRange(2,6,result.length,1).setRichTextValues(result.map(r=>{
    const link=SpreadsheetApp.newRichTextValue().setText(r[5]);
    if(/^https?:\/\//i.test(r[5]))link.setLinkUrl(r[5]);
    return [link.build()];
  }));
  return '입력 '+rows.length+'행, 정리 후 '+result.length+'행. 캡처 범위만 반영했습니다.';
}
