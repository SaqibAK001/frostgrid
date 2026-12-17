"""Targeted second patch for FrostGrid V4 after FrostGrid_Groq_Patch.py."""
from pathlib import Path
import shutil, datetime, sys

def replace(s,old,new):
    if s.count(old)!=1:
        raise ValueError(f"Expected one matching section: {old[:100]!r}; no write performed.")
    return s.replace(old,new,1)

def main():
    p=Path("app/main.py")
    s=p.read_text(encoding="utf-8")
    if "Groq returned incomplete explanation" in s:
        raise ValueError("Quality fix is already installed.")
    start=s.index("def explain_groq(summary):")
    end=s.index("\ndef explain(summary):",start)
    new='''def explain_groq(summary):
    # Numerical route facts are rendered by deterministic code. The LLM
    # interprets aggregate hazard categories only, not route ranking or times.
    metrics = {
        'mode':summary.get('mode'),
        'hazard_indicators':summary.get('hazards',[]),
        'community_status':summary.get('community_status')
    }
    prompt = (
        "Write two short complete sentences interpreting the listed experimental "
        "hazard indicators. Use only the supplied categories, not numerical "
        "scores, accident probabilities, route comparisons, or travel times. "
        "If no indicators are listed, say the configured model did not flag "
        "hazards in the supplied samples, not that the route is safe. "
        "For demo mode, explicitly say the weather is simulated; otherwise say "
        "these are forecast samples. Do not invent real road conditions. "
        "Follow official weather alerts and navigation advice. "
        + json.dumps(metrics)
    )
    try:
        response = httpx.post(
            'https://api.groq.com/openai/v1/chat/completions',
            headers={'Authorization':'Bearer '+os.environ['GROQ_API_KEY'].strip(),
                     'Content-Type':'application/json'},
            json={'model':'openai/gpt-oss-20b',
                  'messages':[{'role':'user','content':prompt}],
                  'reasoning_effort':'low',
                  'max_completion_tokens':1024, 'temperature':0.1},
            timeout=httpx.Timeout(20, connect=4)
        )
        response.raise_for_status()
        payload = response.json()
        choice = payload['choices'][0]
        content = choice['message'].get('content')
        # Never present a cut-off or empty answer as a complete briefing.
        if (choice.get('finish_reason') != 'stop'
                or not isinstance(content,str)
                or not content.strip()
                or len(content.strip()) > 1500):
            log.warning('Groq returned incomplete explanation; deterministic fallback')
            return None
        return content.strip()
    except httpx.HTTPStatusError as exc:
        log.warning('Groq unavailable: HTTP %s', exc.response.status_code)
        return None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        log.warning('Groq unavailable: %s', type(exc).__name__)
        return None
'''
    s=s[:start]+new+s[end:]
    s=replace(s,"log.info('AI demo quota reached; using deterministic summary')","log.warning('AI demo quota reached; using deterministic summary')")
    s=replace(s,"if len(ai_minute) >= 6 or len(ai_day) >= 75:", "if len(ai_minute) >= 5 or len(ai_day) >= 75:")
    s=replace(s,"if os.getenv('GROQ_API_KEY'):\n        return 'Groq · GPT-OSS 20B'","if os.getenv('GROQ_API_KEY','').strip():\n        return 'Groq · GPT-OSS 20B'")
    s=replace(s,"if os.getenv('GROQ_API_KEY'):\n        return explain_groq(summary)","if os.getenv('GROQ_API_KEY','').strip():\n        return explain_groq(summary)")
    old="""    message=f"Compared {len(routes)} candidate(s). The selected route has an estimated hazard index of {r['risk']}/100, with a {summary['time_delta_min']:+.1f} min difference versus the fastest candidate. " + ('This is an artificial scenario.' if body.mode=='demo' else 'Forecast samples and unverified community observations cannot establish actual road safety.')"""
    new="""    delta=summary['time_delta_min']
    time_fact=(f"The selected route takes an estimated {delta:.1f} minutes longer than the fastest candidate." if delta>0 else
               f"The selected route takes an estimated {-delta:.1f} minutes less than the fastest candidate." if delta<0 else
               "The selected route has the same estimated travel time as the fastest candidate.")
    message=(f"Compared {len(routes)} candidate(s). Selected hazard index: {r['risk']}/100; fastest candidate: {q['risk']}/100. {time_fact} "
             + ('This is an artificial scenario.' if body.mode=='demo' else 'Forecast samples and unverified community observations cannot establish actual road safety.'))"""
    s=replace(s,old,new)
    s=replace(s,"'explanation':ai or message,","'explanation':(message+' '+ai) if ai and llm_provider()=='Groq · GPT-OSS 20B' else (ai or message),")
    compile(s,str(p),"exec")
    backup=Path(".frostgrid-groq-quality-backup-"+datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))/"main.py"
    backup.parent.mkdir(parents=True,exist_ok=False)
    shutil.copy2(p,backup)
    p.write_text(s,encoding="utf-8",newline="\n")
    print("GROQ QUALITY FIX APPLIED")
    print("Backup:",backup)
    print("Redeploy: bash infra/deploy-groq.sh")
if __name__=="__main__":
    try:
        main()
    except (OSError, ValueError, SyntaxError) as exc:
        print("STOPPED:",exc,file=sys.stderr)
        sys.exit(1)
