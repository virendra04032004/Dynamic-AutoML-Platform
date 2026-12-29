<div align="center">
  <img src="frontend/public/favicon.svg" alt="Forma logo" width="72" />

  # Forma

  **Your data. Your ideas. Your tools.**

  Turn everyday spreadsheets into reusable, shareable prediction tools — without writing code.

  [![Try Forma](https://img.shields.io/badge/Try_Forma-Live_beta-315b46?style=for-the-badge)](https://forma-beta-a2f7.onrender.com)
  [![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat&logo=python&logoColor=white)](backend/requirements.txt)
  [![React](https://img.shields.io/badge/React-TypeScript-087ea4?style=flat&logo=react&logoColor=white)](frontend/package.json)
  [![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?style=flat&logo=postgresql&logoColor=white)](docs/ARCHITECTURE.md)
  [![Docker](https://img.shields.io/badge/Docker-Render-2496ED?style=flat&logo=docker&logoColor=white)](docs/DEPLOYMENT.md)

  [Live app](https://forma-beta-a2f7.onrender.com) · [Architecture](docs/ARCHITECTURE.md) · [Verification](docs/TEST_RESULTS.md) · [College project](https://github.com/virendra04032004/Dynamic-AutoML-Platform/tree/legacy/college-project)
</div>

## What is Forma?

Spreadsheets often contain the information needed to make a better estimate or decision, but turning those records into a practical machine learning application usually requires technical expertise. Forma bridges that gap.

Rather than stopping at a report or dashboard, Forma helps users create their own working prediction tool. Choose what to predict, train a model on historical records, customize the form, and use it with new information whenever needed.

**Try it without an account:** start with fictional bakery orders, customer renewal records, or event attendance. Sign in to upload your own non-sensitive CSV/XLSX data and save personal tools.

<img src="docs/images/discover.webp" alt="Forma Discover, with guided example tool ideas" width="100%" />

## From data to a working tool

1. **Start with a question.** Choose an example or describe an idea.
2. **Bring your records.** Explore data quality, choose an outcome and relevant inputs, and review the proposed setup.
3. **Train and evaluate.** AutoAI compares candidate model configurations against a simple baseline using cross-validation, then reports held-out performance.
4. **Make it yours.** Customize labels, inputs, controls, units and colours in Tool Studio, and preview actual predictions.
5. **Use and share.** Save the fitted model to your library or publish an unlisted prediction form that works without an account.

<table>
<tr>
<td width="50%"><img src="docs/images/tool-studio.webp" alt="Customize a trained bakery model in Tool Studio" /><strong>Build your own tool</strong><br/>Customize the experience without retraining the model.</td>
<td width="50%"><img src="docs/images/shared-tool.webp" alt="A shared order completion estimator returning a prediction" /><strong>Share something useful</strong><br/>Recipients enter new inputs and get a real model-backed estimate.</td>
</tr>
</table>

*Screenshots show the v0.6 local interface with fictional bakery records; the hosted beta uses the same workflow with stricter resource limits.*

## Technology

| Layer | Implementation |
| --- | --- |
| Frontend | React, TypeScript, Vite, TanStack Query, Recharts |
| API | Python, FastAPI, Pydantic |
| Machine learning | scikit-learn, pandas, NumPy; regression and classification, fitted preprocessing, bounded model search |
| Guidance | Deterministic idea/schema suggestions; optional consent-based LLM adapter with local fallback |
| Persistence | PostgreSQL (Neon) in hosted mode; SQLite for local development; saved pipelines and account-scoped tools |
| Deployment | Docker, Render, GitHub Actions |
| Testing | Backend integration tests, PostgreSQL tests, TypeScript build and browser acceptance tests |

## Run locally

Python 3.12 and Node.js 22 are the tested development targets. Install Python, Node.js and npm, then clone this repository and run:

```bash
bash start.sh
```

The launcher creates a virtual environment, installs Python dependencies and builds the frontend if needed. Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The local app does not need credentials, a cloud database or an LLM API key.

For local container testing:

```bash
docker build -t forma:0.6 .
docker run --rm -p 127.0.0.1:8000:10000 -v forma-data:/data forma:0.6
```

See [local development and optional AI](docs/LOCAL_DEVELOPMENT.md) for development commands, tests, provider setup and local data storage. See [deployment](docs/DEPLOYMENT.md) for hosted configuration and safeguards.

## Project history

Forma began as **Dynamic AutoML Platform (Auto-AI)**, a college major project developed collaboratively by Virendra Kshirsagar, Kunal Khachane, Shivprasad Vanshete and Sahil Patil. The original goal was to lower the barrier to automated machine learning. Forma is a product-led evolution of that foundation: accessible, tool-first, and designed around reuse.

The original college implementation and its complete Git history are preserved in the [legacy/college-project branch](https://github.com/virendra04032004/Dynamic-AutoML-Platform/tree/legacy/college-project).

## Beta status

Forma is a working public beta, not a production-grade service. The free hosting may take time to wake up; training is limited to small tabular datasets and predictions are estimates, not guarantees. Do not upload sensitive information or rely on the outputs for high-stakes decisions. Forecasting, persistent jobs, model lineage, account recovery and a formal security/load audit remain future work.

Feedback, ideas and collaboration are welcome. If you try Forma, I'd especially like to know whether the experience makes sense to someone new to machine learning.

[Try Forma](https://forma-beta-a2f7.onrender.com)
