"""Client du modèle de langage commun (Semaine 4, W1).

Un seul modèle est autorisé : openai/gpt-oss-120b sur Groq (plan gratuit).
Ce module applique les règles d'usage du cahier des charges :

- cache de toutes les réponses dans data/cache/llm_cache.jsonl (versionné),
  pour rejouer le jeu de test sans clé et sans appel ;
- compteur d'appels (call_stats) calculé depuis ce cache ;
- appels courts : un prompt au-delà du budget est refusé avant l'envoi ;
- jamais de changement de modèle : en cas de quota épuisé ou de panne
  persistante, une erreur demande de prévenir l'enseignant ;
- la clé reste dans .env et n'est jamais écrite dans le cache.

Exemple :
    from pharmeazor.llm import LLMClient
    llm = LLMClient()
    result = llm.complete([{"role": "user", "content": "Bonjour"}], purpose="demo")
    print(result.text, result.cached)
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .config import DATA, GROQ_API_KEY, GROQ_API_URL, GROQ_MODEL, REQUEST_TIMEOUT_S

CACHE_PATH = DATA / "cache" / "llm_cache.jsonl"

# Budget du prompt : 4 000 jetons. Le plafond avait été monté à 5 000 (e7c60e7)
# sans qu'aucun prompt du cache ne l'exige : le plus long est un appel « tools »
# à 2 604 jetons, puis une réponse à 2 553. 4 000 couvre les deux avec de la marge.
MAX_PROMPT_TOKENS = 4000
DEFAULT_MAX_TOKENS = 1000

RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 4
BACKOFF_S = (2, 5, 15)  # attente avant les tentatives 2, 3 et 4


class LLMError(Exception):
    """Erreur définitive (clé absente ou invalide, requête refusée)."""


class LLMUnavailable(LLMError):
    """Quota épuisé ou service en panne après toutes les tentatives."""


class CacheMiss(LLMError):
    """Mode hors ligne : la réponse demandée n'est pas dans le cache."""


class PromptTooLong(LLMError):
    """Le prompt dépasse le budget de jetons."""


@dataclass
class LLMResult:
    text: str
    cached: bool
    tokens_in: int
    tokens_out: int
    truncated: bool = False  # réponse coupée par max_tokens
    tool_calls: list[dict] | None = None


def estimate_tokens(messages) -> int:
    """Estimation prudente : ~3 caractères par jeton pour du français."""
    return sum(len(m.get("content") or "") for m in messages) // 3 + 4 * len(messages)


def cache_key(model, messages, params) -> str:
    blob = json.dumps({"model": model, "messages": messages, "params": params},
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()



def _http_transport(payload, api_key, timeout):
    """Envoie la requête à Groq ; renvoie (statut, en-têtes, corps JSON ou None)."""
    import requests

    r = requests.post(
        GROQ_API_URL,
        json=payload,
        timeout=timeout,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "Pharmeazor/1.0",
            "Accept": "application/json",
        },
    )

    try:
        body = r.json()
    except ValueError:
        body = None

    return r.status_code, dict(r.headers), body



