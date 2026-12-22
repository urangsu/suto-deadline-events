"""SUTO desktop controller. All browser work stays on a dedicated worker thread."""
import calendar
from datetime import date, datetime, timedelta
from pathlib import Path
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from auto_deadline import KST
from range_runner import GuiPacer, run_range, validate_range
from request_pacer import validate_interval_range

DEFAULT_OUT = Path.home() / 'Documents' / 'SUTO 마감결과'


class DatePicker(tk.Toplevel):
    def __init__(self, parent, variable):
        super().__init__(parent)
        self.transient(parent)
        self.title('마감일 선택')
        self.resizable(False, False)
        self.variable = variable
        try:
            selected = date.fromisoformat(variable.get())
        except ValueError:
            selected = datetime.now(KST).date()
        self.year, self.month = selected.year, selected.month
        self.frame = ttk.Frame(self, padding=14)
        self.frame.pack()
        self.render()
        self.grab_set()
        self.bind('<Escape>', lambda _: self.destroy())

    def shift(self, n):
        index = self.year * 12 + self.month - 1 + n
        y, m = divmod(index, 12)
        if 1 <= y <= 9999:
            self.year, self.month = y, m + 1
            self.render()

    def pick(self, value):
        self.variable.set(value.isoformat())
        self.destroy()

    def render(self):
        for w in self.frame.winfo_children():
            w.destroy()
        ttk.Button(self.frame, text='‹', width=4, command=lambda: self.shift(-1)).grid(row=0, column=0)
        ttk.Label(self.frame, text=f'{self.year}년 {self.month}월', anchor='center').grid(row=0, column=1, columnspan=5, sticky='ew')
        ttk.Button(self.frame, text='›', width=4, command=lambda: self.shift(1)).grid(row=0, column=6)
        for col, day in enumerate('월화수목금토일'):
            ttk.Label(self.frame, text=day, anchor='center').grid(row=1, column=col, pady=5)
        for r, week in enumerate(calendar.monthcalendar(self.year, self.month), 2):
            for col, n in enumerate(week):
                if n:
                    d = date(self.year, self.month, n)
                    ttk.Button(self.frame, text=str(n), width=4, command=lambda v=d: self.pick(v)).grid(row=r, column=col, padx=1, pady=2)
        ttk.Button(self.frame, text='오늘', command=lambda: self.pick(datetime.now(KST).date())).grid(row=9, column=0, columnspan=7, sticky='ew', pady=(8,0))


