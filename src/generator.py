import os
import json
import re
import math
import io
import chess
import chess.svg
import cairosvg
from pathlib import Path
from typing import Dict, Any, List

from google import genai
from google.genai import types
import gtts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import ImageClip, ImageSequenceClip, AudioFileClip, concatenate_videoclips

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


FALLBACK_PUZZLES = [
    ("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1", ["Rd8+"], "Back rank mate"),
    ("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 4 4", ["Qxf7#"], "Scholar's mate"),
    ("r3k2r/ppp2ppp/2n5/3qp3/8/2N2N2/PPP2PPP/R2Q1RK1 w kq - 0 1", ["Nd5"], "Central knight fork"),
    ("6rk/6pp/8/8/8/8/5PPP/5RK1 w - - 0 1", ["Rxf7"], "Rook sacrifice"),
]


def _pick_valid_puzzle(preferred_fen: str = None, preferred_moves: List[str] = None):
    if preferred_fen:
        try:
            board = chess.Board(preferred_fen)
            moves = []
            for m in (preferred_moves or []):
                move = board.parse_san(m)
                board.push(move)
                moves.append(move)
            return preferred_fen, moves
        except Exception:
            pass

    for fen, moves, _ in FALLBACK_PUZZLES:
        try:
            board = chess.Board(fen)
            parsed = []
            for m in moves:
                move = board.parse_san(m)
                board.push(move)
                parsed.append(move)
            return fen, parsed
        except Exception:
            continue

    return chess.STARTING_FEN, []


