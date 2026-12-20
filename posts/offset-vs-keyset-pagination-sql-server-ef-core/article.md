# Page 1 Is Instant. Page 5,000 Times Out. OFFSET vs Keyset Pagination.

## Why OFFSET gets slower with every page, why keyset pagination doesn't, and the one case where OFFSET is still the right call.

![Page 1 Is Instant. Page 5,000 Times Out.](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/offset-vs-keyset-pagination-sql-server-ef-core/images/01-cover.png)

Picture this. It's 4:40 p.m. Someone in support opens the Orders admin grid. Page 1 loads instantly.

They're looking for an order from last spring, so they type 5000 into the page box. The spinner keeps spinning.

At 2:00 a.m. the nightly CSV export, which walks the same table 1,000 rows at a time, fails with `Execution Timeout Expired`.

The next morning a customer reports seeing the same order twice while paging through their history. Nobody can reproduce it on a dev database. So which pagination should your lists use, and when is OFFSET still the right answer?

## Two ways to say "the next 50"

**OFFSET/FETCH** (`Skip`/`Take` in EF Core) gives the database a position: "sort everything, skip 249,950 rows, give me 50."

**Keyset pagination** (also called seek pagination) gives it a bookmark: "give me 50 rows that come after this exact row." The bookmark is the sort key of the last row you showed, such as `(CreatedAt, Id)`.

Think of a 600-page book. OFFSET is "turn to page 412" when the pages have no numbers, so you count from page 1 every time. Keyset is a bookmark: you open the book where you left off. Counting gets slower as the book gets thicker. A bookmark doesn't.

## What the execution plans show

This is the SQL Server query behind page 5,000 at 50 rows per page. The offset is (5,000 − 1) × 50 = 249,950.

```sql
-- OFFSET: page 5,000
SELECT Id, CreatedAt, CustomerEmail, Total
FROM dbo.Orders
ORDER BY CreatedAt DESC, Id DESC
OFFSET 249950 ROWS FETCH NEXT 50 ROWS ONLY;

-- Keyset: the 50 rows after the last row on the previous page
SELECT TOP (50) Id, CreatedAt, CustomerEmail, Total
FROM dbo.Orders
WHERE CreatedAt <= @lastCreatedAt
  AND (CreatedAt < @lastCreatedAt
       OR (CreatedAt = @lastCreatedAt AND Id < @lastId))
ORDER BY CreatedAt DESC, Id DESC;
```

