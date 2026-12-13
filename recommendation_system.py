"""DineSync AI Phase 11: explainable, local, data-driven food recommendations."""
import math
import time
from contextlib import closing
from flask import Response, redirect, render_template, request, session, url_for

VEG_CHOICES = ("Any", "Veg", "Non-Veg")
MAIN_CATEGORIES = {"Main Course", "Pizza", "Burgers", "Momos", "Pasta"}

def bounded_int(raw, default, low, high):
    try:
        value = int(raw)
    except (ValueError, TypeError):
        return default
    return min(high, max(low, value))


def rank_foods(foods, popular, personal, budget, preference, max_minutes):
    """Filter hard constraints, then score with popularity/history/time/value."""
    eligible = [
        dict(item) for item in foods
        if item["available"] == 1 and 0 < item["price"] <= budget
        and 0 < item["prep_time"] <= max_minutes
        and (preference == "Any" or item["food_type"] == preference)
    ]
    pop_max = max((popular.get(f["name"], 0) for f in eligible), default=0)
    own_max = max((personal.get(f["name"], 0) for f in eligible), default=0)
    for food in eligible:
        pop = popular.get(food["name"], 0)
        own = personal.get(food["name"], 0)
        # Log scaling prevents one popular item from dominating all suggestions.
        pop_score = math.log1p(pop) / math.log1p(pop_max) if pop_max else 0
        own_score = math.log1p(own) / math.log1p(own_max) if own_max else 0
        speed = 1 - food["prep_time"] / max_minutes
        value = 1 - food["price"] / budget
        signals = [(0.20, speed), (0.20, value)]
        if pop_max:
            signals.append((0.40, pop_score))
        if own_max:
            signals.append((0.35, own_score))
        food["score"] = sum(w*s for w,s in signals) / sum(w for w,_ in signals)
        reasons = []
        if own:
            reasons.append(f"You previously bought {own} in the last 90 days")
        if pop:
            reasons.append(f"{pop} sold in the last 30 days")
        reasons.append(f"Listed preparation: {food['prep_time']} min")
        food["reasons"] = reasons
    return sorted(eligible, key=lambda f: (-f["score"], f["price"], f["id"]))


def plan_group(ranked, budget, people, fits=None):
    """Find one listed main dish per guest; allow two different mains.
    Use deterministic bounded search, not a claim about serving sizes.
    """
    mains = [f for f in ranked if f["category"] in MAIN_CATEGORIES]
    if not mains:
        return None
    # Limit search to the strongest candidates and a few inexpensive fallbacks.
    candidates = {f["id"]: f for f in mains[:24]}
    for f in sorted(mains, key=lambda f: (f["price"], f["id"]))[:8]:
        candidates.setdefault(f["id"], f)
    choices = list(candidates.values())
    best, best_key = None, None

    def consider(rows):
        nonlocal best, best_key
        total = sum(f["price"] * q for f,q in rows)
        if total > budget or (fits is not None and not fits({f["id"]: q for f,q in rows})):
            return
        score = sum(f["score"] * q for f,q in rows) / people
        if len(rows) > 1:
            score += 0.035  # Small variety preference, not a price maximizer.
        key = (round(score, 9), -total)
        if best_key is None or key > best_key:
            best_key = key
            best = {"items": [{"food": f, "quantity": q, "subtotal": q*f["price"]}
                              for f,q in rows], "total": total,
                    "remaining": budget-total,
                    "prep": max(f["prep_time"] for f,q in rows)}
    for i, first in enumerate(choices):
        consider([(first, people)])
        for second in choices[i+1:]:
            for qty in range(1, people):
                consider([(first, qty), (second, people-qty)])
    if best is None:
        return None
    # Offer extras independently; together, they still fit the remaining budget.
    extras = []
    left = best["remaining"]
    combo_cart = {i["food"]["id"]: i["quantity"] for i in best["items"]}
    for category in ("Beverages", "Desserts"):
        extra = next((f for f in ranked
                      if f["category"] == category and f["price"] <= left
                      and (fits is None or fits({**combo_cart, f["id"]: combo_cart.get(f["id"], 0)+1}))), None)
        if extra:
            extras.append(extra)
            combo_cart[extra["id"]] = combo_cart.get(extra["id"],0)+1
            left -= extra["price"]
    best["extras"] = extras
    best["total_with_extras"] = best["total"] + sum(f["price"] for f in extras)
    return best


def install_recommendations(app, get_db):
    @app.get("/customer/recommendations")
    def customer_recommendations():
        with closing(get_db()) as conn:
            conn.execute("BEGIN")
            if session.get("auth_type") != "email" or not session.get("dining_session"):
                return redirect(url_for("table_login"))
            user = conn.execute("SELECT id,name,avatar FROM users WHERE id=?",
                                (session.get("user_id"),)).fetchone()
            table = conn.execute("""
                SELECT number FROM dining_tables WHERE number=? AND active_session=?
            """, (session.get("dining_table"),session.get("dining_session"))).fetchone()
            if user is None or table is None:
                return redirect(url_for("table_login"))

            budget = bounded_int(request.args.get("budget"), 600, 1, 100000)
            people = bounded_int(request.args.get("people"), 2, 1, 8)
            minutes = bounded_int(request.args.get("minutes"), 30, 1, 180)
            preference = request.args.get("preference", "Any")
            if preference not in VEG_CHOICES:
                preference = "Any"
            use_history = request.args.get("personal") == "yes"
            foods = conn.execute("""
                SELECT id,name,category,price,food_type,prep_time,image,available
                FROM food_menu WHERE available=1 ORDER BY id
            """).fetchall()
            cutoff = int(time.time()) - 30*86400
            popular = {r["food_name"]: r["qty"] for r in conn.execute("""
                SELECT i.food_name,SUM(i.quantity) AS qty
                FROM restaurant_bill_items i
                JOIN restaurant_bills b ON b.id=i.bill_id
                WHERE b.paid_at>=? GROUP BY i.food_name
            """, (cutoff,))}
            personal = {}
            if use_history:
                personal = {r["food_name"]: r["qty"] for r in conn.execute("""
                    SELECT i.food_name,SUM(i.quantity) AS qty
                    FROM restaurant_bill_items i
                    JOIN restaurant_bills b ON b.id=i.bill_id
                    JOIN food_orders o ON o.id=i.order_id
                    WHERE o.customer_id=? AND b.paid_at>=?
                    GROUP BY i.food_name
                """, (user["id"],int(time.time())-90*86400))}
            # When Phase 13 is installed, exclude stock-blocked dishes and check
            # the entire combo (including shared ingredients and optional extras).
            # Without inventory configured, Phase 11 retains its old behaviour.
            fits = None
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventory_ingredients'").fetchone():
                from inventory_system import stock_snapshot, stock_fits
                snapshot = stock_snapshot(conn)
                def fits(cart):
                    return stock_fits(snapshot,cart)
                foods = [food for food in foods if fits({food["id"]:1})]
            ranked = rank_foods(foods,popular,personal,budget,preference,minutes)
            plan = plan_group(ranked,budget,people,fits=fits)
        return Response(render_template("recommendations.html",
            name=user["name"], avatar=user["avatar"], table=table["number"],
            budget=budget, people=people, minutes=minutes, preference=preference,
            use_history=use_history, has_history=bool(personal), ranked=ranked[:8],
            plan=plan, choices=VEG_CHOICES),
            mimetype="text/html", headers={"Cache-Control":"private, no-store"})
