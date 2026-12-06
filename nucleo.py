"""Núcleo do app: consulta de CNPJ, busca no PNCP, filtro e histórico."""
import json, os, re, sqlite3, time, unicodedata, urllib.parse, urllib.request
from datetime import datetime, timedelta

from cnaes import GRUPOS, palavras_para_cnaes, so_digitos

PNCP = "https://pncp.gov.br/api/consulta/v1/contratacoes"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0) LicitacoesApp/1.0",
      "Accept": "application/json"}

# Modalidades da Lei 14.133/2021, com os códigos usados pelo PNCP.
# Tomada de preços e convite eram da Lei 8.666 e foram extintas; não existem no PNCP.
MODALIDADES = {4: "Concorrência eletrônica", 5: "Concorrência presencial",
               6: "Pregão eletrônico", 7: "Pregão presencial", 8: "Dispensa",
               9: "Inexigibilidade", 12: "Credenciamento", 3: "Concurso",
               2: "Diálogo competitivo", 11: "Pré-qualificação",
               10: "Manifestação de interesse", 1: "Leilão eletrônico", 13: "Leilão presencial"}
MODALIDADES_PADRAO = [4, 5, 6, 7, 8, 12]

UFS = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT",
       "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO"]

PASTA = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "LicitacoesLF")
os.makedirs(PASTA, exist_ok=True)


