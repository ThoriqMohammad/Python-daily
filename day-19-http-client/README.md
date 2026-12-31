# Day 112 — counting_bloom

A **counting Bloom filter**: a Bloom filter that supports
**deletion**. Standard Bloom filters (Day 42) can't delete —
clearing a bit breaks any other item that shared it. A
counting filter replaces each bit with a 4-bit counter,
giving insert/delete symmetry.

## Build and run

```
gcc -Wall -Wextra -std=c99 -o counting_bloom counting_bloom.c
./counting_bloom              # run self-tests
./counting_bloom info         # show parameters
```

No extra flags or libraries.

## How it works

### Why standard Bloom filters can't delete

A standard Bloom filter (Day 42) stores k bits per item:
- Insert: set k bits to 1.
- Query: check if all k bits are 1.
- Delete: **impossible** — clearing a bit to 0 would break
  any other item that also set that bit.

If `apple` and `banana` share a bit `b`, then:
- Deleting `apple` would clear `b`.
- Querying `banana` would then say "definitely not present"
  — a **false negative**.

False negatives are supposed to be impossible for Bloom
filters. So deleting is disallowed.

### The counting fix

Replace each bit with a **counter**:
- Insert: **increment** k counters.
- Query: check if all k counters are **> 0**.
- Delete: **decrement** k counters.

Now deleting `apple` decrements the counters by 1 (the same
amount insert added). If `banana` also incremented one of
those counters, it goes from 2 → 1, still > 0, so `banana`
is still found. Only when the counter reaches 0 does the
slot become "empty" (no item has ever hashed to it, or
all items that did have been deleted).

### 4-bit counters, packed two per byte

The demo uses **4-bit counters** (values 0..15):
- 4 bits per slot allows up to 15 items to share a slot
  before overflow.
- Two slots per byte → 4096 slots in 2048 bytes (2 KB).
- On overflow (counter at 15, trying to increment), the
  counter **clamps** at 15 (no wrap).

### Counter packing (nibble access)

A 4-bit counter at index `i` is:
- `i / 2`: the byte index.
- `i % 2 == 0`: the low nibble (`& 0x0F`).
- `i % 2 == 1`: the high nibble (`>> 4 & 0x0F`).

```c
static uint8_t counter_get(const counting_bloom *cbf, uint32_t i)
{
    uint8_t byte = cbf->data[i / 2];
    return (i % 2 == 0) ? (byte & 0x0F) : ((byte >> 4) & 0x0F);
}
```

Setting a counter preserves the other nibble:

```c
static void counter_set(counting_bloom *cbf, uint32_t i, uint8_t value)
{
    if (i % 2 == 0)
        cbf->data[i / 2] = (cbf->data[i / 2] & 0xF0) | (value & 0x0F);
    else
        cbf->data[i / 2] = (cbf->data[i / 2] & 0x0F) | ((value & 0x0F) << 4);
}
```

### The operations

| Operation | What it does |
|-----------|--------------|
| `cbf_insert(item)` | Increment k counters for item's k slots |
| `cbf_delete(item)` | Decrement k counters for item's k slots |
| `cbf_contains(item)` | Check all k counters are nonzero |
| `cbf_used_slots()` | Count how many slots have counter > 0 |

### Example: shared slots

Insert `apple`: counters A, B, C all become 1.
Insert `banana`: if it hashes to A, B, D, then A→2, B→2, C→1, D→1.

Query `apple`: A>0, B>0, C>0 → "maybe present" ✓
Query `banana`: A>0, B>0, D>0 → "maybe present" ✓

Delete `apple`: A→1, B→1, C→0.

Query `apple`: C==0 → "definitely absent" ✓
Query `banana`: A>0, B>0, D>0 → "maybe present" ✓

Delete `banana`: A→0, B→0, D→0.
Query `banana`: A==0 → "definitely absent" ✓

Both items deleted, all counters back to zero. ✓

### Memory tradeoff

| Filter | Bits per slot | Slots | Memory |
|--------|---------------|-------|--------|
| Standard BF | 1 | 4096 | 512 bytes |
| Counting BF | 4 | 4096 | 2048 bytes |

Counting is **4x** the memory for the same slot count.
That's the cost of supporting deletion.

## Tests

The self-tests print `ok`/`FAIL`. There are 6 tests with
~20 assertions.

| Test | What it verifies |
|------|------------------|
| 1. Insert-contains | 10 items inserted, all found |
| 2. Delete | Delete removes one item; others unaffected |
| 3. Delete safety | Deleting a non-inserted item doesn't underflow |
| 4. Insert-delete-insert | Cycle works |
| 5. Delete all | All deleted → filter empty (used_slots=0) |
| 6. False positive rate | < 5% at 200 items |

Test 3 is the "defensive" check: deleting a non-inserted
item shouldn't corrupt the filter. The `counter_dec` function
clamps at 0 (won't go negative).

Test 5 is the strongest: after deleting all items, every
counter is back to 0 and `used_slots` returns 0.

Test 6 verifies the false-positive rate at moderate load
(200 items in 4096 slots, k=3). The theoretical FP rate
is ~0.25%; the test allows up to 5% (generous).

## Implementation notes

- **4-bit counters, max value 15.** If a slot is incremented
  past 15, it clamps at 15. Further inserts to that slot
  don't increase it. Deletes still decrement it (down from
  15). On very high load (>15 items sharing a slot),
  the counter can be wrong (too low for the true count),
  and deleting an item that was "clamped in" can cause a
  false negative later. For a demo with ~200 items in
  4096 slots, max ~10 items per slot on average. This is
  a known limitation; 8-bit or 16-bit counters avoid it
  at higher memory cost.

