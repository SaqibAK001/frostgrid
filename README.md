# ❄️ FrostGrid AI — Winter Intelligence Network

**Weather-aware route comparison · Predictive journey monitoring · Collaborative hazard intelligence · Crisis simulation**

FrostGrid AI is an experimental decision-support dashboard that helps users compare travel time against estimated winter-weather exposure. It combines route alternatives, arrival-time weather forecasts, a configurable hazard-scoring engine, community observations and AI-assisted explanations in a single interface.

[![AWS](https://img.shields.io/badge/AWS-ECS%20Fargate-FF9900?logo=amazonwebservices)](https://aws.amazon.com/fargate/)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Docker](https://img.shields.io/badge/Docker-Containerized-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![Groq](https://img.shields.io/badge/Groq-GPT--OSS%2020B-F55036)](https://groq.com/)

**Live prototype:** [Open FrostGrid AI](http://frostgri-Alb-AGdi4OW2NEC4-372623341.ap-south-1.elb.amazonaws.com)  
**Deployment:** AWS Mumbai (`ap-south-1`) · Version 4

> The hosted prototype currently uses HTTP. GPS-based monitoring requires HTTPS or localhost; fixed-coordinate monitoring does not. This is a research/demo prototype, not a certified navigation or emergency-dispatch system.

## 1. Problem statement

Winter weather can change during a journey. Fog, freezing temperatures, snowfall, rain and high winds may increase exposure to hazardous conditions, while a route chosen solely for minimum travel time may not account for those conditions at the estimated time of arrival.

FrostGrid explores a different question: **what if a journey planner could compare time and forecast exposure, explain its recommendation, and reconsider it as new observations arrive?**

The intended audience includes travelers, logistics teams and researchers exploring weather-aware mobility. Real-world adoption would require validated road-level risk models, authoritative closure feeds, security controls and operational testing.

## 2. Key features

| Feature | What it does |
| --- | --- |
| Controlled winter simulation | Compares shortest and hazard-aware A* paths on a synthetic grid with adjustable fog intensity and risk aversion. |
| Live road comparison | Requests available OSRM driving alternatives and evaluates Open-Meteo hourly forecasts at sampled arrival times. |
| Predictive journey monitor | Reassesses candidates every 60 seconds while the browser tab is active; supports manual refresh and optional GPS in a secure context. |
| Explainable routing | Presents numerical trade-offs calculated by the backend alongside opt-in hazard explanations from Groq GPT-OSS 20B. A deterministic summary remains available if inference fails or its quota is reached. |
| Community hazard network | Shares confirmed-by-user, unverified observations of fog, ice, snowfall, flooding or obstruction. Reports decay with age and expire after 30 minutes. |
| Privacy-conscious vision lab | Uses browser-side image contrast and edge strength to estimate an uncalibrated haze proxy. Images are not uploaded; users must confirm a real observation before publishing. |
| Crisis digital twin | Simulates moving hazard fields, a synthetic closure and three response units across six planning snapshots; compares assignments and exports evidence as JSON. |
| Closed-loop showcase | Demonstrates a simulated hazard report changing a route and the route being reconsidered after the report expires, without changing live data. |
| AWS persistence | Uses DynamoDB for analysis summaries and shared hazard observations, with automatic expiry. |

## 3. Demonstrated result

The following result was observed in the deployed simulation using Bengaluru-area endpoints, 95% synthetic fog intensity and risk aversion of 3.0:

| Metric | Fastest simulation | Risk-aware A* simulation |
| --- | ---: | ---: |
| Distance | 28.0 km | 33.8 km |
| Estimated travel time | 37.3 min | 45.1 min |
| Modeled hazard index | 43.8/100 | 3.8/100 |
| Weighted cost | 86.4 | 50.21 |

**40.0 points lower hazard index (91.3% relative reduction), in exchange for 7.8 additional estimated minutes.**

These are results from an artificial scenario, not measured accident reductions, real travel outcomes, or predictions of crash probability. The deployed app also returned a Groq-generated explanation and confirmed AWS storage with the status `stored`.

## 4. How the scoring engine works

### Forecast-based routing

1. Request available road alternatives from OSRM.
2. Sample nine distance-spaced positions along each candidate.
3. Estimate arrival times from the candidate's duration and query the corresponding hourly Open-Meteo forecast.
4. Score each sample using weighted indicators: low visibility (45), freezing-temperature proxy (20), rainfall (12), snowfall (15) and high winds (8).
5. Aggregate the sample scores into a route hazard index:

   ```text
   weather_hazard = 0.70 × mean_sample_hazard + 0.30 × maximum_sample_hazard
   ```

6. Add bounded community evidence where applicable, accounting for proximity, age and expected expiry at arrival.
7. Compare candidates using the risk-aversion setting:

   ```text
   weighted_cost = duration × (1 + risk_aversion × hazard_index / 100)
   ```

8. Select a candidate, explain the trade-off, and reconsider it during monitoring.

To reduce unnecessary route switching, the predictive monitor uses a stability policy rather than switching on every small score change. In simulation, A* evaluates an artificial grid; in live mode, FrostGrid ranks the alternatives actually returned by OSRM, not the entire global road network.

**The hazard index is a heuristic from 0–100, not a statistically calibrated probability.** A score of zero does not establish that a route is safe.

## 5. System architecture

```mermaid
flowchart TD
    U["Browser: HTML, CSS, JavaScript, Leaflet"] -->|"HTTP"| ALB["AWS Application Load Balancer"]
    ALB --> ECS["Amazon ECS on Fargate: FastAPI"]
    ECR["Amazon ECR: Docker image"] --> ECS
    CF["AWS CloudFormation"] -. provisions .-> ALB
    CF -. provisions .-> ECS
    ECS --> SIM["Synthetic A* and crisis simulator"]
    ECS --> OSRM["OSRM: road alternatives"]
    ECS --> METEO["Open-Meteo: hourly forecasts"]
    SIM --> SCORE["Hazard scoring and route comparison"]
    OSRM --> SCORE
    METEO --> SCORE
    SCORE --> ECS
    ECS <-->|"Analysis summaries and hazard reports"| DDB["Amazon DynamoDB"]
    SSM["SSM Parameter Store: SecureString"] -->|"ECS secret injection"| ECS
    ECS -->|"Aggregate hazard categories"| GROQ["Groq: GPT-OSS 20B"]
    ECS --> CW["Amazon CloudWatch Logs"]
    U --> VISION["Browser-only haze analysis"]
```

### AWS services

| Service | Role |
| --- | --- |
| Amazon ECS / Fargate | Runs the containerized FastAPI application without managing servers. |
| Amazon ECR | Stores timestamped Docker images for deployment. |
| Elastic Load Balancing | Public application entry point and target health checks. |
| Amazon DynamoDB | Persists analysis summaries (seven-day TTL) and shared observations (30-minute TTL). |
| AWS Systems Manager Parameter Store | Holds the Groq API key as a SecureString; accessed through an ECS execution role. |
| AWS IAM | Provides deployment and task permissions for AWS resources. |
| Amazon VPC | Isolates the deployment network and defines subnets and security groups. |
| Amazon CloudWatch | Captures application logs for troubleshooting. |
| AWS CloudFormation | Provisions and updates the infrastructure from YAML. |

Amazon Bedrock support remains optional in the code. The deployed prototype uses Groq because Bedrock inference was unavailable for the AWS account. Groq is an external inference provider, not an AWS service. Route selection and core scoring do not depend on any LLM.

## 6. Technology stack

- **Backend:** Python, FastAPI, Uvicorn, HTTPX, boto3
- **Frontend:** HTML, CSS, JavaScript, Leaflet, browser Canvas
- **Algorithms:** A*, weighted multi-objective route scoring, arrival-time sampling, route stability, exhaustive small-fleet assignment
- **Data:** OSRM, OpenStreetMap, Open-Meteo, DynamoDB
- **AI explanation:** Groq API / `openai/gpt-oss-20b`; optional Amazon Bedrock
- **Infrastructure:** Docker, Docker Compose, AWS CLI, CloudFormation, ECS Fargate

## 7. Run locally

### Prerequisites

- Git
- Docker Desktop running in Linux-container mode

From the repository's root folder:

```bash
docker compose up --build
```

Open:

- Dashboard: <http://localhost:8080>
- API documentation: <http://localhost:8080/docs>
- Health check: <http://localhost:8080/health>

The simulation and isolated showcase work without cloud credentials. Live road/forecast mode needs internet access. Locally, community observations use temporary memory and analysis persistence is disabled by default; AWS persistence and AI explanations are optional.

To stop the container:

```bash
docker compose down
```

### Run without Docker

Python 3.11+ (the deployed Docker image uses Python 3.12):

```bash
python -m venv .venv
# Windows Git Bash:
source .venv/Scripts/activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
python -m uvicorn app.main:app --host 0.0.0.0 --port 8080
```

For optional local Groq explanations, supply your own `GROQ_API_KEY` through a secure environment variable before starting Uvicorn. Never paste the key into source code or commit a secrets file. The default Compose configuration does not automatically inject that key.

## 8. AWS deployment

The infrastructure is defined in `infra/cloudformation.yaml`. Use an authorized non-root AWS CLI profile with the required deployment permissions, Docker Desktop and Git Bash (Windows) or a Unix shell.

```bash
export AWS_PROFILE=frostgrid-deploy
export AWS_REGION=ap-south-1
export STACK_NAME=frostgrid-v4
export ECR_REPO=frostgrid-v4

aws sts get-caller-identity
aws cloudformation validate-template --template-body file://infra/cloudformation.yaml --region "$AWS_REGION"
```

**Initial deployment** (creates the ECR repository and stack; AI is optional):

```bash
bash infra/deploy.sh
```

**Enable Groq on an existing stack:**

1. In AWS Systems Manager → Parameter Store, in the deployment region, create a **SecureString** at `/frostgrid-v4/groq-api-key` (or `/<STACK_NAME>/groq-api-key` for a different stack).
2. Put your own Groq API key in its value. Do not commit it or include it in the template.
3. Run the Groq-specific deployment script from the patched V4 project:

```bash
bash infra/deploy-groq.sh
```

This script expects the stack and ECR repository to exist. It builds and pushes a new container image, supplies the SecureString parameter ARN to CloudFormation, and updates the ECS service. It uses a temporary isolated Docker credential configuration to work around Windows Docker credential-helper errors, then removes that configuration.

Retrieve the application URL:

```bash
aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$AWS_REGION" --query "Stacks[0].Outputs[?OutputKey=='ApplicationUrl'].OutputValue" --output text
```

Run an analysis with **Generate AI explanation** checked. The decision briefing should label the provider and storage status. A deterministic explanation is expected if the AI request is not enabled, the provider fails, or the process-level quota is exhausted.

AWS resources consume credits or incur charges while running, including the load balancer and Fargate task. Monitor billing and keep the deployment available for judging only as long as required.

### Cleanup (after judging)

The following removes the deployed stack, including its DynamoDB tables and stored data:

```bash
bash infra/cleanup.sh
```

An optional `DELETE_ECR=yes bash infra/cleanup.sh` also removes the dedicated ECR repository and its images. Remove the separately created Parameter Store secret when no longer needed. Use the same stack, region, repository and AWS profile as deployment.

## 9. API overview

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health` | Service health |
| GET | `/api/config` | Enabled integrations and operating modes |
| POST | `/api/plan` | Compare routes, compute metrics and optionally explain |
| POST | `/api/crisis` | Run a synthetic crisis scenario |
| GET | `/api/hazards?lat=28.6&lon=77.15` | Read recent nearby unverified observations |
| POST | `/api/hazards` | Publish a user-confirmed hazard observation |
| GET | `/api/showcase` | Isolated closed-loop scenario |
| GET | `/docs` | Interactive API documentation |

Example simulation request (Git Bash):

```bash
curl -sS http://localhost:8080/api/plan \
  -H "Content-Type: application/json" \
  -d '{"origin":{"lat":28.61,"lon":77.20},"destination":{"lat":28.62,"lon":77.21},"mode":"demo","explain":false}'
```

## 10. Repository structure

```text
frostgrid/
├── app/
│   ├── main.py              # FastAPI routes and integration logic
│   ├── engine.py            # A* and hazard-scoring engine
│   ├── predictive.py        # Predictive journey and route stability
│   ├── crisis.py            # Synthetic emergency coordination
│   ├── network.py           # Community hazard evidence and storage
│   └── static/              # Dashboard, map, vision and monitoring scripts
├── infra/
│   ├── cloudformation.yaml  # AWS infrastructure as code
│   ├── deploy.sh            # Initial deployment
│   ├── deploy-groq.sh       # Groq-enabled ECS update
│   └── cleanup.sh           # AWS resource cleanup
├── tests/                   # Unit and API tests; vision checks
├── Dockerfile
├── compose.yaml
├── requirements.txt
├── .dockerignore
├── .gitignore
└── README.md
```

Run the included tests:

```bash
python -m unittest discover -s tests -v
node tests/vision.test.js
```

The original V4 package included 26 Python tests and three browser-independent vision checks. The latest Groq-enabled deployment was smoke-tested through the browser and a direct API request; the full suite has not been independently rerun against the user's final local copy.

## 11. Suggested demo flow

1. **Show the problem:** run controlled fog simulation and compare the fastest route with the risk-aware alternative.
2. **Show the trade-off:** point out the 43.8 → 3.8 modeled hazard-index result and 7.8-minute time trade-off; enable AI explanation.
3. **Show real data:** switch to Live mode, choose a city preset, and compare actual OSRM alternatives with forecast samples.
4. **Show the feedback loop:** run the isolated showcase and advance through clear weather → simulated fog report → report expiry.
5. **Show crisis intelligence:** play the synthetic crisis timeline and demonstrate the closure and reassignment.
6. **Show AWS:** point out the stored status and the ECS/DynamoDB architecture.

For the current HTTP deployment, keep GPS unchecked when starting the live journey monitor. During demonstrations use synthetic observations, not fabricated reports in the public live network.

## 12. Limitations, privacy and next steps

- The hazard index and camera haze proxy are heuristic, not calibrated accident probabilities, a trained fog detector, or measured visibility.
- The simulation is an artificial grid. Live results depend on public providers; no official road closure or real-time traffic feed is included.
- Monitoring polls approximately every 60 seconds while the tab is active, not continuously in the background. Hourly forecast values may not change on every poll.
- GPS requires browser permission and HTTPS or localhost. CloudFront/HTTPS was not completed because AWS account verification blocked creation; the deployed HTTP application is still usable without GPS.
- Community reports are anonymous, unverified, spatially rounded and short-lived; they are not official safety evidence. Never publish private addresses.
- Images stay on-device; live route coordinates go to external routing/weather providers. Groq receives only aggregate hazard-category context in the current quality-fixed implementation.
- Before production use: add end-to-end TLS, authentication, abuse prevention, report moderation, stronger privacy controls, provider licensing review and validated road-level risk models.
- Never use this dashboard while driving or treat it as a replacement for official weather warnings or navigation advice.

## 13. Attribution and development disclosure

- [OpenStreetMap contributors and copyright](https://www.openstreetmap.org/copyright)
- [OSRM](https://project-osrm.org/)
- [Open-Meteo](https://open-meteo.com/)
- [Leaflet](https://leafletjs.com/)
- [AWS](https://aws.amazon.com/)
- [Groq](https://groq.com/)

AI coding assistance: OpenAI ChatGPT was used for implementation, troubleshooting and documentation. The initial V4 practice prototype was created on December 16, 2026; AWS deployment, Groq integration and explanation-quality improvements were completed on December 17, 2026. This timeline is disclosed for transparency; any competition submission is subject to the organizer's eligibility rules.

---

**FrostGrid AI · Make weather exposure part of the routing decision.**
