# Scoring Logic

- Skill mastery starts from an evidence base score.
- Each alias hit in the resume increases mastery.
- Mentions in strong sections such as `skills`, `summary`, or `experience` add a bonus.
- Fit score rewards matched required skills most heavily.
- Missing required skills reduce fit score sharply.
- Adjacent prerequisite coverage provides partial credit to avoid binary scoring.

## Graph score

The ranker gets one graph-structure score per skill. It is the min-max normalized
L2 norm of the skill's Node2Vec embedding. The saved feature name is `gnn_score`.
