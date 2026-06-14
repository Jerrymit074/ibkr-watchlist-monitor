"""IBKR Gateway Connection Test — 验证 Gateway 是否正常运行"""
import ssl, json, urllib.request

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

for port in [5000, 5010]:
    url = f"https://localhost:{port}/v1/api/iserver/auth/status"
    try:
        req = urllib.request.Request(url)
        resp = urllib.request.urlopen(req, context=ctx, timeout=10)
        data = json.loads(resp.read())
        print(f"\n=== 端口 {port} ===")
        print(json.dumps(data, indent=2))
        if data.get("authenticated"):
            print("✅ 认证成功！可以读取 watchlist")
        elif data.get("connected"):
            print("⚠️ Gateway 已连接但未登录，请在浏览器登录")
        else:
            print("❌ Gateway 未就绪")
    except Exception as e:
        print(f"\n=== 端口 {port} ===")
        print(f"❌ {type(e).__name__}: {str(e)[:100]}")
        print("可能原因：Gateway 未启动 或 端口不对")

input("\n按 Enter 键退出...")
