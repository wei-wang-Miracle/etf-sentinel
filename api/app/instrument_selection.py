"""按目录分类和本地成交量筛选研究标的。"""

from collections import defaultdict
from statistics import fmean


def is_broad_based(profile: dict) -> bool:
    """判断目录分类是否明确包含宽基。"""
    text = " ".join(
        str(profile.get(key) or "")
        for key in ("category_primary", "category_tag", "tracking_index_name")
    )
    return "宽基" in text


def select_top_broad_based(
    profiles: list[dict],
    volume_by_code: dict[str, list[tuple[object, object]]],
    category_by_code: dict[str, str],
    held_codes: set[str],
    limit: int = 3,
) -> set[str]:
    """按现有研究分类取近30个交易日平均成交量前三并并入持仓。"""
    groups: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for profile in profiles:
        code = profile["instrument_code"]
        if not is_broad_based(profile) or code not in category_by_code:
            continue
        rows = volume_by_code.get(code, [])[-30:]
        volumes = [float(volume) for _, volume in rows if volume is not None and float(volume) >= 0]
        if not volumes:
            continue
        groups[category_by_code[code]].append((code, fmean(volumes)))

    selected = set(held_codes)
    for rows in groups.values():
        rows.sort(key=lambda item: (-item[1], item[0]))
        selected.update(code for code, _ in rows[:limit])
    return selected
