import os
from typing import Dict, List, Tuple

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

OPENAI_KEY = os.getenv("OPENAI_API_KEY", "")
USE_OAI = bool(OPENAI_KEY)

def _tfidf_sim(a: str, b: str) -> float:
    a, b = a or "", b or ""
    if not a.strip() or not b.strip():
        return 0.0
    vec = TfidfVectorizer(stop_words="english")
    M = vec.fit_transform([a, b])
    return float(cosine_similarity(M[0], M[1])[0][0])

def verify_profile_with_resume(form: Dict, resume_text: str) -> Tuple[float, str]:
    resume_text_l = (resume_text or "").lower()
    score = 0.0
    notes = []

    skills = [s.strip().lower() for s in (form.get("skills") or "").split(",") if s.strip()]
    skill_hits = sum(1 for s in skills if s and s in resume_text_l)
    if skills:
        score += 0.45 * (skill_hits / len(skills))
        notes.append(f"Skills {skill_hits}/{len(skills)}")

    sum_sim = _tfidf_sim(form.get("summary",""), resume_text or "")
    score += 0.20 * sum_sim
    notes.append(f"Summary {sum_sim:.2f}")

    edu = (form.get("education") or "").strip().lower()
    if edu:
        edu_hit = 1.0 if any(tok in resume_text_l for tok in edu.split()) else 0.5
        score += 0.15 * edu_hit
        notes.append("Education present" if edu_hit > 0.5 else "Education partial")

    id_hits = 0
    if form.get("name"):
        f = form["name"].split()[0].lower()
        if f and f in resume_text_l: id_hits += 1
    if form.get("email"):
        local = form["email"].split("@")[0].lower()
        if local and local in resume_text_l: id_hits += 1
    score += 0.10 * min(id_hits / 2, 1.0)
    notes.append(f"Identity {id_hits}/2")

    exp_years = int(form.get("experience_years") or 0)
    if exp_years: score += 0.10 * 0.6; notes.append("Experience declared")

    score = max(0.0, min(1.0, score))

    if USE_OAI:
        try:
            from openai import OpenAI
            client = OpenAI()
            prompt = (
                "Return JSON {\"score\": 0..1, \"explanation\": \"...\"} verifying if profile matches resume.\n"
                f"Form: {form}\nResume:\n{(resume_text or '')[:3000]}"
            )
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role":"user","content":prompt}],
                temperature=0.2, max_tokens=220
            )
            import json
            data = json.loads(resp.choices[0].message.content.strip())
            llm_score = float(data.get("score", score))
            score = 0.5*score + 0.5*max(0.0, min(1.0, llm_score))
            notes.append(f"LLM: {data.get('explanation','')[:120]}")
        except Exception:
            notes.append("LLM unavailable")
    return score, "; ".join(notes[:5])

def rank_jobs(form: Dict, resume_text: str, jobs: List[Dict], top_k: int=5) -> List[Tuple[Dict, float]]:
    cand_text = " ".join([resume_text or "", form.get("skills",""), form.get("summary","")])
    exp_yrs = int(form.get("experience_years") or 0)
    scored = []
    for j in jobs:
        jd_text = " ".join([j.get("title",""), j.get("skills",""), j.get("description","")])
        sim = _tfidf_sim(cand_text, jd_text)
        emin = int(j.get("experience_min") or 0); emax = int(j.get("experience_max") or 50)
        if exp_yrs < emin - 1 or exp_yrs > emax + 3:
            continue
        gap = 0.0
        if exp_yrs < emin: gap = 0.15
        if exp_yrs > emax: gap = 0.10
        score = max(0.0, min(1.0, sim - gap))
        scored.append((j, score))
    scored.sort(key=lambda x: x[1], reverse=True)
    top = scored[:top_k]

    if USE_OAI and len(top) > 1:
        try:
            from openai import OpenAI
            client = OpenAI()
            payload = [dict(id=j["id"], title=j["title"], skills=j.get("skills",""), desc=j.get("description",""), s=sc) for j, sc in top]
            prompt = (
                "Re-rank roles best to worst for candidate. Return JSON list of role ids.\n"
                f"Candidate: {form}\nRoles: {payload}"
            )
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role":"user","content":prompt}],
                temperature=0.2, max_tokens=200
            )
            import json
            order = json.loads(resp.choices[0].message.content.strip())
            order_idx = {rid:i for i, rid in enumerate(order)}
            top.sort(key=lambda x: order_idx.get(x[0]["id"], 999))
        except Exception:
            pass
    return top

def generate_questions(resume_text: str, jd_text: str, k: int=5) -> List[Dict]:
    qs = []
    if USE_OAI:
        try:
            from openai import OpenAI
            client = OpenAI()
            prompt = (f"Create {k} role-relevant interview questions JSON list.\nJD:\n{jd_text[:1500]}\nResume:\n{resume_text[:1500]}")
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role":"user","content":prompt}],
                temperature=0.3, max_tokens=500
            )
            import json
            items = json.loads(resp.choices[0].message.content.strip())
            for t in items[:k]: qs.append({"text": str(t)})
        except Exception:
            pass
    base = [
        "Walk through a relevant project. What problem, approach, impact?",
        "Describe a failure and learning that maps to this JD.",
        "How do you ensure quality, reliability, and cost?",
        "What trade-offs did you make in a similar system?",
        "If you revisited a past project for this role, what would you improve?"
    ]
    for i in range(len(qs), k):
        qs.append({"text": base[i % len(base)]})
    return qs

def score_answers(answers: List[str], jd_text: str, resume_text: str) -> Tuple[float, str]:
    sims = [0.6*_tfidf_sim(a, jd_text) + 0.4*_tfidf_sim(a, resume_text) for a in answers]
    base = sum(sims)/max(1, len(sims))
    base = max(0.0, min(1.0, base))
    expl = f"Heuristic grading avg alignment {base:.2f}."

    if USE_OAI:
        try:
            from openai import OpenAI
            client = OpenAI()
            prompt = ("Grade answers vs JD. Return JSON {\"score\":0..1,\"explanation\":\"2 lines\"}.\n"
                      f"JD:\n{jd_text[:1500]}\nAnswers:\n{answers}")
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role":"user","content":prompt}],
                temperature=0.2, max_tokens=260
            )
            import json
            data = json.loads(resp.choices[0].message.content.strip())
            llm = float(data.get("score", base))
            final = 0.5*base + 0.5*max(0.0, min(1.0, llm))
            expl += f" LLM: {data.get('explanation','')}"
            return final, expl
        except Exception:
            pass
    return base, expl