class LLMClient:
    """Client Groq avec cache, compteur, budget et nouvelles tentatives."""

    def __init__(self, model: str = GROQ_MODEL, offline: bool = False,
                 cache_path: Path = CACHE_PATH, api_key: str | None = None,
                 transport=None, sleep=time.sleep):
        if model != GROQ_MODEL:
            raise LLMError(
                f"Modèle refusé : {model}. Le modèle commun est {GROQ_MODEL} ; le modèle de "
                "secours n'est utilisé que sur annonce de l'enseignant (modifier config.py).")
        self.model = model
        self.offline = offline
        self.cache_path = Path(cache_path)
        self.api_key = api_key if api_key is not None else GROQ_API_KEY
        self.transport = transport or _http_transport
        self.sleep = sleep
        self._cache = None
        self.session = {"calls": 0, "cached": 0, "tokens_in": 0, "tokens_out": 0}

    # ------------------------------------------------------------- cache
    def _load_cache(self) -> dict:
        if self._cache is None:
            self._cache = {}
            if self.cache_path.exists():
                with open(self.cache_path, encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            entry = json.loads(line)
                            self._cache[entry["key"]] = entry
        return self._cache

    def _store(self, entry: dict) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.cache_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._load_cache()[entry["key"]] = entry

    # ------------------------------------------------------------- appel
    def complete(self, messages, *, purpose: str, max_tokens: int = DEFAULT_MAX_TOKENS,
                 temperature: float = 0.0, json_mode: bool = False,
                 reasoning_effort: str | None = None,
                 tools: list[dict] | None = None) -> LLMResult:
        """Renvoie la réponse du modèle, depuis le cache si elle y est déjà.

        reasoning_effort ("low" | "medium" | "high") : raisonnement caché de gpt-oss, qui compte
        dans max_tokens. Absent par défaut, pour garder les clés de cache existantes."""
        params = {"max_tokens": max_tokens, "temperature": temperature, "json_mode": json_mode}
        if reasoning_effort:
            params["reasoning_effort"] = reasoning_effort
        if tools:
            # Les schémas font partie de la clé : une réponse sans outils ne peut
            # jamais être réutilisée pour une requête qui autorise des tool_calls.
            params["tools"] = tools
        key = cache_key(self.model, messages, params)
        hit = self._load_cache().get(key)
        if hit is not None:
            self.session["cached"] += 1
            return LLMResult(hit["text"], True, hit["tokens_in"], hit["tokens_out"],
                             hit.get("truncated", False), hit.get("tool_calls") or [])
        if self.offline:
            raise CacheMiss(f"Réponse absente du cache (purpose={purpose}). "
                            "Relancer sans --offline avec une clé GROQ_API_KEY.")

        estimated = estimate_tokens(messages)
        if estimated > MAX_PROMPT_TOKENS:
            raise PromptTooLong(f"Prompt estimé à {estimated} jetons (budget {MAX_PROMPT_TOKENS}) : "
                                "envoyer moins de passages.")
        if not self.api_key:
            raise LLMError("GROQ_API_KEY absente : ajoutez votre clé dans le fichier .env.")

        payload = {"model": self.model, "messages": messages,
                   "temperature": temperature, "max_tokens": max_tokens}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if reasoning_effort:
            payload["reasoning_effort"] = reasoning_effort
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        body = self._post(payload)
        choice = body["choices"][0]
        message = choice.get("message") or {}
        tool_calls = message.get("tool_calls") or []
        usage = body.get("usage") or {}
        entry = {
            "key": key, "model": self.model, "purpose": purpose,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "params": params, "messages": messages,
            "text": message.get("content") or "",
            "tool_calls": tool_calls,
            "truncated": choice.get("finish_reason") == "length",
            "tokens_in": int(usage.get("prompt_tokens", estimated)),
            "tokens_out": int(usage.get("completion_tokens", 0)),
        }
        self._store(entry)
        self.session["calls"] += 1
        self.session["tokens_in"] += entry["tokens_in"]
        self.session["tokens_out"] += entry["tokens_out"]
        return LLMResult(entry["text"], False, entry["tokens_in"], entry["tokens_out"],
                         entry["truncated"], tool_calls)

    def _post(self, payload) -> dict:
        last = None
        for attempt in range(MAX_ATTEMPTS):
            if attempt:
                wait = BACKOFF_S[min(attempt - 1, len(BACKOFF_S) - 1)]
                if last and last[0] == 429:
                    retry_after = (last[1] or {}).get("retry-after") or (last[1] or {}).get("Retry-After")
                    try:
                        wait = max(wait, float(retry_after))
                    except (TypeError, ValueError):
                        pass
                self.sleep(wait)
            status, headers, body = self.transport(payload, self.api_key, REQUEST_TIMEOUT_S)
            if status == 200 and body:
                return body
            last = (status, headers, body)
            if status == 401:
                raise LLMError("Clé GROQ_API_KEY refusée (401) : vérifiez votre .env.")
            if status not in RETRY_STATUSES:
                detail = (body or {}).get("error", {}).get("message", "") if isinstance(body, dict) else ""
                raise LLMError(f"Requête refusée par Groq ({status}) : {detail}")
        raise LLMUnavailable(
            f"Groq indisponible après {MAX_ATTEMPTS} tentatives (dernier statut {last[0]}). "
            "Quota épuisé ou panne : prévenez l'enseignant. Ne changez pas de modèle.")

    # ------------------------------------------------------------- compteur
    def call_stats(self) -> dict:
        """Appels réels enregistrés dans le cache (= appels à l'API), par usage."""
        by_purpose = {}
        tokens_in = tokens_out = 0
        for entry in self._load_cache().values():
            by_purpose[entry["purpose"]] = by_purpose.get(entry["purpose"], 0) + 1
            tokens_in += entry["tokens_in"]
            tokens_out += entry["tokens_out"]
        return {"api_calls_total": len(self._cache), "by_purpose": by_purpose,
                "tokens_in": tokens_in, "tokens_out": tokens_out,
                "this_session": dict(self.session)}
