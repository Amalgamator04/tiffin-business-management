import random
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.models import (
    AuditLog,
    AccountAdjustment,
    Bill,
    BillEvent,
    BillItem,
    Customer,
    LegacyFinancialRecord,
    Order,
    OrderEvent,
    Payment,
    PaymentAllocation,
)
from apps.core.services import allocate_payment, finalize_bill


DEMO_TAG = '[DEMO DATA GENERATOR]'
DEMO_PREFIX = f'{DEMO_TAG} '
FIRST_NAMES = (
    'Aarav', 'Aditi', 'Anaya', 'Arjun', 'Diya', 'Ishaan', 'Kavya', 'Mira',
    'Neel', 'Riya', 'Sana', 'Vihaan', 'Zoya', 'Kabir', 'Meera', 'Rohan',
)
LAST_NAMES = (
    'Shah', 'Mehta', 'Nair', 'Kapoor', 'Rao', 'Iyer', 'Patel', 'Malhotra',
    'Joshi', 'Menon', 'Khanna', 'Desai', 'Bose', 'Kulkarni', 'Sethi', 'Das',
)


def calculate_financial_totals(order_values, bill_values, payment_values, allocations):
    """Calculate demo ledger totals without treating orders as finalized bills."""
    bill_amounts = {str(bill_id): Decimal(amount) for bill_id, amount in bill_values}
    payment_amounts = {str(payment_id): Decimal(amount) for payment_id, amount in payment_values}
    bill_paid = defaultdict(lambda: Decimal('0.00'))
    payment_allocated = defaultdict(lambda: Decimal('0.00'))
    advance_amount = Decimal('0.00')
    explicit_unallocated = Decimal('0.00')

    for payment_id, bill_id, allocation_type, raw_amount in allocations:
        amount = Decimal(raw_amount)
        payment_allocated[str(payment_id)] += amount
        if allocation_type == PaymentAllocation.Type.BILL and bill_id:
            bill_paid[str(bill_id)] += amount
        elif allocation_type == PaymentAllocation.Type.ADVANCE:
            advance_amount += amount
        elif allocation_type == PaymentAllocation.Type.UNALLOCATED:
            explicit_unallocated += amount

    return {
        'order_value': sum((Decimal(value) for value in order_values), Decimal('0.00')),
        'billed_amount': sum(bill_amounts.values(), Decimal('0.00')),
        'payments_received': sum(payment_amounts.values(), Decimal('0.00')),
        'outstanding_amount': sum(
            (max(Decimal('0.00'), total - bill_paid[bill_id]) for bill_id, total in bill_amounts.items()),
            Decimal('0.00'),
        ),
        'advance_amount': advance_amount,
        'unallocated_payments': explicit_unallocated + sum(
            (
                max(Decimal('0.00'), amount - payment_allocated[payment_id])
                for payment_id, amount in payment_amounts.items()
            ),
            Decimal('0.00'),
        ),
    }