def normalizar(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return " " + re.sub(r"\s+", " ", t.lower()) + " "


# ---------------------------------------------------------------- HTTP

def _get_json(url, tentativas=6, parar=None):
    for i in range(tentativas):
        if parar and parar():
            return None
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r:
                if r.status == 204:
                    return {}
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (400, 404, 422):
                raise
        except Exception:
            pass
        time.sleep(4 * (i + 1))  # a API limita requisições (erro 429) e oscila
    raise ConnectionError("Sem resposta do servidor depois de várias tentativas")


# ---------------------------------------------------------------- CNPJ

def consultar_cnpj(cnpj):
    """Consulta dados públicos do CNPJ. Retorna dict com razao, fantasia, cnaes [(cod, desc)]."""
    c = so_digitos(cnpj)
    if len(c) != 14:
        raise ValueError("O CNPJ precisa ter 14 números.")
    erros = []
    for url in (f"https://brasilapi.com.br/api/cnpj/v1/{c}",
                f"https://publica.cnpj.ws/cnpj/{c}"):
        try:
            d = _get_json(url, tentativas=2)
        except Exception as e:
            erros.append(str(e))
            continue
        if "cnae_fiscal" in d:  # BrasilAPI
            cnaes = [(str(d["cnae_fiscal"]), d.get("cnae_fiscal_descricao", ""))]
            cnaes += [(str(x["codigo"]), x.get("descricao", "")) for x in d.get("cnaes_secundarios") or []
                      if x.get("codigo")]
            return {"cnpj": c, "razao": d.get("razao_social", ""), "fantasia": d.get("nome_fantasia") or "",
                    "municipio": d.get("municipio", ""), "uf": d.get("uf", ""), "cnaes": cnaes}
        if "estabelecimento" in d:  # CNPJ.ws
            e = d["estabelecimento"]
            cnaes = [(so_digitos(e["atividade_principal"]["subclasse"]), e["atividade_principal"]["descricao"])]
            cnaes += [(so_digitos(x["subclasse"]), x["descricao"]) for x in e.get("atividades_secundarias") or []]
            return {"cnpj": c, "razao": d.get("razao_social", ""), "fantasia": e.get("nome_fantasia") or "",
                    "municipio": (e.get("cidade") or {}).get("nome", ""), "uf": (e.get("estado") or {}).get("sigla", ""),
                    "cnaes": cnaes}
    raise ConnectionError("Não consegui consultar o CNPJ agora. " + " | ".join(erros))


def formatar_cnae(c):
    c = so_digitos(c).zfill(7)
    return f"{c[:4]}-{c[4]}/{c[5:]}"


# ---------------------------------------------------------------- Filtro

class Filtro:
    def __init__(self, grupos, extras=(), ufs=("BA",), cidades=(), excluir=(),
                 modalidades=None, srp="todos"):
        """srp: "todos", "so_srp" (só registro de preços / Ata) ou "sem_srp"."""
        self.modalidades = list(modalidades or MODALIDADES_PADRAO)
        self.srp = srp
        self.grupos = list(grupos)
        self.extras = [x.strip() for x in extras if x.strip()]
        self.ufs = [u.upper() for u in ufs]
        self.cidades = {normalizar(c).strip() for c in cidades if c.strip()}
        def rx(ps):
            pad = [re.escape(normalizar(p[:-1]).strip()) + r"\b" if p.endswith("$")
                   else re.escape(normalizar(p).strip()) for p in ps]
            return re.compile(r"\b(" + "|".join(pad) + ")") if pad else None
        self.regex = [(g, rx(GRUPOS[g])) for g in self.grupos if g in GRUPOS]
        if self.extras:
            self.regex.append(("Palavras extras", rx(self.extras)))
        self.rx_excluir = rx([x for x in excluir if x.strip()])

    def para_dict(self):
        return {"grupos": self.grupos, "extras": self.extras, "ufs": self.ufs,
                "modalidades": self.modalidades, "srp": self.srp,
                "cidades": sorted(self.cidades)}

    def avaliar(self, item):
        """Retorna (grupo, palavras) se a licitação serve, senão None."""
        uo = item.get("unidadeOrgao") or {}
        if self.srp == "so_srp" and not item.get("srp"):
            return None
        if self.srp == "sem_srp" and item.get("srp"):
            return None
        if self.cidades and normalizar(uo.get("municipioNome")).strip() not in self.cidades:
            return None
        texto = normalizar(f"{item.get('objetoCompra')} {item.get('informacaoComplementar') or ''}")
        if self.rx_excluir and self.rx_excluir.search(texto):
            return None
        grupo, achou = "", []
        for g, rx in self.regex:
            a = sorted(set(rx.findall(texto)))
            if a:
                grupo = grupo or g
                achou += a
        return (grupo, achou) if achou else None


EXCLUIR_PADRAO = ["transporte escolar", "genero alimenticio", "generos alimenticios",
                  "medicamento", "material de expediente", "producao audiovisual"]


def resumir(item, grupo, palavras):
    o, uo = item.get("orgaoEntidade") or {}, item.get("unidadeOrgao") or {}
    cnpj, ano, seq = o.get("cnpj"), item.get("anoCompra"), item.get("sequencialCompra")
    return {
        "id": item.get("numeroControlePNCP"),
        "grupo": grupo, "palavras": ", ".join(palavras),
        "municipio": uo.get("municipioNome") or "", "uf": uo.get("ufSigla") or "",
        "orgao": o.get("razaoSocial") or "",
        "esfera": {"M": "Municipal", "E": "Estadual", "F": "Federal", "D": "Distrital"}.get(o.get("esferaId"), "Outro"),
        "modalidade": item.get("modalidadeNome") or "",
        "objeto": re.sub(r"^\[[^\]]+\]\s*-\s*", "", (item.get("objetoCompra") or "").strip()),
        "valor": item.get("valorTotalEstimado") or 0,
        "abertura": (item.get("dataAberturaProposta") or "")[:16].replace("T", " "),
        "encerramento": (item.get("dataEncerramentoProposta") or "")[:16].replace("T", " "),
        "link": f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}",
        "origem": item.get("linkSistemaOrigem") or "",
        "srp": bool(item.get("srp")),
    }


# ---------------------------------------------------------------- Busca

