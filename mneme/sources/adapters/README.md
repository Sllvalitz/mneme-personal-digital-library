# Adaptadores de fonte

Cada arquivo Python neste diretório é código executável com as permissões do usuário. Instale somente adaptadores revisados.

Para habilitar a busca global, o `SourceAdapter` retornado por `create_adapter(context)` (o contexto traz o núcleo em `context["core"]` e o Illusia em `context["illusia"]`) deve receber `_search_catalog` apontando para uma função `search_catalog(query)`. Ela deve retornar uma lista de objetos com pelo menos `title` e `url`; campos opcionais aceitos: `language`, `content_type`, `cover_url`, `description` e `external_id`. A URL deve pertencer ao domínio que o adaptador reconhece.

A busca deve respeitar os termos de uso, limites e bloqueios do site. Não implemente bypass de CAPTCHA, paywall ou autenticação. A descoberta de API/sitemap é apenas diagnóstico; não é um scraper universal.
