import os
import re
import json
from google import genai


def _parse_list(raw_text, default_items):
    if not raw_text or not raw_text.strip():
        return default_items
    items = [item.strip() for item in re.split(r'[,;\n•|]+', raw_text) if item.strip()]
    return items if items else default_items


def build_profile_data(user, profile, custom_overrides=None):
    """
    Synthesizes structured Resume and Portfolio data directly from the user's
    CareerLens Profile details and user-added custom projects (no auto-generated AI projects).
    """
    custom_overrides = custom_overrides or {}

    full_name = (
        custom_overrides.get('full_name')
        or user.get_full_name().strip()
        or user.username.replace('_', ' ').title()
    )
    email = custom_overrides.get('email') or user.email or f"{user.username}@example.com"
    college = custom_overrides.get('college') or profile.college or "University of Technology"
    program = custom_overrides.get('program') or profile.program or "B.Tech in Computer Science & Engineering"
    semester = custom_overrides.get('semester') or (str(profile.semester) if profile.semester else "Final Year")
    portfolio_url = custom_overrides.get('portfolio_url') or profile.portfolio_url or ""
    resume_link = custom_overrides.get('resume_link') or profile.resume_link or ""
    github_url = custom_overrides.get('github_url') or getattr(profile, 'github_url', '') or ""
    linkedin_url = custom_overrides.get('linkedin_url') or getattr(profile, 'linkedin_url', '') or ""
    phone = custom_overrides.get('phone') or "+91 98765 43210"
    location = custom_overrides.get('location') or "India (Open to Remote & Relocation)"

    skills_raw = custom_overrides.get('skills') if custom_overrides.get('skills') is not None else (profile.skills or "")
    interests_raw = (
        custom_overrides.get('areas_of_interest')
        if custom_overrides.get('areas_of_interest') is not None
        else (profile.areas_of_interest or "")
    )

    skills = _parse_list(
        skills_raw,
        ["Python", "Django", "JavaScript", "React", "SQL", "MongoDB", "Git", "REST APIs"]
    )
    interests = _parse_list(
        interests_raw,
        ["Full-Stack Web Development", "AI & Machine Learning", "Cloud Architecture"]
    )

    primary_interest = interests[0] if interests else "Software Engineering"
    headline = custom_overrides.get('headline') or f"{primary_interest} Specialist | {program}"

    top_skills_str = ", ".join(skills[:5])
    default_summary = (
        f"Results-driven {program} candidate (Semester {semester}) at {college} specializing in "
        f"{', '.join(interests[:3])}. Demonstrated proficiency in {top_skills_str}, with a strong focus "
        f"on building scalable, production-grade applications and solving complex engineering problems."
    )
    summary = custom_overrides.get('summary') or default_summary

    # Use ONLY user-defined projects saved in profile.custom_projects (not AI-generated projects)
    saved_projects = getattr(profile, 'custom_projects', None)
    if isinstance(saved_projects, list):
        projects = saved_projects
    else:
        projects = []

    int1 = interests[0] if len(interests) > 0 else "Web Development"
    int2 = interests[1] if len(interests) > 1 else "Data Analytics"

    experience = [
        {
            "role": f"{int1} Intern / Academic Researcher",
            "organization": college,
            "period": "Present",
            "highlights": [
                f"Spearheaded technical initiatives in {int1} and {int2} as part of the {program} curriculum (Semester {semester}).",
                f"Developed production-ready prototypes utilizing {top_skills_str} and presented technical findings to faculty and peers.",
                "Mentored fellow students in software design patterns, debugging, and modern version control workflows."
            ]
        }
    ]

    # Optional AI Enhancement via Gemini for headline & summary ONLY (never overwrites user's custom projects)
    if custom_overrides.get('use_ai'):
        api_key = os.environ.get("GEMINI_API_KEY")
        if api_key:
            try:
                client = genai.Client(api_key=api_key)
                prompt = f"""
You are an elite Executive Resume & Portfolio Writer. Generate a tailored JSON headline and executive summary for this candidate based on their details:
- Name: {full_name}
- College: {college}
- Program: {program}
- Semester: {semester}
- Skills: {', '.join(skills)}
- Areas of Interest: {', '.join(interests)}

Return ONLY valid raw JSON (no markdown fences) matching this exact structure:
{{
  "headline": "Professional headline",
  "summary": "3-sentence high-impact ATS executive summary"
}}
"""
                response = client.models.generate_content(
                    model='gemini-2.5-flash',
                    contents=prompt
                )
                json_match = re.search(r'\{.*\}', response.text.strip(), re.DOTALL)
                if json_match:
                    ai_data = json.loads(json_match.group(0))
                    headline = ai_data.get('headline') or headline
                    summary = ai_data.get('summary') or summary
            except Exception as e:
                print("AI Builder fallback triggered:", e)

    return {
        "full_name": full_name,
        "headline": headline,
        "email": email,
        "phone": phone,
        "location": location,
        "college": college,
        "program": program,
        "semester": semester,
        "portfolio_url": portfolio_url,
        "resume_link": resume_link,
        "github_url": github_url,
        "linkedin_url": linkedin_url,
        "skills": skills,
        "skills_raw": ", ".join(skills),
        "interests": interests,
        "interests_raw": ", ".join(interests),
        "summary": summary,
        "projects": projects,
        "experience": experience,
    }
