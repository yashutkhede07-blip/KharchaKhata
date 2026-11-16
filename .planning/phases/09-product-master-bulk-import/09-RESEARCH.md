# Research: Phase 9 — Product Master & Bulk Import

## Phase Scope
- Requirements: `PROD-01`, `PROD-02`, `PROD-03`, `PROD-04`, `PROD-05`, `PROD-06`
- Goal: Expand the product data model to include dual-language naming (English and Hindi), standardized retail categories, brands, variants/flavors, pack sizes, standard units (`pc`, `pack`, `kg`, `ltr`), pricing (cost/selling/MRP), GST/HSN, parent-child variant architecture with independent prices and stock, quick-item grid with owner reordering, bulk Excel/CSV import with pre-commit preview, immutable price change history, and strict soft-deactivation.

## Critical Design Decisions & Technical Constraints

### 1. Schema Expansion Without Dropping Columns
- Constraint: **Never drop a column.**
- The existing `Item` model has `name`, `category`, `selling_price_paise`, `cost_price_paise`, `is_quick_add`, `quick_add_order`, `barcode`, `unit`.
- We add:
  - `name_en` (`CharField(max_length=150, blank=True, default='')`)
  - `name_hi` (`CharField(max_length=150, blank=True, default='')`)
  - `brand` (`CharField(max_length=100, blank=True, default='')`)
  - `variant_flavor` (`CharField(max_length=100, blank=True, default='')`)
  - `pack_size` (`CharField(max_length=50, blank=True, default='')`)
  - Standardized `unit` choices: `pc`, `pack`, `kg`, `ltr`
  - `mrp_paise` (`BigIntegerField(null=True, blank=True)`)
  - `hsn_code` (`CharField(max_length=20, blank=True, default='')`)
  - Standard Category enum or normalized category mapping:
    - `Cigarette`, `Cold Drink`, `Chips`, `Biscuit`, `Maggi and Snacks`, `Prepared Food`, `Chai`, `Others`
  - Unique barcode per shop: `models.UniqueConstraint(fields=['shop', 'barcode'], condition=~models.Q(barcode=''), name='unique_shop_item_barcode')`
- Backward compatibility:
  - In `Item.save()`, if `name_en` is set and `name` is blank, copy `name_en` to `name`. If `name` is provided, sync `name_en` if blank. All existing code accessing `item.name` continues to function seamlessly.

### 2. ProductPriceHistory Model
- Tracks all price mutations with audit details:
  - `item`: ForeignKey to `Item`
  - `variant`: ForeignKey to `ItemVariant` (nullable)
  - `old_price_paise`: BigIntegerField
  - `new_price_paise`: BigIntegerField
  - `changed_by`: ForeignKey to `User` (nullable)
  - `created_at`: DateTimeField (auto_now_add=True)
- Price changes in past bills: Bills and `BillItem` store `unit_price_paise` and `subtotal_paise` at transaction time. Modifying `Item.selling_price_paise` creates a `ProductPriceHistory` row and never updates past `BillItem` rows.

### 3. Parent-Child Variant Architecture
- `Item` acts as parent. `ItemVariant` acts as child.
- Each variant has its own `selling_price_paise`, `cost_price_paise`, `mrp_paise`, `barcode`, and tracks its own inventory stock via `StockLedgerEntry(variant=...)`.

### 4. Bulk Excel & CSV Import with Pre-Commit Error Preview
- Supported formats: `.xlsx` (using installed `openpyxl`) and `.csv`.
- Two-step API workflow:
  1. `POST /api/inventory/items/bulk-preview/`: Parses rows into in-memory structures. Validates each row:
     - Name (English required, Hindi optional)
     - Category (must match known category enum or existing category)
     - Selling price (positive number)
     - Cost price / MRP
     - Unit (valid choice: `pc`, `pack`, `kg`, `ltr`)
     - Barcode uniqueness against current DB and within the import file
     - Returns `{ total_rows, valid_count, error_count, preview_rows: [...], error_rows: [...] }`. Nothing is saved to DB.
  2. `POST /api/inventory/items/bulk-commit/`: Owner confirms import. Validated data is committed in a single atomic transaction (`transaction.atomic()`).

### 5. Inviolable Soft-Deactivation Policy
- If an item or variant has been referenced in any `BillItem` or `StockLedgerEntry`, hard deletion is prevented.
- The `delete()` method and `perform_destroy()` hook set `is_active = False` and `deleted_at = timezone.now()`.

### 6. Quick-Item Grid & POS Display Reordering
- `Item.is_quick_add` (boolean) and `Item.quick_add_order` (integer).
- Dedicated endpoint `POST /api/inventory/items/reorder-quick-items/` accepting ordered list of `item_id`s to update display sequence in a single batch.
