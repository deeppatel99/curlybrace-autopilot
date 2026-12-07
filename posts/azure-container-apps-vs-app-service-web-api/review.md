# Review — Your Web API Doesn't Need Container Apps. App Service Is Still Its Home.

- Mode: `local`
- Tags: Azure, Dotnet, Containers, Software Architecture, Cloud Computing
- Visuals: 4
- Claude usage: 669,507 in / 34,896 out tokens (Claude subscription — no extra charge)

## Your checklist

- [ ] Open https://deeppatel99.github.io/curlybrace-autopilot/posts/azure-container-apps-vs-app-service-web-api/paste.html (GitHub Pages), Ctrl+A, Ctrl+C, paste into https://medium.com/new-story
- [ ] Tags to add: Azure, Dotnet, Containers, Software Architecture, Cloud Computing

## Format check

- All format checks passed.

## AI reviewer report

VERDICT: NEEDS FIXES

## Issues
- [severity: high] [location: section "A taxi rank and a leased office"; table row "Background work"; section "The common wrong choice" ("Its autoscale reacts to CPU, not to your backlog")] This is wrong. Azure Monitor autoscale can scale an App Service plan on Service Bus queue length (`ActiveMessageCount`, threshold per instance). The article repeats the claim three times and uses it to argue for Container Apps. -> Rewrite all three places along these lines: "App Service autoscale can use a Service Bus queue's message count, but it scales the whole plan, never goes below one instance, and reacts more slowly. KEDA scales each worker on its own and can go to zero." Change the table cell to "WebJobs scale with the plan (rules can read queue length; minimum 1 instance)".
- [severity: medium] [location: section "Side by side…" ("On App Service, VNet integration is a setting you can turn on for an existing app"); table row "Networking"; "You pick a subnet size you can't change"] The contrast is overstated. The App Service docs say "subnet size can't be changed after assignment" too. Also, all apps in a plan share the plan's integration subnets, and VNet integration only covers outbound traffic. The real difference is that an App Service app can disconnect and move to a new subnet, while an ACA environment keeps its subnet for life. -> Say exactly that. Change the cell to "Outbound integration added or moved per app; subnet sized per plan", and drop "a subnet size you can't change" from the wrong-choice list, or add "and must rebuild the environment to move".
- [severity: medium] [location: section "The common wrong choice" ("App Service persists those keys to shared storage for you")] This is only half true, and it clashes with the slot workflow the article recommends. The Data Protection docs say each deployment slot has its own key ring. After a swap, production can't decrypt cookies or tokens issued by the old production slot, which can sign users out. The automatic key ring also depends on `%HOME%` being shared storage, which custom Linux containers don't get by default. -> Add: "…for instances within one slot. Slots each get their own key ring, so if you swap slots, persist keys to Blob Storage/Key Vault on App Service too."
- [severity: medium] [location: section "Where Container Apps clearly wins" ("A 30-second poll … matter a lot to a user waiting on a page")] The docs say the polling interval "doesn't apply to HTTP and TCP scale rules". An API that scales from zero waits for a replica to start, not for a poll. -> Change to "A few seconds of replica startup doesn't matter to a queue. It matters a lot to a user waiting on a page."
- [severity: medium] [location: asset "A queue worker's day on Container Apps", step 4–5 captions] The caption implies a jump from 0 to 10 replicas in one poll. The documented behaviour goes 0 → 1, then `min(max, desired, max(4, 2×current))`, so 1 → 4 → 8 → 10 over several 30-second polls. -> Change the last caption to "ceil(200 / 20) = 10 replicas, reached in steps (1 → 4 → 8 → 10) over a couple of minutes. A queue never notices."
- [severity: medium] [location: section "Side by side" Cost paragraph; "The decision rule" ("Never … set minReplicas: 1")] The cost argument never compares money with money. It shows that one replica exceeds the free grant but gives no price next to an App Service plan, and an always-on App Service plan also bills around the clock. The "never" rule rests on this, so the article doesn't deliver a decisive cost dimension. -> Add one dated, region-specific comparison from the official pricing pages, for example a 0.5 vCPU/1 GiB ACA replica at active rate for 30 days against a P0v3 or B1 plan. Or reframe the "never" rule around losing slots and tooling rather than cost.
- [severity: low] [location: table rows "Cost model" and "Cold start"] Missing qualifiers. Per-second billing and the idle rate apply only to the Consumption plan; Dedicated workload profiles bill per instance plus a management fee. Slots need Standard tier or higher, while Always On needs only Basic. -> Write "Consumption plan: per second…" and "Slots (Standard tier and up)".
- [severity: low] [location: section "Side by side" Networking ("You also pay for the managed load balancer and public IPs")] Correct, but only when you bring your own VNet. -> Add "with a custom VNet".
- [severity: low] [location: section "The decision rule"] The rule never mentions Container Apps **jobs** (event-driven jobs on the same KEDA rule). For a nightly import, jobs are often a better fit than a scale-to-zero app. -> Add one line: "If each message batch is finite work, consider an event-driven Container Apps job instead of a long-running worker."
- [severity: low] [location: worker code] `DefaultAzureCredential` works here, but Microsoft's guidance prefers `ManagedIdentityCredential` in production, and this article is about production hosting. -> Use `new ManagedIdentityCredential(ManagedIdentityId.FromUserAssignedClientId(...))`, or add a one-line comment explaining the choice.
- [severity: low] [location: overlap] Your published article "Azure Fundamentals: Which Service, and How to Stop Storing Passwords Entirely" may already cover choosing between App Service and Container Apps. -> Check it. If it covers the same choice, link to it in the intro and keep this piece focused on release workflow, KEDA and Data Protection, which it covers in more depth.
- [severity: low] [location: cover asset] The cover subtitle differs from the front-matter subtitle. -> Fine if that's intentional. Otherwise use the same subtitle in both.