class Command(BaseCommand):
    help = 'Create fictional local demo customers, orders, bills, and payments.'

    def add_arguments(self, parser):
        parser.add_argument('--clear', action='store_true', help="Confirm, clear this command's demo data, then regenerate it.")
        parser.add_argument('--days', type=int, default=90, help='Number of recent days to distribute orders across (default: 90).')
        parser.add_argument('--customers', type=int, default=30, help='Number of fictional customers to create (default: 30).')

    def handle(self, **options):
        self._ensure_safe_database()
        days = options['days']
        customer_count = options['customers']
        if days < 1 or days > 3650:
            raise CommandError('--days must be between 1 and 3650.')
        if customer_count < 1 or customer_count > 1000:
            raise CommandError('--customers must be between 1 and 1000.')

        if options['clear']:
            self._confirm_clear()
        elif self._has_demo_data():
            raise CommandError(
                'Demo data already exists. Run with --clear and confirm to replace only generator-tagged records.'
            )

        with transaction.atomic():
            if options['clear']:
                self._clear_demo_data()
            self._generate_demo_data(customer_count, days)
            summary = self._summary()

        self.stdout.write(self.style.SUCCESS('Demo data generated successfully.'))
        self.stdout.write(f"Customers created: {summary['customers']}")
        self.stdout.write(f"Orders created: {summary['orders']}")
        self.stdout.write(f"Total order value: {summary['order_value']:.2f}")
        self.stdout.write(f"Bills finalized: {summary['bills']}")
        self.stdout.write(f"Total billed amount: {summary['billed_amount']:.2f}")
        self.stdout.write(f"Total payments received: {summary['payments_received']:.2f}")
        self.stdout.write(f"Total outstanding amount: {summary['outstanding_amount']:.2f}")
        self.stdout.write(f"Total advance amount: {summary['advance_amount']:.2f}")
        self.stdout.write(f"Total unallocated payments: {summary['unallocated_payments']:.2f}")

    def _ensure_safe_database(self):
        database = connection.settings_dict
        host = (database.get('HOST') or 'localhost').lower()
        local_hosts = {'localhost', '127.0.0.1', '::1', '[::1]'}
        name = str(database.get('NAME', '')).lower()
        if not settings.DEBUG:
            raise CommandError('Demo data generation is disabled unless Django DEBUG=True.')
        if connection.vendor != 'postgresql':
            raise CommandError('Demo data generation only supports the local PostgreSQL database.')
        if host not in local_hosts:
            raise CommandError('Refusing to seed a non-local database host.')
        database_tokens = name.replace('-', '_').split('_')
        if any(marker in database_tokens for marker in ('prod', 'production', 'live')):
            raise CommandError('Refusing to seed a database whose name indicates production.')
        self.stdout.write(self.style.WARNING(
            f"Demo data target: local PostgreSQL database '{database.get('NAME')}' on '{host}'."
        ))

    def _confirm_clear(self):
        try:
            confirmation = input('This deletes only tagged demo records. Type CLEAR DEMO DATA to continue: ')
        except EOFError as error:
            raise CommandError('Clearing demo data requires interactive confirmation.') from error
        if confirmation != 'CLEAR DEMO DATA':
            raise CommandError('Demo data was not cleared; confirmation did not match.')

    def _has_demo_data(self):
        return any((
            Customer.objects.filter(notes__startswith=DEMO_PREFIX).exists(),
            Order.objects.filter(remarks__startswith=DEMO_PREFIX).exists(),
            Payment.objects.filter(remarks__startswith=DEMO_PREFIX).exists(),
            BillEvent.objects.filter(reason__startswith=DEMO_PREFIX).exists(),
        ))

    def _clear_demo_data(self):
        customer_ids = set(Customer.objects.filter(
            notes__startswith=DEMO_PREFIX,
        ).values_list('id', flat=True))
        order_ids = set(Order.objects.filter(
            remarks__startswith=DEMO_PREFIX,
        ).values_list('id', flat=True))
        payment_ids = set(Payment.objects.filter(
            remarks__startswith=DEMO_PREFIX,
        ).values_list('id', flat=True))
        tagged_bill_ids = set(BillEvent.objects.filter(
            reason__startswith=DEMO_PREFIX,
        ).values_list('bill_id', flat=True))
        customer_ids.update(Order.objects.filter(pk__in=order_ids).values_list('customer_id', flat=True))
        customer_ids.update(Payment.objects.filter(pk__in=payment_ids).values_list('customer_id', flat=True))
        customer_ids.update(Bill.objects.filter(pk__in=tagged_bill_ids).values_list('customer_id', flat=True))
        bills_linked_to_orders = set(BillItem.objects.filter(
            order_id__in=order_ids,
        ).values_list('bill_id', flat=True))
        bill_ids = tagged_bill_ids | bills_linked_to_orders

        if not customer_ids:
            self.stdout.write('No tagged demo records found to clear.')
            return

        self._ensure_only_demo_records_are_referenced(
            customer_ids, order_ids, payment_ids, bill_ids, tagged_bill_ids,
        )

        generated_allocations = PaymentAllocation.objects.filter(
            payment_id__in=payment_ids,
        )
        generated_audits = AuditLog.objects.filter(reason__startswith=DEMO_PREFIX)
        generated_bill_events = BillEvent.objects.filter(bill_id__in=bill_ids)
        generated_order_events = OrderEvent.objects.filter(order_id__in=order_ids)

        generated_allocations.delete()
        BillItem.objects.filter(bill_id__in=bill_ids).delete()
        generated_bill_events.delete()
        generated_order_events.delete()
        generated_audits.delete()
        Bill.objects.filter(pk__in=bill_ids).delete()
        Order.objects.filter(pk__in=order_ids).delete()
        Payment.objects.filter(pk__in=payment_ids).delete()
        Customer.objects.filter(pk__in=customer_ids).delete()

        self.stdout.write(
            f'Cleared {len(customer_ids)} demo customers, {len(order_ids)} orders, '
            f'{len(bill_ids)} bills, and {len(payment_ids)} payments.'
        )

    def _ensure_only_demo_records_are_referenced(
        self, customer_ids, order_ids, payment_ids, bill_ids, tagged_bill_ids,
    ):
        checks = (
            (
                Customer.objects.filter(pk__in=customer_ids).exclude(notes__startswith=DEMO_PREFIX),
                'a customer record is no longer tagged by this generator',
            ),
            (
                Order.objects.filter(customer_id__in=customer_ids).exclude(pk__in=order_ids),
                'customer has orders not tagged by this generator',
            ),
            (
                Payment.objects.filter(customer_id__in=customer_ids).exclude(pk__in=payment_ids),
                'customer has payments not tagged by this generator',
            ),
            (
                Bill.objects.filter(customer_id__in=customer_ids).exclude(pk__in=tagged_bill_ids),
                'customer has bills not tagged by this generator',
            ),
            (
                Bill.objects.filter(pk__in=bill_ids).exclude(pk__in=tagged_bill_ids),
                'a demo order is linked to a bill not tagged by this generator',
            ),
            (
                BillItem.objects.filter(bill_id__in=bill_ids).exclude(order_id__in=order_ids),
                'a demo bill contains orders not tagged by this generator',
            ),
            (
                OrderEvent.objects.filter(order_id__in=order_ids).exclude(reason__startswith=DEMO_PREFIX),
                'a demo order has non-demo event history',
            ),
            (
                BillEvent.objects.filter(bill_id__in=bill_ids).exclude(reason__startswith=DEMO_PREFIX),
                'a demo bill has non-demo event history',
            ),
            (
                PaymentAllocation.objects.filter(payment_id__in=payment_ids).exclude(
                    remarks__startswith=DEMO_PREFIX,
                ),
                'a demo payment has allocations not tagged by this generator',
            ),
            (
                PaymentAllocation.objects.filter(bill_id__in=bill_ids).exclude(payment_id__in=payment_ids),
                'a demo bill has allocations from a non-demo payment',
            ),
            (
                AccountAdjustment.objects.filter(
                    Q(customer_id__in=customer_ids) | Q(reference_bill_id__in=bill_ids),
                ),
                'a demo customer or bill has account adjustments',
            ),
            (
                LegacyFinancialRecord.objects.filter(customer_id__in=customer_ids),
                'a demo customer has preserved historical financial records',
            ),
        )
        for queryset, reason in checks:
            if queryset.exists():
                raise CommandError(
                    f'Refusing to clear demo records: {reason}. No records were deleted.'
                )

    def _generate_demo_data(self, customer_count, days):
        rng = random.Random()
        today = timezone.localdate()
        period_start = today - timedelta(days=days - 1)
        customers = []

        for index in range(customer_count):
            first = FIRST_NAMES[index % len(FIRST_NAMES)]
            last = LAST_NAMES[(index // len(FIRST_NAMES) + index) % len(LAST_NAMES)]
            base_name = f'{first} {last} Demo {index + 1:02d}'
            name = base_name
            suffix = 2
            while Customer.objects.filter(name__iexact=name).exists():
                name = f'{base_name} {suffix}'
                suffix += 1
            customers.append(Customer.objects.create(
                name=name,
                display_name=name,
                notes=f'{DEMO_PREFIX} Fictional testing customer.',
                is_active=True,
            ))

        order_count = rng.randint(50, 80)
        orders = []
        for index in range(order_count):
            customer = customers[index % len(customers)] if index < len(customers) else rng.choice(customers)
            order_date = period_start + timedelta(days=rng.randrange(days))
            quantities = [rng.randint(0, 4) for _ in range(3)]
            if not any(quantities):
                quantities[rng.randrange(3)] = 1
            prices = [rng.choice((45, 55, 65, 75, 85, 95)), rng.choice((110, 125, 140, 160, 180)), rng.choice((20, 35, 50, 65, 80))]
            amounts = [Decimal(quantity * price).quantize(Decimal('0.01')) for quantity, price in zip(quantities, prices)]
            order = Order.objects.create(
                customer=customer,
                order_date=order_date,
                breakfast_amount=amounts[0],
                lunch_amount=amounts[1],
                extra_amount=amounts[2],
                remarks=f'{DEMO_PREFIX} Simulated quantities and category prices; fictional test record {index + 1}.',
                created_by=None,
                entry_source=Order.Source.MANUAL,
            )
            OrderEvent.objects.create(
                order=order,
                event_type='CREATED',
                new_values={
                    'order_date': order_date.isoformat(),
                    'total': str(order.total),
                    'demo_data': True,
                },
                reason=DEMO_PREFIX,
            )
            AuditLog.objects.create(
                action='ORDER_CREATED',
                entity_type='Order',
                entity_id=str(order.id),
                after_data={'order_number': order.order_number, 'total': str(order.total)},
                reason=DEMO_PREFIX,
            )
            orders.append(order)

        billable_orders = list(orders)
        rng.shuffle(billable_orders)
        billable_count = max(1, int(len(billable_orders) * rng.uniform(0.65, 0.82)))
        required_customers = customers[:min(3, len(customers))]
        required_orders = [
            rng.choice([order for order in orders if order.customer_id == customer.id])
            for customer in required_customers
        ]
        billable_orders = required_orders + [
            order for order in billable_orders if order not in required_orders
        ][:max(0, billable_count - len(required_orders))]
        orders_by_customer = defaultdict(list)
        for order in billable_orders:
            orders_by_customer[order.customer_id].append(order)

        bills = []
        for customer_orders in orders_by_customer.values():
            customer = customer_orders[0].customer
            bill_date = max(order.order_date for order in customer_orders)
            bill = finalize_bill(
                customer=customer,
                order_ids=[order.id for order in customer_orders],
                start_date=period_start,
                end_date=today,
                user=None,
                bill_date=bill_date,
            )
            event = BillEvent.objects.filter(bill=bill).order_by('-performed_at').first()
            audit = AuditLog.objects.filter(
                action='BILL_FINALIZED',
                entity_id=str(bill.id),
            ).order_by('-created_at').first()
            if event is None or audit is None:
                raise CommandError(f'Bill finalization did not create its expected audit trail for {bill.bill_number}.')
            event.reason = DEMO_PREFIX
            event.save(update_fields=['reason'])
            audit.reason = DEMO_PREFIX
            audit.save(update_fields=['reason'])
            bills.append(bill)

        for index, bill in enumerate(bills):
            outcome = index % 3
            if outcome == 2:
                continue
            if outcome == 0:
                paid_amount = bill.grand_total
            else:
                paid_amount = (bill.grand_total * Decimal(str(rng.uniform(0.25, 0.75)))).quantize(Decimal('0.01'))
                paid_amount = max(Decimal('0.01'), paid_amount)
            payment = self._create_payment(
                customer=bill.customer,
                amount=paid_amount,
                payment_date=self._payment_date(rng, bill.bill_date, today),
                mode=rng.choice(tuple(Payment.Mode.values)),
                remarks=f'{DEMO_PREFIX} Bill settlement for {bill.bill_number}.',
            )
            self._allocate(
                payment,
                [{'allocation_type': PaymentAllocation.Type.BILL, 'bill_id': str(bill.id), 'amount': str(paid_amount)}],
            )

        advance_count = max(len(Payment.Mode.values), customer_count // 5)
        advance_customers = rng.sample(customers, min(len(customers), advance_count))
        while len(advance_customers) < advance_count:
            advance_customers.append(rng.choice(customers))
        for index, customer in enumerate(advance_customers):
            amount = Decimal(rng.randint(800, 3500)).quantize(Decimal('0.01'))
            advance = (amount * Decimal('0.60')).quantize(Decimal('0.01'))
            explicit_unallocated = (amount * Decimal('0.20')).quantize(Decimal('0.01'))
            payment = self._create_payment(
                customer=customer,
                amount=amount,
                payment_date=period_start + timedelta(days=rng.randrange(days)),
                mode=Payment.Mode.values[index % len(Payment.Mode.values)],
                remarks=f'{DEMO_PREFIX} Advance and unallocated test receipt.',
            )
            self._allocate(payment, [
                {'allocation_type': PaymentAllocation.Type.ADVANCE, 'amount': str(advance)},
                {'allocation_type': PaymentAllocation.Type.UNALLOCATED, 'amount': str(explicit_unallocated)},
            ])

    @staticmethod
    def _payment_date(rng, start, end):
        day_count = (end - start).days
        return start + timedelta(days=rng.randint(0, day_count))

    @staticmethod
    def _create_payment(*, customer, amount, payment_date, mode, remarks):
        payment = Payment.objects.create(
            customer=customer,
            payment_date=payment_date,
            amount=amount,
            payment_mode=mode,
            remarks=remarks,
            received_by=None,
        )
        AuditLog.objects.create(
            action='PAYMENT_RECEIVED',
            entity_type='Payment',
            entity_id=str(payment.id),
            after_data={
                'payment_number': payment.payment_number,
                'amount': str(payment.amount),
                'payment_mode': payment.payment_mode,
            },
            reason=DEMO_PREFIX,
        )
        return payment

    @staticmethod
    def _allocate(payment, allocations):
        tagged_allocations = [
            {**allocation, 'remarks': f'{DEMO_PREFIX} generated allocation.'}
            for allocation in allocations
        ]
        allocate_payment(payment=payment, allocations=tagged_allocations, user=None)
        audit = AuditLog.objects.filter(
            action='PAYMENT_ALLOCATED',
            entity_id=str(payment.id),
        ).order_by('-created_at').first()
        if audit is None:
            raise CommandError(f'Payment allocation did not create its expected audit trail for {payment.payment_number}.')
        audit.reason = DEMO_PREFIX
        audit.save(update_fields=['reason'])

    @staticmethod
    def _summary():
        customers = list(Customer.objects.filter(notes__startswith=DEMO_PREFIX))
        orders = list(Order.objects.filter(remarks__startswith=DEMO_PREFIX))
        payments = list(Payment.objects.filter(remarks__startswith=DEMO_PREFIX))
        bill_ids = list(BillEvent.objects.filter(
            reason__startswith=DEMO_PREFIX,
            bill__status=Bill.Status.FINALIZED,
        ).values_list('bill_id', flat=True).distinct())
        bills = list(Bill.objects.filter(pk__in=bill_ids, status=Bill.Status.FINALIZED))
        payment_ids = [payment.id for payment in payments]
        allocations = list(PaymentAllocation.objects.filter(
            payment_id__in=payment_ids,
        ).values_list('payment_id', 'bill_id', 'allocation_type', 'amount'))
        totals = calculate_financial_totals(
            [order.total for order in orders],
            [(bill.id, bill.grand_total) for bill in bills],
            [(payment.id, payment.amount) for payment in payments],
            allocations,
        )
        return {
            'customers': len(customers),
            'orders': len(orders),
            'bills': len(bills),
            **totals,
        }
