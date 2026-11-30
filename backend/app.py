"""
Expense Tracker API — Flask + MySQL.
"""
from datetime import datetime, date, timezone
from calendar import monthrange

from flask import Flask, jsonify, request
from flask_cors import CORS

from config import Config
from models import db, Category, Expense


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    db.init_app(app)
    CORS(app)

    with app.app_context():
        db.create_all()

    @app.route("/api/categories", methods=["GET"])
    def list_categories():
        rows = Category.query.order_by(Category.name).all()
        return jsonify([{"id": c.id, "name": c.name} for c in rows])

    @app.route("/api/categories", methods=["POST"])
    def create_category():
        data = request.get_json() or {}
        name = (data.get("name") or "").strip()
        if not name:
            return jsonify({"error": "name required"}), 400
        if Category.query.filter_by(name=name).first():
            return jsonify({"error": "Category already exists"}), 409
        c = Category(name=name)
        db.session.add(c)
        db.session.commit()
        return jsonify({"id": c.id, "name": c.name}), 201

    @app.route("/api/categories/<int:cid>", methods=["DELETE"])
    def delete_category(cid):
        c = db.session.get(Category, cid)
        if not c:
            return jsonify({"error": "not found"}), 404
        Expense.query.filter_by(category_id=cid).update({"is_deleted": 1, "category_id": None})
        db.session.delete(c)
        db.session.commit()
        return jsonify({"ok": True})

    @app.route("/api/expenses", methods=["GET"])
    def list_expenses():
        try:
            page = max(1, int(request.args.get("page", 1)))
            per_page = max(1, min(int(request.args.get("per_page", 10)), 50))
        except (TypeError, ValueError):
            page = 1
            per_page = 10
        offset = (page - 1) * per_page
        q = Expense.query.filter(Expense.is_deleted == 0)
        rows = q.order_by(Expense.expense_date.desc(), Expense.id.desc()).offset(offset).limit(per_page).all()
        total = Expense.query.filter(Expense.is_deleted == 0).count()
        return jsonify(
            {
                "items": [
                    {
                        "id": e.id,
                        "category_id": e.category_id,
                        "category_name": e.category.name if e.category else "",
                        "amount": str(e.amount),
                        "description": e.description or "",
                        "expense_date": e.expense_date.isoformat() if e.expense_date else None,
                    }
                    for e in rows
                ],
                "page": page,
                "per_page": per_page,
                "total": total,
            }
        )

    @app.route("/api/expenses", methods=["POST"])
    def create_expense():
        data = request.get_json() or {}
        category_id = data.get("category_id")
        amount = data.get("amount")
        description = data.get("description") or ""
        expense_date = data.get("expense_date")
        if category_id is None or category_id == "" or amount is None or not expense_date:
            return jsonify({"error": "category_id, amount, expense_date required"}), 400

        try:
            cid = int(category_id)
        except (TypeError, ValueError):
            return jsonify({"error": "invalid category"}), 400

        if not db.session.get(Category, cid):
            return jsonify({"error": "invalid category"}), 400

        try:
            amount_val = float(amount)
            if amount_val <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "amount must be a positive number"}), 400

        try:
            exp_date = datetime.strptime(str(expense_date)[:10], "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return jsonify({"error": "invalid date format (YYYY-MM-DD expected)"}), 400

        e = Expense(
            category_id=cid,
            amount=f"{amount_val:.2f}",
            description=str(description)[:512],
            expense_date=exp_date,
        )
        db.session.add(e)
        db.session.commit()
        return (
            jsonify(
                {
                    "id": e.id,
                    "category_id": e.category_id,
                    "amount": str(e.amount),
                    "description": e.description,
                    "expense_date": e.expense_date.isoformat(),
                }
            ),
            201,
        )

    @app.route("/api/expenses/<int:eid>", methods=["DELETE"])
    def delete_expense(eid):
        e = db.session.get(Expense, eid)
        if not e:
            return jsonify({"error": "not found"}), 404
        if e.is_deleted == 1:
            return jsonify({"error": "already deleted"}), 404
        e.is_deleted = 1
        db.session.commit()
        return jsonify({"ok": True})

    @app.route("/api/reports/monthly", methods=["GET"])
    def report_monthly():
        today = datetime.now(timezone.utc).date()
        try:
            year = int(request.args.get("year", today.year))
            month = int(request.args.get("month", today.month))
            if not (1 <= month <= 12) or not (1900 <= year <= 2100):
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "invalid year or month"}), 400

        start = date(year, month, 1)
        last_day = monthrange(year, month)[1]
        end = date(year, month, last_day)
        active = Expense.query.filter(
            Expense.expense_date >= start,
            Expense.expense_date <= end,
            Expense.is_deleted == 0,
        ).all()
        by_cat = {}
        for e in active:
            key = e.category_id
            if key is None:
                continue
            if key not in by_cat:
                by_cat[key] = {
                    "category_id": key,
                    "category_name": e.category.name if e.category else "",
                    "total": 0.0,
                }
            try:
                by_cat[key]["total"] += float(e.amount)
            except (TypeError, ValueError):
                pass
        series = [
            {"category_name": v["category_name"], "total": round(v["total"], 2)}
            for v in by_cat.values()
        ]
        return jsonify(
            {
                "year": year,
                "month": month,
                "by_category": series,
                "category_totals_for_chart": [{"name": x["category_name"], "amt": x["total"]} for x in series],
            }
        )

    @app.route("/api/reports/monthly-trend", methods=["GET"])
    def report_monthly_trend():
        now = datetime.now(timezone.utc).date()
        buckets = []
        for i in range(5, -1, -1):
            total_months = now.year * 12 + now.month - 1 - i
            y, m = total_months // 12, total_months % 12 + 1
            start = date(y, m, 1)
            last = monthrange(y, m)[1]
            ed = date(y, m, last)
            rows = Expense.query.filter(
                Expense.expense_date >= start,
                Expense.expense_date <= ed,
                Expense.is_deleted == 0,
            ).all()
            s = sum(float(x.amount) for x in rows if x.amount)
            buckets.append({"period": f"{y}-{m:02d}", "spend": round(s, 2)})
        return jsonify({"trend_rows": buckets})

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=True)
