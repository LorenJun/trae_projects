#!/usr/bin/env python3
"""
飞书精美卡片消息发送器
用于发送足球预测结果的交互式卡片消息
"""

import json
import os
import requests
from typing import Dict, List, Optional, Any


class FeishuCardBuilder:
    """飞书卡片构建器 - 创建精美的预测结果卡片"""
    
    # 颜色配置
    COLORS = {
        'primary': '#3370FF',      # 主色调 - 蓝色
        'success': '#00B42A',      # 成功 - 绿色
        'warning': '#FF7D00',      # 警告 - 橙色
        'danger': '#F53F3F',       # 危险 - 红色
        'info': '#165DFF',         # 信息 - 深蓝
        'purple': '#722ED1',       # 紫色
        'cyan': '#14C9C9',         # 青色
        'gold': '#F7BA1E',         # 金色
        'gray': '#86909C',         # 灰色
        'light_bg': '#F2F3F5',     # 浅灰背景
        'dark_text': '#1D2129',    # 深色文字
        'medium_text': '#4E5969',  # 中等文字
        'light_text': '#86909C',   # 浅色文字
    }
    
    # 爆冷等级颜色
    UPSET_COLORS = {
        '极低': '#00B42A',   # 🟢
        '低': '#7AD91B',     # 🟢
        '中': '#FF7D00',     # 🟠
        '高': '#F53F3F',     # 🔴
        '极高': '#F53F3F',   # 🔴
    }
    
    @classmethod
    def build_prediction_card(cls, 
                              match_date: str,
                              league_name: str,
                              matches: List[Dict[str, Any]], *, base_dir=None) -> Dict:
        """
        构建预测结果卡片
        
        Args:
            match_date: 比赛日期
            league_name: 联赛名称
            matches: 比赛列表，每项包含预测详情
        """
        from feishu_enhanced_cards import FeishuEnhancedCardBuilder
        return FeishuEnhancedCardBuilder.build_enhanced_prediction_card(
            match_date, league_name, matches, base_dir=base_dir)
    
    @classmethod
    def _build_match_section(cls, match: Dict, idx: int, *, base_dir=None) -> List[Dict]:
        """构建单场比赛的卡片内容"""
        from domain.publication import delivery_prediction
        match = delivery_prediction(match, base_dir=base_dir, channel="feishu_card")
        from feishu_prediction_layout import compact_match_elements
        return compact_match_elements(match, idx, 1)
    
    @classmethod
    def build_simple_text_card(cls, title: str, content: str, 
                               subtitle: str = "", 
                               template: str = "blue") -> Dict:
        """构建简单文本卡片"""
        elements = [{
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": content
            },
            "padding": "12px 0"
        }]
        
        if subtitle:
            elements.append({
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": f"*{subtitle}*"
                },
                "padding": "4px 0 0 0"
            })
        
        return {
            "config": {
                "wide_screen_mode": True
            },
            "header": {
                "title": {
                    "tag": "plain_text",
                    "content": title
                },
                "template": template
            },
            "elements": elements
        }


class FeishuCardSender:
    """飞书卡片消息发送器"""
    
    def __init__(self, webhook_url: Optional[str] = None):
        """
        初始化发送器
        
        Args:
            webhook_url: 飞书机器人Webhook地址，如果不提供则从环境变量读取
        """
        self.webhook_url = webhook_url or os.environ.get('FEISHU_WEBHOOK_URL')
        if not self.webhook_url:
            raise ValueError("请提供webhook_url或设置FEISHU_WEBHOOK_URL环境变量")
    
    def send_card(self, card_content: Dict) -> bool:
        """
        发送卡片消息
        
        Args:
            card_content: 卡片内容字典
            
        Returns:
            是否发送成功
        """
        payload = {
            "msg_type": "interactive",
            "card": card_content
        }
        
        try:
            response = requests.post(
                self.webhook_url,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=30
            )
            response.raise_for_status()
            result = response.json()
            
            if result.get('code') == 0:
                print(f"✅ 卡片消息发送成功")
                return True
            else:
                print(f"❌ 发送失败: {result.get('msg', '未知错误')}")
                return False
                
        except requests.exceptions.RequestException as e:
            print(f"❌ 请求异常: {e}")
            return False
        except Exception as e:
            print(f"❌ 发送异常: {e}")
            return False
    
    def send_prediction_report(self, 
                               match_date: str,
                               league_name: str,
                               matches: List[Dict[str, Any]]) -> bool:
        """
        发送预测报告卡片
        
        Args:
            match_date: 比赛日期
            league_name: 联赛名称
            matches: 比赛预测列表
        """
        from domain.external_delivery import send_aggregate_card
        from pathlib import Path
        return send_aggregate_card(Path(__file__).resolve().parent, self.webhook_url,
                                  [{"result": match} for match in matches],
                                  metadata={"layout": "standard", "match_date": match_date,
                                            "league_name": league_name})
    
    def send_text_message(self, title: str, content: str, 
                          subtitle: str = "",
                          template: str = "blue") -> bool:
        """发送简单文本卡片"""
        card = FeishuCardBuilder.build_simple_text_card(title, content, subtitle, template)
        return self.send_card(card)


