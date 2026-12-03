"""因子目录兼容已下线策略的历史关联。"""

from types import SimpleNamespace

from app import main


def test_catalog_ignores_retired_strategy_and_missing_factor(monkeypatch):
    factor = SimpleNamespace(
        factor_id="observed", factor_name="观察因子", category="趋势",
        output_type="event", meaning="观察", chart_visible=True,
    )
    relations = [
        SimpleNamespace(strategy_id=strategy, factor_id=factor_id, role="trigger", display_order=0)
        for strategy, factor_id in [
            ("retired", "observed"), ("active", "missing"), ("active", "observed"),
        ]
    ]

    class FakeSession:
        def __enter__(self):
            self.results = iter([[factor], relations])
            return self

        def __exit__(self, *args):
            return False

        def scalars(self, statement):
            return next(self.results)

    monkeypatch.setattr(main, "Session", FakeSession)
    monkeypatch.setattr(main, "STRATEGIES", {"active": {"name": "当前策略", "description": "说明"}})
    result = main.factor_catalog()
    assert result["factors"][0]["strategies"] == ["active"]
    assert result["strategies"][0]["factors"] == [
        {"factor_id": "observed", "role": "trigger", "display_order": 0},
    ]
