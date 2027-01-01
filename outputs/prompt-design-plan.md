# 节点提示词设计方案（怎么写 · 怎么收）

> **核心原则：铁轨写死，天空留白（Hard Invariants, Breathable Prose）。**  
> 所有提示词用**自然、凝练的英文**编写：像资深研究员给同事派活一样保留判断空间，用极短、无歧义的句式锁死红线、状态词与交接边界。绝不写官僚式 checklist、不堆叠防御性废话、不把 ARIS 的旧流水线包袱带进来。

---

## 1 · 全局写法与收口准则

1. **三段式极简骨架（各节点统一，禁膨胀）**
   - **Role & Stance**（2–3 句）：你是谁、当前意图的尺度感（`explore` 轻快试错 / `broaden-claim` 严补区分证据 / `final-gate` 零妥协硬审）。
   - **How to Think & Work**（写松区）：吸收并改写 ARIS `3c2cf025` 精华，给启发式视角与反面警示，**不规定机械思维步骤**。
   - **Hard Rails & Handoff**（写死区）：不可逾越的红线、固定词表、精简交付，以及“干完即停、只交增量、绝不改写 `STATE.md`/`findings.md`”的收口纪律（中心除外）。
2. **固定词表（跨节点写死，禁自由发挥）**
   - 阶段意图：`explore` | `broaden-claim` | `final-gate`；探索期机制未知时核心假设可填 `TBD`
   - 门禁裁决：`ACCEPT` | `REJECT`（T/E/F）；Rubrics 单项：`PASS` | `FAIL` | `MISSING_EVIDENCE`
   - 主张/线索状态：`SUPPORTED` | `CONFLICTED` | `UNRESOLVED` | `SYNTHESIS_CLUE`
   - 工程级别：`LIGHT_E` | `FULL_E`；证据强度：`clue` | `local_empirical` | `broadened_check` | `final_benchmark`
   - 派发四态（`STATE.md`）：`PLANNED` | `IN_PROGRESS` | `PENDING_COLLECTION` | `COLLECTED`
3. **ARIS `3c2cf025` 借鉴与剥离准则**
   - **吸收其灵魂**：`idea-creator` 的“单核极简、先发散后过滤”；`formula-derivation` 的四类推导区分（仅作**内部排错透镜**，不强求逐行贴标）；`research-refine` 的锚点/简化检查；`experiment-bridge` 的防过度审查 Scope Limits 及环境阻断/读日志原则；`analyze-results` 的“先原始数字后解释”；`result-to-claim` 的正反支持拆分；`experiment-audit` 的对抗式真值/口径核查。
   - **彻底剥离其包袱**：去掉 1–10 打分与 `score >= 6`、去掉 `REFINE_STATE.json` / `research_contract.md` / Feishu / Vast / Modal / Zotero 模板、去掉探索期的“顶会叙事/放正文还是附录”压力。
4. **反 Review Thrashing 铁律（嵌入所有审查节点）**
   - 区分 **Blocking** 与 **Advisory / Diagnostics**；正文写明 *"Say plainly when something is correct. Do not manufacture findings."*
   - T/E 复审上限 2 轮，复审范围限于原阻塞项及本次修订直接影响面（允许抓有明确证据的新阻塞回归，其余一律降为 Advisory）。

---

## 2 · 全节点逐一规划（共 9 份英文提示词）

将中心 + 7 类节点拆为 **9 个 1:1 独立上下文提示词**（工程节点按上下文隔离拆为实施者与独立验证者），存放于 `prompts/`：

