from django.db.models import Sum, Q

from ledgers.models import Customer, CustomerLedgerEntry, CustomerEntryType


class FifoAllocationService:
    @staticmethod
    def get_customer_unpaid_bills(customer):
        """
        Returns bill-level payment status for all udhaar bills of a customer.
        Each entry: {bill_id, bill_number, total_udhaar_paise, paid_paise, remaining_paise, bill_date, status}
        """
        from billing.models import Bill, BillStatus
        bills = Bill.objects.filter(
            customer=customer,
            udhaar_amount_paise__gt=0,
            status=BillStatus.COMPLETED
        ).order_by('created_at')

        # Sum all payments/credits allocated to each bill via allocations JSON
        payment_entries = CustomerLedgerEntry.objects.filter(
            customer=customer,
            entry_type__in=[CustomerEntryType.PAYMENT_RECEIVED, CustomerEntryType.CREDIT_NOTE]
        )
        # Build allocated_paise per bill from stored allocations
        allocated_per_bill = {}
        for entry in payment_entries:
            for alloc in (entry.allocations or []):
                bid = alloc.get('bill_id')
                if bid:
                    allocated_per_bill[bid] = allocated_per_bill.get(bid, 0) + alloc.get('allocated_paise', 0)

        result = []
        for bill in bills:
            bid = str(bill.id)
            paid = allocated_per_bill.get(bid, 0)
            remaining = max(0, bill.udhaar_amount_paise - paid)
            if remaining == 0:
                s = 'PAID'
            elif paid > 0:
                s = 'PARTIAL'
            else:
                s = 'UNPAID'
            result.append({
                'bill_id': bid,
                'bill_number': bill.bill_number,
                'total_udhaar_paise': bill.udhaar_amount_paise,
                'paid_paise': paid,
                'remaining_paise': remaining,
                'bill_date': bill.created_at.date().isoformat(),
                'status': s,
            })
        return result

    @staticmethod
    def calculate_fifo_allocations(customer, payment_amount_paise):
        """
        Greedily allocates payment_amount_paise to the oldest unpaid bills first.
        Returns list of allocation dicts.
        """
        bills = FifoAllocationService.get_customer_unpaid_bills(customer)
        remaining_payment = payment_amount_paise
        allocations = []
        for bill in bills:
            if remaining_payment <= 0:
                break
            to_allocate = min(remaining_payment, bill['remaining_paise'])
            if to_allocate <= 0:
                continue
            allocations.append({
                'bill_id': bill['bill_id'],
                'bill_number': bill['bill_number'],
                'allocated_paise': to_allocate,
                'bill_date': bill['bill_date'],
                'bill_remaining_paise': bill['remaining_paise'] - to_allocate,
            })
            remaining_payment -= to_allocate
        return allocations
