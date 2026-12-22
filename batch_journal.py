"""Short-lived, local checkpoint journal; no long-term event identity."""
from dataclasses import asdict
from datetime import date
from pathlib import Path
import json
import sqlite3

from multisource import Record, Candidate, from_suto

class BatchJournal:
    def __init__(self,path,start,end,resume=False):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if resume and not self.path.is_file():
            raise FileNotFoundError(self.path)
        if not resume and self.path.exists():
            raise FileExistsError(self.path)
        self.db=sqlite3.connect(self.path)
        try:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS batch (id INTEGER PRIMARY KEY CHECK(id=1), start TEXT, end TEXT);
                CREATE TABLE IF NOT EXISTS page (day TEXT, page INTEGER, payload TEXT, PRIMARY KEY(day,page));
                CREATE TABLE IF NOT EXISTS imported (path TEXT PRIMARY KEY, payload TEXT);
            """)
            expected=(start.isoformat(),end.isoformat())
            row=self.db.execute("SELECT start,end FROM batch WHERE id=1").fetchone()
            if row is None:
                if resume: raise ValueError("체크포인트 배치 정보 없음")
                with self.db: self.db.execute("INSERT INTO batch VALUES (1,?,?)",expected)
            elif row!=expected:
                raise ValueError(f"체크포인트 날짜 불일치: {row[0]} ~ {row[1]}")
        except Exception:
            self.db.close()
            raise

    @classmethod
    def snapshot(cls, path, start, end):
        # Never modify the previous batch during a selective refresh.
        db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            if db.execute("SELECT start,end FROM batch WHERE id=1").fetchone() != (start.isoformat(),end.isoformat()):
                raise ValueError("체크포인트 날짜 불일치")
            return cls._read(db)
        finally:
            db.close()

    def record_page(self,day,page,rows):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO page VALUES (?,?,?)",
                            (day.isoformat(),page,json.dumps(rows,ensure_ascii=False)))

    def record_import(self,path,records):
        self.record_observations(str(Path(path).resolve()), records)

    def record_observations(self,key,records):
        payload=[]
        for r in records:
            item=asdict(r)
            item["due"]=r.due.isoformat()
            payload.append(item)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO imported VALUES (?,?)",
                            (key,json.dumps(payload,ensure_ascii=False)))

    def recover(self):
        # Recovery is a historical snapshot, not current coverage. Do not
        # automatically repeat blocked requests or skip uncertain live pages.
        return self._read(self.db)

    @staticmethod
    def _read(db):
        rows={}
        for day,payload in db.execute("SELECT day,payload FROM page ORDER BY day,page"):
            for key,row in json.loads(payload).items():
                rows[(day,key)]=row
        records=[from_suto(row) for row in rows.values()]
        for (payload,) in db.execute("SELECT payload FROM imported ORDER BY rowid"):
            for item in json.loads(payload):
                item["due"]=date.fromisoformat(item["due"])
                item["candidates"]=tuple(Candidate(**c) for c in item["candidates"])
                item["tracking"]=tuple(item["tracking"])
                records.append(Record(**item))
        return records

    def close(self):
        self.db.close()

    def __enter__(self): return self
    def __exit__(self,*args): self.close()
