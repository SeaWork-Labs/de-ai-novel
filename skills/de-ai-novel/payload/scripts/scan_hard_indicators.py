#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scan_hard_indicators.py — 去 AI 味硬指标扫描器（算法工程师专家配套 · 融合版 v3.1）

融合来源：2026-09-04 一次性基线——作者 AI味九类清单/硬指标 grep（LobsterAI novel-deai-expert
谱系）+ 项目扫描器启发式（scan_chapter.py：引号豁免/否定收尾⑧族/排比叠词/画面优先/章末钩子词表/画面感指标）。
此后本脚本在 WorkBuddy 侧独立演进，教训沉淀经 user_rules.json 增补。

定位机器命中点，判定交给专家/作者（语境豁免：引号内对白、独立独白、作者明示豁免）。

用法:
    python scan_hard_indicators.py <file.txt|file.md>          # 扫文件
    python scan_hard_indicators.py --text "正文…"               # 直接扫文本
    python scan_hard_indicators.py <file> --out report.txt      # 输出到文件

自定义规则反哺:
    同目录 user_rules.json:
        { "rules": [ { "name": "规则名", "pattern": "正则", "level": "block|warn|info", "note": "教训说明" } ] }
    每次运行自动合并内置规则 + user_rules.json。
    纯 Python3，无第三方依赖。
