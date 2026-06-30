"""
交互式 Agent 测试脚本 — 命令行对话测试。
"""
import asyncio
import json
import uuid

from agent.backends.sandbox_manager import ensure_sandbox_for_task
from agent.main_agent import create_main_agent, precompute_agent_context


async def main():
    print("=== Cloud Agent Platform — 交互式测试 ===\n")

    # 预计算
    print("[初始化] 预计算 Agent 上下文...")
    precomputed = await precompute_agent_context()
    thread_id = str(uuid.uuid4())

    # 创建沙箱
    print("[沙箱] 创建任务沙箱...")
    sandbox = await ensure_sandbox_for_task(thread_id)
    print(f"[沙箱] 沙箱 ID: {sandbox.id}\n")

    # 创建 Agent
    config = {"configurable": {"thread_id": thread_id, "user_id": "test_user"}}
    agent = await create_main_agent(config, sandbox_backend=sandbox, precomputed=precomputed)
    print("[就绪] 输入任务开始对话，输入 'quit' 退出\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break

        if user_input.lower() in ("quit", "exit", "q"):
            break
        if not user_input:
            continue

        print("\nCloud Agent: ", end="", flush=True)
        full_response = []

        try:
            async for chunk in agent.astream(
                {"messages": [{"role": "user", "content": user_input}]},
                config=config,
                stream_mode=["messages"],
                subgraphs=True,
            ):
                mode, content = chunk
                if mode == "messages":
                    msg, metadata = content
                    msg_type = getattr(msg, "type", "")

                    if msg_type == "AIMessageChunk" and hasattr(msg, "content"):
                        text = msg.content
                        if isinstance(text, str):
                            print(text, end="", flush=True)
                            full_response.append(text)

                    elif hasattr(msg, "tool_calls") and msg.tool_calls:
                        for tc in msg.tool_calls:
                            print(f"\n  [Tool: {tc.get('name', '?')}]", end="", flush=True)

                    elif msg_type == "ToolMessage":
                        tc_name = getattr(msg, "name", "?")
                        status = getattr(msg, "status", "")
                        status_str = f" ({status})" if status and status != "success" else ""
                        print(f" [Done{status_str}]", flush=True)

            print("\n")
        except Exception as e:
            print(f"\n[错误] {e}\n")


if __name__ == "__main__":
    asyncio.run(main())
