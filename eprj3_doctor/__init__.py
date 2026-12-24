"""eprj3-doctor — 嘉立创EDA .eprj3 工程体检助手。

以嘉立创EDA专业版的 .eprj3 文件夹工程为输入，静态扫描工程结构，
校验 BOM 立创编号、网表悬空节点与工程完整性，输出可机读的体检报告。

本工具真实读取工程目录与导出数据（BOM CSV / 网表），不使用预设结果；
可选通过 lceda-pro CLI 从真实工程导出 BOM / 网表后再体检。

参赛话题：#嘉立创EDA AI生态热身赛
"""

__version__ = "0.2.0"
__author__ = "eprj3-doctor"

__all__ = ["__version__"]