def _paginar(endpoint, base, progresso, parar):
    pagina, total = 1, 1
    while pagina <= total:
        if parar and parar():
            return
        p = dict(base, pagina=pagina, tamanhoPagina=50)
        d = _get_json(f"{PNCP}/{endpoint}?" + urllib.parse.urlencode(p), parar=parar) or {}
        total = d.get("totalPaginas") or 0
        if progresso:
            progresso(f"{base.get('uf', '')} · {MODALIDADES.get(base['codigoModalidadeContratacao'])} · página {pagina}/{max(total, 1)}")
        for it in d.get("data") or []:
            yield it
        pagina += 1
        time.sleep(1.2)


def buscar_abertas(filtro, modalidades=None, progresso=None, parar=None):
    """Todas as licitações com propostas abertas hoje (varredura completa)."""
    vistos = set()
    for uf in filtro.ufs:
        for m in modalidades or filtro.modalidades:
            base = {"dataFinal": "20991231", "codigoModalidadeContratacao": m, "uf": uf}
            for it in _paginar("proposta", base, progresso, parar):
                r = filtro.avaliar(it)
                if r and it["numeroControlePNCP"] not in vistos:
                    vistos.add(it["numeroControlePNCP"])
                    yield resumir(it, *r)


def buscar_novas(filtro, desde, modalidades=None, progresso=None, parar=None):
    """Licitações publicadas desde a data informada e ainda com prazo aberto (varredura leve)."""
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")
    vistos = set()
    for uf in filtro.ufs:
        for m in modalidades or filtro.modalidades:
            base = {"dataInicial": desde.strftime("%Y%m%d"), "dataFinal": datetime.now().strftime("%Y%m%d"),
                    "codigoModalidadeContratacao": m, "uf": uf}
            for it in _paginar("publicacao", base, progresso, parar):
                r = filtro.avaliar(it)
                if not r or it["numeroControlePNCP"] in vistos:
                    continue
                res = resumir(it, *r)
                if res["encerramento"] and res["encerramento"] < agora:
                    continue
                vistos.add(it["numeroControlePNCP"])
                yield res


# ---------------------------------------------------------------- Banco local

class Banco:
    def __init__(self, caminho=os.path.join(PASTA, "dados.db")):
        self.con = sqlite3.connect(caminho, check_same_thread=False)
        self.con.execute("create table if not exists licitacao (id text primary key, dados text, visto_em text, nova integer default 1)")
        self.con.execute("create table if not exists config (chave text primary key, valor text)")
        self.con.commit()

    def get(self, chave, padrao=None):
        r = self.con.execute("select valor from config where chave=?", (chave,)).fetchone()
        return json.loads(r[0]) if r else padrao

    def set(self, chave, valor):
        self.con.execute("insert or replace into config values (?,?)", (chave, json.dumps(valor, ensure_ascii=False)))
        self.con.commit()

    def salvar(self, item, nova=True):
        """Guarda a licitação. Retorna True se ela ainda não existia."""
        if self.con.execute("select 1 from licitacao where id=?", (item["id"],)).fetchone():
            return False
        self.con.execute("insert into licitacao values (?,?,?,?)",
                         (item["id"], json.dumps(item, ensure_ascii=False), datetime.now().isoformat(" ", "minutes"), int(nova)))
        self.con.commit()
        return True

    def todas(self, so_abertas=True):
        agora = datetime.now().strftime("%Y-%m-%d %H:%M")
        out = []
        for d, visto, nova in self.con.execute("select dados, visto_em, nova from licitacao"):
            it = json.loads(d)
            if so_abertas and it["encerramento"] and it["encerramento"] < agora:
                continue
            it["visto_em"], it["nova"] = visto, bool(nova)
            out.append(it)
        return sorted(out, key=lambda x: (not x["nova"], x["encerramento"] or "9"))

    def marcar_lidas(self):
        self.con.execute("update licitacao set nova=0")
        self.con.commit()

    def limpar(self):
        self.con.execute("delete from licitacao")
        self.con.commit()
