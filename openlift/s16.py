"""Optional measured-distribution reconstruction. Original files stay with the authors."""

import hashlib
import io
import random
import xml.etree.ElementTree as ET
from functools import lru_cache
from urllib.request import urlopen
from zipfile import ZipFile

from .traffic import validate

REV = "1297f2509b554994b77f12ca68a7f8a336fcc063"
URL = f"https://raw.githubusercontent.com/jerome-neo/LiftSim/{REV}/back-end/src/data/"
FILES = {
    "Source-Destination.xlsx": "8c41c7cdaba02625d7e40cf2f12633ab58bb12ade308bfc593c130264c3ab7df",
    "Traffic Counts.xlsx": "5c77d0cc54dfd623a3a72ad3c2176258ee869431576f22b1e1622c60c317ad99",
}


@lru_cache(maxsize=2)
def source(filename):
    try:
        with urlopen(URL + filename.replace(" ", "%20"), timeout=15) as h:
            raw = h.read(100000)
    except OSError as e:
        raise ValueError(
            "无法连接 GitHub 数据源。可从源仓库获取两份工作簿后用 s16 命令离线转换。"
        ) from e
    return checked(filename, raw)


def checked(name, raw):
    if hashlib.sha256(raw).hexdigest() != FILES[name]:
        raise ValueError("S16 文件校验失败，请核对 README 中固定的数据版本")
    return raw


def sheet(raw, i):
    # A narrowly scoped reader for the pinned public workbooks, not a general XLSX parser.
    with ZipFile(io.BytesIO(raw)) as f:
        data = ET.fromstring(f.read(f"xl/worksheets/sheet{i}.xml"))
        return [
            tuple(float(c.findtext("{*}v")) for c in row.findall("{*}c")[:3])
            for row in data.findall(".//{*}row")[1:]
        ]


def rebuild(b, seed=25, directory=None):
    if b.floors < 9:
        raise ValueError("S16 需要至少 9 层，建议 3 梯 9 层")
    if b.capacity < 75:
        raise ValueError("S16 的假定体重为 75 kg")

    def read(name):
        return checked(name, (directory / name).read_bytes()) if directory else source(name)

    od, counts = (read(k) for k in FILES)
    intervals = sheet(counts, 1)
    rnd = random.Random(seed)
    rows = []
    # Workbook order: off-peak, morning, afternoon and evening.
    slots = [2, 3, 1, 4]
    if len(intervals) != 36:
        raise ValueError("S16 时间段数量异常")
    for slot, index in enumerate(slots):
        dist = [(int(a), int(d), int(w)) for a, d, w in sheet(od, index) if a != d and w > 0]
        for count, start, end in intervals[slot * 9 : slot * 9 + 9]:
            seconds = round((start - intervals[0][1]) * 86400)
            span = round((end - start) * 86400)
            if span != 300:
                raise ValueError("S16 时段长度异常")
            # Draw OD from the matching survey period weighted by observed passengers.
            for a, d, _ in rnd.choices(dist, weights=[r[2] for r in dist], k=int(count)):
                rows.append((seconds + rnd.random() * span, a, d, 75))
    return (
        validate(b, rows),
        f"NUS S16 实测分布重建 / 种子 {seed}，36 个五分钟窗口，缺测时段未补客，时刻和起终层配对为模拟，每人按 75 kg。",
    )
