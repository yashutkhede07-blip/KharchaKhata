from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import exceptions

from inventory.models import (
    Item, ItemVariant, StockLedgerEntry, StockMovementReason,
    StockAdjustmentRequest, StockAdjustmentStatus,
    PhysicalStockAudit, PhysicalStockAuditItem, StockAuditStatus
)
from audit.models import AuditLogEntry, AuditAction


class StockService:
    @staticmethod
    def get_current_stock(item_id, variant_id=None):
        qs = StockLedgerEntry.objects.filter(item_id=item_id)
        if variant_id:
            qs = qs.filter(variant_id=variant_id)
        res = qs.aggregate(total=Sum('quantity_delta'))['total']
        return res or 0

    @staticmethod
    @transaction.atomic
    def record_movement(shop, item, delta, reason, variant=None, unit_cost_paise=0, reference_id="", notes="", user=None):
        """
        Creates an immutable stock movement record.
        """
        return StockLedgerEntry.objects.create(
            shop=shop,
            item=item,
            variant=variant,
            quantity_delta=delta,
            reason=reason,
            unit_cost_paise=unit_cost_paise,
            reference_id=reference_id,
            notes=notes,
            created_by=user
        )

    @staticmethod
    @transaction.atomic
    def record_cigarette_purchase(shop, item, boxes, packs, sticks, user=None, unit_cost_paise=0, reference_id="", notes=""):
        """
        CIG-01: Convert boxes/packs/sticks to total sticks and record a PURCHASE movement.
        """
        total_sticks = boxes * item.sticks_per_box() + packs * item.sticks_per_pack + sticks
        if total_sticks <= 0:
            raise exceptions.ValidationError("Purchase quantity must be greater than zero.")
        return StockService.record_movement(
            shop=shop,
            item=item,
            delta=total_sticks,
            reason=StockMovementReason.PURCHASE,
            unit_cost_paise=unit_cost_paise,
            reference_id=reference_id,
            notes=notes or f"Purchase: {boxes}box {packs}pack {sticks}stick",
            user=user,
        )

    @staticmethod
    @transaction.atomic
    def sell_cigarette(shop, item, boxes, packs, sticks, user=None, reference_id="", notes=""):
        """
        CIG-01: Atomically decrement cigarette stock. Raises ValidationError if insufficient.
        Uses select_for_update to prevent race conditions.
        """
        total_sticks = boxes * item.sticks_per_box() + packs * item.sticks_per_pack + sticks
        if total_sticks <= 0:
            raise exceptions.ValidationError("Sale quantity must be greater than zero.")

        # Lock ledger rows for this item to get a consistent sum
        locked_qs = StockLedgerEntry.objects.select_for_update().filter(item=item)
        current = locked_qs.aggregate(total=Sum('quantity_delta'))['total'] or 0

        if total_sticks > current:
            raise exceptions.ValidationError(
                f"Insufficient stock: {current} sticks available, tried to sell {total_sticks}."
            )
        return StockService.record_movement(
            shop=shop,
            item=item,
            delta=-total_sticks,
            reason=StockMovementReason.SALE,
            reference_id=reference_id,
            notes=notes or f"Sale: {boxes}box {packs}pack {sticks}stick",
            user=user,
        )


