"""Generate the ReqSim reveal-control architecture diagram (light + dark) from one layout.

Follows diagram-design (Architecture type, doc-inline 960x600, reqsim profile).
"""

import sys
from pathlib import Path

OUT = Path(sys.argv[1])

SKINS = {
    "light": dict(
        paper="#f6f4ef",
        ink="#1f2328",
        muted="#5c6067",
        soft="#686c73",
        accent="#1f6f6b",
        accent_tint="rgba(31,111,107,0.08)",
        accent_half="rgba(31,111,107,0.50)",
        backend_fill="#ffffff",
        store_fill="rgba(31,35,40,0.05)",
        input_fill="rgba(92,96,103,0.10)",
        zone_fill="rgba(31,35,40,0.02)",
        zone_mask="#f2f0eb",
        zone_stroke="rgba(31,35,40,0.10)",
        tag_stroke="rgba(31,35,40,0.40)",
        tag_soft="rgba(104,108,115,0.40)",
        rule="rgba(31,35,40,0.12)",
    ),
    "dark": dict(
        paper="#1f2328",
        ink="#f6f4ef",
        muted="#b4b8bf",
        soft="#a0a6ae",
        accent="#5fb8b2",
        accent_tint="rgba(95,184,178,0.12)",
        accent_half="rgba(95,184,178,0.50)",
        backend_fill="#2a2f36",
        store_fill="rgba(246,244,239,0.05)",
        input_fill="rgba(180,184,191,0.10)",
        zone_fill="rgba(246,244,239,0.03)",
        zone_mask="#25292e",
        zone_stroke="rgba(246,244,239,0.10)",
        tag_stroke="rgba(246,244,239,0.40)",
        tag_soft="rgba(160,166,174,0.40)",
        rule="rgba(246,244,239,0.12)",
    ),
}

SANS = "'Geist', 'Noto Sans TC', 'PingFang TC', 'Microsoft JhengHei', sans-serif"
MONO = "'Geist Mono', ui-monospace, monospace"

# --- layout (all on the 4px grid) ---------------------------------------------
W = 216  # node width
H = 64  # node height
COL = [64, 372, 680]
ROW_TOP, ROW_MID, ROW_BOT = 92, 224, 400

NODES = [
    # id, x, y, h, treatment, tag, name, sublabels
    ("A", COL[0], ROW_TOP, H, "input", "INPUT", "訪談者", ["student · agent S1–S3"]),
    ("J", COL[1], ROW_TOP, H, "backend", "LLM", "揭露判斷器", ["RevealJudge"]),
    (
        "S",
        COL[2],
        ROW_TOP,
        H,
        "focal",
        "CODE",
        "已揭露清單（只由程式碼更新）",
        ["InterviewSession"],
    ),
    ("P", COL[2], ROW_MID, H, "backend", "LLM", "人設（利害關係人）", ["PersonaAgent"]),
    ("E", COL[0], ROW_BOT, H, "backend", "LLM", "整理需求清單", ["Extractor · or student"]),
    ("G", COL[1], ROW_BOT, H, "backend", "LLM", "比對隱藏需求", ["Judge"]),
    (
        "M",
        COL[2],
        ROW_BOT,
        72,
        "store",
        "OUT",
        "評估指標",
        ["recall · precision", "recall@k · recall^k · leak"],
    ),
]


def cjk_width(text: str, size: float) -> float:
    """Width budget: wide chars 1em, others 0.60em (sans)."""
    import unicodedata

    w = 0.0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        w += 1.0 if unicodedata.east_asian_width(ch) in ("W", "F") else 0.60
    return w * size


