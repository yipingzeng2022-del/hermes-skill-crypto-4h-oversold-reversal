#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""4H 超卖反转结构信号 —— 回测脚本（仅标准库，无需 API key）

用法:
  python3 backtest.py                        # 默认 12 币 4h 持 6 根
  python3 backtest.py --rsi 35 --pos 20 --vr 1.8
  python3 backtest.py --interval 1h --hold 4 # 对照：短周期
  python3 backtest.py --proxy socks5h://127.0.0.1:1080
"""
import argparse, json, time, urllib.request, statistics as st

DEFAULT_COINS = ["BTC", "ETH", "BNB", "SOL", "XRP", "DOGE",
                 "SUI", "AVAX", "LINK", "ADA", "TRX", "LTC"]
IVMS = {"1m": 60000, "5m": 300000, "15m": 900000, "1h": 3600000, "4h": 14400000}
ALIAS = {"SHIB": "kSHIB"}          # 交易所命名差异


def _opener(proxy=None):
    if proxy:
        try:
            import socks, socket           # noqa: F401  (PySocks 可选)
            op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
            return op
        except ImportError:
            raise SystemExit("需要代理请先 pip install pysocks")
    return urllib.request.build_opener()


def fetch(coin, interval, bars, proxy=None, retries=3):
    """从 Hyperliquid 公开接口拉 K 线"""
    iv = IVMS[interval]
    now = int(time.time() * 1000)
    start = now - bars * iv - 10 * iv
    body = json.dumps({"type": "candleSnapshot",
                       "req": {"coin": ALIAS.get(coin, coin), "interval": interval,
                               "startTime": start, "endTime": now}}).encode()
    req = urllib.request.Request("https://api.hyperliquid.xyz/info", data=body,
                                 headers={"Content-Type": "application/json"})
    op = _opener(proxy)
    for k in range(retries):
        try:
            with op.open(req, timeout=30) as r:
                raw = json.loads(r.read().decode())
            return [{"t": x["t"], "o": float(x["o"]), "h": float(x["h"]),
                     "l": float(x["l"]), "c": float(x["c"]), "v": float(x["v"])} for x in raw]
        except Exception as e:
            if k == retries - 1:
                print(f"  ! {coin} 拉取失败: {type(e).__name__} {e}")
                return []
            time.sleep(2)


def rsi_series(cl, n=14):
    out = [None] * len(cl)
    if len(cl) <= n:
        return out
    g = sum(max(cl[i] - cl[i - 1], 0) for i in range(1, n + 1)) / n
    l = sum(max(cl[i - 1] - cl[i], 0) for i in range(1, n + 1)) / n
    out[n] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    for i in range(n + 1, len(cl)):
        d = cl[i] - cl[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
        out[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return out


def winrate(rets):
    if not rets:
        return 0.0
    return sum(1 for r in rets if r > 0) / len(rets) * 100


def expectation(wr, win=9, loss=10):
    """期望值：胜率×赢 − (1−胜率)×输"""
    return wr / 100 * win - (1 - wr / 100) * loss


def backtest(coins, interval, hold, rsi_th, pos_th, vr_th, cp_th, bars, proxy=None):
    pts = []
    for c in coins:
        k = fetch(c, interval, bars, proxy)
        if len(k) < 200:
            print(f"  - {c}: 数据不足 ({len(k)} 根)，跳过")
            continue
        cl = [x["c"] for x in k]; hi = [x["h"] for x in k]
        lo = [x["l"] for x in k]; vo = [x["v"] for x in k]
        R = rsi_series(cl)
        n = 0
        for i in range(130, len(k) - hold - 1):   # 排除最后一根未收盘 bar
            if R[i] is None:
                continue
            wl = min(lo[i - 119:i + 1]); wh = max(hi[i - 119:i + 1])
            rng = wh - wl
            if rng <= 0:
                continue
            pos = (cl[i] - wl) / rng * 100
            mv = sum(vo[i - 20:i]) / 20
            vr = vo[i] / mv if mv > 0 else 1.0
            cp = (cl[i] - lo[i]) / (hi[i] - lo[i]) if hi[i] > lo[i] else 0.5
            if (cl[i] > cl[i - 1] and R[i] < rsi_th and pos < pos_th
                    and vr > vr_th and cp > cp_th):
                pts.append({"coin": c, "i": i, "t": k[i]["t"],
                            "ret": (cl[i + hold] - cl[i]) / cl[i] * 100})
                n += 1
        print(f"  - {c}: {n} 次")
    return pts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--coins", default=",".join(DEFAULT_COINS))
    ap.add_argument("--interval", default="4h")
    ap.add_argument("--hold", type=int, default=6, help="持有多少根 K 线")
    ap.add_argument("--rsi", type=float, default=30)
    ap.add_argument("--pos", type=float, default=15)
    ap.add_argument("--vr", type=float, default=1.5)
    ap.add_argument("--cp", type=float, default=0.66, help="收盘在当根 K 线区间的位置下限")
    ap.add_argument("--bars", type=int, default=5000)
    ap.add_argument("--proxy", default=None)
    ap.add_argument("--win", type=float, default=9)
    ap.add_argument("--loss", type=float, default=10)
    a = ap.parse_args()

    coins = [x.strip().upper() for x in a.coins.split(",") if x.strip()]
    be = a.loss / (a.win + a.loss) * 100
    print(f"\n周期 {a.interval} 持有 {a.hold} 根 | 条件 RSI<{a.rsi} 位置<{a.pos}% 量比>{a.vr} 收涨 收盘位>{a.cp}")
    print(f"赌注 赢+{a.win} 输-{a.loss} → 盈亏平衡胜率 {be:.2f}%\n")
    pts = backtest(coins, a.interval, a.hold, a.rsi, a.pos, a.vr, a.cp, a.bars, a.proxy)
    if not pts:
        print("\n无触发。")
        return

    rets = [p["ret"] for p in pts]
    ts = sorted(p["t"] for p in pts)
    cut = ts[int(len(ts) * 0.6)]
    r1 = [p["ret"] for p in pts if p["t"] < cut]
    r2 = [p["ret"] for p in pts if p["t"] >= cut]
    w, w1, w2 = winrate(rets), winrate(r1), winrate(r2)

    print(f"\n{'='*62}")
    print(f"总次数 {len(pts)}   胜率 {w:.1f}%   均收益 {st.mean(rets):+.2f}%   期望 {expectation(w, a.win, a.loss):+.2f}")
    print(f"前 60% 段: n={len(r1):<4} 胜率 {w1:.1f}%")
    print(f"后 40% 段: n={len(r2):<4} 胜率 {w2:.1f}%")
    stable = min(w1, w2) > be and len(r2) >= 15
    print(f"判定: {'✓ 两段都过平衡线，可继续验证' if stable else '✗ 不稳定或在平衡线下，不可用'}")
    print(f"{'='*62}\n")
    print("提醒：未计手续费/滑点/并发相关性；历史统计不代表未来；不构成投资建议。")


if __name__ == "__main__":
    main()
