import os
import json
import time
import re
from typing import Dict, Any, List
from google import genai
from google.genai import types


def get_client():
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("GOOGLE_API_KEY environment variable is missing.")
    return genai.Client(api_key=api_key)


def _extract_json(text: str) -> Dict[str, Any]:
    """Safely extract JSON from Gemini response."""
    text = text.strip()
    # Remove markdown code fences if present
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try finding first { ... last }
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            return json.loads(text[start:end + 1])
        raise


def generate_course_plan(course_title: str = "ChessLens: Master Chess Daily") -> Dict[str, Any]:
    """Generate a new chess course plan if content_plan.json does not exist."""
    client = get_client()
    prompt = f"""
You are the curriculum planner for "ChessLens", a daily chess YouTube channel.
Create a 100-lesson chess course plan titled "{course_title}".
Cover beginner basics, tactics, openings, endgames, famous games, and daily puzzles.

Return ONLY valid JSON in this exact format:
{{
  "course_title": "{course_title}",
  "lessons": [
    {{"id": 1, "title": "Lesson title here", "status": "pending"}}
  ]
}}
"""
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.7,
        ),
    )
    return _extract_json(response.text)


def generate_lesson_content(lesson_title: str) -> Dict[str, Any]:
    """Generate full ChessLens video script, slides, and YouTube metadata."""
    client = get_client()

    prompt = f"""
You are the scriptwriter and video producer for "ChessLens", a daily chess education YouTube channel.
Create a complete, engaging chess video lesson for this exact topic: "{lesson_title}"

Audience: beginner to intermediate chess players.
Tone: clear, exciting, easy to follow.
IMPORTANT: Talk ONLY about chess (pieces, squares, tactics, openings, endgames, puzzles). Do NOT mention AI, coding, or software courses.

Return ONLY valid JSON with this exact structure:
{{
  "title": "Catchy YouTube title (under 90 chars)",
  "description": "Engaging description of the chess lesson + 5 chess hashtags like #chess #chesstactics #chessopenings #checkmate #chesslens",
  "tags": ["chess", "chess tactics", "chess openings", "checkmate", "chesslens"],
  "slides": [
    {{
      "heading": "Short slide heading",
      "narration": "2-4 sentences of what the voiceover says on this slide",
      "image_prompt": "Visual description of a chess board diagram, pieces, or chess concept"
    }}
  ]
}}

Requirements:
- Generate 6 to 8 slides.
- Keep total narration around 2 to 3 minutes when spoken aloud.
- First slide introduces the chess topic; middle slides teach the tactic/opening/puzzle step by step; last slide summarizes and asks viewers to subscribe to ChessLens.
"""
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.7,
        ),
    )
    data = _extract_json(response.text)

    # Build full script string for TTS / downstream pipeline compatibility
    script_parts = []
    for slide in data.get("slides", []):
        heading = slide.get("heading", "")
        narration = slide.get("narration", "")
        if heading and narration:
            script_parts.append(f"{heading}. {narration}")
        elif narration:
            script_parts.append(narration)
    data["script"] = " ".join(script_parts)

    return data


def generate_short_metadata(lesson_title: str, long_content: Dict[str, Any]) -> Dict[str, Any]:
    """Create a vertical Short script + title/description based on the long lesson."""
    client = get_client()
    prompt = f"""
You are creating a YouTube Short for "ChessLens" based on the lesson: "{lesson_title}".
Make it a fast, punchy 45-60 second chess tip, puzzle, or tactic.

Return ONLY valid JSON:
{{
  "title": "Short title with #Shorts",
  "description": "Short description with #chess #shorts #chesstactics",
  "tags": ["chess", "shorts", "chess puzzle"],
  "script": "45-60 second spoken narration for the Short"
}}
"""
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.7,
        ),
    )
    return _extract_json(response.text)


def generate_thumbnail_prompt(lesson_title: str) -> str:
    """Return a visual prompt for a chess thumbnail."""
    return (
        f"YouTube chess thumbnail for '{lesson_title}': dramatic chessboard, "
        f"highlighted winning move, glowing arrows, bold chess pieces, high contrast, 16:9"
    )


if __name__ == "__main__":
    plan = generate_course_plan()
    print(json.dumps(plan, indent=2)[:1000])
