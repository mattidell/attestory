# Retrospective: The Mortgage Explanation Shows Every Conflict and Comparison

Milestone key: mortgage-explanation-membership. Plan:
`docs/phases/engine-breadth/milestones/mortgage-explanation-membership.md`.
Closed 2026-11-30. Projection change only; no ADR.

## What happened

f1098-box-order found two places in the mortgage borrowing explanation
where the order of a set walk chose which records appear: a report's
answer conflicts came from the last borrowing visited, and two payment
comparisons shared one claim slot. Track 1 inventoried the readers,
showed each loss on the base under one walk order, merged conflicts with
their borrowing named, and keyed claims by their extra identity keys,
failing closed on a true collision. The review was ready, with a note
that the claim rows themselves still followed the walk; the foreman
sorted them by key and extended the walk test, which fails without the
sort. The page's repeated claim sentences are parked. This was the
first milestone dispatched to grok as the primary sub-agent.

## What worked

- Projecting each case under ascending and descending walks of the same
  current set exposed every remaining order and membership dependence,
  including one the build had missed.

## What to change

- A builder fixing membership should assert full sequence equality across
  both walks, not only set equality; the set check passed while the rows
  still swapped.