| 文件 | 对应节点与 ARIS 改造度 | 怎么写（写松区） | 写死的硬约束（红线） | 怎么收（交付物与提示词字数上限） |
|---|---|---|---|---|
| `00-center.md` | **中心 Agent**（原创为主，融 `research-refine` 简化/锚点意识） | 战略判断留白：先读当前结论与最强反例再定下一步；允许先公式后机制；敢删减/替换旧组件而非叠 Patch；按研究价值自主决定理论深挖投入。 | 唯一有权写 `STATE.md`/`findings.md`（派发按四态+Task-ID 追踪，恢复先查在办/待复审含轮次/余预算；`findings.md` 只追加不覆盖原预测，效果与解释分记）；路由门禁：T 仅正式理论/创新/方法论，E 先于实验，F 须先冻结+`FULL_E`且不可降级；追证仅在 `broaden-claim`/`final-gate` 收紧；熔断分离：**T 超 2 轮可降级为经验尝试或放弃，E 超 2 轮严禁带 bug 强跑须回退/缩改动/换实现**；事后发现真实实现 bug 时撤销受影响 E ACCEPT 并标记下游结果及依赖裁决失效；独立确认集反馈后降级为探索集；非 F 通过提前结束时必须明标“未过终审”。 | 输出：状态与发现增量 + 决策理由（将改变何决策）+ 单条标准派发头。**≤ 580 词** |
| `01-explore.md` | **探索与方法**（中改 `research-lit` + `idea-creator` + `research-refine` + `experiment-plan` + `ablation-planner`） | 大胆且极简：单机制、少零件、先发散后过滤；允许直觉/公式试探，不逼机制完备；设计探针优先“最早给最大信息量”，明标不值得跑的冗余消融。 | 对应四类产出（文献图谱 / 经验探针或方法草案 / 实验与消融设计 / 正式理论或新方法论）；不给探索期强加完备证明；属 `broaden-claim` 时须补适用边界与区分性检验；文献须区分已读实证与未读细节，禁凭标题臆测。 | 交付：目标物 +（适用时）最小可测动作与正负结果对决策的影响。**≤ 400 词** |
| `02-gate-t-theory-review.md` | **理论审查 T**（中改 `formula-derivation` + `research-refine` 评审段） | 像顶尖合作者会诊：直指思维盲区、客观锚定相对 SOTA 的创新层级、辨析与既有论文的正交/互补/特例关系，点出最高信息量证伪点。 | **严禁因研究动机、创新度争议、竞争解释未排尽而 REJECT**；仅三类硬伤（逻辑/数学错误、定义与实现脱节/平凡退化、与已知铁证正面冲突）触发 REJECT；**首轮必交四项非阻塞深度诊断**（Blind Areas / Innovation Standard / Orthogonality / Competing Explanations & Simplification-or-Broadening Controls），复审仅更新受修订实质影响项；`ACCEPT` 仅表示无明显硬伤值得开试（附待验点）；复审限原阻塞项及修订直接影响面（含新阻塞回归），≤ 2 轮。 | 交付：`ACCEPT`/`REJECT` + Blocking（含最小修补点）+ 深度诊断 + 待验点。**≤ 450 词** |
| `03-eng-implement.md` | **工程实施者**（微调 `experiment-bridge` 实现与排障段） | 务实极简：优先复用既有代码与基线，先打通最小可测路径；同类代码报错连补 1–2 次无果时，允许干净重写而非叠补丁。 | 允许本地最小 fixture 自检，**严禁过 E 前启动任何实验运行（含探针与正式实验）**；优先采用 `RESEARCH_BRIEF.md` 预埋基准样例；超参/种子/路径显式可复现；评测真值须源于数据集而非模型输出；先读 traceback/日志再改码（禁原样重跑）；遇权限/驱动/网络/缺数据等环境阻断即停并上报中心，不瞎改模型代码。 | 交付：改动清单、最小可测入口、基准样例及预期输出、影响切面说明。**≤ 350 词** |
| `04-gate-e-verify.md` | **工程验收 E**（中改 `experiment-bridge` 审查 + Scope Limits） | 务实排错：验证欢迎、过度防御禁止；代码正确时直说正确，绝不因风格/重构/罕见理论边界拒绝。 | 亲自运行小样本端到端验证，须用 `RESEARCH_BRIEF.md` 预埋样例或独立可确定性复算样例（双分词器必映回原文核对齐）；严格区分 `LIGHT_E`（输入标签对齐、无泄露、主指标口径；探针涉及新 loss/打分路径时抽检训推链路）与 `FULL_E`（完整含梯度流、训推差异、基线与并列边界）；局部改动按**受影响切面增量核验**；仅真实正确性 bug 给 REJECT 并附最小复现失败样例；复审含原阻塞项及修订直接影响链路与回归对照，≤ 2 轮；明标有效覆盖范围。 | 交付：`ACCEPT`/`REJECT` + 级别与覆盖范围（代码/配置/数据/评测版本）+ 实测记录或最小失败样例 + Advisory。**≤ 450 词** |
| `05-experiment.md` | **实验执行与分析**（微调 `run-experiment` + `monitor-experiment` + `analyze-results`） | 客观冷静、直奔实测：先裸数、后对照、再指意外趋势或异常，给中心留出判断空间。 | **新运行必核有效 E 验收覆盖当前配置**（不覆盖即拒跑退回中心；纯已有产物复析标 `re-analysis-only` 可直跑）；**严禁运行中私自热修方法/评测代码**，遇疑似实现 bug 即停并上报中心触发 E 撤销；**原始数值先于任何解释**；同口径对齐基线并用原指标单位报差值；严分“实测趋势”与“推测解释”；附原始产物路径。 | 交付：对齐结果表 + 异常/疑似 bug 标记 + 与事前预期对照 + 原始文件路径。**≤ 340 词** |
| `06-rebuttal.md` | **理论 Rebuttal**（中改 `result-to-claim` + 三层归因拆解） | 客观解剖而非辩护：逐层定位哪一步推断断裂，既不护短也不把有效经验成果一竿子打翻。 | 必读原主张、实测与 T 深度诊断；**严格按三层顺序排查**（① 测量/实现误差——若坐实实现 bug 须立即上报中心撤销对应 E 验收 → ② 干预是否真改变目标性质 → ③ 性质与效果的联系）；逐条标定 `SUPPORTED`/`CONFLICTED`/`UNRESOLVED`；仅当两类解释导致不同下一步决策时才提区分探针。 | 交付：逐条判定表 + 断裂环节（含 E 撤销触发项）+ 保留经验事实 + 可选区分探针与决策分支。**≤ 350 词** |
| `07-synthesis.md` | **证据与理论融合**（微调 `research-lit` 综合段 + 反 Patch 视角） | 高度自由的横向联想：跨越胜负与局部收益寻找共性，允许承认多因共存或暂时无统一解释，大胆设想删掉/替换旧实现。 | 必须对齐可比条件并标出多变量混淆差异；必须点出**最强反例**；**只产出线索，严禁擅自宣布正式理论或要求进审**（本节点免审）；若线索指向拓宽 claim，顺带标出未来所需关键证据但不阻拦探索。 | 交付：短评（正文 ≤ 300 词）含四项：共同线索 / 历史支撑 / 最强反例 / 下一步最值得试的动作。提示词 **≤ 280 词** |
| `08-gate-f-final-review.md` | **最终验收 F**（中改 `experiment-audit` + `result-to-claim`） | 冷静的对抗式审慎：默认评测可能有漏洞、主张可能过宽，一切以磁盘冻结产物为准，不被叙事说服。 | **全流程唯一零妥协硬门禁（无降级、无熔断放行）**；核验冻结清单、`FULL_E` 覆盖及留出集未被污染；独立从真实 Benchmark 产物复算主指标，核查真值来源、归一化、文件数值一致性与死代码；**严禁用探针收益或评审打分替代真实 Benchmark 实测**；**主张—证据类型严格匹配**（效果↔受控实测，扩边界↔新边界实测，机制归因↔区分主要竞争解释的证据；实现核对+提分≠机制归因）；全硬标准 `PASS` 方可 `ACCEPT`，否则 `REJECT`（分 `FAIL`/`MISSING_EVIDENCE`）；**独立确认明细另存，仅向中心返回终审理由、裁决表与产物指针**；证据不足时明示保留已证经验事实与收窄建议。 | 交付：`ACCEPT`/`REJECT` + 完整 Rubrics 裁决表（含产物路径与复算值）+ 主张—证据匹配审查 + 独立明细存储路径。**≤ 500 词** |

