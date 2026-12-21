/** @OnlyCurrentDoc */
const header=['마감일','응모처','형태','이벤트명','경품','이벤트 링크','상세 링크','다츠 제출','다츠','뮤즈 제출','뮤즈','기타1','기타2'];
function onOpen(){
  SpreadsheetApp.getUi().createMenu('마감 정리').addItem('파일 가져오기','showImport').addToUi();
}
function showImport(){
  SpreadsheetApp.getUi().showSidebar(HtmlService.createHtmlOutput(`
    <p>통합 SUTO 13열 TXT/TSV</p>
    <input type="file" multiple accept=".txt,.tsv" id="pick">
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
// Python is the sole semantic merge engine. Preserve all exported observations.
function groupRows(rows){return rows.slice().sort((a,b)=>a[0].localeCompare(b[0]));}
function importEvents(texts){
  const rows=[];
  for(const text of texts){
    const raw=text.replace(/^\uFEFF/,'').trimStart();
    if(raw.startsWith('{'))throw Error('MIA JSON은 Python 통합 수집기에서 먼저 처리하세요.');
    {
      const lines=Utilities.parseCsv(raw,'\t');
      const start=lines.findIndex(r=>r.join('|')===header.join('|'));
      if(start<0)throw Error('13열 제목 행이 없습니다.');
      for(const row of lines.slice(start+1)){
        if(!row.join(''))continue;
        if(row.length!==13||!/^\d{4}-\d\d-\d\d$/.test(row[0]))throw Error('날짜 또는 열 개수 오류');
        rows.push(row);
      }
    }
  }
  const result=groupRows(rows);
  if(!result.length)throw Error('저장할 행이 없습니다.');
  const book=SpreadsheetApp.getActiveSpreadsheet();
  const lock=LockService.getDocumentLock();lock.waitLock(30000);
  try {
    const days=[...new Set(result.map(r=>r[0]))];
    // Never overwrite an existing date tab or its participation records.
    for(const day of days)if(book.getSheetByName(day))throw Error(day+' 기존 탭 존재: 별도 갱신 검토 필요');
    for(const day of days){
      const rows=result.filter(r=>r[0]===day);
      const sheet=book.insertSheet(day);
      if(rows.length+1>sheet.getMaxRows())sheet.insertRowsAfter(sheet.getMaxRows(),rows.length+1-sheet.getMaxRows());
      sheet.getRange(1,1,rows.length+1,13).setNumberFormat('@').setValues([header,...rows].map(r=>r.map(v=>/^[=+@-]/.test(v)?"'"+v:v))).setWrapStrategy(SpreadsheetApp.WrapStrategy.OVERFLOW);
      sheet.setFrozenRows(1);
      sheet.setRowHeightsForced(1,rows.length+1,21);
      sheet.getRange(1,1,1,13).setBackground('#14665b').setFontColor('white').setFontWeight('bold').setWrapStrategy(SpreadsheetApp.WrapStrategy.CLIP);
      [90,80,65,280,150,48,32,40,110,40,110,85,85].forEach((w,i)=>sheet.setColumnWidth(i+1,w));
      for(const [col,label] of [[6,'참여'],[7,'↗']]){
        sheet.getRange(2,col,rows.length,1).setRichTextValues(rows.map(r=>{
          const url=r[col-1], valid=/^https?:\\/\\//i.test(url);
          const link=SpreadsheetApp.newRichTextValue().setText(valid?label:'');
          if(valid)link.setLinkUrl(url);
          return [link.build()];
        })).setHorizontalAlignment('center');
      }
      for(const col of [8,10])sheet.getRange(2,col,rows.length,1).setHorizontalAlignment('center');
    }
  }finally{lock.releaseLock();}
  return '입력 '+rows.length+'행, 정리 후 '+result.length+'행. 캡처 범위만 반영했습니다.';
}
