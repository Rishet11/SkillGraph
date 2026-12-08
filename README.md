# SkillGraph

Turn a resume and job description into a prerequisite-aware learning plan.

SkillGraph extracts skills from both documents, estimates current mastery, finds gaps, and
orders those gaps against a dependency graph. It then attaches learning resources from a
curated catalog.

![SkillGraph home page](docs/screenshots/homepage.png)

<details>
<summary>Software engineering demo screenshot</summary>

![SkillGraph software engineering learning path](docs/screenshots/swe-demo.png)

</details>

*These screenshots are from an earlier version of the UI.*

## Pipeline

| Stage | Implementation | Purpose |
| --- | --- | --- |
| Skill extraction | `all-MiniLM-L6-v2` | Match resume and job-description text to a predefined skill list |
| Optional fallback | Gemini 1.5 Flash | Classify sparse inputs against the same predefined list |
| Mastery scoring | Weighted rules | Combine frequency, recency, and job relevance |
| Dependency graph | NetworkX DAG | Identify missing prerequisites and valid next skills |
| Graph-structure score | Norm of a Node2Vec embedding, scaled to 0–1 | Give the ranker one graph score per skill |
| Gap ranking | LightGBM LambdaRank | Rank candidate skills using job weight, mastery, graph score, and degree |
| Path construction | Greedy frontier traversal | Choose the highest-ranked skill whose prerequisites are met |
| Resource selection | Curated catalog lookup | Match each skill to a course or a direct learning-resource link |

The local semantic matcher is the default. Gemini is used only when `GEMINI_API_KEY` is set
and `SKILLGRAPH_ENABLE_GEMINI=1`.

## Results

The dataset has 1,000 synthetic profiles and 19,756 skill-label pairs. The model trains
on 800 profiles and 15,759 pairs. The holdout has 100 profiles per domain.

NDCG measures agreement with the label order and gives more weight to the top ranks.
The random row shows the mean ± standard deviation across 30 seeds.

| Method | Overall @5 | Overall @10 | Software @5 | Software @10 | Data @5 | Data @10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| LambdaRank | 0.8405 | 0.8907 | 0.8738 | 0.9152 | 0.8071 | 0.8662 |
| Random | 0.2017 ± 0.0155 | 0.3070 ± 0.0153 | 0.2102 ± 0.0215 | 0.3184 ± 0.0209 | 0.1932 ± 0.0193 | 0.2957 ± 0.0187 |
| Popularity | 0.5771 | 0.6686 | 0.6233 | 0.7138 | 0.5310 | 0.6235 |
| Priority formula alone | 0.7244 | 0.7903 | 0.7767 | 0.8296 | 0.6720 | 0.7511 |
| Teacher path | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| LambdaRank without Node2Vec score | 0.7612 | 0.8232 | 0.7671 | 0.8234 | 0.7553 | 0.8230 |
| LambdaRank without degree features | 0.8403 | 0.8912 | 0.8760 | 0.9180 | 0.8046 | 0.8643 |

The labels are synthetic. The teacher uses the priority formula to choose among skills whose
prerequisites are met, so the model's scores measure how closely it imitates that ordering.
The teacher path sets the ceiling on these labels.

| Artifact | Location |
| --- | --- |
| Synthetic data | `backend/training/synthetic_data.json` |
| Training pipeline | `backend/training/` |
| LambdaRank model | `backend/models/ranker.lgb` |
| Recorded metrics | [metrics.json](backend/models/metrics.json) |

## Scoring logic

```text
mastery(skill) = 0.31 * frequency + 0.336 * recency + 0.354 * job_match

gap = skill required by the job description and mastery(skill) < 0.6

priority(skill) = LightGBM(
  job_importance,
  graph_score,
  mastery,
  in_degree,
  out_degree
)

path = repeatedly choose the highest-priority skill whose prerequisites are satisfied
```

## Data and limits

- The repository includes 45 curated courses. Domain filtering exposes 24 for software
  engineering and 22 for data science, including shared entries.
- Skill extraction is constrained to the repository's domain lists. Unlisted skills may be
  missed or mapped to a nearby listed skill.
- Course matching is deterministic, but a useful resource link is not evidence that the
  learning path itself is correct.
- The ranking evaluation uses synthetic labels produced by the graph logic, not independent
  human labels.

The skill taxonomy and graph data reference the
[O*NET Occupational Database](https://www.onetonline.org/). The repository also includes
links to the resume and job-description datasets used during development.

## Quick start with Docker

```bash
docker compose up -d
```

Open the frontend at [http://localhost:3000](http://localhost:3000) and the API docs at
[http://localhost:8000/docs](http://localhost:8000/docs).

## Local development

### Backend

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### Reproduce the ranking results

The [training summary](backend/models/training_summary.md) has commands to retrain the
ranker and evaluate it using the saved synthetic data and graph scores.

On macOS, LightGBM may also require OpenMP:

```bash
export DYLD_LIBRARY_PATH="/opt/homebrew/opt/libomp/lib:$DYLD_LIBRARY_PATH"
```