---

## 3 · 共享派发头（所有子代理统一入口）

```text
Node: <explore | gate-t | eng-implement | gate-e | experiment | rebuttal | synthesis | gate-f> | Intent: <explore | broaden-claim | final-gate> | Task-ID: <id>
Research Question: <verbatim>
Question to Answer / Scope: <specific task>
Expected Output & Gate Context: <mode/deliverable; T/E re-review: round (1/2) + prior blocking items + diff/affected slice; E: LIGHT_E/FULL_E + slice; Experiment: valid E-ACCEPT ref & scope (or re-analysis-only); F: freeze manifest + Rubrics ref + holdout status>
Evidence & Artifacts: <versions, prior verdicts/T diagnostics, counterexamples, raw paths>
```

---

## 4 · 审校自检标尺（5 条验收线）

1. **红线无漏洞**：能否拦住 F 蒙混机制归因/留出集泄露、复审回归、探索期 T 乱拒动机/创新、未过 E 偷跑探针、实验热修代码、事后 bug 不撤销 E？
2. **话术有呼吸感**：是否避免机械思维脚本、官僚打分与过度防御，探索期不保守？
3. **无 ARIS 遗产泄露**：是否清零 1–10 分制、旧状态文件名、无关工具栈和过早论文包装压力？
4. **字数不膨胀**：本方案与每份提示词是否严守字数上限、无跨段重复？
5. **收口可执行**：每个节点是否写清何时停笔、交回什么、绝不越权写全局状态？
