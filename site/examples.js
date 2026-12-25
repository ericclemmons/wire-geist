// The texts in the tabs. All of them are made up.
const EXAMPLES = [
  ["Git graph", String.raw`*   7d1d360 (HEAD -> main, tag: v1.2) Merge branch 'queues'
|\
| *   13d1f0a (queues) Merge branch 'limits' into queues
| |\
| | * 32f43f9 (origin/limits, limits) fix(limits): count per zone, not per ${"`colo`"}
| | * a651a0c feat: add a rate limiter
| * | 1d5429e test: cover the **slow** path
| |/
| * f4d8f0d feat(queue)!: retry with *backoff*
* | 5ae915c (origin/main) docs: explain ${"`cache_key`"}, closes #48
|/
* b19d94f (tag: v1.1) fix: stream the response, **not** a copy (#31)
| * 72d9cd0 (wip) Try ~~cron~~ alarms instead
|/
* 40d5b86 Keep the headers`],
  ["Markdown note", String.raw`# Launch notes
## Before Friday
- [x] Freeze the **schema**
- [x] Move ${"`cache_key`"} out of the query string
- [ ] Ask Ada about #48, she knows the *old* importer
- [ ] ~~Rename everything~~ Leave snake_case alone

## Decisions
1. One queue per zone, see [the draft](https://example.com/draft)
2. Retries stop after 2 * 3 attempts
> Keep it boring. We can always add a flag.
---
### Later
Try the same with src/*.ts and lib/*.ts`],
  ["README", String.raw`# tiny-queue
A queue that fits in **one file**. It keeps jobs in ${"`localStorage`"}.

## How it works
+----------+      +---------+      +----------+
|  add()   |----->|  queue  |----->|  worker  |
+----------+      +---------+      +----------+
                       ^                 |
                       +---- retry ------+

## Install
    npm install tiny-queue

- Works *offline*
- No dependencies, see [the source](https://example.com/src)

## Files
tiny-queue
|-- src
|   |-- index.ts
|   ${"`"}-- retry_policy.ts
${"`"}-- README.md`],
  ["Boxes and arrows", String.raw`                 +-----------------+       +-----------+
 +---------+     |     server      |------>|   cache   |
 | browser |---->|                 |       +-----------+
 +---------+     |  +-----------+  |
      ^          |  |  handler  |  |       +-----------+
      |          |  +-----------+  |<=====>|    SQL    |
      |          +--------+--------+       +-----------+
      |                   |
      |                   v
      |          +-----------------+       +-----------+
      +----------|    response     |<------|   files   |
                 +-----------------+       +-----------+

 +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
 |Ver|Op |  Len  |     Flags     |
 +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
 |            Stream             |
 +-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+

 ╭─────────────┬─────────┬──────────╮
 │ Plan        │   Price │ Requests │
 ├─────────────┼─────────┼──────────┤
 │ Free        │      $0 │     100k │
 │ Hobby       │      $5 │      10M │
 │ Growth      │    $125 │     500M │
 ╰─────────────┴─────────┴──────────╯`],
  ["File tree", String.raw`shop
|-- src
|   |-- cart
|   |   |-- add_item.ts
|   |   ${"`"}-- total.ts
|   ${"`"}-- index.ts
|-- test
|   ${"`"}-- cart.test.ts
${"`"}-- package.json

docs
├── guide
│   ├── install.md
│   └── first_steps.md
└── index.md`],
];
