Fluxo atualizado no WSL Debian
Status: docker compose ps
Ver logs: docker compose logs -f tv-pirata (ou docker logs -f tv-pirata)
Parar: docker compose down
Atualizar e subir após alterações: docker compose up -d --build
Reiniciar sem rebuild: docker compose restart

## Segurança (token, CORS, loopback)
Por padrão o Compose publica a porta só em `127.0.0.1:8005` (loopback) e o CORS aceita apenas origens locais. Para acessar de outro aparelho da rede:
1. Gere um token: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` e coloque em `TV_PIRATA_API_TOKEN` no `.env`.
2. Adicione a origem de acesso em `CORS_ORIGINS` no `.env` (ex.: `http://192.168.1.10:8005`).
3. No `docker-compose.yml`, troque `"127.0.0.1:8005:8005"` por `"8005:8005"`.
4. Suba de novo (`docker compose up -d --build`); o frontend pede o token uma vez e guarda no navegador.
Sem token, não exponha a porta: a API inteira (inclusive apagar biblioteca/fontes e disparar syncs) fica aberta para quem alcançar o serviço.