## Fact-check notes for the author
- ACA defaults: min 0 and max 10 replicas, a default HTTP rule, 30 s polling, 300 s cooldown, and a worker with no ingress and no scale rule that scales to zero and never restarts -> VERIFIED https://learn.microsoft.com/en-us/azure/container-apps/scale-app
- Polling interval doesn't apply to HTTP/TCP rules; scale-up steps go 1, 4, 8, 16 -> VERIFIED https://learn.microsoft.com/en-us/azure/container-apps/scale-app
- `--scale-rule-identity` plus user-assigned identity for a KEDA scaler; `azure-servicebus` metadata `queueName`/`namespace`/`messageCount` -> VERIFIED https://learn.microsoft.com/en-us/azure/container-apps/scale-app
- Free grant of 180,000 vCPU-s and 360,000 GiB-s per subscription per month (= 50 vCPU-hours); idle rate only at minimum replicas; active rate above the minimum -> VERIFIED (Consumption plan only) https://learn.microsoft.com/en-us/azure/container-apps/billing
- 0.5 vCPU × 2,592,000 s = 1,296,000 vCPU-s, which is 7.2× the grant -> VERIFIED (arithmetic)
- Workload-profile subnet minimum `/27`; can't resize after creation; load balancer and public IP billed with a custom VNet -> VERIFIED https://learn.microsoft.com/en-us/azure/container-apps/custom-virtual-networks
- "App Service VNet integration subnet can be changed freely" (implied) -> WRONG: "subnet size can't be changed after assignment" https://learn.microsoft.com/en-us/azure/app-service/overview-vnet-integration
- App Service autoscale can't use queue backlog -> WRONG: Service Bus queue length is a supported autoscale metric https://learn.microsoft.com/en-us/azure/azure-monitor/autoscale/autoscale-common-metrics
- Up to nine sidecars on App Service for Linux, GA November 2024 -> VERIFIED https://learn.microsoft.com/en-us/azure/app-service/overview-sidecar and https://azure.github.io/AppService/2024/11/08/Global-Availability-Sidecars.html
- WebJobs on Linux GA, May 2025 -> VERIFIED https://azure.github.io/AppService/2025/05/01/Azure-App-Service-Webjobs-Linux-GA.html
- Swap warms the source slot and the target stays online if the swap fails; rollback = swap again; `WEBSITE_SWAP_WARMUP_PING_PATH`; `az webapp traffic-routing set --distribution`; auto swap not supported on Linux -> VERIFIED https://learn.microsoft.com/en-us/azure/app-service/deploy-staging-slots
- App Service persists Data Protection keys for you -> PARTLY: per slot only, and swaps change the key ring https://learn.microsoft.com/en-us/aspnet/core/security/data-protection/configuration/default-settings
- ACA built-in ASP.NET Core Data Protection requires ASP.NET Core 8.0.4 or later; 400s on antiforgery after scale-out -> VERIFIED https://learn.microsoft.com/en-us/aspnet/core/host-and-deploy/scaling-aspnet-apps/scaling-aspnet-apps
- Always On available from Basic tier -> UNVERIFIED in this pass; check https://learn.microsoft.com/en-us/azure/app-service/configure-common
- `az containerapp revision set-mode`, `update --revision-suffix`, `ingress traffic set --revision-weight` syntax -> UNVERIFIED in this pass; check https://learn.microsoft.com/en-us/cli/azure/containerapp
