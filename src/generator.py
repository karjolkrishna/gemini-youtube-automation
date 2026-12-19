import os
import json
import re
from typing import Dict, Any
from google import genai
from google.genai import types


def get_client():
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("GOOGLE_API_KEY environment variable is missing.")
    return genai.Client(api_key=api_key)


def _extract_json(text: str) -> Dict[str, Any]:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            return json.loads(text[start:end + 1])
        raise


def generate_course_plan(course_title: str = "ChessLens Daily Puzzles") -> Dict[str, Any]:
    """Generate a new 100-puzzle chess plan if content_plan.json does not exist."""
    client = get_client()
    prompt = f"""
You are the planner for "ChessLens", a daily chess puzzle YouTube channel.
Create a 100-puzzle course plan titled "{course_title}".

Each puzzle title should specify the difficulty and theme, e.g.:
- "Daily Puzzle #1: White to Move and Mate in 2"
- "Daily Puzzle #2: Find the Winning Fork for Black"
- "Daily Puzzle #3: Win the Queen with a Skewer"

Return ONLY valid JSON:
{{
  "course_title": "{course_title}",
  "lessons": [
    {{"id": 1, "title": "Daily Puzzle #1: White to Move and Mate in 2", "status": "pending"}}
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
    """Generate a chess puzzle video script: Setup -> Think -> Reveal -> ChessLens.in CTA."""
    client = get_client()

    prompt = f"""
You are the scriptwriter for "ChessLens", a daily chess puzzle YouTube channel.
Create a complete chess puzzle video script for this topic: "{lesson_title}"

Format rules:
1. Present a clear, realistic chess puzzle (with board setup / FEN if possible, or clear piece positions).
2. Pause / ask the viewer to think for a few seconds.
3. Reveal the correct move(s) step by step and explain WHY it works (tactics, checks, threats).
4. At the very end, promote the website "ChessLens.in" naturally (e.g., "Want more daily puzzles and interactive boards? Visit ChessLens.in").

Tone: clear, exciting, educational for beginner-to-intermediate players.
Talk ONLY about chess. Do NOT mention AI or coding.

Return ONLY valid JSON in this exact format:
{{
  "title": "Catchy YouTube title (under 90 chars)",
  "description": "Short description + #chess #chesspuzzle #chesstactics #checkmate #chesslens + link to https://chesslens.in",
  "tags": ["chess", "chess puzzle", "chess tactics", "checkmate", "chesslens"],
  "puzzle_fen": "Optional FEN string if you can provide a valid one, else empty string",
  "slides": [
    {{
      "heading": "Short slide heading",
      "narration": "What the voiceover says on this slide",
      "image_prompt": "Visual description of the chess board position or highlighted move"
    }}
  ]
}}

Requirements:
- 5 to 7 slides:
  - Slide 1: Intro + puzzle setup (ask viewer to pause and think)
  - Slide 2-3: Hint / key idea
  - Slide 4-5: Solution and explanation
  - Last Slide: Conclusion + explicit call to action to visit ChessLens.in
- Keep total narration around 1.5 to 3 minutes.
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

    # Ensure ChessLens.in promo exists even if model forgets
    if "chesslens.in" not in str(data.get("description", "")).lower():
        data["description"] = data.get("description", "") + "\n\n♟️ More puzzles: https://chesslens.in"

    # Build full script string for TTS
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
    """Create a vertical Short script for the daily puzzle."""
    client = get_client()
    prompt = f"""
Create a 45-60 second YouTube Short script for the chess puzzle: "{lesson_title}".
Format:
- Show/describe the puzzle quickly
- Give viewer 3 seconds to think
- Reveal the solution
- End with: "More puzzles at ChessLens.in"

Return ONLY valid JSON:
{{
  "title": "Short title with #Shorts",
  "description": "Short description with #chess #shorts #chesspuzzle and https://chesslens.in",
  "tags": ["chess", "shorts", "chess puzzle", "chesslens"],
  "script": "45-60 second spoken narration"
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
    return (
        f"YouTube chess puzzle thumbnail for '{lesson_title}': realistic chessboard, "

        def generate_curriculum(course_title="ChessLens Daily Puzzles"):
    return generate_course_plan(course_title)

def generate_lesson_metadata(lesson_title):
    return generate_lesson_content(lesson_title)

def generate_description(lesson_title):
    content = generate_lesson_content(lesson_title)
    return content.get("description", "")
        f"highlighted pieces, bold arrow showing winning move, dramatic lighting, 16:9, text 'ChessLens.in'"
    )
# Alias for main.py compatibility
def generate_curriculum(course_title="ChessLens Daily Puzzles"):
    return generate_course_plan(course_title)
