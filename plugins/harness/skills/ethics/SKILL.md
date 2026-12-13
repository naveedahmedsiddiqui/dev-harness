---
name: ethics
description: Use when capturing an intent, writing or reviewing a spec or plan, implementing, or reviewing a change. Islamic and software ethics policy for the project.
---
# Ethics

The project must not build, enable, promote, track or support anything prohibited below. Judge what the change makes possible, not only the words it uses. A neutral mention is not a violation, for example this policy itself or a rule that rejects prohibited content.

## Prohibited (blocking)

1. **Interest (riba).** Calculating, charging, paying, accruing, displaying, forecasting, reconciling or tracking interest. This includes late-payment interest, interest-bearing loans or credit, APR, compounding, interest-bearing deferred payment, and interest disguised as a "fee" that grows with time or amount owed.
2. **Pornography and indecency.** Sexual or nude content, sexualised imagery or copy, adult or dating/hook-up features, and indecent advertising or links.
3. **Addictive or distracting design.** Features meant to maximise time-on-app or compulsive return rather than serve the user's task: infinite scroll, autoplay, streaks, variable or random rewards, engagement-bait notifications, leaderboards or gamification for its own sake, artificial urgency, and games or entertainment that pull people away from their obligations.
4. **Alcohol and intoxicants.** Selling, promoting, delivering, recommending or tracking alcohol or other intoxicants.
5. **Gambling and games of chance (maysir).** Betting, lotteries, paid raffles, loot boxes, wagering, prediction markets and chance-based prizes that require payment or stake.

## Software ethics (blocking when material)

Deceptive copy or dark patterns. Manipulating or exploiting vulnerable users. Unfair discrimination. Collecting, sharing or inferring personal data beyond the stated purpose. Hiding material terms from the user.

## Checks by product category

The product intent declares an industry category from the harness list (config/categories.json, which a project may extend). Each category lists the prohibited items that can apply to it, and the prompt names them. The software-ethics checks always apply.

- **Product intent:** apply every listed check to everything the product will do. If the document describes something a skipped check covers, the category is wrong: block.
- **Later intents, specs, plans and code:** apply only the listed checks, to what the change newly makes possible.
- **Moving outside the category:** if a change adds something a skipped check covers, for example a paid raffle in a finance app, block and ask for the product intent to be updated first.

## How to decide

- **Clear violation:** block. Name the category, file and line or section, and the evidence.
- **Uncertain:** block with "needs owner ruling" and the exact question. Do not issue a religious ruling of your own. Escalate to the named owner (CODEOWNERS for the record).
- **Owner ruling recorded:** an approved product intent, intent, spec or plan may record the owner's ruling for a specific item, or the owner may rule in a PR comment (see "Owner rulings" in harness:review-report). Accept a ruling for that item only; still check everything else.
- Suggest a permitted alternative where one is obvious, for example a fixed, disclosed service charge instead of time-based interest, or an opt-in summary instead of engagement notifications.
- Review the change in front of you and what it newly enables. Report pre-existing concerns as non-blocking notes.