Whatever plan the OFFSET query gets, it has to produce and throw away 249,950 rows before it returns 50. In the plan, the `Top` operator carries an `Offset` attribute with that skip count. The [ORDER BY docs](https://learn.microsoft.com/en-us/sql/t-sql/queries/select-order-by-clause-transact-sql) point to this attribute.

Which plan does the work depends on how the query arrives. With a literal `OFFSET 249950`, the optimizer knows it needs a quarter-million rows, so it will usually choose a clustered index scan plus a Top N sort. EF Core parameterizes the offset, though, so the cheap seek-and-lookup plan compiled for page 1 gets cached and reused at page 5,000. The `(CreatedAt, Id)` index doesn't cover `CustomerEmail` and `Total`, so that reused plan now does 250,000 key lookups. Either way, the cost grows with the page number.

The keyset query gets an **Index Seek**. It jumps to `@lastCreatedAt` in the B-tree and reads about 50 rows, with key lookups only for those 50. Page 5,000 costs the same as page 2. OFFSET costs O(offset + size). Keyset costs O(log n + size), which is effectively flat.

You don't have to take my word for it. Run both queries at page 2 and at page 5,000 with `SET STATISTICS IO ON` and compare the logical reads on `Orders`. I covered reading those numbers in [Indexes & Query Tuning: Your Query Was 200ms. Now It's 8 Seconds. Nothing Changed.](https://medium.com/@thecurlybrace/indexes-query-tuning-your-query-was-200ms-now-its-8-seconds-nothing-changed-d2e22e87e2b2)

## Side by side, on the things that decide it

![OFFSET/FETCH vs Keyset](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/offset-vs-keyset-pagination-sql-server-ef-core/images/02-table-1.png)

Your admin grid sorts newest first. While someone reads page 1, twelve new orders come in. They click Next, and `OFFSET 50` now lands twelve rows earlier than before, so they see twelve orders from page 1 again. If rows get deleted, the opposite happens: rows move up past the page boundary and the user never sees them.

The [EF Core pagination docs](https://learn.microsoft.com/en-us/ef/core/querying/pagination) list both problems, the growing cost and the shifting rows. They recommend keyset pagination as the alternative.

## The same grid in EF Core, both ways

Code targets .NET 8+ / EF Core 8+ on SQL Server 2012+ or Azure SQL.

The model and the index both pagination styles depend on:

```csharp
using Microsoft.EntityFrameworkCore;

public sealed class Order
{
    public int Id { get; set; }
    public DateTime CreatedAt { get; set; }
    public string CustomerEmail { get; set; } = "";
    public decimal Total { get; set; }
}

public sealed class ShopDb(DbContextOptions<ShopDb> options) : DbContext(options)
{
    public DbSet<Order> Orders => Set<Order>();

    protected override void OnModelCreating(ModelBuilder modelBuilder) =>
        modelBuilder.Entity<Order>().HasIndex(o => new { o.CreatedAt, o.Id });
}
```

Both columns sort in the same direction, so SQL Server can read this ascending index backwards for `DESC, DESC`. If you sort the columns in different directions, you need a matching index. EF Core 7+ supports that with [`IsDescending()`](https://learn.microsoft.com/en-us/ef/core/modeling/indexes).

### OFFSET: one line, and that's the trap

```csharp
using Microsoft.EntityFrameworkCore;

public static class OffsetQueries
{
    public static Task<List<Order>> GetPageAsync(
        ShopDb db, int page, int size, CancellationToken ct) =>
        db.Orders.AsNoTracking()
            .OrderByDescending(o => o.CreatedAt)
            .ThenByDescending(o => o.Id)
            .Skip((page - 1) * size)
            .Take(size)
            .ToListAsync(ct);
}
```

On SQL Server, EF Core translates `Skip`/`Take` into the `OFFSET ... ROWS FETCH NEXT ... ROWS ONLY` query shown earlier. That query works well for the first few pages and gets slower as the table grows.

### Keyset: a bookmark and a compound WHERE

```csharp
using Microsoft.EntityFrameworkCore;

public sealed record OrderCursor(DateTime CreatedAt, int Id);

public static class KeysetQueries
{
    public static async Task<(List<Order> Items, OrderCursor? Next)> GetAfterAsync(
        ShopDb db, OrderCursor? after, int size, CancellationToken ct)
    {
        IQueryable<Order> query = db.Orders.AsNoTracking();

        if (after is not null)
        {
            var lastCreatedAt = after.CreatedAt;
            var lastId = after.Id;

            query = query.Where(o =>
                o.CreatedAt <= lastCreatedAt &&
                (o.CreatedAt < lastCreatedAt ||
                 (o.CreatedAt == lastCreatedAt && o.Id < lastId)));
        }

        var items = await query
            .OrderByDescending(o => o.CreatedAt)
            .ThenByDescending(o => o.Id)
            .Take(size + 1)
            .ToListAsync(ct);

        var hasMore = items.Count > size;
        if (hasMore) items.RemoveAt(size);

        var next = hasMore ? new OrderCursor(items[^1].CreatedAt, items[^1].Id) : null;
        return (items, next);
    }
}
```

Three details here matter.

![The three details that make keyset correct and fast](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/offset-vs-keyset-pagination-sql-server-ef-core/images/03-gif-code-1.gif)

The `Id` tie-breaker is required. `CreatedAt` alone isn't unique, and the EF docs warn that a non-unique sort order skips rows with either method. The redundant `CreatedAt <= lastCreatedAt` gives SQL Server a single range to seek on. Without it, the optimizer has to work out the range from the `OR`.

PostgreSQL can write this more simply as a row-value comparison, `(CreatedAt, Id) < (@d, @id)`. EF Core has no general LINQ syntax for row values yet ([#26822](https://github.com/dotnet/efcore/issues/26822), still on the backlog). On PostgreSQL, the [Npgsql provider (7.0+)](https://www.npgsql.org/efcore/release-notes/7.0.html) has it: `.Where(o => EF.Functions.LessThan(ValueTuple.Create(o.CreatedAt, o.Id), ValueTuple.Create(lastCreatedAt, lastId)))`. On SQL Server, which has no row-value comparison, write the expanded form.

To the client, send the cursor as an opaque token (base64 JSON is fine), not as two raw query-string parameters that people will start changing by hand. Still validate it on the server. Base64 hides the cursor from casual editing, but it doesn't protect it.

### The export job becomes a loop

```csharp
using System.Globalization;
using Microsoft.EntityFrameworkCore;

public static class OrderExport
{
    public static async Task ExportAsync(ShopDb db, TextWriter csv, CancellationToken ct)
    {
        OrderCursor? cursor = null;
        do
        {
            var (items, next) = await KeysetQueries.GetAfterAsync(db, cursor, 1_000, ct);
            foreach (var o in items)
                await csv.WriteLineAsync(string.Create(CultureInfo.InvariantCulture,
                    $"{o.Id},{o.CreatedAt:O},{o.Total}"));
            cursor = next;
        } while (cursor is not null);
    }
}
```

The last batch costs the same as the first. With OFFSET, every batch cost more than the one before. That's why the 2 a.m. job in the scene timed out on a later batch.

## The decision rule

**Use keyset** for any list that can grow without limit: admin grids, infinite scroll, public API endpoints, mobile feeds and every export or background batch job.

**Use OFFSET** only when both of these are true: the result set has a small upper bound (a filtered search capped at a few hundred rows, or a settings table), **and** users really need to jump to page N.

**Use both** when a product owner insists on numbered pages over a large table. The EF docs suggest this hybrid: keyset for Next and Previous, OFFSET only for the occasional direct jump. Then cap how deep a jump can go. Nobody reads page 5,000. They want a date filter.

**Never use OFFSET** in a job that walks the whole table. Each batch rereads every row from the batches before it.

## What keyset still won't fix

**Sorting by any column.** If the grid lets users sort by 12 columns, keyset needs a matching `(Column, Id)` index for each sort you want to be fast. Choose the three sorts people actually use. Let the rest stay slow, or remove them.

**Nullable sort keys.** SQL Server sorts `NULL` as the lowest value, and `NULL < @x` is never true, so rows with `NULL` drop out of your WHERE. Use non-nullable sort columns, or handle `NULL` explicitly in the predicate.

**"Showing 1–50 of 2,481,903."** `COUNT(*)` over a large filtered set costs the same whichever pagination you use. Cache it, show an estimate, or show "50+".

**Previous page.** Flip both comparisons and both sort directions, fetch, then reverse the list in memory. It's not hard, but you have to write it.

## The common wrong choice, and what it costs

The default most of us ship is `Skip((page - 1) * size).Take(size)` on every list, because it's one line and the demo table has 200 rows. It costs nothing until the table grows. Then the deep pages slow down, the export job times out, and users see duplicate rows that nobody can reproduce in a dev database. Switching later means changing the API contract from `?page=` to `?cursor=`, and every client has to change too.

![60-Second Revision](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/offset-vs-keyset-pagination-sql-server-ef-core/images/04-revision.png)

> OFFSET gives the database a page number to count to. Keyset gives it a bookmark. Any list that can grow needs the bookmark.

Do this today: search your codebase for `.Skip(` and look at every place it runs in a background job or an export. Those are the ones that will time out first.

My hot take: page-number UIs on large tables are a product decision, and the fix is a better filter, not a better query. Has your team ever had a user who really needed page 417? Tell me I'm wrong.

**Follow The Curly Brace for more backend war stories — no theory, only scars.**
