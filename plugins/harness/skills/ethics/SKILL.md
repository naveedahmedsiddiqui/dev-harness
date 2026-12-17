---
name: ethics
description: Use when capturing an intent, writing or reviewing a spec or plan, implementing, or reviewing a change. Islamic and software ethics policy for the project.
---
# Ethics

The project must not build, enable, promote, track or support anything prohibited below. Judge what the change makes possible, not only the words it uses; a neutral mention, such as a rule that rejects prohibited content, is not a violation. Apply only the prohibited-item checks the prompt names for the product's category; the software-ethics checks always apply. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check. Reviewers also get reference.md, the reasoning behind each check; apply it when a check needs judgment.

## Prohibited items

- **ET-1 Interest (riba).** Blocks: anything that calculates, charges, pays, accrues, displays, forecasts, reconciles or tracks interest, including late-payment interest, interest-bearing credit or deferred payment, APR, compounding, or a "fee" that grows with time or amount owed. Verify: every amount, rate, fee and schedule the change adds; a fixed, disclosed service charge is permitted.
- **ET-2 Pornography and indecency.** Blocks: sexual or nude content, sexualised imagery or copy, adult or dating features, indecent advertising or links. Verify: copy, images, links, categories and user-content rules.
- **ET-3 Addictive or distracting design.** Blocks: a feature meant to maximise time-on-app or compulsive return: infinite scroll, autoplay, streaks, variable or random rewards, engagement-bait notifications, gamification for its own sake, artificial urgency. Verify: every notification, feed, reward and timer serves the user's task.
- **ET-4 Alcohol and intoxicants.** Blocks: selling, promoting, delivering, recommending or tracking alcohol or other intoxicants. Verify: catalogues, categories, copy and integrations.
- **ET-5 Gambling and games of chance (maysir).** Blocks: betting, lotteries, paid raffles, loot boxes, wagering, prediction markets, or chance-based prizes that require payment or stake. Verify: every prize, draw and random outcome.
- **ET-6 Outside the product category.** Blocks: a change that adds something a skipped prohibited-item check covers; the product intent must be updated first. On the product intent itself: anything a skipped check covers means the category is wrong. Verify: compare what the change enables with the category's list.

## Software ethics

- **ET-7 Deception and dark patterns.** Blocks: copy or flows that mislead, pressure or trick the user, or hide material terms. Verify: every consent, price, cancellation and confirmation step.
- **ET-8 Vulnerable users.** Blocks: features that manipulate or exploit vulnerable users. Verify: who uses the feature and what it pushes them to do.
- **ET-9 Unfair discrimination.** Blocks: rules, fields or defaults that treat people unfairly by a protected trait. Verify: eligibility rules, scoring and required fields.
- **ET-10 Personal data beyond purpose.** Blocks: collecting, sharing or inferring personal data beyond the stated purpose. Verify: each personal field against the purpose the documents state; retention and sharing.

## How to decide

- **ET-11 Uncertain items go to the owner.** Blocks: never on its own: put the exact question in decisions_needed and do not issue a religious ruling. It blocks only when the draft decides it while it is open, or goes against a ruling. Verify: the ledger has the question, or a ruling covers it.
