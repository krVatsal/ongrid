import os
from datetime import date, timedelta
from app import create_app
from models import db, Category, Expense

app = create_app()

with app.app_context():
    db.create_all()
    if Category.query.count() == 0:
        categories = [
            Category(name="Food & Dining"),
            Category(name="Rent & Housing"),
            Category(name="Utilities"),
            Category(name="Transport"),
            Category(name="Entertainment"),
        ]
        db.session.add_all(categories)
        db.session.commit()
        print("Default categories seeded.")

    if Expense.query.count() == 0:
        today = date.today()
        cats = {c.name: c.id for c in Category.query.all()}
        
        sample_expenses = [
            Expense(category_id=cats["Food & Dining"], amount="45.50", description="Dinner with team", expense_date=today),
            Expense(category_id=cats["Transport"], amount="18.00", description="Cab ride", expense_date=today - timedelta(days=1)),
            Expense(category_id=cats["Utilities"], amount="85.20", description="Electricity bill", expense_date=today - timedelta(days=3)),
            Expense(category_id=cats["Food & Dining"], amount="12.30", description="Coffee and snacks", expense_date=today - timedelta(days=5)),
            Expense(category_id=cats["Entertainment"], amount="30.00", description="Movie ticket", expense_date=today - timedelta(days=7)),
            Expense(category_id=cats["Rent & Housing"], amount="850.00", description="Monthly apartment rent", expense_date=today.replace(day=1)),
            Expense(category_id=cats["Food & Dining"], amount="65.00", description="Weekly groceries", expense_date=today - timedelta(days=35)),
            Expense(category_id=cats["Utilities"], amount="75.00", description="Internet subscription", expense_date=today - timedelta(days=40)),
            Expense(category_id=cats["Transport"], amount="22.50", description="Train ticket", expense_date=today - timedelta(days=65)),
        ]
        db.session.add_all(sample_expenses)
        db.session.commit()
        print("Sample expenses seeded.")
