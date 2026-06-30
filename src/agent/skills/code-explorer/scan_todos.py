#!/usr/bin/env python3
"""扫描代码仓库中的 TODO / FIXME / HACK 标记，输出结构化 JSON。"""
import json
import re
import sys
from pathlib import Path

# 匹配模式：(类型, 正则, 优先级)
PATTERNS = [
    ("FIXME", r"(?://|#|<!--|/\*|\*)\s*(FIXME|BUG|HACK)\s*:?\s*(.*)", "high"),
    ("TODO", r"(?://|#|<!--|/\*|\*)\s*(TODO)\s*:?\s*(.*)", "medium"),
    ("NOTE", r"(?://|#|<!--|/\*|\*)\s*(NOTE|OPTIMIZE|XXX|HACK)\s*:?\s*(.*)", "low"),
]

SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", "venv", ".venv",
    "dist", "build", ".tox", ".eggs", "*.egg-info",
}

CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".vue", ".go", ".rs",
    ".java", ".kt", ".swift", ".c", ".cpp", ".h", ".hpp",
    ".rb", ".php", ".cs", ".scala", ".sh", ".bash", ".yml",
    ".yaml", ".toml", ".json", ".xml", ".md", ".rst", ".sql",
    ".css", ".scss", ".less", ".html", ".cmake", ".dockerfile",
}


def should_skip(path: Path) -> bool:
    parts = set(path.parts)
    return bool(parts & SKIP_DIRS)


def scan_file(file_path: Path) -> list[dict]:
    results = []
    try:
        content = file_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return results

    for line_no, line in enumerate(content.split("\n"), 1):
        for tag, pattern, priority in PATTERNS:
            m = re.search(pattern, line, re.IGNORECASE)
            if m:
                results.append({
                    "file": str(file_path),
                    "line": line_no,
                    "type": tag,
                    "tag": m.group(1).upper(),
                    "content": m.group(2).strip() if m.lastindex >= 2 else line.strip(),
                    "priority": priority,
                })
                break  # 一行只匹配一次
    return results


def scan_repo(repo_path: str) -> dict:
    root = Path(repo_path)
    if not root.exists():
        return {"error": f"路径不存在: {repo_path}", "total": 0, "items": []}

    all_items = []
    for file_path in root.rglob("*"):
        if file_path.is_file() and file_path.suffix.lower() in CODE_EXTENSIONS:
            if not should_skip(file_path):
                all_items.extend(scan_file(file_path))

    all_items.sort(key=lambda x: {"high": 0, "medium": 1, "low": 2}[x["priority"]])
    return {"total": len(all_items), "items": all_items}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scan_todos.py <repo_path>")
        sys.exit(1)
    result = scan_repo(sys.argv[1])
    print(json.dumps(result, ensure_ascii=False, indent=2))
