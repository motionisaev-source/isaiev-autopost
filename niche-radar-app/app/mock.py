"""Canned report for local checks (MOCK_AI=1). Never used in production."""
import time


def mock_report(inp: dict, depth: str) -> dict:
    time.sleep(0.3)
    n = 3 if depth == "preview" else 6
    comps = [{
        "name": f"Sample Competitor {i + 1}",
        "url": f"https://example.com/c{i + 1}",
        "positioning": f"Sample positioning {i + 1} in {inp.get('niche', 'the niche')}.",
        "strengths": ["Publishes prices", "Answers within an hour"],
        "weaknesses": ["No reviews on site"],
        "pricing": "From €40, published on the site.",
        "threat": 5 - i % 5,
    } for i in range(n)]
    recs = [{
        "title": f"Sample recommendation {i + 1}",
        "why": "Two of three competitors already do this.",
        "first_step": "Add a price list to the home page.",
        "impact": ["high", "medium", "low"][i % 3],
        "effort": ["low", "medium", "high"][i % 3],
    } for i in range(n)]
    return {
        "summary": f"Sample summary for {inp.get('name') or inp.get('niche')}.",
        "market": "Sample market description.",
        "competitors": comps,
        "gaps": ["Nobody offers same-day service", "Nobody shows before/after results"][: n],
        "your_strengths": ["Clear niche"],
        "your_weaknesses": ["No published prices"],
        "recommendations": recs,
        "sources": [{"title": "Sample source", "url": "https://example.com/source"}],
        "caveats": "Sample data: generated without the AI service.",
    }
