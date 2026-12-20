# Review — Page 1 Is Instant. Page 5,000 Times Out. OFFSET vs Keyset Pagination.

- Mode: `local`
- Tags: SQL, Dotnet, Entity Framework, Database, Performance
- Visuals: 4
- Claude usage: 235,178 in / 28,270 out tokens (Claude subscription — no extra charge)

## Your checklist

- [ ] Open https://deeppatel99.github.io/curlybrace-autopilot/posts/offset-vs-keyset-pagination-sql-server-ef-core/paste.html (GitHub Pages), Ctrl+A, Ctrl+C, paste into https://medium.com/new-story
- [ ] Tags to add: SQL, Dotnet, Entity Framework, Database, Performance

## Format check

- All format checks passed.

## AI reviewer report

VERDICT: NEEDS FIXES

## Issues
- [severity: medium] [location: section "The same grid in EF Core, both ways", PostgreSQL paragraph] "EF Core can't express that in LINQ yet ([#26822]), so you write out the expanded form on every provider" is wrong for PostgreSQL. Issue #26822 is still open, but it only covers EF Core itself. The Npgsql EF Core provider has translated row-value comparisons since 7.0, through `EF.Functions.GreaterThan(ValueTuple.Create(...), ValueTuple.Create(...))` and its siblings, and its release notes use keyset pagination as the example. -> Rewrite as: "EF Core has no general LINQ syntax for row values yet (#26822, still on the backlog). On PostgreSQL, the Npgsql provider (7.0+) has it: `.Where(o => EF.Functions.LessThan(ValueTuple.Create(o.CreatedAt, o.Id), ValueTuple.Create(lastCreatedAt, lastId)))`. On SQL Server, which has no row-value comparison, write the expanded form."
- [severity: medium] [location: title / cover / hook] "20ms" and "9 Seconds" are in the headline, but nothing backs them: no table size, no hardware, no measurement, and no author notes. The article itself says "You don't have to take my word for it." That makes these invented figures sitting in the title. -> Either (a) seed a reproducible table (for example 2.5M `Orders` rows), run both queries, and print the measured duration and `SET STATISTICS IO` logical reads in the "What the execution plans show" section, keeping the title numbers only if they match, or (b) present the scene as illustrative ("Picture this…") and take the specific timings out of the title.
- [severity: medium] [location: section "What the execution plans show" / cover subtitle "with plans and EF Core code for both"] The promise is plans, but the section only describes them in prose. It shows no operator output, no logical reads and no Offset attribute value. A senior reader wants evidence. -> Add the measured logical reads for page 2 and page 5,000 under both methods (one short `STATISTICS IO` excerpt for each). This is the single strongest proof the article could include.
- [severity: low] [location: section "What the execution plans show", first plan description] The article says the plan scans the non-covering `(CreatedAt, Id)` index and does key lookups for every skipped row. For a literal `OFFSET 249950`, SQL Server will usually reach the tipping point and choose a clustered index scan plus a Top N sort instead. The lookup-per-skipped-row plan really shows up because EF Core sends the offset as a parameter, so the plan compiled for page 1 gets cached and reused for page 5,000. -> Say this directly: "EF parameterizes the offset, so the cheap seek-and-lookup plan compiled for page 1 is reused at page 5,000, and now does 250,000 key lookups." This is accurate and teaches more.
- [severity: low] [location: asset "diagram" verdict] "Keyset costs O(size)" leaves out the B-tree descent. -> "Keyset costs O(log n + size), effectively flat."
- [severity: low] [location: section "The export job becomes a loop"] `$"{o.Id},{o.CreatedAt:O},{o.Total}"` formats `Total` with the current culture. Many of your readers run in cultures that use a decimal comma, and there it writes `12,50` and breaks the CSV. -> Use `csv.WriteLineAsync(string.Create(CultureInfo.InvariantCulture, $"{o.Id},{o.CreatedAt:O},{o.Total}"))` and add `using System.Globalization;`.
- [severity: low] [location: section "The same grid in EF Core, both ways"] There is no version qualifier for the code. The primary-constructor `DbContext` needs C# 12 (.NET 8+), and OFFSET/FETCH needs SQL Server 2012+. -> Add one line: "Code targets .NET 8+ / EF Core 8+ on SQL Server 2012+ or Azure SQL."
- [severity: low] [location: section "Keyset: a bookmark and a compound WHERE", opaque cursor paragraph] "base64 JSON is fine" could be read as making the token safe. Base64 does nothing against tampering. -> Add: "Still validate it on the server. Base64 hides the cursor from casual editing, but it doesn't protect it."
- [severity: low] [location: asset "gif"] The steps go lines 3–4 → 2 → 7–8 → 9, so the highlight jumps backwards. -> Put the `[2,2]` step first so the animation reads top to bottom.
- [severity: low] [location: asset "diagram"] Its four points per side repeat the paragraph right above it, so it adds nothing the prose doesn't. -> Once you have measured numbers, put them in the diagram's points (for example "Logical reads: N" versus "Logical reads: M") so it carries the evidence. Otherwise cut the paragraph or the diagram.
- [severity: low] [location: hook / overlap with "Indexes & Query Tuning: Your Query Was 200ms. Now It's 8 Seconds. Nothing Changed."] The title pattern (small ms → several seconds) and the line "Nobody changed the query" closely mirror that earlier article. Readers who know the back catalogue will feel déjà vu. (I couldn't read the earlier article's body because Medium returned 403, so I can't confirm overlap in content. The link to it is a good way to build on it.) -> Change the hook beat, for example replace "Nobody changed the query. The table just got bigger." with something about the user getting duplicate rows. Make sure the earlier article doesn't already walk through OFFSET vs seek. If it does, cut that explanation here and link to it.
- [severity: low] [location: front matter tags] "Sql" isn't standard casing. -> Use `SQL` (and check the tag matches the one used on your other SQL articles).
- [severity: low] [location: section "Side by side…"] "Most people miss the stability row." is filler. -> Start the paragraph at "Your admin grid sorts newest first."

## Fact-check notes for the author
- EF Core docs list both OFFSET problems (growing cost, rows skipped or shown twice under concurrent changes) and recommend keyset as the alternative -> VERIFIED https://learn.microsoft.com/en-us/ef/core/querying/pagination
- EF docs warn that a non-unique ordering skips rows whichever pagination method you use -> VERIFIED https://learn.microsoft.com/en-us/ef/core/querying/pagination
- EF docs suggest a hybrid: keyset for next/previous, offset for jumping to a page -> VERIFIED https://learn.microsoft.com/en-us/ef/core/querying/pagination
- Row-value comparisons aren't expressible in EF Core LINQ, tracked by #26822 -> VERIFIED for EF Core in general (the issue is open, on the backlog) https://github.com/dotnet/efcore/issues/26822. "On every provider" is WRONG: Npgsql 7.0+ supports them, see https://www.npgsql.org/efcore/release-notes/7.0.html
- The OFFSET value appears as the Offset attribute of the TOP operator in execution plans -> VERIFIED https://learn.microsoft.com/en-us/sql/t-sql/queries/select-order-by-clause-transact-sql
- SQL Server treats NULL as the lowest value when sorting -> VERIFIED https://learn.microsoft.com/en-us/sql/t-sql/queries/select-order-by-clause-transact-sql
- OFFSET/FETCH needs SQL Server 2012 (11.x)+ -> VERIFIED https://learn.microsoft.com/en-us/sql/t-sql/queries/select-order-by-clause-transact-sql
- Per-column index sort order with `IsDescending()` in EF Core 7+ -> VERIFIED https://learn.microsoft.com/en-us/ef/core/modeling/indexes (the API, `IsDescending(false, true)`) and https://learn.microsoft.com/en-gb/dotnet/api/microsoft.entityframeworkcore.indexattribute.alldescending?view=efcore-7.0 (the API exists in EF Core 7.0). The current indexes page doesn't state the version, so "7+" comes from the 7.0 API reference.
- EF docs: the index should match the pagination ordering, as a composite index -> VERIFIED https://learn.microsoft.com/en-us/ef/core/querying/pagination
- "Page 1 loads in 20 ms, page 5,000 takes 9 seconds" -> UNVERIFIED: no measurement, table size or source. Measure it on a seeded table and publish the setup with the numbers.
- "So 250,000 rows go through the scan" / key lookup per skipped row -> UNVERIFIED as the usual plan for a literal offset. It's plausible for a reused parameterized plan. Confirm with the actual plan, and compare with https://learn.microsoft.com/en-us/sql/relational-databases/performance/display-an-actual-execution-plan
- The keyset `CreatedAt <= @last` redundant predicate gives a single seek range -> UNVERIFIED (reasonable and well known, but there's no official doc for it). Confirm in the actual plan that the Seek Predicate shows a single range.
- Overlap with "Indexes & Query Tuning…" -> UNVERIFIED: Medium returned 403. Check the body of the earlier article by hand.
