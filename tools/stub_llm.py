"""用一个假的 OpenAI 兼容服务验证大模型链路（不真调 API）。

它按请求里的内容判断该返回什么：
* 里含「章节结构」→ 返回大纲 JSON
* 含「这一节」    → 返回内容块 JSON
* 含「批改」      → 返回 issues JSON
* 其他            → 返回 OK
"""

import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 18765


def reply(prompt: str) -> dict:
    if "章节结构" in prompt:
        return {
            "title": "分光计测三棱镜顶角",
            "course": "大学物理实验",
            "profile": "engineering",
            "notes": "验证链路用的大纲",
            "sections": [
                {"key": "purpose", "cn": "实验目的", "hint": "三条目标", "min_chars": 60},
                {"key": "principle", "cn": "实验原理", "hint": "公式推导", "min_chars": 120},
                {"key": "data", "cn": "数据记录与处理", "hint": "原始表+计算", "min_chars": 120},
            ],
        }
    if "请改写" in prompt:
        return {"blocks": [
            {"t": "p", "text": "【模型改写版】本段按批改意见补了数据与结论，可直接替换原文。"},
            {"t": "p", "text": "实测值 n=1.5236，相对误差 0.68%，与理论值吻合。"},
        ]}
    if "这一节" in prompt:
        m = re.search(r"只写「(.+?)」", prompt)
        cn = m.group(1) if m else "本章节"
        return {"blocks": [
            {"t": "p", "text": f"{cn}：这是模型生成的正文段落，用于验证链路是否打通。"},
            {"t": "list", "items": ["要点一：先给依据", "要点二：再给过程"]},
            {"t": "table", "caption": "表1 测试表", "headers": ["A", "B"],
             "rows": [["1", "2"], ["3", "4"]]},
            {"t": "note", "text": "实测数据处保留【待补：读数】。"},
        ]}
    if "批改" in prompt:
        return {"issues": [
            {"level": "major", "where": "第一句", "problem": "结论没有数据支撑",
             "fix": "补一句「测得 n=1.52，相对误差 0.7%」"},
        ]}
    return {"ok": True}


class H(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        text = "\n".join(m.get("content", "") for m in body.get("messages", []))
        data = reply(text)
        out = json.dumps({"choices": [{"message": {"content": json.dumps(data, ensure_ascii=False)}}],
                          "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]},
                         ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):  # 静音
        pass


if __name__ == "__main__":
    print(f"stub llm on :{PORT}", flush=True)
    HTTPServer(("127.0.0.1", PORT), H).serve_forever()
