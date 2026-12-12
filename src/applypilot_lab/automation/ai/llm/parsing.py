"""LLM JSON decoding with explicit scraping and document recovery policies."""
import json
import re


def extract_scraping_json(text: str) -> dict:
    """Extract JSON from LLM response, handling think tags and code fences."""

    if "<think>" in text:
        after = text.split("</think>")[-1].strip()

        if after:
            text = after

    if "```json" in text:
        text = text.split("```json")[1].split("```")[0]

    elif "```" in text:
        text = text.split("```")[1].split("```")[0]
    text = text.strip()
    text = re.sub(r'\\([^"\\\/bfnrtu])', r'\1', text)

    try:
        return json.loads(text)

    except json.JSONDecodeError:
        pass

    while text.endswith("}") or text.endswith("]"):
        try:
            return json.loads(text)

        except json.JSONDecodeError:
            text = text[:-1].rstrip()
    raise json.JSONDecodeError("Could not parse JSON", text, 0)


def extract_document_json(raw: str) -> dict:
    """Robustly extract JSON from LLM response (handles fences, preamble).

    Args:
        raw: Raw LLM response text.

    Returns:
        Parsed JSON dict.

    Raises:
        ValueError: If no valid JSON found.
    """
    raw = raw.strip()

    # Direct parse
    try:
        return json.loads(raw)

    except json.JSONDecodeError:
        pass

    # Markdown fences
    if "```" in raw:
        for part in raw.split("```")[1::2]:
            part = part.strip()

            if part.startswith("json"):
                part = part[4:].strip()

            try:
                return json.loads(part)

            except json.JSONDecodeError:
                continue

    # Find outermost { ... }
    start = raw.find("{")
    end = raw.rfind("}")

    if start != -1 and end > start:
        try:
            return json.loads(raw[start:end + 1])

        except json.JSONDecodeError:
            pass

    raise ValueError("No valid JSON found in LLM response")
