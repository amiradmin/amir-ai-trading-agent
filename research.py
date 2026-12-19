"""Offline XAUUSD_l M5 experiment. All P/L is in quote units per ounce."""

import argparse, csv, json, os
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

H = 5
W = 24
MODELS = ("flat", "drift", "xgb", "lgb", "lstm", "transformer")


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        if next(reader, None) != ["broker_time", "open", "high", "low", "close"]:
            raise ValueError("Expected GoldResearch M5 export")
        data = np.array(
            [
                [
                    int(
                        datetime.strptime(t, "%Y.%m.%d %H:%M")
                        .replace(tzinfo=timezone.utc)
                        .timestamp()
                    ),
                    float(o),
                    float(h),
                    float(l),
                    float(c),
                ]
                for t, o, h, l, c in reader
            ]
        )
    return data


def windows(data):
    if data.ndim != 2 or data.shape[1] != 5 or len(data) < 1000:
        raise ValueError("Need at least 1000 closed M5 rows")
    t, o, h, l, c = data.T
    if not (
        np.isfinite(data).all()
        and (np.diff(t) > 0).all()
        and (t % 300 == 0).all()
        and (l > 0).all()
        and (l <= np.minimum(o, c)).all()
        and (h >= np.maximum(o, c)).all()
    ):
        raise ValueError("Invalid OHLC, order or alignment")
    # Include the previous close in the continuity check.
    idx = np.arange(W, len(t) - H)
    idx = idx[t[idx + H] - t[idx - W] == 300 * (W + H)]
    if len(idx) < 600:
        raise ValueError("Insufficient contiguous windows")
    features = np.stack([np.diff(c, prepend=c[0]), c - o, h - l, h - c, c - l], axis=1)
    x = features[idx[:, None] + np.arange(1 - W, 1)].astype("float32")
    y = c[idx[:, None] + np.arange(1, H + 1)] - c[idx, None]
    return idx, x, y


def split(idx):
    a, b = idx[int(0.6 * len(idx))], idx[int(0.8 * len(idx))]
    return idx + H < a, (idx >= a) & (idx + H < b), idx >= b


