# Review — Your Liveness Probe Checks the Database. One Failover Restarts Every Healthy Pod.

- Mode: `local`
- Tags: Aspnetcore, Software Engineering, DevOps, Kubernetes, Dotnet
- Visuals: 4
- Claude usage: 343,966 in / 39,060 out tokens (Claude subscription — no extra charge)

## Your checklist

- [ ] Open https://deeppatel99.github.io/curlybrace-autopilot/posts/liveness-probe-checks-database-restarts-every-healthy-pod/paste.html (GitHub Pages), Ctrl+A, Ctrl+C, paste into https://medium.com/new-story
- [ ] Tags to add: Aspnetcore, Software Engineering, DevOps, Kubernetes, Dotnet
- [ ] Use launch-kit.md: pick the headline, submit to a publication, post on LinkedIn / X / Reddit

## Format check

- All format checks passed.

## AI reviewer report

VERDICT: NEEDS FIXES

## Issues

- [severity: high] [location: section "Why 90 seconds turns into 20 minutes" / subtitle / cover subtitle / asset "One failover, minute by minute"] The article doesn't earn its 20-minute figure.
  - The database is back at 1:30. By my calculation from the default settings, pods whose check then passes recover at about 2:00-2:30.
  - Reaching 20 minutes takes about five more kill rounds against a healthy database, the last one more than 12 minutes after it recovered. Each round needs three consecutive checks slower than 1 second.
  - One reconnect surge doesn't explain that, so "20 minutes needs no further bad luck" is wrong. "Ten times longer" in the readiness section rests on the same claim.

  -> **Fix:** either name what keeps the checks failing, or lower the number.
  - To keep 20 minutes, show the original manifest: both probes on `/healthz`, default timings, no `startupProbe`. Then replace the "Add startup time…" sentence with: "On its own, the backoff would cost you a few minutes. It reaches 20 when restarted pods keep failing: the first pod back takes the traffic of six, its connection check passes one second, and with no startup probe a slow cold start counts as failure too. Each extra round makes the next wait longer."
  - Change the last table row to "Healthy, but checks still slow under load".
  - Otherwise, change the subtitle to "How a 90-second SQL failover outlives itself, the two-endpoint fix, and the places the same bug hides afterwards." Then update the cover subtitle, the "quarter of an hour" in the hook and "ten times longer" to match.

- [severity: medium] [location: section "Prove it: break the database on purpose"] The manual test can pass without proving anything. The new liveness probe tolerates about 60 seconds of failure, so a reader who restores SQL Server after 30-45 seconds sees `RESTARTS` unchanged even if liveness still checks the database. -> Add: "Keep it down for at least three minutes. The new liveness probe takes about 60 seconds to give up, so a shorter test proves nothing." Also warn that a SQL Server deployment without a persistent volume loses the `Orders` database when scaled to zero, so readiness won't recover.

- [severity: low] [location: section "The fix is almost insultingly simple" and the test] The "complete `Program.cs`" has no minimum version. `tags: ["ready"]`, the primary constructor on `OrdersDb` and `public partial class Program;` all need C# 12. -> Add "Requires .NET 8 or later (C# 12)", and change the later note to "On .NET 8 and 9, add…".

- [severity: low] [location: section "The clue is in the events, not the logs"] Only the 503 event is shown. During a failover, connection attempts often hang, and the 1-second probe timeout fires before the app can answer. That is also the mechanism in your 2:00 row. -> Add: "If the check hangs instead of failing fast, the event reports a timeout rather than a 503. Same cause."

- [severity: low] [location: section "Three ways this will still surprise you", EF Core paragraph] It implies the check retries only when `EnableRetryOnFailure` is on. EF Core's SQL Server `ExistsAsync`, which `CanConnectAsync` calls, also has its own retry loop for some errors, including timeouts (-2) and 233. -> Add: "Even without it, EF Core's SQL Server existence check retries some connection errors itself, so don't assume the check fails fast."

- [severity: low] [location: section "Why 90 seconds turns into 20 minutes"] The 5-minute cap is given without a version or configuration qualifier. Since Kubernetes v1.35, a beta feature that is on by default lets operators lower the cap per node. -> Write "capped at 5 minutes by default".

- [severity: low] [location: section "The symptom" / asset "Probe Cheat Sheet"] "Suspect a probe or a shared dependency, not a crash" conflicts with your own later section, where a dead database makes startup code or a `BackgroundService` exit the process. A bad config value also gives identical restart counts. -> Change the cheat sheet line to "Suspect a shared cause: a probe, a dependency or a bad config. The events tell you which."

- [severity: low] [location: section "The symptom", pod listing] The restart count is slightly off. With default timings and about 10 seconds of overhead per round, a pod still failing 15 minutes after recovery would show 7 restarts, not 6. -> Recalculate it once the timeline is fixed.

- [severity: low] [location: ending] Apart from the call to action, nothing gives a reason to follow. -> Before it, add one line naming the next bug hunt, but only if that article is really planned.

## Fact-check notes for the author

- Probe defaults are a 10s period, 1s timeout and 3 failures -> VERIFIED https://kubernetes.io/docs/concepts/workloads/pods/probes/
- Liveness should cover only the app, and readiness should cover strict back-end dependencies -> VERIFIED on the same page. It also warns that badly implemented liveness probes can cause cascading failures. Quote that line, because it supports your thesis directly.
- Restart backoff is 10s, 20s, 40s and so on, capped at 5 minutes, and liveness failures can cause `CrashLoopBackOff` -> VERIFIED https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ (the first restart is immediate, and the cap is configurable)
- 40 + 80 + 160 + 300 = 580 seconds -> VERIFIED by arithmetic
- A 90-second failover produces a 20-minute outage -> UNVERIFIED. It is labelled illustrative, but the stated mechanism doesn't produce it (see the first issue).
- Most Azure SQL reconfigurations finish in less than 60 seconds, and apps should expect them -> VERIFIED https://learn.microsoft.com/en-us/azure/azure-sql/database/troubleshoot-common-connectivity-issues
- `MapHealthChecks` runs every registered check by default, and `Unhealthy` returns 503 -> VERIFIED https://learn.microsoft.com/en-us/aspnet/core/host-and-deploy/health-checks
- `Predicate = _ => false` for liveness is Microsoft's documented pattern and always reports `Healthy` -> VERIFIED on the same page
- `AddDbContextCheck` calls `CanConnectAsync` by default and needs the package you name -> VERIFIED on the same page
- The default check goes through EF's execution strategy -> VERIFIED in source: https://github.com/dotnet/efcore/blob/main/src/EFCore.SqlServer/Storage/Internal/SqlServerDatabaseCreator.cs
- Since .NET 6, an unhandled `BackgroundService` exception stops the host by default -> VERIFIED https://learn.microsoft.com/en-us/dotnet/core/compatibility/core-libraries/6.0/hosting-exception-handling
- The `public partial class Program` line is needed only on .NET 9 and earlier -> VERIFIED from search results rather than a full read of the page: https://learn.microsoft.com/en-us/aspnet/core/release-notes/aspnetcore-10.0
- App Service Health check takes one path that should check critical components, removes no instances when all are unhealthy, and replaces an instance after one hour -> VERIFIED https://learn.microsoft.com/en-us/azure/app-service/monitor-instances-health-check (at most one replacement per hour and three per day per plan)
- The C# samples and the xUnit test -> UNVERIFIED by execution. I reviewed them by reading and found no compile errors on .NET 8 or later. Run the test once on Linux and once on Windows before publishing.
