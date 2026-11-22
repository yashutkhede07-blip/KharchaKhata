# Plan 14-01 Summary: Expense Model, APIs & P&L Report Integration

## Objective
Implement shop operational expense tracking (`Expense` model, serializer, viewset) and incorporate total expenses into the P&L reports service to compute accurate net profit (`EXPN-01`).

## Changes Delivered
- **`backend/cashbook/models.py`**: Added `ExpenseCategory`, `ExpensePaymentMode`, and `Expense` model with fields `shop`, `category`, `amount_paise`, `date`, `payment_mode`, `notes`, `created_by`.
- **Migration**: Applied non-destructive migration `cashbook.0003_expense`.
- **`backend/cashbook/serializers.py`**: Added `ExpenseSerializer` and `CreateExpenseInputSerializer`.
- **`backend/cashbook/views.py`**: Added `ExpenseViewSet` with shop scoping, date range filtering, category filtering, and cashbook entry auto-creation on cash payments.
- **`backend/cashbook/urls.py`**: Registered `/api/cashbook/expenses/`.
- **`backend/reports/services.py`**: Updated `ReportCalculationService.get_sales_profit_summary` to aggregate expenses across the specified date range and compute `net_profit_paise = gross_profit_paise - total_expenses_paise`.
- **`backend/reports/generators.py`**: Updated Excel and PDF P&L report generators to include Operational Expenses and Net Profit rows.
