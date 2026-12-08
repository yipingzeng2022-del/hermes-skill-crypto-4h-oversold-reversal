#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""4H 超卖反转结构 —— 当下扫描（只报结构，不下单）

用法:
  python3 scan.py
  python3 scan.py --coins BTC,ETH,SOL --proxy socks5h://127.0.0.1:1080

输出每币当前 4h 是否符合条件；符合的标 ★。
"""
import argparse, json, time, urllib.request

DEFAULT_COINS = ["BTC", "ETH", "BNB", "SOL", "XRP", "DOGE",
                 "SUI", "AVAX", "LINK", "ADA", "TRX", "LTC"]
IVMS = {"1m": 60000, "5m": 300000, "15m": 900000, "1h": 3600000, "4h": 14400000}
ALIAS = {"SHIB": "kSHIB"}


def _open(proxy):
    if proxy:
        try:
            import socks  # noqa: F401
            return urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        except ImportError:
            raise SystemExit("需要代理请先 pip install pysocks")
    return urllib.request.build_opener()


def fetch(coin, interval, bars, proxy=None):
    iv = IVMS[interval]
    now = int(time.time() * 1000)
    start = now - bars * iv - 10 * iv
    body = json.dumps({"type": "candleSnapshot",
                       "req": {"coin": ALIAS.get(coin, coin), "interval": interval,
                               "startTime": start, "endTime": now}}).encode()
    req = urllib.request.Request("https://api.hyperliquid.xyz/info", data=body,
                                 headers={"Content-Type": "application/json"})
    with _open(proxy).open(req, timeout=30) as r:
        raw = json.loads(r.read().decode())
    return [{"t": x["t"], "o": float(x["o"]), "h": float(x["h"]),
             "l": float(x["l"]), "c": float(x["c"]), "v": float(x["v"])} for x in raw]


def rsi(cl, n=14):
    g = sum(max(cl[i] - cl[i - 1], 0) for i in range(1, n + 1)) / n
    l = sum(max(cl[i - 1] - cl[i], 0) for i in range(1, n + 1)) / n
    for i in range(n + 1, len(cl)):
        d = cl[i] - cl[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)


def assess(k, rsi_th=30, pos_th=15, vr_th=1.5, cp_th=0.66, live=False):
    cl = [x["c"] for x in k]
    # 默认用最后一根【已收盘】K 线；未收盘那根成交量不全，量比会严重失真
    i = len(k) - 1 if live else len(k) - 2
    wl = min(x["l"] for x in k[i - 119:i + 1])
    wh = max(x["h"] for x in k[i - 119:i + 1])
    rng = wh - wl or 1e-9
    pos = (cl[i] - wl) / rng * 100
    mv = sum(x["v"] for x in k[i - 20:i]) / 20
    vr = k[i]["v"] / mv if mv > 0 else 0
    cp = (cl[i] - k[i]["l"]) / (k[i]["h"] - k[i]["l"]) if k[i]["h"] > k[i]["l"] else 0.5
    R = rsi(cl)
    ok = cl[i] > cl[i - 1] and R < rsi_th and pos < pos_th and vr > vr_th and cp > cp_th
    return dict(close=cl[i], rsi=R, pos=pos, vr=vr, cp=cp, ok=ok)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--coins", default=",".join(DEFAULT_COINS))
    ap.add_argument("--interval", default="4h")
    ap.add_argument("--proxy", default=None)
    a = ap.parse_args()
    coins = [x.strip().upper() for x in a.coins.split(",") if x.strip()]

    print(f"\n扫描 {a.interval} 超卖反转结构  {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'币':<6}{'收盘':>12}{'RSI':>8}{'位置%':>8}{'量比':>7}{'收盘位':>8}  判定")
    print("-" * 62)
    hits = []
    for c in coins:
        try:
            k = fetch(c, a.interval, 400, a.proxy)
            if len(k) < 200:
                print(f"{c:<6}  数据不足")
                continue
            s = assess(k)
            star = "★ 触发" if s["ok"] else ""
            if s["ok"]:
                hits.append(c)
            print(f"{c:<6}{s['close']:>12.4f}{s['rsi']:>8.1f}{s['pos']:>8.1f}"
                  f"{s['vr']:>7.2f}{s['cp']:>8.2f}  {star}")
        except Exception as e:
            print(f"{c:<6}  失败 {type(e).__name__}")
    print("-" * 62)
    print(f"触发: {', '.join(hits) if hits else '无'}")
    print("仅结构提示，未计手续费/滑点，不构成投资建议。\n")


if __name__ == "__main__":
    main()
