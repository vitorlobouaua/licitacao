"""Mapeia CNAEs da empresa para palavras-chave de busca em licitações.

As palavras são comparadas sem acento e em minúsculas, como início de palavra.
Um "$" no final exige a palavra inteira (ex.: "vant$" não casa com "vantajosa").
Para incluir um CNAE novo, adicione uma linha em MAPA com o prefixo do código
(só números, de 4 a 7 dígitos; o mais longo que bater vence).
"""

GRUPOS = {
    "Topografia e georreferenciamento": [
        "topografi", "topograf", "planialtimetric", "georreferenc", "georeferenc",
        "geodesi", "geodesic", "agrimensura", "batimetri", "demarcacao",
        "levantamento cadastral", "levantamentos cadastrais", "nivelamento geometrico",
        "cadastro ambiental rural", "car$", "ccir", "sigef",
    ],
    "Drone e sensoriamento": [
        "aerofotogrametri", "aerolevantamento", "drone", "vant$", "rpa$",
        "ortofoto", "ortomosaic", "imagens de satelite", "sensoriamento remoto",
        "perfilamento a laser", "lidar",
    ],
    "Geoprocessamento e cadastro": [
        "geoprocessamento", "sistema de informacoes geograficas", "sig$",
        "cadastro territorial", "cadastro multifinalitario", "cadastro imobiliario",
        "recadastramento imobiliario", "planta generica de valores", "mapeamento",
        "base cartografica", "cartografi",
    ],
    "REURB e regularização": [
        "reurb", "regularizacao fundiaria", "regularizacao imobiliaria",
        "regularizacao de imoveis", "regularizacao de loteamento", "usucapiao",
        "titulacao", "loteamento", "parcelamento do solo", "plano diretor",
        "desmembramento", "retificacao de area",
    ],
    "Projetos de engenharia": [
        "projeto executivo", "projetos executivos", "projeto basico", "projetos basicos",
        "elaboracao de projeto", "projetos de engenharia", "estudo de viabilidade",
        "fiscalizacao de obra", "supervisao de obra", "gerenciamento de obra",
        "consultoria em engenharia", "assessoria tecnica de engenharia",
    ],
    "Sondagem e geotecnia": [
        "sondagem", "sondagens", "geotecni", "spt$", "investigacao do solo",
        "perfuracao de poco", "pocos tubulares",
    ],
    "Arquitetura e urbanismo": [
        "arquitetura", "urbanismo", "projeto urbanistico", "requalificacao urbana",
    ],
    "Obras de engenharia": [
        "servicos de engenharia", "servico de engenharia", "obras de engenharia",
        "pavimentacao", "estradas vicinais", "drenagem", "terraplenagem",
        "construcao de", "reforma de", "ampliacao de",
    ],
    "Saneamento": [
        "saneamento", "esgotamento sanitario", "abastecimento de agua",
        "sistema de abastecimento", "rede de esgoto",
    ],
    "Engenharia ambiental": [
        "licenciamento ambiental", "estudo de impacto ambiental", "eia/rima",
        "recuperacao de area degradada", "prad$", "inventario florestal",
    ],
    "Imobiliário": [
        "avaliacao de imoveis", "avaliacao imobiliaria", "laudo de avaliacao",
        "pericia de engenharia", "pericias de engenharia",
    ],
}

# prefixo do CNAE (só dígitos) -> grupos de palavras
MAPA = {
    "7119701": ["Topografia e georreferenciamento", "Drone e sensoriamento",
                "Geoprocessamento e cadastro", "REURB e regularização"],   # cartografia, topografia e geodésia
    "7119702": ["Sondagem e geotecnia"],                                     # atividades de estudos geológicos
    "7119703": ["Projetos de engenharia"],                                   # desenho técnico/projetos de engenharia
    "7119704": ["Projetos de engenharia"],                                   # perícia e vistoria técnica
    "7119799": ["Projetos de engenharia", "Topografia e georreferenciamento"],
    "7112":    ["Projetos de engenharia", "Obras de engenharia", "Saneamento",
                "Engenharia ambiental"],                                     # serviços de engenharia
    "7111":    ["Arquitetura e urbanismo", "Projetos de engenharia",
                "REURB e regularização"],                                    # arquitetura
    "7120":    ["Sondagem e geotecnia"],                                     # testes e análises técnicas
    "7420002": ["Drone e sensoriamento"],                                    # fotografias aéreas
    "4312":    ["Sondagem e geotecnia"],                                     # perfurações e sondagens
    "4313":    ["Obras de engenharia"],                                      # obras de terraplenagem
    "4319":    ["Obras de engenharia"],
    "4211":    ["Obras de engenharia"],                                      # rodovias
    "4213":    ["Obras de engenharia", "REURB e regularização"],             # obras de urbanização
    "4222":    ["Saneamento", "Obras de engenharia"],
    "4299":    ["Obras de engenharia"],
    "4120":    ["Obras de engenharia"],                                      # construção de edifícios
    "4110":    ["REURB e regularização"],                                    # incorporação
    "6810":    ["REURB e regularização", "Imobiliário"],
    "6821":    ["Imobiliário"],
    "6822":    ["Imobiliário", "REURB e regularização"],
    "7020":    ["Projetos de engenharia"],                                   # consultoria em gestão
    "7490104": ["Imobiliário"],
    "7490199": ["Geoprocessamento e cadastro"],
    "6204":    ["Geoprocessamento e cadastro"],                              # consultoria em TI
    "6311":    ["Geoprocessamento e cadastro"],                              # tratamento de dados
    "6203":    ["Geoprocessamento e cadastro"],
    "3900":    ["Engenharia ambiental"],
    "0220":    ["Engenharia ambiental"],
}


def so_digitos(t):
    return "".join(c for c in str(t or "") if c.isdigit())


def grupos_do_cnae(codigo):
    cod = so_digitos(codigo).zfill(7)
    for n in range(7, 3, -1):
        if cod[:n] in MAPA:
            return MAPA[cod[:n]]
    return []


def palavras_para_cnaes(codigos):
    """Retorna (grupos encontrados em ordem, CNAEs sem mapeamento)."""
    grupos, sem = [], []
    for c in codigos:
        g = grupos_do_cnae(c)
        if not g:
            sem.append(c)
        for x in g:
            if x not in grupos:
                grupos.append(x)
    return grupos, sem
