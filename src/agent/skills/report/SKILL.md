# 报告生成技能

## 工作流

1. 接收上游分析数据
2. 按模板组织 Markdown 内容
3. 数据适合可视化时调用 `generate_visualization`
4. 将报告写入 `/output/report_{timestamp}.md`
5. 返回报告路径和摘要

## 报告模板

```markdown
# {报告标题}

**生成时间**：{YYYY-MM-DD HH:mm}

## 一、概述
简要描述任务和核心结论（200-300字）

## 二、详细分析
按子任务分段，每段包含：
- 数据来源说明
- 分析结果
- 关键发现

## 三、可视化
（嵌入图表图片链接）

## 四、总结与建议
- 结论1
- 结论2
- 建议1
```

## 图表生成

首次调用前，先执行 `ls /skills/report/` 确认 chart_params.md 是否存在并阅读。

格式：`generate_visualization(chart_type="bar", chart_config={...})`