- **FNV-1a with seeds.** Same hash family as Day 42. Three
  hash functions (k=3) with different seeds. For a proper
  Bloom filter, the hashes should be independent (not just
  different seeds on the same hash).

- **No `cbf_count` (item count) API.** We track `count` in
  the struct (incremented on insert, decremented on
  delete), but it's approximate — if you delete an item
  that wasn't inserted, `count` decrements incorrectly.

- **Delete is "unsafe" if the item wasn't inserted.**
  Deleting a non-inserted item decrements counters that
  belong to other items (or were already 0). This can
  cause false negatives. Real applications ensure delete
  is only called on items that were inserted.

- **No false-negative detection.** Counting Bloom filters
  break the "no false negatives" guarantee if you delete
  an item that wasn't inserted, or if counters overflow.
  The demo doesn't try to detect these (impossible without
  tracking all items).

- **`uint32_t` for slot indices.** `CBF_BITS = 4096` fits
  in `uint16_t`, but `uint32_t` is used (more portable).

- **`CBF_K = 3` hash functions.** Not optimal for the
  given parameters (optimal k for m=4096 slots, n=200
  items is `4096/200 * ln(2) ≈ 14`). But k=3 gives
  FP ≈ 0.25%, which is acceptable for the demo. More
  hashes = more compute but lower FP.

- **The FP rate formula.** For n=200, k=3, m=4096:
  `(1 - e^(-kn/m))^3 = (1 - e^(-600/4096))^3 ≈ 0.0025`
  (0.25%). The test's "under 5%" is very generous.

- **`CBF_BITS = 4096` (2 KB of counters).** Small but
  sufficient for the tests. For 1000 items, you'd want
  ~10,000 slots (20 KB), or accept higher FP rate.

- **No concurrent access.** The demo is single-threaded.
  A production counting Bloom filter in a concurrent
  system would need atomic increments.

- **No performance claims beyond "fast".** Each operation
  is O(k) hash computations plus O(k) counter operations.
  For k=3 and short strings, microseconds.

## What you can extend

- **8-bit counters**: change `counter_get` /
  `counter_set` to return/set a full byte. Memory
  doubles (1 byte per slot), max counter is 255.
- **16-bit counters**: 2 bytes per slot, max 65,535.
- **Better hash functions**: use MurmurHash3 or
  xxHash for better distribution.
- **Kirsch-Mitzenmacher**: derive k hashes from two
  hashes (`g_i = h1 + i*h2`). Faster than k independent
  hashes, similar FP rates.
- **Optimal k calculation**: compute k from `m/n * ln(2)`.
  Not implemented (k=3 is hardcoded).
- **Dynamic resizing**: when the filter saturates,
  create a larger filter and re-insert items.
- **Merge**: `cbf_merge(a, b)` adds counters of two
  filters.
- **Serialize/deserialize**: save/load the filter
  to/from a file.
- **Estimate cardinality**: from used_slots count,
  estimate n. Formula: `n ≈ -(m/k) * ln(1 - used/m)`.
- **Test under high load**: insert 2000 items into 4096
  slots, observe the FP rate.
- **Overflow detection**: count how many slots hit
  COUNTER_MAX (15).
- **Real-world use case**: a web cache using a counting
  Bloom filter to track cached URLs with eviction.

## Assumptions to verify

- **`COUNTER_MAX = 15` (4 bits).** Any 4-bit counter holds
  0..15. On very high load, counters saturate. For the
  demo's 200 items in 4096 slots, expected max counter
  is ~10, so 15 is sufficient. On higher loads, many
  slots could saturate.

- **The FP rate formula.** For n=200, k=3, m=4096:
  `(1 - e^(-kn/m))^3 ≈ 0.0025` (0.25%). The test's
  "under 5%" should pass easily.

- **Test 6's false-positive count.** With 1000 absent
  queries at 0.25% FP rate, expect ~2-3 false positives.
  The test allows up to 50 (5% of 1000).

- **Counter arithmetic is well-defined.** `uint8_t`
  values 0..15. `counter_inc` clamps at 15.
  `counter_dec` clamps at 0.

- **`CBF_BITS` is even.** 4096 is even, so 2048 bytes.

- **No concurrent access.** Single-threaded. A concurrent
  implementation would need atomic increments.

- **Hash collisions are probabilistic.** For a good hash
  function, collisions follow Poisson distribution.
  FNV-1a is reasonably good for typical string inputs.
  For adversarial inputs, a cryptographic hash would
  be safer.

- **Python 3.9+ is not relevant here** — this is C.

- **No performance claims beyond "fast".** Each
  operation is O(k) hash computations. No specific
  benchmark numbers claimed.

## Commit message

```
Day 112: counting_bloom — 4-bit counters, deletion, false-positive rate
```
