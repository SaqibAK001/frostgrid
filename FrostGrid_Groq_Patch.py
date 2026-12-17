"""Apply the Groq integration to the original FrostGrid V4 project.

Place this file in the project root and run python FrostGrid_Groq_Patch.py.
No keys are required or written by this script.
"""
from pathlib import Path
import shutil
import datetime
import sys

root = Path.cwd()
paths = ("app/main.py", "app/static/app.js", "app/static/index.html", "infra/cloudformation.yaml")
def replace(text, old, new, path):
    if text.count(old) != 1:
        raise ValueError(f"{path}: expected one match for {old[:80]!r}; no changes applied.")
    return text.replace(old, new, 1)

def update_main(s):
    p = "app/main.py"
    # The API stays backwards-compatible with older frontends.
    old = "@app.get('/api/config')\ndef config(): return {'storage_enabled':bool(os.getenv('DYNAMODB_TABLE')),'bedrock_enabled':bool(os.getenv('BEDROCK_MODEL_ID')),'live_enabled':os.getenv('ENABLE_LIVE','true').lower()=='true'}"
    new = """def llm_provider():
    if os.getenv('GROQ_API_KEY'):
        return 'Groq · GPT-OSS 20B'
    if os.getenv('BEDROCK_MODEL_ID'):
        return 'Amazon Bedrock'
    return None

@app.get('/api/config')
def config():
    provider = llm_provider()
    return {'storage_enabled':bool(os.getenv('DYNAMODB_TABLE')),
            'bedrock_enabled':bool(os.getenv('BEDROCK_MODEL_ID')),
            'llm_enabled':bool(provider), 'llm_provider':provider,
            'live_enabled':os.getenv('ENABLE_LIVE','true').lower()=='true'}"""
    s = replace(s, old, new, p)
    old = "def explain(summary):\n    if not os.getenv('BEDROCK_MODEL_ID'): return None"
    new = '''# Global (per running process) conservative inference limits.
# Restarting a task resets these counters; the provider's own limits still apply.
ai_minute = deque()
ai_day = deque()

def allow_ai():
    now = time.monotonic()
    for bucket, window in ((ai_minute, 60), (ai_day, 86400)):
        while bucket and bucket[0] <= now - window:
            bucket.popleft()
    if len(ai_minute) >= 6 or len(ai_day) >= 75:
        log.info('AI demo quota reached; using deterministic summary')
        return False
    ai_minute.append(now)
    ai_day.append(now)
    return True

def explain_groq(summary):
    # Only aggregate route comparison metrics; never send exact coordinates,
    # route geometry, user identifiers, or the submitted hazard report text.
    fields = ('mode','recommended_risk','fastest_risk','time_delta_min',
              'hazards','candidate_count','weather_risk','community_uplift',
              'community_status')
    metrics = {k:summary[k] for k in fields if k in summary}
    prompt = (
        "Explain these experimental winter route comparison metrics in at most "
        "three short sentences. Use only the supplied facts. Do not invent road "
        "conditions, predict accidents, or guarantee safety. A hazard index "
        "is not a probability. Distinguish simulation from weather forecast. "
        "Finish with a brief reminder to follow official alerts and navigation advice. "
        + json.dumps(metrics)
    )
    try:
        response = httpx.post(
            'https://api.groq.com/openai/v1/chat/completions',
            headers={'Authorization':'Bearer '+os.environ['GROQ_API_KEY'],
                     'Content-Type':'application/json'},
            json={'model':'openai/gpt-oss-20b',
                  'messages':[{'role':'user','content':prompt}],
                  'max_completion_tokens':512, 'temperature':0.1},
            timeout=httpx.Timeout(15, connect=4)
        )
        response.raise_for_status()
        content = response.json()['choices'][0]['message']['content']
        return content.strip()[:1500] if isinstance(content, str) and content.strip() else None
    except httpx.HTTPStatusError as exc:
        log.warning('Groq unavailable: HTTP %s', exc.response.status_code)
        return None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
        log.warning('Groq unavailable: %s', type(exc).__name__)
        return None

def explain(summary):
    if os.getenv('GROQ_API_KEY'):
        return explain_groq(summary)
    if not os.getenv('BEDROCK_MODEL_ID'): return None'''
    s = replace(s, old, new, p)
    s = replace(s, "ai=await asyncio.to_thread(explain,summary) if body.explain else None", "ai=await asyncio.to_thread(explain,summary) if body.explain and llm_provider() and allow_ai() else None", p)
    s = replace(s, "'explanation_source':'Amazon Bedrock' if ai else 'Deterministic summary'", "'explanation_source':llm_provider() if ai else 'Deterministic summary'", p)
    return s

