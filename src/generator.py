import os
import json
import re
import chess
import chess.svg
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


# Valid classic puzzle FENs to guarantee the board is always legal
FALLBACK_PUZZLES = [
    # White to move, Mate in 2 (Queen sacrifice classic)
    ("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1", ["Rd8+"], "Back rank mate"),
    # Scholar's mate trap / Fried liver style
    ("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 4 4", ["Qxf7#"], "Scholar's mate"),
    # Fork tactic
    ("r3k2r/ppp2ppp/2n5/3qp3/8/2N2N2/PPP2PPP/R2Q1RK1 w kq - 0 1", ["Nd5"], "Central knight fork"),
    # Smothered mate setup
    ("6rk/6pp/8/8/8/8/5PPP/5RK1 w - - 0 1", ["Rxf7"], "Rook sacrifice"),
]


def _pick_valid_puzzle(preferred_fen: str = None, preferred_moves: List[str] = None):
    """Validate FEN + moves with python-chess; fallback to a known-valid puzzle if invalid."""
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

    # Last resort: starting board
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
  "puzzle_fen": "A legal FEN string showing the puzzle position. Prefer classic tactical positions (mate in 2, fork, pin, back rank, smothered mate, scholar's mate trap). MUST be valid FEN with side-to-move specified (w or b).",
  "solution_moves": ["SanMove1", "SanMove2"],
  "long_form_slides": [
    {{
      "title": "Slide short title",
      "content": "2-4 sentences spoken on this slide. Explain the position, the idea, and the solution step by step.",
      "move_index": 0
    }}
  ],
  "short_form_highlight": "45-60 second punchy spoken highlight ending with More puzzles at ChessLens.in"
}}

Requirements:
- puzzle_fen MUST be a valid standard FEN (e.g. "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1").
- solution_moves MUST be valid SAN moves from that FEN (e.g. ["Rd8+", "Rxd8", "Qxd8#"] if mate in 2).
- 5 to 7 long_form_slides. Use move_index to show which move has been played on that slide (0 = starting position, 1 = after move 1, etc.).
- Last slide MUST include ChessLens.in promotion.
- Do NOT mention AI or coding.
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

    fen, parsed_moves = _pick_valid_puzzle(
        data.get("puzzle_fen"),
        data.get("solution_moves")
    )
    data["puzzle_fen"] = fen
    data["solution_moves"] = [board_san(m) for m in parsed_moves] if parsed_moves else []

    if not data.get("hashtags"):
        data["hashtags"] = "#chess #chesspuzzle #chesstactics #checkmate #chesslens"
    if "chesslens.in" not in data.get("short_form_highlight", "").lower():
        data["short_form_highlight"] = (
            data.get("short_form_highlight", "") + " More puzzles at ChessLens.in"
        )
    return data


def board_san(move: chess.Move) -> str:
    # We store legal UCI for our internal replay; readable SAN handled when generating prompts
    return move.uci()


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


