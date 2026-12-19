import os
import json
import re
import textwrap
from pathlib import Path
from typing import Dict, Any, List

from google import genai
from google.genai import types
import gtts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips

YOUR_NAME = "ChessLens"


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


def generate_curriculum(previous_titles: List[str] = None, course_title: str = "ChessLens Daily Puzzles") -> Dict[str, Any]:
    """Generate a 100-lesson chess puzzle plan."""
    client = get_client()
    avoid = ", ".join(previous_titles or [])
    prompt = f"""
You are the planner for "ChessLens", a daily chess puzzle YouTube channel.
Create a 100-puzzle course plan titled "{course_title}".
Avoid repeating these previous titles: {avoid}

Return ONLY valid JSON:
{{
  "course_title": "{course_title}",
  "lessons": [
    {{
      "chapter": 1,
      "part": 1,
      "title": "Daily Puzzle #1: White to Move and Mate in 2",
      "status": "pending"
    }}
  ]
}}

Make sure every lesson includes:
- "chapter": integer
- "part": integer
- "title": string
- "status": "pending"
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
    """Generate chess puzzle slides and short highlight."""
    client = get_client()
    prompt = f"""
You are the scriptwriter for "ChessLens", a daily chess puzzle YouTube channel.
Create a chess puzzle video script for this topic: "{lesson_title}"

Format:
1. Show/describe a clear chess puzzle.
2. Ask viewer to pause and think.
3. Reveal the solution step by step and explain the tactic.
4. At the end, promote ChessLens.in ("More puzzles at ChessLens.in").

Return ONLY valid JSON:
{{
  "title": "Catchy YouTube title",
  "hashtags": "#chess #chesspuzzle #chesstactics #checkmate #chesslens",
  "long_form_slides": [
    {{
      "title": "Slide short title",
      "content": "2-4 sentences spoken on this slide"
    }}
  ],
  "short_form_highlight": "45-60 second punchy spoken highlight ending with More puzzles at ChessLens.in"
}}

Requirements:
- 5 to 7 long_form_slides.
- Do NOT mention AI or coding.
- End with ChessLens.in promotion.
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

    if not data.get("hashtags"):
        data["hashtags"] = "#chess #chesspuzzle #chesstactics #checkmate #chesslens"
    if "chesslens.in" not in data.get("short_form_highlight", "").lower():
        data["short_form_highlight"] = (
            data.get("short_form_highlight", "") + " More puzzles at ChessLens.in"
        )
    return data


def text_to_speech(text: str, audio_path: Path) -> Path:
    """Convert narration to speech using gTTS and return a .wav path for MoviePy."""
    audio_path = Path(audio_path)
    mp3_path = audio_path.with_suffix(".mp3")
    wav_path = audio_path.with_suffix(".wav")

    tts = gtts.gTTS(text=text, lang="en", slow=False)
    tts.save(str(mp3_path))

    # Convert mp3 to wav with ffmpeg
    os.system(f'ffmpeg -y -i "{mp3_path}" "{wav_path}" >/dev/null 2>&1')
    return wav_path


def _wrap_text(draw, text, font, max_width):
    lines = []
    for paragraph in text.split("\n"):
        words = paragraph.split()
        current = ""
        for word in words:
            test = (current + " " + word).strip()
            bbox = draw.textbbox((0, 0), test, font=font)
            if bbox[2] - bbox[0] <= max_width:
                current = test
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
    return lines


def generate_visuals(
    output_dir: Path,
    video_type: str = "long",
    slide_content: Dict[str, str] = None,
    thumbnail_title: str = None,
    slide_number: int = 1,
    total_slides: int = 1,
) -> Path:
    """Create a slide image or thumbnail image."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    width, height = (1920, 1080) if video_type == "long" else (1080, 1920)
    img = Image.new("RGB", (width, height), color=(18, 24, 38))
    draw = ImageDraw.Draw(img)

    try:
        font_big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 72 if video_type == "long" else 64)
        font_small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 44 if video_type == "long" else 40)
    except Exception:
        font_big = ImageFont.load_default()
        font_small = ImageFont.load_default()

    if thumbnail_title:
        title = thumbnail_title
        body = "ChessLens.in"
        out_path = output_dir / f"thumb_{video_type}.jpg"
    else:
        title = slide_content.get("title", "ChessLens")
        body = slide_content.get("content", "")
        out_path = output_dir / f"slide_{slide_number}.jpg"

    # Draw title
    y = 120 if video_type == "long" else 180
    for line in _wrap_text(draw, title, font_big, width - 160):
        draw.text((80, y), line, fill=(255, 220, 100), font=font_big)
        y += 90

    y += 40
    for line in _wrap_text(draw, body, font_small, width - 160):
        draw.text((80, y), line, fill=(240, 240, 240), font=font_small)
        y += 60

    # Footer branding
    draw.text((80, height - 100), "ChessLens.in", fill=(120, 200, 255), font=font_small)

    img.save(out_path)
    return out_path


def create_video(slide_paths: List[Path], audio_paths: List[Path], output_path: Path, video_type: str = "long") -> Path:
    """Combine slide images and audio into an mp4 video."""
    clips = []
    for img_path, wav_path in zip(slide_paths, audio_paths):
        audio_clip = AudioFileClip(str(wav_path))
        video_clip = ImageClip(str(img_path)).set_duration(audio_clip.duration).set_audio(audio_clip)
        clips.append(video_clip)

    final = concatenate_videoclips(clips, method="compose")
    final.write_videofile(str(output_path), fps=24, codec="libx264", audio_codec="aac")
    return output_path
