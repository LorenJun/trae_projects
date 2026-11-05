"""页面外壳与冻结预测截图卡片；无 CLI 或采集入口。"""
from __future__ import annotations
import html
import re
from datetime import datetime
from result_manager import LEAGUE_NAMES

WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

def build_page(
    *,
    page_title: str,
    h1_html: str,
    sub_html: str,
    meta_note_html: str,
    extra_banner_html: str,
    cards_html: str,
    footer_html: str,
) -> str:
    """通用暗色卡片页外壳（世界杯 / 五大联赛共用），仅注入标题/说明/横幅/卡片/页脚。"""
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{page_title}</title>
<style>
  :root {{
    --bg: #0A0E1A; --card: rgba(22,28,44,0.72); --card-strong: rgba(36,44,68,0.85); --line: rgba(120,140,190,0.16);
    --text: #D9DEEC; --muted: #8089A3; --title: #E8C887; --accent: #6E8BFF;
    --home: #4FD1B5; --draw: #E0B45C; --away: #F08CA8;
    --bar-text: #0A0E1A; --shadow: rgba(0,0,0,0.45);
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html {{ background: #0A0E1A; min-height: 100%; }}
  body {{
    background:
      radial-gradient(1200px 600px at 15% -10%, rgba(110,139,255,0.14) 0%, transparent 55%),
      radial-gradient(1000px 500px at 100% 0%, rgba(232,200,135,0.10) 0%, transparent 50%),
      linear-gradient(170deg, #090C16 0%, #0D1222 45%, #0A0F1C 100%);
    background-color: #0A0E1A; color: var(--text);
    font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
    padding: 36px 16px; line-height: 1.5; -webkit-font-smoothing: antialiased;
  }}
  header {{ text-align: center; margin-bottom: 28px; }}
  header h1 {{
    font-size: 26px; font-weight: 800; letter-spacing: .5px;
    background: linear-gradient(92deg, #F4DBA0 0%, #E8C887 35%, #C9A24F 100%);
    -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent;
  }}
  header .sub {{ color: var(--muted); font-size: 13px; margin-top: 8px; letter-spacing: .2px; }}
  .meta-note {{ max-width: 880px; margin: 0 auto 24px; color: var(--muted); font-size: 12px; text-align: center; line-height: 1.7; }}
  .legend-banner {{
    max-width: 880px; margin: 0 auto 28px; padding: 16px 20px;
    background: linear-gradient(160deg, rgba(28,35,56,0.72) 0%, rgba(18,23,38,0.72) 100%);
    border: 1px solid var(--line); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
    border-radius: 18px; font-size: 12.5px; color: var(--text); line-height: 1.75;
    box-shadow: 0 10px 34px var(--shadow);
  }}
  .legend-banner b {{ color: var(--title); }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 24px; max-width: 880px; margin: 0 auto; }}
  .card {{
    position: relative; background: var(--card); border: 1px solid var(--line);
    border-radius: 18px; padding: 22px 20px 18px;
    backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
    box-shadow: 0 14px 40px var(--shadow), inset 0 1px 0 rgba(255,255,255,0.05);
    transition: transform .25s ease, box-shadow .25s ease, border-color .25s ease;
  }}
  .card::before {{
    content: ""; position: absolute; inset: 0; border-radius: 18px; padding: 1px;
    background: linear-gradient(140deg, rgba(232,200,135,0.4), rgba(110,139,255,0.12) 40%, transparent 70%);
    -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
    -webkit-mask-composite: xor; mask-composite: exclude; pointer-events: none; opacity: .5;
  }}
  .card:hover {{ transform: translateY(-4px); border-color: rgba(232,200,135,0.35); box-shadow: 0 20px 52px rgba(0,0,0,0.55); }}
  .matchup {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 4px; }}
  .matchup .team {{ font-size: 17px; font-weight: 700; color: var(--text); }}
  .matchup .vs {{ color: var(--muted); font-size: 12px; }}
  .time {{ color: var(--muted); font-size: 12px; margin-bottom: 14px; }}
  .result-banner {{
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    background: linear-gradient(135deg, rgba(232,200,135,0.16) 0%, rgba(110,139,255,0.10) 100%);
    border: 1px solid rgba(232,200,135,0.26); border-radius: 12px;
    padding: 9px 12px; margin-bottom: 12px;
  }}
  .result-banner .r-score {{ font-size: 15px; font-weight: 800; color: var(--title); }}
  .result-banner .r-total {{ margin-left: auto; font-size: 11.5px; color: var(--muted); }}
  .r-tag {{ font-size: 11.5px; font-weight: 700; padding: 2px 9px; border-radius: 10px; }}
  .r-hit {{ background: rgba(79,209,181,.18); color: var(--home); }}
  .r-miss {{ background: rgba(240,140,168,.20); color: var(--away); }}
  .r-push {{ background: rgba(128,137,163,.18); color: var(--muted); }}
  .verdict {{ display: inline-block; font-size: 13px; font-weight: 700; padding: 4px 14px; border-radius: 16px; margin-bottom: 12px; }}
  .v-home {{ background: rgba(79,209,181,.16); color: var(--home); }}
  .v-draw {{ background: rgba(224,180,92,.18); color: var(--draw); }}
  .v-away {{ background: rgba(240,140,168,.16); color: var(--away); }}
  .bar {{ display: flex; height: 26px; border-radius: 10px; overflow: hidden; font-size: 11px; font-weight: 700; color: var(--bar-text); margin-bottom: 4px; box-shadow: inset 0 0 0 1px rgba(255,255,255,0.04); }}
  .b-home {{ background: linear-gradient(180deg, #5FE0C4 0%, #3FB89E 100%); display: flex; align-items: center; justify-content: center; color: #07271F; }}
  .b-draw {{ background: linear-gradient(180deg, #ECC66E 0%, #C99B45 100%); display: flex; align-items: center; justify-content: center; color: #2A1E04; }}
  .b-away {{ background: linear-gradient(180deg, #F49BB4 0%, #D96E8E 100%); display: flex; align-items: center; justify-content: center; color: #2E0C18; }}
  .prob-legend {{ display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); margin-bottom: 14px; }}
  .total-row {{ font-size: 12.5px; color: var(--text); margin-bottom: 10px; }}
  .total-row b {{ color: var(--title); }}
  .scores-row {{ display: flex; gap: 8px; margin-bottom: 12px; }}
  .chip {{ flex: 1; text-align: center; background: rgba(110,139,255,0.07); border: 1px solid var(--line); border-radius: 12px; padding: 8px 4px; }}
  .chip b {{ display: block; font-size: 15px; color: var(--title); }}
  .chip i {{ font-style: normal; color: var(--muted); font-size: 11px; }}
  .lean-row {{ display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-size: 11px; color: var(--muted); margin: -4px 0 12px; }}
  .lean-row .lean-tag {{ color: var(--title); background: rgba(232,200,135,0.14); border: 1px solid rgba(232,200,135,0.28); border-radius: 8px; padding: 1px 7px; font-weight: 700; }}
  .lean-row .lean-body {{ color: var(--text); font-variant-numeric: tabular-nums; }}
  .lean-row .lean-note {{ color: var(--muted); }}
  .ou-row {{ font-size: 12px; color: var(--muted); margin-bottom: 12px; }}
  .ou-row b {{ color: var(--text); }}
  .odds-box {{
    background: rgba(12,16,28,0.5); border: 1px solid var(--line);
    border-radius: 12px; padding: 12px 14px; margin-bottom: 12px; font-size: 11.5px;
  }}
  .odds-box .obx-title {{ font-size: 11px; color: var(--title); font-weight: 700; margin-bottom: 7px; letter-spacing: .3px; }}
  .odds-box .obx-title span {{ color: var(--muted); font-weight: 400; }}
  .odds-line {{ display: flex; justify-content: space-between; gap: 8px; padding: 3px 0; color: var(--muted); }}
  .odds-line .k {{ color: var(--muted); flex: 0 0 38px; }}
  .odds-line .v {{ color: var(--text); text-align: right; flex: 1; font-variant-numeric: tabular-nums; }}
  .odds-line .v b {{ color: var(--title); }}
  .odds-line .v em {{ font-style: normal; color: var(--muted); }}
  .inst-box, .lineup-box, .ref-box {{
    background: linear-gradient(135deg, rgba(232,200,135,0.10) 0%, rgba(110,139,255,0.07) 100%);
    border: 1px solid rgba(232,200,135,0.22); border-radius: 12px;
    padding: 11px 14px; margin-bottom: 12px; font-size: 11.5px;
  }}
  .inst-title {{ font-size: 11px; color: var(--title); font-weight: 700; margin-bottom: 7px; letter-spacing: .3px; }}
  .inst-title span {{ color: var(--muted); font-weight: 400; }}
  .inst-line {{ display: flex; gap: 8px; padding: 3px 0; align-items: baseline; }}
  .inst-line .inst-k {{ color: var(--muted); flex: 0 0 42px; }}
  .inst-line .inst-v {{ color: var(--text); flex: 1; line-height: 1.5; }}
  .inst-ok {{ color: var(--home); font-weight: 700; margin-left: 4px; }}
  .inst-diff {{ color: var(--away); font-weight: 700; margin-left: 4px; }}
  .lineup-title {{ font-size: 11px; color: var(--title); font-weight: 700; margin-bottom: 7px; letter-spacing: .3px; }}
  .lineup-title span {{ color: var(--muted); font-weight: 400; }}
  .lineup-meta {{ color: var(--muted); margin-bottom: 8px; line-height: 1.5; }}
  .lineup-cols {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
  .lineup-cols b {{ display: block; margin-bottom: 5px; }}
  .lineup-cols span {{ display: block; color: var(--text); line-height: 1.55; }}
  .lineup-cols em {{ color: var(--muted); font-style: normal; margin-left: 4px; }}
  .ref-box {{ background: linear-gradient(135deg, rgba(110,139,255,0.10) 0%, rgba(28,35,56,0.34) 100%); }}
  .ref-title {{ font-size: 11px; color: var(--title); font-weight: 700; margin-bottom: 7px; letter-spacing: .3px; }}
  .ref-title span {{ color: var(--muted); font-weight: 400; }}
  .ref-line {{ color: var(--text); line-height: 1.55; padding: 3px 0; }}
  .ref-line b {{ color: var(--title); }}
  .ref-foot {{ margin-top: 6px; color: var(--muted); font-size: 11px; line-height: 1.45; }}
  .tri-verdict {{
    font-size: 12px; color: var(--text); line-height: 1.55;
    border-radius: 12px; padding: 10px 12px; margin: 6px 0 2px;
  }}
  .tri-diverge {{ background: rgba(240,140,168,.12); border-left: 3px solid var(--away); }}
  .tri-aligned {{ background: rgba(79,209,181,.12); border-left: 3px solid var(--home); }}
  .tri-mixed {{ background: rgba(128,137,163,.12); border-left: 3px solid var(--muted); }}
  .tri-verdict .tag {{ font-weight: 700; }}
  .tri-diverge .tag {{ color: var(--away); }}
  .tri-aligned .tag {{ color: var(--home); }}
  .tri-mixed .tag {{ color: var(--muted); }}
  .upset-row {{ font-size: 12px; margin: 8px 0 2px; padding: 9px 12px; border-radius: 12px; }}
  .upset-high {{ background: rgba(240,140,168,.16); border-left: 3px solid var(--away); color: var(--text); }}
  .upset-high b {{ color: var(--away); }}
  .upset-mid {{ background: rgba(224,180,92,.16); border-left: 3px solid var(--draw); color: var(--text); }}
  .upset-mid b {{ color: var(--draw); }}
  footer {{ text-align: center; color: var(--muted); font-size: 12px; margin-top: 36px; }}
</style>
</head>
<body>
  <header>
    <h1>{h1_html}</h1>
    <div class="sub">{sub_html}</div>
  </header>
  <p class="meta-note">
    {meta_note_html}
  </p>

{extra_banner_html}

  <div class="legend-banner">
    <b>三轴综合研判说明</b>：把「方向支持率 + 大小球支持率 + 庄家操盘手法」三轴融合为一句研判，<b>仅诊断、不修改预测方向</b>。
    <span style="color:var(--away)">背离</span>＝方向与进球/操盘自相矛盾（如强主胜却判小球，需警惕）；
    <span style="color:var(--home)">共振</span>＝三轴一致看好同一方；
    <span style="color:var(--muted)">部分一致</span>＝无明显矛盾、信号偏弱。
    <br><b>临场报价质检层</b>：热门赔率漂移与亚值/凯利同向只表示报价共振；成交量与可信投注分布缺失时，资金热度为 UNKNOWN。<span style="color:var(--muted)">孤证</span>＝单家欧赔待核验。
  </div>

  <div class="grid">

{cards_html}

  </div>

  <footer>
    {footer_html}
  </footer>
</body>
</html>
"""


def render_html(league: str, date: str, cards: list[str]) -> str:
    league_name = LEAGUE_NAMES.get(league, league)
    dt = datetime.strptime(date, "%Y-%m-%d")
    weekday = WEEKDAY_CN[dt.weekday()]
    today = datetime.now().strftime("%Y-%m-%d")
    n = len(cards)
    cards_html = "\n\n".join(cards)
    return build_page(
        page_title=f"{league_name} {date} 预测",
        h1_html=f"{league_name} · 预测比分",
        sub_html=f"{date}（{weekday}）· 共 {n} 场 · 数据源：澳客实时盘口 + DomainPredictor 正式预测链",
        meta_note_html=(
            "胜平负为综合概率；比分仅在存在绝对概率审计时附百分比。模型进球均值 λ 与独立 xG 分开理解；\n"
            "    结论以市场盘口与模型综合为准，仅供研究参考、非投注建议。"
        ),
        extra_banner_html="",
        cards_html=cards_html,
        footer_html=(
            f"排版日期 {today}（预测生成与盘口采集时间见各场，不代表重新刷新）· europe_leagues 正式预测链 · "
            "三轴综合研判 + 临场资金质检层（仅诊断、不改方向）· 仅供研究参考，非投注建议"
        ),
    )


def render_delivery_card(d: dict, idx: int, total: int, *, base_dir=None) -> str:
    """Frozen prediction detail for the screenshot accompanying the short card."""
    from feishu_enhanced_cards import FeishuEnhancedCardBuilder
    from feishu_prediction_layout import detailed_match_elements

    parts = []
    for element in detailed_match_elements(d, idx, total, FeishuEnhancedCardBuilder, base_dir=base_dir):
        if element.get("tag") != "div":
            continue
        text = html.escape(element["text"]["content"])
        text = re.sub(r"\*\*(.*?)\*\*", r"<strong>\1</strong>", text)
        parts.append(f'<p style="font-size:15px;line-height:1.7;margin:12px 0;overflow-wrap:anywhere">{text.replace(chr(10), "<br>")}</p>')
    return '<div class="card">' + "\n".join(parts) + "</div>"


