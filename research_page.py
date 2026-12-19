"""Offline local report. No external requests or account details."""


def render(r):
    def fmt(x, pct=False):
        if x is None:
            return "—"
        return f"{x:.1%}" if pct else f"{x:,.3f}"

    def table(headers, rows):
        return (
            "<div><table><thead><tr>"
            + "".join(f"<th>{h}</th>" for h in headers)
            + "</tr></thead><tbody>"
            + "".join(
                "<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows
            )
            + "</tbody></table></div>"
        )

    a, b = r["test"], r["double_cost"]
    last = r["last_replay"]

    def row(name, m):
        return [
            name,
            m["trades"],
            fmt(m["selected_direction"], True),
            fmt(m["win"], True),
            fmt(m["net"]),
            fmt(m["pf"]),
            fmt(m["drawdown"]),
            fmt(m["mae"][-1]),
        ]

    headers = [
        "مدل / سناریو",
        "معامله",
        "جهت درست",
        "برد خالص",
        "خالص",
        "ضریب سود",
        "افت بسته‌شده",
        "خطای ۲۵ دقیقه",
    ]
    reason = []
    if r["validation"][r["selected"]]["net"] <= 0:
        reason.append("مدل در اعتبارسنجی از حالت بدون معامله بهتر نبود.")
    if a["trades"] < 100:
        reason.append("تعداد معاملات آزمون کمتر از ۱۰۰ است.")
    if b["net"] <= 0:
        reason.append("با دو برابر شدن هزینه، سود خالص مثبت نیست.")
    if a["mae"][-1] >= r["flat_test"]["mae"][-1]:
        reason.append("خطای ۲۵ دقیقه از فرض ثابت ماندن قیمت کمتر نیست.")
    return f"""<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>آزمون طلا</title>
<style>body{{background:#0b141e;color:#e3edf6;max-width:1080px;margin:auto;padding:4vw;font:16px/1.95 Tahoma,sans-serif}}h1,h2,strong{{color:#f5cf84}}h2{{margin:30px 0 8px;font-size:19px}}p{{color:#b7c8d8}}div{{overflow:auto;border-radius:12px;background:#142332}}table{{border-collapse:collapse;width:100%;white-space:nowrap}}th,td{{padding:10px 14px;text-align:center;border-bottom:1px solid #263949}}td{{direction:ltr;font-variant-numeric:tabular-nums}}th{{color:#85dfce;font-weight:400}}small{{color:#91abbd}}</style>
<small>AMIR &nbsp; / &nbsp; XAUUSD_l &nbsp; • &nbsp; M5</small>
<h1>آزمون تاریخی طلا</h1>
<p>از <bdi>{r["range"][0]}</bdi> تا <bdi>{r["range"][1]}</bdi> به وقت بروکر • {r["bars"]:,} کندل • {r["gaps"]} فاصلهٔ زمانی</p>
<strong>فقط برای پژوهش • بدون سیگنال زنده</strong>
<p>{" ".join(reason)}</p>
<h2>آزمون نهایی مدل {r["selected"]} روی {a["windows"]:,} نمونه</h2>
<p>تمام مبالغ به دلار به‌ازای یک اونس هستند. هزینهٔ فرضی هر رفت‌وبرگشت {r["cost"]:.3f} است. افت سرمایه فقط هنگام بسته شدن معامله اندازه‌گیری شده است.</p>
{table(headers, [row("هزینهٔ پایه", a), row("هزینهٔ دوبرابر", b), row("قیمت ثابت", r["flat_test"])])}
<h2>نتیجه به تفکیک روند دو ساعت گذشته</h2>
{table(["روند", "معامله", "خالص"], [[label, a["regimes"][k]["trades"], fmt(a["regimes"][k]["net"])] for k, label in [("up", "صعودی"), ("down", "نزولی"), ("range", "خنثی")]])}
<h2>نتیجهٔ ماهانهٔ آزمون</h2>
{table(["ماه میلادی", "خالص", "خالص با هزینهٔ دوبرابر"], [[k, fmt(v), fmt(b["monthly"][k])] for k, v in a["monthly"].items()])}
<p>ماه اول و آخر ممکن است ناقص باشند. این اعداد سود حساب شما نیستند.</p>
<h2>بازپخش آخرین پیش‌بینی • <bdi>{last["origin_broker"]}</bdi></h2>
{table(["دقیقه بعد", "پیش‌بینی", "واقعی", "احتمال رشد", "میانگین خطای مطلق", "امتیاز بریر"], [[5 * (j + 1), fmt(last["predicted"][j]), fmt(last["actual"][j]), fmt(last["p_up"][j], True), fmt(a["mae"][j]), fmt(r["brier"][j])] for j in range(5)])}
<p>احتمال رشد قیمت نسبت به قیمت مبدأ از فراوانی رشد در دادهٔ اعتبارسنجی تخمین زده شده است. خطا و امتیاز بریر برای کل آزمون هستند و مقدار کمتر بهتر است.</p>
<h2>مقایسه در بخش اعتبارسنجی</h2>
{table(headers, [row(k, m) for k, m in r["validation"].items()])}
<p>مدل دارای بالاترین نتیجهٔ خالص بین روش‌های متحرک برای آزمون انتخاب شد. خط تیره یعنی مقدار قابل محاسبه نیست یا نمونه کافی نیست.</p></html>"""
