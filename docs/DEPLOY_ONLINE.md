# Publicar a Urbia (Vercel + API + banco)

Arquitetura: **Vercel** serve o front; **Render** (ou Fly.io) roda a API com o `Dockerfile` da raiz; **Neon** guarda o Postgres com PostGIS.
O front chama `/api/...` e o `frontend/vercel.json` repassa para a API, então não há CORS a configurar.

> Atalhos: o banco carrega com `scripts/load_db_online.sh "$NEON_URL"` (precisa do `psql`) e a API sobe pelo `render.yaml` (Render: New > Blueprint). O Render lê o código do GitHub, então o branch precisa estar no GitHub antes.

## 1. Banco (Neon, plano grátis, 512 MB; os dados têm cerca de 46 MB)
1. Crie um projeto em neon.tech e, no SQL Editor, rode `CREATE EXTENSION postgis;`.
2. Copie a string de conexão.
3. Rode as migrações vazias: `for f in Infra/initdb/*.sql; do psql "$NEON_URL" -f "$f"; done`
4. Carregue os dados: `gunzip -c output/deploy/urbia_dados.sql.gz | psql "$NEON_URL"`
   (gere o arquivo de novo com `scripts/export_db_for_deploy.sh`; ele não leva contas nem casos de ninguém).

## 2. API (Render, serviço Web com Docker)
Variáveis de ambiente:
- `APP_ENV=production`
- `JWT_SECRET` = texto aleatório com 32+ caracteres
- `PG_HOST`, `PG_PORT=5432`, `PG_DB`, `PG_USER`, `PG_PASS` = dados do Neon
- `CORS_ORIGINS` = `https://SEU-PROJETO.vercel.app`
- `DEMO_REGISTRATION_CODE` = código que você passa só a quem pode criar conta
- `ADMIN_EMAILS` = seu e-mail
- `DEMO_PUBLIC=1` = abre o site sem login: cada visitante ganha uma conta descartável e escolhe a função no rodapé do menu. Com isso ligado, o cadastro normal continua exigindo `DEMO_REGISTRATION_CODE`.
Porta 8000. Teste `https://SEU-BACKEND.onrender.com/health`.
O plano grátis do Render dorme após inatividade: a primeira chamada demora cerca de 50 s. Para demonstração ao vivo, use o plano pago mais barato.

## 3. Front (Vercel)
1. Em `frontend/vercel.json`, troque `SEU-BACKEND.onrender.com` pelo endereço da API.
2. Importe o repositório na Vercel com **Root Directory = `frontend`**.
3. Abra o endereço, crie conta com o código de convite e teste "Onde construir".

## Antes de divulgar (tráfego pago)
- Mantenha o convite ligado enquanto o dado de preço for demonstrativo.
- O aviso "triagem, não laudo" já sai na ficha; não prometa "terreno seguro" nos anúncios.
- Não publique o site com `isp-demo/` nem com os CSVs sintéticos.

## Radar mensal de obras

Comando (leitura atual contra a anterior):

```
PYTHONPATH=src:. python -m recomendacao_imobiliaria.cli radar-monthly
```

Opções: `--before` (ano inicial da comparação, padrão 2019) e `--after` (ano final, padrão o ano corrente).

- O comando **substitui** a tabela `geo.warehouse_footprints` pela leitura nova. Cada obra recebe a marca "novo desde a leitura anterior" quando não estava na leitura que já estava no banco.
- Depois dele, rode `confirm-warehouses` para reaplicar a confirmação por CNPJ, porque a tabela foi recriada.
- O agendamento mensal só roda sozinho quando a API e o banco estiverem online. Se estiverem fora, rode o comando à mão.
- O radar só enxerga telhados a partir de cerca de 1.000 m². Casas isoladas não aparecem.
