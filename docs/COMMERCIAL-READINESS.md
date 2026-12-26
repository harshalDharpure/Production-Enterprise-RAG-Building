# Enterprise commercial readiness

## Product positioning

RAGScale is a private-deployment evidence-first knowledge platform for internal IT help desks, engineering runbooks, policy knowledge and controlled operational documentation. It competes on traceability, availability engineering, authorization, cost controls and deployment flexibility rather than unverified answer fluency.

A **proposed annual $60,000 base software package** is a commercial hypothesis—not a valuation, achieved sale, endorsed price, or a claim that the repository has already met enterprise procurement requirements. A buyer evaluates implementation, support, security, deployment, integrations and measurable outcomes.

## Example proposed offer (subject to validation and negotiation)

- Private-deployment software, versioned releases and deployment runbook
- Integration and controlled onboarding for one agreed knowledge domain
- Security and authorization design review, and operational training
- Retrieval/citation evaluation harness and customer-specific acceptance report
- Agreed support coverage and change-management process

Infrastructure/model costs, custom integrations, compliance certification and 24/7 support would be separately scoped. Do not promise SLA or uptime until target-cluster fault/load tests and staffed operations exist.

## Paid pilot acceptance scorecard

| Buyer problem | Measure before/after | Gate to negotiate |
|---|---|---|
| Time finding current policies | task completion, grounded correctness, policy version | independently labeled questions; no stale approved-source citations |
| Repeated AI spending | actual model tokens/calls, cache hits/false-hit rate and total serving bill | compare matched cold/warm workloads and measure full infrastructure cost |
| Security and trust | cross-tenant and group-denied tests, revocations, unsupported answers | 0 observed authorization breaches; independent security review (not proof of zero risk) |
| Reliability | p95/p99, errors, throughput, dependency outage and recovery | concrete service SLO based on customer workload and provisioned resources |
| Index management | active storage/RSS, indexing time, recovery | tested restore, agreed RPO/RTO, full data lifecycle controls |

## Illustrative business case calculator

Run `python scripts/business_case.py --annual-license 60000` or replace **every assumption** with measured customer values.

The script calculates potential recovered labor capacity and generation-cost delta against software, infrastructure and onboarding. It does not equate saved employee time with cash savings, claim universal returns, or fetch a market price. Default inputs are illustrative only. Quantify adoption, real time saved, baseline calls vs measured optimized calls, and operational costs. Include opportunity cost, vendor/model licenses and support.

## Before selling

- Live production cluster/GPU capacity and destructive/failure tests in isolated staging.
- OIDC, TLS, authorization revocation design and audit/retention review.
- Independent penetration/security review, SBOM/license and dependency scan.
- Customer-specific datasets, source validity/entailment labels and measured false-cache-hit rate.
- Backup/DR and documented restore; alert response and staffed support.
- Contractual privacy, legal and purchasing review, invoicing and a real paid pilot.
- A commercial support agreement and ownership/permission review for open-source and third-party dependencies.

The repository is intentionally MIT licensed; paid deployment, integration and support can be scoped without falsely implying the MIT code is exclusive. Discuss license changes and ownership with counsel before offering proprietary licensing.