# 便捷函数
def send_prediction_to_feishu(matches_data: List[Dict], 
                               match_date: str = "2026-05-13",
                               league_name: str = "西甲",
                               webhook_url: Optional[str] = None) -> bool:
    """
    便捷函数：发送预测结果到飞书
    
    Args:
        matches_data: 预测结果数据列表
        match_date: 比赛日期
        league_name: 联赛名称
        webhook_url: 飞书Webhook地址
    """
    sender = FeishuCardSender(webhook_url)
    return sender.send_prediction_report(match_date, league_name, matches_data)


# 示例用法
if __name__ == "__main__":
    import os
    
    # 示例数据
    sample_matches = [
        {
            "match_id": "1302903",
            "home_team": "塞尔塔",
            "away_team": "莱万特",
            "prediction": "主胜",
            "confidence": 0.3825,
            "all_probabilities": {"主胜": 0.3825, "平局": 0.3371, "客胜": 0.2804},
            "expected_goals": {"home": 1.50, "away": 0.86, "total": 2.36},
            "top_scores": [["1-0", 0.148], ["2-0", 0.111], ["2-1", 0.091]],
            "over_under": {"line": 2.75, "under": 0.6063, "over": 0.3937},
            "upset_potential": {"level": "低", "index": 26.0, "factors": ["历史同向反打(6次)", "相似赔率反向结果偏多(80%)"]},
            "market_snapshot": {
                "欧赔": {"final": {"home": 1.80, "draw": 3.71, "away": 4.11}},
                "亚值": {"final": {"handicap_text": "半球", "home_water": 2.01, "away_water": 2.09}}
            }
        },
        {
            "match_id": "1302902",
            "home_team": "皇家贝蒂斯",
            "away_team": "埃尔切",
            "prediction": "主胜",
            "confidence": 0.3899,
            "all_probabilities": {"主胜": 0.3899, "平局": 0.3504, "客胜": 0.2597},
            "expected_goals": {"home": 1.72, "away": 0.85, "total": 2.56},
            "top_scores": [["1-0", 0.139], ["2-0", 0.119], ["2-1", 0.096]],
            "over_under": {"line": 3.0, "under": 0.6866, "over": 0.3134},
            "upset_potential": {"level": "低", "index": 26.0, "factors": ["历史同向反打(6次)", "相似赔率反向结果偏多(80%)"]},
            "market_snapshot": {
                "欧赔": {"final": {"home": 1.59, "draw": 4.18, "away": 5.12}},
                "亚值": {"final": {"handicap_text": "一球", "home_water": 2.02, "away_water": 1.90}}
            }
        },
        {
            "match_id": "1302907",
            "home_team": "奥萨苏纳",
            "away_team": "马德里竞技",
            "prediction": "主胜",
            "confidence": 0.3571,
            "all_probabilities": {"主胜": 0.3571, "平局": 0.3504, "客胜": 0.2924},
            "expected_goals": {"home": 1.19, "away": 1.06, "total": 2.25},
            "top_scores": [["1-1", 0.126], ["1-0", 0.132], ["0-1", 0.116]],
            "over_under": {"line": 2.5, "under": 0.6027, "over": 0.3973},
            "upset_potential": {"level": "低", "index": 26.0, "factors": ["历史同向反打(6次)", "相似赔率反向结果偏多(80%)"]},
            "market_snapshot": {
                "欧赔": {"final": {"home": 2.52, "draw": 3.43, "away": 2.63}},
                "亚值": {"final": {"handicap_text": "平手", "home_water": 1.92, "away_water": 2.01}}
            }
        }
    ]
    
    # 发送测试
    webhook = os.environ.get('FEISHU_WEBHOOK_URL')
    if webhook:
        sender = FeishuCardSender(webhook)
        success = sender.send_prediction_report("2026-05-13", "西甲", sample_matches)
        print(f"发送结果: {'成功' if success else '失败'}")
    else:
        # 打印卡片JSON供测试
        card = FeishuCardBuilder.build_prediction_card("2026-05-13", "西甲", sample_matches)
        print(json.dumps(card, ensure_ascii=False, indent=2))
