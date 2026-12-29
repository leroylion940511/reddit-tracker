"""正文引用標記（`[S1]`、`[S1, S2]`）的唯一解析規則：排版轉連結與放行前檢查共用。"""

from __future__ import annotations

import re

# 單一編號接受 [1] 與 [S1]；多個來源寫在同一個括號時第一個要有 S（避免把 [0, 1] 這類區間當成引用）。
CITATION = re.compile(r"\[(?:S?\d+|S\d+(?:\s*[,，、;；]\s*S?\d+)+)\]")


def numbers_in(marker: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", marker)]


def out_of_range(version, n_sources: int) -> list[int]:
    """正文與「為什麼重要」裡超出來源清單的 `[Sn]` 編號。

    只認有 S 的標記，`[2026]` 這類方括號數字不算引用。抓得到超出範圍，抓不到編號錯位；
    錯位靠退稿時改用 `checks.version_evidence` 避免。
    """
    found = set()
    for text in (version.body, version.why_it_matters):
        for match in CITATION.finditer(text or ""):
            if "S" in match.group(0):
                found |= {n for n in numbers_in(match.group(0)) if not 1 <= n <= n_sources}
    return sorted(found)
