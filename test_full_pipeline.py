"""IBKR Watchlist Monitor — 全流程验证"""
import ssl, json, urllib.request, sys, os

# 1. 连 Gateway + 读 Watchlist
print("=" * 50)
print("STEP 1: 连接 Gateway 并读取 Watchlist")
print("=" * 50)

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

# 连接
req = urllib.request.Request("https://localhost:5000/v1/api/iserver/auth/status")
resp = urllib.request.urlopen(req, context=ctx, timeout=10)
auth = json.loads(resp.read())
print(f"  认证状态: {auth.get('authenticated')}")
if not auth.get('authenticated'):
    print("  ❌ 请在浏览器登录后重试")
    input("按 Enter 退出...")
    sys.exit(1)

# 读帐户ID
req = urllib.request.Request("https://localhost:5000/v1/api/portfolio/accounts")
resp = urllib.request.urlopen(req, context=ctx, timeout=10)
accounts = json.loads(resp.read())
if accounts and len(accounts) > 0:
    acct_id = accounts[0].get("id", accounts[0].get("accountId", ""))
    print(f"  账户: {acct_id}")
else:
    print("  ❌ 未获取到账户信息")
    input("按 Enter 退出...")
    sys.exit(1)

# 读所有 watchlist ID
req = urllib.request.Request("https://localhost:5000/v1/api/iserver/account/watchlists")
resp = urllib.request.urlopen(req, context=ctx, timeout=10)
wl_data = json.loads(resp.read())
watchlists = wl_data.get("watchlists", wl_data.get("data", []))
print(f"  Watchlist 数量: {len(watchlists)}")

# 读每个 watchlist 的详情
all_symbols = []
for wl in watchlists:
    wl_id = wl.get("id", wl.get("watchlistId"))
    wl_name = wl.get("name", f"WL_{wl_id}")
    
    detail_req = urllib.request.Request(
        f"https://localhost:5000/v1/api/iserver/account/{acct_id}/watchlist/{wl_id}"
    )
    detail_resp = urllib.request.urlopen(detail_req, context=ctx, timeout=10)
    detail = json.loads(detail_resp.read())
    
    items = detail.get("data", {}).get("list", detail.get("list", []))
    symbols = []
    for item in items:
        sym = item.get("symbol", "").upper()
        if sym:
            symbols.append(sym)
    all_symbols.extend(symbols)
    
    print(f"  - [{wl_name}] ({len(symbols)} 只): {', '.join(symbols[:10])}")
    if len(symbols) > 10:
        print(f"     ...还有其他 {len(symbols) - 10} 只")

# 2. 行情数据测试
print()
print("=" * 50)
print("STEP 2: 获取行情数据 (前3只)")
print("=" * 50)

if all_symbols:
    test_syms = all_symbols[:3]
    # 先解析 conid
    conids = []
    for sym in test_syms:
        search_req = urllib.request.Request(
            f"https://localhost:5000/v1/api/iserver/secdef/search",
            data=json.dumps({"symbol": sym, "name": True, "secType": "STK"}).encode(),
            headers={"Content-Type": "application/json"}
        )
        search_resp = urllib.request.urlopen(search_req, context=ctx, timeout=10)
        result = json.loads(search_resp.read())
        if isinstance(result, list) and len(result) > 0:
            conid = result[0].get("conid")
            if conid:
                conids.append(conid)
                print(f"  {sym} → conid {conid}")
            else:
                print(f"  {sym} → conid 未找到")
        else:
            print(f"  {sym} → 搜索失败")
    
    # 拉行情
    if conids:
        snap_req = urllib.request.Request(
            f"https://localhost:5000/v1/api/iserver/marketdata/snapshot",
            data=json.dumps({"conids": conids, "fields": ["31","70","71","72","73","74","75","76","6509","6508"]}).encode(),
            headers={"Content-Type": "application/json"}
        )
        snap_resp = urllib.request.urlopen(snap_req, context=ctx, timeout=15)
        snapshots = json.loads(snap_resp.read())
        print()
        for snap in snapshots if isinstance(snapshots, list) else []:
            sym = test_syms[conids.index(snap.get("conid"))] if snap.get("conid") in conids else "?"
            last = float(snap.get("last", 0) or 0)
            prev = float(snap.get("close_price", snap.get("previousClose", 0)) or 0)
            delta = (last - prev) / prev * 100 if prev else 0
            print(f"  {sym}: ${last:.2f} (前收 ${prev:.2f}) {delta:+.2f}% 量={snap.get('volume', 0)}")

print()
print("=" * 50)
print("✅ 全流程验证完成")
print("=" * 50)
print()
print("如果以上都正常，运行以下命令启动项目：")
print()
print('cd /d "D:\\X\\OneDrive - Ormesby Primary\\文档\\Fiancal_Analyze"')
print('.venv\\Scripts\\python.exe run.py --dry-run')
print()

input("按 Enter 键退出...")
