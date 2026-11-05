"""旧 _UpsetMixin 导入兼容；规则主体位于 domain.inference_rules.upset。"""

from domain.inference_rules import upset as rules


class _UpsetMixin:
    _apply_euro_upset_similarity_adjustment = staticmethod(rules._apply_euro_upset_similarity_adjustment)
    _apply_laliga_home_pump_trap_adjustment = staticmethod(rules._apply_laliga_home_pump_trap_adjustment)
    _qualify_laliga_home_pump_trap_flip = staticmethod(rules._qualify_laliga_home_pump_trap_flip)
    _parse_handicap_value = staticmethod(rules._parse_handicap_value)
    _build_preliminary_upset_potential = rules._build_preliminary_upset_potential
    _build_serie_a_upset_knowledge_retry_gate = staticmethod(rules._build_serie_a_upset_knowledge_retry_gate)
