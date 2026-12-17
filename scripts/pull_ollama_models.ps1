param(
    [string]$LlmModel = $(if ($env:OLLAMA_LLM_MODEL) { $env:OLLAMA_LLM_MODEL } else { "gemma4:latest" }),
    [string]$EmbedModel = $(if ($env:OLLAMA_EMBED_MODEL) { $env:OLLAMA_EMBED_MODEL } else { "embeddinggemma-2:latest" })
)

Write-Host "Checking local Ollama models..."
ollama list

Write-Host "Ensuring LLM model: $LlmModel"
ollama pull $LlmModel

Write-Host "Ensuring Embedding model: $EmbedModel"
ollama pull $EmbedModel

Write-Host "Done."
