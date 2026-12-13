"""DineSync AI: transparent statistical sales and demand forecasts, no external APIs."""
import math
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from statistics import mean

from flask import render_template, request, session

IST = timezone(timedelta(hours=5, minutes=30))
MIN_DAYS = 7
MIN_POSITIVE_DAYS = 3


def money(value):
    return "—" if value is None else f"₹{round(value):,}"


def fit_predict(values, method, horizon):
    """Predict nonnegative values horizon days beyond the final observation."""
    if method == "Recent average":
        return mean(values[-7:])
    n = len(values)
    xbar = (n - 1) / 2
    ybar = mean(values)
    denominator = sum((i-xbar)**2 for i in range(n))
    slope = sum((i-xbar)*(y-ybar) for i,y in enumerate(values)) / denominator if denominator else 0
    return max(0.0, ybar + slope*(n-1+horizon-xbar))


def select_and_forecast(values):
    """Choose linear regression or a 7-day moving average by rolling validation."""
    if len(values) < MIN_DAYS or sum(v > 0 for v in values) < MIN_POSITIVE_DAYS:
        return None
    methods = ("Recent average", "Linear regression")
    # Each validation prediction uses only earlier observations, not future data.
    origins = range(max(4,len(values)-7),len(values))
    scores = {m: mean(abs(fit_predict(values[:i],m,1)-values[i]) for i in origins)
              for m in methods}
    chosen = min(methods, key=lambda m: scores[m])
    # Observations end yesterday. Forecast starts tomorrow, skipping today's partial day.
    return {"method":chosen, "mae":scores[chosen],
            "validation_days":len(origins),
            "predictions":[fit_predict(values,chosen,h) for h in range(2,9)]}


def get_history(conn, today):
    cutoff = today - timedelta(days=60)
    start = datetime.combine(cutoff, datetime.min.time(), tzinfo=IST)
    end = datetime.combine(today+timedelta(days=1), datetime.min.time(), tzinfo=IST)
    args = (int(start.timestamp()),int(end.timestamp()))
    sales = defaultdict(float)
    bills = defaultdict(int)
    for row in conn.execute("SELECT paid_at,total FROM restaurant_bills WHERE paid_at>=? AND paid_at<?",args):
        day = datetime.fromtimestamp(row["paid_at"],IST).date()
        sales[day] += row["total"]
        bills[day] += 1
    demand = defaultdict(lambda:defaultdict(int))
    for row in conn.execute("""
        SELECT b.paid_at,i.food_name,i.quantity
        FROM restaurant_bill_items i JOIN restaurant_bills b ON b.id=i.bill_id
        WHERE b.paid_at>=? AND b.paid_at<?
    """,args):
        demand[row["food_name"]][datetime.fromtimestamp(row["paid_at"],IST).date()] += row["quantity"]
    # Unknown days before the first recorded bill are never counted as zero.
    first = min(bills,default=today)
    days = [(first+timedelta(days=i)) for i in range((today-first).days)]
    return days,sales,bills,demand


