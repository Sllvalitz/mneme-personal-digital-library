# Adaptadores de fonte

Cada arquivo Python neste diretório é código executável com as permissões do usuário. Instale somente adaptadores revisados.

Para habilitar a busca global, o `SourceAdapter` retornado por `create_adapter(context)` (o contexto traz o núcleo em `context["core"]` e o Illusia em `context["illusia"]`) deve receber `_search_catalog` apontando para uma função `search_catalog(query)`. Ela deve retornar uma lista de objetos com pelo menos `title` e `url`; campos opcionais aceitos: `language`, `content_type`, `cover_url`, `description` e `external_id`. A URL deve pertencer ao domínio que o adaptador reconhece.

A descoberta de API/sitemap é apenas diagnóstico; não é um scraper universal.


## Domínios de capas/imagens

Se o adaptador retornar capas hospedadas fora do próprio servidor do Μνήμη, declare os hosts HTTPS exatos no `SourceAdapter`:

```python
return SourceAdapter(
    # ... demais campos obrigatórios ...
    image_hosts=("cdn.exemplo.com", "imagens.exemplo.com"),
)
```

O registro agrega os hosts declarados pelos adaptadores carregados e os utiliza tanto na política CSP (`img-src`) quanto na lista de hosts permitidos para o cache local de capas. Declare somente hosts confiáveis, sem esquema, porta, caminho ou wildcard. O servidor continua aceitando apenas HTTPS e portas padrão para o cache.

## Instalação e limites

Basta colocar o arquivo neste diretório e reiniciar. O nome do arquivo deve ser igual ao `source_id`, e o
adaptador deve informar `base_url`: a fonte é cadastrada sozinha. O `context["core"]` recebido é exclusivo da
fonte (limites, esperas e bloqueio próprios, em `data/limites_fontes.json`). A interface exibe imagens HTTPS de
qualquer domínio; `image_hosts` continua necessário para guardar capas no cache local.
