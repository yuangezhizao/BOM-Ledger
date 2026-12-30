"""按型号查嘉立创 EDA 的商品搜索接口，得到立创的 C 编号（docs/superpowers/specs/2026-12-24-taobao-orders-design.md §2.4）。

接口没有公开文档：每秒最多请求一次，结果缓存在本机。请求失败时不缓存，下次再查；连续失败 3 次后本次运行不再请求。
"""

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import requests

URL = "https://pro.lceda.cn/api/szlcsc/eda/product/list"
INTERVAL = 1.0
MAX_FAILURES = 3
# 只写 Mozilla/5.0 时接口返回 418（2026-12-25 实测）
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


@dataclass(frozen=True)
class Candidate:
    c_code: str
    model: str
    brand: str
    package: str
    category: str
    name: str


class EdaSearch:
    def __init__(self, cache_path: Path):
        self.cache_path = Path(cache_path)
        self.cache: dict[str, list[dict]] = (
            json.loads(self.cache_path.read_text(encoding="utf-8")) if self.cache_path.exists() else {}
        )
        # 复用连接：每次新建连接要多花一倍以上的时间
        self._session = requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT
        self._last = 0.0
        self._failures = 0

    def __call__(self, word: str) -> list[Candidate] | None:
        """搜索结果；请求失败时返回 None。查不到时接口会返回型号相近的别的料，由调用方比对型号。"""
        if word not in self.cache:
            if self._failures >= MAX_FAILURES:
                return None
            time.sleep(max(0.0, self._last + INTERVAL - time.monotonic()))
            try:
                response = self._session.get(URL, params={"wd": word}, timeout=15)
                response.raise_for_status()
                found = [asdict(c) for c in parse(response.json())]
            except (requests.RequestException, ValueError):
                self._failures += 1
                return None
            finally:
                self._last = time.monotonic()
            self._failures = 0
            self.cache[word] = found
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=0), encoding="utf-8")
        return [Candidate(**item) for item in self.cache[word]]


def parse(payload: dict) -> list[Candidate]:
    candidates = []
    for item in payload.get("result") or []:
        attributes = item.get("attributes") or {}
        if not item.get("product_code"):
            continue
        tags = item.get("tags") if isinstance(item.get("tags"), dict) else {}
        candidates.append(
            Candidate(
                c_code=item["product_code"],
                model=attributes.get("Manufacturer Part") or "",
                brand=attributes.get("Manufacturer") or "",
                package=attributes.get("Supplier Footprint") or "",
                category=(tags.get("child_tag") or {}).get("name_cn") or "",
                name=attributes.get("LCSC Part Name") or "",
            )
        )
    return candidates
