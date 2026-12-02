from django.core.management.base import BaseCommand
from django.db import transaction

from audit.models import AuditAction, AuditLogEntry
from billing.models import BillItem, CreditNoteItem
from inventory.models import (
    Item,
    PhysicalStockAuditItem,
    StockAdjustmentRequest,
    StockLedgerEntry,
)

DEFAULT_SEEDED_PRODUCT_NAMES = {
    'Gold Flake Kings',
    'Classic Milds',
    'Marlboro Gold Lights',
    'Marlboro Lights',
    'Wills Navy Cut',
    'Navy Cut',
    'Thums Up 250ml',
    'Thums Up 250ml (Cold)',
    'Coca Cola 250ml Can',
    'Sting Energy 250ml',
    'Sting Energy',
    'Maggi 2-Minute Noodles',
    'Maggi Packets',
    'Adrak Masala Chai',
    'Lays Magic Masala (Blue)',
    'Lays Magic Masala',
    'Parle-G Gold Biscuit',
    'Rajnigandha Silver',
    'Pepsi 500ml',
    'Test Item',
}


def _item_has_history(item: Item) -> bool:
    return (
        BillItem.objects.filter(item=item).exists()
        or CreditNoteItem.objects.filter(item=item).exists()
        or StockLedgerEntry.objects.filter(item=item).exists()
        or StockAdjustmentRequest.objects.filter(item=item).exists()
        or PhysicalStockAuditItem.objects.filter(item=item).exists()
    )


class Command(BaseCommand):
    help = (
        "Safely clean up pre-seeded products: hard-delete unreferenced items, "
        "and deactivate + mark seeded_legacy on items with bill/stock/purchase history."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Print counts of products that would be deleted or deactivated without modifying the database.',
        )
        parser.add_argument(
            '--names',
            nargs='*',
            help='Optional custom list of seeded product names to target.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        target_names = set(options.get('names') or DEFAULT_SEEDED_PRODUCT_NAMES)

        candidates = Item.all_objects.filter(name__in=target_names).select_related('shop')

        to_delete = []
        to_deactivate = []
        for item in candidates:
            if _item_has_history(item):
                if item.is_active or not item.seeded_legacy:
                    to_deactivate.append(item)
            else:
                to_delete.append(item)

        if dry_run:
            self.stdout.write(
                f"[DRY RUN] Would delete {len(to_delete)} seeded product(s) with no history, "
                f"and deactivate {len(to_deactivate)} seeded product(s) with history."
            )
            return

        deleted_count = 0
        deactivated_count = 0

        with transaction.atomic():
            for item in to_delete:
                AuditLogEntry.objects.create(
                    shop=item.shop,
                    user=None,
                    model_name='Item',
                    record_id=str(item.id),
                    action=AuditAction.SOFT_DELETE,
                    old_values={
                        'name': item.name,
                        'is_active': item.is_active,
                        'seeded_legacy': item.seeded_legacy,
                        'hard_deleted': True,
                    },
                    new_values={},
                    notes='seed cleanup',
                )
                item.hard_delete()
                deleted_count += 1

            for item in to_deactivate:
                old_active = item.is_active
                old_legacy = item.seeded_legacy
                item.is_active = False
                item.seeded_legacy = True
                item.save(update_fields=['is_active', 'seeded_legacy', 'updated_at'])

                AuditLogEntry.objects.create(
                    shop=item.shop,
                    user=None,
                    model_name='Item',
                    record_id=str(item.id),
                    action=AuditAction.UPDATE,
                    old_values={'is_active': old_active, 'seeded_legacy': old_legacy},
                    new_values={'is_active': False, 'seeded_legacy': True},
                    notes='seed cleanup',
                )
                deactivated_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed cleanup complete: deleted {deleted_count} product(s), "
                f"deactivated {deactivated_count} product(s)."
            )
        )
