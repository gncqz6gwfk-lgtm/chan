---
name: Project Decomposer
description: >
  递归AI任务拆解引擎。将任意项目目标自动分解为可执行的SOP步骤树。
  触发词：项目拆解、SOP分解、任务拆解、递归拆解、把项目分成步骤、帮我规划项目、执行流程
triggers:
  - "项目拆解"
  - "SOP分解"
  - "任务拆解"
  - "递归拆解"
  - "把项目分成步骤"
  - "帮我规划项目"
  - "执行流程"
---

# 🧩 Project Decomposer — WorkBuddy Skill

## 核心能力

将用户输入的项目目标，通过递归算法自动拆解为可执行的步骤树，每个步骤配备AI提示词和子目标。

## 使用流程

### 1. 创建项目

```bash
decomposer new "项目目标" -c "已知信息/资源"
```

或使用 XYZ 参数精细控制：

```bash
decomposer new "3个月内把小红书做到1万粉" \
  -c "我有500粉丝，预算3000元，每周投入10小时" \
  -x 0.5 -y 3 -z 2
```

**参数说明：**

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `-x` | 0.5 | 最重要的前X%步骤会被继续拆分 |
| `-y` | 3 | 每步拆分为Y个子步骤 |
| `-z` | 2 | 当子步骤≤Z时停止拆分 |
| `--max-depth` | 8 | 最大递归深度 |

### 2. 运行拆解

```bash
decomposer run <project-id>
```

### 3. 查看进度

```bash
decomposer status <project-id>
```

### 4. 导出步骤树

```bash
decomposer export <project-id> -o tree.json
```

## 内部算法

```
Round r:
  1. 评分：给所有叶子步骤打分 (0.0-1.0)
  2. 标记：得分在前 X% 的步骤 → is_flagged = 1
  3. 拆分：对每个 is_flagged=1 的步骤
       若 depth < max_depth 且 children < Z：
         拆分为 Y 个子步骤
  4. 循环：重复直到无需继续拆分
```

## Agent 角色

| Agent | 职责 |
|-------|------|
| Planner | 将目标拆分为初始 N 个顶层步骤 |
| Scorer | 对每个步骤评分（0-1重要度） |
| Splitter | 对高分步骤递归拆分 |
| Prompter | 为每个叶子步骤生成AI提示词 |
| Executor | 执行叶子步骤（调用LLM） |
| SubGoal | 为每个叶子步骤分配子目标 |
| Orchestrator | 最终质量审查（覆盖率/连贯性） |

## 示例对话

**用户：** "我想在6个月内建立一个年营收50万的SaaS产品"

**AI 执行：**
```bash
decomposer new "6个月内建立年营收50万的SaaS产品" \
  -c "我是一个独立开发者，预算有限，熟悉Python，无技术团队"
decomposer run <返回的project-id>
decomposer status <project-id>
```

**输出示例：**
```
✅ 拆解完成！
   总步骤数  : 47
   叶子步骤  : 31
   最大深度  : 4
   完成率    : 100%
```

## 注意事项

- 需要设置 `OPENAI_API_KEY` 环境变量
- 使用 SQLite 存储项目数据（默认 `projects.db`）
- 支持交互模式：`decomposer i`
