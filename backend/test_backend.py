import os
import unittest
from datetime import date

# Set in-memory sqlite before loading config
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app import create_app
from models import db, Category, Expense


class ExpenseTrackerTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def test_category_creation_and_listing(self):
        # Create category
        res = self.client.post("/api/categories", json={"name": "Food"})
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        self.assertEqual(data["name"], "Food")

        # Duplicate category
        res = self.client.post("/api/categories", json={"name": "Food"})
        self.assertEqual(res.status_code, 409)

        # List categories
        res = self.client.get("/api/categories")
        self.assertEqual(res.status_code, 200)
        items = res.get_json()
        self.assertEqual(len(items), 1)

    def test_bug_3_amount_validation(self):
        # Create category
        res = self.client.post("/api/categories", json={"name": "Utilities"})
        cid = res.get_json()["id"]

        # String non-numeric amount
        res = self.client.post(
            "/api/expenses",
            json={"category_id": cid, "amount": "abc", "expense_date": "2026-03-01"},
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("amount must be a positive number", res.get_json()["error"])

        # Negative amount
        res = self.client.post(
            "/api/expenses",
            json={"category_id": cid, "amount": "-15.00", "expense_date": "2026-03-01"},
        )
        self.assertEqual(res.status_code, 400)

        # Zero amount
        res = self.client.post(
            "/api/expenses",
            json={"category_id": cid, "amount": "0", "expense_date": "2026-03-01"},
        )
        self.assertEqual(res.status_code, 400)

        # Valid positive amount
        res = self.client.post(
            "/api/expenses",
            json={"category_id": cid, "amount": "45.50", "expense_date": "2026-03-01"},
        )
        self.assertEqual(res.status_code, 201)

    def test_bug_1_and_bug_2_pagination_and_soft_delete(self):
        # Create category
        res = self.client.post("/api/categories", json={"name": "Shopping"})
        cid = res.get_json()["id"]

        # Insert 15 expenses
        for i in range(1, 16):
            self.client.post(
                "/api/expenses",
                json={
                    "category_id": cid,
                    "amount": f"{i}.00",
                    "description": f"Expense {i}",
                    "expense_date": f"2026-03-{i:02d}",
                },
            )

        # Page 1 (per_page=10) should return first 10 expenses (BUG 1)
        res = self.client.get("/api/expenses?page=1&per_page=10")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(len(data["items"]), 10)
        self.assertEqual(data["total"], 15)
        # Verify first item on page 1 is the latest expense (Expense 15)
        self.assertEqual(data["items"][0]["description"], "Expense 15")

        # Page 2 should return remaining 5 expenses
        res = self.client.get("/api/expenses?page=2&per_page=10")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(len(data["items"]), 5)

        # Delete an expense (BUG 2)
        eid = data["items"][0]["id"]
        del_res = self.client.delete(f"/api/expenses/{eid}")
        self.assertEqual(del_res.status_code, 200)

        # Check total count and list excludes soft-deleted expense
        res = self.client.get("/api/expenses?page=1&per_page=10")
        data = res.get_json()
        self.assertEqual(data["total"], 14)
        ids = [item["id"] for item in data["items"]]
        self.assertNotIn(eid, ids)

        # Double delete check (BUG 15)
        del_res2 = self.client.delete(f"/api/expenses/{eid}")
        self.assertEqual(del_res2.status_code, 404)
        self.assertEqual(del_res2.get_json()["error"], "already deleted")

    def test_bug_4_and_bug_14_category_delete_and_orphaned_chart(self):
        # Create 2 categories
        res1 = self.client.post("/api/categories", json={"name": "Groceries"})
        cid1 = res1.get_json()["id"]
        res2 = self.client.post("/api/categories", json={"name": "Transport"})
        cid2 = res2.get_json()["id"]

        # Add expenses to both
        self.client.post(
            "/api/expenses",
            json={"category_id": cid1, "amount": "100.00", "expense_date": "2026-03-05"},
        )
        self.client.post(
            "/api/expenses",
            json={"category_id": cid2, "amount": "50.00", "expense_date": "2026-03-06"},
        )

        # Monthly report before delete
        res = self.client.get("/api/reports/monthly?year=2026&month=3")
        self.assertEqual(res.status_code, 200)
        report = res.get_json()
        self.assertEqual(len(report["by_category"]), 2)

        # Delete category 1 (BUG 4)
        del_cat_res = self.client.delete(f"/api/categories/{cid1}")
        self.assertEqual(del_cat_res.status_code, 200)

        # Category is gone
        cat_list = self.client.get("/api/categories").get_json()
        self.assertEqual(len(cat_list), 1)
        self.assertEqual(cat_list[0]["name"], "Transport")

        # Monthly report should NOT show orphaned expenses under blank category (BUG 14)
        res = self.client.get("/api/reports/monthly?year=2026&month=3")
        report = res.get_json()
        cat_names = [c["category_name"] for c in report["by_category"]]
        self.assertNotIn("", cat_names)
        self.assertEqual(len(report["by_category"]), 1)
        self.assertEqual(report["by_category"][0]["category_name"], "Transport")

    def test_monthly_trend_report(self):
        # Create category
        res = self.client.post("/api/categories", json={"name": "Office"})
        cid = res.get_json()["id"]

        today = date.today()
        self.client.post(
            "/api/expenses",
            json={
                "category_id": cid,
                "amount": "200.00",
                "expense_date": today.strftime("%Y-%m-%d"),
            },
        )

        res = self.client.get("/api/reports/monthly-trend")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("trend_rows", data)
        self.assertEqual(len(data["trend_rows"]), 6)
        current_period = today.strftime("%Y-%m")
        matched = [r for r in data["trend_rows"] if r["period"] == current_period]
        self.assertTrue(len(matched) > 0)
        self.assertGreaterEqual(matched[0]["spend"], 200.0)


if __name__ == "__main__":
    unittest.main()
