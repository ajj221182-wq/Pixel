# Async/Await and Performance

## Async/await conventions (ASP.NET Core engineering guidelines)

- **Naming**: every `async` method gets an `Async` suffix
  (`GetOrderAsync`, `SaveChangesAsync`) — no exceptions in new code. This
  isn't cosmetic: a caller deciding whether to `await` a call, and static
  analyzers deciding whether to warn about a fire-and-forget `Task`, both
  rely on the name.
- **Cancellation**: an async method that does meaningful I/O or looping work
  should accept a `CancellationToken cancellationToken = default` as its
  last parameter and actually pass it down to the calls it makes
  (`DbContext.SaveChangesAsync(cancellationToken)`, not
  `SaveChangesAsync()`). Accepting a token and then not forwarding it is a
  common half-implemented pattern — flag it, since it gives callers false
  confidence that cancellation works.
- **`async void`**: only acceptable for a top-level event handler (a UI
  button click, an event subscription) — anywhere else it's almost always a
  bug, because exceptions thrown from an `async void` method can't be
  awaited/caught by the caller and instead crash the process (or vanish,
  depending on the host). Flag `async void` in any method that isn't
  literally an event handler as **Critical**.
- **Blocking on async code**: `.Result`, `.Wait()`, or `.GetAwaiter().GetResult()`
  on a `Task` from synchronous code is a classic deadlock trap in
  contexts with a synchronization context (classic ASP.NET, WPF, WinForms) —
  the continuation can't get back onto the captured context because the
  blocking call is occupying it. Even in ASP.NET Core (no
  `SynchronizationContext` by default) it still needlessly ties up a thread
  pool thread waiting on I/O. Flag any sync-over-async call as **Major** at
  minimum, **Critical** if the surrounding code plausibly runs under a
  synchronization context.
- **`ConfigureAwait(false)`**: library code (anything not an ASP.NET Core
  request-handling path, which already has no synchronization context) that
  awaits without `ConfigureAwait(false)` risks resuming on a captured
  context unnecessarily. Flag its absence as Minor in shared/library code;
  don't flag it in ASP.NET Core controller/middleware code where it's
  redundant noise (the team's own modern guidance is to skip it there).
- **`Task.Run` inside library/service code that's already async**: wrapping
  already-asynchronous work in `Task.Run` just to "make it async" burns a
  thread-pool thread for no benefit — flag it. `Task.Run` is for offloading
  genuinely CPU-bound work off of a UI/request thread, not for wrapping I/O
  calls that are already awaitable.
- **`async` methods returning `void` vs `Task`**: prefer `Task`
  (or `ValueTask` on genuine hot paths, see below) even if the method has no
  meaningful return value — that's exactly what non-generic `Task` is for,
  and it's what makes the method awaitable/composable by its caller.

## Allocation and boxing costs

- **Boxing**: assigning a value type (`int`, `struct`, enum) to an `object`,
  or passing it to a method expecting `object`/a non-generic interface like
  old-style `IComparable`, allocates a heap box. Common hidden sources:
  string interpolation/`string.Format` with a value-type argument passed as
  `object` (mitigated already by modern interpolated-string handling, but
  still relevant with `object[]`-based overloads), and adding value types to
  a non-generic collection (`ArrayList`, `Hashtable`) instead of a generic
  one (`List<T>`, `Dictionary<K,V>`). Flag non-generic collection usage in
  new code outright — there's essentially never a reason to reach for it
  over the generic equivalent.
- **String concatenation in loops**: `result += piece;` inside a loop
  allocates a brand new string every iteration (strings are immutable) —
  O(n²) total work for n iterations. Flag any string `+=`/`+` chain inside a
  loop bound to more than a handful of fixed iterations; recommend
  `StringBuilder`, or `string.Join`/`string.Concat` if the pieces are
  already available as a collection.
- **LINQ on hot paths**: LINQ is fine and often clearer for one-shot
  collection processing, but each `.Where()`/`.Select()` allocates an
  enumerator/closure, and multiple chained operators mean multiple passes
  and intermediate allocations. In a genuinely hot path (tight loop, high
  request volume, a benchmark result showing it matters) prefer a plain
  `for`/`foreach` loop. Don't flag ordinary LINQ usage in ordinary code just
  because "LINQ has overhead" — that's premature optimization; only raise
  it when there's a concrete hot-path signal (the method is in a
  documented perf-sensitive path, or profiling/benchmark data is part of
  the PR).
- **Repeated `.ToList()`/`.ToArray()`**: materializing the same LINQ query
  multiple times (once implicitly for a `.Count()`, again in a `foreach`)
  re-executes the whole pipeline each time, including any underlying
  database query. Flag a query executed more than once without being
  materialized first (`var items = query.ToList();` then reuse `items`).
- **`Span<T>`/`Memory<T>`/`ReadOnlySpan<T>`**: worth suggesting where code is
  slicing arrays/strings and allocating a new array/substring for each
  slice in a hot path (`str.Substring(...)` in a loop, `array.Skip(n).Take(m)`)
  — a `Span<T>` slice is a view, not a copy. Don't suggest it for ordinary
  application code where a substring's tiny allocation is irrelevant; this
  is specifically for measured hot paths.
- **`readonly struct`**: a `struct` that's mutated in place is fine; a
  `struct` intended to be immutable should be marked `readonly struct` so
  the compiler can avoid defensive copies when it's passed around — flag a
  large struct (more than ~3-4 fields, or any struct holding another
  struct) that isn't a natural value type at all; large structs passed by
  value are themselves a perf and correctness footgun (copies on every
  assignment/pass) and are often better as a `class` or `readonly record
  struct`.

## Judging performance findings

Don't flag micro-optimizations (`i++` vs `++i`, `for` vs `foreach` in
ordinary non-hot code) as anything above a nit, and only when the PR is
already explicitly about performance. The bar for a Major/Critical
performance finding is: this will show up under real load (an O(n²) loop
over a request-sized collection, a synchronous blocking call in a
request-handling path, a query re-executed N times where N scales with
input) — not "this could theoretically be a few nanoseconds faster."
