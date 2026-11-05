"""旧 _DrawGuardMixin 导入兼容；规则主体位于 domain.inference_rules.draw_guard。"""

from domain.inference_rules import draw_guard as rules


class _DrawGuardMixin:
    _apply_draw_confirmation_guard = staticmethod(rules._apply_draw_confirmation_guard)
    _evaluate_draw_confirmation_guard = staticmethod(rules._evaluate_draw_confirmation_guard)
