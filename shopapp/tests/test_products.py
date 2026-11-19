import uuid
import pytest
from django.utils import timezone
from django.core.exceptions import ValidationError
from products.models import Product
from products.serializers import ProductSerializer


@pytest.mark.django_db
class TestPaiseValidation:
    """Tests ensuring integer paise monetary validation across models and serializers."""

    def test_model_valid_paise_accepted(self):
        shop_id = uuid.uuid4()
        product = Product.objects.create(
            shop_id=shop_id,
            name_en="Classic Regular",
            name_hi="क्लासिक रेगुलर",
            category="Cigarette",
            selling_price_paise=1800,
            cost_price_paise=1500,
            barcode="8901111111111"
        )
        assert product.selling_price_paise == 1800
        assert product.cost_price_paise == 1500
        assert product.is_active is True
        assert product.deleted_at is None

    def test_model_negative_selling_price_paise_rejected(self):
        shop_id = uuid.uuid4()
        product = Product(
            shop_id=shop_id,
            name_en="Classic Regular",
            category="Cigarette",
            selling_price_paise=-100,
            cost_price_paise=1500
        )
        with pytest.raises(ValidationError) as exc:
            product.save()
        assert "selling_price_paise" in exc.value.message_dict

    def test_model_negative_cost_price_paise_rejected(self):
        shop_id = uuid.uuid4()
        product = Product(
            shop_id=shop_id,
            name_en="Classic Regular",
            category="Cigarette",
            selling_price_paise=1800,
            cost_price_paise=-50
        )
        with pytest.raises(ValidationError) as exc:
            product.save()
        assert "cost_price_paise" in exc.value.message_dict

    def test_serializer_paise_validation_api(self, api_client):
        shop_id = str(uuid.uuid4())
        # Negative selling price
        resp = api_client.post('/api/products/', {
            "shop_id": shop_id,
            "name_en": "Chips Masala",
            "category": "Chips",
            "selling_price_paise": -500,
            "cost_price_paise": 400
        })
        assert resp.status_code == 400
        assert "selling_price_paise" in resp.data

        # Negative cost price
        resp = api_client.post('/api/products/', {
            "shop_id": shop_id,
            "name_en": "Chips Masala",
            "category": "Chips",
            "selling_price_paise": 500,
            "cost_price_paise": -200
        })
        assert resp.status_code == 400
        assert "cost_price_paise" in resp.data


@pytest.mark.django_db
class TestBarcodeUniqueness:
    """Tests ensuring barcodes are unique per shop but allowed across different shops."""

    def test_duplicate_barcode_same_shop_rejected(self, api_client):
        shop_id = str(uuid.uuid4())
        barcode = "8901234567890"

        # Create first product
        resp1 = api_client.post('/api/products/', {
            "shop_id": shop_id,
            "name_en": "Gold Flake King",
            "name_hi": "गोल्ड फ्लेक किंग",
            "category": "Cigarette",
            "selling_price_paise": 1800,
            "cost_price_paise": 1500,
            "barcode": barcode
        })
        assert resp1.status_code == 201

        # Attempt to create second product with same barcode in same shop
        resp2 = api_client.post('/api/products/', {
            "shop_id": shop_id,
            "name_en": "Gold Flake Lights",
            "category": "Cigarette",
            "selling_price_paise": 1800,
            "cost_price_paise": 1500,
            "barcode": barcode
        })
        assert resp2.status_code == 400
        assert "barcode" in resp2.data

    def test_same_barcode_different_shops_allowed(self, api_client):
        shop_a = str(uuid.uuid4())
        shop_b = str(uuid.uuid4())
        barcode = "8909999999999"

        resp_a = api_client.post('/api/products/', {
            "shop_id": shop_a,
            "name_en": "Coca Cola 300ml",
            "category": "Cold Drink",
            "selling_price_paise": 4000,
            "cost_price_paise": 3200,
            "barcode": barcode
        })
        assert resp_a.status_code == 201

        # Same barcode in different shop must succeed
        resp_b = api_client.post('/api/products/', {
            "shop_id": shop_b,
            "name_en": "Coca Cola 300ml",
            "category": "Cold Drink",
            "selling_price_paise": 4000,
            "cost_price_paise": 3200,
            "barcode": barcode
        })
        assert resp_b.status_code == 201

    def test_blank_barcodes_do_not_conflict(self, api_client):
        shop_id = str(uuid.uuid4())

        resp1 = api_client.post('/api/products/', {
            "shop_id": shop_id,
            "name_en": "Loose Maggi",
            "category": "Snacks",
            "selling_price_paise": 2500,
            "cost_price_paise": 1800,
            "barcode": ""
        })
        assert resp1.status_code == 201

        resp2 = api_client.post('/api/products/', {
            "shop_id": shop_id,
            "name_en": "Loose Chai",
            "category": "Chai",
            "selling_price_paise": 1000,
            "cost_price_paise": 600,
            "barcode": ""
        })
        assert resp2.status_code == 201


@pytest.mark.django_db
class TestSoftDeleteViewSet:
    """Tests verifying soft delete in DRF ViewSet."""

    def test_soft_delete_lifecycle(self, api_client):
        shop_id = str(uuid.uuid4())
        create_resp = api_client.post('/api/products/', {
            "shop_id": shop_id,
            "name_en": "Diet Coke Can",
            "category": "Cold Drink",
            "selling_price_paise": 5000,
            "cost_price_paise": 4200,
            "barcode": "8907777777777"
        })
        assert create_resp.status_code == 201
        prod_id = create_resp.data['id']

        # Delete product via DELETE endpoint
        del_resp = api_client.delete(f'/api/products/{prod_id}/')
        assert del_resp.status_code == 204

        # Product still exists in DB but is marked inactive and has deleted_at
        db_prod = Product.objects.get(id=prod_id)
        assert db_prod.is_active is False
        assert db_prod.deleted_at is not None

        # Excluded from standard GET list
        list_resp = api_client.get(f'/api/products/?shop_id={shop_id}')
        assert list_resp.status_code == 200
        assert prod_id not in [p['id'] for p in list_resp.data['results']]

        # Included when include_deleted=true
        incl_resp = api_client.get(f'/api/products/?shop_id={shop_id}&include_deleted=true')
        assert incl_resp.status_code == 200
        assert prod_id in [p['id'] for p in incl_resp.data['results']]

        # Restore endpoint
        restore_resp = api_client.post(f'/api/products/{prod_id}/restore/')
        assert restore_resp.status_code == 200
        db_prod.refresh_from_db()
        assert db_prod.is_active is True
        assert db_prod.deleted_at is None