def _draw_chessboard(draw, x0, y0, size, fen, last_move_uci=None):
    """Draw an exact 8x8 board with pieces and optional last-move arrow."""
    sq = size // 8
    light = (240, 217, 181)
    dark = (181, 136, 99)

    board = chess.Board(fen)

    # Squares
    for r in range(8):
        for c in range(8):
            color = light if (r + c) % 2 == 0 else dark
            draw.rectangle([x0 + c*sq, y0 + r*sq, x0 + (c+1)*sq, y0 + (r+1)*sq], fill=color)

    draw.rectangle([x0, y0, x0 + size, y0 + size], outline=(30, 30, 30), width=5)

    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", int(sq * 0.70))
    except Exception:
        font = ImageFont.load_default()

    symbols = {
        "K":"♔","Q":"♕","R":"♖","B":"♗","N":"♘","P":"♙",
        "k":"♚","q":"♛","r":"♜","b":"♝","n":"♞","p":"♟"
    }

    for r in range(8):
        for c in range(8):
            piece = board.piece_at(chess.square(c, 7 - r))
            if piece:
                sym = symbols[piece.symbol()]
                fill = (255, 255, 255) if piece.color else (20, 20, 20)
                px = x0 + c*sq + int(sq * 0.10)
                py = y0 + r*sq + int(sq * 0.02)
                if piece.color:
                    draw.text((px+2, py+2), sym, fill=(0, 0, 0), font=font)
                draw.text((px, py), sym, fill=fill, font=font)

    # Draw arrow for the last played move
    if last_move_uci:
        try:
            mv = chess.Move.from_uci(last_move_uci)
            from_sq = chess.square_name(mv.from_square)
            to_sq = chess.square_name(mv.to_square)

            def sq_center(sq_name):
                file_idx = ord(sq_name[0]) - ord('a')
                rank_idx = 8 - int(sq_name[1])
                return (x0 + file_idx*sq + sq//2, y0 + rank_idx*sq + sq//2)

            x1, y1 = sq_center(from_sq)
            x2, y2 = sq_center(to_sq)
            draw.line([(x1, y1), (x2, y2)], fill=(255, 215, 0), width=10)
            # arrowhead
            angle = math.atan2(y2 - y1, x2 - x1)
            head_len = sq * 0.35
            for da in (0.5, -0.5):
                hx = x2 - head_len * math.cos(angle - da)
                hy = y2 - head_len * math.sin(angle - da)
                draw.line([(x2, y2), (hx, hy)], fill=(255, 215, 0), width=10)
        except Exception:
            pass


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
    """Create a slide image or thumbnail with an exact chessboard."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    width, height = (1920, 1080) if video_type == "long" else (1080, 1920)
    img = Image.new("RGB", (width, height), color=(18, 24, 38))
    draw = ImageDraw.Draw(img)

    try:
        font_big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 56 if video_type == "long" else 46)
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

        # Draw text
    if video_type == "short":
        text_width = width - 120
        y = 60
        for line in _wrap_text(draw, title, font_big, text_width):
            draw.text((60, y), line, fill=(255, 220, 100), font=font_big)
            y += 56

        y += 16
        # Keep body text compact so it doesn't hit the board at y=520
        max_body_lines = 6
        body_lines = _wrap_text(draw, body, font_small, text_width)[:max_body_lines]
        for line in body_lines:
            draw.text((60, y), line, fill=(240, 240, 240), font=font_small)
            y += 36
    else:
        text_width = int(width * 0.48)
        y = 80
        for line in _wrap_text(draw, title, font_big, text_width - 60):
            draw.text((60, y), line, fill=(255, 220, 100), font=font_big)
            y += 68

        y += 24
        for line in _wrap_text(draw, body, font_small, text_width - 60):
            draw.text((60, y), line, fill=(240, 240, 240), font=font_small)
            y += 44
            
    # Board state up to move_index
    board_fen = fen or chess.STARTING_FEN
    last_move_uci = None
    if solution_moves:
        try:
            board = chess.Board(board_fen)
            moves_to_play = solution_moves[:move_index]
            for uci in moves_to_play:
                mv = chess.Move.from_uci(uci)
                board.push(mv)
                last_move_uci = uci
            board_fen = board.fen()
        except Exception:
            pass

    # Draw board
    if video_type == "long":
        board_size = 780
        bx = width - board_size - 90
        by = (height - board_size) // 2
    else:
        board_size = min(width - 140, 760)
        bx = (width - board_size) // 2
        by =  640

    _draw_chessboard(draw, bx, by, board_size, board_fen, last_move_uci)

    # Footer
    draw.text((60, height - 70), "ChessLens.in", fill=(120, 200, 255), font=font_small)

    img.save(out_path)
    return out_path


def create_video(slide_paths: List[Path], audio_paths: List[Path], output_path: Path, video_type: str = "long") -> Path:
    clips = []
    for img_path, wav_path in zip(slide_paths, audio_paths):
        audio_clip = AudioFileClip(str(wav_path))
        video_clip = ImageClip(str(img_path)).set_duration(audio_clip.duration).set_audio(audio_clip)
        clips.append(video_clip)

    final = concatenate_videoclips(clips, method="compose")
    final.write_videofile(str(output_path), fps=24, codec="libx264", audio_codec="aac")
    return output_path
