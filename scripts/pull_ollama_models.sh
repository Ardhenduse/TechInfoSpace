#!/usr/bin/env bash
set -euo pipefail

LLM_MODEL="${OLLAMA_LLM_MODEL:-gemma4:latest}"
EMBED_MODEL="${OLLAMA_EMBED_MODEL:-embeddinggemma-2:latest}"

echo "Pulling Ollama LLM model: ${LLM_MODEL}"
ollama pull "${LLM_MODEL}"

echo "Pulling Ollama Embedding model: ${EMBED_MODEL}"
ollama pull "${EMBED_MODEL}"

echo "Done."
