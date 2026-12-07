# Your Web API Doesn't Need Container Apps. App Service Is Still Its Home.

## Container Apps earns its place with scale-to-zero, queue-driven scaling and independently scaled services. For a plain ASP.NET Core API, it mostly adds work.

![Your Web API Doesn't Need Container Apps. App Service Is Still Its Home.](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/azure-container-apps-vs-app-service-web-api/images/01-cover.png)

Picture a team that moved its orders API and two queue workers from App Service to Container Apps over a quarter. The reasons sounded good: containers, KEDA, pay only for what you use.

Monday, 9:02 a.m. The first request of the week hangs while a replica starts. Nobody had set a minimum replica count.

Tuesday's release. A second revision, a traffic split nobody quite trusts, and a wiki page titled "How do we roll back now?"

Six weeks later the API goes back to App Service. The workers stay where they are.

That team didn't fail. It found out, the expensive way, which workload each platform is built for. This article covers which host to pick, and which question to ask before you pick it.

## A taxi rank and a leased office

App Service is a leased office. You pay rent for the plan whether anyone is at their desk, and when someone walks in at 9 a.m. the lights are already on. Your app runs on the instances you are paying for. Scale-out exists, and autoscale rules can even read a Service Bus queue's message count, but they scale the whole plan, never go below one instance, and react more slowly.

Container Apps is a taxi rank with a dispatcher. When passengers queue up, cars arrive. At 3 a.m., with nobody waiting, there are no cars, and you pay nothing. The first passenger after a quiet spell waits for a car to be sent.

The dispatcher is [KEDA](https://learn.microsoft.com/en-us/azure/container-apps/scale-app). By default a container app has a minimum of 0 replicas and a maximum of 10, with an HTTP scale rule. Custom rules (Service Bus, Event Hubs, Kafka, Redis, CPU, memory) poll their source every 30 seconds. After the last event there is a 300-second cooldown before the app scales back to zero.

That is the whole decision. Is your workload a steady stream of passengers or a bursty queue?

## Side by side, on what actually decides it

![App Service vs Container Apps for an ASP.NET Core API](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/azure-container-apps-vs-app-service-web-api/images/02-table-1.png)

Two of those rows deserve more than a table cell.

**Cost.** On the Consumption plan, the [Container Apps free grant](https://learn.microsoft.com/en-us/azure/container-apps/billing) is 180,000 vCPU-seconds and 360,000 GiB-seconds per subscription per month. That's 50 vCPU-hours. Set `minReplicas: 1` on a 0.5 vCPU API so Monday mornings stay fast, and that one replica runs for 2,592,000 seconds in a 30-day month: 1,296,000 vCPU-seconds, more than seven times the grant. Replicas sitting at the minimum are billed at a lower idle rate. A replica serving traffic is billed at the full active rate. An always-on App Service plan bills around the clock too, so this isn't a case that Container Apps costs more. It's that the scale-to-zero saving disappears the moment you turn scale-to-zero off.

**Networking.** In Container Apps you bring the VNet when you create the environment. It needs a dedicated subnet (at least `/27` for workload-profile environments), and [you can't resize that subnet later](https://learn.microsoft.com/en-us/azure/container-apps/custom-virtual-networks). With a custom VNet, you also pay for the managed load balancer and public IPs. App Service isn't free of constraints here: its [integration subnet](https://learn.microsoft.com/en-us/azure/app-service/overview-vnet-integration) can't be resized after assignment either, every app in a plan shares the plan's integration subnet, and integration covers outbound traffic only. The real difference is that an App Service app can disconnect and move to a new subnet, while a Container Apps environment keeps its subnet for life.

## The same release, two ways

Here's how you ship version 1.4.0 of the API to 10% of users and keep a quick way back.

On App Service, you deploy to a staging slot. Production stays the swap target:

```bash
az webapp config appsettings set --resource-group rg-orders --name orders-api \
  --slot staging --settings WEBSITE_SWAP_WARMUP_PING_PATH=/healthz

az webapp deploy --resource-group rg-orders --name orders-api \
  --slot staging --src-path ./publish.zip --type zip

az webapp traffic-routing set --resource-group rg-orders --name orders-api \
  --distribution staging=10

# Happy? Clear the canary split first, then swap. Unhappy? Swap the same two slots back.
az webapp traffic-routing clear --resource-group rg-orders --name orders-api
az webapp deployment slot swap --resource-group rg-orders --name orders-api \
  --slot staging --target-slot production
```

The [swap](https://learn.microsoft.com/en-us/azure/app-service/deploy-staging-slots) warms every staging instance before it touches routing. If a warm-up fails, production is left alone. Rollback is the same swap again.

On Container Apps, you switch to multiple-revision mode and split traffic by revision name:

```bash
az containerapp revision set-mode --name orders-api --resource-group rg-orders \
  --mode multiple

az containerapp update --name orders-api --resource-group rg-orders \
  --image myacr.azurecr.io/orders-api:1.4.0 --revision-suffix v140

az containerapp ingress traffic set --name orders-api --resource-group rg-orders \
  --revision-weight orders-api--v130=90 orders-api--v140=10
```

Neither is bad. Revisions are immutable snapshots, and labels give each one a stable URL, which is a cleaner model than slots. But a slot is a whole app with its own sticky settings and host name. Most .NET teams already have pipelines and runbooks built around it. Moving a plain API means rebuilding all of that, and at the end you get back the same release workflow you started with.

There's one trap. Before you update, pin traffic to named revisions. If traffic is still set to "latest revision", the new revision takes all of it as soon as it's ready.

## Where Container Apps clearly wins: the worker

Now the workload that the team left on Container Apps. The code is an ordinary `BackgroundService`, and it runs unchanged on either host:

```csharp
using Azure.Identity;
using Azure.Messaging.ServiceBus;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;

var builder = Host.CreateApplicationBuilder(args);
builder.Services.AddSingleton(_ => new ServiceBusClient(
    builder.Configuration["ServiceBus:Namespace"]!, // sb-orders.servicebus.windows.net
    new ManagedIdentityCredential(ManagedIdentityId.FromUserAssignedClientId(
        builder.Configuration["AZURE_CLIENT_ID"]!)))); // production: no credential chain
builder.Services.AddHostedService<OrderWorker>();
builder.Build().Run();

sealed class OrderWorker(ServiceBusClient client, ILogger<OrderWorker> log) : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        await using var processor = client.CreateProcessor("orders");
        processor.ProcessMessageAsync += args =>
        {
            log.LogInformation("Processing order {Id}", args.Message.MessageId);
            return Task.CompletedTask; // AutoCompleteMessages is on by default
        };
        processor.ProcessErrorAsync += args =>
        {
            log.LogError(args.Exception, "Service Bus error");
            return Task.CompletedTask;
        };

        await processor.StartProcessingAsync(stoppingToken);
        try { await Task.Delay(Timeout.Infinite, stoppingToken); }
        catch (OperationCanceledException) { }
        await processor.StopProcessingAsync(CancellationToken.None);
    }
}
```

The difference is in where it runs. On App Service, this runs as a WebJob (generally available on Linux [since May 2025](https://azure.github.io/AppService/2025/05/01/Azure-App-Service-Webjobs-Linux-GA.html)). It needs Always On and scales with the plan's instance count. Autoscale rules can read the queue's message count, but they add instances to the whole plan, never go below one, and react more slowly. On Container Apps, the queue length drives this worker's replica count on its own, all the way down to zero:

```bash
az containerapp create --name orders-worker --resource-group rg-orders \
  --environment cae-orders --image myacr.azurecr.io/orders-worker:1.4.0 \
  --user-assigned "$UAMI_ID" --registry-server myacr.azurecr.io \
  --registry-identity "$UAMI_ID" \
  --env-vars AZURE_CLIENT_ID="$UAMI_CLIENT_ID" \
             ServiceBus__Namespace=sb-orders.servicebus.windows.net \
  --min-replicas 0 --max-replicas 10 \
  --scale-rule-name orders-queue --scale-rule-type azure-servicebus \
  --scale-rule-metadata "queueName=orders" "namespace=sb-orders" "messageCount=20" \
  --scale-rule-identity "$UAMI_ID"
```

The identity needs AcrPull on the registry and Azure Service Bus Data Receiver on the namespace. Here, the scale rule uses the same identity as the code, so neither holds a connection string. (I covered the no-secrets setup in [I Deleted Every Connection String From Our Azure Apps](https://medium.com/@thecurlybrace/i-deleted-every-connection-string-from-our-azure-apps-managed-identity-did-the-rest-8313641344e4).)

A worker that sits at zero overnight and goes to ten replicas when the nightly import lands is what Container Apps was built for. A few seconds of replica startup doesn't matter to a queue. It matters a lot to a user waiting on a page.

![A queue worker's day on Container Apps](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/azure-container-apps-vs-app-service-web-api/images/03-gif-flow-1.gif)

Two warnings. A worker without ingress depends entirely on its scale rule. If you remove the rule and leave `minReplicas` at 0, the docs are blunt: it scales to zero and has no way to start again. And ten replicas reading one queue means ten chances to see the same message twice, so the handler must be idempotent. ([Exactly-Once Delivery Is a Lie](https://medium.com/@thecurlybrace/exactly-once-delivery-is-a-lie-a-vanished-message-taught-me-that-341b6816e87c) explains why.)

## The decision rule

Use **App Service** when the workload is an HTTP API with steady traffic during business hours, your team already deploys with slots, and the "extra containers" are really sidecars: an OpenTelemetry collector, a local cache. App Service on Linux has supported [up to nine sidecars](https://learn.microsoft.com/en-us/azure/app-service/overview-sidecar) next to the main container since November 2024.

Use **Container Apps** when at least one of these is true:

- The workload is driven by a queue or stream and is idle for long periods.
- Scale-to-zero saves real money because traffic really does stop.
- You run several services that need to scale independently and find each other inside one environment.

If each message batch is finite work, consider an event-driven Container Apps job instead of a long-running worker.

Never move a plain, always-busy API to Container Apps and then set `minReplicas: 1` to hide the cold start. An always-on App Service plan bills around the clock too, so the problem isn't the bill. It's that you've switched off the one feature that set Container Apps apart, and you've lost slots and the release tooling you already knew.

Mixing them is fine. API on App Service, workers on Container Apps, one Service Bus namespace between them. That's where the hypothetical team ended up, and it's the setup I'd choose first.

## The common wrong choice, and what it costs

The wrong choice is almost always "Container Apps, because containers are modern." The cost isn't a dramatic outage. It's a series of small chores.

You add a minimum replica count and give up the saving. You rewrite the release pipeline around revisions. You pick a subnet size you can't change, and must rebuild the environment to move. And if your API issues cookies or antiforgery tokens, it can start returning 400s as soon as a second replica appears, until you share the Data Protection key ring. App Service persists those keys to shared storage for you, for instances within one slot. Slots each get their own key ring, so if you swap slots, persist keys to Blob Storage and Key Vault on App Service too. On Container Apps you either turn on the built-in ASP.NET Core Data Protection option (ASP.NET Core 8.0.4 or later) or set up [Blob Storage and Key Vault](https://learn.microsoft.com/en-us/aspnet/core/host-and-deploy/scaling-aspnet-apps/scaling-aspnet-apps) yourself.

The honest counterpoint: App Service has real weaknesses too. You pay for the plan at 3 a.m. Its autoscale can use a Service Bus queue's message count, but it scales the whole plan, never goes below one instance, and reacts more slowly. Auto swap isn't supported on Linux. If your API traffic really does drop to nothing for hours, the taxi rank wins, and you should take the cold start on purpose.

![60-Second Revision](https://raw.githubusercontent.com/deeppatel99/curlybrace-autopilot/main/posts/azure-container-apps-vs-app-service-web-api/images/04-revision.png)

> Container Apps scales to zero. That only helps a workload that's allowed to wait, so give it the queue and give the API a server that's already on.

Today, list every app you host and write one word next to each: "steady" or "bursty". Any steady API sitting on Container Apps with `minReplicas` of 1 or more is paying for a feature it can't use.

Here's my position: a plain web API belongs on App Service, even in 2026. Would you move it back? Tell me I'm wrong.

**Follow The Curly Brace for more backend war stories — no theory, only scars.**