class StockAdjustmentService:
    @staticmethod
    @transaction.atomic
    def create_adjustment(shop, item, variant, quantity_delta, reason, notes, user, is_owner_or_manager):
        if not notes or not notes.strip():
            raise exceptions.ValidationError("A mandatory reason note is required for stock adjustments.")

        if is_owner_or_manager:
            adj = StockAdjustmentRequest.objects.create(
                shop=shop,
                item=item,
                variant=variant,
                quantity_delta=quantity_delta,
                reason=reason,
                notes=notes.strip(),
                status=StockAdjustmentStatus.APPROVED,
                requested_by=user,
                reviewed_by=user,
                reviewed_at=timezone.now()
            )
            # Apply movement immediately
            StockService.record_movement(
                shop=shop,
                item=item,
                variant=variant,
                delta=quantity_delta,
                reason=reason,
                reference_id=f"ADJ-{adj.id.hex[:8]}",
                notes=notes.strip(),
                user=user
            )
            AuditLogEntry.objects.create(
                shop=shop,
                user=user,
                model_name='StockAdjustmentRequest',
                record_id=str(adj.id),
                action=AuditAction.STOCK_ADJUSTMENT_APPROVED,
                new_values={'delta': quantity_delta, 'reason': reason, 'status': StockAdjustmentStatus.APPROVED},
                notes=f"Stock adjustment of {quantity_delta} applied for {item.name}: {notes.strip()}"
            )
        else:
            # Cashier requires owner approval (STCK-06)
            adj = StockAdjustmentRequest.objects.create(
                shop=shop,
                item=item,
                variant=variant,
                quantity_delta=quantity_delta,
                reason=reason,
                notes=notes.strip(),
                status=StockAdjustmentStatus.PENDING,
                requested_by=user
            )
            AuditLogEntry.objects.create(
                shop=shop,
                user=user,
                model_name='StockAdjustmentRequest',
                record_id=str(adj.id),
                action=AuditAction.STOCK_ADJUSTMENT_REQUESTED,
                new_values={'delta': quantity_delta, 'reason': reason, 'status': StockAdjustmentStatus.PENDING},
                notes=f"Stock adjustment of {quantity_delta} requested by cashier for {item.name}: {notes.strip()}"
            )

        return adj

    @staticmethod
    @transaction.atomic
    def approve_adjustment(adjustment, user):
        if adjustment.status != StockAdjustmentStatus.PENDING:
            raise exceptions.ValidationError(f"Cannot approve an adjustment with status {adjustment.status}.")

        adjustment.status = StockAdjustmentStatus.APPROVED
        adjustment.reviewed_by = user
        adjustment.reviewed_at = timezone.now()
        adjustment.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'updated_at'])

        StockService.record_movement(
            shop=adjustment.shop,
            item=adjustment.item,
            variant=adjustment.variant,
            delta=adjustment.quantity_delta,
            reason=adjustment.reason,
            reference_id=f"ADJ-{adjustment.id.hex[:8]}",
            notes=adjustment.notes,
            user=user
        )

        AuditLogEntry.objects.create(
            shop=adjustment.shop,
            user=user,
            model_name='StockAdjustmentRequest',
            record_id=str(adjustment.id),
            action=AuditAction.STOCK_ADJUSTMENT_APPROVED,
            new_values={'status': StockAdjustmentStatus.APPROVED},
            notes=f"Approved adjustment {adjustment.id.hex[:8]} of {adjustment.quantity_delta} for {adjustment.item.name}"
        )
        return adjustment

    @staticmethod
    @transaction.atomic
    def reject_adjustment(adjustment, reason, user):
        if adjustment.status != StockAdjustmentStatus.PENDING:
            raise exceptions.ValidationError(f"Cannot reject an adjustment with status {adjustment.status}.")

        adjustment.status = StockAdjustmentStatus.REJECTED
        adjustment.rejection_reason = reason.strip() if reason else ''
        adjustment.reviewed_by = user
        adjustment.reviewed_at = timezone.now()
        adjustment.save(update_fields=['status', 'rejection_reason', 'reviewed_by', 'reviewed_at', 'updated_at'])

        AuditLogEntry.objects.create(
            shop=adjustment.shop,
            user=user,
            model_name='StockAdjustmentRequest',
            record_id=str(adjustment.id),
            action=AuditAction.STOCK_ADJUSTMENT_REJECTED,
            new_values={'status': StockAdjustmentStatus.REJECTED, 'reason': adjustment.rejection_reason},
            notes=f"Rejected adjustment {adjustment.id.hex[:8]} for {adjustment.item.name}"
        )
        return adjustment


class StockAuditService:
    @staticmethod
    @transaction.atomic
    def create_audit(shop, user, items_counts, notes=''):
        audit = PhysicalStockAudit.objects.create(
            shop=shop,
            status=StockAuditStatus.IN_PROGRESS,
            notes=notes.strip() if notes else '',
            started_by=user
        )
        for ic in items_counts:
            item = ic['item']
            variant = ic.get('variant')
            counted = ic['counted_quantity']
            current = StockService.get_current_stock(item.id, variant.id if variant else None)
            variance = counted - current
            PhysicalStockAuditItem.objects.create(
                audit=audit,
                item=item,
                variant=variant,
                system_quantity=current,
                counted_quantity=counted,
                variance_quantity=variance
            )
        return audit

    @staticmethod
    @transaction.atomic
    def approve_audit(audit, user):
        if audit.status not in [StockAuditStatus.IN_PROGRESS, StockAuditStatus.SUBMITTED]:
            raise exceptions.ValidationError(f"Audit status is {audit.status}, cannot approve.")

        for audit_item in audit.items.all():
            if audit_item.variance_quantity != 0:
                StockService.record_movement(
                    shop=audit.shop,
                    item=audit_item.item,
                    variant=audit_item.variant,
                    delta=audit_item.variance_quantity,
                    reason=StockMovementReason.ADJUSTMENT_COUNT,
                    reference_id=f"AUDIT-{audit.id.hex[:8]}",
                    notes=f"Reconciled from physical audit {audit.id.hex[:8]}",
                    user=user
                )

        audit.status = StockAuditStatus.APPROVED
        audit.approved_by = user
        audit.approved_at = timezone.now()
        audit.save(update_fields=['status', 'approved_by', 'approved_at', 'updated_at'])

        AuditLogEntry.objects.create(
            shop=audit.shop,
            user=user,
            model_name='PhysicalStockAudit',
            record_id=str(audit.id),
            action=AuditAction.STOCK_AUDIT_APPROVED,
            new_values={'status': StockAuditStatus.APPROVED},
            notes=f"Approved physical stock audit {audit.id.hex[:8]}"
        )
        return audit

