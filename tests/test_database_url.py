from recomendacao_imobiliaria.config import Settings


def test_database_url_do_ambiente_tem_prioridade_e_usa_psycopg2():
    s = Settings(database_url_override="postgresql://u:p@host-pooler.neon.tech/db?sslmode=require")
    assert s.database_url == "postgresql+psycopg2://u:p@host-pooler.neon.tech/db?sslmode=require"
    assert "u:p" not in repr(s)


def test_sem_database_url_continua_usando_pg_variaveis():
    s = Settings(pg_user="a", pg_pass="b", pg_host="h", pg_port=1, pg_db="d")
    assert s.database_url == "postgresql+psycopg2://a:b@h:1/d"