def demo_history(today):
    # Clearly labelled fixed example only. Never create fake database records.
    days = [today-timedelta(days=n) for n in range(21,0,-1)]
    sales = {day:1800+95*i+[0,180,-150,260,-70,400,550][i%7] for i,day in enumerate(days)}
    bills = {day:8+i//3 for i,day in enumerate(days)}
    demand = {
        "Paneer Tikka":{d:4+i//4+(i%3) for i,d in enumerate(days)},
        "Chicken Biryani":{d:6+i//5+(i%2) for i,d in enumerate(days)},
        "Veg Burger":{d:3+(i%4) for i,d in enumerate(days)},
        "White Sauce Pasta":{d:2+(i%3) for i,d in enumerate(days)},
    }
    sales[today]=840
    bills[today]=3
    return days,sales,bills,demand


def inventory_projection(conn, dish_rows):
    """Estimate recipe needs for unique currently enabled dishes with forecasts."""
    menu = defaultdict(list)
    for r in conn.execute("SELECT id,name,available FROM food_menu"):
        menu[r["name"]].append(dict(r))
    ingredients = {r["id"]:dict(r) for r in conn.execute(
        "SELECT id,name,unit,stock FROM inventory_ingredients")}
    recipes = defaultdict(list)
    for r in conn.execute("SELECT menu_id,ingredient_id,quantity FROM inventory_recipes"):
        recipes[r["menu_id"]].append(dict(r))
    needs = defaultdict(int)
    matched = 0
    skipped = []
    for dish in dish_rows:
        candidates = menu.get(dish["name"],[])
        if dish["estimate"] is None or len(candidates)!=1 or not candidates[0]["available"]:
            skipped.append(dish["name"])
            continue
        recipe = recipes.get(candidates[0]["id"],[])
        if not recipe or any(r["ingredient_id"] not in ingredients for r in recipe):
            skipped.append(dish["name"])
            continue
        matched += 1
        for r in recipe:
            needs[r["ingredient_id"]] += r["quantity"]*dish["estimate"]
    rows = []
    for ingredient_id, expected in needs.items():
        i = ingredients[ingredient_id]
        rows.append({"name":i["name"],"unit":i["unit"],"stock":i["stock"],
                     "expected":expected,"shortfall":max(0,expected-i["stock"])})
    rows.sort(key=lambda r:(not bool(r["shortfall"]),r["name"].lower()))
    return rows,matched,skipped


def build_report(conn, today=None, demo=False):
    today=today or datetime.now(IST).date()
    days,sales,bills,demand = demo_history(today) if demo else get_history(conn,today)
    actual=[sales.get(day,0) for day in days]
    model=select_and_forecast(actual)
    history=[{"label":day.strftime("%d %b"),"weekday":day.strftime("%a"),"amount":sales.get(day,0)}
             for day in days[-7:]]
    predictions=[{"label":(today+timedelta(days=i+1)).strftime("%d %b"),
                  "weekday":(today+timedelta(days=i+1)).strftime("%a"),
                  "amount":round(max(0,v))} for i,v in enumerate(model["predictions"])] if model else []
    # Read current menu photo metadata only; names must match uniquely.
    photos=defaultdict(list)
    for row in conn.execute("SELECT name,image FROM food_menu") if conn is not None else ():
        photos[row["name"]].append(row["image"])
    dish_rows=[]
    for name,data in demand.items():
        actual_qty=[data.get(day,0) for day in days]
        dish_model=select_and_forecast(actual_qty) if model else None
        dish_rows.append({"name":name,"image":photos[name][0] if len(photos.get(name,[]))==1 else None,
                          "sold":sum(actual_qty),"today":data.get(today,0),
                          "positive_days":sum(n>0 for n in actual_qty),
                          "estimate":math.ceil(sum(dish_model["predictions"])) if dish_model else None,
                          "method":dish_model["method"] if dish_model else None})
    dish_rows.sort(key=lambda r:(r["estimate"] is None,-(r["estimate"] or 0),-(r["sold"]+r["today"]),r["name"]))
    stock,matched,skipped=([],0,[]) if demo or not model else inventory_projection(conn,dish_rows)
    peak=max([r["amount"] for r in history+predictions]+[1])
    for row in history+predictions:
        row["pct"]=round(100*row["amount"]/peak,2)
    previous_total=sum(row["amount"] for row in history) if len(history)==7 else None
    next_total=sum(row["amount"] for row in predictions) if predictions else None
    best_day=max(predictions,key=lambda row:row["amount"]) if predictions else None
    change_pct=round((next_total/previous_total-1)*100,1) if next_total is not None and previous_total else None
    top_dishes=[row for row in dish_rows if row["estimate"] is not None][:3]
    calendar=predictions or [{"label":(today+timedelta(days=i+1)).strftime("%d %b"),
                              "weekday":(today+timedelta(days=i+1)).strftime("%a"),"amount":None} for i in range(7)]
    return {
        "previous_total":previous_total,"best_day":best_day,"change_pct":change_pct,"top_dishes":top_dishes,"calendar":calendar,
        "demo":demo,"today":today.strftime("%d %b %Y"),"today_sales":sales.get(today,0),
        "today_bills":bills.get(today,0),"history_days":len(days),"positive_days":sum(v>0 for v in actual),
        "history":history,"predictions":predictions,"model":model,
        "total_prediction":sum(r["amount"] for r in predictions) if model else None,
        "average_prediction":mean(r["amount"] for r in predictions) if predictions else None,
        "dish_rows":dish_rows,"stock":stock,"matched":matched,"skipped":skipped,
        "period":f"{(today+timedelta(days=1)):%d %b} – {(today+timedelta(days=7)):%d %b %Y}",
    }


def install_forecast(app,get_db,role_required):
    @app.get("/admin/forecast")
    @role_required("admin")
    def admin_forecast():
        demo=request.args.get("demo")=="1"
        with closing(get_db()) as conn:
            # A read snapshot only; demo mode reads menu photos but never transaction data.
            conn.execute("BEGIN")
            report=build_report(conn,demo=demo)
        return render_template("forecast_dashboard.html",name=session["staff_name"],
                               r=report,money=money),200,{"Cache-Control":"no-store"}
