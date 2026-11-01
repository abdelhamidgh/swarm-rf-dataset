# Suggested PR title

Validate clean insertion, label boundaries and channel statistics

# Description

Add independent checks for packet placement, unchanged samples, measured message
power, insertion-log/label consistency, skip reasons and channel statistics.
Cover 49%/50%/51% packet boundaries and mixed full/partial windows. Add a replay
audit that checks the saved dataset against its source recordings and exports
per-pair statistics. Correct UTF-8 reading in the existing demo test on Windows.

Validation: 49 tests passed; CLI demo completed; saved dataset audit passed for
8 pairs, 480 examples and 26 inserted messages.

Full real Mavic Air/Pro build and audit also passed: 400 examples, 249 eligible
gaps, 95 inserted messages. Recording acquisition settings follow project
defaults and still need confirmation against original recording metadata.
Member 1 overlap integration remains pending.
This branch is based on Member 3's `de85235`; select the PR base according to
whether Member 3 has already merged, so reviewers see only Member 4 changes.
Reviewer: Member 3. No tests removed or weakened.
