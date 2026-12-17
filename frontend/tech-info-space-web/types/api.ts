export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    correlation_id?: string;
    details?: Record<string, unknown>;
  };
}

export interface DependencyHealth {
  status: string;
  detail?: string | null;
}

export interface HealthResponse {
  status: string;
  service: string;
  database: DependencyHealth;
  redis: DependencyHealth;
  ollama: DependencyHealth;
  chromadb: DependencyHealth;
}
