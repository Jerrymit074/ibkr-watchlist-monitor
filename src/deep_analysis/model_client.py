"""
M14: Model Router & Client - Gemini/DeepSeek dual API with auto-fallback.
"""
from __future__ import annotations
import os
import time
import json
from typing import Optional

from src.config.loader import get_config
from src.utils.logger import logger


class ModelClient:
    """Handles LLM calls with automatic model routing and fallback."""

    def __init__(self):
        self._gemini_key = os.environ.get("GEMINI_API_KEY")
        self._deepseek_key = os.environ.get("DEEPSEEK_API_KEY")
        self._max_retries = 3
        self._retry_delays = [1, 2, 4]

    def _call_gemini(
        self, prompt: str, system_instructions: str = ""
    ) -> Optional[str]:
        """Call Google Gemini API with Search Grounding."""
        if not self._gemini_key:
            logger.warning("GEMINI_API_KEY not set")
            return None
        try:
            import google.generativeai as genai
            genai.configure(api_key=self._gemini_key)

            cfg = get_config().deep_analysis
            model_name = "gemini-2.5-pro" if cfg.model == "gemini" else "gemini-2.5-flash"

            model = genai.GenerativeModel(
                model_name=model_name,
                system_instruction=system_instructions if system_instructions else None,
            )
            response = model.generate_content(
                prompt,
                generation_config={"temperature": 0.3, "max_output_tokens": 8192},
                tools=["google_search_retrieval"] if system_instructions else None,
            )
            return response.text
        except Exception as e:
            logger.warning(f"Gemini call failed: {e}")
            return None

    def _call_deepseek(
        self, prompt: str, system_instructions: str = ""
    ) -> Optional[str]:
        """Call DeepSeek API with web search."""
        if not self._deepseek_key:
            logger.warning("DEEPSEEK_API_KEY not set")
            return None
        try:
            from openai import OpenAI
            client = OpenAI(
                api_key=self._deepseek_key,
                base_url="https://api.deepseek.com/v1",
            )
            messages = []
            if system_instructions:
                messages.append({"role": "system", "content": system_instructions})
            messages.append({"role": "user", "content": prompt})

            resp = client.chat.completions.create(
                model="deepseek-chat",
                messages=messages,
                temperature=0.3,
                max_tokens=8192,
            )
            return resp.choices[0].message.content
        except Exception as e:
            logger.warning(f"DeepSeek call failed: {e}")
            return None

    def call_with_fallback(
        self,
        prompt: str,
        system_instructions: str = "",
    ) -> str:
        """
        Call the primary model with fallback to secondary.
        Follows the configured model order (gemini → deepseek or deepseek → gemini).
        """
        cfg = get_config().deep_analysis
        primary = cfg.model  # "gemini" or "deepseek"

        # Determine call order
        if primary == "gemini":
            first = self._call_gemini
            second = self._call_deepseek
            first_name, second_name = "Gemini", "DeepSeek"
        else:
            first = self._call_deepseek
            second = self._call_gemini
            first_name, second_name = "DeepSeek", "Gemini"

        # Try primary model
        for attempt in range(self._max_retries):
            try:
                result = first(prompt, system_instructions)
                if result:
                    logger.info(f"Primary model ({first_name}) succeeded")
                    return result
            except Exception as e:
                logger.warning(f"{first_name} attempt {attempt+1}/{self._max_retries}: {e}")
            if attempt < self._max_retries - 1:
                time.sleep(self._retry_delays[attempt])

        # Fallback to secondary model
        if not cfg.auto_fallback:
            raise RuntimeError(f"Primary model ({first_name}) failed and auto_fallback is disabled")

        logger.warning(f"Falling back to {second_name}")
        for attempt in range(self._max_retries):
            try:
                result = second(prompt, system_instructions)
                if result:
                    logger.info(f"Fallback model ({second_name}) succeeded")
                    return result
            except Exception as e:
                logger.warning(f"{second_name} attempt {attempt+1}/{self._max_retries}: {e}")
            if attempt < self._max_retries - 1:
                time.sleep(self._retry_delays[attempt])

        raise RuntimeError("Both primary and fallback models exhausted all retries")
