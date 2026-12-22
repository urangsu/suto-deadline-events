"""Offline consistency check for an exported SUTO workbook and matching TXT."""
import argparse
import csv
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from openpyxl import load_workbook

from auto_deadline import HEADERS
from multisource import kind_of


def verify(path):
    path = Path(path)
    with path.with_suffix(".txt").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter="\t")
        if next(reader, None) != HEADERS:
            raise ValueError("TXT 헤더 불일치")
        expected = list(reader)
    book = load_workbook(path)
    try:
        def read(sheet):
            if [c.value for c in sheet[1]] != HEADERS:
                raise ValueError(f"{sheet.title}: 13열 헤더 불일치")
            rows = []
            for cells in sheet.iter_rows(min_row=2):
                row = [str(c.value) if c.value is not None else "" for c in cells]
                for index in (5, 6):
                    cell = cells[index]
                    if cell.hyperlink:
                        row[index] = cell.hyperlink.target
                    if row[index] and (not cell.hyperlink or urlsplit(row[index]).scheme not in ("http","https")):
                        raise ValueError(f"{sheet.title} {cell.coordinate}: 링크 손상")
                if row[5] and kind_of(row[5]) == "aggregate":
                    raise ValueError(f"{sheet.title} {cells[5].coordinate}: F열에 수집처 주소")
                rows.append(row)
            return rows

        rows = []
        coverage = {}
        for day, status, count, *_ in book["수합 현황"].iter_rows(min_row=2, values_only=True):
            date.fromisoformat(day)
            if day in coverage:
                raise ValueError(f"{day}: 날짜 중복")
            coverage[day] = status
            batch = read(book[day])
            if len(batch) != count or any(row[0] != day for row in batch):
                raise ValueError(f"{day}: 날짜 또는 수합 건수 불일치")
            rows.extend(batch)
        if rows != expected:
            raise ValueError("날짜별 엑셀 행과 TXT 불일치")
        if "전체" in book and read(book["전체"]) != rows:
            raise ValueError("전체 탭과 날짜별 탭 불일치")
        return len(rows), sum(bool(r[5]) for r in rows), Counter(
            urlsplit(r[6]).hostname or "없음" for r in rows), coverage
    finally:
        book.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xlsx", type=Path)
    total, direct, hosts, coverage = verify(parser.parse_args().xlsx)
    print(f"파일 일치: {total}행 · F열 직접 링크 {direct}건 · G열 {dict(hosts)}")
    for day, status in coverage.items():
        print(day, status)
