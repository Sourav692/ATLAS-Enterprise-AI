# ATLAS Enterprise AI: phase-wise build plan

Each phase has its own document. Each one lists the goal, the files it touches, the steps to run, and the deliverables you can check before you move on.

The phase order follows `docs/3. Atlas_Implementation_Steps.md` and the architecture in the root `README.md`. Phases 1 to 7 cover what the repo already contains. Phase 8 covers enterprise features the code does not have yet.

| Phase | Document | Main deliverable | Status |
|---|---|---|---|
| 1 | [Cloud setup and configuration](phase-1-cloud-setup.md) | Working `.env` with verified S3, OpenRouter, Pinecone, Render and Rius access | Done |
| 2 | [Database layer](phase-2-database.md) | 5 tables in Render PostgreSQL | Next |
| 3 | [Document ingestion](phase-3-ingestion.md) | A document goes from S3 to Pinecone vectors with status `ready` | |
| 4 | [RAG workflow](phase-4-rag-workflow.md) | Grounded answers with citations, memory, guardrails and HITL | |
| 5 | [Observability](phase-5-observability.md) | Traces for every graph node, OpenRouter call and Pinecone call in Rius | |
| 6 | [API, UI and end-to-end test](phase-6-api-ui-e2e.md) | A recorded demo of the full flow in the browser | |
| 7 | [Container and CI/CD deployment](phase-7-deployment.md) | A push to `main` deploys a new container on EC2 | |
| 8 | [Enterprise hardening](phase-8-enterprise-hardening.md) | Real authentication, enforced ACLs and reranking | Not built |

Python environment commands in these docs use `uv`. The project already has a `.venv` on Python 3.12, which matches the Dockerfile.
