"""One adapter per platform, each implementing `domain.ports.Platform`. Adapters receive their HTTP client,
token provider and clock; they never import `auth`, `store` or `services`."""