def train(name, x, y):
    if name == "flat":
        return lambda z: np.zeros((len(z), H))
    if name == "drift":
        return lambda z: z[:, :, 0].mean(1, keepdims=True) * np.arange(1, H + 1)
    if name in ("xgb", "lgb"):
        if name == "xgb":
            from xgboost import XGBRegressor as Model

            options = {"tree_method": "hist", "max_depth": 3}
        else:
            from lightgbm import LGBMRegressor as Model

            options = {"num_leaves": 8, "verbosity": -1}

        def tab(z):
            return np.column_stack(
                [
                    z[:, -1],
                    *[
                        f(z[:, -k:], axis=1)
                        for k in (3, 12, W)
                        for f in (np.mean, np.std)
                    ],
                ]
            )

        a = tab(x)
        models = [
            Model(
                n_estimators=60,
                learning_rate=0.05,
                n_jobs=2,
                random_state=42,
                **options,
            ).fit(a, target)
            for target in y.T
        ]

        def predict(z):
            b = tab(z)
            return np.column_stack(
                [
                    (
                        m.booster_.predict(b, num_threads=2)
                        if name == "lgb"
                        else m.predict(b)
                    )
                    for m in models
                ]
            )

        return predict
    import torch
    from torch import nn

    torch.manual_seed(42)
    torch.set_num_threads(2)

    class Network(nn.Module):
        def __init__(self):
            super().__init__()
            if name == "lstm":
                self.seq = nn.LSTM(x.shape[2], 16, batch_first=True)
            else:
                self.embed = nn.Linear(x.shape[2], 16)
                self.pos = nn.Parameter(torch.randn(1, W, 16) * 0.02)
                self.seq = nn.TransformerEncoderLayer(16, 2, 32, batch_first=True)
            self.head = nn.Linear(16, H)

        def forward(self, z):
            a = self.seq(z)[0] if name == "lstm" else self.seq(self.embed(z) + self.pos)
            return self.head(a[:, -1])

    mean = x.mean((0, 1))
    std = x.std((0, 1)).clip(0.0001)

    def tensor(z):
        return torch.from_numpy((z - mean) / std)

    model = Network()
    opt = torch.optim.AdamW(model.parameters(), lr=0.002)
    inputs, targets = tensor(x), torch.tensor(y, dtype=torch.float32)
    for _ in range(5):
        for batch in torch.randperm(len(x)).split(256):
            opt.zero_grad()
            loss = nn.functional.smooth_l1_loss(model(inputs[batch]), targets[batch])
            loss.backward()
            opt.step()
    model.eval()

    @torch.no_grad()
    def predict(z):
        return torch.cat(
            [model(tensor(b)) for b in np.array_split(z, 1 + len(z) // 512)]
        ).numpy()

    return predict


def score(data, idx, y, p, cost, *, threshold=None):
    if threshold is None:
        threshold = cost
    if p.shape != y.shape or not np.isfinite(p).all():
        raise ValueError("Invalid prediction")
    monthly = {}
    regimes = {k: dict(trades=0, net=0.0) for k in ("up", "down", "range")}
    pnl = []
    correct = []
    next_free = 0
    for i, move in zip(idx, p[:, -1]):
        month = datetime.fromtimestamp(data[i + H, 0], timezone.utc).strftime("%Y-%m")
        monthly.setdefault(month, 0.0)
        if i < next_free or abs(move) <= threshold:
            continue
        side = np.sign(move)
        gross = side * (data[i + H, 4] - data[i + 1, 1])
        pnl.append(float(gross - cost))
        correct.append(gross > 0)
        monthly[month] += pnl[-1]
        if i >= W:
            trail = data[i - W : i + 1, 4]
            ratio = (trail[-1] - trail[0]) / max(np.abs(np.diff(trail)).sum(), 1e-10)
            bucket = regimes[
                "up" if ratio > 0.3 else "down" if ratio < -0.3 else "range"
            ]
            bucket["trades"] += 1
            bucket["net"] += pnl[-1]
        next_free = i + H
    a = np.array(pnl)
    curve = np.cumsum([0.0, *pnl])
    losses = -a[a < 0].sum()
    return dict(
        windows=len(idx),
        mae=np.abs(p - y).mean(0).tolist(),
        direction=float(np.mean(np.sign(p[:, -1]) == np.sign(y[:, -1]))),
        trades=len(a),
        selected_direction=float(np.mean(correct)) if correct else None,
        win=float(np.mean(a > 0)) if len(a) else None,
        net=float(a.sum()),
        pf=float(a[a > 0].sum() / losses) if losses else None,
        drawdown=float((np.maximum.accumulate(curve) - curve).max()),
        monthly=monthly,
        regimes=regimes,
    )


def evaluate(data, names, cost):
    if not np.isfinite(cost) or cost <= 0:
        raise ValueError("Positive round-trip cost required")
    i, x, y = windows(data)
    tr, va, te = split(i)
    validation = {}
    best = None
    for name in dict.fromkeys(("flat", "drift", *names)):
        print("Validation", name, flush=True)
        predictor = train(name, x[tr], y[tr])
        vp = predictor(x[va])
        m = score(data, i[va], y[va], vp, cost)
        validation[name] = m
        # Freeze the candidate before looking at test outcomes.
        if name != "flat" and (best is None or m["net"] > validation[best]["net"]):
            best, chosen, calibration = name, predictor, vp
    pred = chosen(x[te])
    result = score(data, i[te], y[te], pred, cost)
    stress = score(data, i[te], y[te], pred, cost * 2, threshold=cost)
    flat = score(data, i[te], y[te], np.zeros_like(pred), cost)
    # Estimate P(close rises) using only validation frequencies by forecast quintile.
    probabilities = []
    brier = []
    for j in range(H):
        bins = np.unique(np.quantile(calibration[:, j], [0.2, 0.4, 0.6, 0.8]))
        group = np.searchsorted(bins, calibration[:, j])
        count = np.bincount(group, minlength=len(bins) + 1)
        up = np.bincount(group, weights=y[va, j] > 0, minlength=len(bins) + 1)
        freq = (up + 1) / (count + 2)
        bucket = np.searchsorted(bins, pred[:, j])
        probs = freq[bucket]
        probabilities.append(float(probs[-1]) if count[bucket[-1]] >= 50 else None)
        brier.append(float(np.mean((probs - (y[te, j] > 0)) ** 2)))
    return dict(
        brier=brier,
        status="RESEARCH ONLY",
        bars=len(data),
        gaps=int(np.sum(np.diff(data[:, 0]) != 300)),
        cost=cost,
        training=int(tr.sum()),
        validation=validation,
        selected=best,
        test=result,
        double_cost=stress,
        flat_test=flat,
        last_replay=dict(
            p_up=probabilities,
            origin_broker=datetime.fromtimestamp(
                data[i[-1], 0] + 300, timezone.utc
            ).isoformat()[:16],
            predicted=(data[i[-1], 4] + pred[-1]).tolist(),
            actual=data[i[-1] + 1 : i[-1] + H + 1, 4].tolist(),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("csv")
    parser.add_argument("--cost", required=True, type=float)
    parser.add_argument("--models", nargs="+", choices=MODELS[2:], default=MODELS[2:])
    args = parser.parse_args()
    data = load(args.csv)
    report = evaluate(data, args.models, args.cost)
    report["range"] = [
        datetime.fromtimestamp(t, timezone.utc).isoformat()[:16]
        for t in data[[0, -1], 0]
    ]
    out = Path("report.json")
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, indent=2, allow_nan=False))
    os.replace(tmp, out)
    from research_page import render

    Path("report.html").write_text(render(report), encoding="utf-8")
    print("Open report.html")
    for label in ("test", "double_cost", "flat_test"):
        print(label, {k: v for k, v in report[label].items() if k != "monthly"})
    print(
        "Selected",
        report["selected"],
        " | RESEARCH ONLY | quote USD/oz, no account sizing",
    )
