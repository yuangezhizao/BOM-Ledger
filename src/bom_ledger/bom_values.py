"""核对设计料的编号与值对不对得上（docs/superpowers/specs/2026-12-28-bom-import-design.md §2.2、§3.3）。

设计者复制元件后常常只改显示的值，编号还是原来那颗料的；找零件、算缺料都靠编号，所以先核对再用。
"""

import re
from collections.abc import Sequence

_PREFIXES = {"p": -12, "n": -9, "u": -6, "m": -3, "": 0, "k": 3, "M": 6}
_SPELLINGS = str.maketrans({"\u03bc": "u", "\u00b5": "u", "\u03a9": "R", "\u2126": "R", "K": "k"})
_SPACED = re.compile(r"(?<=\d) +(?=[pnumkM]?[FHR])")
_EDGE, _END = r"(?<![A-Za-z0-9.])", r"(?![A-Za-z0-9])"
_WITH_UNIT = re.compile(rf"{_EDGE}(\d+(?:\.\d+)?)([pnumkM]?)([FHR]){_END}")
_NO_UNIT = re.compile(rf"{_EDGE}(\d+(?:\.\d+)?)([pnukM]){_END}")
_INNER = re.compile(rf"{_EDGE}(\d+)([RkM])(\d+){_END}")
_CODE = re.compile(r"\d{3}")


def values(text: str) -> set[tuple[str, str]]:
    """文字中的阻值、容值、感值，如 4.7k 是 (R, 4.7e+3)；读不出来时为空。"""
    text = _SPACED.sub("", text.translate(_SPELLINGS))
    found = {(unit, number, prefix) for number, prefix, unit in _WITH_UNIT.findall(text)}
    found |= {("R" if prefix in "kM" else "F", number, prefix) for number, prefix in _NO_UNIT.findall(text)}
    found |= {("R", f"{whole}.{part}", prefix.replace("R", "")) for whole, prefix, part in _INNER.findall(text)}
    return {(unit, f"{float(f'{number}e{_PREFIXES[prefix]}'):.6g}") for unit, number, prefix in found}


def doubts(rows: Sequence[tuple[str, str, str]]) -> list[str]:
    """rows 是各行的（编号, 值, 编号对应的商品描述），返回各行编号可疑的理由，没有问题的为空。

    有描述的直接对照；没有描述的，看同一个编号有没有用在不同的值上，有就都不可信，分不出哪一行是对的。
    """
    single = [found if len(found := values(text)) == 1 else set() for _, text, _ in rows]
    result = [""] * len(rows)
    unproven: dict[str, list[int]] = {}
    for index, ((code, _, description), mine) in enumerate(zip(rows, single, strict=True)):
        units = {unit for unit, _ in mine}
        real = {value for value in values(description) if value[0] in units}
        if not real:
            unproven.setdefault(code, []).append(index)
        elif not mine & real:
            result[index] = f"编号 {code} 的描述是「{description[:40]}」"
    for code, group in unproven.items():
        texts = [rows[index][1] for index in group]
        known = {frozenset(single[index]) for index in group} - {frozenset()}
        # 104 这样的写法读不出单位，只在互相之间比较
        if len(known or {text for text in texts if _CODE.fullmatch(text)}) > 1:
            for index in group:
                result[index] = f"编号 {code} 同时用在 {'、'.join(dict.fromkeys(texts))} 上"
    return result