class App:
    def __init__(self, root):
        self.root = root
        root.title('SUTO 마감수집')
        root.geometry('800x790')
        root.minsize(700, 700)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.events = queue.Queue()
        self.stop_event = None
        self.pacer = None
        self.running = False
        self.closing = False
        today = datetime.now(KST).date().isoformat()
        self.start = tk.StringVar(value=today)
        self.end = tk.StringVar(value=(date.fromisoformat(today)+timedelta(days=2)).isoformat())
        self.saved_paths = ()
        self.resume_path = None
        self.saved_label = tk.StringVar(value='저장 자료 없음')
        self.recovery_label = tk.StringVar(value='새 배치')
        self.captured_on = tk.StringVar(value=today)
        self.live_suto = tk.BooleanVar(value=True)
        self.live_eventskr = tk.BooleanVar(value=True)
        self.live_freeticket = tk.BooleanVar(value=True)
        self.live_moadeuk = tk.BooleanVar(value=True)
        self.overview = tk.BooleanVar(value=False)
        self.interval_low = tk.StringVar(value='15')
        self.interval_high = tk.StringVar(value='25')
        self.freeticket_path = None
        self.freeticket_label = tk.StringVar(value='선택 안 함')
        self.out = tk.StringVar(value=str(DEFAULT_OUT))
        self.site_counts = tk.StringVar()
        self.status = tk.StringVar(value='수집 대기')
        self.count = tk.StringVar(value='0건')
        self.coverage = tk.StringVar(value='0 / 0일 처리')
        self.range_text = tk.StringVar()
        self.locked = []
        self.build()
        for v in (self.start, self.end):
            v.trace_add('write', lambda *_: self.update_range())
        self.update_range()
        root.after(100, self.poll)

    def build(self):
        f = ttk.Frame(self.root, padding=22)
        f.pack(fill='both', expand=True)
        f.columnconfigure(0, weight=1)
        f.rowconfigure(6, weight=1)
        ttk.Label(f, text='마감 이벤트 수집', font=('Helvetica Neue', 25, 'bold')).grid(row=0, column=0, sticky='w')
        ttk.Label(f, text='시작일과 종료일을 포함하여 지정한 기간만 수집합니다.').grid(row=1, column=0, sticky='w', pady=(3,16))
        settings = ttk.LabelFrame(f, text='수집 설정', padding=12)
        settings.grid(row=2, column=0, sticky='ew')
        settings.columnconfigure(1, weight=1)
        for r, (name, var) in enumerate((('시작일', self.start), ('종료일', self.end))):
            ttk.Label(settings, text=name).grid(row=r, column=0, sticky='w', padx=(0,12), pady=4)
            entry = ttk.Entry(settings, textvariable=var, width=16)
            entry.grid(row=r, column=1, sticky='ew', pady=4)
            picker = ttk.Button(settings, text='달력', command=lambda v=var: DatePicker(self.root, v))
            picker.grid(row=r, column=2, padx=(8,0))
            self.locked.extend((entry, picker))
        presets = ttk.Frame(settings)
        presets.grid(row=2, column=1, columnspan=2, sticky='w', pady=(4,6))
        for label, a, b in [('오늘',0,0), ('내일',1,1), ('모레',2,2), ('오늘~모레',0,2)]:
            button = ttk.Button(presets, text=label, command=lambda x=a,y=b: self.preset(x,y))
            button.pack(side='left', padx=(0,4)); self.locked.append(button)
        ttk.Label(settings, textvariable=self.range_text).grid(row=3, column=1, columnspan=2, sticky='w')
        ttk.Label(settings, text='페이지 간격').grid(row=4, column=0, sticky='w', pady=(8,4))
        speed = ttk.Frame(settings); speed.grid(row=4, column=1, columnspan=2, sticky='w', pady=(8,4))
        for value, suffix in ((self.interval_low,'~'), (self.interval_high,'초')):
            entry=ttk.Entry(speed,textvariable=value,width=6)
            entry.pack(side='left');self.locked.append(entry)
            ttk.Label(speed,text=suffix).pack(side='left',padx=6)
        ttk.Label(settings, text='저장 위치').grid(row=5, column=0, sticky='w', pady=5)
        out_entry = ttk.Entry(settings,textvariable=self.out,state='readonly');out_entry.grid(row=5,column=1,sticky='ew')
        browse = ttk.Button(settings,text='변경',command=self.choose_folder);browse.grid(row=5,column=2,padx=(8,0));self.locked.append(browse)
        ttk.Label(settings,text='저장 자료').grid(row=6,column=0,sticky='w',pady=4)
        ttk.Label(settings,textvariable=self.saved_label).grid(row=6,column=1,sticky='w')
        choose=ttk.Button(settings,text='HTML/JSON 선택',command=self.choose_saved);choose.grid(row=6,column=2,sticky='ew');self.locked.append(choose)
        ttk.Label(settings,text='HTML 캡처일').grid(row=7,column=0,sticky='w',pady=4)
        cap=ttk.Entry(settings,textvariable=self.captured_on,width=16);cap.grid(row=7,column=1,sticky='ew');self.locked.append(cap)
        ttk.Label(settings,text='JSON은 자체 캡처일 사용').grid(row=7,column=2,sticky='w')
        ttk.Label(settings,text='복구 파일').grid(row=8,column=0,sticky='w',pady=4)
        ttk.Label(settings,textvariable=self.recovery_label).grid(row=8,column=1,sticky='w')
        recover=ttk.Button(settings,text='SQLite 선택/해제',command=self.choose_recovery);recover.grid(row=8,column=2,sticky='ew');self.locked.append(recover)
        sites_bar=ttk.Frame(settings)
        sites_bar.grid(row=9,column=0,columnspan=3,sticky='ew',pady=(6,0))
        ttk.Label(sites_bar,text='수집 사이트 (실행 시 전체 선택 · 순서대로 수집)').pack(side='left')
        btn_none=ttk.Button(sites_bar,text='전체 해제',width=8,command=lambda:self.set_all_sites(False))
        btn_none.pack(side='right',padx=(4,0));self.locked.append(btn_none)
        btn_all=ttk.Button(sites_bar,text='전체 선택',width=8,command=lambda:self.set_all_sites(True))
        btn_all.pack(side='right');self.locked.append(btn_all)
        ft=ttk.Checkbutton(settings,text='1. 프리티켓 공개 목록 수집 (허용 범위 확인 시)',variable=self.live_freeticket)
        ft.grid(row=10,column=0,columnspan=3,sticky='w');self.locked.append(ft)
        md=ttk.Checkbutton(settings,text='2. 모아득 공개 목록 수집 (프리티켓 다음 · robots.txt 검사)',variable=self.live_moadeuk)
        md.grid(row=11,column=0,columnspan=3,sticky='w');self.locked.append(md)
        live=ttk.Checkbutton(settings,text='3. 슈퍼투데이 자동 수집 (사이트의 명시적 허용 확인 시만)',variable=self.live_suto)
        live.grid(row=12,column=0,columnspan=3,sticky='w');self.locked.append(live)
        extra=ttk.Checkbutton(settings,text='4. 이벤트코리아 자동 수집 (허용 확인 + robots.txt 검사)',variable=self.live_eventskr)
        extra.grid(row=13,column=0,columnspan=3,sticky='w');self.locked.append(extra)
        overview=ttk.Checkbutton(settings,text='정적 전체 탭 추가 (Sheets는 날짜별 탭만 권장)',variable=self.overview)
        overview.grid(row=14,column=0,columnspan=3,sticky='w');self.locked.append(overview)
        ttk.Label(settings,text='프리티켓 우선').grid(row=15,column=0,sticky='w',pady=4)
        ttk.Label(settings,textvariable=self.freeticket_label,width=24).grid(row=15,column=1,sticky='w')
        pick=ttk.Button(settings,text='JSON 선택/해제',command=self.choose_freeticket)
        pick.grid(row=15,column=2,sticky='ew');self.locked.append(pick)
        actions = ttk.Frame(f);actions.grid(row=3,column=0,sticky='ew',pady=(14,10))
        self.start_button = ttk.Button(actions,text='수집 시작',command=self.launch);self.start_button.pack(side='left',ipadx=12,ipady=6)
        self.stop_button = ttk.Button(actions,text='수집 중지',command=self.stop,state='disabled');self.stop_button.pack(side='left',padx=8,ipadx=12,ipady=6)
        ttk.Button(actions,text='결과 폴더 열기',command=self.open_folder).pack(side='right',ipady=6)
        metrics = ttk.Frame(f);metrics.grid(row=4,column=0,sticky='ew')
        ttk.Label(metrics,textvariable=self.status).pack(side='left')
        ttk.Label(metrics,textvariable=self.count,font=('Helvetica Neue',15,'bold')).pack(side='right')
        p = ttk.Frame(f);p.grid(row=5,column=0,sticky='ew',pady=(8,12));p.columnconfigure(0,weight=1)
        self.bar = ttk.Progressbar(p, mode='determinate',maximum=1);self.bar.grid(row=0,column=0,sticky='ew')
        ttk.Label(p,textvariable=self.coverage).grid(row=0,column=1,padx=(10,0))
        logframe = ttk.LabelFrame(f,text='실행 로그',padding=6);logframe.grid(row=6,column=0,sticky='nsew');logframe.rowconfigure(0,weight=1);logframe.columnconfigure(0,weight=1)
        ttk.Label(logframe,textvariable=self.site_counts).grid(row=0,column=0,columnspan=2,sticky='w')
        logframe.rowconfigure(0,weight=0)
        logframe.rowconfigure(1,weight=1)
        self.log = tk.Text(logframe, height=8, wrap='word', state='disabled', borderwidth=0, font=('Menlo',11))
        self.log.grid(row=1,column=0,sticky='nsew')
        scrollbar=ttk.Scrollbar(logframe,orient='vertical',command=self.log.yview);scrollbar.grid(row=1,column=1,sticky='ns');self.log.configure(yscrollcommand=scrollbar.set)
        self.append('준비 완료 · 날짜를 선택하고 수집 시작을 누르세요.')

    def set_all_sites(self, selected):
        for var in (self.live_freeticket, self.live_moadeuk, self.live_suto, self.live_eventskr):
            var.set(selected)

    def preset(self,a,b):
        today=datetime.now(KST).date(); self.start.set((today+timedelta(days=a)).isoformat()); self.end.set((today+timedelta(days=b)).isoformat())

    def update_range(self):
        try:
            n=validate_range(date.fromisoformat(self.start.get()),date.fromisoformat(self.end.get()))
            self.range_text.set(f'총 {n}일 · 양 끝 날짜 포함')
        except ValueError:
            self.range_text.set('유효한 시작일과 종료일을 입력하세요 (YYYY-MM-DD).')

    def choose_freeticket(self):
        if self.freeticket_path:
            self.freeticket_path=None
            self.freeticket_label.set('선택 안 함')
            return
        chosen=filedialog.askopenfilename(parent=self.root,title='프리티켓 MIA 캡처',filetypes=[('JSON','*.json')])
        if chosen:
            self.freeticket_path=Path(chosen)
            self.freeticket_label.set('JSON 선택됨')

    def choose_saved(self):
        self.saved_paths=tuple(Path(p) for p in filedialog.askopenfilenames(parent=self.root,
            title='저장한 공개 이벤트 HTML 또는 MIA JSON',
            filetypes=[('이벤트 자료','*.html *.htm *.json'),('모든 파일','*')]))
        self.saved_label.set(f'{len(self.saved_paths)}개 파일 선택' if self.saved_paths else '저장 자료 없음')

    def choose_recovery(self):
        if self.resume_path:
            self.resume_path=None; self.recovery_label.set('새 배치'); return
        chosen=filedialog.askopenfilename(parent=self.root,title='기존 배치 복구 파일',
            initialdir=str(Path(self.out.get())/'.suto-checkpoints'),filetypes=[('SQLite','*.sqlite3')])
        if chosen:
            import sqlite3
            try:
                with sqlite3.connect(Path(chosen).resolve().as_uri()+'?mode=ro',uri=True) as db:
                    row=db.execute('SELECT start,end FROM batch WHERE id=1').fetchone()
                if not row: raise ValueError('배치 정보 없음')
                validate_range(date.fromisoformat(row[0]),date.fromisoformat(row[1]))
            except (sqlite3.Error,ValueError) as exc:
                messagebox.showerror('복구 파일 확인',str(exc),parent=self.root);return
            self.resume_path=Path(chosen);self.recovery_label.set('복구 · 재수집할 사이트만 체크')
            self.start.set(row[0]);self.end.set(row[1]);self.live_suto.set(False);self.live_eventskr.set(False)
            self.live_freeticket.set(False)
            self.live_moadeuk.set(False)

    def choose_folder(self):
        chosen=filedialog.askdirectory(initialdir=str(Path.home()),parent=self.root)
        if chosen: self.out.set(chosen)

    def open_folder(self):
        try:
            p=Path(self.out.get());p.mkdir(parents=True,exist_ok=True);subprocess.Popen(['open',str(p)])
        except OSError as exc:
            messagebox.showerror('폴더 열기 실패',str(exc),parent=self.root)

    def append(self,msg):
        self.log.configure(state='normal'); self.log.insert('end',f'{datetime.now(KST):%H:%M:%S}  {msg}\n');self.log.see('end'); self.log.configure(state='disabled')

    def set_running(self,yes):
        self.running=yes; self.start_button.configure(state='disabled' if yes else 'normal');self.stop_button.configure(state='normal' if yes else 'disabled')
        for w in self.locked: w.configure(state='disabled' if yes else 'normal')

    def launch(self):
        if self.running: return
        try:
            start=date.fromisoformat(self.start.get());end=date.fromisoformat(self.end.get());total=validate_range(start,end)
            out=Path(self.out.get());out.mkdir(parents=True,exist_ok=True)
            captured=date.fromisoformat(self.captured_on.get())
            saved=self.saved_paths;resume=self.resume_path;live=self.live_suto.get();overview=self.overview.get();extra=self.live_eventskr.get()
            freeticket=self.freeticket_path
            live_ft=self.live_freeticket.get()
            live_md=self.live_moadeuk.get()
            bounds=validate_interval_range(float(self.interval_low.get()),float(self.interval_high.get()))
            if not (saved or freeticket or resume or live or extra or live_ft or live_md): raise ValueError('수집할 사이트, JSON, 저장 자료 또는 복구 파일을 선택하세요.')
            retry = None
            if resume and (live or extra or live_ft or live_md):
                if not messagebox.askyesno('선택 사이트 재수집','이전 파일을 보존하고 체크한 사이트만 새로 수집할까요?',parent=self.root):
                    return
                retry,resume = resume,None
            self.site_counts.set('')
        except (ValueError,OSError) as exc:
            messagebox.showerror('설정 확인',str(exc),parent=self.root);return
        self.stop_event=threading.Event(); self.pacer=GuiPacer(bounds[0],self.stop_event,lambda m:self.events.put(('status',m)),interval_range=bounds)
        stop_event,pacer=self.stop_event,self.pacer
        self.set_running(True);self.bar.configure(maximum=total,value=0);self.coverage.set(f'0 / {total}일 처리');self.count.set('0건');self.status.set('프리티켓 준비' if live_ft else ('모아득 준비' if live_md else ('Chrome 실행 중' if live else ('이벤트코리아 준비' if extra else '저장 자료 읽는 중'))));self.append(f'수집 시작 · {start} ~ {end}')
        def worker():
            try:
                outcome=run_range(start,end,out,pacer,stop=stop_event.is_set,notify=lambda m:self.events.put(('log',m)),progress=lambda a,b,c:self.events.put(('progress',(a,b,c))),saved_paths=saved,freeticket_path=freeticket,captured_on=captured,live_suto=live,resume_path=resume,include_overview=overview,live_eventskr=extra,live_freeticket=live_ft,live_moadeuk=live_md,retry_from=retry,site_progress=lambda counts:self.events.put(("sites",counts)))
                self.events.put(('done',outcome))
            except Exception as exc:
                self.events.put(('error',f'{type(exc).__name__}: {exc}'))
        threading.Thread(target=worker,name='suto-worker',daemon=False).start()

    def stop(self):
        if self.running and self.stop_event:
            self.stop_event.set();self.stop_button.configure(state='disabled');self.status.set('중지 중 · 현재 요청 종료 후 저장');self.append('중지 요청 · 새로운 페이지 요청은 하지 않습니다.')

    def close(self):
        if self.running:
            if messagebox.askyesno('앱 종료','수집을 중지하고 현재 결과를 저장한 뒤 종료할까요?',parent=self.root):
                self.closing=True;self.stop()
        else: self.root.destroy()

    def poll(self):
        try:
            while True:
                event,value=self.events.get_nowait()
                if event=='status':
                    if not self.stop_event.is_set(): self.status.set(value)
                elif event=='log':
                    self.append(value)
                    if not self.stop_event.is_set(): self.status.set(value.split(' | ')[0]+' 수집 중' if '쪽 수집 중' in value else '수집 진행 중')
                elif event=='sites':
                    self.site_counts.set(' · '.join(f'{k} {v:,}건' for k,v in value.items()))
                elif event=='progress':
                    a,b,c=value;self.bar.configure(value=a);self.coverage.set(f'{a} / {b}일 처리');self.count.set(f'{c:,}건')
                elif event in ('done','error'):
                    self.set_running(False);self.pacer=None
                    if event=='error':
                        self.status.set('실행 실패');self.append(value)
                        messagebox.showerror('수집 실패',value,parent=self.root)
                    else:
                        self.status.set('중지 · 결과 저장 완료' if value.stopped else ('수집 완료' if value.complete else '부분 수집 · 결과 확인'))
                        self.count.set(f'{sum(len(r) for r,_ in value.results):,}건')
                        self.append(self.status.get())
                        if value.warnings and not self.closing and not value.stopped:
                            messagebox.showwarning('부분 수집 · 사이트 확인', '\n'.join(value.warnings),parent=self.root)
                    if self.closing: self.root.destroy();return
        except queue.Empty: pass
        self.root.after(100,self.poll)


def main():
    root=tk.Tk();App(root);root.mainloop()

if __name__=='__main__':main()