def generate_curriculum(previous_titles: List[str] = None, course_title: str = "ChessLens Daily Puzzles") -> Dict[str, Any]:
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
    client = get_client()
    prompt = f"""
You are the scriptwriter for "ChessLens", a daily chess puzzle YouTube channel.
Create a chess puzzle video script for this topic: "{lesson_title}"

Return ONLY valid JSON:
{{
  "title": "Catchy YouTube title under 90 chars",
  "hashtags": "#chess #chesspuzzle #chesstactics #checkmate #chesslens",
  "puzzle_fen": "A legal FEN string showing the puzzle position with w or b to move.",
  "solution_moves": ["SanMove1", "SanMove2"],
  "long_form_slides": [
    {{
      "title": "Slide short title",
      "content": "2-4 sentences spoken on this slide explaining the position and tactic.",
      "move_index": 0
    }}
  ],
  "short_form_highlight": "45-60 second punchy spoken highlight ending with More puzzles at ChessLens.in"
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
    data = _extract_json(response.text)

    fen, parsed_moves = _pick_valid_puzzle(data.get("puzzle_fen"), data.get("solution_moves"))
    data["puzzle_fen"] = fen
    data["solution_moves"] = [m.uci() for m in parsed_moves]

    if not data.get("hashtags"):
        data["hashtags"] = "#chess #chesspuzzle #chesstactics #checkmate #chesslens"
    if "chesslens.in" not in data.get("short_form_highlight", "").lower():
        data["short_form_highlight"] = data.get("short_form_highlight", "") + " More puzzles at ChessLens.in"
    return data


def text_to_speech(text: str, audio_path: Path) -> Path:
    audio_path = Path(audio_path)
    mp3_path = audio_path.with_suffix(".mp3")
    wav_path = audio_path.with_suffix(".wav")
    tts = gtts.gTTS(text=text, lang="en", slow=False)
    tts.save(str(mp3_path))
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


def _render_board_svg_png(fen: str, size: int, last_move_uci: str = None) -> Image.Image:
    """Render crisp 8x8 chessboard with high-quality SVG pieces and golden arrow."""
    board = chess.Board(fen)
    arrows = []
    if last_move_uci:
        try:
            mv = chess.Move.from_uci(last_move_uci)
            arrows.append(chess.svg.Arrow(mv.from_square, mv.to_square, color="#FFD700"))
        except Exception:
            pass

    svg = chess.svg.board(
        board=board,
        size=size,
        coordinates=True,
        arrows=arrows,
        colors={
            "square light": "#F0D9B5",
            "square dark": "#B58863",
            "margin": "#141923",
            "coord": "#E0E0E0",
        },
    )
    png_bytes = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=size, output_height=size)
    return Image.open(io.BytesIO(png_bytes)).convert("RGBA")


def _render_board_with_animation_frames(fen: str, size: int, last_move_uci: str = None, steps: int = 8) -> List[Image.Image]:
    """Return frames that slide the piece from source to target square."""
    if not last_move_uci:
        return [_render_board_svg_png(fen, size)]

    try:
        mv = chess.Move.from_uci(last_move_uci)
        board_before = chess.Board(fen)
        piece = board_before.piece_at(mv.from_square)

        if not piece:
            return [_render_board_svg_png(fen, size, last_move_uci)]

        # Render board before move without the moving piece
        board_no_piece = board_before.copy()
        board_no_piece.remove_piece_at(mv.from_square)
        base_before = _render_board_svg_png(board_no_piece.fen(), size, None)

        # Render final board after move with golden arrow
        board_after = board_before.copy()
        board_after.push(mv)
        base_after = _render_board_svg_png(board_after.fen(), size, last_move_uci)

        def center(sq_idx):
            f = chess.square_file(sq_idx)
            r = chess.square_rank(sq_idx)
            return (int((f + 0.5) * size / 8), int((7 - r + 0.5) * size / 8))

        x1, y1 = center(mv.from_square)
        x2, y2 = center(mv.to_square)

        # Extract piece tile from base_after by rendering a mini board? Simpler: highlight + move dot
        frames = []
        radius = int(size / 16)
        fill_color = (255, 255, 255, 255) if piece.color else (25, 25, 25, 255)
        outline_color = (255, 215, 0, 255)

        for i in range(1, steps + 1):
            t = i / steps
            cur_x = int(x1 + (x2 - x1) * t)
            cur_y = int(y1 + (y2 - y1) * t)
            frame = base_before.copy()
            d = ImageDraw.Draw(frame)
            # Golden motion trail
            d.line([(x1, y1), (cur_x, cur_y)], fill=(255, 215, 0, 180), width=max(4, size // 70))
            # Moving piece marker (glowing circle)
            d.ellipse(
                [cur_x - radius, cur_y - radius, cur_x + radius, cur_y + radius],
                fill=fill_color,
                outline=outline_color,
                width=max(3, size // 120)
            )
            frames.append(frame)

        # Hold final board with arrow for a moment
        frames.append(base_after)
        frames.append(base_after)
        return frames
    except Exception:
        return [_render_board_svg_png(fen, size, last_move_uci)]


def generate_visuals(
    output_dir: Path,
    video_type: str = "long",
    slide_content: Dict[str, Any] = None,
    thumbnail_title: str = None,
    slide_number: int = 1,
    total_slides: int = 1,
    fen: str = None,
    move_index: int = 0,
    solution_moves: List[str] = None,
) -> Path:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    width, height = (1920, 1080) if video_type == "long" else (1080, 1920)
    img = Image.new("RGB", (width, height), color=(18, 24, 38))
    draw = ImageDraw.Draw(img)

    try:
        font_big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 56 if video_type == "long" else 44)
        font_small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34 if video_type == "long" else 28)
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

    # Text layout (no overlap)
    if video_type == "short":
        text_width = width - 120
        y = 60
        for line in _wrap_text(draw, title, font_big, text_width):
            draw.text((60, y), line, fill=(255, 220, 100), font=font_big)
            y += 54
        y += 16
        body_lines = _wrap_text(draw, body, font_small, text_width)[:6]
        for line in body_lines:
            draw.text((60, y), line, fill=(240, 240, 240), font=font_small)
            y += 36
        board_size = min(width - 120, 800)
        bx = (width - board_size) // 2
        by = 640
    else:
        text_width = int(width * 0.46)
        y = 80
        for line in _wrap_text(draw, title, font_big, text_width - 60):
            draw.text((60, y), line, fill=(255, 220, 100), font=font_big)
            y += 68
        y += 24
        for line in _wrap_text(draw, body, font_small, text_width - 60):
            draw.text((60, y), line, fill=(240, 240, 240), font=font_small)
            y += 44
        board_size = 800
        bx = width - board_size - 80
        by = (height - board_size) // 2

    # Compute board state after move_index moves
    board_fen = fen or chess.STARTING_FEN
    last_move_uci = None
    if solution_moves:
        try:
            board = chess.Board(board_fen)
            for uci in solution_moves[:move_index]:
                mv = chess.Move.from_uci(uci)
                board.push(mv)
                last_move_uci = uci
            board_fen = board.fen()
        except Exception:
            pass

    # If this slide has a move highlighted, save both before/after frames for animation
    board_img = _render_board_svg_png(board_fen, board_size, last_move_uci)
    img.paste(board_img, (bx, by), board_img)

    draw.text((60, height - 70), "ChessLens.in", fill=(120, 200, 255), font=font_small)
    img.save(out_path)

    # Save animation frames alongside for create_video to pick up
    if last_move_uci:
        try:
            # Get board BEFORE this last move to animate from
            board_before_move = chess.Board(fen or chess.STARTING_FEN)
            for uci in solution_moves[:max(0, move_index - 1)]:
                board_before_move.push(chess.Move.from_uci(uci))
            frames = _render_board_with_animation_frames(board_before_move.fen(), board_size, last_move_uci)
            anim_dir = out_path.parent / f"anim_{out_path.stem}"
            anim_dir.mkdir(exist_ok=True)
            base_bg = img.copy()
            # Remove old board area
            bg_draw = ImageDraw.Draw(base_bg)
            bg_draw.rectangle([bx, by, bx + board_size, by + board_size], fill=(18, 24, 38))
            frame_paths = []
            for idx, fr in enumerate(frames):
                comp = base_bg.copy()
                comp.paste(fr, (bx, by), fr)
                fp = anim_dir / f"f_{idx:02d}.jpg"
                comp.save(fp)
                frame_paths.append(fp)
            with open(anim_dir / "meta.json", "w") as mf:
                json.dump({"frames": [str(p) for p in frame_paths], "size": board_size, "box": [bx, by]}, mf)
        except Exception:
            pass

    return out_path


def create_video(slide_paths: List[Path], audio_paths: List[Path], output_path: Path, video_type: str = "long") -> Path:
    clips = []
    for img_path, wav_path in zip(slide_paths, audio_paths):
        audio_clip = AudioFileClip(str(wav_path))
        anim_dir = Path(img_path).parent / f"anim_{Path(img_path).stem}"
        meta_file = anim_dir / "meta.json"

        if meta_file.exists():
            try:
                with open(meta_file, "r") as mf:
                    meta = json.load(mf)
                frame_paths = meta["frames"]
                if frame_paths:
                    # Play slide with animation for ~1.5 seconds, then hold still
                    anim_duration = min(1.5, audio_clip.duration * 0.35)
                    hold_duration = max(0.1, audio_clip.duration - anim_duration)
                    anim_clip = ImageSequenceClip(frame_paths, fps=8).set_duration(anim_duration)
                    hold_clip = ImageClip(str(img_path)).set_duration(hold_duration)
                    combined = concatenate_videoclips([anim_clip, hold_clip], method="compose")
                    combined = combined.set_audio(audio_clip)
                    clips.append(combined)
                    continue
            except Exception:
                pass

        video_clip = ImageClip(str(img_path)).set_duration(audio_clip.duration).set_audio(audio_clip)
        clips.append(video_clip)

    final = concatenate_videoclips(clips, method="compose")
    final.write_videofile(str(output_path), fps=24, codec="libx264", audio_codec="aac")
    return output_path