"""

import argparse
import json
import math
import os
import re
import sys

# ---------------- 内置硬指标规则 ----------------
# level: block=硬违规须处理  warn=需语境判定  info=提醒人工复核

BUILTIN_RULES = [
    # 1. 破折号
    {"name": "双破折号(--X--)", "pattern": r"——[^——\n]{1,40}——",
     "level": "block", "note": "双破折号必改；对话打断/结巴可豁免"},
    # 2. 否定式无画面句（作者全族）
    {"name": "不像…", "pattern": r"不像", "level": "block",
     "note": "改写为普通比较或直接陈述"},
    {"name": "从来不是…", "pattern": r"从来不是", "level": "block",
     "note": "改普通否定（神话不是童话）"},
    {"name": "否定对比 不是X是Y", "pattern": r"不是[^。\n]{1,20}是",
     "level": "block", "note": "直接说肯定面或拆两句"},
    {"name": "先否定再肯定 哪里是…分明是", "pattern": r"哪里是[^。\n]{1,20}分明是",
     "level": "block", "note": "A反问+陈述 / B短句拆分 / C直接陈述+转折"},
    {"name": "与其说…不如说", "pattern": r"与其说[^。\n]{1,20}不如说",
     "level": "block", "note": "同上，按 A/B/C 改写"},
    {"name": "不只是/不仅仅", "pattern": r"不只是|不仅仅",
     "level": "block", "note": "改'除了X还有Y'或并成一句"},
    {"name": "对比否定三连 不再是…也不是", "pattern": r"不再是[^。\n]{1,20}也不是[^。\n]{1,30}它是",
     "level": "block", "note": "'不再是…也不是…它是…'复发句式，改直接陈述"},
    # 3. 定性/绕弯
    # 注：被/很/发 不在内置逐行规则内——它们走"叙述层(引号外)专用扫描"(scan_narrative_layer)，
    #     引号内对白天然豁免。
    {"name": "仿佛/似乎/像是 绕弯比喻", "pattern": r"仿佛|似乎|像是",
     "level": "warn", "note": "删比喻词直转陈述，或保留1处真比喻"},
    # 4. 特征20 族（作者裁决禁项）
    {"name": "身体信号模板(20①)", "pattern": r"指尖发白|指节收紧|手心出汗",
     "level": "block", "note": "AI高频模板，改眼神/喉线/肩线/全身动作"},
    {"name": "极致夸张参照(20⑦)", "pattern": r"比自己的名字还|比亲妈还|比命还[^\s，。]{1,4}|比天还",
     "level": "block", "note": "'比X还Y'型；替换物须是事实/动作/画面，不许另一修辞顶上"},
    {"name": "生化书面夸张(20/27)", "pattern": r"得不像话|得没边|得离谱",
     "level": "block", "note": "评价性夸张无画面，改行话+具体现象"},
    {"name": "抽象比喻词 焊死/锁死(20⑨)", "pattern": r"焊死的|锁死的|像有人故意",
     "level": "warn", "note": "抽象概念词+多余比喻，改具体说法"},
    {"name": "声音定性(九类7)", "pattern": r"声音(低下去|压低了|沉下去)", "level": "warn",
     "note": "改气声/语速/停顿量化"},
    {"name": "物态身世补语(20⑪)", "pattern": r"洗得泛白|旧得发黄|磨得发亮|洗得发白",
     "level": "block", "note": "X得Y被动状态公式贴标签；改主角视角动作/旁观者反应"},
    # 4.5 特征28/C20（2026-09-04 作者裁决 P4）：结构候选启发式，仅 WARN 定位；判据正本见 style-layer 特征28
    {"name": "物品介绍句式/重心错位(特征28/C20)", "pattern": r"是[^，。！？\n]{2,20}的，[^，。！？\n]{0,16}最[^，。！？\n]{1,5}的一(?:件|个|只|台|条|身|双|份|样|张|把)",
     "level": "warn", "note": "结构候选非定论：'物＋是＋X的，…最…的一…'=动作性定语被压成补充+平淡属性占句末。同句式可正例(句末情绪占尾重如'怕受潮'则豁免)。人工判：这句在介绍物品还是在演人？改法见 style-layer-27 特征28"},
    # 5. 频控
    {"name": "时间调度词", "pattern": r"第一周|第二周|本周|下周|上周|这周",
     "level": "block", "note": "正文叙述层禁时间调度词，跳脱沉浸"},
    {"name": "最X的 堆叠", "pattern": r"最[^\s，。！？；、\n]{1,3}的", "level": "warn",
     "note": "每段最多1处"},
    # 6. 叠词节拍句式（一X一X[地/的]Y）
    {"name": "叠词节拍(一X一X)", "pattern": r"一([\u4e00-\u9fa5])一\1(?:地|的)?[\u4e00-\u9fa5]{0,3}",
     "level": "info", "note": "一行一行地滚/一圈一圈地转；单章复用须审视"},
]

# 需要计数报告的词
COUNT_PATTERNS = [
    {"name": "破折号 ——（含半角--变体）", "pattern": r"——|--"},
    {"name": "感叹号 !", "pattern": r"！"},
    {"name": "省略号 …", "pattern": r"…|\.\.\."},
]

# 章末升华腔提醒词
END_SUSPECT_WORDS = ["也许", "或许", "这就是", "原来", "终于明白", "命运", "意义", "答案", "其实", "如此而已"]
END_SUSPECT_RANGE = 180  # 只看末尾 N 字符

# 章末钩子信号词（正词表：末3行含其一 → 判定可能有钩子；无 → 提示人工确认）
HOOK_WORDS = ["明天", "后天", "柜子", "查", "还没", "没查清", "不知道", "？", "等", "钥匙",
              "消息", "忽然", "顿住", "装着什么", "到底", "谁", "为什么", "钥匙", "门"]

# 画面感指标词表（统计用，非拦截）
SENSE_WORDS = ["看见", "看到", "余光", "视线", "目光", "听见", "听到", "声音", "闻到", "气味",
               "香味", "触到", "指尖", "掌心", "尝到", "味道", "嗡", "响", "亮", "暗"]
LABEL_WORDS = ["带着冷意", "眼里闪过", "意味深长", "语气里带着", "恰到好处", "很得体", "笑得很",
               "心里清楚", "暗自庆幸", "心头一紧", "鼻子一酸", "心里一沉"]
ABS_WORDS = ["紧张", "压抑", "凝重", "冷意", "暖意", "敌意", "嘲讽", "不屑", "意味深长", "空气都"]

# 行首引号闭合后同句尾随的说话人/动作词（画面优先检测）
DIALOGUE_TAIL_VERBS = re.compile(
    r"(说|道|问|应|答|开口|接话|凑|抬|看|指|点|摇头|点头|笑|哼|咬|喝|放|收|递|顿|停|转|走|坐|站|靠|"
    r"敲|瞥|盯|伸|摸|攥|打了个|眯|挠|推|嗤|撇嘴|嘀咕|皱眉|瞪|啧|咂|抿|挑|探|缩|搓|拍|叹|扫|瞟|"
    r"咧嘴|耸肩|招手|摆手|挥手|抬头|低头|回身|转身|伸手|插嘴|接话|来了兴致|来了兴趣|来了精神|"
    r"挂断|抄起|抓起|端起|嘬|啃|剥|咳嗽|叹气)")

# 引号内文本（用于叙述层豁免扫描）：中文引号 或 英文双引号/单引号
QUOTE_RE = re.compile(r'“[^”]*”|“[^”]*$|“[^”]*|"[^"]*"|\'[^\']*\'')

# ── 第三层：统计信号（2026-09-04 吸收自 LobsterAI ai-shenbu v1.3）──────────
MIN_SAMPLE = 200          # 低于此字数不计算统计信号
MIN_SENTS = 5             # 低于此句数不计算
# ── v3.1（2026-09-05 第 10 轮）：阈值按 2 组 AI + 2 组人类样本实测重标定 ──
# 旧阈值来自 B 侧推导值，实测形同虚设（AI 样本也远超阈值），本次按实测替换。
# CV = 句长标准差/均值。实测（本脚本口径）：AI 0.551/0.565，人类 0.674/0.684 → 旧 0.25 无效。
# 分离区间 (0.565, 0.674)，中点 0.62；取 0.60 偏下 = 优先降低误报（不冤枉人类）。
STAT_CV_AI = 0.60         # CV < 0.60 → 警戒（越低越"句句等长"）
# Burstiness 采用标准公式 (σ-μ)/(σ+μ)，值域 [-1,1]，越接近 -1 越平板。
# 实测：AI -0.290/-0.278，人类 -0.195/-0.187 → 旧 -0.50 无效。分离区间 (-0.278, -0.195)。
STAT_BURST_AI = -0.25     # burst < -0.25 → 警戒
# TTR（全文直算）退出判定：同一文本 2 千字 0.781 → 5 万字 0.411，随长度单调下降，
# 与"是不是 AI"无关，只反映长度 → 降级为参考值输出，不再进 flags。
STAT_TTR_AI = 0.50        # 【已停用判定】仅保留兼容；改用下方 STTR-sd
# 替代判据 = 千字窗口 2-gram TTR 的**标准差**（STTR-sd）：AI 用词密度过于均匀 → sd 更小。
# 实测：AI 0.028/0.024，人类 0.035/0.039。与文本长度、文体均无关（人类两样本几乎重合）。
# 分离区间 (0.028, 0.035)；取 0.030。**仅 4 样本标定，样本增加后须重校准**。
# 四项回归（2026-09-05）：AI 两样本 3/3 全触发，人类两样本 0 项 → 零重叠。
STAT_STTR_WINDOW = 1000   # STTR 分块窗口（字）
STAT_STTR_SD_AI = 0.030   # STTR-sd < 0.030 → 警戒
STAT_STTR_MIN_BLOCKS = 2  # 少于此块数不计算（即需 ≥2000 字）


def load_user_rules(base_dir):
    """加载同目录 user_rules.json 的自定义规则。"""
    path = os.path.join(base_dir, "user_rules.json")
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        rules = data.get("rules", [])
        for r in rules:
            r.setdefault("level", "block")
            r.setdefault("note", "自定义教训规则")
        return rules
    except Exception as e:
        print(f"[!] user_rules.json 解析失败（已忽略）: {e}", file=sys.stderr)
        return []


def strip_quotes(text):
    """剔除引号内容（对白豁免），仅留叙述层。"""
    return QUOTE_RE.sub("", text)


def scan_text(text, rules):
    """逐行跑内置+自定义规则。返回 [(line_no, snippet, rule_name, level, note), ...]"""
    hits = []
    lines = text.split("\n")
    for i, line in enumerate(lines, 1):
        for rule in rules:
            try:
                for m in re.finditer(rule["pattern"], line):
                    start = max(0, m.start() - 12)
                    end = min(len(line), m.end() + 12)
                    snippet = line[start:end].replace("\t", " ")
                    hits.append((i, snippet, rule["name"], rule["level"], rule["note"]))
            except re.error as e:
                print(f"[!] 规则正则错误 {rule.get('name')}: {e}", file=sys.stderr)
    return hits


def scan_narrative_layer(text):
    """叙述层(引号外)专用检：被/很 + 否定收尾族（⑧）+ 发字计数。返回 [(snippet, name, level, note), ...]"""
    out = strip_quotes(text)
    hits = []
    # '发' 字仅计数（作者 scan_chapter 口径：报数字由人看），不逐条展开
    n_fa = len(re.findall(r"发", out))
    checks = [
        (r"很[^\s，。！？；、\n]{1,3}", "正文(引号外) 很X 定性", "warn", "情绪定性词；独立独白段可豁免"),
        (r"被[^\s，。！？；、\n]{1,6}", "正文(引号外) 被 字句", "warn", "被动句判定"),
        (r"没[有再]?(?:说|问|开口|出声|接话|答话|解释|多想)[^，。！？\n]{0,4}",
         "否定收尾族(20⑧) 没+言语动作", "block", "叙述里'没+言语动作'收尾无画面=禁；改正面动作(移开目光/停住/转身走)"),
        (r"等不到下文|没有回头|没把后半句说出来", "否定收尾族(20⑧)", "block", "同上，改正面动作"),
    ]
    for pat, name, level, note in checks:
        try:
            for m in re.finditer(pat, out):
                start = max(0, m.start() - 10)
                end = min(len(out), m.end() + 10)
                hits.append((out[start:end].replace("\n", " "), name, level, note))
        except re.error:
            pass
    return hits, n_fa


def scan_triads_and_rhythm(text):
    """排比/节奏检测：句号排比三连、逗号三连、叠词（已在内置规则）。返回 [(snippet, name, level, note)]"""
    hits = []
    # 句号短句排比：连续 3 个短句（模式A）
    for m in re.finditer(r"((?:[^。！？\n]{2,10}。){3,})", text):
        hits.append((m.group(0)[:60], "疑似句号排比(≥3短句)", "warn",
                     "三连同构排比=AI味；长短句交错打散"))
        break
    # 逗号三连：A，B，C，D
    for m in re.finditer(r"((?:[^，。！？\n]{2,10}，){3}[^，。！？\n]{2,10})", text):
        hits.append((m.group(0)[:60], "疑似逗号三连", "warn",
                     "规则三连/排比堆叠；破成短长句或删一项"))
        break
    return hits


def scan_dialogue_tail(text):
    """画面优先检查（特征18/九类1）：行首引号闭合后同句带说话人/动作尾 → 需动作前置或换行两拍。"""
    dq = re.compile(r'^[“"][^”"]+[”"](.+)$')
    hits = []
    for ln in text.split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        m = dq.match(ln)
        if not m:
            continue
        tail = m.group(1).strip()
        # 排除叙述引用（"贤侄"两个字 之类）
        if tail.startswith("两个字") or tail.startswith("三个字"):
            continue
        if DIALOGUE_TAIL_VERBS.search(tail):
            hits.append(ln[:50])
    return hits


def scan_golden_ending(text):
    """段末金句/工整对仗：段末 'X，Y。' 结构（启发式，供人工复核）。"""
    hits = []
    for m in re.finditer(r"([^。！？\n]{4,20}，[^。！？\n]{4,20}。)$", text, re.M):
        hits.append(m.group(0)[:50])
        if len(hits) >= 3:
            break
    return hits


def count_stats(text):
    total_chars = len(re.sub(r"\s", "", text))
    stats = []
    for cp in COUNT_PATTERNS:
        n = len(re.findall(cp["pattern"], text))
        stats.append((cp["name"], n))
    dash_n = stats[0][1]
    per_k = round(dash_n * 1000 / total_chars, 1) if total_chars else 0
    return total_chars, stats, per_k


def sense_stats(text):
    """画面感指标统计（参考，非拦截）。"""
    out = strip_quotes(text)
    chars = len(re.sub(r"\s", "", out)) or 1
    n_sense = sum(out.count(w) for w in SENSE_WORDS)
    n_label = sum(out.count(w) for w in LABEL_WORDS)
    n_abs = sum(out.count(w) for w in ABS_WORDS)
    return n_sense, round(n_sense * 1000 / chars, 1), n_label, n_abs


def end_hook_check(text):
    """章末双检：①升华腔词 ②钩子信号词。"""
    tail_chars = text[-END_SUSPECT_RANGE:] if len(text) > END_SUSPECT_RANGE else text
    tail_clean = re.sub(r"\s", "", tail_chars)
    last3 = text.strip().split("\n")[-3:]
    tail3 = "".join(last3)
    found_lift = [w for w in END_SUSPECT_WORDS if w in tail_clean]
    has_hook = any(w in tail3 for w in HOOK_WORDS)
    return found_lift, has_hook, tail_clean[-60:]


def sttr_signals(text, window=STAT_STTR_WINDOW):
    """千字窗口 2-gram TTR（STTR）的均值与标准差。
    STTR 本身与长度、文体无关（人类样本 ≈0.78）；**标准差**才是判据：
    AI 用词密度过于均匀 → sd 更小。返回 (sd, mean, n_blocks)，样本不足返回 (None, None, n)。
    """
    clean = re.sub(r"\s", "", text)
    if len(clean) < window * STAT_STTR_MIN_BLOCKS:
        return None, None, len(clean) // window
    vals = []
    for i in range(0, len(clean) - window + 1, window):
        chunk = clean[i:i + window]
        grams = [chunk[j:j + 2] for j in range(len(chunk) - 1)]
        if grams:
            vals.append(len(set(grams)) / len(grams))
    if len(vals) < STAT_STTR_MIN_BLOCKS:
        return None, None, len(vals)
    mu = sum(vals) / len(vals)
    sd = math.sqrt(sum((v - mu) ** 2 for v in vals) / len(vals))
    return sd, mu, len(vals)


def statistical_signals(text):
    """第三层统计信号（辅助非判决，≥2 项异常才标记，不进 block/warn 计数）。
    CV = 句长标准差/均值（越低越工整=AI腔）；Burstiness = (σ-μ)/(σ+μ)；
    STTR-sd = 千字窗口 2-gram TTR 的标准差（越低越均匀=AI腔）；
    TTR（全文直算）仅作长度参考，不参与判定。
    样本不足（<MIN_SAMPLE 字 或 <MIN_SENTS 句）返回 None。
    """
    clean = re.sub(r"\s", "", text)
    if len(clean) < MIN_SAMPLE:
        return None
    sents = [s for s in re.split(r"[。！？；!?;]+", text)
             if len(re.sub(r"\s", "", s)) >= 2]
    if len(sents) < MIN_SENTS:
        return None
    lens = [len(re.sub(r"\s", "", s)) for s in sents]
    mu = sum(lens) / len(lens)
    if mu == 0:
        return None
    sigma = math.sqrt(sum((x - mu) ** 2 for x in lens) / len(lens))
    cv = sigma / mu
    burst = (sigma - mu) / (sigma + mu) if (sigma + mu) else 0.0
    grams = [clean[i:i + 2] for i in range(len(clean) - 1)]
    ttr = len(set(grams)) / len(grams) if grams else 0.0
    sttr_sd, sttr_mean, n_blocks = sttr_signals(clean)
    flags = []
    if cv < STAT_CV_AI:
        flags.append("CV偏低(句长过于均匀)")
    if burst < STAT_BURST_AI:
        flags.append("Burstiness偏低(节奏平板)")
    if sttr_sd is not None and sttr_sd < STAT_STTR_SD_AI:
        flags.append("STTR-sd偏低(用词密度过于均匀)")
    # 注：TTR 全文直算已退出判定（随长度单调下降，详见常量区说明），仅输出供长度参考
    return {"chars": len(clean), "n_sents": len(sents),
            "cv": round(cv, 3), "burst": round(burst, 3), "ttr": round(ttr, 3),
            "sttr_sd": None if sttr_sd is None else round(sttr_sd, 3),
            "sttr_mean": None if sttr_mean is None else round(sttr_mean, 3),
            "n_blocks": n_blocks,
            "flags": flags}


def main():
    ap = argparse.ArgumentParser(description="去 AI 味硬指标扫描器（融合版 v3）")
    ap.add_argument("file", nargs="?", default=None, help="要扫描的 .txt/.md 文件")
    ap.add_argument("--text", default=None, help="直接传入要扫描的文本")
    ap.add_argument("--out", default=None, help="结果输出到文件")
    args = ap.parse_args()

    if args.file and args.text:
        print("错误：file 与 --text 只能二选一", file=sys.stderr)
        sys.exit(1)
    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            text = f.read()
        src_name = args.file
    elif args.text:
        text = args.text
        src_name = "--text 输入"
    else:
        ap.print_help()
        sys.exit(1)

    base_dir = os.path.dirname(os.path.abspath(__file__))
    rules = BUILTIN_RULES + load_user_rules(base_dir)

    hits = scan_text(text, rules)                       # 逐行：内置+自定义
    nar_hits, n_fa = scan_narrative_layer(text)         # 叙述层(引号外)专用
    triads = scan_triads_and_rhythm(text)
    dq_hits = scan_dialogue_tail(text)
    gold = scan_golden_ending(text)
    total_chars, stats, per_k = count_stats(text)
    n_sense, sense_per_k, n_label, n_abs = sense_stats(text)
    end_words, has_hook, end_tail = end_hook_check(text)
    sig = statistical_signals(text)

    lines = []
    lines.append("=" * 64)
    lines.append(f"去 AI 味硬指标扫描报告（融合版 v3）｜来源: {src_name}")
    lines.append(f"正文总字符（去空白）: {total_chars}")
    lines.append("=" * 64)

    # 计数统计 + 画面感指标
    lines.append("\n【1. 计数统计】")
    for name, n in stats:
        lines.append(f"  {name}: {n} 处")
    lines.append(f"  破折号密度: {per_k} 处/千字  (目标 ≤3 处/千字)")
    lines.append(f"  叙述层(引号外) '发' 字: {n_fa} 处（仅计数，人工看是否 AI 搭配如'发出一声'）")
    lines.append(f"  画面感指标: 感官触点≈{n_sense} ({sense_per_k}/千字, 目标≥4/千字) | "
                 f"情绪标签词 {n_label} | 抽象词 {n_abs}")

    # 命中清单按 level 分组
    lines.append("\n【2. 命中清单（逐条判定，勿只报数字）】")
    all_hits = [(h[0], h[1], h[2], h[3], h[4], False) for h in hits] + \
               [(0, h[0], h[1], h[2], h[3], True) for h in nar_hits] + \
               [(0, h[0], h[1], h[2], h[3], False) for h in triads]
    order = {"block": 0, "warn": 1, "info": 2}
    all_hits.sort(key=lambda h: (order.get(h[3], 9), h[0]))
    block_n = sum(1 for h in all_hits if h[3] == "block")
    warn_n = sum(1 for h in all_hits if h[3] == "warn")
    info_n = sum(1 for h in all_hits if h[3] == "info")
    lines.append(f"  block(硬违规)={block_n}  warn(需判定)={warn_n}  info(提醒)={info_n}")
    if not all_hits:
        lines.append("  （无命中）")
    for ln, snip, name, level, note, is_narr in all_hits:
        if ln:
            where = f"第{ln}行"
        elif is_narr:
            where = "正文叙述层(引号外)"
        else:
            where = "全文启发式"
        lines.append(f"\n  [{level.upper()}] {where} 命中「{name}」")
        lines.append(f"    原文: …{snip}…")
        lines.append(f"    处置: {note}")

    # 特殊启发式
    lines.append("\n【3. 特殊启发式】")
    if dq_hits:
        lines.append(f"  ⚠ 画面优先(特征18/九类1): 对白在前、动作/说话人在后同句 {len(dq_hits)} 处 "
                     f"(需动作前置或换行两拍): {dq_hits[:4]}")
    else:
        lines.append("  ✓ 未检出三明治对白（对白在前动作在后同句）")
    if gold:
        lines.append(f"  ⚠ 疑似段末对仗/金句 {len(gold)} 处（人工复核）: {gold[:3]}")
    else:
        lines.append("  ✓ 未检出段末金句对仗")

    # 统计信号（第三层 · 辅助非判决）
    lines.append("\n【4. 统计信号（第三层 · 辅助非判决）】")
    if sig is None:
        lines.append(f"  — 样本不足（需 ≥{MIN_SAMPLE} 字且 ≥{MIN_SENTS} 句），本轮跳过")
    else:
        lines.append(f"  样本: {sig['chars']} 字 / {sig['n_sents']} 句")
        lines.append(f"  句长CV : {sig['cv']}   (警戒 <{STAT_CV_AI}；实测 人类 0.674-0.684 / AI 0.551-0.565)")
        lines.append(f"  Burst  : {sig['burst']}   (标准公式(σ-μ)/(σ+μ)，越接近-1越平板；"
                     f"警戒 <{STAT_BURST_AI}；实测 人类 -0.187~-0.195 / AI -0.278~-0.290)")
        if sig.get("sttr_sd") is None:
            lines.append(f"  STTR-sd: — (需 ≥{STAT_STTR_WINDOW * STAT_STTR_MIN_BLOCKS} 字才计算，"
                         f"当前 {sig['chars']} 字 / {sig['n_blocks']} 块)")
        else:
            lines.append(f"  STTR-sd: {sig['sttr_sd']}   (千字窗口TTR的标准差，共 {sig['n_blocks']} 块，"
                         f"均值 {sig['sttr_mean']}；警戒 <{STAT_STTR_SD_AI}；"
                         f"实测 人类 0.035-0.039 / AI 0.024-0.028)")
        lines.append(f"  TTR    : {sig['ttr']}   (全文直算，随长度单调下降，"
                     f"仅作长度参考，**不参与判定**；判据改用上方 STTR-sd)")
        if len(sig["flags"]) >= 2:
            lines.append(f"  ⚠ {len(sig['flags'])} 项异常 → 建议人工复核节奏: {'、'.join(sig['flags'])}")
        elif sig["flags"]:
            lines.append(f"  · 仅 1 项异常（不足 2 项，不作数）: {sig['flags'][0]}")
        else:
            n_judged = 3 if sig.get("sttr_sd") is not None else 2
            tail = "" if sig.get("sttr_sd") is not None else "（STTR-sd 样本不足，未计入）"
            lines.append(f"  ✓ 参与判定的 {n_judged} 项均在人类区间{tail}")
        lines.append("  注: 只作数据佐证，禁止单独据此删改；冲突时以作者裁决与语义层为准")

    # 章末双检
    lines.append("\n【5. 章末检查】")
    if end_words:
        lines.append(f"  ⚠ 末段疑似升华/总结腔，命中词: {'、'.join(set(end_words))}")
        lines.append(f"    末段尾部: {end_tail}")
        lines.append("    处置: 章末必须落钩子（预告/悬念/反转/信息差/威胁/人物命运），禁升华——重写收钩子")
    elif not has_hook:
        lines.append(f"  ⚠ 末3行未见明显钩子信号词（末段: {end_tail}）")
        lines.append("    处置: 人工确认末句是钩子；若是平淡收尾/氛围余韵，补具体未知或悬念")
    else:
        lines.append("  ✓ 末段含钩子信号词，未见升华腔（仍建议人工确认钩子强度）")

    # 判定提示
    lines.append("\n【6. 判定要求】")
    lines.append("  每条命中必须给出: 违规 / 语境豁免(引号内对白·独立独白·作者明示) / 边缘")
    lines.append("  输出判定表: | 行号 | 原句 | 命中项 | 判定 | 改法 |")
    lines.append("=" * 64)

    report = "\n".join(lines)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"报告已写入: {args.out}")
    else:
        print(report)

    # 退出码：有 block 命中则返回 1（便于 CI 式调用）
    sys.exit(1 if block_n else 0)


if __name__ == "__main__":
    main()
