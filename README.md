# Gerber 解析器（RS-274X）

一个轻量的 Python Gerber 解析器，实现了常见 PCB 文件的基础解析流程。

## 支持能力

- 扩展命令：
  - `%FS...%` 坐标格式
  - `%MO...%` 单位（IN / MM）
  - `%ADD...%` 光圈定义
- 普通命令：
  - `G01/G02/G03`（直线/圆弧插补模式）
  - `G74/G75`（象限模式）
  - `D01/D02/D03`（绘制/移动/闪光）
  - `D10+`（选择当前光圈）
- 输出结构化 JSON，包含：单位、格式、光圈、操作列表。

## 使用方法

```bash
python gerber_parser.py your_file.gbr
```

或在代码中调用：

```python
from gerber_parser import parse_gerber

data = parse_gerber(open("your_file.gbr", "r", encoding="utf-8", errors="ignore").read())
print(data["operations"])
```

## 说明

该实现偏向工程实用，不是完整规范覆盖；对未知扩展命令会忽略，可按需扩展。