def up4(v: float) -> int:
    return int(-(-v // 4) * 4)


def node_svg(n, c):
    nid, x, y, h, kind, tag, name, subs = n
    fill, stroke, tag_col, tag_stroke = {
        "focal": (c["accent_tint"], c["accent"], c["accent"], c["accent_half"]),
        "backend": (c["backend_fill"], c["ink"], c["ink"], c["tag_stroke"]),
        "store": (c["store_fill"], c["muted"], c["muted"], c["tag_soft"]),
        "input": (c["input_fill"], c["soft"], c["soft"], c["tag_soft"]),
    }[kind]
    tag_w = up4(len(tag) * 0.62 * 7 + len(tag) * 0.08 * 7 + 10)
    cx = x + W // 2
    name_y = y + 34 if len(subs) == 1 else y + 32
    out = [
        f"<!-- Node {nid}: {name} -->",
        f'<rect x="{x}" y="{y}" width="{W}" height="{h}" rx="6" fill="{c["paper"]}"/>',
        f'<rect x="{x}" y="{y}" width="{W}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1"/>',
        f'<rect x="{x + 8}" y="{y + 8}" width="{tag_w}" height="12" rx="2" fill="transparent" '
        f'stroke="{tag_stroke}" stroke-width="0.8"/>',
        f'<text x="{x + 8 + tag_w / 2:g}" y="{y + 17}" fill="{tag_col}" font-size="7" font-family="{MONO}" '
        f'text-anchor="middle" letter-spacing="0.08em">{tag}</text>',
        f'<text x="{cx}" y="{name_y}" fill="{c["ink"]}" font-size="12" font-weight="600" '
        f'font-family="{SANS}" text-anchor="middle">{name}</text>',
    ]
    for i, s in enumerate(subs):
        out.append(
            f'<text x="{cx}" y="{name_y + 16 + i * 12}" fill="{c["muted"]}" font-size="9" '
            f'font-family="{MONO}" text-anchor="middle">{s}</text>'
        )
    return "\n        ".join(out)


def label_svg(text, cx, y_top, color, c, in_zone=True):
    """CJK arrow label: 12px sans 500 on a 16px-tall mask matching its surface."""
    w = up4(cjk_width(text, 12) + 8)
    x = cx - w / 2
    return (
        f'<rect x="{x:g}" y="{y_top}" width="{w}" height="16" rx="2" fill="{c["zone_mask"] if in_zone else c["paper"]}"/>\n        '
        f'<text x="{cx:g}" y="{y_top + 12}" fill="{color}" font-size="12" font-weight="500" '
        f'font-family="{SANS}" text-anchor="middle">{text}</text>'
    )


def build(skin: str) -> str:
    c = SKINS[skin]
    slug = "reveal-control" if skin == "light" else "reveal-control-dark"
    mid = ROW_TOP + H // 2  # 164: top-row centre line
    a_x = COL[0]
    # A bottom edge: two fanned ports at L*k/(N+1) -> 72 and 144
    a_exit, a_enter = a_x + 72, a_x + 144  # 136 (down to E), 208 (return from P)
    p_port_y = ROW_MID + H // 2  # 296
    s_cx = COL[2] + W // 2  # 788
    bot_mid = ROW_BOT + H // 2  # 472

    zones = f"""<!-- Zones (before arrows and nodes) -->
        <rect x="40" y="52" width="880" height="268" rx="8" fill="{c["zone_fill"]}" stroke="{c["zone_stroke"]}" stroke-width="0.8"/>
        <rect x="800" y="56" width="104" height="16" rx="2" fill="{c["zone_mask"]}"/>
        <text x="852" y="68" fill="{c["soft"]}" font-size="12" font-weight="500" font-family="{SANS}" text-anchor="middle">每一題：問答迴圈</text>
        <rect x="40" y="364" width="880" height="128" rx="8" fill="{c["zone_fill"]}" stroke="{c["zone_stroke"]}" stroke-width="0.8"/>
        <rect x="800" y="368" width="104" height="16" rx="2" fill="{c["zone_mask"]}"/>
        <text x="852" y="380" fill="{c["soft"]}" font-size="12" font-weight="500" font-family="{SANS}" text-anchor="middle">訪談結束後：評分</text>"""

    arrows = f"""<!-- Arrows (behind nodes) -->
        <line x1="{a_x + W}" y1="{mid}" x2="{COL[1]}" y2="{mid}" stroke="{c["muted"]}" stroke-width="1.2" marker-end="url(#arrow)"/>
        <line x1="{COL[1] + W}" y1="{mid}" x2="{COL[2]}" y2="{mid}" stroke="{c["muted"]}" stroke-width="1.2" marker-end="url(#arrow)"/>
        <line x1="{s_cx}" y1="{ROW_TOP + H}" x2="{s_cx}" y2="{ROW_MID}" stroke="{c["accent"]}" stroke-width="1.4" marker-end="url(#arrow-accent)"/>
        <path d="M {COL[2]},{p_port_y} H {a_enter + 8} Q {a_enter},{p_port_y} {a_enter},{p_port_y - 8} V {ROW_TOP + H}" fill="none" stroke="{c["muted"]}" stroke-width="1.2" marker-end="url(#arrow)"/>
        <line x1="{a_exit}" y1="{ROW_TOP + H}" x2="{a_exit}" y2="{ROW_BOT}" stroke="{c["muted"]}" stroke-width="1.2" marker-end="url(#arrow)"/>
        <line x1="{a_x + W}" y1="{bot_mid}" x2="{COL[1]}" y2="{bot_mid}" stroke="{c["muted"]}" stroke-width="1.2" marker-end="url(#arrow)"/>
        <line x1="{COL[1] + W}" y1="{bot_mid}" x2="{COL[2]}" y2="{bot_mid}" stroke="{c["muted"]}" stroke-width="1.2" marker-end="url(#arrow)"/>"""

    gap1 = (a_x + W + COL[1]) / 2
    gap2 = (COL[1] + W + COL[2]) / 2
    labels = "\n        ".join(
        [
            "<!-- Arrow labels (masks drawn after arrows, before nodes) -->",
            label_svg("提問", gap1, mid - 8 - 16, c["muted"], c),
            label_svg("觸發的需求", gap2, mid - 8 - 16, c["muted"], c),
            # beside the vertical S->P segment, on its left, 8px gap
            label_svg(
                "只給已揭露的內容",
                s_cx - 8 - up4(cjk_width("只給已揭露的內容", 12) + 8) / 2,
                ROW_TOP + H + 26,
                c["accent"],
                c,
            ),
            label_svg("回答", (a_enter + COL[2]) / 2, p_port_y - 8 - 16, c["muted"], c),
            # beside the vertical A->E segment, on its right, 8px gap
            label_svg(
                "訪談結束",
                a_exit + 8 + up4(cjk_width("訪談結束", 12) + 8) / 2,
                328,
                c["muted"],
                c,
                in_zone=False,
            ),
        ]
    )

    nodes = "\n\n        ".join(node_svg(n, c) for n in NODES)

    ly = 520
    legend = f"""<!-- Legend strip -->
        <line x1="40" y1="{ly - 12}" x2="920" y2="{ly - 12}" stroke="{c["rule"]}" stroke-width="0.8"/>
        <rect x="40" y="{ly}" width="14" height="10" rx="2" fill="{c["accent_tint"]}" stroke="{c["accent"]}" stroke-width="1"/>
        <text x="60" y="{ly + 10}" fill="{c["muted"]}" font-size="12" font-weight="500" font-family="{SANS}">程式碼控制</text>
        <rect x="160" y="{ly}" width="14" height="10" rx="2" fill="{c["backend_fill"]}" stroke="{c["ink"]}" stroke-width="1"/>
        <text x="180" y="{ly + 10}" fill="{c["muted"]}" font-size="12" font-weight="500" font-family="{SANS}">LLM 元件</text>
        <rect x="276" y="{ly}" width="14" height="10" rx="2" fill="{c["input_fill"]}" stroke="{c["soft"]}" stroke-width="1"/>
        <text x="296" y="{ly + 10}" fill="{c["muted"]}" font-size="12" font-weight="500" font-family="{SANS}">訪談者</text>
        <rect x="368" y="{ly}" width="14" height="10" rx="2" fill="{c["store_fill"]}" stroke="{c["muted"]}" stroke-width="1"/>
        <text x="388" y="{ly + 10}" fill="{c["muted"]}" font-size="12" font-weight="500" font-family="{SANS}">輸出</text>
        <line x1="456" y1="{ly + 5}" x2="484" y2="{ly + 5}" stroke="{c["accent"]}" stroke-width="1.4" marker-end="url(#arrow-accent)"/>
        <text x="492" y="{ly + 10}" fill="{c["muted"]}" font-size="12" font-weight="500" font-family="{SANS}">人設唯一的需求來源</text>"""

    title = "揭露控制寫在程式碼裡"
    desc = (
        "ReqSim 的架構：每一題由揭露判斷器決定觸發哪些需求，只有程式碼能更新已揭露清單，"
        "人設只看得到清單中的內容；訪談結束後整理需求、比對隱藏需求並計算指標。"
    )
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>ReqSim · {title}</title>
  <link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500;600&family=Noto+Serif:ital@0;1&family=Noto+Sans+TC:wght@400;500;600&family=Noto+Serif+TC:wght@400&display=swap" rel="stylesheet">
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    :root {{
      --color-paper:   {c["paper"]};
      --color-ink:     {c["ink"]};
      --color-muted:   {c["muted"]};
      --color-accent:  {c["accent"]};
      --font-sans:     {SANS};
      --font-serif:    'Instrument Serif', 'Noto Serif', 'Noto Serif TC', serif;
      --font-mono:     {MONO};
    }}
    body {{
      font-family: var(--font-sans);
      background: var(--color-paper);
      color: var(--color-ink);
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 3rem 2rem;
    }}
    .frame {{ max-width: 1200px; width: 100%; }}
    .diagram-container {{ width: 100%; overflow-x: auto; }}
    .eyebrow {{
      font-family: var(--font-mono);
      font-size: 0.66rem;
      font-weight: 500;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      color: var(--color-muted);
      margin-bottom: 0.5rem;
    }}
    h1 {{
      font-family: var(--font-serif);
      font-size: clamp(1.5rem, 2.4vw + 0.75rem, 2rem);
      font-weight: 400;
      letter-spacing: -0.02em;
      line-height: 1.15;
      color: var(--color-ink);
      margin-bottom: 1.5rem;
    }}
    svg {{ width: 100%; min-width: 960px; display: block; }}
    @media print {{
      .diagram-container {{ overflow-x: visible; }}
      svg {{ min-width: 0; }}
    }}
  </style>
</head>
<body>
  <div class="frame">
    <p class="eyebrow">Architecture · ReqSim</p>
    <h1>{title}</h1>
    <div class="diagram-container">
      <svg viewBox="0 0 960 600" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="{slug}-title {slug}-desc">
        <title id="{slug}-title">ReqSim：{title}</title>
        <desc id="{slug}-desc">{desc}</desc>
        <defs>
          <marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{c["muted"]}"/></marker>
          <marker id="arrow-accent" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{c["accent"]}"/></marker>
        </defs>

        <rect width="100%" height="100%" fill="{c["paper"]}"/>

        {zones}

        {arrows}

        {labels}

        {nodes}

        {legend}
      </svg>
    </div>
  </div>
</body>
</html>
"""


OUT.mkdir(parents=True, exist_ok=True)
for skin, name in (("light", "reveal-control.html"), ("dark", "reveal-control-dark.html")):
    (OUT / name).write_text(build(skin), encoding="utf-8")
    print(OUT / name)
