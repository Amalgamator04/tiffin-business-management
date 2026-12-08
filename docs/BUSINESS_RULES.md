# Business rules

- Billing and payment are independent states.
- Only active, unbilled orders can be finalized.
- Preview must not mutate order state.
- Finalization is explicit, atomic and tied to exact order IDs.
- Finalized bills are immutable through normal CRUD endpoints.
- Payment allocations are manual and may be split across bills.
- Payment allocations must not exceed the payment amount.
- A bill allocation must use a finalized bill belonging to the payment customer.
- Unallocated amounts remain visible; do not auto-allocate.
- Unbilled order exposure is not a finalized receivable.
- Customer identity is a permanent UUID, not a name.
- Similar-name customers must never be auto-merged.
- Historical bills/payments with uncertain links remain legacy/unverified.
