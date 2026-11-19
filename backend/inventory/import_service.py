import csv
import io
import openpyxl
from inventory.models import Item, ProductCategory, ProductUnit

class ProductImportParser:
    """
    Parses and validates bulk product import rows from Excel (.xlsx) or CSV files.
    Purely validates without writing to the database. PROD-04.
    """

    STANDARD_CATEGORIES = [c[0].lower() for c in ProductCategory.choices]
    STANDARD_UNITS = [u[0].lower() for u in ProductUnit.choices]

    @classmethod
    def parse(cls, file_obj, shop):
        filename = getattr(file_obj, 'name', '').lower()
        if filename.endswith('.xlsx'):
            raw_rows = cls._read_xlsx(file_obj)
        else:
            raw_rows = cls._read_csv(file_obj)

        existing_barcodes = set(
            Item.objects.filter(shop=shop)
            .exclude(barcode='')
            .values_list('barcode', flat=True)
        )

        seen_file_barcodes = set()
        preview_rows = []
        error_rows = []

        for idx, row in enumerate(raw_rows, start=2): # 1-based index (header is row 1)
            row_errors = []

            # 1. Name validation
            name_en = str(row.get('name') or row.get('name_en') or row.get('item_name') or '').strip()
            name_hi = str(row.get('hindi_name') or row.get('name_hi') or '').strip()
            if not name_en:
                row_errors.append("English name ('Name' or 'Name_EN') is required.")

            # 2. Category validation
            cat_input = str(row.get('category') or row.get('category_name') or '').strip()
            matched_cat = ProductCategory.OTHERS
            if cat_input:
                for choice_val, choice_label in ProductCategory.choices:
                    if cat_input.lower() == choice_val.lower() or cat_input.lower() == choice_label.lower():
                        matched_cat = choice_val
                        break
            else:
                matched_cat = ProductCategory.OTHERS

            # 3. Unit validation
            unit_input = str(row.get('unit') or 'pc').strip().lower()
            if unit_input not in cls.STANDARD_UNITS:
                row_errors.append(f"Invalid unit '{unit_input}'. Allowed: {', '.join(cls.STANDARD_UNITS)}.")
                unit = ProductUnit.PC
            else:
                unit = unit_input

            # 4. Price validation
            selling_price_val = row.get('selling_price') or row.get('price') or row.get('rate')
            try:
                if selling_price_val is None or str(selling_price_val).strip() == '':
                    row_errors.append("Selling price is required.")
                    selling_price_paise = 0
                else:
                    sp_float = float(selling_price_val)
                    if sp_float <= 0:
                        row_errors.append("Selling price must be greater than 0.")
                    selling_price_paise = round(sp_float * 100)
            except (ValueError, TypeError):
                row_errors.append("Selling price must be a valid number.")
                selling_price_paise = 0

            # 5. Cost price validation (optional)
            cost_price_val = row.get('cost_price') or row.get('cost') or 0
            try:
                cp_float = float(cost_price_val) if cost_price_val else 0.0
                if cp_float < 0:
                    row_errors.append("Cost price cannot be negative.")
                cost_price_paise = round(cp_float * 100)
            except (ValueError, TypeError):
                row_errors.append("Cost price must be a valid number.")
                cost_price_paise = 0

            # 6. MRP validation (optional)
            mrp_val = row.get('mrp')
            mrp_paise = None
            if mrp_val not in (None, '', 'None'):
                try:
                    mrp_float = float(mrp_val)
                    if mrp_float < 0:
                        row_errors.append("MRP cannot be negative.")
                    mrp_paise = round(mrp_float * 100)
                except (ValueError, TypeError):
                    row_errors.append("MRP must be a valid number.")

            # 7. Barcode uniqueness validation
            barcode = str(row.get('barcode') or '').strip()
            if barcode:
                if barcode in existing_barcodes:
                    row_errors.append(f"Barcode '{barcode}' already exists in your shop.")
                elif barcode in seen_file_barcodes:
                    row_errors.append(f"Duplicate barcode '{barcode}' appears multiple times in file.")
                else:
                    seen_file_barcodes.add(barcode)

            # 8. Initial stock (optional)
            initial_stock_val = row.get('initial_stock') or row.get('stock') or 0
            try:
                initial_stock = int(float(initial_stock_val)) if initial_stock_val else 0
                if initial_stock < 0:
                    row_errors.append("Initial stock cannot be negative.")
            except (ValueError, TypeError):
                row_errors.append("Initial stock must be a whole number.")
                initial_stock = 0

            brand = str(row.get('brand') or '').strip()
            variant_flavor = str(row.get('variant') or row.get('variant_flavor') or '').strip()
            pack_size = str(row.get('pack_size') or '').strip()
            hsn_code = str(row.get('hsn') or row.get('hsn_code') or '').strip()

            parsed_item = {
                'row_number': idx,
                'name': name_en,
                'name_en': name_en,
                'name_hi': name_hi,
                'category_name': matched_cat,
                'brand': brand,
                'variant_flavor': variant_flavor,
                'pack_size': pack_size,
                'unit': unit,
                'selling_price_paise': selling_price_paise,
                'cost_price_paise': cost_price_paise,
                'mrp_paise': mrp_paise,
                'barcode': barcode,
                'hsn_code': hsn_code,
                'initial_stock': initial_stock,
            }

            if row_errors:
                error_rows.append({
                    'row_number': idx,
                    'row_data': parsed_item,
                    'errors': row_errors,
                })
            else:
                preview_rows.append(parsed_item)

        return {
            'total_rows': len(raw_rows),
            'valid_count': len(preview_rows),
            'error_count': len(error_rows),
            'preview_rows': preview_rows,
            'error_rows': error_rows,
        }

    @classmethod
    def _read_csv(cls, file_obj):
        content = file_obj.read()
        if isinstance(content, bytes):
            content = content.decode('utf-8-sig', errors='replace')
        reader = csv.DictReader(io.StringIO(content))
        normalized_rows = []
        for row in reader:
            normalized = {cls._clean_header(k): v for k, v in row.items() if k}
            normalized_rows.append(normalized)
        return normalized_rows

    @classmethod
    def _read_xlsx(cls, file_obj):
        wb = openpyxl.load_workbook(file_obj, data_only=True)
        sheet = wb.active
        rows = list(sheet.iter_rows(values_only=True))
        if not rows:
            return []

        header = [cls._clean_header(h) for h in rows[0]]
        normalized_rows = []
        for r in rows[1:]:
            if not any(r):
                continue
            row_dict = {}
            for col_idx, key in enumerate(header):
                if key and col_idx < len(r):
                    row_dict[key] = r[col_idx]
            normalized_rows.append(row_dict)
        return normalized_rows

    @staticmethod
    def _clean_header(h):
        if not h:
            return ''
        return str(h).strip().lower().replace(' ', '_').replace('-', '_')
