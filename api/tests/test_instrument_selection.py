from app.instrument_selection import select_top_broad_based


def test_selects_top_three_per_category_and_keeps_holdings():
    profiles = [
        {"instrument_code": f"00000{i}", "category_primary": "宽基"}
        for i in range(1, 6)
    ] + [{"instrument_code": "000006", "category_primary": "行业"}]
    volumes = {
        f"00000{i}": [("2026-12-01", i * 10)] for i in range(1, 7)
    }
    result = select_top_broad_based(
        profiles,
        volumes,
        {f"00000{i}": "大盘宽基" for i in range(1, 6)},
        {"000005"},
    )
    assert result == {"000003", "000004", "000005"}
