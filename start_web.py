"""
一键启动 — 后端 FastAPI + 前端 Vite 开发服务器。
"""
import os
import subprocess
import sys
import time


def main():
    project_root = os.path.dirname(os.path.abspath(__file__))

    # 启动后端
    backend_cmd = [
        sys.executable, "-m", "uvicorn",
        "api_view.web_main:app",
        "--host", "0.0.0.0",
        "--port", "8090",
        "--reload",
    ]
    print("[启动] 后端: uvicorn on :8090")
    backend_proc = subprocess.Popen(backend_cmd, cwd=os.path.join(project_root, "src"))

    # 等待后端就绪
    time.sleep(2)

    # 启动前端
    frontend_dir = os.path.join(project_root, "frontend")
    print("[启动] 前端: vite on :3000")
    frontend_proc = subprocess.Popen(
        ["npm", "run", "dev"],
        cwd=frontend_dir,
        shell=True,
    )

    print("=" * 50)
    print("  Cloud Agent Platform 已启动")
    print("  前端: http://localhost:3000")
    print("  后端: http://localhost:8090")
    print("  API文档: http://localhost:8090/docs")
    print("=" * 50)

    try:
        backend_proc.wait()
        frontend_proc.wait()
    except KeyboardInterrupt:
        print("\n[关闭] 正在停止服务...")
        backend_proc.terminate()
        frontend_proc.terminate()
        backend_proc.wait()
        frontend_proc.wait()
        print("[关闭] 服务已停止")


if __name__ == "__main__":
    main()