def update_template(s):
    p = "infra/cloudformation.yaml"
    s = replace(s, "  CertificateArn:\n", "  GroqKeyParameterArn:\n    Type: String\n    Default: ''\n    Description: ARN of the existing SSM SecureString holding the Groq API key (not the key itself).\n  CertificateArn:\n", p)
    s = replace(s, "  EnableBedrock: !Not [!Equals [!Ref BedrockModelId, '']]\n", "  EnableBedrock: !Not [!Equals [!Ref BedrockModelId, '']]\n  EnableGroq: !Not [!Equals [!Ref GroqKeyParameterArn, '']]\n", p)
    old = "      ManagedPolicyArns: [!Sub 'arn:${AWS::Partition}:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy']\n"
    new = old + """      Policies: !If
        - EnableGroq
        - - PolicyName: ReadGroqApiKey
            PolicyDocument:
              Version: '2012-10-17'
              Statement:
                - Effect: Allow
                  Action: 'ssm:GetParameters'
                  Resource: !Ref GroqKeyParameterArn
        - !Ref AWS::NoValue
"""
    s = replace(s, old, new, p)
    s = replace(s, "          LogConfiguration:\n", """          Secrets: !If
            - EnableGroq
            - [{Name: GROQ_API_KEY, ValueFrom: !Ref GroqKeyParameterArn}]
            - !Ref AWS::NoValue
          LogConfiguration:
""", p)
    s = replace(s, "optional Bedrock.", "optional Bedrock or Groq.", p)
    return s

DEPLOY = r'''#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE="${AWS_PROFILE:-frostgrid-deploy}"
export AWS_REGION="${AWS_REGION:-ap-south-1}"
STACK="${STACK_NAME:-frostgrid-v4}"
REPO="${ECR_REPO:-frostgrid-v4}"
TAG="$(date -u +%Y%m%d%H%M%S)"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY="$ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com"
IMAGE="$REGISTRY/$REPO:$TAG"
PARAM_ARN="arn:aws:ssm:$AWS_REGION:$ACCOUNT:parameter/$STACK/groq-api-key"

# Only update an existing stack and repository; avoid accidentally creating
# additional deployment resources or resetting existing certificate parameters.
aws cloudformation describe-stacks --stack-name "$STACK" --region "$AWS_REGION" >/dev/null
aws ecr describe-repositories --repository-names "$REPO" --region "$AWS_REGION" >/dev/null
aws cloudformation validate-template --region "$AWS_REGION" --template-body file://infra/cloudformation.yaml >/dev/null
docker info >/dev/null

# Work around the Git Bash/Windows Docker Desktop credential helper failure
# using a temporary, isolated config. Never store the Groq key in Docker.
ENDPOINT=$(docker context inspect "$(docker context show)" --format '{{.Endpoints.docker.Host}}')
TEMP_CONFIG=$(mktemp -d)
trap 'rm -rf -- "$TEMP_CONFIG"' EXIT
printf '{"auths":{"%s":{}}}\n' "$REGISTRY" > "$TEMP_CONFIG/config.json"
if command -v cygpath >/dev/null 2>&1; then
  export DOCKER_CONFIG="$(cygpath -w "$TEMP_CONFIG")"
else
  export DOCKER_CONFIG="$TEMP_CONFIG"
fi
export DOCKER_HOST="$ENDPOINT"
unset DOCKER_CONTEXT BUILDX_BUILDER
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker build --platform linux/amd64 --tag "$IMAGE" .
docker push "$IMAGE"
aws cloudformation deploy --region "$AWS_REGION" --stack-name "$STACK" --template-file infra/cloudformation.yaml --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset --parameter-overrides "ImageUri=$IMAGE" "GroqKeyParameterArn=$PARAM_ARN" "BedrockModelId=" "BedrockRegion="
aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$STACK" --query 'Stacks[0].Outputs' --output table
'''

def main():
    originals = {name:(root/name).read_text(encoding="utf-8") for name in paths}
    if "def explain_groq(summary):" in originals["app/main.py"]:
        raise ValueError("Groq integration already exists. Do not apply twice.")
    changes = {
        "app/main.py":update_main(originals["app/main.py"]),
        "app/static/app.js":replace(originals["app/static/app.js"], 
            "$('explain').disabled=!c.bedrock_enabled",
            "$('explain').disabled=!(c.llm_enabled??c.bedrock_enabled)", "app/static/app.js"),
        "app/static/index.html":replace(originals["app/static/index.html"], 
            "Generate Bedrock explanation", "Generate AI explanation", "app/static/index.html"),
        "infra/cloudformation.yaml":update_template(originals["infra/cloudformation.yaml"])
    }
    compile(changes["app/main.py"], "app/main.py", "exec")
    new_script = root/"infra/deploy-groq.sh"
    if new_script.exists():
        raise ValueError("infra/deploy-groq.sh already exists; refusing to overwrite.")
    backup = root / (".frostgrid-groq-backup-"+datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    for name in paths:
        dest=backup/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root/name, dest)
    for name,code in changes.items():
        (root/name).write_text(code,encoding="utf-8",newline="\n")
    new_script.write_text(DEPLOY,encoding="utf-8",newline="\n")
    print("PATCH APPLIED SUCCESSFULLY")
    print("Backups:", backup.name)
    print("Next: create /frostgrid-v4/groq-api-key in AWS Parameter Store as SecureString.")
    print("Then run: bash infra/deploy-groq.sh")
if __name__=="__main__":
    try:
        main()
    except (OSError, ValueError, SyntaxError) as exc:
        print("PATCH STOPPED:", exc, file=sys.stderr)
        sys.exit(1)
