#!/usr/bin/env python3
"""Etapa 1 - Protótipo de busca de licitações abertas no PNCP.

Uso:
    python3 buscar_pncp.py --uf BA
    python3 buscar_pncp.py --uf BA --municipio "Paulo Afonso" --municipio Uauá
    python3 buscar_pncp.py --uf BA --palavras "topografia,reurb"   # substitui as categorias padrão

Gera uma planilha CSV (abre no Excel) com as licitações cujo objeto
contém alguma das palavras-chave. Só usa a biblioteca padrão do Python.
"""
import argparse, csv, re, json, sys, time, unicodedata, urllib.parse, urllib.request
from datetime import date

API = "https://pncp.gov.br/api/consulta/v1/contratacoes/proposta"

# Modalidades da Lei 14.133 no PNCP
MODALIDADES = {
    1: "Leilão eletrônico", 2: "Diálogo competitivo", 3: "Concurso",
    4: "Concorrência eletrônica", 5: "Concorrência presencial",
    6: "Pregão eletrônico", 7: "Pregão presencial", 8: "Dispensa",
    9: "Inexigibilidade", 10: "Manifestação de interesse",
    11: "Pré-qualificação", 12: "Credenciamento", 13: "Leilão presencial",
}

# Palavras-chave por categoria (comparadas sem acento, em minúsculas, como início de palavra;
# "$" no fim exige a palavra inteira, ex.: "vant$" não pega "vantajosa").
CATEGORIAS = {
    "1. Topografia/Geo/Drone": [
        "topografi", "topograf", "planialtimetric", "georreferenc", "georeferenc",
        "geodesi", "geodesic", "aerofotogrametri", "aerolevantamento", "drone",
        "vant$", "rpa$", "ortofoto", "ortomosaic", "agrimensura", "batimetri",
        "geoprocessamento", "sistema de informacoes geograficas", "demarcacao",
        "cadastro ambiental rural", "imagens de satelite", "mapeamento",
    ],
    "2. REURB/Regularização/Cadastro": [
        "reurb", "regularizacao fundiaria", "regularizacao imobiliaria",
        "regularizacao de imoveis", "regularizacao de loteamento", "usucapiao",
        "cadastro territorial", "cadastro multifinalitario", "cadastro imobiliario",
        "recadastramento imobiliario", "planta generica de valores", "titulacao",
        "loteamento", "parcelamento do solo", "plano diretor",
    ],
    "3. Projetos de engenharia": [
        "projeto executivo", "projetos executivos", "projeto basico", "projetos basicos",
        "elaboracao de projeto", "projetos de engenharia", "estudo de viabilidade",
        "sondagem", "fiscalizacao de obra", "supervisao de obra", "gerenciamento de obra",
    ],
    "4. Obras/serviços de engenharia (geral)": [
        "servicos de engenharia", "servico de engenharia", "obras de engenharia",
        "pavimentacao", "estradas vicinais",
    ],
}

def normalizar(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return " " + t.lower() + " "

def baixar(params, tentativas=6):
    url = API + "?" + urllib.parse.urlencode(params)
    for i in range(tentativas):
        try:
            with urllib.request.urlopen(url, timeout=90) as r:
                if r.status == 204:
                    return {"data": [], "totalPaginas": 0}
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if i == tentativas - 1:
                print(f"  falhou: {e}", file=sys.stderr)
                return {"data": [], "totalPaginas": 0}
            time.sleep(4 * (i + 1))  # a API limita requisições (erro 429)

def buscar(uf, modalidades, municipio_ibge=None):
    for m in modalidades:
        pagina, total = 1, 1
        while pagina <= total:
            p = {"dataFinal": "20991231", "codigoModalidadeContratacao": m,
                 "uf": uf, "pagina": pagina, "tamanhoPagina": 50}
            if municipio_ibge:
                p["codigoMunicipioIbge"] = municipio_ibge
            dados = baixar(p)
            total = dados.get("totalPaginas") or 0
            print(f"  {MODALIDADES[m]}: página {pagina}/{max(total,1)}", file=sys.stderr)
            for item in dados.get("data") or []:
                yield item
            pagina += 1
            time.sleep(1.2)  # respeita o limite da API

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uf", default="BA")
    ap.add_argument("--municipio", action="append", default=[],
                    help="Nome do município (pode repetir). Vazio = estado todo.")
    ap.add_argument("--palavras", help="Lista separada por vírgula (substitui a padrão)")
    ap.add_argument("--modalidades", default="4,5,6,7,8,12",
                    help="Códigos de modalidade separados por vírgula")
    ap.add_argument("--saida", default=f"licitacoes_{date.today():%Y%m%d}.csv")
    a = ap.parse_args()

    if a.palavras:
        cats = {"Personalizada": [normalizar(p).strip() for p in a.palavras.split(",")]}
    else:
        cats = CATEGORIAS
    def padrao(p):
        return re.escape(p[:-1]) + r"\b" if p.endswith("$") else re.escape(p)
    regex = {c: re.compile(r"\b(" + "|".join(padrao(p) for p in ps) + ")")
             for c, ps in cats.items()}
    munis = {normalizar(m).strip() for m in a.municipio}
    mods = [int(x) for x in a.modalidades.split(",")]

    vistos, achados = set(), []
    for it in buscar(a.uf.upper(), mods):
        uo = it.get("unidadeOrgao") or {}
        if munis and normalizar(uo.get("municipioNome")).strip() not in munis:
            continue
        texto = normalizar(f"{it.get('objetoCompra')} {it.get('informacaoComplementar') or ''}")
        bateu, cat = [], ""
        for c, rx in regex.items():
            achou = sorted(set(rx.findall(texto)))
            if achou:
                cat = cat or c
                bateu += achou
        if not bateu or it["numeroControlePNCP"] in vistos:
            continue
        vistos.add(it["numeroControlePNCP"])
        cnpj, ano, seq = it["orgaoEntidade"]["cnpj"], it["anoCompra"], it["sequencialCompra"]
        achados.append({
            "Categoria": cat,
            "Município": uo.get("municipioNome"), "UF": uo.get("ufSigla"),
            "Órgão": it["orgaoEntidade"]["razaoSocial"],
            "Esfera": {"M": "Municipal", "E": "Estadual", "F": "Federal", "D": "Distrital"}.get(it["orgaoEntidade"].get("esferaId"), ""),
            "Modalidade": it.get("modalidadeNome"),
            "Objeto": (it.get("objetoCompra") or "").strip(),
            "Valor estimado (R$)": it.get("valorTotalEstimado"),
            "Abertura propostas": (it.get("dataAberturaProposta") or "")[:16].replace("T", " "),
            "Encerramento propostas": (it.get("dataEncerramentoProposta") or "")[:16].replace("T", " "),
            "Palavras encontradas": ", ".join(bateu),
            "Link PNCP": f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}",
            "Link sistema de origem": it.get("linkSistemaOrigem") or "",
        })

    achados.sort(key=lambda r: (r["Categoria"], r["Encerramento propostas"]))
    with open(a.saida, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(achados[0].keys()) if achados else ["Resultado"], delimiter=";")
        w.writeheader()
        w.writerows(achados)
    print(f"{len(achados)} licitações encontradas -> {a.saida}", file=sys.stderr)

if __name__ == "__main__":
    main()
